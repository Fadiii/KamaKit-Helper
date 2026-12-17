"""An item's price history as the game sends it (`ire`, recording of 2026-10-26), turned into sales for the fair price.

The window holds two lists:
  recent  every sale of the last ~24 hours: unit price, time, quantity
  daily   one line per day for 30 days: quantity-weighted mean unit price (rounded down), time of the day's last sale, units

Checked against the window: White Rat Hat 26/10 "2 for 169,999" = sales of 199,999 and 140,000; Silkworm Cocoon 26/10
"10 for 1,861" = 5 sales weighing 1,861.4; Neutral Dam Rune 26/10 "15,795 for 1,019" = 14 sales weighing 1,019.1.

A day the recent list covers in part is split: its recent sales as they are, and the rest of the day (daily units minus recent
units, at the price that keeps the daily mean) as one sale before the first recent one. A day it does not cover is one sale
halfway between midnight (UTC) and its last sale. So a manipulated single sale shows only in the last 24 hours; before that,
outliers can only be whole days.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from kamakit.economy.fairprice import Sale
from kamakit.protocol.messages import scan_fields

DAY = 86400.0


@dataclass(frozen=True)
class History:
    item_id: int | None
    recent: list[Sale]
    daily: list[Sale]       # ts = the day's last sale


def parse_time(text: str) -> float:
    """'2026-10-26T13:54:43.567695085Z' (nanoseconds, UTC) -> epoch seconds."""
    head, _, frac = text.rstrip("Z").partition(".")
    seconds = datetime.fromisoformat(head).replace(tzinfo=timezone.utc).timestamp()
    return seconds + (float("0." + frac) if frac else 0.0)


def decode(raw_body: bytes) -> History:
    item, lists = None, {1: [], 3: []}
    for number, value in scan_fields(raw_body):
        if number not in lists or not isinstance(value, bytes):
            continue
        f = dict(scan_fields(value))
        item = f.get(2, item)
        lists[number].append(Sale(parse_time(f[3].decode()), f.get(4, 0), f.get(1, 0)))
    return History(item, sorted(lists[1], key=lambda s: s.ts), sorted(lists[3], key=lambda s: s.ts))


def to_sales(history: History) -> list[Sale]:
    out = list(history.recent)
    first_recent = history.recent[0].ts if history.recent else None
    for day in history.daily:
        start = day.ts - day.ts % DAY
        mine = [s for s in history.recent if start <= s.ts < start + DAY]
        if not mine:
            out.append(Sale((start + day.ts) / 2, day.quantity, day.price))
            continue
        rest = day.quantity - sum(s.quantity for s in mine)
        if rest > 0:
            price = (day.price * day.quantity - sum(s.price * s.quantity for s in mine)) / rest
            if price > 0:
                out.append(Sale((start + max(start, min(first_recent, mine[0].ts))) / 2, rest, price))
    return sorted(out, key=lambda s: s.ts)
