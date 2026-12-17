"""Turn the official client's game traffic into structured quest events (for the capture tool).

`QuestTracker.feed(payload, outgoing)` takes one decoded frame and returns the events it caused, each a small dict:

  {"kind": "snapshot", "completed": [quest ids], "active": {quest id: {"step": id, "objectives": {objective id: 0|1}}}}
  {"kind": "quest_started", "quest_id": n}
  {"kind": "quest_progress", "quest_id": n, "step": id, "objectives": {objective id: 0|1}}
  {"kind": "quest_finished", "quest_id": n}
  {"kind": "wealth", ...}   what the character owns, see wealth/tracker.py
  {"kind": "crafted", "id", "item", "quantity"}   confirmed workbench output, see helper/crafting.py
  {"kind": "crushing", "id", "item", "quantity", "before", "after", "runes", "method", "focus"}   see helper/crushing.py
  {"kind": "lots", "item", "prices": {lot size: price or null}}   the cheapest marketplace lots the player sees, see helper/lots.py
  {"kind": "mm_bought" | "mm_listed" | "mm_sold" | "mm_listings" | "mm_sales", ...}   the player's own marketplace trading, see helper/trades.py
  {"kind": "price_history", "item", "recent": [[time, quantity, price]], "daily": [[...]]}   an item's sales history window, see helper/history.py
  {"kind": "achievements", "done": {id: when}, "unclaimed": [ids]}   the login list of completed achievements (quests/achievements.py)
  {"kind": "achievement_done", "id": n, "when": t}   one achievement just completed (the game says so at once, no need to wait for the next login)
  {"kind": "achievement_claimed", "id": n}
  {"kind": "achievement_progress", "achievements": {id: {objective id: [value, max]}}}   how far unfinished achievements are, as the game
      lists them when the player opens the achievements window or one of its categories (value = max: that objective is done)
  {"kind": "fight", "id", "seconds", "map", "level"}   a won fight: seconds from the end of placement to the results (Farm page, see dashboard/farmsettings.py)
  {"kind": "averages", "prices": {item id: price}}   the game's average price of every traded item (~8,800), sent at login

Objective value 1 = not done yet, 0 = done (the `icj` entry lacks field 1; protobuf omits a zero). An objective the quest has
not revealed yet is not listed at all. Message layouts: docs/prototype/incarnam-observations.md and the notes in protocol/messages.py.

ASSUMPTION, from two login captures only: `ica` field 5 entries `{1: 1, 2: quest id}` are the character's FINISHED quests (a
character who had finished "All the Answers" carried 1631 there while "Village in the Clouds" was in field 6, matching the
journal). Not yet confirmed against a journal with a long finished list.
"""

import time

from kamakit.client.state import GameState, get
from kamakit.protocol.messages import GameMessage, Messages, scan_fields
from kamakit.wealth.tracker import Wealth
from kamakit.helper.crushing import CrushTracker
from kamakit.helper.crafting import craft_observation
from kamakit.helper.lots import LotTracker
from kamakit.helper.trades import TradeTracker
from kamakit.helper.history import HistoryTracker

DEFAULT_VERSION = "3.7.12.12"   # the build the readers were written for (tests use its messages)
GAME_VERSION = "3.8.4.9"        # the build the Helper reads by default: the current game (protocol/messages.py REGISTRY)


