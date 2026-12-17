"""Perceptor Watch: what the box shows and when. No drawing here (window.py draws it); no tkinter, so tests run anywhere.

The box is hidden until the character has a perceptor (the alliance window's list, client/perceptors.py). The player can close it: a note
says its key (F11 unless changed in Settings) brings it back, and it stays closed until that key is pressed, or until the last perceptor is gone and a new one appears. With none left it is hidden.
"""

from kamakit.helper.i18n import N_, number

TOAST = N_("Press {key} to show Perceptor Watch")   # the key of the "perceptors" shortcut (helper/hotkeys.py)
TOAST_SECONDS = 4.0
MIN_W = 110          # the narrowest the box goes; its columns and title can ask for more (window.py `_perc_min_w`)
TITLE_H, HEADER_H, ROW_H, BOTTOM = 26, 14, 16, 5   # the title, the column names, one row, the space under the last row
MIN_H = TITLE_H + HEADER_H + ROW_H + BOTTOM        # one line: a perceptor, or "+N more"


def money(value: int) -> str:
    return number(value)


def ordered(perceptors: list[dict]) -> list[dict]:
    """In the order the box lists them: by position, left to right, then top to bottom."""
    return sorted(perceptors, key=lambda p: (p["x"], p["y"], p["map"]))


def rows(perceptors: list[dict]) -> list[tuple[str, str, str]]:
    """[(position, kamas, pods)] in the box's order."""
    return [(f"{p['x']}, {p['y']}", money(p["kamas"]), money(p["pods"])) for p in ordered(perceptors)]


class Watch:
    def __init__(self, geometry=None):
        self.items: list[dict] = []
        self.closed = False
        self.toast_until = 0.0
        # (x, y, width, height): None parts are not chosen yet (the box then sits at the right and is as high as its rows)
        g = list(geometry) if isinstance(geometry, (list, tuple)) and len(geometry) == 4 else [None] * 4
        self.x, self.y, self.w, self.h = (v if isinstance(v, (int, float)) else None for v in g)

    @property
    def visible(self) -> bool:
        return bool(self.items) and not self.closed

    def update(self, perceptors: list[dict]) -> None:
        """The list as of the last alliance window. An empty one hides the box and forgets a close, so the next perceptor shows it again."""
        self.items = perceptors
        if not perceptors:
            self.closed = False
            self.toast_until = 0.0

    def close(self, now: float) -> None:
        self.closed = True
        self.toast_until = now + TOAST_SECONDS

    def show(self) -> bool:
        """F11: True when that brought the box back."""
        if self.closed and self.items:
            self.closed, self.toast_until = False, 0.0
            return True
        return False

    def toast_visible(self, now: float) -> bool:
        return self.closed and bool(self.items) and now < self.toast_until

    def geometry(self) -> list:
        return [self.x, self.y, self.w, self.h]
