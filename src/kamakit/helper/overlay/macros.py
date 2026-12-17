"""Macros: what the little icon bar holds and how it is laid out. No drawing here (macrowin.py draws it); no tkinter, so tests run anywhere.

A macro is a saved command (text) and an icon: one of the built-in symbols, or the picture of a game item (ITEM_GROUPS). A click on the icon copies the command. At most 10; a "+" cell always follows the last
one (until there are 10). Icons never grow past MAX_ICON: the window's size decides how many fit in a row and the rest wrap to the next.
A window that is taller than it is wide runs top to bottom and wraps to the next column; otherwise it runs left to right and wraps to the next row.
"""

import math

from kamakit.helper.i18n import N_

MAX_MACROS = 10
MIN_ICON, MAX_ICON, DEFAULT_ICON = 14, 56, 34
GAP, PAD = 0, 0   # icons touch each other and the window's edge: no padding
MIN_W = MIN_H = 2 * PAD + MIN_ICON

# (symbol, background): a picture to choose from; the list may grow at the end, a saved macro keeps its position
PALETTE = ("#3b6ea8", "#a8503b", "#4c8f55", "#8a5ba8", "#a8923b", "#3b9aa8", "#a83b6e", "#6b6f7a")
SYMBOLS = ("★", "♥", "♦", "♣", "♠", "☀", "☾", "⚡", "⚔", "⚑", "⚓", "⚙", "☠", "✉", "✈", "☎", "♪", "✿", "☺", "⌂",
           "⌛", "✂", "✎", "☕", "♻", "⚠", "❖", "✚", "➤", "✔")
NUMBERS = tuple(str(n) for n in range(1, 11))
LETTERS = tuple(chr(c) for c in range(ord("A"), ord("Z") + 1))
ICONS = tuple((s, PALETTE[i % len(PALETTE)]) for i, s in enumerate(SYMBOLS + NUMBERS + LETTERS))   # a saved macro keeps its position: only add at the end
# the built-in icon tabs of the configuration window: (name, first icon, end)
ICON_GROUPS = ((N_("Symbols"), 0, len(SYMBOLS)), ("1-10", len(SYMBOLS), len(SYMBOLS) + len(NUMBERS)), ("A-Z", len(SYMBOLS) + len(NUMBERS), len(ICONS)))


# game items to use as an icon, a few from each kind (item ids of the game data; the picture comes from the site: /icon/<id>.webp). Names are for the hover text
ITEM_GROUPS = (
    (N_('Equipment'), (
        (10631, "Goboff's Amulet"),
        (13297, 'Staypul Ring'),
        (2524, 'Viootifool Belt'),
        (11355, "Grouillot's Boots"),
        (21010, 'Chronomagic Suit'),
        (12414, 'Perfect Little Vulkanian Backpack'),
        (17627, 'Experimental Foam Shield'),
        (202, 'Raziel'),
        (640, 'Rento Bow'),
        (1131, 'Clergy Wand'),
        (201, 'Hook'),
        (1372, "Otof'Mai'We Daggers"),
        (1393, 'The Metronome'),
        (478, 'Hornbeam Pruner'),
        (13344, 'Dolmanax'),
    )),
    (N_('Resources'), (
        (2021, 'Bright Hop'),
        (9382, 'Blopshroom Flower'),
        (395, 'Five-Leaf Clover'),
        (7015, 'Bamboo Shoots'),
        (443, 'Cobalt'),
        (1794, 'Ediem Carp'),
        (315, 'Diamond'),
        (2306, 'Crackler Heart'),
        (1141, 'Earth Kwak Feather'),
        (2555, 'Leather Drive Belt'),
        (880, 'Royal Gobball Wool'),
        (1613, 'Crocodyl Chief Scale'),
        (33530, 'Rhineetle Claw'),
        (17133, 'Maggoty Carrion'),
        (2331, 'Aubergine'),
    )),
    (N_('Consumables'), (
        (21167, 'Experience Tempotion'),
        (2151, 'Rasputin Cake'),
        (16840, 'Bworkball Beer'),
        (10219, 'Sram Elixir'),
        (1756, 'Fried Igloo Fish'),
        (17170, 'Fortifying Astrubian Fritter'),
        (21674, 'Frosty Drink'),
        (10384, 'Butcher Scroll'),
        (800, 'Great Agility Scroll'),
        (13443, 'Strawberry Lolly Flavour'),
    )),
    (N_('Runes'), (
        (10616, 'Ra Trp Per Rune'),
        (30695, 'Ra Earth Res Rune'),
        (11641, 'Ap Res Rune'),
        (7508, 'Signature Rune'),
    )),
    (N_('Generic'), (
        (7908, 'Koolich Cavern Key'),
        (32625, 'Simbadas Chest'),
        (9525, "St. Ballotwine's Day Gift"),
        (7966, 'Sack of Five-Leaf Clovers'),
        (15206, 'Orichor'),
        (29100, 'Demonic Soul Stone'),
        (32527, 'Seemyool Multiplier Net'),
        (7892, 'Willy Peninzias'),
        (32943, "Spykting's Map"),
        (8814, 'Purse of 5,000 Kamas'),
        (22082, 'Al Howin Haven Bag Popocket'),
        (13392, 'Boo Ming'),
    )),
)
ITEM_NAMES = {i: n for _, items in ITEM_GROUPS for i, n in items}


