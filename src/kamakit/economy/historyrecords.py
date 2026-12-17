"""A price history a Helper saw in the game (`price_history` event), checked before it reaches the shared market data.

The Helper sends the two lists the game sends (economy/history.py): `recent` (every sale of the last day) and `daily` (one line per
day for 30 days), each entry [time, quantity, unit price]. Anything can post to the site, so every number is checked here.
"""

import math
import time

from kamakit.economy.fairprice import Sale
from kamakit.economy.history import History

MAX_RECENT, MAX_DAILY = 3000, 40
MAX_AGE = 45 * 86400       # older than the game's 30 days of history: not a price history
MAX_QUANTITY = 1 << 31
MAX_PRICE = 1 << 45        # far above any price in the game, far below what would overflow a float's whole numbers


def _sales(rows, limit: int, now: float, what: str) -> list[Sale]:
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError(f"{what} must be a short list")
    out = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"{what} entries are [time, quantity, price]")
        ts, quantity, price = row
        if what == "daily sales" and price == 0:
            continue   # a day the game lists with no price (nothing sold at one): the day says nothing, the rest of the history is good
        if type(ts) not in (int, float) or not math.isfinite(ts) or not now - MAX_AGE <= ts <= now + 3600:
            raise ValueError(f"{what} time out of range")
        if type(quantity) is not int or not 0 < quantity < MAX_QUANTITY:
            raise ValueError(f"{what} quantity must be a positive whole number")
        if type(price) not in (int, float) or not math.isfinite(price) or not 0 < price < MAX_PRICE:
            raise ValueError(f"{what} price must be a positive number")
        out.append(Sale(float(ts), quantity, float(price)))
    return sorted(out, key=lambda s: s.ts)


def check_history(event, now: float | None = None) -> History:
    now = time.time() if now is None else now
    item = event.get("item")
    if type(item) is not int or not 0 < item < 1 << 40:
        raise ValueError("history item must be a positive whole number")
    return History(item, _sales(event.get("recent", []), MAX_RECENT, now, "recent sales"), _sales(event.get("daily", []), MAX_DAILY, now, "daily sales"))


def history_event(history: History) -> dict:
    """The event the Helper sends for a decoded price history."""
    return {"kind": "price_history", "item": history.item_id,
            "recent": [[s.ts, s.quantity, s.price] for s in history.recent], "daily": [[s.ts, s.quantity, s.price] for s in history.daily]}
