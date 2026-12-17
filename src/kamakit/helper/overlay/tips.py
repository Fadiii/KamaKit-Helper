"""The cards shown when the pointer rests on an item or a monster in the quest panel: price, recipe, drops, and for a
monster its drops and kamas an hour (data from the site: items.py).

A part of the overlay window (window.py `OverlayWindow`): the methods use its state."""

import math

from kamakit.helper import i18n
from kamakit.helper.i18n import t
from kamakit.helper.overlay import items as items_mod
from kamakit.helper.overlay.style import DIM, ITEM, OK, TEXT, TIP_BG, WARN


class TipMixin:
    def _tip_move(self, event) -> None:
        if getattr(self, "_tip_hiding", None):
            self.root.after_cancel(self._tip_hiding)
            self._tip_hiding = None
        hint = next((self._hints.get(t) for t in self.canvas.gettags("current") if t.startswith("hint:")), None)
        if hint:
            if self._hint != (hint, event.x, event.y):
                self._hint = (hint, event.x, event.y)
                self._draw_hint_tip()
            return
        monster = next((t.split(":") for t in self.canvas.gettags("current") if t.startswith("monster:")), None)
        if monster is not None and self.cards:
            reference = (int(monster[1]), int(monster[2]) if len(monster) > 2 and monster[2] else None, event.x, event.y)
            if reference != getattr(self, "_monster_tip", None):
                self._monster_tip = reference
                self._draw_tip()
            return
        item = next((int(t[5:]) for t in self.canvas.gettags("current") if t.startswith("item:")), None)
        if item is not None and self.cards:
            self._monster_tip = None
            self._tip = (item, event.x, event.y)
            self._draw_tip()

    def _tip_off(self, event) -> None:
        if event is not None:
            def finish():
                self._tip_hiding = None
                tags = self.canvas.gettags("current")
                if "monsterref" in tags or "itemref" in tags or "hintref" in tags:
                    return
                self._hint = None
                self.canvas.delete("hint-tip")
                self._monster_tip = None
                self.canvas.delete("monster-tip")
                if "tip" not in tags:
                    self._tip_off(None)
            if getattr(self, "_tip_hiding", None):
                self.root.after_cancel(self._tip_hiding)
            self._tip_hiding = self.root.after(150, finish)
            return
        self._tip = None
        self._monster_tip = None
        self._hint = None
        self.canvas.delete("hint-tip")
        self.canvas.delete("tip")
        self.canvas.delete("monster-tip")

    def _draw_hint_tip(self) -> None:
        """The wiki's note on a step, in a card by the pointer."""
        c = self.canvas
        c.delete("hint-tip")
        note, px, py = self._hint
        W, P = 300, 10
        text = c.create_text(0, 0, text=note, font=self.font, width=W - 2 * P, anchor="nw")
        box = c.bbox(text)
        c.delete(text)
        height = box[3] - box[1] + 2 * P
        sw, sh = (self.rect[2], self.rect[3]) if self.rect else (c.winfo_width(), c.winfo_height())
        x0 = max(6, min(px + 16, sw - W - 6))
        y0 = max(6, py - height - 14) if py + 18 + height > sh - 6 else py + 18
        c.create_rectangle(x0, y0, x0 + W, y0 + height, fill="#141925", outline="#3a4a6a", tags="hint-tip")
        c.create_text(x0 + P, y0 + P, text=note, font=self.font, width=W - 2 * P, anchor="nw", fill=TEXT, tags="hint-tip")

    def _photo(self, item: int, size: int, monster: bool = False):
        key = (item, size, monster)
        if key not in self._photos:
            from PIL import ImageTk

            image = self.cards.picture(item, size, monster=monster)
            if not image:   # not loaded yet (or none): try again next time
                return None
            self._photos[key] = ImageTk.PhotoImage(image)
        return self._photos[key]

    def _draw_tip(self) -> None:
        """The card of the item under the pointer: picture, profession and level, recipe, a tick on what the character owns. Redrawn while it is
        shown, because the data arrives from the dashboard a moment after the pointer does."""
        c = self.canvas
        c.delete("tip")
        c.delete("monster-tip")
        if getattr(self, "_monster_tip", None) and not self._tip:
            self._draw_monster_tip()
            return
        if not self._tip or not self.cards:
            return
        item, px, py = self._tip
        character = ((self.model.guide() or {}).get("tracked") or {}).get("character")
        card = self.cards.card(item, character)
        lines = card["lines"] if card else None
        W, P = 300, 12
        rows = len(lines["recipe"]) if lines else 0
        name_w = W - 2 * P - 56 - (76 if lines and lines["job"] else 0)   # the profession takes the top right
        head = 44 + 2 * P + (20 * (math.ceil(self.bold.measure(lines["name"]) / name_w) - 1) if lines else 0)
        if lines:
            height = head + (26 + rows * 32 if rows else 0)
        else:
            height = 56
        drop_rows = []
        drops = (lines or {}).get("drops", [])[:3]
        drop_width, drop_height = 70, 146
        if drops and not hasattr(self, "_drop_font"):
            self._drop_font = self.font.copy()
            self._drop_font.configure(size=-9)
        name_height = self._drop_font.metrics("linespace") * 3 if drops else 0
        for drop in drops:
            name = drop['name']
            label = name
            while True:
                measure = c.create_text(0, 0, text=label, width=drop_width - 12, justify="center", font=self._drop_font)
                bbox = c.bbox(measure)
                label_height = bbox[3] - bbox[1]
                c.delete(measure)
                if label_height <= name_height or len(name) <= 1:
                    break
                name = name[:-1].rstrip()
                label = name + '...'
            drop_rows.append((drop, label_height, label))
        if drop_rows:
            drop_height = max(drop_height, 6 + name_height + 2 + 68 + 2 + 2 * self._drop_font.metrics("linespace") + 6)
            height += 14 + drop_height
            if any(not d.get("zone_bonus_captured") for d in drops):
                height += 16
        if rows or drop_rows:   # the last recipe row or drop card would otherwise end at the card's edge
            height += P
        sw, sh = (self.rect[2], self.rect[3]) if self.rect else (c.winfo_width(), c.winfo_height())
        x0 = max(6, min(px + 16, sw - W - 6))
        y0 = max(6, py - height - 14) if py + 18 + height > sh - 6 else py + 18
        tags = ("tip",)
        c.create_rectangle(x0, y0, x0 + W, y0 + height, fill="#141925", outline="#3a4a6a", width=1, tags=tags)
        if not lines:
            c.create_text(x0 + P, y0 + 18, text=t("Loading…"), anchor="nw", font=self.font, fill=DIM, tags=tags)
            return
        self._tip_picture(item, x0 + P, y0 + P, 44, bool(lines["have"]), tags)
        tx = x0 + P + 44 + 12
        name_item = c.create_text(tx, y0 + P, text=lines["name"], anchor="nw", font=self.bold, fill=ITEM, width=name_w, tags=tags)
        if lines["job"]:   # top right, two lines, right-aligned: the profession, then its level
            c.create_text(x0 + W - P, y0 + P, text=lines["job"], anchor="ne", font=self.bold, fill=WARN, tags=tags)
            if lines["level"]:
                c.create_text(x0 + W - P, y0 + P + 20, text=t("Level {level}", level=lines["level"]), anchor="ne", font=self.font, fill=WARN, tags=tags)
        text_y = c.bbox(name_item)[3] + 2   # under the name, however many lines it took
        if lines["sub"]:
            c.create_text(tx, text_y, text=lines["sub"], anchor="nw", font=self.font, fill=DIM, tags=tags)
        if lines["have"] is not None:
            tick = self._tick(12, OK, TIP_BG) if lines["have"] else None
            if tick:
                c.create_image(tx, text_y + 20, image=tick, anchor="nw", tags=tags)
            c.create_text(tx + (15 if tick else 0), text_y + 18, text=(("✓ " if not tick else "") + t("You own {n}", n=lines["have"])) if lines["have"] else t("You own none"),
                          anchor="nw", font=self.font, fill=OK if lines["have"] else DIM, tags=tags)
        y = y0 + head
        if rows:
            c.create_text(x0 + P, y, text=t("RECIPE"), anchor="nw", font=self.font, fill=DIM, tags=tags)
            c.create_text(x0 + W - P - 62, y, text=t("NEED"), anchor="ne", font=self.font, fill=DIM, tags=tags)
            if lines["recipe"][0]["have"] is not None:
                c.create_text(x0 + W - P, y, text=t("OWNED"), anchor="ne", font=self.font, fill=DIM, tags=tags)
            y += 26
            for g in lines["recipe"]:
                self._tip_picture(g["id"], x0 + P + 2, y, 26, g["ok"], tags)
                c.create_text(x0 + P + 40, y + 6, text=g["name"], anchor="nw", font=self.font, fill=ITEM, tags=tags)
                c.create_text(x0 + W - P - 62, y + 6, text=f"× {g['qty']}", anchor="ne", font=self.font, fill=DIM, tags=tags)
                if g["have"] is not None:
                    c.create_text(x0 + W - P, y + 6, text=str(g["have"]), anchor="ne", font=self.font, fill=OK if g["ok"] else WARN if g["have"] else DIM, tags=tags)
                y += 32
        if drop_rows:
            y += 8
            c.create_line(x0 + P, y, x0 + W - P, y, fill="#3a4a6a", tags=tags)
            y += 6
            for index, (drop, label_height, label) in enumerate(drop_rows):
                left = x0 + P + index * (drop_width + 6)
                right, top, bottom, radius = left + drop_width, y, y + drop_height, 8
                monster_tags = (*tags, "monsterref", f"monster:{drop['id']}:{(drop.get('area') or {}).get('id', '')}")
                c.create_polygon(left + radius, top, right - radius, top, right, top, right, top + radius,
                                 right, bottom - radius, right, bottom, right - radius, bottom, left + radius, bottom,
                                 left, bottom, left, bottom - radius, left, top + radius, left, top,
                                 smooth=True, splinesteps=24, fill="#0e1724", outline="#40546b", width=1, tags=monster_tags)
                c.create_text((left + right) / 2, y + 6, text=label, width=drop_width - 12, justify="center", anchor="n", font=self._drop_font, fill=TEXT, tags=monster_tags)
                photo = self._photo(drop["icon"], 68, monster=True)
                if photo:
                    c.create_image((left + right) / 2, y + 6 + name_height + 2, anchor="n", image=photo, tags=monster_tags)
                bonus = drop.get("zone_bonus", 40)
                label = t("{bonus}% zone", bonus=f"{bonus:+g}") + ("" if drop.get("zone_bonus_captured") else "*")
                c.create_text((left + right) / 2, bottom - 6 - self._drop_font.metrics("linespace"), text=label, anchor="s", font=self._drop_font, fill=DIM, tags=monster_tags)
                c.create_text((left + right) / 2, bottom - 6, text=drop['chance'], anchor="s", font=self._drop_font, fill=TEXT, tags=monster_tags)
            if any(not d.get("zone_bonus_captured") for d in drops):
                c.create_text(x0 + P, y + drop_height + 2, text=t("* Default zone bonus"), anchor="nw", font=self._drop_font, fill=DIM, tags=tags)
        self._draw_monster_tip()

    def _draw_monster_tip(self):
        reference = getattr(self, "_monster_tip", None)
        if not reference or not self.cards:
            return
        monster, area, px, py = reference
        character = ((self.model.guide() or {}).get("tracked") or {}).get("character")
        server = getattr(getattr(self.model, "pipeline", None), "server_id", None)
        info = self.cards.monster_card(monster, character, area, server) if server is not None else self.cards.monster_card(monster, character, area)
        c, width, pad = self.canvas, 330, 12
        tags = ("monster-tip",)
        # Measure all wrapped text before positioning the card within the game window.
        title = info["name"] if info else t("Loading monster…")
        name_id = c.create_text(0, 0, text=title, font=self.bold, anchor="nw", width=width - 92)
        name_height = c.bbox(name_id)[3] - c.bbox(name_id)[1]
        c.delete(name_id)
        head = max(60, name_height + 40)
        area_name = ((info or {}).get("area") or {}).get("name", t("Area unknown"))
        if info:
            bonus = f"{info.get('zone_bonus', 40):+g}"
            area_name += "\n" + (t("Zone bonus {bonus}%", bonus=bonus) if info.get("zone_bonus_captured") else t("Zone bonus {bonus}% (default)", bonus=bonus))
        area_id = c.create_text(0, 0, text=area_name, font=self.font, anchor="nw", width=width - 2 * pad)
        area_height = c.bbox(area_id)[3] - c.bbox(area_id)[1]
        c.delete(area_id)
        row_heights = []
        for drop in (info or {}).get("drops", []):
            measure = c.create_text(0, 0, text=drop["name"], font=self.font, width=width - 202, anchor="nw")
            box = c.bbox(measure)
            row_heights.append(max(32, box[3] - box[1] + 8))
            c.delete(measure)
        height = pad * 2 + head + area_height + 54 + (sum(row_heights) if row_heights else 36)
        if (info or {}).get("farm_excluded_reason"):
            height += 24
        sw, sh = (self.rect[2], self.rect[3]) if self.rect else (c.winfo_width(), c.winfo_height())
        x = max(6, min(px + 16, sw - width - 6))
        y = max(6, py - height - 14) if py + 18 + height > sh - 6 else py + 18
        c.create_rectangle(x, y, x + width, y + height, fill="#141925", outline="#3a4a6a", tags=tags)
        if not info:
            c.create_text(x + pad, y + pad, text=title, anchor="nw", font=self.font, fill=DIM, tags=tags)
            return
        c.create_rectangle(x + pad, y + pad, x + pad + 44, y + pad + 44, fill="#0d1017", outline="#2f3648", tags=tags)
        photo = self._photo(info["icon"], 40, monster=True)
        if photo:
            c.create_image(x + pad + 22, y + pad + 22, image=photo, tags=tags)
        tx = x + pad + 56
        c.create_text(tx, y + pad, text=title, anchor="nw", width=width - 92, font=self.bold, fill=ITEM, tags=tags)
        average = f"{info['level']:g}" if info.get("level") is not None else t("unknown")
        c.create_text(tx, y + pad + name_height + 2, text=t("Average level {level}", level=average), anchor="nw", font=self.font, fill=DIM, tags=tags)
        c.create_text(x + pad, y + pad + head, text=area_name, width=width - 2 * pad, anchor="nw", font=self.font, fill=DIM, tags=tags)
        cursor = y + pad + head + area_height + 4
        rate = t("Unknown") if info.get("kamas_hour") is None else i18n.number(info["kamas_hour"])
        c.create_text(x + pad, cursor, text=t("Kamas/Hour"), anchor="nw", font=self.font, fill=TEXT, tags=tags)
        c.create_text(x + width - pad, cursor, text=("≥ " if info.get("unpriced") and info.get("kamas_hour") is not None else "") + rate, anchor="ne", font=self.bold, fill=WARN, tags=tags)
        cursor += 22
        if info.get("farm_excluded_reason"):
            c.create_text(x + pad, cursor, text=t("Special encounter · excluded from Farm estimates"), width=width - 2 * pad, anchor="nw", font=self.font, fill=DIM, tags=tags)
            cursor += 24
        c.create_line(x + pad, cursor, x + width - pad, cursor, fill="#3a4a6a", tags=tags)
        cursor += 6
        c.create_text(x + pad, cursor, text=t("TOP DROPS"), anchor="nw", font=self.font, fill=DIM, tags=tags)
        c.create_text(x + width - pad - 86, cursor, text=t("DROP %"), anchor="ne", font=self.font, fill=DIM, tags=tags)
        c.create_text(x + width - pad, cursor, text=t("KAMAS/HOUR"), anchor="ne", font=self.font, fill=DIM, tags=tags)
        cursor += 22
        for drop, row_height in zip(info["drops"], row_heights):
            self._tip_picture(drop["id"], x + pad, cursor, 26, False, tags)
            c.create_text(x + pad + 36, cursor + 3, text=drop["name"], width=width - 202, anchor="nw", font=self.font, fill=ITEM, tags=tags)
            chance = drop.get("chance")
            chance_label = items_mod.chance_text(chance) if chance is not None else "—"
            c.create_text(x + width - pad - 86, cursor + 3, text=chance_label, anchor="ne", font=self.font, fill=DIM, tags=tags)
            income = t("Unknown") if drop.get("kamas_hour") is None else t("{kamas}/h", kamas=i18n.number(drop["kamas_hour"]))
            c.create_text(x + width - pad, cursor + 3, text=income, anchor="ne", font=self.font, fill=WARN, tags=tags)
            cursor += row_height
        if not info["drops"]:
            c.create_text(x + pad, cursor, text=t("No priced resource or consumable drops."), width=width - 2 * pad, anchor="nw", font=self.font, fill=DIM, tags=tags)
        c.tag_raise("monster-tip")

    def _tip_picture(self, item: int, x: float, y: float, size: int, owned: bool, tags) -> None:
        """The item's picture in a dark frame, with a green tick on its corner when the character owns it."""
        c = self.canvas
        c.create_rectangle(x, y, x + size, y + size, fill="#0d1017", outline="#2f3648", tags=tags)
        photo = self._photo(item, size - 6)
        if photo:
            c.create_image(x + size / 2, y + size / 2, image=photo, tags=tags)
        if owned:
            r = 8 if size < 40 else 9
            cx, cy = x + size, y
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=OK, outline="#141925", width=2, tags=tags)
            c.create_line(cx - r / 2, cy, cx - 1, cy + r / 2 - 1, cx + r / 2, cy - r / 2, fill="#06241a", width=2, tags=tags)
