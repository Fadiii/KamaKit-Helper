"""Deliver event batches to the dashboard without ever blocking the sniffer, and without losing them if it is not running yet.

Quest progress and the like go first, in order. The bulk the price tools produce (`price_history`, `lots`, `averages`: hundreds of posts
when many price windows are opened) waits behind them, so a finished step is never held up behind a long queue of prices.

Lot prices go right after those, only the latest one per item (a price check on the site waits for them), and before the bulk.

Everything urgent is sent in order, except `wealth` events. Each is a full picture of what the character owns, and one purchase or craft
makes several, so only the latest waiting one per character is kept and it goes after the other news: a craft is not held up
behind the snapshots of its own ingredients. Holdings and earnings come out the same, since a snapshot replaces the one before it.

Speed (2026-12-02): a batch goes as soon as its burst is over (QUIET_S), and whatever comes in while it travels (quest news, the latest holdings, lot
prices) goes together in the next request, as {"batches": [...]}: one round trip for all of it, and the site's pages see a purchase's
price and holdings at once. The pings and the status reports go through the same thread, on the same kept connection, so it never sits
idle long enough to be closed: the next batch does not pay for a new connection (a TLS handshake is two more round trips).
"""

import http.client
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

from kamakit.helper import i18n

HEADER = "X-Dashboard"   # the dashboard refuses a state-changing request without it (dashboard/app.py)
RETRY_S = (1, 2, 5, 10, 30)
PING_EVERY = 60.0   # seconds: the site shows the Helper as connected while pings keep coming
MAX_QUEUED = 5000
# A purchase reaches the Helper as a burst of messages, each in its own packet within the same millisecond (lot prices, kamas, the
# item, ...: 2026-10-26 recording). Sent at the first, its lot prices would go alone and its holdings a round trip later, and the
# pages waiting on the site would wake and draw twice. So news waits until nothing new has come for QUIET_S, MAX_QUIET_S at most.
QUIET_S = 0.008
MAX_QUIET_S = 0.04
MAX_BATCHES = 50   # batches sent together in one request at most (the site takes up to 50: dashboard/app.py MAX_BATCHES)
MAX_TOGETHER = 400_000   # bytes of batches sent together at most: the site refuses a request over 1 MiB
BULK = {"price_history", "averages"}   # market data: many, and nobody is waiting for them
MARKET = BULK | {"lots"}
MAX_REPORTS = 50   # problem reports waiting at most (dashboard/diagnostics.py takes 20 a request, 100 a day)
LOTS = "lots"   # lot prices: a list on the site waits for each one while the player looks it up, so they go before the bulk


