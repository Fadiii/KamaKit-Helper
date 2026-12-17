"""The glow around a resource node: a band of the node's colour that follows the exact outline of its picture (the resource highlight,
docs/prototype/resource-highlight.md "Glow").

| Piece | Rule |
|---|---|
| Shape | the outline of the node's sprite in its ready pose, from the game's files (gamedata/nodeshapes.py), a 1-bit mask at `scale` px per world unit, its top-left corner (`x`, `y`, y up) from the node's anchor |
| Where | the map file's position of the node (`x`, `y`: centre origin, y up) in the overlay's world units (helper/overlay/mapping.py): `x + MAP_W / 2`, `MAP_H / 2 - y`, then ANCHOR_DY lower: every animated node of the map files sits exactly that far above the centre of its cell (docs/prototype/map-elements.md), and the plant's foot is its cell. ASSUMPTION: the picture's own origin is that foot (the Wild Mint's base is at y = 0); one world unit of the picture is one of the map (its parts are in 4x-texture pixels, drawn at 0.25). Not yet seen on a real screen |
| Mirror and size | the node's scale in the map file (x -1: mirrored) |
| Look | `soft_glow`: on Windows, a real glow (blurred, fading, per-pixel alpha) in small layered windows under the overlay (overlay/layered.py `GlowLayer`), drawn once per sprite, size and colour, then only placed: no CPU while nothing changes. Elsewhere (tests, other systems) `glow`, a solid and dotted band on the overlay's canvas, which has one see-through colour. The resource itself stays visible inside |
| Data | `GET /api/helper/node-shapes/all`: every node and shape (about 0.5 MB, gzip), fetched once in the background at start; until it is there no node is marked (no ring first, then a glow); if it fails, rings |
"""

import base64
import gzip
import io
import json
import threading
import urllib.request
from collections import OrderedDict

from kamakit.helper import i18n

from kamakit.helper.overlay.mapping import ANCHOR_DY   # from an animated node's position down to its cell's centre
KEEP_MAPS = 30


def anchor(x: float, y: float) -> tuple[float, float]:
    """A node's map-file position -> the overlay's world units of its foot."""
    from kamakit.helper.overlay.mapping import MAP_H, MAP_W
    return x + MAP_W / 2, MAP_H / 2 - y + ANCHOR_DY


