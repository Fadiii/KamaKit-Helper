"""Resource highlight: a coloured glow around (or, without its shape, a ring on) every resource node of the map that can be harvested now, by what one harvest is worth.

| Piece | Rule |
|---|---|
| Nodes | `client/nodes.py`: only the ready ones (not harvested, by anyone, since the map was entered) |
| Worth of a harvest | the average items one harvest gives at the character's profession level, with the node's bonus, times the item's fair price, less the 2 % fee. The range is the Map page's (`map.js` `mapRange`, docs/prototype/map-page.md "Harvest quantities"): fewest `1 + floor(L / 30)`, most `7 + floor(L / 10) - floor(R / 10)` (L the profession level, R the resource's), a confirmed exception (`yields`) wins; drinking water 5 to 10 |
| Bonus | a node left unharvested gives more: its bonus (%, from the game, `Node.bonus`) adds that share of the items harvested, rounded up (ASSUMPTION: 20 items at 10 % give 2 more; the rounding is not confirmed). The average is taken over every count of the range, each rounded on its own. Counted in the value, not shown (2026-12-16) |
| Colour | among the nodes of the map the character can harvest: orange for the least worth, yellow, green for the most (by rank, so a map of one resource is all green). Grey with "Lv N": the profession is below the resource's level. Blue-grey "?": no price yet |
| Data | `GET /api/helper/gathering?server=` (skills: profession, item, level; fair prices), fetched in the background and again every 10 minutes |

Profession levels come from the login; until they are known every node counts at the resource's own level and none is greyed.
"""

import json
import math
import threading
import time
import urllib.request
from dataclasses import dataclass

from kamakit.helper import i18n

REFRESH_S = 600.0
WATER_JOB, WATER_RANGE = 0, (5, 10)
BASE_JOB = 1
LOW, MID, HIGH = "#ff9a3c", "#ffe14d", "#3ddc97"
TOO_HIGH, NO_PRICE = "#8a8f99", "#7f93b5"


@dataclass(frozen=True)
class Mark:
    cell: int
    colour: str
    label: str
    worth: float | None = None
    uid: int = 0     # the node's: its glow's shape (helper/nodeglow.py)


def harvest_range(skill: dict, level: int, yields: dict) -> tuple[int, int]:
    """(fewest, most) items from one harvest: the Map page's `mapRange`."""
    if skill.get("job") == BASE_JOB or skill.get("fixed"):
        return 1, 1
    known = yields.get(str(skill.get("item")))
    if known:
        return int(known[0]), int(known[1])
    if skill.get("job") == WATER_JOB:
        return WATER_RANGE
    level = min(level, 200)
    fewest = 1 + level // 30
    return fewest, max(fewest, 7 + level // 10 - int(skill.get("level") or 1) // 10)


def average_items(low: int, high: int, bonus: int = 0) -> float:
    """The average items of one harvest: every count from `low` to `high` equally likely (unverified, as on the Map page), each with its bonus
    rounded up."""
    counts = range(low, high + 1)
    return sum(q + math.ceil(q * bonus / 100) for q in counts) / len(counts)


def short(kamas: float) -> str:
    """2400 -> 2.4k, 1250000 -> 1.3M (a decimal comma in French)."""
    if kamas < 1000:
        text = str(round(kamas))
    elif kamas < 1_000_000:
        text = f"{kamas / 1000:.1f}".rstrip("0").rstrip(".") + "k"
    else:
        text = f"{kamas / 1_000_000:.1f}".rstrip("0").rstrip(".") + "M"
    return text.replace(".", ",") if i18n.current() == "fr" else text


def blend(a: str, b: str, t: float) -> str:
    x, y = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(p + (q - p) * t):02x}" for p, q in zip(x, y))


def colour_at(t: float) -> str:
    """0 the least worth (orange) to 1 the most (green), through yellow."""
    return blend(LOW, MID, t * 2) if t < 0.5 else blend(MID, HIGH, (t - 0.5) * 2)


def marks(nodes, data: dict | None, jobs: dict[int, int] | None) -> list[Mark]:
    """One mark per ready node whose skill harvests something (`data`: the /api/helper/gathering answer; `jobs`: profession id -> level,
    None while not known)."""
    if not data:
        return []
    skills = {s["id"]: s for s in data.get("skills", [])}
    prices, yields, fee = data.get("prices") or {}, data.get("yields") or {}, float(data.get("fee") or 0)
    out, worths = [], []
    for node in nodes:
        skill = skills.get(node.skill)
        if skill is None:
            continue
        need = int(skill.get("level") or 1)
        job = skill.get("job")
        level = need if jobs is None or job == WATER_JOB else jobs.get(job, 0)
        if job != WATER_JOB and jobs is not None and level < need:
            out.append(Mark(node.cell, TOO_HIGH, i18n.t("Lv {level}", level=need), uid=node.uid))
            continue
        price = prices.get(str(skill.get("item")))
        if not price:
            out.append(Mark(node.cell, NO_PRICE, "?", uid=node.uid))
            continue
        low, high = harvest_range(skill, level, yields)
        bonus = getattr(node, "bonus", 0)
        worth = average_items(low, high, bonus) * float(price) * (1 - fee)
        worths.append(worth)
        out.append(Mark(node.cell, "", short(worth), worth, node.uid))
    ranks = sorted(set(worths))
    place = {w: (i / (len(ranks) - 1) if len(ranks) > 1 else 1.0) for i, w in enumerate(ranks)}
    return [Mark(m.cell, colour_at(place[m.worth]), m.label, m.worth, m.uid) if m.worth is not None else m for m in out]


class Gathering:
    """The skills and prices, fetched in the background; `get(server)` answers at once with what it has (None at first)."""

    def __init__(self, base: str, log=print, token: str | None = None, fetch=None, clock=time.monotonic):
        self.base, self.log, self.token, self.clock = base.rstrip("/"), log, token, clock
        self.fetch = fetch or self._fetch
        self.data: dict | None = None
        self.server: int | None = None
        self.at = -REFRESH_S
        self._busy = False

    def _fetch(self, server: int | None) -> dict:
        query = f"?server={server}" if server is not None else ""
        headers = {"X-Dashboard": "1", **i18n.headers(), **({"Authorization": f"Bearer {self.token}"} if self.token else {})}
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/api/helper/gathering{query}", headers=headers), timeout=20) as r:
            return json.loads(r.read())

    def get(self, server: int | None) -> dict | None:
        if not self._busy and (server != self.server or self.clock() - self.at >= REFRESH_S):
            self._busy = True
            self.at = self.clock()   # a failure waits for the next refresh too

            def run():
                try:
                    self.data, self.server = self.fetch(server), server
                except Exception as e:   # noqa: BLE001 - the site away: the rings wait for the next try
                    self.log(f"helper: resource highlight: {type(e).__name__}: {e}")
                finally:
                    self._busy = False
            threading.Thread(target=run, daemon=True).start()
        return self.data if self.server == server else None
