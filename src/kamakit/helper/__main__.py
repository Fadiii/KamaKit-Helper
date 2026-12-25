"""KamaKit Helper: watches the game and keeps your KamaKit pages up to date (see the package's docstring).

Live (Windows, as administrator): links the account the first time (a code to approve in the browser), then reads the game's traffic,
sends what changed to the site, and draws the guide over the game. --replay FILE reads a recording instead; --demo draws a sample
guide with no game and no network. The token is saved in %APPDATA%\\KamaKit\\helper.json, the log beside it in helper.log."""

import argparse
import os
import json
import sys
import threading
import time
from pathlib import Path

from kamakit.helper.overlay.guide import Seen
from kamakit.quests.events import DEFAULT_VERSION, GAME_VERSION, QuestTracker

from kamakit.helper import config as helper_config
from kamakit.helper import extensions as helper_extensions
from kamakit.helper import i18n
from kamakit.helper.i18n import t
from kamakit.helper.config import SITE
from kamakit.protocol.rawdecode import decode

DASHBOARD = "http://127.0.0.1:8765"
NO_CHARACTER_S = 90.0   # after a login's first game message: the character and quest list are known well before (they come within seconds)


class Pipeline:
    """Frames in, event batches out (to `deliver`). One batch per frame that caused events, tagged with the character."""

    def __init__(self, deliver, game_version: str = DEFAULT_VERSION, log=print, trace: bool = False, server_id: int | None = None):
        self.tracker, self.deliver, self.log, self.trace = QuestTracker(game_version), deliver, log, trace
        self.server_id = self._explicit_server = server_id
        self._warned = False
        self._told_unreadable = False
        self.hidden = False   # a firewall hides what the game receives from this program (live.py)
        self._sent: dict | None = None   # the character as last delivered
        self._lock = threading.Lock()   # the sniffer thread writes the game state, the overlay reads it
        self._sent_for: int | None = None
        self.on_action = None             # called with what the player asked the game to do in a marketplace (helper/clipqueue.py)
        self.on_status = None             # called with the status when it changes, and now and then (the dashboard shows it)
        self.on_report = None             # called with (code, fields) for a problem reading the game (the site keeps them: dashboard/diagnostics.py)
        self._game_since: float | None = None   # after a server choice: when the game server's first message came
        self._login_checked = True              # this login's character check was done (or there was no server choice to check)
        self._status: tuple | None = None
        self._status_at = 0.0
        self.observers: list = []         # called with (payload, outgoing) for every frame (extensions: helper/extensions.py)

    def status(self) -> dict:
        """What the Helper does not know yet, for the warnings: the character (until the login shows it) and the
        quests (until the login's quest list has been seen)."""
        with self._lock:
            character = self.tracker.character
            return {"character": character is not None, "quests": self.tracker.quests_synced,
                    "name": character.get("name") if character else None, "map_id": self.tracker.place_id,
                    **({"unreadable": True} if self.tracker.unreadable else {}),
                    **({"hidden": True} if self.hidden else {}),
                    **({"zaaps": sorted(self.tracker.state.zaaps)} if self.tracker.state.zaaps is not None else {}),
                    **({"kamas": self.tracker.state.kamas} if self.tracker.state.kamas is not None else {}),
                    **({"zone_bonuses": self.tracker.zone_bonuses, "server": self.server_id} if self.tracker.zone_bonuses else {})}

    def position(self) -> tuple[int | None, int | None, tuple[Seen, ...]]:
        """(map id, the character's cell, everyone on the map): a snapshot, safe to read from another thread."""
        with self._lock:
            state = self.tracker.state
            me = state.actors.get(state.character_id)
            seen = tuple(Seen(a.id, a.kind, a.cell, a.npc, a.name, a.monster_id) for a in state.actors.values())
            return self.tracker.map_id, me.cell if me else None, seen

    def nodes(self) -> tuple[list, dict[int, int] | None, int | None, int | None]:
        """(the ready resource nodes of the map, the profession levels (None until the login shows them), the server, the map): the resource
        highlight's."""
        with self._lock:
            jobs = {job: j.level for job, j in self.tracker.state.jobs.items()} if self.tracker.state.jobs else None
            return self.tracker.nodes.ready(), jobs, self.server_id, self.tracker.nodes.map_id

    def perceptors(self) -> tuple[list[dict], float]:
        """(the character's perceptors as of the last alliance window, when that was seen): a copy, safe to read from another thread."""
        with self._lock:
            return [dict(p) for p in self.tracker.perceptors], self.tracker.perceptors_at

    def frame(self, payload: bytes, outgoing: bool, at: float | None = None) -> None:
        if self.trace:
            self._trace(payload, outgoing)
        for observer in self.observers:
            observer(payload, outgoing)
        chosen = chosen_server(payload) if outgoing else None
        if chosen is not None:   # a login: its character and quest list are checked once its game data has come for a while
            self._game_since, self._login_checked = None, False
        elif not outgoing and self._game_since is None and not self._login_checked and payload[:1] != b"\x12":
            self._game_since = at or time.time()   # the first game server message (a connection server's is field 2: 0x12)
        if chosen is not None and self._explicit_server is None and chosen != self.server_id:
            self.server_id = chosen
            self.log(f"helper: the game is logging in to server {chosen}")
        with self._lock:
            events = self.tracker.feed(payload, outgoing, at)
            character = self.tracker.character
            actions, self.tracker.actions = self.tracker.actions, []
        for action in actions:   # before anything is sent: the clipboard follows the player's request, not the answer
            if self.on_action:
                self.on_action(action)
        self._report_status(at or time.time())
        self._check_login(at or time.time())
        if not self._told_unreadable and self.tracker.unreadable:
            self._told_unreadable = True
            self._problem("unreadable", build=self.tracker.messages.version, messages_seen=self.tracker.messages_seen, messages_named=self.tracker.messages_named)
            self.log(f"helper: the game's messages are not those of build {self.tracker.messages.version}: the game was probably "
                     "updated, and KamaKit Helper needs an update for it")
        if character and (events or (self._sent_for == character["id"] and character != self._sent)):
            # no events but a changed character: the name or level arrived after the quests did
            self.deliver({"v": 1, "at": at or time.time(), "character": character, "events": events,
                          **({"server": self.server_id} if self.server_id is not None else {})})
            self._sent, self._sent_for = character, character["id"]
            for e in events:
                self.log(f"{character.get('name') or character['id']}: {_describe(e)}")
        elif self.tracker.unknown_character_events and not self._warned:
            self._warned = True
            self.log("helper: quest or inventory data seen, but not which character it belongs to. Log out to the character list "
                     "and choose the character again.")


    def replies_hidden(self, hidden: bool) -> None:
        self.hidden = hidden
        if self.on_status:   # now: no frame may come for a while
            self.on_status(self.status())

    def _problem(self, code: str, **fields) -> None:
        if self.on_report:
            self.on_report(code, fields)

    def _check_login(self, now: float) -> None:
        """NO_CHARACTER_S after a login's game data began, the character and its quest list must be known (they come at once). If not,
        the game is read but not understood: the site hears what was missing and how much of the game's talk was recognised."""
        if self._login_checked or self._game_since is None or now - self._game_since < NO_CHARACTER_S:
            return
        self._login_checked = True
        with self._lock:
            character, quests = self.tracker.character is not None, self.tracker.quests_synced
            seen, named, unknown = self.tracker.messages_seen, self.tracker.messages_named, bool(self.tracker.unknown_character_events)
        if character and quests:
            return
        self.log(f"helper: {NO_CHARACTER_S:.0f} s into the game, {'the character' if not character else 'the quest list'} is still unknown "
                 f"({named} of {seen} messages recognised)")
        self._problem("no_character", character=character, quests=quests, messages_seen=seen, messages_named=named, unknown_events=unknown,
                      build=self.tracker.messages.version)

    def _report_status(self, now: float) -> None:
        if not self.on_status:
            return
        status = self.status()
        key = (status["character"], status["quests"], status["name"], status["map_id"], (status.get("zone_bonuses") or {}).get("at"), len(status.get("zaaps") or ()))   # the kamas ride along with the next report
        if key != self._status or now - self._status_at >= STATUS_EVERY:
            self._status, self._status_at = key, now
            self.on_status(status)

    def _trace(self, payload: bytes, outgoing: bool) -> None:
        """One line per message, to see what the game sends when something is done in it (what a menu asks for and gets)."""
        msg = self.tracker.messages.parse(payload)
        if msg is None or msg.name in QUIET:
            return
        self.log(f"trace {'OUT' if outgoing else 'IN '} {msg.name or msg.key + ' (unnamed)'} {len(msg.raw_body)}B")