def glow(shape: dict, data_scale: float, px_per_unit: float, sx: float, sy: float, colour: str, band: int = 2, dots: int = 2):
    """(RGBA image, left, top): the glow picture, and its top-left corner in screen px from the node's foot. Every pixel is either
    fully drawn or fully clear."""
    from PIL import Image, ImageChops, ImageFilter
    mask = Image.open(io.BytesIO(base64.b64decode(shape["mask"]))).convert("L")
    k = px_per_unit / data_scale
    w, h = max(1, round(mask.width * k * abs(sx))), max(1, round(mask.height * k * abs(sy)))
    mask = mask.resize((w, h), Image.BILINEAR).point(lambda a: 255 if a >= 128 else 0)
    if sx < 0:
        mask = mask.transpose(Image.FLIP_LEFT_RIGHT)
    if sy < 0:
        mask = mask.transpose(Image.FLIP_TOP_BOTTOM)
    pad = band + dots + 1
    big = Image.new("L", (w + 2 * pad, h + 2 * pad))
    big.paste(mask, (pad, pad))
    inner = big.filter(ImageFilter.MaxFilter(2 * band + 1))
    outer = big.filter(ImageFilter.MaxFilter(2 * (band + dots) + 1))
    checker = Image.new("L", big.size)
    checker.putdata([255 if (i % big.width + i // big.width) % 2 == 0 else 0 for i in range(big.width * big.height)])
    ring = ImageChops.subtract(inner, big)
    soft = ImageChops.multiply(ImageChops.subtract(outer, inner), checker)
    alpha = ImageChops.lighter(ring, soft)
    out = Image.new("RGBA", big.size, colour)
    out.putalpha(alpha)
    # the shape's top-left corner from the foot, mirrored with the node
    left = shape["x"] * abs(sx) * px_per_unit
    top = -shape["y"] * abs(sy) * px_per_unit
    if sx < 0:
        left = -left - w
    if sy < 0:
        top = -top - h
    return out, left - pad, top - pad


def _mask_at(shape: dict, data_scale: float, px_per_unit: float, sx: float, sy: float, pad: int):
    """The shape's mask at the screen's size, mirrored with the node, smooth-edged (grey on the edge), with `pad` clear pixels around it;
    and where its top-left corner falls from the node's foot (screen px)."""
    from PIL import Image
    mask = Image.open(io.BytesIO(base64.b64decode(shape["mask"]))).convert("L")
    k = px_per_unit / data_scale
    w, h = max(1, round(mask.width * k * abs(sx))), max(1, round(mask.height * k * abs(sy)))
    mask = mask.resize((w, h), Image.BILINEAR)
    if sx < 0:
        mask = mask.transpose(Image.FLIP_LEFT_RIGHT)
    if sy < 0:
        mask = mask.transpose(Image.FLIP_TOP_BOTTOM)
    big = Image.new("L", (w + 2 * pad, h + 2 * pad))
    big.paste(mask, (pad, pad))
    left = shape["x"] * abs(sx) * px_per_unit
    top = -shape["y"] * abs(sy) * px_per_unit
    if sx < 0:
        left = -left - w
    if sy < 0:
        top = -top - h
    return big, left - pad, top - pad


def sample_points(shape: dict, data_scale: float, px_per_unit: float, sx: float, sy: float, count: int = 24) -> list[tuple[int, int]]:
    """Up to `count` points inside the resource's own picture, away from its edge (screen px from the node's foot): where the glow is
    cut out, so the Helper never draws there (helper/occlusion.py reads them). Spread over the picture on a grid."""
    from PIL import ImageFilter
    mask, left, top = _mask_at(shape, data_scale, px_per_unit, sx, sy, 0)
    mask = mask.point(lambda v: 255 if v >= 128 else 0)
    inner = []
    for size in (7, 5, 3, 1):   # as far from the edge as the picture allows (thin stems: closer)
        core = mask.filter(ImageFilter.MinFilter(size)) if size > 1 else mask
        data, w = core.tobytes(), core.width
        inner = [(i % w, i // w) for i, v in enumerate(data) if v == 255]
        if len(inner) >= count:
            break
    if not inner:
        return []
    step = max(1, len(inner) // count)
    return [(round(left + x), round(top + y)) for x, y in inner[::step][:count]]


def soft_glow(shape: dict, data_scale: float, px_per_unit: float, sx: float, sy: float, colour: str, radius: float = 5.0):
    """(premultiplied BGRA bytes, width, height, left, top): a real glow, for a window with per-pixel alpha (overlay/layered.py
    GlowLayer): the shape blurred and brightened in the node's colour, strongest at the outline and fading over `radius` px, cleared
    inside the shape so the resource itself stays as the game draws it. A few milliseconds per picture, made once per sprite, size
    and colour."""
    from PIL import Image, ImageChops, ImageFilter
    pad = int(radius * 2.5) + 2
    mask, left, top = _mask_at(shape, data_scale, px_per_unit, sx, sy, pad)
    halo = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * 3.2)))
    edge = mask.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: min(255, int(v * 2.5)))   # a brighter rim right at the outline
    inside = mask.filter(ImageFilter.GaussianBlur(0.8)).point(lambda v: min(255, int(v * 1.6)))   # cut smooth: no stair steps inside
    alpha = ImageChops.multiply(ImageChops.lighter(halo, edge), ImageChops.invert(inside))
    rgb = tuple(int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    image = Image.new("RGBA", mask.size, rgb + (255,))
    image.putalpha(alpha)
    r, g, b, a = image.convert("RGBa").split()   # premultiplied, as UpdateLayeredWindow wants
    return Image.merge("RGBA", (b, g, r, a)).tobytes(), mask.width, mask.height, left, top


def label(text: str, colour: str, px: float, font_file) -> tuple[bytes, int, int]:
    """(premultiplied BGRA bytes, width, height): a node's value, smooth: drawn at 4x in its colour with a dark outline, then shrunk
    (tkinter's text on the see-through overlay has jagged edges). Made once per text, colour and size."""
    from PIL import Image, ImageDraw, ImageFont
    big = 4
    try:
        font = ImageFont.truetype(str(font_file), max(6, round(px * big)))
    except OSError:
        font = ImageFont.load_default(max(6, round(px * big)))
    stroke = max(1, round(px * big * 0.16))
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    x0, y0, x1, y1 = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
    pad = big
    image = Image.new("RGBA", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rgb = tuple(int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    at = (pad - x0, pad - y0)
    draw.text(at, text, font=font, fill=(16, 16, 16, 235), stroke_width=stroke, stroke_fill=(16, 16, 16, 235))
    draw.text(at, text, font=font, fill=rgb + (255,), stroke_width=max(1, round(big * 0.35)), stroke_fill=rgb + (255,))   # a touch bolder
    w, h = max(1, round(image.width / big)), max(1, round(image.height / big))
    small = image.resize((w, h), Image.LANCZOS)
    r, g, b, a = small.convert("RGBa").split()
    return Image.merge("RGBA", (b, g, r, a)).tobytes(), w, h


class Shapes:
    """Every node shape, fetched once in the background when the Helper starts (`/api/helper/node-shapes/all`, about 0.5 MB): the glow
    is then drawn as soon as a map's nodes are known. `get(map_id)` is None while that fetch runs, then the map's nodes and the shapes
    (the same object for a map each time). `failed`: the site could not give them (the rings are drawn instead)."""

    def __init__(self, base: str, log=print, fetch=None):
        self.base, self.log = base.rstrip("/"), log
        self.fetch = fetch or self._fetch
        self.data: dict | None = None
        self.failed = False
        self._maps: OrderedDict[int, dict] = OrderedDict()
        self._started = False

    def _fetch(self) -> dict:
        headers = {"X-Dashboard": "1", **i18n.headers()}
        with urllib.request.urlopen(urllib.request.Request(f"{self.base}/api/helper/node-shapes/all", headers=headers), timeout=60) as r:
            return json.loads(gzip.decompress(r.read()))

    def start(self) -> None:
        if self._started:
            return
        self._started = True

        def run():
            try:
                self.data = self.fetch()
            except Exception as e:   # noqa: BLE001 - the site away: rings instead of glows
                self.failed = True
                self.log(f"helper: node shapes: {type(e).__name__}: {e}")
        threading.Thread(target=run, daemon=True).start()

    def get(self, map_id: int | None) -> dict | None:
        self.start()
        if map_id is None or self.data is None:
            return None
        if map_id not in self._maps:
            self._maps[map_id] = {"scale": self.data.get("scale"), "nodes": self.data.get("maps", {}).get(str(map_id), []),
                                  "shapes": self.data.get("shapes", {})}
            while len(self._maps) > KEEP_MAPS:
                self._maps.popitem(last=False)
        return self._maps[map_id]