class Macros:
    def __init__(self, saved=None):
        saved = saved if isinstance(saved, dict) else {}
        self.items: list[dict] = []
        for it in saved.get("items") or []:
            if isinstance(it, dict) and isinstance(it.get("command"), str) and it["command"].strip() and len(self.items) < MAX_MACROS:
                icon = it.get("icon")
                item = it.get("item")
                self.items.append({"command": it["command"], "icon": icon if isinstance(icon, int) and 0 <= icon < len(ICONS) else 0,
                                   "item": item if type(item) is int and item > 0 else None})   # a game item's picture, when one was chosen
        self.open = saved.get("open") is True    # hidden until the player asks for it; it comes back as it was left
        g = saved.get("box")
        g = list(g) if isinstance(g, (list, tuple)) and len(g) == 4 else [None] * 4
        self.x, self.y, self.w, self.h = (round(v) if isinstance(v, (int, float)) else None for v in g)

    def cells(self) -> int:
        """Icons drawn: the macros and the "+" after them (not once there are 10)."""
        return len(self.items) + (1 if len(self.items) < MAX_MACROS else 0)

    def add(self, command: str, icon: int, item: int | None = None) -> bool:
        command = command.strip()
        if not command or len(self.items) >= MAX_MACROS:
            return False
        self.items.append({"command": command, "icon": icon if 0 <= icon < len(ICONS) else 0, "item": item if type(item) is int and item > 0 else None})
        return True

    def update(self, index: int, command: str, icon: int, item: int | None = None) -> bool:
        command = command.strip()
        if not command or not 0 <= index < len(self.items):
            return False
        self.items[index] = {"command": command, "icon": icon if 0 <= icon < len(ICONS) else 0, "item": item if type(item) is int and item > 0 else None}
        return True

    def delete(self, index: int) -> bool:
        if not 0 <= index < len(self.items):
            return False
        del self.items[index]
        return True

    def geometry(self) -> list:
        return [self.x, self.y, self.w, self.h]

    def config(self) -> dict:
        return {"items": [dict(i) for i in self.items], "open": self.open, "box": self.geometry()}


def auto_size(cells: int) -> tuple[int, int]:
    """The window when the player has not sized it: one row of icons at the default size."""
    return 2 * PAD + cells * (DEFAULT_ICON + GAP) - GAP, 2 * PAD + DEFAULT_ICON


def layout(width: float, height: float, cells: int) -> tuple[int, list[tuple[int, int]], bool]:
    """(icon size, the top left of each cell, runs top to bottom). The biggest icon (up to MAX_ICON) that lets every cell fit; MIN_ICON when none does."""
    vertical = height > width
    inner_w, inner_h = width - 2 * PAD, height - 2 * PAD
    chosen = MIN_ICON
    for size in range(MAX_ICON, MIN_ICON - 1, -1):
        step = size + GAP
        if vertical:
            per = max(1, int((inner_h + GAP) // step))
            if math.ceil(cells / per) * step - GAP <= inner_w:
                chosen = size
                break
        else:
            per = max(1, int((inner_w + GAP) // step))
            if math.ceil(cells / per) * step - GAP <= inner_h:
                chosen = size
                break
    step = chosen + GAP
    if vertical:
        per = max(1, int((inner_h + GAP) // step))
        return chosen, [(PAD + (i // per) * step, PAD + (i % per) * step) for i in range(cells)], True
    per = max(1, int((inner_w + GAP) // step))
    return chosen, [(PAD + (i % per) * step, PAD + (i // per) * step) for i in range(cells)], False


def fits(width: float, height: float, cells: int) -> bool:
    """Do all the cells fit at the smallest icon? A window smaller than that cannot be chosen."""
    if width < MIN_W or height < MIN_H:
        return False
    step = MIN_ICON + GAP
    if height > width:
        per = max(1, int((height - 2 * PAD + GAP) // step))
        return math.ceil(cells / per) * step - GAP <= width - 2 * PAD
    per = max(1, int((width - 2 * PAD + GAP) // step))
    return math.ceil(cells / per) * step - GAP <= height - 2 * PAD


def popup_position(box: tuple[float, float, float, float], area: tuple[float, float], size: tuple[float, float], gap: float = 6) -> tuple[int, int]:
    """Where the configuration window goes, in the game window's pixels: above the macros window, or below it when there is no room above."""
    x, y, w, h = box
    pw, ph = size
    top = y - ph - gap
    if top < 0:
        top = y + h + gap
    px = min(max(0, x), max(0, area[0] - pw))
    return round(px), round(min(max(0, top), max(0, area[1] - ph)))
