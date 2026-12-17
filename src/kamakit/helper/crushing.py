"""Passively associate crusher requests/results, before inventory removals erase the item uid."""

import hashlib

from kamakit.client.state import get, parse_item
from kamakit.protocol.messages import fixed32_fields, scan_fields


class CrushTracker:
    def __init__(self):
        self.reset()

    def reset(self):
        self.items, self.placed, self.pending = {}, {}, None
        self.placed_items, self.pending_items = {}, {}
        self.focus = None

    def feed(self, msg, outgoing, state, at):
        if outgoing and msg.name in ("character_select", "character_select_new"):
            self.reset()
            return []
        self.items.update({uid: item.gid for uid, item in state.inventory.items()})
        if msg.name in ("crusher_opened", "trade_closed"):
            self.placed, self.pending, self.focus = {}, None, None
            self.placed_items, self.pending_items = {}, {}
        elif outgoing and msg.name == "trade_add_item":
            uid, qty = get(msg.body, 1), get(msg.body, 3) or 0
            if isinstance(uid, int) and isinstance(qty, int):
                qty = qty - (1 << 64) if qty >= 1 << 63 else qty
                self.placed[uid] = max(0, self.placed.get(uid, 0) + qty)
                if uid in self.items:
                    self.placed_items[uid] = self.items[uid]
        elif not outgoing and msg.name in ("trade_items", "trade_change_other"):
            for number, entry in msg.body:
                if number == 3 and (item := parse_item(entry)):
                    self.items[item.uid], self.placed[item.uid] = item.gid, item.quantity
                    self.placed_items[item.uid] = item.gid
        elif not outgoing and msg.name == "exchange_item_removed":
            self.placed.pop(get(msg.body, 3), None)
        elif outgoing and msg.name == "crush":
            self.pending, self.focus = dict(self.placed), get(msg.body, 2)
            self.pending_items = dict(self.placed_items)
        elif not outgoing and msg.name == "crush_result":
            events = []
            for number, inner in scan_fields(msg.raw_body):
                if number != 1 or not isinstance(inner, bytes):
                    continue
                fields, floats = dict(scan_fields(inner)), fixed32_fields(inner)
                uid = fields.get(3)
                quantity = (self.pending if self.pending is not None else self.placed).get(uid, 0)
                items = self.pending_items if self.pending is not None else self.placed_items
                if uid not in items or quantity <= 0 or 1 not in floats or 2 not in floats:
                    continue  # never invent an item or stack size when capture began too late
                runes = {}
                for field, entry in scan_fields(inner):
                    if field == 4 and isinstance(entry, bytes):
                        rune = dict(scan_fields(entry))
                        if isinstance(rune.get(2), int):
                            runes[rune[2]] = runes.get(rune[2], 0) + rune.get(1, 0)
                method = "unknown" if self.pending is None else "focus" if self.focus else "normal"
                events.append({"kind":"crushing", "id":hashlib.sha256(str(at).encode() + inner).hexdigest(),
                               "item":items[uid], "quantity":quantity, "before":floats[1], "after":floats[2],
                               "runes":runes, "method":method, "focus":self.focus if method == "focus" else None})
            self.placed, self.pending, self.focus = {}, None, None
            self.placed_items, self.pending_items = {}, {}
            return events
        return []