class Sender:
    def __init__(self, base_url: str, log=print, token: str | None = None, ping: bool = False):
        """With a `token` (a KamaKit API token) batches go to the signed-in user's own data on the public site: /api/me/ingest."""
        self.token = token
        self.url = base_url.rstrip("/") + ("/api/me/ingest" if token else "/api/quests/ingest")
        self.status_url = base_url.rstrip("/") + "/api/helper/status"
        self.ping_url = base_url.rstrip("/") + "/api/helper/ping"
        self.diagnostics_url = base_url.rstrip("/") + "/api/helper/diagnostics"
        self._reports: deque = deque(maxlen=MAX_REPORTS)   # problem reports (helper/live.py, __main__.py), sent when nothing urgent waits
        self._reports_due = 0.0   # monotonic: after a failure they wait for the next ping's time
        self.log = log
        self._ready = threading.Condition()
        self._queue: deque = deque()
        self._bulk: deque = deque()   # market data, sent when nothing else waits
        self._lots: dict = {}   # (server, item) -> the batch with its latest lot prices
        self._wealth: dict = {}   # character id -> the batch with their latest snapshot
        self._status: dict | None = None   # the latest status report, waiting to go
        self._ping_due = 0.0 if ping else None   # when the next ping is due (monotonic seconds), None without pings
        self._posting = False
        self._news_at: tuple[float, float] | None = None   # (first, latest) arrival of the news waiting: see QUIET_S
        self.sent = 0
        self.last_ok: float | None = None    # when the site last took something from us (a batch or a ping)
        self.site_ok: bool | None = None     # whether the last try worked: None until there was one
        self.on_sent = None   # called after the dashboard took a batch: the guide it shows may have changed
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def send(self, batch: dict) -> None:
        events = batch.get("events") or []
        wealth = [e for e in events if e.get("kind") == "wealth"]
        bulk = [e for e in events if e.get("kind") in BULK]
        lots = [e for e in events if e.get("kind") == LOTS]
        rest = [e for e in events if e.get("kind") != "wealth" and e.get("kind") not in BULK and e.get("kind") != LOTS]
        with self._ready:
            if wealth:
                self._wealth[batch["character"]["id"]] = {**batch, "events": wealth[-1:]}
            for event in lots:
                self._lots.pop((batch.get("server"), event.get("item")), None)   # re-added last: the order stays the order seen
                self._lots[(batch.get("server"), event.get("item"))] = {**batch, "events": [event]}
            if bulk:
                if len(self._bulk) >= MAX_QUEUED:
                    self._bulk.popleft()   # old prices are the least missed
                self._bulk.append({**batch, "events": bulk})
            if wealth or lots or rest or not bulk:
                now = time.monotonic()
                self._news_at = (self._news_at[0] if self._news_at else now, now)
            if rest or not (wealth or bulk or lots):
                if len(self._queue) >= MAX_QUEUED:
                    self.log("helper: too many unsent batches, dropping the oldest")
                    self._queue.popleft()
                self._queue.append({**batch, "events": rest})
            self._ready.notify()

    def _ping(self) -> None:
        """"I am running", at once and then every minute, with no news attached: the site's Helper widget turns green on it. A failed ping is
        simply tried again a minute later."""
        from kamakit import __version__
        self._ping_due = time.monotonic() + PING_EVERY
        self._result(post(self.ping_url, {"version": __version__}, timeout=5.0, **({"token": self.token} if self.token else {})))

    def _result(self, error) -> None:
        """What the notification icon reports: the site took it, or could not be reached (a refusal still means it is there)."""
        self.site_ok = error is None or error.startswith("rejected")
        if error is None:
            self.last_ok = time.time()

    def status(self, status: dict) -> None:
        """Tell the dashboard what the Helper knows. Only the latest waiting one goes, and it is not retried: the next one follows within seconds."""
        with self._ready:
            self._status = status
            self._ready.notify()

    def report(self, entry: dict) -> None:
        """A problem the Helper found reading the game (a short code and a few numbers): kept 30 days with the account on the site."""
        with self._ready:
            self._reports.append(entry)
            self._ready.notify()

    def flush(self, timeout: float = 15.0) -> bool:
        """Wait until everything queued has been delivered (used when a recording ends)."""
        deadline = time.monotonic() + timeout
        while self._unfinished() and time.monotonic() < deadline:
            time.sleep(0.05)
        return not self._unfinished()

    def _unfinished(self) -> bool:
        with self._ready:
            return bool(self._posting or self._queue or self._wealth or self._lots or self._bulk)

    def _next(self) -> tuple[str, object]:
        """What to send next: ("news", [batches]) with everything urgent that waits (quest news in order, then the latest holdings, then lot
        prices), else a ping when one is due, else ("status", report), else ("bulk", batch) of market data."""
        with self._ready:
            while True:
                if (self._queue or self._wealth or self._lots) and self._news_at:
                    first, latest = self._news_at
                    until = min(latest + QUIET_S, first + MAX_QUIET_S)
                    if time.monotonic() < until:   # the rest of the burst is on its way
                        self._ready.wait(max(0.001, until - time.monotonic()))
                        continue
                if self._queue or self._wealth or self._lots:
                    self._news_at = None
                    self._posting = True
                    batches, size = [], 0
                    def room(batch) -> bool:   # the first always goes; the others while they fit
                        nonlocal size
                        size += len(json.dumps(batch))
                        return not batches or (len(batches) < MAX_BATCHES and size <= MAX_TOGETHER)
                    while self._queue and room(self._queue[0]):
                        batches.append(self._queue.popleft())
                    for waiting in (self._wealth, self._lots):
                        while waiting and room(waiting[next(iter(waiting))]):
                            batches.append(waiting.pop(next(iter(waiting))))
                    return "news", batches
                if self._ping_due is not None and time.monotonic() >= self._ping_due:
                    return "ping", None
                if self._status is not None:
                    status, self._status = self._status, None
                    return "status", status
                if self._reports and time.monotonic() >= self._reports_due:
                    reports = [self._reports.popleft() for _ in range(min(20, len(self._reports)))]
                    return "reports", reports
                if self._bulk:
                    self._posting = True
                    return "bulk", self._bulk.popleft()
                self._posting = False
                due = [t for t in (self._ping_due, self._reports_due if self._reports else None) if t is not None]
                self._ready.wait(max(0.01, min(due) - time.monotonic()) if due else None)

    def _run(self) -> None:
        while True:
            what, payload = self._next()
            if what == "ping":
                self._ping()
            elif what == "status":
                post(self.status_url, payload, **({"token": self.token} if self.token else {}))
            elif what == "reports":
                error = post(self.diagnostics_url, {"reports": payload}, **({"token": self.token} if self.token else {}))
                if error is not None and not error.startswith("rejected"):   # not reached: they go again a minute later (a refusal is final)
                    with self._ready:
                        self._reports.extendleft(reversed(payload))
                        self._reports_due = time.monotonic() + PING_EVERY
            else:
                self._deliver([payload] if what == "bulk" else payload, what == "bulk")
            with self._ready:
                self._posting = False

    def _deliver(self, batches: list, bulk: bool) -> None:
        """Send batches together (one alone goes as it always did) until the site takes them. When the site answers but cannot take them
        together (it refused, or failed), each goes alone: one bad batch does not take the others down with it, and a site that does not
        know the form still gets them."""
        token = {"token": self.token} if self.token else {}
        batch = batches[0] if len(batches) == 1 else {"v": 1, "batches": batches}
        attempt = 0
        while True:
            answer: list = []
            error = post(self.url, batch, **token, **({"answer": answer} if len(batches) > 1 else {}))
            self._result(error)
            if error is None:
                for refused in (answer[0].get("errors") or [] if answer and isinstance(answer[0], dict) else []):
                    self.log(f"helper: the site refused a batch: {refused}")   # sent with others, which were taken
                self.sent += 1
                if self.on_sent:
                    self.on_sent()
                return
            if len(batches) > 1 and (error.startswith("rejected") or error.startswith("HTTP 5")):
                self.log(f"helper: the site could not take {len(batches)} batches together ({error}); sending them one by one")
                for one in batches:
                    self._deliver([one], bulk)
                return
            if error.startswith("rejected"):   # the dashboard understood us and said no: retrying changes nothing
                self.log(f"helper: {error}")
                return
            if error.startswith("HTTP 5") and attempt >= 2 and all(e.get("kind") in MARKET for e in batch["events"]):
                # the site is there but cannot take this one: prices are replaced by the next look, and everything behind it waits
                self.log(f"helper: the site could not take a market batch ({error}); dropped")
                return
            if bulk:
                with self._ready:
                    if self._queue or self._wealth or self._lots:   # something urgent came in while this was failing: it goes first
                        self._bulk.appendleft(batch)
                        return
            self.log(f"helper: dashboard not reachable ({error}); retrying")
            time.sleep(RETRY_S[min(attempt, len(RETRY_S) - 1)])
            attempt += 1


