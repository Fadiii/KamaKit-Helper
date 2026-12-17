"""Macros window: drawing, mouse, F10 and the configuration window. What it holds and the layout are in macros.py.

A mixin of OverlayWindow: it draws on the same see-through canvas as the quest tracker. A click on an icon copies its command; a click
on "+" opens the configuration window; a right click on an icon opens it for that macro (with Delete); a drag moves the window (from an
icon too); the corner grip resizes it. The configuration window is a real window, since the see-through one never takes the keyboard.
"""

import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from kamakit.helper.overlay import macros as mac, mapping, winapi
from kamakit.helper.i18n import t
from kamakit.quests import clipboard

PANEL_BG, PANEL_LINE, TEXT, DIM, OK = "#12151c", "#2f3648", "#e7eaf2", "#8791a6", "#5fd08a"
COPIED_FLASH_S = 0.9
DRAG_START = 5            # pixels the pointer must move before an icon press becomes a drag
SYMBOL_FONT = "Segoe UI Symbol"
TILE = 26   # an item tile's picture, in pixels: 8 per row fit the window
DIALOG_W, DIALOG_H = 400, 338


class MacroMixin:
    def _mac_init(self) -> None:
        self.macros = mac.Macros(self.config.get("macros"))
        self._mac_grab = None        # (mode, pointer x, y, box x, y, w, h, icon cell): the press in progress
        self._mac_drawn = None
        self._mac_up = False
        self._mac_box = None
        self._mac_copied = None      # (cell, until): the icon shows a tick for a moment after a click
        self._mac_dlg = None
        self._mac_fonts: dict[int, tkfont.Font] = {}
        self._mac_photos: dict = {}   # (item id, size) -> PhotoImage: tkinter drops a picture nobody holds

    def _mac_bind(self) -> None:
        c = self.canvas
        for tag in ("mac_body", "mac_icon"):
            c.tag_bind(tag, "<ButtonPress-1>", lambda e, t=tag: self._mac_press(e, "move" if t == "mac_body" else "icon"))
        c.tag_bind("mac_resize", "<ButtonPress-1>", lambda e: self._mac_press(e, "size"))
        c.tag_bind("mac_icon", "<ButtonPress-3>", self._mac_right_click)
        c.tag_bind("mac_icon", "<Enter>", lambda e: c.configure(cursor="hand2"))
        c.tag_bind("mac_icon", "<Leave>", lambda e: c.configure(cursor=""))
        c.tag_bind("mac_resize", "<Enter>", lambda e: c.configure(cursor="size_nw_se"))
        c.tag_bind("mac_resize", "<Leave>", lambda e: c.configure(cursor=""))
        c.bind("<B1-Motion>", self._mac_motion, add="+")
        c.bind("<ButtonRelease-1>", self._mac_release, add="+")

    # ------------------------------------------------------------------ visibility

    def _macros_visible(self) -> bool:
        return self.macros.open

    def _mac_toggle(self) -> None:
        self.macros.open = not self.macros.open
        mapping.update_config({"macros": self.macros.config()})
        self._mac_grab = None
        if not self.macros.open:
            self._mac_close_dialog()
            self.canvas.delete("mac")
            self._mac_up = False
        self._mac_drawn = None
        self._place()
        self._draw_macros()

    # ------------------------------------------------------------------ drawing

    def _mac_font(self, size: int):
        font = self._mac_fonts.get(size)
        if font is None:
            font = self._mac_fonts[size] = tkfont.Font(family=SYMBOL_FONT, size=-max(8, int(size * 0.56)))
        return font

    def _mac_picture(self, item_id: int, size: int):
        """A game item's picture as a PhotoImage at `size` pixels, or None while it loads (or without the site / Pillow). Asks for it in the background."""
        cards = getattr(self, "cards", None)
        if cards is None or not item_id:
            return None
        try:
            if not cards.want_picture(item_id):
                return None
            key = (item_id, size)
            photo = self._mac_photos.get(key)
            if photo is None:
                image = cards.picture(item_id, size)
                if image is None:
                    return None
                from PIL import ImageTk
                if len(self._mac_photos) > 300:
                    self._mac_photos.clear()
                photo = self._mac_photos[key] = ImageTk.PhotoImage(image)
            return photo
        except Exception:   # noqa: BLE001 - no Pillow or a bad picture: the symbol is drawn instead
            return None

    def _mac_geometry(self) -> tuple[int, int, int, int]:
        m = self.macros
        if m.w and m.h:
            w, h = m.w, m.h
        else:
            w, h = mac.auto_size(m.cells())
        w, h = int(min(max(mac.MIN_W, w), max(mac.MIN_W, self.rect[2]))), int(min(max(mac.MIN_H, h), max(mac.MIN_H, self.rect[3])))
        x = m.x if m.x is not None else 24
        y = m.y if m.y is not None else self.rect[3] // 2
        return min(max(0, x), max(0, self.rect[2] - w)), min(max(0, y), max(0, self.rect[3] - h)), w, h

    def _draw_macros(self) -> None:
        m, c = self.macros, self.canvas
        if not m.open or self.hidden or not self.rect:
            if self._mac_up:
                c.delete("mac")
                self._mac_up = False
            self._mac_drawn = None
            return
        cards = getattr(self, "cards", None)
        ready = tuple(bool(cards and cards.pictures.get(i["item"])) for i in m.items if i.get("item"))   # a picture that has just arrived redraws
        key = (tuple((i["command"], i["icon"], i.get("item")) for i in m.items), m.geometry(), self.rect[2:], self._mac_copied, ready)
        if key == self._mac_drawn or self._mac_grab:
            return
        self._mac_drawn = key
        c.delete("mac")
        self._mac_up = True
        x, y, w, h = self._mac_geometry()
        size, spots, _vertical = mac.layout(w, h, m.cells())
        c.create_rectangle(x, y, x + w, y + h, fill=PANEL_BG, outline=PANEL_LINE, tags=("mac", "mac_body"))
        font = self._mac_font(size)
        for i, (cx, cy) in enumerate(spots):
            left, top = x + cx, y + cy
            if i < len(m.items):
                symbol, color = mac.ICONS[m.items[i]["icon"]]
                if m.items[i].get("item"):
                    color = "#232a3b"   # a game item's picture sits on a dark tile
                flash = self._mac_copied is not None and self._mac_copied[0] == i
                c.create_rectangle(left, top, left + size, top + size, fill=color, outline=OK if flash else PANEL_BG, width=2 if flash else 1, tags=("mac", "mac_icon", f"mi:{i}"))
                photo = self._mac_picture(m.items[i].get("item"), max(8, size - 6)) if not flash else None
                if photo is not None:
                    c.create_image(left + size / 2, top + size / 2, image=photo, tags=("mac", "mac_icon", f"mi:{i}"))
                else:
                    c.create_text(left + size / 2, top + size / 2, text="✓" if flash else ("…" if m.items[i].get("item") else symbol), font=font, fill=TEXT, tags=("mac", "mac_icon", f"mi:{i}"))
            else:
                c.create_rectangle(left, top, left + size, top + size, fill=PANEL_BG, outline=DIM, dash=(3, 3), tags=("mac", "mac_icon", f"mi:{i}"))
                c.create_text(left + size / 2, top + size / 2, text="+", font=font, fill=DIM, tags=("mac", "mac_icon", f"mi:{i}"))
        c.create_polygon(x + w - 9, y + h - 2, x + w - 2, y + h - 9, x + w - 2, y + h - 2, fill=DIM, outline="", tags=("mac", "mac_resize"))
        c.tag_raise("mac")
        self._mac_box = (x, y, w, h)

    # ------------------------------------------------------------------ mouse

    def _mac_cell(self, event=None):
        return next((int(t[3:]) for t in self.canvas.gettags("current") if t.startswith("mi:")), None)

    def _mac_press(self, event, mode: str) -> str:
        box = self._mac_box
        if box:
            self._mac_grab = (mode, event.x, event.y, *box, self._mac_cell() if mode == "icon" else None)
        return "break"

    def _mac_motion(self, event) -> None:
        g = self._mac_grab
        if not g or not self.rect:
            return
        mode, px, py, bx, by, bw, bh, cell = g
        dx, dy = event.x - px, event.y - py
        m = self.macros
        if mode == "icon":
            if abs(dx) + abs(dy) < DRAG_START:
                return
            mode = "move"
            self._mac_grab = g = ("move", px, py, bx, by, bw, bh, None)   # an icon dragged is the window dragged
        if mode == "move":
            m.x, m.y = round(min(max(0, bx + dx), max(0, self.rect[2] - bw))), round(min(max(0, by + dy), max(0, self.rect[3] - bh)))
        else:
            w, h = round(min(max(mac.MIN_W, bw + dx), self.rect[2] - bx)), round(min(max(mac.MIN_H, bh + dy), self.rect[3] - by))
            if mac.fits(w, h, m.cells()):
                m.w, m.h = w, h
            m.x, m.y = round(bx), round(by)
        grab, self._mac_grab = self._mac_grab, None   # redrawn while it is dragged: the draw skips itself during a grab
        self._mac_drawn = None
        self._draw_macros()
        self._mac_grab = grab

    def _mac_release(self, event) -> None:
        g, self._mac_grab = self._mac_grab, None
        if not g:
            return
        mode, cell = g[0], g[-1]
        if mode == "icon":   # pressed and let go on the spot: a click
            self._mac_click(cell)
            return
        box = self._mac_box
        if box:
            m = self.macros
            m.x, m.y = round(box[0]), round(box[1])
            if m.w is not None or m.h is not None:
                m.w, m.h = round(box[2]), round(box[3])
            mapping.update_config({"macros": m.config()})
        self._mac_drawn = None

    def _mac_click(self, cell) -> None:
        m = self.macros
        if cell is None:
            return
        if cell >= len(m.items):
            self._mac_dialog(None)
            return
        command = m.items[cell]["command"]

        def go():
            # any chat command the player saved, not only /travel (copy_command takes nothing else)
            self.log(f"helper: copied {command}" if clipboard.copy_text(command) else f"helper: could not copy {command!r}")
        threading.Thread(target=go, daemon=True).start()
        self._mac_copied = (cell, time.monotonic() + COPIED_FLASH_S)
        self._mac_drawn = None
        self.root.after(int(COPIED_FLASH_S * 1000) + 50, self._mac_uncopy)

    def _mac_uncopy(self) -> None:
        if self._mac_copied and time.monotonic() >= self._mac_copied[1]:
            self._mac_copied = None
            self._mac_drawn = None

    def _mac_right_click(self, event) -> str:
        cell = self._mac_cell()
        if cell is not None and cell < len(self.macros.items):
            self._mac_dialog(cell)
        return "break"

    # ------------------------------------------------------------------ configuration window

    def _mac_close_dialog(self) -> None:
        dlg, self._mac_dlg = self._mac_dlg, None
        if dlg is not None:
            try:
                dlg.destroy()
            except tk.TclError:
                pass
            if self.game_hwnd:
                winapi.focus(self.game_hwnd)   # the keyboard goes back to the game

    def _mac_dialog(self, index) -> None:
        """Command and icon, with Save and Cancel (and Delete for a macro that exists). Above the macros window, or below it when there is no room above.
        The icon is a symbol or a game item: tabs for Symbols and each kind of item."""
        self._mac_close_dialog()
        m = self.macros
        box = self._mac_box or self._mac_geometry()
        px, py = mac.popup_position(box, (self.rect[2], self.rect[3]), (DIALOG_W, DIALOG_H))
        dlg = self._mac_dlg = tk.Toplevel(self.root)
        dlg.overrideredirect(True)
        dlg.attributes("-topmost", True)
        dlg.configure(bg=PANEL_LINE)
        dlg.geometry("%dx%d+%d+%d" % (DIALOG_W, DIALOG_H, self.rect[0] + px, self.rect[1] + py))
        body = tk.Frame(dlg, bg=PANEL_BG)
        body.pack(fill="both", expand=True, padx=1, pady=1)
        editing = index is not None
        tk.Label(body, text=t("Edit macro") if editing else t("New macro"), bg=PANEL_BG, fg=OK, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(body, text=t("Command (copied when you click the icon)"), bg=PANEL_BG, fg=DIM, font=("Segoe UI", 8)).pack(anchor="w", padx=10)
        command = tk.StringVar(value=m.items[index]["command"] if editing else "")
        entry = tk.Entry(body, textvariable=command, bg="#1b2030", fg=TEXT, insertbackground=TEXT, relief="flat", highlightthickness=1, highlightbackground=PANEL_LINE, highlightcolor=OK)
        entry.pack(fill="x", padx=10, pady=(2, 8), ipady=3)
        chosen = {"icon": m.items[index]["icon"] if editing else 0, "item": m.items[index].get("item") if editing else None}
        tabs_rows = (tk.Frame(body, bg=PANEL_BG), tk.Frame(body, bg=PANEL_BG))   # built-in icons, then the game items
        for r in tabs_rows:
            r.pack(fill="x", padx=10)
        area = tk.Frame(body, bg=PANEL_BG, height=122)
        area.pack(fill="x", padx=10, pady=(4, 0))
        area.pack_propagate(False)
        area.grid_propagate(False)   # the tiles are placed with grid: the area keeps its size whatever they are
        hover = tk.Label(body, text="", bg=PANEL_BG, fg=DIM, font=("Segoe UI", 8), anchor="w")
        hover.pack(fill="x", padx=10)
        blank = tk.PhotoImage(width=TILE, height=TILE)   # a tile whose picture is still coming keeps its size
        photos: list = [blank]     # the tiles' pictures: tkinter drops one nobody holds
        state = {"tab": 0, "retry": 0}
        builtin = len(mac.ICON_GROUPS)
        names = [g[0] for g in mac.ICON_GROUPS] + ([g for g, _ in mac.ITEM_GROUPS] if getattr(self, "cards", None) is not None else [])   # item pictures come from the site: not without it (--demo)
        if chosen["item"] and len(names) > builtin:   # open on the tab that holds what is chosen
            state["tab"] = next((builtin + n for n, (_, items) in enumerate(mac.ITEM_GROUPS) if any(i == chosen["item"] for i, _ in items)), 0)
        elif not chosen["item"]:
            state["tab"] = next((n for n, (_, lo, hi) in enumerate(mac.ICON_GROUPS) if lo <= chosen["icon"] < hi), 0)
        tab_labels: list[tk.Label] = []

        def render():
            for w in area.winfo_children():
                w.destroy()
            photos.clear()
            for n, tab in enumerate(tab_labels):
                tab.configure(fg=OK if n == state["tab"] else DIM)
            missing = False
            if state["tab"] < builtin:
                _name, lo, hi = mac.ICON_GROUPS[state["tab"]]
                for n, i in enumerate(range(lo, hi)):
                    symbol, color = mac.ICONS[i]
                    on = chosen["item"] is None and chosen["icon"] == i
                    tile = tk.Label(area, text=symbol, bg=color, fg=TEXT, width=2, font=(SYMBOL_FONT, 11, "bold" if state["tab"] else "normal"), highlightthickness=1, highlightbackground=OK if on else PANEL_BG, cursor="hand2")
                    tile.grid(row=n // 10, column=n % 10, padx=0, pady=1)
                    tile.bind("<Button-1>", lambda e, i=i: pick(icon=i))
                    tile.bind("<Enter>", lambda e: hover.configure(text=""))
            else:
                for i, (item_id, name) in enumerate(mac.ITEM_GROUPS[state["tab"] - builtin][1]):
                    photo = self._mac_picture(item_id, TILE)
                    missing = missing or photo is None
                    on = chosen["item"] == item_id
                    tile = tk.Label(area, bg="#232a3b", image=photo or blank, width=TILE, height=TILE, highlightthickness=2, highlightbackground=OK if on else PANEL_BG, cursor="hand2")
                    if photo is not None:
                        photos.append(photo)
                    tile.grid(row=i // 8, column=i % 8, padx=1, pady=1)
                    tile.bind("<Button-1>", lambda e, item_id=item_id: pick(item=item_id))
                    tile.bind("<Enter>", lambda e, name=name: hover.configure(text=name))
                    tile.bind("<Leave>", lambda e: hover.configure(text=""))
            if missing and state["retry"] < 25:   # pictures still arriving from the site
                state["retry"] += 1
                dlg.after(400, lambda: render() if self._mac_dlg is dlg else None)

        def pick(icon=None, item=None):
            if item is not None:
                chosen["item"] = item
            else:
                chosen["icon"], chosen["item"] = icon, None
            render()

        def go_tab(n):
            state["tab"], state["retry"] = n, 0
            render()
        for n, name in enumerate(names):
            tile = tk.Label(tabs_rows[0 if n < builtin else 1], text=t(name), bg=PANEL_BG, fg=DIM, font=("Segoe UI", 8, "bold"), cursor="hand2")
            tile.pack(side="left", padx=(0, 8))
            tile.bind("<Button-1>", lambda e, n=n: go_tab(n))
            tab_labels.append(tile)
        render()
        row = tk.Frame(body, bg=PANEL_BG)
        row.pack(fill="x", padx=10, pady=8, side="bottom")

        def button(text, action, side, color="#1f2a3d"):
            b = tk.Label(row, text=text, bg=color, fg=TEXT, padx=12, pady=4, cursor="hand2", highlightthickness=1, highlightbackground=PANEL_LINE)
            b.pack(side=side, padx=(0, 6) if side == "left" else (6, 0))
            b.bind("<Button-1>", lambda e: action())

        def save():
            ok = m.update(index, command.get(), chosen["icon"], chosen["item"]) if editing else m.add(command.get(), chosen["icon"], chosen["item"])
            if not ok:
                entry.focus_set()   # nothing to copy yet: stay open
                return
            self._mac_changed()

        def delete():
            m.delete(index)
            self._mac_changed()
        button(t("Save"), save, "left", "#2b4a3a")
        button(t("Cancel"), self._mac_close_dialog, "left")
        if editing:
            button(t("Delete"), delete, "right", "#4a2b2b")
        dlg.bind("<Return>", lambda e: save())
        dlg.bind("<Escape>", lambda e: self._mac_close_dialog())
        dlg.update_idletasks()
        dlg.focus_force()
        entry.focus_set()

    def _mac_changed(self) -> None:
        """A macro was added, changed or deleted: remember it, close the configuration window and draw."""
        mapping.update_config({"macros": self.macros.config()})
        self._mac_close_dialog()
        self._mac_drawn = None
        self._draw_macros()
