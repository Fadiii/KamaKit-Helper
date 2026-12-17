"""Link this Helper to a KamaKit account without copying a token (device pairing).

The Helper asks the site for a code, shows it and opens the page where the signed-in user approves it. While it waits it asks every
few seconds; when the user approves, the answer carries a new token, which the caller saves (helper/config.py).
"""

import json
import time
import urllib.error
import urllib.request
import webbrowser

from kamakit.helper import i18n
from kamakit.helper.i18n import t
from kamakit.helper.sender import HEADER


class LinkFailed(Exception):
    pass


def _post(url: str, body: dict | None = None, timeout: float = 10.0) -> dict:
    request = urllib.request.Request(url, json.dumps(body or {}).encode(), {"Content-Type": "application/json", HEADER: "1", **i18n.headers()}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read(500)).get("error")
        except ValueError:
            detail = None
        raise LinkFailed(detail or t("the site answered HTTP {code}", code=e.code)) from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise LinkFailed(t("cannot reach the site ({reason})", reason=getattr(e, "reason", e))) from None


def link(base: str, log=print, open_page=webbrowser.open, sleep=time.sleep, clock=time.monotonic, announce=None) -> str:
    """The new token. Raises LinkFailed if refused, expired or unreachable. `announce(url, code)` tells a user with no console where to look."""
    base = base.rstrip("/")
    start = _post(base + "/auth/device/start")
    log(f"To link this Helper to your KamaKit account, open {start['verification_url']}\n"
        f"and approve this code: {start['user_code']}")
    if announce:
        announce(start["verification_url"], start["user_code"])
    try:
        open_page(start["verification_url"])
    except Exception:   # noqa: BLE001 - no browser is no reason to stop: the address is on screen
        pass
    deadline = clock() + start["expires_in"]
    while clock() < deadline:
        sleep(start.get("interval", 3))
        answer = _post(base + "/auth/device/poll", {"device_code": start["device_code"]})
        status = answer.get("status")
        if status == "approved" and isinstance(answer.get("token"), str):
            return answer["token"]
        if status in ("denied", "expired", "error"):
            raise LinkFailed({"denied": t("you refused the link"), "expired": t("the code expired")}.get(status, answer.get("error") or t("the link failed")))
    raise LinkFailed(t("the code expired before it was approved"))


def me(base: str, token: str, timeout: float = 8.0) -> dict | None:
    """The account the token belongs to ({"id", "email", "role", "lang"}: lang is "en", "fr" or None), or None."""
    request = urllib.request.Request(base.rstrip("/") + "/api/me", headers={"Authorization": f"Bearer {token}", HEADER: "1", **i18n.headers()})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            answer = json.loads(response.read())
            return answer if isinstance(answer, dict) else None
    except (urllib.error.URLError, OSError, ValueError):
        return None
