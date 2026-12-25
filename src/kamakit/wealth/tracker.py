"""What a character owns, read from the official client's traffic (for KamaKit Helper).

`Wealth` sits beside the helper's GameState. The bag and carried kamas come from GameState. Opening the bank sends `irp`
with its stacks and Kamas; `ita` sends the bank balance at login and after a transfer (zero is omitted). Opening
a marketplace or a workbench also re-sends the item list with the bank's stacks added (531 stacks for a 40-stack bag, 2026-10-26;
see client/session.py `_read_bank`), and a stack of the bank that changes arrives as `irx` with container 2. `intercept` takes
those two messages out of the bag's path. `snapshot` then gives the event the dashboard stores:

  {"kind": "wealth", "kamas": n, "bank_kamas": n | None, "inventory": {item id: quantity}, "bank": {item id: quantity} | None, "worn": {item id: quantity}, "avg": {item id: price}}

The event also carries the professions, both by job id: `jobs` (level) and `job_progress` (XP earned inside that level).

`inventory` is everything the character carries, worn items included; `worn` is the part of it that is equipped. Remote storage
is None until seen. Annotated lists split shared stacks into carried (1), bank (2), and Haven Bag (3) quantities.
"""

from kamakit.client.state import BAG, GameState, Item, get, parse_item
from kamakit.protocol.messages import GameMessage, scan_fields

INTERVAL = 10.0   # periodic snapshot checks; inventory messages publish changes immediately
MAX_ITEMS = 5000
BANK_STORAGE = 15   # storage_opened kind of the bank (3.8.2.5: the banker's reply opened kind 15, then the contents with the bank kamas)


