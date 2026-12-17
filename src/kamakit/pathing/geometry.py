"""Roleplay map grid geometry.

A map is 560 cells: 40 half-rows of 14, each odd half-row shifted half a cell
right (isometric diamonds). Layout carried over from Dofus 2 and confirmed by
Dofus 3 map assets (cellsData has 560 entries). Direction numbering follows
Dofus 2's DirectionsEnum; verify against captured movement messages.
"""

WIDTH = 14
HEIGHT = 40
CELL_COUNT = WIDTH * HEIGHT

# Screen directions. Diagonals (odd) cross a diamond edge; even ones cut a corner.
RIGHT, DOWN_RIGHT, DOWN, DOWN_LEFT, LEFT, UP_LEFT, UP, UP_RIGHT = range(8)
DIRECTIONS = range(8)

# Screen offsets in half-cell units: (dx, dy).
_OFFSETS = {
    RIGHT: (2, 0), DOWN_RIGHT: (1, 1), DOWN: (0, 2), DOWN_LEFT: (-1, 1),
    LEFT: (-2, 0), UP_LEFT: (-1, -1), UP: (0, -2), UP_RIGHT: (1, -1),
}

# The two diamond-edge neighbours a corner-cutting move squeezes between.
CORNER_FLANKS = {
    RIGHT: (UP_RIGHT, DOWN_RIGHT), DOWN: (DOWN_RIGHT, DOWN_LEFT),
    LEFT: (DOWN_LEFT, UP_LEFT), UP: (UP_LEFT, UP_RIGHT),
}


def to_screen(cell: int) -> tuple[int, int]:
    row, col = divmod(cell, WIDTH)
    return 2 * col + (row & 1), row


def from_screen(sx: int, sy: int) -> int | None:
    if not 0 <= sy < HEIGHT or (sx - (sy & 1)) % 2:
        return None
    col = (sx - (sy & 1)) // 2
    if not 0 <= col < WIDTH:
        return None
    return sy * WIDTH + col


def neighbour(cell: int, direction: int) -> int | None:
    sx, sy = to_screen(cell)
    dx, dy = _OFFSETS[direction]
    return from_screen(sx + dx, sy + dy)


def direction_between(a: int, b: int) -> int:
    """Direction of a single step from a to adjacent cell b."""
    for d in DIRECTIONS:
        if neighbour(a, d) == b:
            return d
    raise ValueError(f"cells {a} and {b} are not adjacent")


def distance(a: int, b: int) -> int:
    """Steps between two cells with 8-direction movement."""
    ax, ay = to_screen(a)
    bx, by = to_screen(b)
    dx, dy = abs(ax - bx), abs(ay - by)
    # A diagonal step covers (1,1); a straight step covers (2,0) or (0,2).
    diag = min(dx, dy)
    return diag + (max(dx, dy) - diag) // 2


# Map edges. A border cell's mapChangeData has bit d set when the character can
# leave in screen direction d; corner cells count for both sides. Formulas from
# Dofus 2 community code, consistent with Dofus 3 data (corner cell 0 = UP|UP_RIGHT).
MAP_RIGHT, MAP_LEFT, MAP_TOP, MAP_BOTTOM = "right", "left", "top", "bottom"
MAP_SIDES = (MAP_RIGHT, MAP_LEFT, MAP_TOP, MAP_BOTTOM)


def exits(cell: int, change: int) -> set[str]:
    """Map sides this cell lets the character leave through."""
    sides = set()
    right_edge = (cell + 1) % WIDTH == 0
    left_edge = cell % WIDTH == 0
    if change & 1 or (right_edge and change & (2 | 128)):
        sides.add(MAP_RIGHT)
    if change & 16 or (left_edge and change & (8 | 32)):
        sides.add(MAP_LEFT)
    if change & 64 or (cell < 2 * WIDTH and change & (32 | 128)):
        sides.add(MAP_TOP)
    if change & 4 or (cell >= CELL_COUNT - 2 * WIDTH and change & (2 | 8)):
        sides.add(MAP_BOTTOM)
    return sides


def arrival_cell(cell: int, side: str) -> int:
    """Cell the character appears on in the neighbouring map."""
    return {
        MAP_RIGHT: cell - (WIDTH - 1),
        MAP_LEFT: cell + (WIDTH - 1),
        MAP_TOP: cell + CELL_COUNT - 2 * WIDTH,
        MAP_BOTTOM: cell - (CELL_COUNT - 2 * WIDTH),
    }[side]
