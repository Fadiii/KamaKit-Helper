"""What we know about the character, built from the server's messages (build 3.7.12.12).

Feed every message the server sends to `GameState.apply`, and every action we send to `apply_sent`. Field layouts are
in docs/prototype/state-and-actions.md. Anything marked ASSUMPTION is inferred from one recording and not yet confirmed.
"""

import time
from datetime import datetime, timezone
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from kamakit.protocol.messages import GameMessage, _scan_len, scan_fields, unpack_varints
from kamakit.protocol.rawdecode import decode
from kamakit.pathing.geometry import CELL_COUNT

ATTRIBUTE_IDS = {"strength": 10, "vitality": 11, "wisdom": 12, "chance": 13, "agility": 14, "intelligence": 15}
STATS_POINTS_ID = 3   # unspent attribute points ("Characteristic Points")
# A login sends the stats twice: the first message holds only what was bought (everything else reads 0), the second adds gear, class
# and the rest (recordings of 2026-10-24: chance 213 bought, then 171 + 213). Both are the starting point; changes count after them.
LOGIN_STATS_MESSAGES = 2
ENERGY_ID, MAX_ENERGY_ID = 29, 47   # entries `1 {2: id, 3: {2: value}}`; the first message of a login carries 29 with an empty `3`
BAG = 63            # item position of an unequipped inventory item
MONSTER = -1        # fighter id the server uses for monsters in turn messages
FIGHT_STAT_IDS = frozenset((1, 23, 10, 13, 14, 15, 16, 19, 25, 33, 34, 35, 36, 37, 78, 79,
                            54, 55, 56, 57, 58, 84, 85, 86, 87, 88, 89, 90, 91, 92))
FIGHT_JOINABLE_S = 45.0   # placement lasts ~28 s; a leader's fight older than this is no longer something to join
TRADE_SETTLE_S = 3.0   # the trade's accept button unlocks this long after the last change (told by the player)


def signed(value):
    return value - (1 << 64) if isinstance(value, int) and value >= 1 << 63 else value


def get(fields, *path):
    """First value found by descending field numbers, or None. Repeated fields: use `all_of`."""
    for number in path:
        if not isinstance(fields, list):
            return None
        fields = next((v for n, v in fields if n == number), None)
        if fields is None:
            return None
    return fields


def all_of(fields, number) -> list:
    return [v for n, v in fields if n == number] if isinstance(fields, list) else []


@dataclass
class Change:
    """One update to what we own or how far we have come, with the values before and after."""
    kind: str                 # item_added | item_removed | item_changed | item_moved | kamas | xp | level | pods | achievement
    #                           | attribute (invested points of `label`) | points (unspent attribute points) | energy
    item_id: int | None = None
    uid: int | None = None
    old: int | None = None    # quantity before (items) or the previous total
    new: int | None = None    # quantity after, or the new total
    at: float = 0.0
    label: str | None = None  # which attribute, for kind "attribute"

    @property
    def delta(self) -> int:
        return (self.new or 0) - (self.old or 0)


@dataclass(frozen=True)
class Attribute:
    other: int    # gear, scrolls, the class: not bought with attribute points
    bought: int   # bought with attribute points: this is what sets the price of the next one

    @property
    def total(self) -> int:
        return self.other + self.bought


@dataclass
class Item:
    uid: int
    gid: int            # item id in the game data
    quantity: int
    position: int       # BAG = unequipped


@dataclass
class QuestDetails:
    step_id: int | None
    # Raw status values: absent is represented as 0, as observed in one quest.
    objectives: dict[int, int]


@dataclass
class Job:
    level: int
    xp: int
    xp_level_start: int
    xp_next_level: int


@dataclass
class MemberFight:
    """A group member who entered a fight (server message `iia`)."""
    fight_id: int
    member_id: int
    member_name: str
    map_id: int
    party_id: int
    seen_at: float = 0.0


@dataclass
class Loot:
    """What one fight gave us: from the results message (`jwp`), our own block."""
    items: list[tuple[int, int]]   # (item id, quantity)
    kamas: int
    xp: int = 0                    # experience gained in the fight


@dataclass
class CharacterEntry:
    id: int
    name: str
    level: int | None
    breed_id: int | None


@dataclass
class Invite:
    party_id: int
    from_name: str
    from_id: int
    received_at: float


@dataclass
class Group:
    party_id: int
    leader_id: int
    members: dict[int, str]   # character id -> name


@dataclass
class Trade:
    partner_id: int
    offered: dict[int, Item] = field(default_factory=dict)   # what we put in, by uid
    received: dict[int, Item] = field(default_factory=dict)  # what the partner put in, by their uid
    ready: set[int] = field(default_factory=set)             # character ids whose acceptance stands
    last_change: float = 0.0
    version: int = 0                                         # changes to the window so far: an acceptance names it
    our_accepts: int = 0                                     # acceptances of ours the server confirmed (a withdrawal may follow at once)


@dataclass
class TradeRequest:
    from_id: int
    received_at: float


# What an actor of the map's list is: the sub-field of its `3/1` that is present (recording of 2026-10-25, map 88212247)
ACTOR_PLAYER, ACTOR_NPC, ACTOR_MONSTERS = 3, 4, 5


@dataclass
class Actor:
    """Someone on our map, from its actor list `jnj`: `3 {1: actor id, 2: {3: cell, 4: direction}, 3: {1: {3: player {5: name}
    | 4: NPC {7: NPC id in the game data} | 5: monster group}, 2: look}}`."""
    id: int
    cell: int | None
    name: str | None            # players only
    kind: int | None            # ACTOR_PLAYER, ACTOR_NPC, ACTOR_MONSTERS, or another number not mapped yet
    npc: int | None = None      # an NPC's id in the game data (the Kanojedo Guard's actor -20000 is NPC 7816)
    monster_count: int | None = None
    monster_level: int | None = None  # only known for a confirmed single-monster group
    monster_id: int | None = None     # leader species, when the map packet identifies it


@dataclass(frozen=True)
class FightDamage:
    source_id: int
    target_id: int
    amount: int
    action_id: int


@dataclass(frozen=True)
class FightCast:
    source_id: int
    spell_id: int
    target_cell: int
    target_id: int | None


@dataclass(frozen=True)
class FightSpellModifier:
    spell_id: int
    fields: tuple[tuple[int, int], ...]  # raw lac values; meanings not yet established


