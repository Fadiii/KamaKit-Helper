"""Which marketplace lots to buy to cover a need.

The marketplace shows, per item, only the cheapest listing of each lot size (1, 10, 100, 1000). Buying one reveals the next
cheapest of that size. So we plan with what is visible, as if each size could be bought again at its current price, buy one
lot, look at the new price and plan again. 1000-lots are never bought.

The rule for overbuying: pick the set of lots with the lowest **net cost**, which is what we pay minus what the extra units are
worth to us. Extra units are credited at `salvage` (default half) of their fair price, and only up to as many as we need: a
100-lot for a need of 35 can win on price.

  need 1,  1x 500, 10x 3,000 (fair 300)  -> 1x        (500 < 3,000 - 150)
  need 15, 1x 500, 10x 3,000             -> 2 x 10x   (6,000 - 750 = 5,250 < 10x + 5 x 1x = 5,500)
  need 35, 10x 3,000, 100x 10,000        -> 100x      (10,000 - 5,250 < 4 x 10x = 12,000 - 750)
"""

from dataclasses import dataclass, field

LOT_SIZES = (1, 10, 100)   # the sizes we buy: the game also lists 1000-lots, which we never take (2026-11-05)
OBSERVED_SIZES = (1, 10, 100, 1000)   # the sizes the Helper reports and the site stores: a 1000-lot is seen (the Pet Leveling overlay prices it), never planned with
SALVAGE = 0.5


@dataclass(frozen=True)
class LotPlan:
    counts: dict[int, int] = field(default_factory=dict)   # lot size -> how many lots
    paid: float = 0.0                                        # kamas out of pocket
    units: int = 0
    need: int = 0
    credit: float = 0.0                                      # what the extra units are worth to us

    @property
    def net(self) -> float:
        return self.paid - self.credit

    @property
    def extra(self) -> int:
        return self.units - self.need


def plan_lots(need: int, offers: dict[int, float | None], fair: float, salvage: float = SALVAGE) -> LotPlan | None:
    """The cheapest way (net) to get at least `need` units from `offers` (lot size -> price of one lot, None: none listed).
    None when nothing is listed. Ties go to fewer units, then fewer lots."""
    if need <= 0:
        return LotPlan()
    sizes = sorted(s for s, p in offers.items() if s in LOT_SIZES and p is not None and p > 0)
    if not sizes:
        return None
    top = need + sizes[-1] - 1            # past this, a smaller set of lots already covers the need
    inf = float("inf")
    paid = [0.0] + [inf] * top             # paid[q]: cheapest way to get exactly q units
    last = [0] * (top + 1)
    for q in range(1, top + 1):
        for s in sizes:
            if s <= q and paid[q - s] + offers[s] < paid[q]:
                paid[q], last[q] = paid[q - s] + offers[s], s
    best = None
    for q in range(need, top + 1):
        if paid[q] == inf:
            continue
        credit = salvage * fair * min(q - need, need)
        key = (paid[q] - credit, q)
        if best is None or key < best[0]:
            best = (key, q, credit)
    _, q, credit = best
    counts: dict[int, int] = {}
    total, r = paid[q], q
    while r:
        counts[last[r]] = counts.get(last[r], 0) + 1
        r -= last[r]
    return LotPlan(counts, total, q, need, credit)


def next_lot(plan: LotPlan, offers: dict[int, float | None]) -> int | None:
    """The lot size to buy first from a plan: the cheapest per unit."""
    return min(plan.counts, key=lambda s: (offers[s] / s, -s)) if plan.counts else None