def chosen_server(payload: bytes) -> int | None:
    """The server the official client picks at the connection server: `1 {1: "<request number>", 4: {1: server id}}`. The game's own
    requests are keyed by a three-letter name, never by digits, so the two cannot be mixed up. ASSUMPTION: the layout of the connection
    server's protocol in Dofus 2 and early Dofus 3 research; not yet seen in a recording of the official client."""
    try:
        top = decode(payload)
        if not top or top[0][0] != 1 or not isinstance(top[0][1], list):
            return None
        fields = dict(top[0][1])
        number, pick = fields.get(1), fields.get(4)
        if not (isinstance(number, str) and number.isdigit() and isinstance(pick, list) and len(pick) == 1 and pick[0][0] == 1):
            return None
        return pick[0][1] if type(pick[0][1]) is int and 0 < pick[0][1] < 1 << 31 else None
    except Exception:
        return None


STATUS_EVERY = 20.0   # seconds between status reports while nothing changes: the dashboard drops a status that stops coming
QUIET = {"heartbeat", "heartbeat_reply", "move_confirm", "sequence_marker"}   # too frequent to read


def _describe(event: dict) -> str:
    kind = event["kind"]
    if kind == "crafted":
        return f"crafted {event['quantity']}x item {event['item']}"
    if kind == "lots":
        return f"lot prices of item {event['item']}: " + ", ".join(f"{size}x {price if price else 'none'}" for size, price in event["prices"].items())
    if kind == "mm_bought":
        return f"bought {event['quantity']}x item {event['item']} for {event['price']}"
    if kind == "mm_listed":
        return f"put {event['quantity']}x item {event['item']} on sale at {event['price']}"
    if kind == "mm_sold":
        return f"sold {event['quantity']}x item {event['item']} for {event['kamas']}"
    if kind == "mm_listings":
        return f"{len(event['listings'])} listings on sale"
    if kind == "mm_sales":
        return f"sales history: {len(event['sales'])} sales"
    if kind == "map_elements":
        return f"{len(event['elements'])} interactive elements of map {event['map']}"
    if kind == "averages":
        return f"average prices of {len(event['prices'])} items"
    if kind == "price_history":
        return f"sales history of item {event['item']}: {len(event['recent'])} recent sales, {len(event['daily'])} days"
    if kind == "crushing":
        return f"crushed {event['quantity']}x item {event['item']}: {event['before']:.2%} → {event['after']:.2%}, {event['method']}" + (f" {event['focus']}" if event['focus'] else "")
    if kind == "fight":
        return f"won a fight in {event['seconds']:.0f} s"
    if kind == "wealth":
        return f"wealth: {event['kamas']} kamas, {len(event['inventory'])} items carried" + (f", {len(event['bank'])} in the bank" if event["bank"] is not None else "")
    if kind == "achievements":
        return f"achievements: {len(event['done'])} completed, {len(event['unclaimed'])} to claim"
    if kind == "achievement_done":
        return f"achievement {event['id']} completed"
    if kind == "achievement_progress":
        return f"achievement progress: {len(event['achievements'])} unfinished"
    if kind == "achievement_claimed":
        return f"achievement {event['id']} claimed"
    if kind == "snapshot":
        return f"quest list: {len(event['completed'])} finished, {len(event['active'])} in progress"
    done = sum(1 for v in event.get("objectives", {}).values() if v == 0)
    extra = f" ({done}/{len(event['objectives'])} objectives done)" if kind == "quest_progress" else ""
    return f"{kind} {event['quest_id']}{extra}"


