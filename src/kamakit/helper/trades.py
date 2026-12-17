"""Read the player's own marketplace trading: what they bought, what they put on sale, and what sold (the site keeps them for the account's own use).

From the recording `update-3.8.2.5-login-zaap-zaapi-market-buys-price-histories-craft-bank-withdrawal-equip.jsonl` (2026-12-09):

  market_sell_opened  S>C  the Sell tab opens: {1: {4: sale slots, ...}, 2 (repeated): {1: seconds left, 3: price, 4: item}}
  market_listing_added S>C the game accepted a new listing: {1: seconds left (2,419,200 = 28 days), 3: price, 5: item}
  market_sell_prices  S>C  an item picked in the Sell tab: {1: item id, 2: average price, 3: {2: cheapest price per lot size}}
  info_message 252    S>C  bought: (item id, uid, units, price of the lot)
  info_message 65     S>C  one of our listings sold: (kamas, item id, item id, units)

From `market-sales-history-1000-sales-magnesite-vilinsekt-antennae.jsonl` (2026-12-13):

  market_sales_history S>C the sales history tab opens (after an empty market_sales_history_request): up to 1,000 sales, oldest first,
                           each {1: kamas, 2: {1: item id, 4: units}, 3: "2026-12-13T08:53:51.196065303Z", 5: 1261 (unknown, the same in every row)}.
                           It holds the sales made while the game was closed too. The 1,000 of the recording go back four days: ASSUMPTION
                           that 1,000 is the game's limit, not the whole history.

An item is {2: item id, 3: units, 4: uid}. A lot is one stack: its units are the lot size and its price is for the whole lot.
Not in any recording yet: taking a listing back and changing its price. The next Sell tab list shows what is left, which is how
those are noticed.
"""

import hashlib

from kamakit.protocol.messages import scan_fields, unpack_varints

SIZES = (1, 10, 100, 1000)   # ASSUMPTION: market_sell_prices lists the sizes in the Buy tab's order (one recording: only a 1-lot had a price)


def _item(raw):
    fields = dict(scan_fields(raw)) if isinstance(raw, (bytes, bytearray)) else {}
    item, units, uid = fields.get(2), fields.get(3), fields.get(4)
    return (item, units, uid) if all(type(v) is int and v > 0 for v in (item, units, uid)) else None


def _listing(raw, item_field):
    fields = dict(scan_fields(raw)) if isinstance(raw, (bytes, bytearray)) else {}
    item = _item(fields.get(item_field))
    price, left = fields.get(3), fields.get(1)
    if not item or type(price) is not int or price <= 0:
        return None
    return {"uid": item[2], "item": item[0], "quantity": item[1], "price": price, "left": left if type(left) is int and left >= 0 else None}


def sale_time(text):
    """Seconds since 1970 of the game's "2026-12-13T08:53:51.196065303Z" (UTC, up to nanoseconds), or None."""
    from calendar import timegm
    from time import strptime
    if not isinstance(text, str) or not text.endswith("Z"):
        return None
    whole, _, fraction = text[:-1].partition(".")
    try:
        return timegm(strptime(whole, "%Y-%m-%dT%H:%M:%S")) + (float("0." + fraction) if fraction else 0.0)
    except ValueError:
        return None


def _sale(raw):
    fields = dict(scan_fields(raw)) if isinstance(raw, (bytes, bytearray)) else {}
    item = dict(scan_fields(fields.get(2))) if isinstance(fields.get(2), (bytes, bytearray)) else {}
    at = sale_time(fields.get(3).decode("utf-8", "replace") if isinstance(fields.get(3), (bytes, bytearray)) else fields.get(3))
    values = (item.get(1), item.get(4), fields.get(1))
    return [*values, round(at, 6)] if at and all(type(v) is int and v > 0 for v in values) else None


def _identity(at, *parts):
    return hashlib.sha256(":".join(str(p) for p in (at, *parts)).encode()).hexdigest()


class TradeTracker:
    def feed(self, msg, at):
        """The events one message from the game causes (none for most)."""
        if msg.name == "market_sell_opened":
            fields = scan_fields(msg.raw_body)
            info = dict(scan_fields(dict(fields).get(1) or b""))
            listings = [found for n, raw in fields if n == 2 and (found := _listing(raw, 4))]
            return [{"kind": "mm_listings", "listings": listings, "slots": info.get(4) if type(info.get(4)) is int else None}]
        if msg.name == "market_sales_history":   # [item, units, kamas, when] per sale, as the game lists them
            return [{"kind": "mm_sales", "sales": [found for n, raw in scan_fields(msg.raw_body) if n == 1 and (found := _sale(raw))]}]
        if msg.name == "market_listing_added":
            found = _listing(msg.raw_body, 5)
            return [{"kind": "mm_listed", "id": _identity(at, "listed", found["uid"], found["price"]), **found}] if found else []
        if msg.name == "market_sell_prices":
            body = dict(scan_fields(msg.raw_body))
            packed = dict(scan_fields(body.get(3) or b"")).get(2)
            if type(body.get(1)) is not int or not isinstance(packed, (bytes, bytearray)):
                return []
            prices = unpack_varints(packed)
            return [{"kind": "lots", "item": body[1], "prices": {str(size): (prices[i] or None) if i < len(prices) else None for i, size in enumerate(SIZES)}}]
        if msg.name == "info_message":
            number = next((v for n, v in msg.body if n == 2), None)
            params = [v for n, v in msg.body if n == 4]
            if number not in (65, 252) or len(params) != 4 or not all(isinstance(p, str) and p.isdigit() for p in params):
                return []
            a, b, c, d = (int(p) for p in params)
            if number == 252:   # item id, uid, units, price
                return [{"kind": "mm_bought", "id": _identity(at, "bought", a, b, c, d), "item": a, "quantity": c, "price": d}] if a and c and d else []
            return [{"kind": "mm_sold", "id": _identity(at, "sold", a, b, d), "item": b, "quantity": d, "kamas": a}] if a and b and d else []
        return []
