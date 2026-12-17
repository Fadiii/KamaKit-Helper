"""The quest panel: the quest's name, its steps with a mark each (done, now, waiting), the items a step needs, the
warnings, the buttons (close, calibrate, arrows, copy) and the wiki link; drag it to move it, drag its corner to resize it.

A part of the overlay window (window.py `OverlayWindow`): the methods use its state."""

import threading
import time
import webbrowser
from urllib.parse import quote

from kamakit.helper.i18n import t
from kamakit.helper.overlay import items as items_mod
from kamakit.helper.overlay import mapping
from kamakit.helper.overlay.style import COORD, COORD_RIGHT, COORD_W, COPIED_FLASH_S, DIM, GLYPHS, ITEM, MARKS, OK, PANEL_BG, PANEL_LINE, PANEL_MAX, PANEL_MIN, PANEL_SETTLE_S, PANEL_WIDTH, TEXT, WARN
from kamakit.quests import clipboard


class PanelMixin:
    def _draw_panel(self, force: bool = False) -> None:
        if not self.tracker_visible:
            self.canvas.delete("panel")
            return
        data = self.model.guide()
        warnings = self.model.warnings()
        needs = ((data or {}).get("guide") or {}).get("requirements") or []
        owned = self.cards.owned_counts(((data or {}).get("tracked") or {}).get("character")) if self.cards and needs else None
        pictures = tuple((r["id"], owned is not None and owned.get(r["id"], 0) >= r["qty"]) for r in needs if self.cards and self.cards.want_picture(r["id"]))   # a picture or a count that arrives redraws the panel
        if not force and (data, warnings, pictures) == self.guide_json and self.canvas.find_withtag("panel"):
            return
        if not force:   # a step ending changes the guide, the owned counts, the pictures and the warnings in quick succession: draw once, when it settles
            wait = PANEL_SETTLE_S - (time.monotonic() - self._panel_at)
            if wait > 0:
                if not self._panel_later:
                    self._panel_later = self.root.after(int(wait * 1000) + 20, self._panel_settled)
                return
        self._panel_at = time.monotonic()
        self.guide_json = (data, warnings, pictures)
        c = self.canvas
        c.delete("panel")
        self._hints = {}
        x, y = self.panel_pos
        g = (data or {}).get("guide")
        pad, row = 10, 6
        top = y + pad
        if g:
            quest = g["quest"]
            title = c.create_text(x + pad, top, text=quest["name"], anchor="nw", font=self.bold, fill=TEXT, width=self.panel_w - 164, tags="panel")
            self._wiki_icon(c.bbox(title), top, quest)
            who = (data.get("character") or {})
            bottom = c.bbox("panel")[3] if c.bbox("panel") else top + 18
            if who.get("name"):
                c.create_text(x + pad, bottom + 1, text=t("{name} · lvl {level}", name=who["name"], level=who["level"]) if who.get("level") else who["name"], anchor="nw", font=self.font, fill=DIM, tags="panel")
            cursor = self._warnings(x + pad, c.bbox("panel")[3] + 8, warnings)
            cursor = self._needs(x + pad, cursor, needs, self.panel_w - 2 * pad, owned)
            for i, step in enumerate(g["steps"]):
                mark, colour = MARKS[step["mark"]]
                placed = step.get("x") is not None and step.get("y") is not None
                tick = self._tick(14, colour) if step["mark"] == "done" else None
                if tick:
                    c.create_image(x + pad, cursor + 2, image=tick, anchor="nw", tags="panel")
                else:
                    c.create_text(x + pad, cursor, text=mark, anchor="nw", font=self.font, fill=colour, tags="panel")
                bottom_of_row = self._rich_text(x + pad + 18, cursor, step["text"], step.get("items"), TEXT if step["mark"] != "done" else DIM,
                                                self.panel_w - 2 * pad - 18 - (COORD_W + COORD_RIGHT if placed else 0), step.get("monster"), step.get("near"),
                                                (f"hint:{i}", step["hint"]) if step.get("hint") else None, step.get("quest_link"))
                if placed:   # the coordinates, and the copy icon fixed to the panel's right edge, on the row's first line
                    c.create_text(x + self.panel_w - COORD_RIGHT, cursor, text=f"[{step['x']},{step['y']}]", anchor="ne", font=self.font,
                                  fill=COORD if step["mark"] != "done" else DIM, tags="panel")
                    self._copy_icon(x + self.panel_w - pad, cursor, i, flash=bool(self._copied and self._copied[0] == i and time.monotonic() - self._copied[1] < COPIED_FLASH_S))
                cursor = bottom_of_row + row
            if g.get("finished"):   # nothing left in the area
                c.create_text(x + pad, cursor + 2, text=t("Quest line finished: every quest in {area} is done. Select a new quest on the website.", area=g["finished"]["area"]),
                              anchor="nw", font=self.bold, fill=OK, width=self.panel_w - 2 * pad, tags="panel")
        else:
            c.create_text(x + pad, top, text="KamaKit Helper", anchor="nw", font=self.bold, fill=TEXT, tags="panel")
            c.create_text(x + pad, top + 22, text=t("No quest watched. Press the target\nbutton on a quest in the dashboard."), anchor="nw", font=self.font, fill=DIM, tags="panel")
            self._warnings(x + pad, c.bbox("panel")[3] + 8, warnings)
        left, top_, right, bottom_ = c.bbox("panel")
        right = max(right, x + self.panel_w - pad)
        for tag, name, dx, active, note in self._buttons():
            tags = ("panel", tag, "hintref", f"hint:{tag}")
            self._hints[f"hint:{tag}"] = note
            colour = OK if active else DIM if g or name in ("close", "calibrate") else "#3a4256"
            icon = self._icon(name, colour, struck=active is False)
            if icon:
                c.create_image(x + self.panel_w - dx, y + pad - 1, image=icon, anchor="ne", tags=tags)
            else:
                c.create_text(x + self.panel_w - dx, y + pad, text=GLYPHS[name], anchor="ne", font=self.bold, fill=colour, tags=tags)
        rect = c.create_rectangle(x, y, right + pad, bottom_ + pad - 2, fill=PANEL_BG, outline=PANEL_LINE, tags="panel")
        c.tag_lower(rect)
        gx, gy = right + pad, bottom_ + pad - 2   # the grip: three short diagonal strokes in the bottom right corner; drag it sideways to resize
        for k in (5, 9, 13):
            c.create_line(gx - k, gy - 2, gx - 2, gy - k, fill=DIM, tags=("panel", "btn_resize"))
        c.create_rectangle(gx - 16, gy - 16, gx, gy, outline="", fill="", tags=("panel", "btn_resize"))   # the part that takes the click
        c.tag_raise("tip")
        c.tag_raise("hint-tip")

    @staticmethod
    def _clamp_width(value) -> int:
        try:
            return int(min(PANEL_MAX, max(PANEL_MIN, float(value))))
        except (TypeError, ValueError):
            return PANEL_WIDTH

    def _resize_press(self, event) -> str:
        self._size_grab = (event.x, self.panel_w)
        return "break"

    def _resize_drag(self, event):
        grab = getattr(self, "_size_grab", None)
        if not grab:
            return None   # not ours: "break" here would stop the handlers bound after this one (the Price History box, Perceptor Watch)
        width = self._clamp_width(grab[1] + event.x - grab[0])
        if width != self.panel_w:
            self.panel_w = width
            self._draw_panel(force=True)
        return "break"

    def _resize_release(self, event):
        if getattr(self, "_size_grab", None):
            self._size_grab = None
            mapping.update_config({"panel_width": self.panel_w})
            return "break"
        return None

    def _quest_link_click(self, event) -> str:
        """A "(Complete <quest>)" link was pressed: watch that quest, and come back to this one when it is done."""
        quest = next((int(t[6:]) for t in self.canvas.gettags("current") if t.startswith("quest:")), None)
        tracked = (self.model.guide() or {}).get("tracked") or {}
        if quest is not None and tracked.get("character") is not None and hasattr(self.model, "watch_quest"):
            self.model.watch_quest(tracked["character"], quest, [*(tracked.get("back") or []), tracked["quest"]])
        return "break"

    def _panel_settled(self) -> None:
        self._panel_later = None
        self._draw_panel()

    def _rich_text(self, left: float, top: float, text: str, items: list | None, fill: str, width: float, monster=None, area=None, hint=None, quest_link=None) -> float:
        """A step's text wrapped to `width`, the words of an item in light blue, then a "?" that shows `hint` ((tag, text)) on hover; returns the bottom."""
        c, line_h = self.canvas, self.font.metrics("linespace")
        y = top
        references = [*(items or []), *([{"name": monster["name"], "id": f"monster:{monster['id']}:{area or ''}"}] if monster else [])]
        pieces = items_mod.segments(text, references)
        if quest_link:   # "(Complete <quest>)": the name is a link that makes the Helper watch that quest
            pieces = [*pieces, *items_mod.segments(t(" (Complete {quest})", quest=quest_link["name"]), [{"name": quest_link["name"], "id": f"quest:{quest_link['id']}"}])]
        for line in items_mod.wrap(pieces, self.font.measure, width):
            x, run = left, []   # run: consecutive words of one kind, drawn as one text item
            for word, item in [*line, ("", "end")]:
                if run and item != run[0][1]:
                    s, kind = "".join(w for w, _ in run), run[0][1]
                    reference_tags = (("panel", "monsterref", kind) if isinstance(kind, str) and kind.startswith("monster:") else
                                      ("panel", "questref", kind) if isinstance(kind, str) and kind.startswith("quest:") else ("panel", "itemref", f"item:{kind}"))
                    c.create_text(x, y, text=s.rstrip() if kind is not None else s, anchor="nw", font=self.font, fill=ITEM if kind is not None else fill,
                                  tags=reference_tags if kind is not None else ("panel",))
                    x += self.font.measure(s)
                    run = []
                if item != "end":
                    run.append((word, item))
            last = x if line else left
            y += line_h
        if hint:
            tag, note = hint
            self._hints[tag] = note
            size = 13
            if last + 6 + size > left + width and last > left:   # no room on the last line: the mark goes on a new one
                last, y = left - 6, y + line_h
            ox, oy = last + 6, y - line_h + (line_h - size) / 2
            c.create_oval(ox, oy, ox + size, oy + size, outline=ITEM, tags=("panel", "hintref", tag))
            c.create_text(ox + size / 2, oy + size / 2, text="?", font=self.hint_font, fill=ITEM, tags=("panel", "hintref", tag))
        return y

    def _needs(self, left: float, top: float, needs: list[dict], width: float, owned: dict | None = None) -> float:
        """The quest's required items above its steps: a small picture and the quantity each, with a green tick on what the character already holds
        (`owned`: item id -> count), wrapping to `width`; hovering shows the item card.
        Returns where the next row starts."""
        if not needs:
            return top
        c, size, gap = self.canvas, 20, 8
        x, y = left, top
        for r in needs:
            have = owned is not None and owned.get(r["id"], 0) >= r["qty"]
            tick = self._tick(12, OK) if have else None
            label = f"×{r['qty']}" + (" ✓" if have and not tick else "")
            w = size + 3 + self.font.measure(label) + (15 if tick else 0)
            if x > left and x + w > left + width:
                x, y = left, y + size + 4
            tags = ("panel", "itemref", f"item:{r['id']}")
            photo = self._photo(r["id"], size) if self.cards else None
            if photo:
                c.create_image(x, y, image=photo, anchor="nw", tags=tags)
            else:
                c.create_rectangle(x, y, x + size, y + size, outline=PANEL_LINE, tags=tags)
            c.create_text(x + size + 3, y + size / 2, text=label, anchor="w", font=self.font, fill=OK if have else DIM if r.get("quest") else TEXT, tags=tags)
            if tick:
                c.create_image(x + size + 3 + self.font.measure(label) + 3, y + size / 2, image=tick, anchor="w", tags=tags)
            x += w + gap
        return y + size + 8

    def _warnings(self, left: float, cursor: float, warnings: list[str]) -> float:
        """The warnings, each in warning colour under the title; returns where the next row starts."""
        for text in warnings:
            drawn = self.canvas.create_text(left, cursor, text="⚠ " + text, anchor="nw", font=self.font, fill=WARN, width=self.panel_w - 20, tags="panel")
            cursor = self.canvas.bbox(drawn)[3] + 8
        return cursor

    def _buttons(self) -> list:
        """The panel's header buttons, right to left: (tag, icon, distance from the right edge, state: None for a plain button, else on/off, tooltip)."""
        return [
            ("btn_close", "close", 10, None, t("Hide the quest tracker. Press {key} in the game to bring it back.", key=self.hotkeys["tracker"])),
            ("btn_cal", "calibrate", 34, None, t("Calibrate the arrows. Click on the characters or NPCs it asks for, so the arrows line up with the game.")),
            ("btn_arrows", "arrows", 58, self.show_arrows, t("Arrows over NPCs, doors and map exits: shown. Click to hide them.") if self.show_arrows
             else t("Arrows over NPCs, doors and map exits: hidden. Click to show them.")),
            ("btn_autocopy", "copy", 82, self.auto_copy, t("Copy each step's /travel coordinates to the clipboard automatically: on. Click to turn it off.") if self.auto_copy
             else t("Copy each step's /travel coordinates to the clipboard automatically: off. Click to turn it on.")),
        ]

    def _icon(self, name: str, colour: str, bg: str = PANEL_BG, struck: bool = False, size: int = 16):
        """A smooth line icon for a header button (drawn at 8x, shrunk, blended onto the panel colour); a slash through it when `struck` (switched off)."""
        key = ("icon", name, colour, bg, struck, size)
        if key not in self._photos:
            try:
                from PIL import Image, ImageDraw, ImageTk
            except ImportError:
                return None
            k = 8
            big = size * k
            image = Image.new("RGB", (big, big), bg)
            d = ImageDraw.Draw(image)
            u = big / 16
            w = round(1.6 * u)

            def line(*pts):
                d.line([(a * u, b * u) for a, b in pts], fill=colour, width=w, joint="curve")
                for a, b in (pts[0], pts[-1]):
                    d.ellipse((a * u - w / 2, b * u - w / 2, a * u + w / 2, b * u + w / 2), fill=colour)
            if name == "close":
                line((4, 4), (12, 12))
                line((12, 4), (4, 12))
            elif name == "calibrate":   # a sight: ring and four ticks
                d.ellipse((4 * u, 4 * u, 12 * u, 12 * u), outline=colour, width=w)
                line((8, 1.5), (8, 5)); line((8, 11), (8, 14.5)); line((1.5, 8), (5, 8)); line((11, 8), (14.5, 8))
            elif name == "arrows":   # the arrow the overlay hangs over a target
                line((8, 2.5), (8, 12))
                line((3.5, 8), (8, 12.5), (12.5, 8))
            elif name == "book":     # an open book: two pages from a spine
                line((8, 4.5), (8, 13.5))
                line((8, 4.5), (5, 3.2), (1.8, 3.5), (1.8, 12.5), (5, 12.2), (8, 13.5))
                line((8, 4.5), (11, 3.2), (14.2, 3.5), (14.2, 12.5), (11, 12.2), (8, 13.5))
            elif name == "copy":     # two sheets
                d.rounded_rectangle((2.5 * u, 5 * u, 10.5 * u, 14 * u), radius=1.5 * u, outline=colour, width=w)
                d.rounded_rectangle((5.5 * u, 2 * u, 13.5 * u, 11 * u), radius=1.5 * u, outline=colour, width=w, fill=bg)
            if struck:
                d.line((2.5 * u, 14 * u, 13.5 * u, 2 * u), fill=bg, width=round(4.2 * u))
                d.line((2.5 * u, 14 * u, 13.5 * u, 2 * u), fill=colour, width=w)
            self._photos[key] = ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))
        return self._photos[key]

    def _toggle(self, setting: str, event=None) -> str:
        value = not getattr(self, setting)
        setattr(self, setting, value)
        if setting == "auto_copy" and hasattr(self.model, "set_auto_copy"):
            self.model.set_auto_copy(value)
        mapping.update_config({"arrows" if setting == "show_arrows" else "auto_copy": value})
        self._tip_off(None)
        self._draw_panel(force=True)
        return "break"

    def _tick(self, size: int, colour: str, bg: str = PANEL_BG):
        """A smooth tick: drawn at 8x, shrunk with a good filter and blended onto the panel's own colour, so it has no jagged edge (the see-through
        window cannot blend, and the font's tick is a fallback glyph). None without Pillow."""
        key = ("tick", size, colour, bg)
        if key not in self._photos:
            try:
                from PIL import Image, ImageDraw, ImageTk
            except ImportError:
                return None
            big = size * 8
            image = Image.new("RGB", (big, big), bg)
            draw = ImageDraw.Draw(image)
            points = [(big * 0.14, big * 0.54), (big * 0.40, big * 0.78), (big * 0.86, big * 0.24)]
            width = round(big * 0.15)
            draw.line(points, fill=colour, width=width, joint="curve")
            for x, y in (points[0], points[-1]):   # round ends
                draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=colour)
            self._photos[key] = ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))
        return self._photos[key]

    def _copy_icon(self, right: float, top: float, index: int, flash: bool) -> None:
        """Two overlapping sheets (a tick for a moment after a copy), right edge at `right`. The box behind it is what takes the click."""
        c, tags = self.canvas, ("panel", "btn_copy", f"copy:{index}")
        colour = "#3ddc97" if flash else DIM
        c.create_rectangle(right - 18, top - 1, right, top + 17, fill=PANEL_BG, outline=PANEL_BG, tags=tags)
        tick = self._tick(16, colour) if flash else None
        if tick:
            c.create_image(right - 17, top, image=tick, anchor="nw", tags=tags)
        elif flash:
            c.create_line(right - 14, top + 9, right - 9, top + 14, right - 3, top + 4, fill=colour, width=2, tags=tags)
        else:
            c.create_rectangle(right - 16, top + 5, right - 6, top + 15, outline=colour, width=1, tags=tags)
            c.create_rectangle(right - 12, top + 1, right - 2, top + 11, outline=colour, fill=PANEL_BG, width=1, tags=tags)

    def _wiki_icon(self, title_box, top: int, quest: dict) -> None:
        """A book after the quest's name: a click opens the quest's Dofus Wiki page in the default browser."""
        self._wiki_url = quest.get("wiki") or "https://dofuswiki.fandom.com/wiki/" + quote(quest["name"].replace(" ", "_"), safe="!'()")
        tags = ("panel", "btn_wiki", "hintref", "hint:btn_wiki")
        self._hints["hint:btn_wiki"] = t("Open this quest's page on the Dofus Wiki")
        at = (title_box[2] + 6) if title_box else self.panel_pos[0] + 10
        icon = self._icon("book", DIM)
        if icon:
            self.canvas.create_image(at, top + 1, image=icon, anchor="nw", tags=tags)
        else:
            self.canvas.create_text(at, top, text=GLYPHS["book"], anchor="nw", font=self.bold, fill=DIM, tags=tags)

    def _open_wiki(self, event=None) -> str:
        url = getattr(self, "_wiki_url", None)
        if url:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()   # the default browser; it may take a moment to start
            self.log(f"helper: opened {url}")
        return "break"

    def _copy_click(self, event) -> None:
        index = next((int(t.split(":")[1]) for t in self.canvas.gettags("current") if t.startswith("copy:")), None)
        steps = ((self.model.guide() or {}).get("guide") or {}).get("steps", [])
        if index is None or index >= len(steps) or steps[index].get("x") is None:
            return
        command = f"/travel {steps[index]['x']},{steps[index]['y']}"
        threading.Thread(target=clipboard.copy_command, args=(command,), daemon=True).start()   # clip.exe: the text outlives this program
        self._copied = (index, time.monotonic())
        self._draw_panel(force=True)
        self.root.after(int(COPIED_FLASH_S * 1000) + 50, lambda: self._draw_panel(force=True))
        self.log(f"helper: copied {command}")

    def _press(self, event) -> None:
        self._grab = None if any(t.startswith("btn") for t in self.canvas.gettags("current")) else (event.x, event.y)

    def _drag(self, event) -> None:
        if getattr(self, "_grab", None):
            dx, dy = event.x - self._grab[0], event.y - self._grab[1]
            self.canvas.move("panel", dx, dy)
            self.panel_pos = (self.panel_pos[0] + dx, self.panel_pos[1] + dy)
            self._grab = (event.x, event.y)

    def _release(self, event) -> None:
        if getattr(self, "_grab", None):
            self._grab = None
            mapping.update_config({"panel": [round(self.panel_pos[0]), round(self.panel_pos[1])]})