def _read_fight_spell_modifier(entry) -> FightSpellModifier | None:
    if not isinstance(entry, list):
        return None
    spell_id = get(entry, 1)
    if (type(spell_id) is not int or spell_id <= 0
            or any(type(n) is not int or n not in range(1, 7) or type(v) is not int for n, v in entry)
            or len({n for n, _ in entry}) != len(entry)):
        return None
    return FightSpellModifier(spell_id, tuple((n, signed(v)) for n, v in entry))


def _single_monster_info(info):
    """Read the observed solo group shape; unfamiliar or incomplete shapes remain unknown."""
    group = get(info, ACTOR_MONSTERS, 6)
    if not isinstance(group, list) or any(n not in (3, 4) for n, _ in group):
        return None, None, None
    leaders, others = all_of(group, 4), all_of(group, 3)
    if len(leaders) != 1:
        return None, None, None
    leader = leaders[0]
    level, monster_id = get(leader, 4), get(leader, 5)
    if type(monster_id) is not int or monster_id < 1:
        return None, None, None
    if others or type(level) is not int or level < 1:
        return None, None, monster_id
    return 1, level, monster_id


def _fight_resource_value(entry):
    """Read supported stat totals from the client's three stat wrappers."""
    detailed, simple, components = get(entry, 1), get(entry, 3), get(entry, 5)
    if sum(value is not None for value in (detailed, simple, components)) != 1:
        return None
    if detailed == b"":
        detailed = []
    if simple == b"":
        simple = []
    # The schema-less decoder can mistake a nested message for printable text.
    if isinstance(components, str):
        components = decode(components.encode("utf-8"))
    elif isinstance(components, bytes):
        components = decode(components)
    if isinstance(detailed, list):
        if any(n not in range(1, 8) or type(v) is not int for n, v in detailed):
            return None
        # EntityUsableStat sums fields 1–6; field 7 is a separate used counter.
        return sum(signed(get(detailed, n) or 0) for n in range(1, 7))
    if isinstance(simple, list):
        value = get(simple, 2)
        if any(n != 2 or type(v) is not int for n, v in simple):
            return None
        return signed(value or 0)
    if isinstance(components, list):
        # lgi: field 6 is an enum, not a contribution to EntityDetailedStat.
        # Its constructor sums fields 7, 3, 5, 4, 2 and 1.
        if (any(n not in range(1, 8) or type(v) is not int for n, v in components)
                or len({n for n, _ in components}) != len(components)
                or (get(components, 6) or 0) not in range(5)):
            return None
        return sum(signed(get(components, n) or 0) for n in (1, 2, 3, 4, 5, 7))
    return None


@dataclass
class Dialog:
    npc_id: int | None                                  # the NPC's actor id on the map
    npc: int | None = None                              # its id in the game data, when the map's actor list said
    question: int | None = None                         # the NPC's message id
    replies: list[int] = field(default_factory=list)    # reply ids we may choose from, in the order the game shows them


def parse_item(entry) -> Item | None:
    """An inventory entry: {1: {3: quantity, 4: item id, 5: uid}, 4: position}."""
    obj = get(entry, 1)
    if not isinstance(obj, list) or get(obj, 4) is None or get(obj, 5) is None:
        return None
    return Item(uid=get(obj, 5), gid=get(obj, 4), quantity=get(obj, 3) or 1, position=get(entry, 4) or 0)


