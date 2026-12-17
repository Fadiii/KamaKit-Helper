"""Perceptor Watch: a small box listing the character's perceptors (place, kamas, pods), shown while it has one;
click a place to copy its /travel, drag to move, drag the corner to resize, the cross hides it until F11.

A part of the overlay window (window.py `OverlayWindow`): the methods use its state."""

import threading
import time
import tkinter.font as tkfont

from kamakit.helper.i18n import t
from kamakit.helper.overlay import mapping
from kamakit.helper.overlay import perceptors as perc_mod
from kamakit.helper.overlay.style import COORD, COPIED_FLASH_S, DIM, FONT, OK, PANEL_BG, PANEL_LINE, TEXT, WARN
from kamakit.quests import clipboard


class PerceptorMixin:
    def _read_perceptors(self) -> None:
        """Take the list as the last alliance window left it (the model of the tests and of --demo has none)."""
        read = getattr(self.model, "perceptors", None)
        if read is None:
            return
        items, _at = read()
        if items != self.watch.items:
            self.watch.update(items)
            self._perc_drawn = None
            if not items:
                self.canvas.delete("perctoast")

    def _perceptors_visible(self) -> bool:
        return self.watch.visible or self.watch.toast_visible(time.monotonic())

    def _perc_fonts(self) -> None:
        if not hasattr(self, "small"):
            self.small = tkfont.Font(family=FONT, size=8)
            self.small_bold = tkfont.Font(family=FONT, size=8, weight="bold")

    def _draw_perceptors(self) -> None:
        """The Perceptor Watch box: title and a close button, one line per perceptor (position, area, kamas, pods), a grip to resize. Drag it anywhere."""
        self._read_perceptors()
        w = self.watch
        shown = w.visible and not self.hidden and self.rect is not None
        if not w.visible:
            if self._perc_up:   # the last perceptor is gone: the box goes, and the window with it once nothing else is shown
                self.canvas.delete("perc")
                self._perc_up = False
            self._perc_drawn = None
            self._draw_perc_toast()
            return
        self._draw_perc_toast()
        key = (tuple(perc_mod.rows(w.items)), w.geometry(), self.rect and self.rect[2:], self.hidden, self._perc_copied)
        if key == self._perc_drawn or self._perc_grab:
            return
        self._perc_drawn = key
        c = self.canvas
        c.delete("perc")
        self._perc_up = True
        if not shown:
            self._perc_drawn = None   # the window is not up yet (the 250 ms placing loop brings it up): drawn when it is
            return
        self._perc_fonts()
        data = perc_mod.rows(w.items)
        pad, line = 8, perc_mod.ROW_H
        heads = (t("Position"), t("Kamas"), t("Pods"))
        pos_w = max(self.small.measure(r[0]) for r in data + [heads])
        kamas_w = max(self.small.measure(r[1]) for r in data + [heads])
        pods_w = max(self.small.measure(r[2]) for r in data + [heads])
        # as narrow as the columns allow (8 px between position and kamas, 10 between kamas and pods) and the title beside the close box
        self._perc_min_w = least = max(perc_mod.MIN_W, pad * 2 + pos_w + 8 + kamas_w + 10 + pods_w, pad + self.small_bold.measure(t("Perceptor Watch")) + 30)
        width = w.w if w.w else min(max(least, pad * 2 + pos_w + kamas_w + pods_w + 24), max(least, self.rect[2] - 40))
        width = int(min(max(least, width), max(least, self.rect[2])))
        auto_h = perc_mod.TITLE_H + perc_mod.HEADER_H + line * len(data) + perc_mod.BOTTOM   # title, column names, the rows, a little space
        height = int(min(max(perc_mod.MIN_H, w.h if w.h else auto_h), max(perc_mod.MIN_H, self.rect[3])))
        x = w.x if w.x is not None else self.rect[2] - width - 24
        y = w.y if w.y is not None else 80
        x, y = min(max(0, x), max(0, self.rect[2] - width)), min(max(0, y), max(0, self.rect[3] - height))
        c.create_rectangle(x, y, x + width, y + height, fill=PANEL_BG, outline=OK, tags=("perc", "perc_body"))
        c.create_text(x + pad, y + 6, text=t("Perceptor Watch"), anchor="nw", font=self.small_bold, fill=OK, tags=("perc", "perc_body"))
        # the close button: a cross with a box of its own so it is easy to hit
        c.create_rectangle(x + width - 22, y + 3, x + width - 4, y + 21, fill=PANEL_BG, outline=PANEL_LINE, tags=("perc_close", "perc"))
        c.create_text(x + width - 13, y + 12, text="\u2715", font=self.small_bold, fill=TEXT, tags=("perc_close", "perc"))
        right_kamas = x + width - pad - pods_w - 10
        right_pods = x + width - pad
        top = y + perc_mod.TITLE_H
        c.create_text(x + pad, top, text=heads[0], anchor="nw", font=self.small, fill=DIM, tags=("perc", "perc_body"))
        c.create_text(right_kamas, top, text=heads[1], anchor="ne", font=self.small, fill=DIM, tags=("perc", "perc_body"))
        c.create_text(right_pods, top, text=heads[2], anchor="ne", font=self.small, fill=DIM, tags=("perc", "perc_body"))
        room = max(0, int((y + height - perc_mod.BOTTOM - (top + perc_mod.HEADER_H)) // line))   # rows that fit
        listed = data if room >= len(data) else data[:max(0, room - 1)]
        row_y = top + perc_mod.HEADER_H
        self._perc_sorted = perc_mod.ordered(w.items)
        for index, (pos, kamas, pods) in enumerate(listed):
            flash = self._perc_copied is not None and self._perc_copied[0] == index
            c.create_text(x + pad, row_y, text=("\u2713 " if flash else "") + pos, anchor="nw", font=self.small, fill=OK if flash else COORD, tags=("perc_coord", f"pc:{index}", "perc"))
            c.create_text(right_kamas, row_y, text=kamas, anchor="ne", font=self.small, fill=WARN, tags=("perc", "perc_body"))
            c.create_text(right_pods, row_y, text=pods, anchor="ne", font=self.small, fill=TEXT, tags=("perc", "perc_body"))
            row_y += line
        if len(listed) < len(data):
            c.create_text(x + pad, row_y, text=t("+{n} more", n=len(data) - len(listed)), anchor="nw", font=self.small, fill=DIM, tags=("perc", "perc_body"))
        # the resize grip, bottom right, in the corner under the last row's text (a row is 16 px for 13 px of text, and 5 px are kept under it)
        gx, gy = x + width, y + height
        c.create_polygon(gx - 10, gy - 2, gx - 2, gy - 10, gx - 2, gy - 2, fill=DIM, outline="", tags=("perc_resize", "perc"))
        c.tag_raise("perc")
        self._perc_box = (x, y, width, height)

    def _draw_perc_toast(self) -> None:
        now = time.monotonic()
        if not self.watch.toast_visible(now):
            if self._perc_toast_drawn is not None:
                self.canvas.delete("perctoast")
                self._perc_toast_drawn = None
                self._place()
            return
        if self.hidden or not self.rect or self._perc_toast_drawn == self.rect[2:]:
            return
        c = self.canvas
        c.delete("perctoast")
        text = c.create_text(self.rect[2] / 2, 32, text=t(perc_mod.TOAST, key=self.hotkeys["perceptors"]), anchor="n", justify="center", font=self.bold, fill=TEXT, width=max(80, min(420, self.rect[2] - 48)), tags="perctoast")
        left, top, right, bottom = c.bbox(text)
        box = c.create_rectangle(left - 14, top - 9, right + 14, bottom + 9, fill=PANEL_BG, outline=OK, tags="perctoast")
        c.tag_lower(box, text)
        c.tag_raise("perctoast")
        self._perc_toast_drawn = self.rect[2:]

    def _perc_copy(self, event) -> str:
        """The coordinates were clicked: copy `/travel x,y` (the game takes the Zaaps on the way by itself)."""
        index = next((int(t[3:]) for t in self.canvas.gettags("current") if t.startswith("pc:")), None)
        items = getattr(self, "_perc_sorted", [])
        if index is None or index >= len(items):
            return "break"
        p = items[index]
        def go():
            ask = getattr(self.model, "travel_command", None)
            command = ask(p["x"], p["y"], p["map"]) if ask else f"/travel {p['x']},{p['y']}"
            clipboard.copy_command(command)
            self.log(f"helper: copied {command}")
        threading.Thread(target=go, daemon=True).start()   # clip.exe: the text outlives this program
        self._perc_copied = (index, time.monotonic() + COPIED_FLASH_S)
        self._perc_drawn = None
        self.root.after(int(COPIED_FLASH_S * 1000) + 50, self._perc_uncopy)
        return "break"

    def _perc_uncopy(self) -> None:
        if self._perc_copied and time.monotonic() >= self._perc_copied[1]:
            self._perc_copied = None
            self._perc_drawn = None

    def _perc_close(self, event=None) -> str:
        self.watch.close(time.monotonic())
        self._perc_grab = None
        self.canvas.delete("perc")
        self._perc_up = False
        self._perc_drawn = None
        self._perc_toast_drawn = None
        self._place()
        self._draw_perc_toast()
        return "break"

    def _perc_press(self, event, mode: str) -> str:
        box = getattr(self, "_perc_box", None)
        if box:
            self._perc_grab = (mode, event.x, event.y, *box)
        return "break"

    def _perc_motion(self, event) -> None:
        g = self._perc_grab
        if not g or not self.rect:
            return
        mode, px, py, bx, by, bw, bh = g
        dx, dy = event.x - px, event.y - py
        w = self.watch
        if mode == "move":
            w.x, w.y = round(min(max(0, bx + dx), max(0, self.rect[2] - bw))), round(min(max(0, by + dy), max(0, self.rect[3] - bh)))
        else:
            least = getattr(self, "_perc_min_w", perc_mod.MIN_W)
            w.w, w.h = round(min(max(least, bw + dx), self.rect[2] - bx)), round(min(max(perc_mod.MIN_H, bh + dy), self.rect[3] - by))
            w.x, w.y = round(bx), round(by)
        grab, self._perc_grab = self._perc_grab, None   # redrawn while it is dragged: the draw skips itself during a grab
        self._perc_drawn = None
        self._draw_perceptors()
        self._perc_grab = grab

    def _perc_release(self, event) -> None:
        if self._perc_grab:
            self._perc_grab = None
            box = getattr(self, "_perc_box", None)
            if box:
                w = self.watch
                w.x, w.y = round(box[0]), round(box[1])
                if w.w is not None or w.h is not None:
                    w.w, w.h = round(box[2]), round(box[3])
                mapping.update_config({"perceptors": w.geometry()})
            self._perc_drawn = None
