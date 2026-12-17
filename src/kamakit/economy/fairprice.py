"""Fair price and 30-day turnover of an item from its sales history, with manipulated prices left out.

Weights: a sale counts `quantity x recency`. Recency is 50 for a sale in the last hour, then halves every 3 hours (no minimum weight):
the price is mostly the last hours'. Only the sales of the 7 days before the item's sales were captured (fetched) make the price, when there are any; an item that did not sells at
its older sales (the 30 days), by the same weights. Units sold and turnover still count the 30 days.
Outliers: the modified z-score (Iglewicz and Hoaglin) of the log unit price against the median, cut at 3.5. Every sale counts
once here, whatever its quantity: weighting by quantity let one big block decide the centre and a tiny spread (Silkworm Cocoon,
2026-10-26: 219 units on one day cut 25 of 42 sales). Log prices, because manipulation is multiplicative (a stack listed at 10x,
bought by a friend). The spread has a floor, so a market where every sale went at nearly the same price does not flag a 5 %
difference.
"""

import math
from dataclasses import dataclass

HOUR, DAY = 3600.0, 86400.0
WINDOW = 30 * DAY
RECENT_WEIGHT = 50.0
RECENCY_HALF_LIFE = 3 * HOUR   # was 1.5 days, then 6 hours, until 2026-12-06 (see recency)
RECENT_DAYS = 7   # the speed is the slower of the 30-day average and this many days' average
PRICE_WINDOW = 7 * DAY   # the fair price reads only the sales of these days before the capture, when there are any; else the whole window
OUTLIER_Z = 3.5
MIN_SPREAD = 0.05   # in log price: with the cut above, nothing within about ±19 % of the median is an outlier


@dataclass(frozen=True)
class Sale:
    ts: float        # epoch seconds; for a daily figure, the middle of its day
    quantity: int    # units sold
    price: float     # kamas per unit


@dataclass(frozen=True)
class Summary:
    fair_price: float | None   # None: no sale in the window
    quantity: int              # units sold in the window, outliers left out
    sales: int                 # sales in the window
    outliers: int              # of which left out
    recent: int | None = None  # units sold in the RECENT_DAYS before the capture, outliers left out; None when not known

    @property
    def turnover(self) -> float:
        return (self.fair_price or 0.0) * self.quantity

    @property
    def per_day(self) -> float:
        """Units a day: the 30-day average, or the last week's if that is slower. A market that dried up must not be planned by the
        month's average (Magic Orange Dye, 2026-11-27: 81 a day over 30 days, 7 a day over the last 7)."""
        month = self.quantity / (WINDOW / DAY)
        return month if self.recent is None else min(month, self.recent / RECENT_DAYS)


def recency(age: float) -> float:
    """50 within the last hour, then halving every 3 hours; 0 outside the window. A sale 6 hours old counts 1/4 of a new one, a day-old one
    1/256 (it used to stop at 1, and a market that dropped kept the price of its busy old days: Magic Orange Dye, 2026-11-27).
    6 hours, not 1.5 days (2026-12-06): predicting each day's median sale price from the sales before it, 14 days x 9,949 items on all
    servers, the median error fell from 10.2 % (1.5 days) to 7.9 % (6 hours) and 7.7 % (3 hours, chosen for still more weight on
    recent sales). The 7-day price window changed none of these: older sales already weighed almost nothing."""
    if age > WINDOW:
        return 0.0
    return RECENT_WEIGHT * 2 ** (-max(age - HOUR, 0.0) / RECENCY_HALF_LIFE)


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights))
    half, run = sum(weights) / 2, 0.0
    for v, w in pairs:
        run += w
        if run >= half:
            return v
    return pairs[-1][0]


def outlier_mask(sales: list[Sale]) -> list[bool]:
    logs = [math.log(s.price) for s in sales]
    ones = [1.0] * len(logs)
    center = weighted_median(logs, ones)
    mad = weighted_median([abs(x - center) for x in logs], ones)
    spread = max(1.4826 * mad, MIN_SPREAD)
    return [abs(x - center) / spread > OUTLIER_Z for x in logs]


def summarize(sales: list[Sale], now: float, captured: float | None = None) -> Summary:
    """`captured`: when the item's sales were read from the game (its fetch); the price's 7 days count back from it, or from the newest
    sale when that is later. None: from now."""
    window = [s for s in sales if s.quantity > 0 and s.price > 0 and recency(now - s.ts) > 0]
    if not window:
        return Summary(None, 0, 0, 0)
    weights = [s.quantity * recency(now - s.ts) for s in window]
    out = outlier_mask(window)
    kept = [(s, w) for s, w, o in zip(window, weights, out) if not o]
    end = now if captured is None else max([captured, *(s.ts for s, _ in kept)])
    priced = [(s, w) for s, w in kept if end - s.ts <= PRICE_WINDOW] or kept   # no sale in those 7 days: the older ones, still by recency
    fair = sum(s.price * w for s, w in priced) / sum(w for _, w in priced)
    recent = sum(s.quantity for s, _ in kept if end - s.ts <= RECENT_DAYS * DAY)   # the week before the capture: sales after it are not known, not absent
    return Summary(fair, sum(s.quantity for s, _ in kept), len(window), sum(out), recent)
