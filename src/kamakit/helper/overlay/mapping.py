"""Map cell -> pixel in the game window.

The client lays a roleplay map out in world units: a cell is 86 wide and 43 high (`ShaderService.CellWidthInUnit/HeightInUnit`), and
a 4:3 map is 14.5 x 20.5 cells (Map43WidthInCells/HeightInCells), found in the Cpp2IL dump. How the camera fits that box to the window
is not in that dump; measured instead (2026-12-16, three resource nodes of Amakna [0,-2] in a 1920 x 1080 screenshot, against their
positions in the map file): the game shows VIEW_H = 1000 world units of height (1.080 px per unit; two nodes 860 units apart agree to
0.3 %) and puts the map file's origin, the map's centre, in the middle of the window, to 1 px across and about 4 px down. In the cell
units used here that centre is (MAP_W / 2, MAP_H / 2 + ANCHOR_DY): an element's foot is ANCHOR_DY below its map-file position
(helper/nodeglow.py). That is the default view. ASSUMPTION: the same for other window sizes (height fitted, unless the window is too
narrow for the map). A calibration can still correct it: click where the game draws a few known cells (your character, an NPC) and
`fit` solves one scale and an offset. Calibrations saved before this rule (key "calibration") are not used: they were fitted to the
old guess, by hand, and were less exact (1.094 against 1.080 on one test machine).

Not handled: cell altitude (it lifts a cell on screen), and 16:9 maps (22.5 x 23.5 cells), whose cell numbering we do not extract.
"""

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from kamakit.pathing.geometry import CELL_COUNT, to_screen

CELL_W, CELL_H = 86.0, 43.0
MAP_W, MAP_H = 14.5 * CELL_W, 20.5 * CELL_H   # a 4:3 map in world units: 1247 x 881.5
VIEW_H = 1000.0     # world units the game shows in the window's height (measured, see above)
ANCHOR_DY = 64.5    # from a map element's position down to its foot (its cell's centre), docs/prototype/map-elements.md
CALIBRATION = "calibration2"   # saved per window size; "calibration" held the ones fitted to the old guess
if getattr(sys, "frozen", False):   # the packaged program keeps its calibration with the user's other settings
    CONFIG = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "KamaKit" / "overlay.json"
else:
    CONFIG = Path(__file__).resolve().parents[4] / "data" / "config" / "helper.json"


def cell_world(cell: int) -> tuple[float, float]:
    """Centre of a cell in world units: the grid is in half-cell steps, odd rows shifted half a cell right."""
    sx, sy = to_screen(cell)
    return (sx + 1) * CELL_W / 2, (sy + 1) * CELL_H / 2


@dataclass(frozen=True)
class View:
    """pixel = offset + scale * world, in the game window's client area."""
    scale: float
    ox: float
    oy: float

    def to_px(self, cell: int) -> tuple[float, float]:
        u, v = cell_world(cell)
        return self.ox + self.scale * u, self.oy + self.scale * v


def default_view(width: float, height: float) -> View:
    """The game's own camera (measured): VIEW_H world units of height, the map's centre in the middle of the window."""
    scale = min(height / VIEW_H, width / MAP_W)
    return View(scale, width / 2 - scale * MAP_W / 2, height / 2 - scale * (MAP_H / 2 + ANCHOR_DY))


def fit(points: list[tuple[int, tuple[float, float]]], base: View) -> View:
    """The view that best puts each cell at the pixel the player clicked for it. One point only moves the picture (the scale stays
    `base`'s); two or more cells in different places also solve the scale (least squares, one scale for both axes)."""
    points = [(c, p) for c, p in points if 0 <= c < CELL_COUNT]
    if not points:
        return base
    uv = [cell_world(c) for c, _ in points]
    xy = [p for _, p in points]
    mu, mv = sum(u for u, _ in uv) / len(uv), sum(v for _, v in uv) / len(uv)
    mx, my = sum(x for x, _ in xy) / len(xy), sum(y for _, y in xy) / len(xy)
    spread = sum((u - mu) ** 2 + (v - mv) ** 2 for u, v in uv)
    scale = base.scale
    if spread > 1e-6 and len(points) > 1:
        scale = sum((u - mu) * (x - mx) + (v - mv) * (y - my) for (u, v), (x, y) in zip(uv, xy)) / spread
        if not 0.05 < scale < 20:   # clicks that make no sense (the same spot twice, a wild slip): keep what we had
            scale = base.scale
    return View(scale, mx - scale * mu, my - scale * mv)


def load(width: int, height: int, path: Path = CONFIG) -> View:
    """The saved calibration for this window size, else the default guess."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))[CALIBRATION][f"{width}x{height}"]
        return View(float(saved["scale"]), float(saved["ox"]), float(saved["oy"]))
    except (OSError, ValueError, KeyError, TypeError):
        return default_view(width, height)


def update_config(changes: dict, path: Path = CONFIG) -> None:
    """Merge `changes` (top-level keys) into the helper's config file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.update(changes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def save(width: int, height: int, view: View, path: Path = CONFIG) -> None:
    try:
        calibration = json.loads(path.read_text(encoding="utf-8")).get(CALIBRATION, {})
    except (OSError, ValueError):
        calibration = {}
    calibration[f"{width}x{height}"] = {k: round(v, 4) for k, v in asdict(view).items()}
    update_config({CALIBRATION: calibration}, path)


def load_config(path: Path = CONFIG) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
