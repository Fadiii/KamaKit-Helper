"""What the on-screen guide reads: where the character is (from the game traffic) and the quest step to guide (from the dashboard)."""

import json
import threading
import time
import urllib.error

from kamakit.client.state import ACTOR_NPC
from kamakit.helper.overlay.guide import Arrow, Seen
from kamakit.helper import i18n, sender
from kamakit.helper.i18n import N_, t
from kamakit.quests import clipboard


POLL_S = 0.5   # longest wait between asking the dashboard for the guide; a batch the dashboard takes asks sooner (refresh)
RELOGIN_WARNING = N_("Please relogin to sync with KamaKit")
HIDDEN_WARNING = N_("A firewall or antivirus hides the game from KamaKit")


def warnings(status: dict) -> list[str]:
    """One warning while the Helper has missed the login: it knows neither the character nor the quest list (both come at login)."""
    if status.get("hidden"):   # logging in again would change nothing
        return [t(HIDDEN_WARNING)]
    return [] if status["character"] and status["quests"] else [t(RELOGIN_WARNING)]


class LiveModel:
    """`position()` comes from the traffic the Helper already decodes; `guide()` is the dashboard's answer, polled once a second."""

    def __init__(self, pipeline, dashboard_url: str, log=print, token: str | None = None):
        self.pipeline, self.base, self.log, self.token = pipeline, dashboard_url.rstrip("/"), log, token
        self.demo = False
        self._guide: dict | None = None
        self._warned = False
        self._copied_target: tuple | None = None
        self.auto_copy = True
        self._answered: int | None = None   # the quest whose switch question was answered here
        self._wake = threading.Event()
        self.clip = None   # helper/clipqueue.py: the item names to copy as lists are worked through
        self.overlay_visible = None   # the overlay window's answer: is it shown right now (helper/overlay/window.py). None: there is no overlay
        self.game_in_front = None     # the overlay window's answer: is the game in front. None: there is no overlay
        i18n.listeners.append(self._wake.set)   # another language: the guide is asked for again at once (the site answers in it)

    def position(self) -> tuple[int | None, int | None, tuple[Seen, ...]]:
        return self.pipeline.position()

    def perceptors(self) -> tuple[list[dict], float]:
        return self.pipeline.perceptors()

    def nodes(self):
        return self.pipeline.nodes()

    def travel_command(self, x: int, y: int, map_id: int | None = None) -> str:
        """What to type to get to x,y: `/travel x,y` (since build 3.8.2.5 the game takes the Zaaps on the way by itself)."""
        return f"/travel {x},{y}"

    def guide(self) -> dict | None:
        return self._guide

    def clip_allowed(self) -> bool:
        """Whether the Helper may copy the next item name of a list: while the game is in front (a closed Quest Tracker is no reason: the lists have
        nothing to do with it). Without an overlay there is nothing to be hidden, so yes."""
        if self.game_in_front is None:
            return True
        try:
            return bool(self.game_in_front())
        except Exception:   # noqa: BLE001 - asked from another thread while the window is still being made: not yet
            return False

    def overlay_shown(self) -> bool:
        """Whether the Helper may put anything on the clipboard by itself: only while its overlay is on screen (the game in front, the guide
        not hidden). Without an overlay (--no-overlay, no Windows) there is nothing to be hidden, so yes."""
        if self.overlay_visible is None:
            return True
        try:
            return bool(self.overlay_visible())
        except Exception:   # noqa: BLE001 - asked from another thread while the window is still being made: not shown yet
            return False

    def warnings(self) -> list[str]:
        """What the panel says is missing, as long as it is missing."""
        return warnings(self.pipeline.status())

    def start(self) -> None:
        threading.Thread(target=self._poll, daemon=True).start()

    def set_auto_copy(self, on: bool) -> None:
        """Whether a new step's /travel command is put on the clipboard by itself; switching it on copies the current step at the next poll."""
        self.auto_copy = on
        self._copied_target = None
        self._wake.set()

    def prompt(self) -> dict | None:
        """The question "switch to the quest you just started?", while the dashboard has one pending and it was not answered here."""
        pending = (self._guide or {}).get("prompt")
        return None if not pending or pending.get("quest") == self._answered else pending

    def answer_switch(self, yes: bool) -> None:
        pending = self.prompt()
        if not pending:
            return
        self._answered = pending["quest"]   # the popup goes away at once; the dashboard's answer follows
        def go():
            try:
                self._request("/api/quests/switch", {"switch": yes})
            except (urllib.error.URLError, OSError, ValueError) as e:
                self._answered = None
                self.log(f"helper: could not send the answer ({getattr(e, 'reason', e)})")
            self._wake.set()
        threading.Thread(target=go, daemon=True).start()

    def refresh(self) -> None:
        """Ask for the guide now (the dashboard just took a batch), instead of at the next poll."""
        self._wake.set()

    def watch_quest(self, character: int, quest: int, back: list[int]) -> None:
        """Watch another quest (a step's "Complete <quest>" link); `back` are the quests to return to, as the dashboard hands them back when it is done."""
        def go():
            try:
                self._request("/api/quests/track", {"target": "helper", "character": character, "quest": quest, "back": back})
                self._wake.set()
            except (urllib.error.URLError, OSError, ValueError) as e:
                self.log(f"helper: could not switch quest ({getattr(e, 'reason', e)})")
        threading.Thread(target=go, daemon=True).start()

    def stop_tracking(self) -> None:
        threading.Thread(target=self._request, args=("/api/quests/track", {"target": "helper"}), daemon=True).start()

    def _request(self, path: str, body: dict | None = None):
        """The site's answer, on a connection kept open for the calling thread: the guide is asked for twice a second, and a new
        connection each time cost a TLS handshake (two more round trips) every time (before 2026-12-02)."""
        error, answer = sender.request("GET" if body is None else "POST", self.base + path, body, timeout=3.0, token=self.token)
        if error is not None:
            raise OSError(error)
        return json.loads(answer)

    def _poll(self) -> None:
        while True:
            try:
                self._update_guide(self._request("/api/quests/guide"))
                self._warned = False
            except (urllib.error.URLError, OSError, ValueError) as e:
                if not self._warned:   # the dashboard may simply not be started yet
                    self.log(f"helper: guide not available from {self.base} ({getattr(e, 'reason', e)}); retrying")
                    self._warned = True
            self._wake.wait(POLL_S)
            self._wake.clear()

    def _update_guide(self, data: dict) -> None:
        """Copy on startup and target changes, without reclaiming the clipboard on every poll."""
        self._guide = data
        if self.clip:
            self.clip.enabled = self.auto_copy
            self.clip.adopt(data.get("clip"))
        guide, watched = data.get("guide") or {}, data.get("tracked") or {}
        current, command = guide.get("current") or {}, guide.get("command")
        if not current or not command or not self.auto_copy:
            self._copied_target = None
            return
        target = (watched.get("character"), watched.get("quest"), current.get("id"), current.get("map_id"), command)
        if target != self._copied_target:
            if not self.overlay_shown():   # hidden: the clipboard is not ours to touch, and a step that came meanwhile is not copied afterwards
                self._copied_target = target
                return
            if clipboard.copy_command(command):
                self._copied_target = target
                self.log(f"helper: copied {command}")


