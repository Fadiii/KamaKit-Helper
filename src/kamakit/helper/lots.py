"""Read the cheapest lot prices the player sees in a marketplace, including the new price after each purchase."""

from kamakit.economy.lots import OBSERVED_SIZES
from kamakit.protocol.messages import scan_fields, unpack_varints

ALL_SIZES = (1, 10, 100, 1000)   # what market_info listed in every recording; the message itself is preferred


class LotTracker:
    def __init__(self):
        self.sizes = ALL_SIZES
        self.opened = None   # the item the player opened and the game has not answered yet

    def _event(self, item, packed):
        prices = unpack_varints(packed) if isinstance(packed, (bytes, bytearray)) else []
        return self._lots(item, prices)

    def _lots(self, item, prices):
        return {"kind":"lots", "item":item,
                "prices":{str(size):(prices[i] or None) if i < len(prices) else None
                          for i, size in enumerate(self.sizes) if size in OBSERVED_SIZES}}

    @staticmethod
    def _cheapest(entries):
        """The lowest price of each lot size over the listings' packed prices (0 is no lot of that size)."""
        best = []
        for entry in entries:
            packed = dict(scan_fields(entry)).get(2)
            for i, price in enumerate(unpack_varints(packed) if isinstance(packed, (bytes, bytearray)) else []):
                if i == len(best):
                    best.append(0)
                if price and (not best[i] or price < best[i]):
                    best[i] = price
        return best

    def feed(self, msg, outgoing):
        if outgoing:
            if msg.name == "market_item":   # {1: item, 2: 1} opens an item, {1: item} closes it
                body = dict(scan_fields(msg.raw_body))
                self.opened = body[1] if body.get(2) == 1 and isinstance(body.get(1), int) else None
            return None
        if msg.name not in ("market_info", "market_item_prices", "market_prices_update"):
            return None
        fields = scan_fields(msg.raw_body)
        body = dict(fields)
        if msg.name == "market_info":
            info = dict(scan_fields(body[1])) if isinstance(body.get(1), bytes) else {}
            self.sizes = tuple(unpack_varints(info[7])) if isinstance(info.get(7), bytes) else ALL_SIZES
            return None
        if msg.name == "market_prices_update":
            return self._event(body[2], body.get(1)) if isinstance(body.get(2), int) else None
        # Without field 1 the item was closed or is not on sale: the message cannot tell which, so it says nothing about prices.
        if isinstance(body.get(3), int) and isinstance(body.get(1), bytes):
            self.opened = None
            # Field 1 repeats: a resource has one entry holding its cheapest price per lot size, but a piece of equipment has one entry for every
            # listing, each with its own price at lot size 1 (48 listings for the Ancestral Torc, in no order; recorded 2026-12-03). The cheapest
            # price of each size is the minimum over the entries. Reading one entry gave the last listing's price (185,999 for the Torc, whose
            # cheapest was 111,111).
            return self._lots(body[3], self._cheapest([v for n, v in fields if n == 1 and isinstance(v, (bytes, bytearray))]))
        # The answer to an item the player just opened, with no lots: nothing is on sale (a closed item's answer comes after the close
        # request, which clears `opened`). ASSUMPTION: the game answers an open of an unlisted item like this; not yet in a recording.
        if body.get(3) is not None and body.get(3) == self.opened:
            self.opened = None
            return self._event(body[3], None)
        return None
