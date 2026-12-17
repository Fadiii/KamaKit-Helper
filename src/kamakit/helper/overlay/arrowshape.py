"""The arrow's outline: a chunky down-pointing arrow with every corner rounded, turnable to point any of four ways. Pure geometry, shared by both ways of drawing it."""

import math

# Tip at (0, 0), pointing down; y grows downward, so the arrow is drawn above it. Units are pixels at scale 1.
SHAPE = [(0, 0), (-13, -15), (-5.5, -15), (-5.5, -30), (5.5, -30), (5.5, -15), (13, -15)]
CORNER = 3.4     # radius of the rounding
STROKE = 3.2     # black outline width


def rounded_polygon(points: list[tuple[float, float]], radius: float, steps: int = 8) -> list[tuple[float, float]]:
    """The polygon with each corner replaced by a curve: it starts `radius` before the corner (less on a short edge) and ends the same
    distance after it, bending through the corner point (a quadratic Bezier)."""
    out = []
    n = len(points)
    for i in range(n):
        (x0, y0), (x1, y1), (x2, y2) = points[i - 1], points[i], points[(i + 1) % n]
        a, b = math.hypot(x0 - x1, y0 - y1), math.hypot(x2 - x1, y2 - y1)
        d = min(radius, a / 2, b / 2)
        sx, sy = x1 + (x0 - x1) / a * d, y1 + (y0 - y1) / a * d
        ex, ey = x1 + (x2 - x1) / b * d, y1 + (y2 - y1) / b * d
        for s in range(steps + 1):
            t = s / steps
            out.append(((1 - t) ** 2 * sx + 2 * (1 - t) * t * x1 + t * t * ex, (1 - t) ** 2 * sy + 2 * (1 - t) * t * y1 + t * t * ey))
    return out


# The arrow turned to point somewhere else, tip still at (0, 0): the body trails behind it.
TURN = {"down": lambda x, y: (x, y), "right": lambda x, y: (y, -x), "left": lambda x, y: (-y, x), "up": lambda x, y: (-x, -y)}
UNIT = {"down": (0, 1), "right": (1, 0), "left": (-1, 0), "up": (0, -1)}   # the way each one points on the screen


def shape(scale: float, heading: str = "down") -> list[tuple[float, float]]:
    turn = TURN[heading]
    return rounded_polygon([turn(x * scale, y * scale) for x, y in SHAPE], CORNER * scale)
