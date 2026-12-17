"""Whether something covers a resource node on the game's screen (a menu, a window, a tooltip): its glow and value are then hidden, and
shown again when it is uncovered (any menu, wherever it is, however it was opened; only the covered nodes).

| Step | Rule |
|---|---|
| Points | per node, up to POINTS screen points inside the resource's own picture, away from its edge (nodeglow.sample_points): the glow is cut out there and the label is below, so the Helper never draws on them. A screen copy on today's Windows may include the Helper's own windows (the first version compared the whole spot, glow included: a menu under the glow did not hide it, and a hidden glow never came back) |
| Reference | READY_S after the node is first drawn (no menu can be open across a map change: the game forbids it), two reads in a row that agree become the uncovered look |
| Check | each read: a point has changed when its colour (the mean of it and its four neighbours) moved by more than TOL on any channel. COVERED of the points changed: hidden at once; CLEAR or fewer: shown at once |
| Cost | one small screen read per node (the box around its points). Every STEP_S at most, and never more than BUDGET of the time: a slow read stretches the wait |

Known limits: a character or monster standing on a node, or the game's own highlight of a node under the mouse, can hide its glow
meanwhile; a node that never holds still long enough to learn its look is never hidden.
"""

import time

POINTS = 24
TOL = 40            # 0-255, the largest channel's change
COVERED = 0.4       # of the points changed: covered
CLEAR = 0.2         # of the points changed or fewer: uncovered
READY_S = 0.6
STEP_S = 0.1
BUDGET = 0.02       # at most this share of the time spent reading the screen


def sample(raw: bytes, width: int, height: int, points) -> bytes:
    """RGB of each point (x, y inside the read box): the mean of it and its four neighbours. `raw` is BGRX, 4 bytes a pixel."""
    out = bytearray()
    for x, y in points:
        r = g = b = n = 0
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            px, py = x + dx, y + dy
            if 0 <= px < width and 0 <= py < height:
                i = (py * width + px) * 4
                b += raw[i]; g += raw[i + 1]; r += raw[i + 2]; n += 1
        out += bytes((r // n, g // n, b // n)) if n else b"\0\0\0"
    return bytes(out)


def changed(a: bytes, b: bytes, tol: int = TOL) -> float:
    """The share of points whose colour moved by more than `tol` on any channel."""
    count = len(a) // 3
    if not count or len(a) != len(b):
        return 1.0
    moved = sum(1 for i in range(0, len(a), 3) if max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2])) > tol)
    return moved / count


def box(points) -> tuple[int, int, int, int]:
    """The screen box (x, y, w, h) around points, one pixel to spare for the neighbours."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs) - 1, min(ys) - 1, max(xs) - min(xs) + 3, max(ys) - min(ys) + 3


class Cover:
    """`update(spots, grab)` -> the keys of the covered spots. `spots`: {key: tuple of screen points}; `grab(x, y, w, h)` -> (BGRX bytes,
    width, height) of the screen there, or None. A spot whose points change (the window moved, another zoom) learns again."""

    def __init__(self, clock=time.monotonic, timer=time.perf_counter):
        self.clock, self.timer = clock, timer
        self.spots: dict = {}       # key -> {"points", "since", "trial", "ref", "covered"}
        self.next = 0.0

    def reset(self) -> None:
        self.spots = {}

    def due(self) -> bool:
        return self.clock() >= self.next

    def update(self, spots: dict, grab) -> set:
        started, now = self.timer(), self.clock()
        for key in list(self.spots):
            if key not in spots or self.spots[key]["points"] != spots[key]:
                del self.spots[key]
        for key, points in spots.items():
            if not points:
                continue
            s = self.spots.setdefault(key, {"points": points, "since": now, "trial": None, "ref": None, "covered": False})
            if now - s["since"] < READY_S:
                continue
            x, y, w, h = box(points)
            got = grab(x, y, w, h)
            if got is None:
                continue
            raw, gw, gh = got
            colours = sample(raw, gw, gh, [(px - x, py - y) for px, py in points])
            if s["ref"] is None:   # still learning its uncovered look
                if s["trial"] is not None and changed(s["trial"], colours) <= CLEAR:
                    s["ref"] = colours
                s["trial"] = colours
                continue
            part = changed(s["ref"], colours)
            if part >= COVERED:
                s["covered"] = True
            elif part <= CLEAR:
                s["covered"] = False
        spent = self.timer() - started
        self.next = now + max(STEP_S, spent / BUDGET)   # a slow read waits longer: never more than BUDGET of the time
        return {key for key, s in self.spots.items() if s["covered"]}