_local = threading.local()   # one open connection per thread: a new one costs a handshake (about as long as the whole request) every time


def _kept(url: str):
    """(connection, path) kept open between posts, or None when the system names a proxy (urllib knows how to use one)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or urllib.request.getproxies().get(parts.scheme):
        return None
    key = (parts.scheme, parts.netloc)
    cache = _local.__dict__.setdefault("connections", {})
    return key, cache, parts.path + (f"?{parts.query}" if parts.query else "")


def post(url: str, batch: dict, timeout: float = 5.0, token: str | None = None, answer: list | None = None) -> str | None:
    """None on success, else why not. A 4xx answer is 'rejected: ...' (final); anything else is worth retrying. With `answer` (a list),
    the site's answer is added to it."""
    error, body = request("POST", url, batch, timeout, token)
    if error is None and answer is not None:
        try:
            answer.append(json.loads(body))
        except ValueError:
            pass
    return error


def request(method: str, url: str, body: dict | None = None, timeout: float = 5.0, token: str | None = None) -> tuple[str | None, bytes]:
    """(None, the answer) on success, else (why not, b""), on a connection kept open for the calling thread. A 4xx answer is
    'rejected: ...' (final); anything else is worth retrying."""
    headers = {HEADER: "1", **i18n.headers(), **({"Authorization": f"Bearer {token}"} if token else {}), **({"Content-Type": "application/json"} if body is not None else {})}
    data = json.dumps(body).encode() if body is not None else None
    kept = _kept(url)
    if kept is None:
        return _once(method, url, data, headers, timeout)
    key, cache, path = kept
    for attempt in (0, 1):
        connection = cache.get(key)
        reused = connection is not None
        if connection is None:
            host = key[1]
            connection = cache[key] = (http.client.HTTPSConnection if key[0] == "https" else http.client.HTTPConnection)(host, timeout=timeout)
        try:
            connection.timeout = timeout
            if connection.sock is not None:
                connection.sock.settimeout(timeout)
            connection.request(method, path, data, headers)
            response = connection.getresponse()
            answer = response.read()
            if response.will_close:
                cache.pop(key, None)
                connection.close()
            if response.status < 300:
                return None, answer
            detail = answer[:300].decode(errors="replace")
            return (f"rejected: HTTP {response.status} {detail}" if 400 <= response.status < 500 else f"HTTP {response.status}"), b""
        except (http.client.HTTPException, OSError) as e:
            cache.pop(key, None)
            connection.close()
            if reused and attempt == 0 and not isinstance(e, TimeoutError):
                continue   # the site closed an idle connection: say it again on a new one
            return (str(getattr(e, "reason", e)) or e.__class__.__name__), b""
    return "connection failed", b""


def _once(method: str, url: str, data: bytes | None, headers: dict, timeout: float) -> tuple[str | None, bytes]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=timeout) as response:
            return None, response.read()
    except urllib.error.HTTPError as e:
        detail = e.read(300).decode(errors="replace")
        return (f"rejected: HTTP {e.code} {detail}" if 400 <= e.code < 500 else f"HTTP {e.code}"), b""
    except (urllib.error.URLError, OSError) as e:
        return str(getattr(e, "reason", e)), b""