class GameState:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.character_id: int | None = None
        self.name: str | None = None
        self.level: int | None = None
        self.class_id: int | None = None
        self.random_name: str | None = None
        self.characters: list[CharacterEntry] = []   # the account's characters on the server we connected to
        self.kamas: int | None = None
        self.xp: int | None = None                  # experience points in total
        self.xp_level_start: int | None = None      # total at the start of our level
        self.xp_next_level: int | None = None       # total needed for the next level
        self.pods_used: int | None = None
        self.pods_max: int | None = None
        self.started_quests: set[int] = set()  # observed during this session, not a complete login inventory
        self.quest_details: dict[int, QuestDetails] = {}
        self.quest_detail_seq: dict[int, int] = {}
        self.quest_updates: set[int] = set()  # detail refresh needed; does not predict the new status
        self.finished_quests: set[int] = set()
        self.jobs: dict[int, Job] = {}              # profession id -> level and experience
        self.inventory: dict[int, Item] = {}        # by uid
        self.players: dict[int, str] = {}           # character id -> name, learned from friends, invites and groups
        self.actors: dict[int, Actor] = {}          # who is on our map, by actor id (from the map's actor list)
        self.dialog: Dialog | None = None           # the NPC dialogue we are in
        self.dialog_seq = 0                         # counts the NPC's questions, so a reply knows when the next one came
        self.talking_to: int | None = None          # the NPC we last asked to talk to
        self.pending_invites: dict[int, Invite] = {}   # party id -> invite
        self.group: Group | None = None
        # Following (2026-10-24 recording): `ihi` registers us with the server, `ikr` cancels it. While registered, the server
        # pushes the leader's position every time they move, and the CLIENT must walk there. The game's auto-follow
        # switch is the client's own setting; only the registration is visible here.
        self.following = False
        self.followed_id: int | None = None
        self.followed_cell: int | None = None
        self.followed_map: int | None = None
        self.leader_seq = 0                      # counts position pushes, so a follower knows when there is a new one
        self.trade_request: TradeRequest | None = None
        self.trade: Trade | None = None
        self.trades_closed = 0                      # counts closed trade windows, so a waiter knows when one closed
        self.last_trade: Trade | None = None        # the last closed window, as it was
        self.last_trade_completed = False           # whether it went through (False: cancelled)
        self.in_fight = False
        self.my_turn = False
        self.ready = False                          # we pressed ready during fight placement and the server agreed
        self.round = 0
        self.my_turn_ends = 0                       # how many times the SERVER ended a turn of ours (sending an end-turn only flips my_turn)
        self.fight_id: int | None = None
        self.fight_group_id: int | None = None  # group identified by the observed fight-join event
        self.last_fight_outcome: str | None = None  # victory or defeat when result identifies our fighter
        self.fight_positions: dict[int, int] = {}
        self.fight_resources: dict[int, dict[int, int]] = {}  # fighter -> stat id (1 AP, 23 MP) -> observed total
        self.fight_stats: dict[int, dict[int, int]] = {}  # supported stat IDs with readable simple/detailed values
        self.fight_health_snapshot: dict[int, int] = {}  # server-reported HP, invalidated by fight actions
        self.fight_health_estimate: dict[int, int] = {}  # tentative replay from reported HP and supported actions
        self.fight_damage: list[FightDamage] = []
        self.fight_casts: list[FightCast] = []
        # All observed cast events within our current explicitly observed turn.
        # None means the turn boundary or event data is uncertain.
        self.fight_turn_casts: list[FightCast] | None = None
        self.fight_spell_bar: dict[int, int] = {}  # observed slot -> spell id; ranks remain unknown
        self.fight_spell_modifier_events: deque[FightSpellModifier] = deque(maxlen=500)
        self.fight_spell_modifiers_known = False  # complete supported juf snapshot and subsequent updates
        self.fight_observed_ranks: dict[int, int] = {}  # spell id -> rank ID reported by a server cast
        self.fight_dead: set[int] = set()
        self.fight_start_cells: tuple[frozenset[int], frozenset[int]] | None = None
        self.fight_turn_order: list[int] = []
        self.fight_active_fighter: int | None = None
        self.member_fights: dict[int, MemberFight] = {}   # group member id -> the fight they are in
        self.last_loot: Loot | None = None
        self.loot_history: list[Loot] = []
        self.characteristics: dict[int, tuple[int, int]] = {}   # id -> (invested, bonus), from the stats message
        self.unspent_points: int | None = None                  # attribute points waiting to be spent
        self.subscription_end: datetime | None = None           # from the connection server's reply (see login.parse_subscription_end)
        self.average_prices: dict[int, int] = {}                # item id -> average market price, from the login message
        self._stats_messages = 0                                # how many stats messages came (the first two are the login's)
        self.energy: int | None = None                          # energy points (9051 and 10000 seen), of `energy_max`
        self.energy_max: int | None = None
        self.achievements_claimed: list[int] = []
        self.achievements_completed = 0                     # how many achievements the login list held
        self.achievements_unclaimed: list[int] = []         # completed, reward not claimed yet
        self.achievements_done: dict[int, int] = {}         # every completed achievement the login list held: id -> when (as the server sent it)
        self.zaaps: set[int] | None = None                  # map ids of the Zaaps the character has discovered (login list `hgw`; a Zaap menu refreshes it); None = not seen
        self.last_xp_gain = 0                               # the last "you gained N experience" notification
        self.changes: deque[Change] = deque(maxlen=500)     # recent updates, newest last
        self.on_change: Callable[[Change], None] | None = None

    # ----------------------------------------------------------------- server -> us

    def apply(self, msg: GameMessage) -> None:
        if msg.name == "characteristics":
            self._read_characteristics(msg.raw_body)
        elif msg.name == "achievements":
            self._read_achievements(msg.raw_body)
        elif msg.name == "average_prices":
            self._read_prices(msg.raw_body)
        elif msg.name == "known_zaaps":
            self._read_zaaps(msg.raw_body)
        elif msg.name == "teleport_destinations":
            self._read_zaap_menu(msg.raw_body)
        elif msg.name == "achievement_completed":
            self._on_achievement_completed(msg.body)
        elif msg.name == "movement":
            actor_id = signed(msg.field(4))
            actor = self.actors.get(actor_id)
            keys = msg.packed(1)
            cell = keys[-1] & 0xFFF if keys else None
            cell = cell if cell is not None and cell < CELL_COUNT else None
            if actor is not None:
                actor.cell = cell
            if self.in_fight and actor_id in self.fight_positions:
                if cell is None:
                    self.fight_positions.pop(actor_id, None)
                else:
                    self.fight_positions[actor_id] = cell
        elif msg.name == "fight_start_cells" and self.in_fight:
            self._read_fight_start_cells(msg.raw_body)
        handler = getattr(self, "_on_" + (msg.name or ""), None)
        if handler:
            handler(msg.body)

    def _on_quest_list(self, body):
        # A login capture contains multiple field-6 entries in the same shape as icj details.
        # Do not classify the other list fields until their meanings have been verified.
        for entry in all_of(body, 6):
            self._on_quest_details([(1, entry)])

    def _on_quest_started(self, body):
        quest_id = get(body, 1)
        if isinstance(quest_id, int):
            self.started_quests.add(quest_id)
            self.finished_quests.discard(quest_id)
            self.quest_updates.add(quest_id)

    def _on_quest_details(self, body):
        entry = get(body, 1)
        quest_id, step = get(entry, 1), get(entry, 3)
        if not isinstance(quest_id, int) or not isinstance(step, list):
            return
        objectives = {}
        for objective in all_of(step, 3):
            objective_id = get(objective, 4)
            status = get(objective, 1)
            if isinstance(objective_id, int) and (status is None or isinstance(status, int)):
                objectives[objective_id] = 0 if status is None else status
        self.quest_details[quest_id] = QuestDetails(get(step, 1), objectives)
        self.quest_detail_seq[quest_id] = self.quest_detail_seq.get(quest_id, 0) + 1
        self.quest_updates.discard(quest_id)

    def _on_quest_objective_update(self, body):
        quest_id = get(body, 2)
        if isinstance(quest_id, int):
            self.quest_updates.add(quest_id)

    def _on_quest_finished(self, body):
        quest_id = get(body, 1)
        if isinstance(quest_id, int):
            self.finished_quests.add(quest_id)
            self.quest_updates.discard(quest_id)

    def _on_random_name(self, body):
        name = get(body, 1)
        if isinstance(name, str) and name:
            self.random_name = name

    def _on_character_list(self, body):
        # One `2 {3: id, 4: {3: level, 5: {3: breed}, 6: name}}` per character (several are assumed to repeat field 2:
        # only one character has been recorded).
        self.characters = []
        for number, entry in body:
            if number == 2 and isinstance(entry, list) and get(entry, 3) is not None:
                self.characters.append(CharacterEntry(get(entry, 3), get(entry, 4, 6), get(entry, 4, 3), get(entry, 4, 5, 3)))
        chosen = next((c for c in self.characters if c.id == self.character_id), None) or (self.characters[0] if self.characters else None)
        if chosen and (self.character_id is None or chosen.id == self.character_id):
            self.use_character(chosen.id)

    def use_character(self, character_id: int) -> None:
        """Take name, level and class from the listed character with this id (and make it ours)."""
        entry = next((c for c in self.characters if c.id == character_id), None)
        self.character_id = character_id
        if entry:
            self.level, self.class_id, self.name = entry.level or self.level, entry.breed_id or self.class_id, entry.name or self.name
        if self.character_id and self.name:
            self.players[self.character_id] = self.name

    def _emit(self, **fields) -> None:
        change = Change(at=self.clock(), **fields)
        self.changes.append(change)
        if self.on_change:
            self.on_change(change)

    def _set_kamas(self, kamas: int) -> None:
        if self.kamas is not None and kamas != self.kamas:
            self._emit(kind="kamas", old=self.kamas, new=kamas)
        self.kamas = kamas

    def _set_xp(self, xp: int, level_start, next_level) -> None:
        if self.xp is not None and xp != self.xp:
            self._emit(kind="xp", old=self.xp, new=xp)
        self.xp, self.xp_level_start, self.xp_next_level = xp, level_start, next_level

    def _set_level(self, level: int) -> None:
        if self.level is not None and level != self.level:
            self._emit(kind="level", old=self.level, new=level)
        self.level = level

    def _on_inventory(self, body):
        fresh = {i.uid: i for i in map(parse_item, all_of(body, 2)) if i}
        if self.inventory:   # sent again later: report what differs from what we had; the first one is the starting point
            for uid, item in fresh.items():
                was = self.inventory.get(uid)
                if was is None:
                    self._emit(kind="item_added", item_id=item.gid, uid=uid, old=0, new=item.quantity)
                elif was.quantity != item.quantity:
                    self._emit(kind="item_changed", item_id=item.gid, uid=uid, old=was.quantity, new=item.quantity)
            for uid, item in self.inventory.items():
                if uid not in fresh:
                    self._emit(kind="item_removed", item_id=item.gid, uid=uid, old=item.quantity, new=0)
        self.inventory = fresh
        if get(body, 4) is not None:
            self._set_kamas(get(body, 4))

    def _on_item_added(self, body):
        item = parse_item(get(body, 2))
        if not item:
            return
        was = self.inventory.get(item.uid)
        self.inventory[item.uid] = item
        if was is None:
            self._emit(kind="item_added", item_id=item.gid, uid=item.uid, old=0, new=item.quantity)
        elif was.quantity != item.quantity:   # the same stack again with another quantity (ASSUMPTION: this is how it is told)
            self._emit(kind="item_changed", item_id=item.gid, uid=item.uid, old=was.quantity, new=item.quantity)

    def _on_item_crafted(self, body):
        """Repeated {1: item entry}: a batch can contain several equipment UIDs."""
        for number, entry in body:
            if number == 1:
                self._on_item_added([(2, entry)])

    def _on_item_removed(self, body):
        uid = get(body, 1)
        item = self.inventory.pop(uid, None)
        self._emit(kind="item_removed", item_id=item.gid if item else None, uid=uid, old=item.quantity if item else None, new=0)

    @property
    def wisdom(self) -> int | None:
        """The server's Wisdom total (StatId 12), once login characteristics are complete."""
        value = self.characteristics.get(12)
        return sum(value) if value is not None and self._stats_messages >= LOGIN_STATS_MESSAGES else None

    @property
    def prospecting(self) -> int | None:
        """The server's MagicFind total, after both login stat messages (never derived from Chance)."""
        value = self.characteristics.get(48)
        return sum(value) if value is not None and self._stats_messages >= LOGIN_STATS_MESSAGES else None

    def _read_characteristics(self, raw_body: bytes) -> None:
        """Every characteristic with (other, bought): entry `1 {2: id, 5: {5: other, 7: bought}}`. Component 7 is the number of
        points bought with attribute points (see client/attributes.py); for the unspent points it holds the count itself. Read
        from the raw bytes because the decoder mangles some of these small values. Changes are reported."""
        entries = [v for n, v in scan_fields(_scan_len(raw_body, 1) or b"") if n == 1 and isinstance(v, bytes)]
        found: dict[int, tuple[int, int]] = {0: (0, 0)}   # an entry without an id is characteristic 0
        gauges: dict[int, int | None] = {}                 # energy and max energy: `3 {2: value}`, None while `3` is empty
        for entry in entries:
            fields = dict((n, v) for n, v in scan_fields(entry))
            if fields.get(2) in (ENERGY_ID, MAX_ENERGY_ID) and isinstance(fields.get(3), bytes):
                value = dict(scan_fields(fields[3])).get(2)
                gauges[fields[2]] = value if isinstance(value, int) else None
            parts = dict(scan_fields(fields.get(5, b""))) if isinstance(fields.get(5), bytes) else {}
            invested, bonus = parts.get(5, 0), parts.get(7, 0)
            found[fields.get(2, 0) if isinstance(fields.get(2, 0), int) else 0] = (
                invested if isinstance(invested, int) else 0, bonus if isinstance(bonus, int) else 0)
        if len(found) < 2:
            return   # nothing that looks like a characteristics list
        self._stats_messages += 1
        announce = self._stats_messages > LOGIN_STATS_MESSAGES   # what the login's own two messages change is not news
        for name, cid in ATTRIBUTE_IDS.items():
            old, new = self.characteristics.get(cid), found.get(cid, (0, 0))
            if announce and old is not None and sum(old) != sum(new):
                self._emit(kind="attribute", label=name, old=sum(old), new=sum(new))
        unspent = sum(found.get(STATS_POINTS_ID, (0, 0)))
        if announce and self.unspent_points is not None and unspent != self.unspent_points:
            self._emit(kind="points", old=self.unspent_points, new=unspent)
        self.unspent_points = unspent
        self._set_energy(gauges, first=not self.characteristics, announce=announce)
        self.characteristics = found

    def _set_energy(self, gauges: dict[int, int | None], first: bool, announce: bool = True) -> None:
        # The first stats message of a login holds the energy entry empty and a later one fills it in, so an empty entry in the
        # first message means "not known yet". In a later message it is read as 0 (assumption: never seen with a real 0).
        if MAX_ENERGY_ID in gauges and gauges[MAX_ENERGY_ID] is not None:
            self.energy_max = gauges[MAX_ENERGY_ID]
        if ENERGY_ID not in gauges:
            return
        value = gauges[ENERGY_ID]
        if value is None:
            if first:
                return
            value = 0
        if announce and self.energy is not None and value != self.energy:
            self._emit(kind="energy", old=self.energy, new=value)
        self.energy = value

    def subscription_active(self, now: datetime | None = None) -> bool | None:
        """True while the end date is in the future; None when the server sent no date (not recorded for an unsubscribed
        account, so None is not read as "no subscription")."""
        if self.subscription_end is None:
            return None
        return self.subscription_end > (now or datetime.now(timezone.utc))

    def overloaded(self) -> bool:
        """More pods carried than allowed. The game cancels every walk then ("Action cancelled due to overload"), and the
        server answers a move then with code 22 (seen at 1858/1847 and 1855/1847 pods, 2026-10-24)."""
        return self.pods_used is not None and bool(self.pods_max) and self.pods_used > self.pods_max

    def attribute(self, name: str) -> "Attribute":
        """strength, vitality, wisdom, chance, agility or intelligence: what is not bought, and what is."""
        other, bought = self.characteristics.get(ATTRIBUTE_IDS[name], (0, 0))
        return Attribute(other=other, bought=bought)

    def _on_item_quantity(self, body):
        """{3: {1: new quantity, 3: uid}}. Seen once: a Lemon stack 10 -> 9 after one was put on sale."""
        uid, quantity = get(body, 3, 3), get(body, 3, 1)
        if uid is None or quantity is None:
            return
        item = self.inventory.get(uid)
        old = item.quantity if item else None
        if item:
            item.quantity = quantity
        if old != quantity:
            self._emit(kind="item_changed", item_id=item.gid if item else None, uid=uid, old=old, new=quantity)

    def _on_item_moved(self, body):
        """{1: uid, 3: new position}: equip (a slot number) or unequip (63, the bag)."""
        uid, position = get(body, 1), get(body, 3)
        if uid is not None and position is None:
            position = 0  # observed amulet slot, omitted as protobuf default
        item = self.inventory.get(uid)
        if item is None or position is None:
            return
        old, item.position = item.position, position
        self._emit(kind="item_moved", item_id=item.gid, uid=uid, old=old, new=position)

    def _read_zaaps(self, raw: bytes) -> None:
        """The login list of discovered Zaaps: `{1: packed map ids}`."""
        self.zaaps = set()
        for number, packed in scan_fields(raw):
            if number == 1 and isinstance(packed, (bytes, bytearray)):
                self.zaaps = set(unpack_varints(packed))
                return

    def _read_zaap_menu(self, raw: bytes) -> None:
        """A Zaap menu (not a Zaapi's, which has `2: 1`) lists exactly the Zaaps the character has discovered: a way to learn the list
        when the Helper started after the login."""
        fields = scan_fields(raw)
        if any(n == 2 and v == 1 for n, v in fields):
            return
        maps = {dict(scan_fields(v)).get(4) for n, v in fields if n == 4 and isinstance(v, (bytes, bytearray))}
        maps = {m for m in maps if isinstance(m, int)}
        if maps:
            self.zaaps = maps

    def _on_kamas_update(self, body):
        if get(body, 2) is not None:
            self._set_kamas(get(body, 2))

    def _on_xp_gained(self, body):
        self.last_xp_gain = get(body, 1) or 0   # the total comes with the stats message; this is the amount

    def _read_prices(self, raw: bytes) -> None:
        """The average market price of every item, one message at login. Read from the raw bytes (the decoder garbles bulk lists)."""
        prices = {}
        for number, entry in scan_fields(raw):
            if number == 3 and isinstance(entry, (bytes, bytearray)):
                fields = dict(scan_fields(entry))
                if isinstance(fields.get(1), int):
                    prices[fields[1]] = fields[2] if isinstance(fields.get(2), int) else 0   # an omitted price is 0: none known
        if prices:
            self.average_prices = prices

    def _read_achievements(self, raw: bytes) -> None:
        """The login list: entries `1 {1: id, 2: when, 3: 68}`; field 3 is only there while the reward waits to be claimed
        (seen: 258 and 1668 had it until they were claimed, then lost it). The decoder is not used: it garbles packed data."""
        entries = [dict(scan_fields(v)) for n, v in scan_fields(raw) if n == 1 and isinstance(v, (bytes, bytearray))]
        self.achievements_completed = len(entries)
        self.achievements_done = {e[1]: e.get(2) or 0 for e in entries if isinstance(e.get(1), int)}
        self.achievements_unclaimed = [e[1] for e in entries if 1 in e and 3 in e]

    def _on_achievement_completed(self, body):
        entry = get(body, 3)
        achievement_id = get(entry, 1)
        if isinstance(achievement_id, int):
            self.achievements_done[achievement_id] = get(entry, 2) or 0
            if achievement_id not in self.achievements_unclaimed:
                self.achievements_unclaimed.append(achievement_id)
            self.achievements_completed = len(self.achievements_done)
            self._emit(kind="achievement", new=achievement_id)

    def _on_achievement_claimed(self, body):
        if get(body, 1) is not None and get(body, 3) == 1:
            self.achievements_claimed.append(get(body, 1))
            self.achievements_done.setdefault(get(body, 1), 0)
            if get(body, 1) in self.achievements_unclaimed:
                self.achievements_unclaimed.remove(get(body, 1))
            self._emit(kind="achievement", new=get(body, 1))

    def _on_pods(self, body):
        old = self.pods_used
        self.pods_used, self.pods_max = get(body, 1), get(body, 2)
        if old is not None and old != self.pods_used:
            self._emit(kind="pods", old=old, new=self.pods_used)

    def _on_jobs(self, body):
        for entry in all_of(body, 1):
            job_id = get(entry, 5)
            if job_id is not None:   # a missing number means 0
                self.jobs[job_id] = Job(level=get(entry, 1) or 0, xp=get(entry, 2) or 0, xp_level_start=get(entry, 3) or 0,
                                        xp_next_level=get(entry, 6) or 0)

    def _on_map_complementary(self, body):
        """Actors on the map we entered: players and NPCs with a name. Gives names for ids that later send us requests."""
        self.actors = {}
        for actor in all_of(body, 3):
            self._update_map_actor(actor)

    def _on_map_actor_updates(self, body):
        for actor in all_of(body, 1):
            self._update_map_actor(actor)

    def _on_map_actor_removed(self, body):
        self.actors.pop(signed(get(body, 1)), None)

    def _update_map_actor(self, actor):
        actor_id, name = signed(get(actor, 1)), get(actor, 3, 1, 3, 5)
        if not actor_id:
            return
        if isinstance(name, str) and name:
            self.players[actor_id] = name
        info = get(actor, 3, 1)
        kind = info[0][0] if isinstance(info, list) and info else None
        monster_count, monster_level, monster_id = _single_monster_info(info) if kind == ACTOR_MONSTERS else (None, None, None)
        self.actors[actor_id] = Actor(actor_id, get(actor, 2, 3), name if isinstance(name, str) and name else None, kind,
                                      get(info, ACTOR_NPC, 7) if kind == ACTOR_NPC else None,
                                      monster_count, monster_level, monster_id)

    # NPC dialogues (recording of 2026-10-25): open `ilx`, a question `ilf` each time the NPC speaks, closed `kis`
    def _on_npc_dialog_open(self, body):
        npc = signed(get(body, 5))
        self.dialog = self._new_dialog(npc if npc is not None else self.talking_to)

    def _new_dialog(self, actor_id) -> Dialog:
        actor = self.actors.get(actor_id)
        return Dialog(actor_id, actor.npc if actor else None)

    def _on_npc_question(self, body):
        if self.dialog is None:
            self.dialog = self._new_dialog(self.talking_to)
        self.dialog.question = get(body, 3)
        self.dialog.replies = [r for r in (get(entry, 1) for entry in all_of(body, 1)) if r is not None]
        self.dialog_seq += 1

    def _on_dialog_left(self, body):
        self.dialog = None

    def _on_characteristics(self, body):
        # {1: {6: kamas, 11: experience, 8: experience at level start, 2: experience for the next level, ...}}.
        # Kamas were 79699 before a fight and 79718 after it (19 gained). The experience at login, 21126220, is also what
        # the previous fight's results left us on.
        wrapper = get(body, 1)
        if get(wrapper, 6) is not None:
            self._set_kamas(get(wrapper, 6))
        if get(wrapper, 11) is not None:
            self._set_xp(get(wrapper, 11), get(wrapper, 8), get(wrapper, 2))

    def _on_friends(self, body):
        for entry in all_of(body, 1):
            character = get(entry, 3)
            if get(character, 5) and get(character, 12):
                self.players[get(character, 5)] = get(character, 12)

    # group ------------------------------------------------------------------------

    def _on_group_invite(self, body):
        invite = Invite(party_id=get(body, 5), from_name=get(body, 3), from_id=get(body, 7), received_at=self.clock())
        self.players[invite.from_id] = invite.from_name
        self.pending_invites[invite.party_id] = invite

    def _on_group_state(self, body):
        members = {}
        for member in all_of(body, 10):
            if get(member, 3) is not None:
                members[get(member, 3)] = get(member, 4, 6) or self.players.get(get(member, 3), "?")
        self.players.update(members)
        if self.character_id in members:
            self.group = Group(get(body, 2), get(body, 6), members)
            self.pending_invites.pop(self.group.party_id, None)

    def _on_group_left(self, body):
        self.group = None
        self.followed_id = self.followed_cell = self.followed_map = None
        self.following = False

    def _on_leader_position(self, body):
        # {1: leader's cell, 2: leader id, 3: {6: map id}}
        self.followed_id, self.followed_cell, self.followed_map = get(body, 2), get(body, 1), get(body, 3, 6)
        self.leader_seq += 1

    def _on_follow_ack(self, body):
        self.following = True

    def _on_unfollow_ack(self, body):
        self.following = False

    def _on_unfollow_event(self, body):
        if get(body, 1) == self.character_id:
            self.following = False

    # trade ------------------------------------------------------------------------

    # Recordings: 2026-10-24 (one side asked, gave everything, both accepted) and 2026-10-25 (the other side asked; changes after an
    # acceptance withdrew it; accepted, withdrawn, then cancelled).
    def _on_trade_request(self, body):
        if get(body, 2) != self.character_id or self.character_id is None:   # our own request comes back too: not one to answer
            self.trade_request = TradeRequest(from_id=get(body, 2), received_at=self.clock())

    def _on_trade_opened(self, body):
        asked, asker = get(body, 2), get(body, 6)
        self.trade_request = None
        self.trade = Trade(partner_id=asked if asker == self.character_id else asker, last_change=self.clock())

    def _on_trade_items(self, body):
        if self.trade is None:
            return
        side = self.trade.received if get(body, 1) == 1 else self.trade.offered
        for entry in all_of(body, 3):
            item = parse_item(entry)
            if item:
                side[item.uid] = item
        self.trade.version += 1   # INFERRED: the client's acceptance named the number of these so far (1, and 3)
        self.trade.last_change = self.clock()

    def _on_trade_change_other(self, body):
        if self.trade is not None:   # ASSUMPTION: a change to the window we cannot read yet (see the registry)
            self.trade.version += 1
            self.trade.last_change = self.clock()

    def _on_trade_ready(self, body):
        who = get(body, 2)
        if self.trade is not None and who is not None:
            if get(body, 1) == 1:
                self.trade.ready.add(who)
                self.trade.our_accepts += who == self.character_id
            else:
                if who == self.character_id and who in self.trade.ready:
                    # our acceptance was withdrawn: something changed, even a change we cannot decode (taking an item back
                    # out is not recorded), so the 3 s before the accept button unlocks start again
                    self.trade.last_change = self.clock()
                self.trade.ready.discard(who)

    def _on_trade_closed(self, body):
        if self.trade is not None:
            self.last_trade, self.last_trade_completed = self.trade, get(body, 2) == 1
            self.trades_closed += 1
        self.trade = None
        self.trade_request = None   # seen: a request, then a close a second later without a window (2026-10-24)

    # fight ------------------------------------------------------------------------

    def _on_member_fight(self, body):
        fight = MemberFight(fight_id=get(body, 1), member_id=get(body, 5), member_name=get(body, 4) or "?",
                            map_id=get(body, 6, 6), party_id=get(body, 7), seen_at=self.clock())
        if fight.fight_id is not None and fight.member_id is not None:
            self.players[fight.member_id] = fight.member_name
            self.member_fights[fight.member_id] = fight

    def _on_fighter_ready(self, body):
        if get(body, 2) == self.character_id:
            self.ready = bool(get(body, 3))

    def _on_current_map(self, body):
        self.actors, self.dialog = {}, None   # a new map: its actor list follows; a dialogue does not survive leaving the map

    def _on_fight_joined(self, body):
        self.in_fight, self.my_turn, self.ready, self.round = True, False, False, 0
        self.fight_id = get(body, 7)
        self.fight_group_id = signed(get(body, 4))
        self.last_fight_outcome = None
        self.fight_positions.clear()
        self.fight_resources.clear()
        self.fight_stats.clear()
        self.fight_health_snapshot.clear()
        self.fight_health_estimate.clear()
        self.fight_damage.clear()
        self.fight_casts.clear()
        self.fight_turn_casts = None
        self.fight_spell_bar.clear()
        self.fight_spell_modifier_events.clear()
        self.fight_spell_modifiers_known = False
        self.fight_observed_ranks.clear()
        self.fight_dead.clear()
        self.fight_start_cells = None
        self.fight_turn_order.clear()
        self.fight_active_fighter = None

    def _on_fight_fighter(self, body):
        if self.in_fight:
            self._read_fight_fighter(get(body, 1))

    def _on_fight_fighters(self, body):
        if self.in_fight:
            for fighter in all_of(body, 1):
                self._read_fight_fighter(fighter)

    def _on_fight_spell_bar(self, body):
        if not self.in_fight or self.character_id is None:
            return
        if signed(get(body, 4)) != self.character_id or signed(get(body, 6)) != self.character_id:
            return
        # A fresh bar may reflect changed spells or ranks; old observations cannot prove the current rank.
        self.fight_observed_ranks.clear()
        self.fight_spell_modifier_events.clear()
        initial_modifiers = [_read_fight_spell_modifier(entry) for entry in all_of(body, 1)]
        self.fight_spell_modifiers_known = (not all_of(body, 3) and len(initial_modifiers) <= 500
                                            and all(modifier is not None for modifier in initial_modifiers))
        if self.fight_spell_modifiers_known:
            self.fight_spell_modifier_events.extend(initial_modifiers)
        slots = {}
        for entry in all_of(body, 2):
            slot, spell_id = get(entry, 3), get(entry, 2, 1)
            if slot is None and spell_id is None:
                continue  # observed weapon/empty slot
            if type(slot) is not int or slot <= 0 or type(spell_id) is not int or spell_id <= 0 or slot in slots:
                self.fight_spell_bar.clear()
                self.fight_spell_modifiers_known = False
                return
            slots[slot] = spell_id
        self.fight_spell_bar = slots

    def _on_fight_spell_modifier(self, body):
        if not self.in_fight or self.character_id is None:
            return
        owner = signed(get(body, 2))
        if type(owner) is not int:
            self.fight_spell_modifiers_known = False
            return
        if owner != self.character_id:
            return
        modifier = _read_fight_spell_modifier(get(body, 1))
        if modifier is None or len(self.fight_spell_modifier_events) == self.fight_spell_modifier_events.maxlen:
            self.fight_spell_modifiers_known = False
            return
        self.fight_spell_modifier_events.append(modifier)

    def _read_fight_fighter(self, fighter):
        fighter_id, cell = signed(get(fighter, 1)), get(fighter, 2, 3)
        if type(fighter_id) is int and type(cell) is int and 0 <= cell < CELL_COUNT:
            self.fight_positions[fighter_id] = cell
        if type(fighter_id) is int:
            self._read_fight_resources(fighter_id, get(fighter, 3, 4, 7))

    def _on_fight_stat_update(self, body):
        fighter_id = signed(get(body, 2))
        if self.in_fight and type(fighter_id) is int:
            self._read_fight_resources(fighter_id, get(body, 1))

    def _on_fight_action(self, body):
        if not self.in_fight:
            return
        # Action effects and their ordering are not completely mapped. Never
        # present a pre-action health value as current after an action.
        self.fight_health_snapshot.clear()
        action_id = get(body, 22)
        # Tentative reconstruction only. These observed action types report a
        # cast, AP use, MP use or AP dodge; other unknown actions invalidate it.
        if action_id not in (96, 97, 98, 99, 100, 102, 129, 300, 308):
            self.fight_health_estimate.clear()
        if action_id == 300:
            source = signed(get(body, 36))
            spell_id, cell = get(body, 2, 2, 2), get(body, 2, 5)
            target = signed(get(body, 2, 6))
            if (type(source) is int and type(spell_id) is int and spell_id > 0
                    and type(cell) is int and 0 <= cell < CELL_COUNT
                    and (target is None or type(target) is int)):
                cast = FightCast(source, spell_id, cell, target)
                self.fight_casts.append(cast)
                if self.fight_turn_casts is not None:
                    self.fight_turn_casts.append(cast)
                rank = get(body, 2, 2, 1)
                if source == self.character_id and spell_id in self.fight_spell_bar.values() and type(rank) is int and rank > 0:
                    self.fight_observed_ranks[spell_id] = rank
            elif self.fight_turn_casts is not None:
                self.fight_turn_casts = None
            return
        if action_id == 103:
            # Observed immediately after the fatal hit in the reference fight.
            fighter_id = signed(get(body, 3, 2))
            if type(fighter_id) is int:
                self.fight_dead.add(fighter_id)
                self.fight_positions.pop(fighter_id, None)
                self.fight_resources.pop(fighter_id, None)
                self.fight_stats.pop(fighter_id, None)
            return
        if action_id in (96, 97, 98, 99, 100):
            source, target, amount = signed(get(body, 36)), signed(get(body, 37, 5)), get(body, 37, 6)
            if type(source) is int and type(target) is int and type(amount) is int and amount > 0:
                self.fight_damage.append(FightDamage(source, target, amount, action_id))
                if target in self.fight_health_estimate:
                    health = self.fight_health_estimate[target]
                    if amount <= health:
                        self.fight_health_estimate[target] = health - amount
                    else:
                        self.fight_health_estimate.pop(target)
            else:
                self.fight_health_estimate.clear()
            return
        if action_id != 5:
            return
        # CharacterPush: observed payload {1: fighter, 2: source, 3: destination}.
        payload = get(body, 5)
        fighter_id, source, destination = signed(get(payload, 1)), get(payload, 2), get(payload, 3)
        if fighter_id not in self.fight_positions:
            return
        if (type(source) is int and type(destination) is int and 0 <= destination < CELL_COUNT
                and self.fight_positions[fighter_id] == source):
            self.fight_positions[fighter_id] = destination
        else:
            self.fight_positions.pop(fighter_id, None)

    def _read_fight_resources(self, fighter_id, container):
        if not isinstance(container, list):
            return
        for entry in all_of(container, 4):
            stat_id = get(entry, 2)
            # StatId.HitPoints is zero, so protobuf omits its field by default.
            if stat_id is None or (type(stat_id) is int and stat_id == 0):
                value = _fight_resource_value(entry)
                if type(value) is int and value >= 0:
                    self.fight_health_snapshot[fighter_id] = value
                    self.fight_health_estimate[fighter_id] = value
                else:
                    self.fight_health_snapshot.pop(fighter_id, None)
                    self.fight_health_estimate.pop(fighter_id, None)
                continue
            if stat_id not in FIGHT_STAT_IDS:
                continue
            value = _fight_resource_value(entry)
            for stats_by_fighter in ((self.fight_stats, self.fight_resources) if stat_id in (1, 23) else (self.fight_stats,)):
                stats = stats_by_fighter.setdefault(fighter_id, {})
                if value is None:
                    stats.pop(stat_id, None)
                else:
                    stats[stat_id] = value

    def _on_fight_positions(self, body):
        if self.in_fight:
            for position in all_of(body, 2):
                fighter_id, cell = signed(get(position, 2)), get(position, 3)
                if type(fighter_id) is int and type(cell) is int and 0 <= cell < CELL_COUNT:
                    self.fight_positions[fighter_id] = cell

    def _on_fight_turn_order(self, body):
        if self.in_fight:
            ids = [signed(get(entry, 2, 1)) for entry in all_of(body, 1)]
            self.fight_turn_order = ids if ids and all(type(i) is int for i in ids) else []

    def _read_fight_start_cells(self, raw_body):
        self.fight_start_cells = None
        container = _scan_len(raw_body, 1)
        if container is None:
            return
        fields = scan_fields(container)
        if any(n not in (1, 2) or not isinstance(v, bytes) for n, v in fields) or any(
                sum(n == side for n, _ in fields) != 1 for side in (1, 2)):
            return
        try:
            groups = [unpack_varints(_scan_len(container, n) or b"") for n in (1, 2)]
        except (TypeError, ValueError):
            return
        if all(group and all(0 <= cell < CELL_COUNT for cell in group) for group in groups):
            self.fight_start_cells = tuple(frozenset(group) for group in groups)

    def own_fight_start_cells(self) -> frozenset[int] | None:
        """Find our side only when our confirmed position belongs to exactly one list."""
        if self.fight_start_cells is None:
            return None
        cell = self.fight_positions.get(self.character_id)
        matches = [group for group in self.fight_start_cells if cell is not None and cell in group]
        return matches[0] if len(matches) == 1 else None

    def _on_fight_started(self, body):
        self.fight_start_cells = None

    def _on_fight_ended(self, body):
        self.in_fight = self.my_turn = self.ready = False
        entries = [block for block in all_of(body, 4)
                   if self.character_id is not None and get(block, 2, 5) == self.character_id]
        self.last_fight_outcome = None
        if len(entries) == 1:
            result = get(entries[0], 1)
            if result == 2:
                self.last_fight_outcome = "victory"
            elif result is None or result == 0:
                self.last_fight_outcome = "defeat"
        self.fight_positions.clear()
        self.fight_resources.clear()
        self.fight_stats.clear()
        self.fight_health_snapshot.clear()
        self.fight_health_estimate.clear()
        self.fight_damage.clear()
        self.fight_casts.clear()
        self.fight_turn_casts = None
        self.fight_spell_bar.clear()
        self.fight_spell_modifier_events.clear()
        self.fight_spell_modifiers_known = False
        self.fight_observed_ranks.clear()
        self.fight_dead.clear()
        self.fight_start_cells = None
        self.fight_turn_order.clear()
        self.fight_active_fighter = None
        loot = self._loot_from_results(body)
        if loot is not None:
            self.last_loot = loot
            self.loot_history.append(loot)
        # the fight is over for everybody we were told about
        self.member_fights = {k: v for k, v in self.member_fights.items() if v.fight_id != self.fight_id}
        self.fight_id = None
        self.fight_group_id = None

    def _loot_from_results(self, body) -> Loot | None:
        """Results: repeated field 4, one block per participant; ours has our id in 2/5. Its field 3 is the loot:
        {1: drops {3: {1: quantity, 3: item id}}..., 2: kamas}."""
        for block in all_of(body, 4):
            if self.character_id is not None and get(block, 2, 5) == self.character_id:
                loot = get(block, 3)
                items = [(get(d, 3, 3), get(d, 3, 1) or 1) for d in all_of(loot, 1) if get(d, 3, 3) is not None]
                # our experience: {3: total now, 4: at level start, 6: for next level, 8: gained}, with the level in 2/3/2
                xp = get(block, 2, 3, 1, 1)
                if get(xp, 3) is not None:
                    self._set_xp(get(xp, 3), get(xp, 4), get(xp, 6))
                if get(block, 2, 3, 2):
                    self._set_level(get(block, 2, 3, 2))
                return Loot(items=items, kamas=get(loot, 2) or 0, xp=get(xp, 8) or 0)
        return None

    def _on_round_start(self, body):
        self.round = get(body, 1) or self.round

    def _on_turn_start(self, body):
        previous = self.fight_active_fighter
        self.fight_active_fighter = signed(get(body, 3))
        self.my_turn = self.character_id is not None and self.fight_active_fighter == self.character_id
        self.fight_turn_casts = ([] if self.in_fight and self.my_turn and previous is None else None)

    def _on_your_turn(self, body):
        self.my_turn = True

    def _on_turn_end(self, body):
        # A mismatched boundary also makes the current turn history uncertain.
        self.fight_turn_casts = None
        if signed(get(body, 2)) == self.fight_active_fighter:
            self.fight_active_fighter = None
        if signed(get(body, 2)) == self.character_id:
            self.my_turn = False
            self.my_turn_ends += 1

    # ----------------------------------------------------------------- us -> server

    def apply_sent(self, msg: GameMessage) -> None:
        if msg.name == "character_select" and self.character_id is None:
            self.character_id = get(msg.body, 1)   # a recording can start after the character list: our own pick says who we are
        elif msg.name == "end_turn":
            self.my_turn = False
        elif msg.name == "trade_add_items" and self.trade is not None:
            self.trade.last_change = self.clock()
        elif msg.name == "npc_action":
            self.talking_to = signed(get(msg.body, 3))

    # ----------------------------------------------------------------- helpers

    def joinable_leader_fight(self) -> MemberFight | None:
        """The fight our group leader is in, if it is recent enough to still be in its placement phase."""
        if self.group is None:
            return None
        fight = self.member_fights.get(self.group.leader_id)
        if fight is None or fight.party_id != self.group.party_id or self.clock() - fight.seen_at > FIGHT_JOINABLE_S:
            return None
        return fight

    def name_of(self, character_id: int) -> str | None:
        return self.players.get(character_id)

    def seconds_since_trade_change(self) -> float | None:
        return None if self.trade is None else self.clock() - self.trade.last_change

    def invite_from(self, name: str) -> Invite | None:
        wanted = name.casefold()
        return next((i for i in self.pending_invites.values() if i.from_name.casefold() == wanted), None)