class DemoModel:
    """Fixed data for `--demo`: draws the panel and two arrows over the whole screen, to see the look and try the calibration."""

    demo = True
    demo_actors = (Seen(1, ACTOR_NPC, 250, 2885, "Fattumy"),)
    demo_arrows = (Arrow("npc", 250, "Fattumy"), Arrow("door", 326, "Use"), Arrow("edge", 559, "Exit", "right"))

    def position(self):
        return 1, 300, self.demo_actors

    def guide(self):
        steps = [("Talk to Ternette Nhin", "done", -1, -3), ("Talk to Frank B. Nhin", "done", 0, -3), ("Talk to Fattumy and ask about the old stories of the village", "now", 0, -3),
                 ("Talk to Kerub Captain", "wait", 0, -4), ("Read the notice board", "wait", None, None)]
        return {"tracked": {"character": 1, "quest": 1632}, "character": {"name": "Demo", "level": 3},
                "guide": {"quest": {"id": 1632, "name": "Village in the Clouds", "status": "doing"},
                          "steps": [{"id": i, "text": t, "mark": m, "x": x, "y": y} for i, (t, m, x, y) in enumerate(steps)],
                          "current": {"id": 2, "text": "Talk to Fattumy", "map_id": 1, "npc_id": 2885}}}

    def stop_tracking(self) -> None:
        pass

    def prompt(self):
        return None

    # --demo: two ash trees (one with a 12 % bonus), an oak the level-40 woodcutter cannot cut yet and a well, to see the resource highlight
    demo_gathering = {"skills": [{"id": 6, "job": 2, "item": 303, "level": 1}, {"id": 10, "job": 2, "item": 289, "level": 100},
                                 {"id": 102, "job": 0, "item": 311, "level": 1}],
                      "prices": {"303": 9, "289": 60, "311": 12}, "yields": {}, "fee": 0.02}

    def nodes(self):
        from kamakit.client.nodes import Node
        return [Node(1, 271, 6, True), Node(2, 299, 6, True, 12), Node(3, 356, 10, True), Node(4, 384, 102, True)], {2: 40}, 1, None

    def perceptors(self):   # --demo: two perceptors, to see Perceptor Watch
        return [{"id": "a", "map": 147852296, "x": -8, "y": -7, "pods": 7, "kamas": 2352}, {"id": "b", "map": 147852297, "x": -8, "y": -6, "pods": 667, "kamas": 187603}], 0.0

    def answer_switch(self, yes: bool) -> None:
        pass

    def warnings(self) -> list[str]:
        return []