class _Tee:
    """Everything the program prints goes to its log file, and to a terminal too when it was started from one."""

    def __init__(self, *streams):
        self.streams = [s for s in streams if s]

    def write(self, text):
        for s in self.streams:
            try:
                s.write(text)
                s.flush()
            except (OSError, ValueError):
                pass
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False


def _quiet_start() -> None:
    """The packaged program has no console window. Its output goes to a log file in the user's own folder, and to the terminal when started from one."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return
    file = None
    try:
        path = helper_config.log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 512 * 1024:
            path.write_text("", encoding="utf-8")   # a small log: only what happened lately
        file = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        pass
    terminal = None
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):   # started from a terminal: show the output there as well
            terminal = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except Exception:   # noqa: BLE001
        pass
    sys.stdout = sys.stderr = _Tee(file, terminal)


def run(extensions=()) -> None:
    """What the packaged program starts: `main` with its problems shown in a window, since nobody can read a console that is not there.
    `extensions`: optional features another build adds (helper/extensions.py); the public program has none."""
    _quiet_start()
    try:
        main(extensions)
    except SystemExit as e:
        if isinstance(e.code, str):
            from kamakit.helper import app
            app.message_box(e.code, error=True)
        raise
    except Exception:   # noqa: BLE001
        import traceback
        text = traceback.format_exc()
        print(text, file=sys.stderr)
        if getattr(sys, "frozen", False):
            from kamakit.helper import app
            app.message_box(t("KamaKit Helper stopped because of an error. The details are in the log: {path}", path=helper_config.log_path()), error=True)
        raise


def main(extensions=()) -> None:
    p = argparse.ArgumentParser(prog="kamakit-helper", description=__doc__)
    p.add_argument("--dashboard", help=f"dashboard address (default {DASHBOARD}, or {SITE} once a token is saved)")
    p.add_argument("--token", help="your KamaKit token from the Account page: saved, so the next start needs no flags (also $KAMAKIT_TOKEN)")
    p.add_argument("--login", action="store_true", help="link this Helper to your KamaKit account in the browser (the packaged program does this by itself when no token is saved)")
    p.add_argument("--forget-token", action="store_true", help="delete the saved token and exit")
    p.add_argument("--replay", metavar="FILE", help="read a recording (capture record) instead of watching the network")
    p.add_argument("--dry-run", action="store_true", help="print the batches instead of sending them")
    p.add_argument("--trace", action="store_true", help="print one line per game message (name and size), to see what the game sends when you open a menu")
    p.add_argument("--version", default=GAME_VERSION, help=f"game build whose message keys to use (default {GAME_VERSION})")
    p.add_argument("--server", type=int, help="game server id (default: the one the game picks at login)")
    p.add_argument("--no-overlay", action="store_true", help="do not draw the on-screen guide (the quest page still updates)")
    p.add_argument("--window-title", help="the game window's title, if the guide cannot find the game (default: the window of dofus.exe)")
    p.add_argument("--no-tray", action="store_true", help="no notification-area icon (the program then has no way to quit except Ctrl+C in a terminal)")
    helper_extensions.add_arguments(extensions, p)
    p.add_argument("--demo", action="store_true", help="draw a sample panel and arrows over the whole screen (no game, no network), to see the look and try the calibration")
    args = p.parse_args()
    if args.forget_token:
        helper_config.forget()
        print("The saved token is deleted. Revoke it on your Account page too if it should stop working.")
        return
    saved = helper_config.load()
    from kamakit.helper.overlay import mapping
    i18n.load(mapping.load_config())   # the language chosen in Settings (Automatic until the account says its own: app.HelperApp)
    args.token = args.token or os.environ.get("KAMAKIT_TOKEN") or saved.get("token")
    live = not (args.demo or args.dry_run or args.replay)
    from kamakit.helper import app as helper_app
    from kamakit.helper import tray as helper_tray
    face = None   # the notification-area icon: how the packaged program talks to its user
    if live and helper_tray.available and not args.no_tray:
        if helper_app.already_running():
            helper_app.message_box(t("KamaKit Helper is already running: look for its icon in the notification area, next to the clock. To start another version, quit that one first: right-click its icon, then Quit KamaKit Helper."))
            return
        face = helper_app.HelperApp(args.dashboard or saved.get("url") or SITE, args.token, log=lambda m: print(m, file=sys.stderr),
                                    startup=helper_extensions.startup_offered(extensions))
        if not face.start():
            face = None   # no icon is no reason not to work
    if live and not args.token and (args.login or (getattr(sys, "frozen", False) and not args.dashboard)):
        from kamakit.helper import login
        base = args.dashboard or SITE
        if face:
            face.linking = True
            face.tray.refresh()
        try:
            args.token = login.link(base, log=lambda m: print(m, file=sys.stderr),
                                    announce=(lambda url, code: face.balloon(t("Link KamaKit Helper"), t("Your browser opened. Check that the code is {code}, then approve.", code=code))) if face else None)
        except login.LinkFailed as e:
            if face:
                face.linking = False
                helper_app.message_box(t("KamaKit Helper could not be linked: {reason}. Start it again to get a new code.", reason=e), error=True)
            p.error(f"could not link: {e}")
        finally:
            if face:
                face.linking = False
        args.dashboard = args.dashboard or SITE
        print("Linked.", file=sys.stderr)
        if face:
            face.base, face.token = args.dashboard.rstrip("/"), args.token
            face.balloon(t("KamaKit Helper is linked"), t("It runs from the icon next to the clock (right-click it for options). Now log in to your character in the game, or go back to the character list and choose it again."))
    args.dashboard = args.dashboard or (saved.get("url") or SITE if args.token else DASHBOARD)
    try:
        helper_config.check(args.dashboard, args.token)
    except ValueError as e:
        p.error(str(e))
    if args.token and args.token != saved.get("token") and live:
        print(f"Token saved to {helper_config.save(args.dashboard, args.token)}", file=sys.stderr)

    if args.demo:
        from kamakit.helper.model import DemoModel
        from kamakit.helper.overlay.window import OverlayWindow

        print("Demo: a sample guide over the whole screen. Ctrl+C in this window to stop.", file=sys.stderr)
        OverlayWindow(DemoModel(), demo=True, log=lambda m: print(m, file=sys.stderr)).run()
        return

    sender, clipq = None, None
    if args.dry_run:
        def deliver(batch):
            print(json.dumps(batch))
    else:
        from kamakit.helper.sender import Sender

        sender = Sender(args.dashboard, log=lambda m: print(m, file=sys.stderr), token=args.token, ping=not args.replay)
        deliver = sender.send
        if not args.replay:
            from kamakit.helper.clipqueue import ClipQueue

            clipq = ClipQueue(log=lambda m: print(m, file=sys.stderr))

            def deliver(batch, send=sender.send):   # the next name is copied before the batch is even queued
                try:
                    clipq.observe(batch)
                except Exception as e:   # never let the clipboard hold up what is sent
                    print(f"helper: clipboard follow failed ({e})", file=sys.stderr)
                send(batch)
    if args.server is not None and args.server <= 0:
        p.error("--server must be a positive server id")
    pipeline = Pipeline(deliver, args.version, log=lambda m: print(m, file=sys.stderr), trace=args.trace, server_id=args.server)
    if clipq:
        pipeline.on_action = clipq.act
    if sender:
        pipeline.on_status = sender.status
        from kamakit import __version__
        pipeline.on_report = lambda code, fields: sender.report({"code": code, "version": __version__, **fields})
    if face:
        face.attach(sender, pipeline)
    elif args.token and live:   # no icon to ask for it: the account's language is read here (the Helper's language when on Automatic)
        def learn_language(base=args.dashboard, token=args.token):
            from kamakit.helper import login
            i18n.set_account((login.me(base, token) or {}).get("lang"))
        threading.Thread(target=learn_language, daemon=True).start()

    if args.replay:
        from kamakit.protocol.recording import frames

        found, errors = frames(Path(args.replay))
        for fr in found:
            pipeline.frame(fr.payload, fr.outgoing, fr.ts)
        for e in errors:
            print("framing:", e, file=sys.stderr)
        if sender and not sender.flush():
            print("helper: the dashboard did not take everything; is it running?", file=sys.stderr)
        return

    from kamakit.helper.live import RawSniffer
    from kamakit.helper.overlay import winapi

    log = lambda m: print(m, file=sys.stderr)   # noqa: E731
    if not winapi.available:
        p.error("watching the game needs Windows (elsewhere, read a recording with --replay FILE)")
    print(f"Watching the game (tcp 5555, or 443 when the game server uses it); sending quest progress to {args.dashboard}.\n"
          "Started after logging in? Log out to the character list and choose the character again, so it sees who you are. "
          "Quests finished earlier and the first inventory are only seen at login (or when a window such as the marketplace re-sends the items).", file=sys.stderr)
    allowed = None
    if getattr(sys, "frozen", False):   # from the source the program would be python.exe: no rule for that
        from kamakit.helper import firewall
        allowed = firewall.allow(sys.executable, log)

    def on_hidden(hidden: bool) -> None:
        pipeline.replies_hidden(hidden)
        if hidden and face:
            face.balloon("KamaKit Helper", t("Your firewall or antivirus hides the game's replies from KamaKit Helper. Allow KamaKitHelper.exe in it, then log in to the game again."))
    sniffer = RawSniffer(pipeline.frame, log=log, report=pipeline.on_report, on_hidden=on_hidden, firewall=allowed)   # raw sockets, as administrator: nothing to install
    if args.no_overlay:
        sniffer.run()
        return
    from kamakit.helper.model import LiveModel
    from kamakit.helper.overlay.window import OverlayWindow

    model = LiveModel(pipeline, args.dashboard, log, token=args.token)
    model.clip = clipq
    if clipq:
        clipq.permit = model.clip_allowed   # item names are copied only while the game is in front (the quest guide has its own, stricter rule)
    if sender:
        sender.on_sent = model.refresh   # the panel follows a batch at once, not at the next poll
    model.start()
    sniffer.start()
    features = helper_extensions.start(extensions, pipeline, args.dashboard, args.token, log, args)
    if face:
        face.on_quit += [feature.stop for feature in features]   # quitting from the icon ends the process: the `finally` below is for the other ways out
    log("The on-screen guide appears over the game while a quest is watched (press the target button on a quest on kamakit.com).")
    try:
        window = OverlayWindow(model, args.window_title, log=log, features=features)
        if face:
            face.on_settings = window.open_settings   # the tray's Settings window is drawn on the overlay's thread
        window.run()
    finally:
        for feature in features:
            feature.stop()
        sniffer.stop()


if __name__ == "__main__":
    main()