class Wealth:
    def __init__(self):
        self.bank: dict[int, Item] | None = None   # by uid
        self.haven: dict[int, Item] | None = None
        self.bank_kamas: int | None = None
        self._transfer: tuple[float, set[str]] | None = None
        self.bag_known = False                      # a full item list was seen: before it, the items we know are only the changes since
        self.storage_open: bool | None = None       # None until an open/close is observed; False means full lists are bag-only
        self.storage_kind: int | None = None        # 3.8.2.5 on: the kind of the storage window last opened (BANK_STORAGE: the bank)
        self._checked = -1e9
        self._sent: tuple | None = None

    def reset(self) -> None:
        self.bank, self.bag_known, self._sent, self._checked = None, False, None, -1e9
        self.storage_open = None
        self.bank_kamas = None
        self.haven = None
        self._transfer = None

    def sent(self, msg: GameMessage, at: float) -> None:
        if msg.name == "bank_kamas_transfer":
            self._transfer = (at, set())

    def intercept(self, msg: GameMessage, state: GameState) -> bool:
        """True when storage data was handled here and must not reach the ordinary bag parser."""
        if self._transfer and msg.name in {"bank_kamas_update", "kamas_update"}:
            self._transfer[1].add(msg.name)
            if len(self._transfer[1]) == 2:
                self._transfer = None
        if msg.name == "storage_opened":   # 3.8.2.5 on: which storage the next contents are of
            self.storage_kind = get(msg.body, 2)
            return True
        if msg.name == "bank_contents" and self.storage_kind not in (None, BANK_STORAGE):
            return True   # the same message for another storage (kind 18, not known yet): not the bank
        if msg.name in {"bank_contents", "bank_kamas_update"}:
            self.bank_kamas = get(msg.body, 1) or 0
            if msg.name == "bank_contents":
                self.storage_open = True
                self.bank = {i.uid: i for n, v in msg.body if n == 2
                             if (i := parse_item(v))}
            return True
        if msg.name in ("market_info", "craft_opened_window", "crusher_opened"):
            self.storage_open = True
        elif msg.name == "trade_closed":
            self._transfer = None
            # The next full list contains only carried items, possibly with new purchase UIDs.
            # It cannot clear or replace the cached remote-storage snapshot.
            self.storage_open = False
        if msg.name == "inventory":
            first = not self.bag_known
            self.bag_known = True
            locations = _inventory_locations(msg)
            if locations is not None:
                # Location annotations are authoritative even before the menu-open
                # notification. One UID can aggregate quantities from several stores.
                state.inventory = locations.get(1, {})
                if 2 in locations:
                    self.bank = locations[2]
                if 3 in locations:
                    self.haven = locations[3]
                if get(msg.body, 4) is not None:
                    state._set_kamas(get(msg.body, 4))
                return True
            if first:
                return False
            if self.storage_open is False:
                return False
            listed = {i.uid: i for i in map(parse_item, (v for n, v in msg.body if n == 2)) if i}
            extra = {uid: item for uid, item in listed.items() if uid not in state.inventory}
            if extra:   # bag and bank together
                self.bank = extra
                return True
        elif msg.name == "item_quantity":
            return self._split_quantity(msg, state)
        return False

    def _split_quantity(self, msg: GameMessage, state: GameState) -> bool:
        """`irx` of a stack that one uid shares between places: {2: {1: quantity, 4: place}} per place it is in, {3: {1: total, 3: uid}}.
        The total is right, and so are the bank's and the Haven Bag's quantities; the bag's can lag one change behind (a purchase into a
        stack the bank also holds: bag 4 + bank 10 with total 15, and the next full list says bag 5, 3.8.2.5 and 3.8.4.9 recordings,
        2026-12-20). So the bag gets the total less the storage listed. Unannotated (bag only) messages go to GameState."""
        fields = scan_fields(msg.raw_body)
        places = {}
        for n, raw in fields:
            where = dict(scan_fields(raw)) if n == 2 and isinstance(raw, bytes) else {}
            if where.get(4) in (1, 2, 3) and type(where.get(1, 0)) is int:
                places[where[4]] = where.get(1, 0)   # protobuf leaves out a zero
        body = dict(fields)
        stack = dict(scan_fields(body[3])) if isinstance(body.get(3), bytes) else {}
        uid, total = stack.get(3), stack.get(1, 0)
        if not places or type(uid) is not int or type(total) is not int:
            return False
        known = state.inventory.get(uid) or (self.bank or {}).get(uid) or (self.haven or {}).get(uid)
        for place, storage in ((2, self.bank), (3, self.haven)):   # a place not listed holds none (a bank-only stack lists no bag)
            quantity = places.get(place, 0)
            if storage is None:
                continue
            if quantity <= 0:
                storage.pop(uid, None)
            elif uid in storage:
                storage[uid].quantity = quantity
            elif known:
                storage[uid] = Item(uid=uid, gid=known.gid, quantity=quantity, position=BAG)
        carried = max(0, total - places.get(2, 0) - places.get(3, 0))
        was = state.inventory.get(uid)
        if carried and was is None and known:   # a purchase into a stack only the bank had (the bag did not hold this uid yet)
            state.inventory[uid] = Item(uid=uid, gid=known.gid, quantity=carried, position=BAG)
            state._emit(kind="item_added", item_id=known.gid, uid=uid, old=0, new=carried)
        elif was is not None and not carried:
            del state.inventory[uid]
            state._emit(kind="item_removed", item_id=was.gid, uid=uid, old=was.quantity, new=0)
        elif was is not None and was.quantity != carried:
            old, was.quantity = was.quantity, carried
            state._emit(kind="item_changed", item_id=was.gid, uid=uid, old=old, new=carried)
        return True

    def snapshot(self, state: GameState, at: float, *, immediate: bool = False) -> dict | None:
        """Changed holdings; inventory messages bypass the periodic throttle so purchase lists update immediately."""
        # The two authoritative balances arrive separately, in either order. Publish
        # together so transfers cannot briefly double-count money. A failed request
        # must not block future snapshots indefinitely.
        if self._transfer:
            if at - self._transfer[0] < INTERVAL:
                return None
            self._transfer = None
        if (not immediate and at - self._checked < INTERVAL) or state.kamas is None or not self.bag_known:
            return None
        self._checked = at
        inventory = _totals(state.inventory.values())
        worn = _totals(i for i in state.inventory.values() if i.position != BAG)
        bank = _totals(self.bank.values()) if self.bank is not None else None
        haven = _totals(self.haven.values()) if self.haven is not None else None
        jobs = {j: job.level for j, job in state.jobs.items()}
        job_progress = {j: max(0, job.xp - job.xp_level_start) for j, job in state.jobs.items()}
        key = (state.kamas, self.bank_kamas, tuple(sorted(inventory.items())), tuple(sorted(worn.items())), tuple(sorted(bank.items())) if bank is not None else None,
               tuple(sorted(haven.items())) if haven is not None else None, tuple(sorted(jobs.items())), tuple(sorted(job_progress.items())))
        if key == self._sent or any(len(items or {}) > MAX_ITEMS for items in (inventory, bank, haven)):
            return None
        self._sent = key
        held = set(inventory) | set(bank or ()) | set(haven or ())
        return {"kind": "wealth", "kamas": state.kamas, "bank_kamas": self.bank_kamas, "inventory": inventory, "bank": bank, "haven": haven, "worn": worn, "jobs": jobs or None,
                "job_progress": job_progress or None,
                "avg": {g: state.average_prices[g] for g in held if state.average_prices.get(g)}}


def _totals(items) -> dict[int, int]:
    out: dict[int, int] = {}
    for item in items:
        out[item.gid] = out.get(item.gid, 0) + item.quantity
    return out


def _inventory_locations(msg):
    """irl entry.1.1 repeats {1: quantity, 4: container}: 1 bag, 2 bank, 3 haven.

    Login/close lists have no annotations. Worn entries can remain unannotated
    inside a combined list and still belong to carried inventory.
    """
    locations, plain, annotated = {1: {}}, {}, False
    for n, raw in scan_fields(msg.raw_body):
        if n != 2 or not isinstance(raw, bytes):
            continue
        entry = dict(scan_fields(raw))
        obj = scan_fields(entry.get(1, b"")) if isinstance(entry.get(1), bytes) else []
        fields = dict(obj)
        uid, gid = fields.get(5), fields.get(4)
        if type(uid) is not int or type(gid) is not int:
            continue
        position = entry.get(4, 0)
        placed = False
        for field, detail in obj:
            if field != 1 or not isinstance(detail, bytes):
                continue
            where = dict(scan_fields(detail))
            container, quantity = where.get(4), where.get(1, 0)
            if container in (1, 2, 3) and type(quantity) is int:
                annotated = placed = True
                storage = locations.setdefault(container, {})
                if quantity > 0:
                    storage[uid] = Item(uid=uid, gid=gid, quantity=quantity, position=position)
        if not placed:
            plain[uid] = Item(uid=uid, gid=gid, quantity=fields.get(3, 1), position=position)
    if not annotated:
        return None
    locations[1].update(plain)
    return locations