class QuestTracker:
    def __init__(self, game_version: str = DEFAULT_VERSION):
        self.messages = Messages(game_version)
        self.state = GameState(clock=time.monotonic)
        self.finished: set[int] = set()          # quests finished, from the login list and `ibc`
        self._last: dict[int, tuple] = {}        # quest id -> what we last reported, so a repeated refresh sends nothing
        self.unknown_character_events = 0        # events dropped because we do not know whose they are
        self.quests_synced = False               # the login quest list was seen: before it, finished quests and old progress are unknown
        self.wealth = Wealth()                   # the bank, and the snapshots of what the character owns
        self.crushing = CrushTracker()
        self.lots = LotTracker()
        self.trades = TradeTracker()
        self.history = HistoryTracker()
        self._elements_sent: set[int] = set()    # maps whose interactive elements went to the site this session
        self.map_id: int | None = None           # the map the character is on, from `current_map` (for the on-screen guide)
        self.zone_bonuses: dict | None = None
        self._averages_pending = False           # the login's average prices arrived and are not sent yet
        self._fight: dict | None = None          # the fight we joined: id, the map before it, our level, when placement ended
        self._at = 0.0                           # when the message being read was seen
        self._job_levels: dict | None = None     # the professions' levels as of the last `jobs` message, to see a level up
        self.actions: list[dict] = []            # what the player asked for in a marketplace, for the Helper's clipboard (see _act)
        self.perceptors: list[dict] = []         # the character's perceptors as of the last alliance window (Perceptor Watch, client/perceptors.py)
        self.perceptors_at = 0.0
        from kamakit.client.nodes import Nodes
        self.nodes = Nodes()                     # the resource nodes of the map and which are ready (the Helper's resource highlight)
        self.messages_seen = 0                   # game messages read, and how many of them this build's table names:
        self.messages_named = 0                  # almost none named means the game was updated (see `unreadable`)

    @property
    def unreadable(self) -> bool:
        """The game is there but its messages are not this build's: after an update every message type has a new name, so few or
        none are recognised (in the recordings of a known build, 37 % or more of the first 60 are)."""
        return self.state.character_id is None and self.messages_seen >= 100 and self.messages_named < 0.15 * self.messages_seen

    @property
    def character(self) -> dict | None:
        s = self.state
        if s.character_id is None:
            return None
        # the character list names us at login; the map's actor list does later, if the tool joined after the list
        return {"id": s.character_id, "name": s.name or s.name_of(s.character_id), "level": s.level, "class_id": s.class_id,
                **({"prospecting": s.prospecting} if s.prospecting is not None else {}),
                **({"wisdom": s.wisdom} if s.wisdom is not None else {})}

    def feed(self, payload: bytes, outgoing: bool, at: float | None = None) -> list[dict]:
        msg = self.messages.parse(payload)
        if msg is not None and msg.key:
            self.messages_seen += 1
            self.messages_named += msg.name is not None
        if msg is None or msg.name is None:
            return []
        observed_at = time.time() if at is None else at
        self._at = observed_at
        if not outgoing and msg.name == "zone_bonuses":
            from kamakit.client.mapinfo import read_zone_bonuses
            self.zone_bonuses = read_zone_bonuses(msg, observed_at)
        crushes = self.crushing.feed(msg, outgoing, self.state, observed_at)
        if outgoing:
            self._sent(msg)
            self.wealth.sent(msg, observed_at)
            self._act(msg)
            return []
        if not self.wealth.intercept(msg, self.state):
            self.state.apply(msg)
        if msg.name == "current_map" and isinstance(get(msg.body, 1), int):
            self.map_id = get(msg.body, 1)
        if msg.name in ("current_map", "map_complementary", "interactive_used"):
            self.nodes.feed(msg, self.map_id)
        if msg.name == "alliance_perceptors":   # local to the Helper: the overlay shows it, the site is sent nothing
            from kamakit.client.perceptors import read_perceptors
            self.perceptors, self.perceptors_at = read_perceptors(msg.body, self.state.character_id), observed_at
        handler = getattr(self, "_on_" + msg.name, None)
        events = crushes + (handler(msg) if handler else [])
        crafted = craft_observation(msg, observed_at)
        if crafted:
            events.append(crafted)
        if msg.name == "map_complementary" and self.map_id is not None and self.map_id not in self._elements_sent:
            from kamakit.client.mapinfo import MAX_ELEMENTS, read_elements
            elements = read_elements(msg)[:MAX_ELEMENTS]
            if elements:
                self._elements_sent.add(self.map_id)   # a map's elements are the same every time: once a session is enough
                events.append({"kind": "map_elements", "map": self.map_id, "elements": elements})
        lots = self.lots.feed(msg, outgoing)
        if lots:
            events.append(lots)
        events.extend(self.trades.feed(msg, observed_at))
        history = self.history.feed(msg, outgoing)
        if history:
            events.append(history)
        if msg.name == "average_prices" and self.state.average_prices:
            self._averages_pending = True
        if self._averages_pending and self.state.character_id is not None:   # the list may come before we know whose server it is
            self._averages_pending = False
            events.append({"kind": "averages", "prices": {str(i): p for i, p in self.state.average_prices.items() if p}})
        wealth = self.wealth.snapshot(self.state, time.time() if at is None else at,
                                     immediate=msg.name in {"inventory", "item_added", "item_removed", "item_quantity", "item_crafted", "bank_contents", "bank_kamas_update", "trade_closed"}
                                     or (msg.name == "jobs" and self._levels_changed())   # a level up reaches the site at once, XP alone waits for the usual interval
                                     or (msg.name == "kamas_update" and self.wealth.bank_kamas is not None))
        if wealth:
            events.append(wealth)
        if events and self.state.character_id is None:
            self.unknown_character_events += len(events)   # the tool started after the character was chosen: the player must log in again
            return []
        return events

    def _act(self, msg: GameMessage) -> None:
        """What the player just asked the game to do in a marketplace, kept for the Helper only (never sent to the site): the clipboard moves
        on to the next item of a list at the request, a server round trip (130 ms) before the game's answer."""
        if len(self.actions) > 200:   # nobody took them (a tool that only reads the traffic): keep the latest
            del self.actions[:100]
        if msg.name == "market_item":   # {1: item, 2: 1} opens an item, {1: item} closes it
            body = dict(scan_fields(msg.raw_body))
            if isinstance(body.get(1), int):
                self.actions.append({"action": "market_open", "item": body[1]} if body.get(2) == 1 else {"action": "market_close", "item": body[1]})
        elif msg.name == "market_buy":   # {1: lots' quantity, 3: listing, 5: price}
            body = dict(scan_fields(msg.raw_body))
            if type(body.get(1)) is int and body[1] > 0:
                self.actions.append({"action": "market_buy", "quantity": body[1]})
        elif msg.name == "dialog_leave":
            self.actions.append({"action": "leave"})

    def _levels_changed(self) -> bool:
        levels = {j: job.level for j, job in self.state.jobs.items()}
        changed = self._job_levels is not None and levels != self._job_levels
        self._job_levels = levels
        return changed

    def _sent(self, msg: GameMessage) -> None:
        # Our own pick says who we are, even when the list came first and named another character.
        if msg.name in ("character_select", "character_select_new") and isinstance(get(msg.body, 1), int):
            self.state.use_character(get(msg.body, 1))
            self.state.inventory, self.state.kamas, self.state.zaaps = {}, None, None   # the next list is this character's
            self.wealth.reset()
            self.zone_bonuses = None
            self.perceptors = []   # another character's: shown again when its alliance window opens
            self.quests_synced = False

    @property
    def place_id(self) -> int | None:
        """The map the character is on for the site (the Map page): during a fight, the map it was on before, not the fight's own."""
        fight = self._fight
        return fight["map"] if fight is not None and type(fight["map"]) is int else self.map_id

    def _active(self) -> dict[int, dict]:
        return {q: {"step": d.step_id, "objectives": dict(d.objectives)} for q, d in self.state.quest_details.items()
                if q not in self.finished}

    # Fights: how long the monsters took to kill. Placement is left out, and so is the time spent finding a group or walking.
    def _on_fight_joined(self, msg: GameMessage) -> list[dict]:
        self._fight = {"id": get(msg.body, 7), "map": self.map_id, "level": self.state.level, "started": None}   # the map message of the fight itself comes after this
        return []

    def _on_fight_started(self, msg: GameMessage) -> list[dict]:
        if self._fight is not None:
            self._fight["started"] = self._at
        return []

    def _on_fight_ended(self, msg: GameMessage) -> list[dict]:
        fight, self._fight = self._fight, None
        if fight is None or fight["started"] is None or self.state.last_fight_outcome != "victory":
            return []   # joined too late to time it, or not a win: no kill time to learn from
        seconds = self._at - fight["started"]
        if not 3 <= seconds <= 3600 or type(fight["map"]) is not int or type(fight["level"]) is not int or type(fight["id"]) is not int:
            return []
        return [{"kind": "fight", "id": f"{fight['id']}-{int(fight['started'])}", "seconds": round(seconds, 1), "map": fight["map"], "level": fight["level"]}]

    def _on_quest_list(self, msg: GameMessage) -> list[dict]:
        self.finished = {get(entry, 2) for number, entry in msg.body if number == 5 and isinstance(get(entry, 2), int)}
        self.quests_synced = True
        active = self._active()
        for quest_id, detail in active.items():
            self._last[quest_id] = (detail["step"], tuple(sorted(detail["objectives"].items())))
        return [{"kind": "snapshot", "completed": sorted(self.finished), "active": active}]

    def _on_achievements(self, msg: GameMessage) -> list[dict]:   # GameState has just read the list
        s = self.state
        return [{"kind": "achievements", "done": {str(a): when for a, when in s.achievements_done.items()}, "unclaimed": sorted(s.achievements_unclaimed)}]

    def _on_achievement_completed(self, msg: GameMessage) -> list[dict]:   # GameState has just recorded it
        entry = get(msg.body, 3)
        achievement_id = get(entry, 1)
        if not isinstance(achievement_id, int):
            return []
        when = get(entry, 2)
        return [{"kind": "achievement_done", "id": achievement_id, "when": when if isinstance(when, int) else 0}]

    def _on_achievement_claimed(self, msg: GameMessage) -> list[dict]:
        achievement_id = get(msg.body, 1)
        return [{"kind": "achievement_claimed", "id": achievement_id}] if get(msg.body, 3) == 1 and isinstance(achievement_id, int) else []

    def _on_achievement_details(self, msg: GameMessage) -> list[dict]:
        """A category of the achievements window, as the game answers the player opening it: entries `1 {1: achievement, 2 {1: value,
        2: max, 3: objective id}...}`. A finished objective carries no value. Achievements with nothing left to do are not reported:
        the completed list has them. Read from the bytes: the decoder guesses at nested data."""
        found = {}
        for number, entry in scan_fields(msg.raw_body):
            if number != 1 or not isinstance(entry, (bytes, bytearray)):
                continue
            achievement, objectives = None, {}
            for n, value in scan_fields(entry):
                if n == 1 and isinstance(value, int):
                    achievement = value
                elif n == 2 and isinstance(value, (bytes, bytearray)):
                    o = dict(scan_fields(value))
                    if isinstance(o.get(3), int) and isinstance(o.get(2), int) and isinstance(o.get(1, 0), int):
                        objectives[str(o[3])] = [min(o[1], o[2]) if 1 in o else o[2], o[2]]
            if achievement is not None and any(v < top for v, top in objectives.values()):
                found[str(achievement)] = objectives
        return [{"kind": "achievement_progress", "achievements": found}] if found else []

    _on_achievement_overview = _on_achievement_details   # the window's first page: the same entries

    def _on_quest_started(self, msg: GameMessage) -> list[dict]:
        quest_id = get(msg.body, 1)
        if not isinstance(quest_id, int):
            return []
        self.finished.discard(quest_id)
        self._last.pop(quest_id, None)
        return [{"kind": "quest_started", "quest_id": quest_id}]

    def _on_quest_details(self, msg: GameMessage) -> list[dict]:
        quest_id = get(get(msg.body, 1), 1)
        detail = self.state.quest_details.get(quest_id)
        if detail is None or quest_id in self.finished:   # the game re-sends the details of a quest a second after it ends: not news
            return []
        signature = (detail.step_id, tuple(sorted(detail.objectives.items())))
        if self._last.get(quest_id) == signature:
            return []
        self._last[quest_id] = signature
        return [{"kind": "quest_progress", "quest_id": quest_id, "step": detail.step_id, "objectives": dict(detail.objectives)}]

    def _on_quest_finished(self, msg: GameMessage) -> list[dict]:
        quest_id = get(msg.body, 1)
        if not isinstance(quest_id, int):
            return []
        self.finished.add(quest_id)
        self._last.pop(quest_id, None)
        return [{"kind": "quest_finished", "quest_id": quest_id}]
