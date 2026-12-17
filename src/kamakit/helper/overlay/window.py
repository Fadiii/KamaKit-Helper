"""The transparent window over the game (tkinter, Windows).

One borderless, always-on-top window covers the game's drawing area. Its background is a colour Windows makes see-through (and
click-through: a click on a see-through pixel goes to the game), so only what we draw can be clicked. The window never takes the
keyboard focus, and hides itself whenever the game is minimised or another program is in front. It only draws: nothing is sent to
the game.

This module: following the game window, the keyboard shortcuts, toasts, the arrows over the NPC or door of the current step (guide.py),
the calibration, and the status box of extensions (helper/extensions.py). Its parts, as mixins of `OverlayWindow`:

| Module | What it draws |
|---|---|
| panel.py | the quest panel: steps, needed items, warnings, buttons |
| tips.py | item and monster cards under the pointer |
| percwin.py | Perceptor Watch |
| nodes.py | the resource highlight |
| macrowin.py | the Macros window |
| style.py | font, colours, sizes |
"""

import importlib
import json
import math
import queue
import time
import zlib
from pathlib import Path
import tkinter as tk
import tkinter.font as tkfont

from kamakit.helper import gathering as gathering_mod, hotkeys, i18n, nodeglow, occlusion
from kamakit.helper.i18n import t
from kamakit.helper.overlay import guide as guide_mod
from kamakit.helper.overlay import arrowshape, items as items_mod, layered, mapping, screencap, winapi
from kamakit.helper.overlay import perceptors as perc_mod
from kamakit.helper.overlay.macrowin import MacroMixin
from kamakit.helper.overlay.nodes import NodesMixin
from kamakit.helper.overlay.panel import PanelMixin
from kamakit.helper.overlay.percwin import PerceptorMixin
from kamakit.helper.overlay.style import FONT_FILE, ARROW_FILL, DIM, FONT, GAP, HIDE_AFTER_S, HOP, HOP_SECONDS, KEY, NODES_OFF, NODES_ON, OK, PANEL_BG, PANEL_WIDTH, TEXT, TIP_HEIGHT, TRACKER_HIDDEN_TOAST, TRACKER_TOAST_SECONDS, WARN  # noqa: F401 - FONT_FILE: tests
from kamakit.helper.overlay.tips import TipMixin


class OverlayWindow(PanelMixin, TipMixin, PerceptorMixin, NodesMixin, MacroMixin):
    def __init__(self, model, game_title: str | None = None, demo: bool = False, log=print, features=()):
        self.model, self.title, self.demo, self.log = model, game_title, demo, log
        self.features = list(features)   # optional features another build adds (helper/extensions.py): a shortcut and a status box each
        for feature in self.features:
            hotkeys.register(feature.action, feature.default_key, feature.label)
        self.config = mapping.load_config()
        self.rect: tuple[int, int, int, int] | None = None
        self.view: mapping.View | None = None
        self.base_view: mapping.View | None = None
        self.game_hwnd: int | None = None
        self.arrows: list = []
        self.guide_json: dict | None = None
        self.panel_pos = tuple(self.config.get("panel", (24, 24)))
        self.panel_w = self._clamp_width(self.config.get("panel_width", PANEL_WIDTH))
        self.box_pos = tuple(self.config["updater"]) if isinstance(self.config.get("updater"), (list, tuple)) and len(self.config["updater"]) == 2 else None
        self._box_grab = None
        self.watch = perc_mod.Watch(self.config.get("perceptors"))   # Perceptor Watch: shown while the character has a perceptor
        self._perc_grab = None            # ("move" | "size", pointer x, y, box x, y, w, h)
        self._perc_drawn = None
        self._perc_up = False
        self._perc_copied = None          # (row, until): the coordinates show a tick for a moment after a click
        self._perc_toast_drawn = None
        self.hotkeys = hotkeys.load(self.config)   # action -> its key (the Settings window changes them)
        self._keys_down: dict[str, bool] = {}
        self._requests: queue.SimpleQueue = queue.SimpleQueue()   # work other threads hand to the window's thread (the tray's Settings)
        self.settings = None
        self._mac_init()
        self.tip_height = {**TIP_HEIGHT, **self.config.get("arrow_height", {})}
        self.layer = None   # anti-aliased arrows (layered.ArrowLayer), when this machine can
        self.hidden = True
        self.show_arrows = self.config.get("arrows", True) is not False
        self.auto_copy = self.config.get("auto_copy", True) is not False
        if hasattr(model, "set_auto_copy"):
            model.set_auto_copy(self.auto_copy)
        if hasattr(model, "overlay_visible"):
            model.overlay_visible = self.guide_shown   # the quest guide copies a step's /travel only while its overlay is shown
        if hasattr(model, "game_in_front"):
            model.game_in_front = self.game_front      # the item names of the lists are copied whenever the game is in front, whatever windows are open
        self.tracker_visible = self.config.get("tracker_visible", True) is not False   # the player's choice, kept between runs; independent of the game being in front
        self.show_nodes = self.config.get("resource_highlight", True) is not False   # rings on the ready resource nodes (helper/gathering.py)
        self.node_marks: list = []
        self._nodes_drawn = None
        self._toast_text = TRACKER_HIDDEN_TOAST
        self._box_drawn = None
        self._toast_until = 0.0
        self._toast_drawn = None
        self.cal: dict | None = None      # a calibration in progress
        self.cap: tk.Toplevel | None = None
        self._panel_at, self._panel_later, self._lost_since = 0.0, None, None
        self._plan = None
        self._errors: set[str] = set()
        self._copied: tuple[int, float] | None = None   # (step index, when): the icon shows a tick for a moment
        base = getattr(model, "base", None)
        self.cards = items_mod.ItemCards(base, log, token=getattr(model, "token", None)) if base else None   # item tooltips need the dashboard (not in --demo)
        self.gathering = gathering_mod.Gathering(base, log, token=getattr(model, "token", None)) if base else None
        self.node_shapes = nodeglow.Shapes(base, log) if base else None
        self.node_map: dict | None = None   # the map's node shapes (helper/nodeglow.py), None until fetched
        self.glows = None   # the real glows (layered.GlowLayer), when this machine can
        self._soft: dict = {}   # (gfx, sx, sy, scale, colour, k) -> (left, top, make): soft glow pictures made
        self.cover = occlusion.Cover()   # which nodes a menu (or anything) covers on the game's screen
        self.grabber = None              # screencap.Grabber, when this machine can
        self.covered: set = set()        # the nodes whose glow and value are hidden: something covers them
        self._spots: dict = {}           # node -> its picture and label on screen (x, y, w, h)
        self._glows: dict = {}   # (gfx, sx, sy, scale, colour) -> (PhotoImage, left, top)
        self._tip: tuple[int, float, float] | None = None   # the item under the pointer and where
        self._monster_tip = None
        self._tip_hiding = None
        self._photos: dict = {}   # (item, size) -> PhotoImage: tkinter drops a picture nobody holds
        self._archmonsters: set[tuple[int | None, int]] = set()
        self._archmonster_ids = self._load_archmonster_ids()
        self._lang = i18n.current()   # the language of what is drawn: another one draws everything again

    # ------------------------------------------------------------------ setup

    def run(self) -> None:
        winapi.enable_dpi_awareness()
        winapi.load_font(FONT_FILE)
        self.root = root = tk.Tk()
        root.overrideredirect(True)
        root.configure(bg=KEY)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.font, self.bold = tkfont.Font(family=FONT, size=10), tkfont.Font(family=FONT, size=11, weight="bold")
        self.hint_font = tkfont.Font(family=FONT, size=8, weight="bold")
        self.label_px = 8 * root.winfo_fpixels("1p") * 0.9   # the resource values: 10 % under the hints
        self.node_font = tkfont.Font(family=FONT, size=-max(7, round(self.label_px)), weight="bold")
        self._hints: dict[str, str] = {}   # the "?" marks of the steps drawn: tag -> the wiki's note
        self._hint = None
        self.big = tkfont.Font(family=FONT, size=14, weight="bold")
        root.geometry("1x1+0+0")
        root.update_idletasks()
        self.hwnd = winapi.toplevel_of(root.winfo_id())
        winapi.make_unobtrusive(self.hwnd)
        root.withdraw()
        self._open_world()
        if layered.available:
            try:
                self.layer = layered.ArrowLayer()
            except Exception as e:   # noqa: BLE001 - fall back to drawing the arrows with tkinter
                self._once("layer", e)
            try:
                self.glows = layered.GlowLayer(self.hwnd)
            except Exception as e:   # noqa: BLE001 - fall back to the band on the canvas
                self._once("glows", e)
        if screencap.available:
            try:
                self.grabber = screencap.Grabber()
            except Exception as e:   # noqa: BLE001 - then nothing is hidden under menus
                self._once("grabber", e)
        if self.node_shapes and self.show_nodes:
            self.node_shapes.start()   # every shape, once: the glow is there as soon as a map's nodes are
        for tag, handler in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._drag), ("<ButtonRelease-1>", self._release)):
            self.canvas.tag_bind("panel", tag, handler)
        self.canvas.tag_bind("btn_close", "<ButtonPress-1>", self._hide_tracker)
        root.protocol("WM_DELETE_WINDOW", self._hide_tracker)
        self.canvas.tag_bind("btn_cal", "<ButtonPress-1>", lambda e: self._calibrate())
        self.canvas.tag_bind("btn_arrows", "<ButtonPress-1>", lambda e: self._toggle("show_arrows"))
        self.canvas.tag_bind("btn_autocopy", "<ButtonPress-1>", lambda e: self._toggle("auto_copy"))
        self.canvas.tag_bind("btn_copy", "<ButtonPress-1>", self._copy_click)
        self.canvas.tag_bind("btn_wiki", "<ButtonPress-1>", self._open_wiki)
        self.canvas.tag_bind("btn_wiki", "<Enter>", lambda e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("btn_wiki", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        self.canvas.tag_bind("btn_resize", "<ButtonPress-1>", self._resize_press)
        self.canvas.bind("<B1-Motion>", self._resize_drag, add="+")   # on the canvas: the grip is redrawn while it is dragged
        self.canvas.bind("<ButtonRelease-1>", self._resize_release, add="+")
        self.canvas.tag_bind("btn_resize", "<Enter>", lambda e: self.canvas.configure(cursor="size_we"))
        self.canvas.tag_bind("btn_resize", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        self.canvas.tag_bind("features", "<ButtonPress-1>", self._box_press)
        self.canvas.bind("<B1-Motion>", self._box_drag, add="+")
        self.canvas.bind("<ButtonRelease-1>", self._box_release, add="+")
        self.canvas.tag_bind("perc_close", "<ButtonPress-1>", self._perc_close)
        self.canvas.tag_bind("perc_coord", "<ButtonPress-1>", self._perc_copy)
        self.canvas.tag_bind("perc_coord", "<Enter>", lambda e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("perc_coord", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        self.canvas.tag_bind("perc_resize", "<ButtonPress-1>", lambda e: self._perc_press(e, "size"))
        self.canvas.tag_bind("perc_body", "<ButtonPress-1>", lambda e: self._perc_press(e, "move"))
        self.canvas.tag_bind("perc_resize", "<Enter>", lambda e: self.canvas.configure(cursor="size_nw_se"))
        self.canvas.tag_bind("perc_resize", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        self.canvas.bind("<B1-Motion>", self._perc_motion, add="+")
        self.canvas.bind("<ButtonRelease-1>", self._perc_release, add="+")
        self._mac_bind()
        self.canvas.tag_bind("questref", "<ButtonPress-1>", self._quest_link_click)
        self.canvas.tag_bind("questref", "<Enter>", lambda e: self.canvas.configure(cursor="hand2"))
        self.canvas.tag_bind("questref", "<Leave>", lambda e: self.canvas.configure(cursor=""))
        for tag, handler in (("<Enter>", self._tip_move), ("<Motion>", self._tip_move), ("<Leave>", self._tip_off)):
            self.canvas.tag_bind("itemref", tag, handler)
            self.canvas.tag_bind("monsterref", tag, handler)
            self.canvas.tag_bind("hintref", tag, handler)
            self.canvas.tag_bind("tip", tag, handler)
        self._follow()
        self._think()
        self._frame()
        self._poll_hotkeys()
        try:
            root.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            if self.layer:
                self.layer.close()
            if self.glows:
                self.glows.close()
            if self.grabber:
                self.grabber.close()

    def _open_world(self) -> None:
        """The world graph, for door arrows. Optional: without extracted game data only NPC arrows work."""
        from kamakit.pathing.graph import PACKED, PackedTransitions, WorldGraph

        try:   # developers: the extracted game data, opened here because sqlite objects belong to the thread that made them. Imported
            # by name so the packaged program (no database module) does not bundle the site's game data code
            store = importlib.import_module("kamakit.gamedata.store")
            self._plan = WorldGraph(store.WorldStore.latest()).plan
            return
        except Exception:   # noqa: BLE001 - the packaged program has no database: it carries the map exits itself
            pass
        try:
            self._plan = WorldGraph(PackedTransitions.load(PACKED)).plan
        except Exception as e:   # noqa: BLE001 - say what is missing and carry on
            self.log(f"helper: map exits unavailable ({type(e).__name__}: {e}); door arrows are off.")

    def game_front(self) -> bool:
        """Is the game window in front, shown and not minimised (what `_place` saw at its last tick)? The Quest Tracker window being closed does not
        matter: the item names of the shopping and crafting lists are copied while the player is in the game. Reads only flags (other threads ask)."""
        return bool(getattr(self, "_front", False))

    def guide_shown(self) -> bool:
        """Is the overlay on screen: the game window in front (not even for a blink: a pending hide counts as hidden) and the guide not hidden
        with its key. Asked from other threads, so it reads nothing but flags."""
        return (not getattr(self, "hidden", True) and getattr(self, "tracker_visible", False) and getattr(self, "rect", None) is not None
                and getattr(self, "_lost_since", None) is None)

    # ------------------------------------------------------------------ following the game window

    def _follow(self) -> None:
        try:
            self._place()
        except Exception as e:   # noqa: BLE001 - one bad tick must not end the loop
            self._once("follow", e)
        self.root.after(250, self._follow)

    def _place(self) -> None:
        if self.demo:
            rect, front = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()), True
        else:
            if not self.game_hwnd or not winapi.client_rect(self.game_hwnd):
                self.game_hwnd = winapi.find_game_window(self.title)
            rect = winapi.client_rect(self.game_hwnd) if self.game_hwnd else None
            if rect and winapi.is_minimized(self.game_hwnd):
                rect = None
            front = bool(rect) and winapi.in_front(self.game_hwnd, self.hwnd, winapi.toplevel_of(self.cap.winfo_id()) if self.cap else 0, winapi.toplevel_of(self._mac_dlg.winfo_id()) if self._mac_dlg else 0)
        away = not rect or not front
        self._front = not away
        lost = away or (not self.tracker_visible and time.monotonic() >= self._toast_until and not self._box_visible() and not self._perceptors_visible() and not self._macros_visible()
                        and not self.node_marks)
        if away and not self.hidden and not self._lost_since:
            self._lost_since = time.monotonic()   # the game's window can lose the front for an instant (a dialogue or reward popup)
        if not away:
            self._lost_since = None
        if away and not self.hidden and self._lost_since and time.monotonic() - self._lost_since < HIDE_AFTER_S:
            return   # keep what is drawn through the blink
        if lost:
            self._lost_since = None
            if not self.hidden:
                self.root.withdraw()
                self.hidden = True
            if self.layer:
                self.layer.hide()
            if self.glows:
                self.glows.hide()
            return
        if rect != self.rect:
            self.rect = rect
            self.base_view = mapping.load(rect[2], rect[3])
            self.view = self.base_view
            self.root.geometry("%dx%d+%d+%d" % (rect[2], rect[3], rect[0], rect[1]))
            self._draw_panel(force=True)
        if self.hidden:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            winapi.make_unobtrusive(self.hwnd)
            self.hidden = False

    # ------------------------------------------------------------------ tracker visibility and keyboard shortcut

    def _hide_tracker(self, event=None) -> str:
        self.tracker_visible = False
        mapping.update_config({"tracker_visible": False})   # it stays hidden at the next start
        self._grab = None
        self._tip_off(None)
        if self.cal:
            self._cal_end(save=False)
        for tag in ("panel", "arrow", "cal"):
            self.canvas.delete(tag)
        if self.layer:
            self.layer.hide()
        self._toast(TRACKER_HIDDEN_TOAST)
        return "break"

    def _toast(self, text: str) -> None:
        """A short message at the top of the game (`text` in English, with {key}: the shortcut that undoes it)."""
        self._toast_text = text
        self._toast_until = time.monotonic() + TRACKER_TOAST_SECONDS
        self._toast_drawn = None
        self._place()
        self._draw_toast()

    def _show_tracker(self) -> None:
        self.tracker_visible = True
        mapping.update_config({"tracker_visible": True})
        self._toast_until = 0.0
        self._toast_drawn = None
        self.canvas.delete("toast")
        self._place()
        self._draw_panel(force=True)

    def _key(self, action: str) -> bool:
        """True once when the action's shortcut goes down while the game is in front."""
        down = hotkeys.pressed(self.hotkeys[action], winapi.key_down)
        fired = down and not self._keys_down.get(action) and (self.demo or bool(self.game_hwnd and winapi.in_front(self.game_hwnd, self.hwnd)))
        self._keys_down[action] = down
        return fired

    def _poll_hotkeys(self) -> None:
        try:
            while not self._requests.empty():   # work other threads asked for (opening the Settings window from the tray)
                self._requests.get_nowait()()
        except Exception as e:   # noqa: BLE001 - a failed request must not stop the keys
            self._once("request", e)
        try:
            # each window's key shows it and hides it again
            if self._key("tracker"):
                if self.tracker_visible:
                    self._hide_tracker()
                else:
                    self._show_tracker()
            if self._key("perceptors"):
                if self.watch.visible:
                    self._perc_close()
                elif self.watch.show():
                    self._perc_toast_drawn = None
                    self.canvas.delete("perctoast")
                    self._perc_drawn = None
                    self._place()
            if self._key("macros"):
                self._mac_toggle()
            if self._key("nodes"):
                self.show_nodes = not self.show_nodes
                mapping.update_config({"resource_highlight": self.show_nodes})
                self._toast(NODES_ON if self.show_nodes else NODES_OFF)
            if self._key("paste") and getattr(self.model, "clip", None) is not None:
                self.model.clip.pasted()   # the name on the clipboard is being pasted: the next one takes its place
            for feature in self.features:
                if self._key(feature.action):
                    feature.toggle()
        except Exception as e:   # one key polling failure must not stop captures or the overlay
            self._once("hotkey", e)
        self.root.after(25, self._poll_hotkeys)

    # ------------------------------------------------------------------ settings (the tray icon's Settings window)

    def call_soon(self, fn) -> None:
        """Run `fn` on the window's thread (tkinter is not to be touched from others): the tray's menu runs on its own."""
        self._requests.put(fn)

    def open_settings(self, state, on_startup=None) -> None:
        """The Settings window: what the tray menu says (`state()`: app.HelperApp.state) and the shortcuts. Any thread may ask."""
        def go():
            from kamakit.helper import settings as settings_mod
            if self.settings is not None and self.settings.alive():
                self.settings.lift()
                return
            self.settings = settings_mod.SettingsWindow(self.root, state, dict(self.hotkeys), list(hotkeys.ACTIONS), self.set_hotkeys, on_startup)
        self.call_soon(go)

    def set_hotkeys(self, bindings: dict[str, str]) -> None:
        """New shortcuts from the Settings window: used at once and kept."""
        self.hotkeys = {**self.hotkeys, **bindings}
        self._keys_down.clear()
        mapping.update_config({"hotkeys": dict(self.hotkeys)})
        self._toast_drawn = self._perc_toast_drawn = None
        self._draw_panel(force=True)

    def _box_parts(self) -> list[tuple[bool, list[str]]]:
        """The status box: (running, lines) of each extension feature with something to show (helper/extensions.py)."""
        parts = []
        for feature in self.features:
            lines = feature.lines(self.hotkeys.get(feature.action, feature.default_key))
            if lines:
                parts.append((feature.on(), lines))
        return parts

    def _box_visible(self) -> bool:
        try:
            return bool(self._box_parts())
        except Exception:   # noqa: BLE001
            return False

    def _draw_box(self) -> None:
        """The features' status box: a few small lines, each feature's first in bold, draggable (its place is kept)."""
        parts = self._box_parts()
        key = (tuple((on, tuple(lines)) for on, lines in parts), self.rect and self.rect[2:], self.box_pos)
        if key == self._box_drawn or self._box_grab:
            return
        self._box_drawn = key
        c = self.canvas
        c.delete("features")
        if not parts or self.hidden or not self.rect:
            if parts:
                self._box_drawn = None   # the window is not up yet: draw when it is
            return
        on = any(running for running, _ in parts)
        self._perc_fonts()
        y = 3
        for _, lines in parts:
            for i, line in enumerate(lines):
                drawn = c.create_text(6, y, text=line, anchor="nw", font=self.small_bold if i == 0 else self.small, fill=(OK if on else WARN) if i == 0 else DIM, tags="features")
                y = c.bbox(drawn)[3] + 1
        left, top, right, bottom = c.bbox("features")
        box = c.create_rectangle(left - 4, top - 2, right + 4, bottom + 2, fill=PANEL_BG, outline=OK if on else DIM, tags="features")
        c.tag_lower(box)
        width, height = right - left + 8, bottom - top + 4
        x, y0 = self.box_pos or ((self.rect[2] - width) / 2, 6)
        x, y0 = min(max(0, x), max(0, self.rect[2] - width)), min(max(0, y0), max(0, self.rect[3] - height))
        c.move("features", x - (left - 4), y0 - (top - 2))
        c.tag_raise("features")

    # ------------------------------------------------------------------ Perceptor Watch


    def _draw_switch_prompt(self) -> None:
        """"Switch to the quest you just started?" with Yes and No, in the middle of the game window, until it is answered."""
        pending = self.model.prompt() if hasattr(self.model, "prompt") else None
        key = (pending and pending.get("quest"), self.rect and self.rect[2:], self.hidden)
        if key == getattr(self, "_prompt_drawn", None):
            return
        self._prompt_drawn = key
        c = self.canvas
        c.delete("switch")
        if not pending or self.hidden or not self.rect:
            if pending:
                self._prompt_drawn = None   # the window is not up yet: draw when it is
            return
        width = max(220, min(380, self.rect[2] - 48))
        cx, cy = self.rect[2] / 2, self.rect[3] / 3
        title = c.create_text(cx, cy, text=t("You started a new quest"), anchor="n", font=self.bold, fill=TEXT, width=width - 28, tags="switch")
        name = c.create_text(cx, c.bbox(title)[3] + 6, text=pending.get("name") or "", anchor="n", justify="center", font=self.font, fill=OK, width=width - 28, tags="switch")
        ask = c.create_text(cx, c.bbox(name)[3] + 8, text=t("Switch the guide to it?"), anchor="n", font=self.font, fill=DIM, width=width - 28, tags="switch")
        top = c.bbox(ask)[3] + 12
        for label, yes, x0 in ((t("Yes"), True, cx - 86), (t("No"), False, cx + 6)):
            tag = "switch-yes" if yes else "switch-no"
            box = c.create_rectangle(x0, top, x0 + 80, top + 28, fill="#1f2a3d", outline=OK if yes else DIM, tags=("switch", tag))
            c.create_text(x0 + 40, top + 14, text=label, font=self.bold, fill=TEXT, tags=("switch", tag))
            c.tag_bind(tag, "<ButtonPress-1>", lambda e, y=yes: self._answer_switch(y))
            c.tag_bind(tag, "<Enter>", lambda e, b=box: c.itemconfigure(b, fill="#2b3a55"))
            c.tag_bind(tag, "<Leave>", lambda e, b=box: c.itemconfigure(b, fill="#1f2a3d"))
        left, upper, right, bottom = c.bbox("switch")
        frame = c.create_rectangle(left - 14, upper - 12, right + 14, bottom + 12, fill=PANEL_BG, outline=OK, tags="switch")
        c.tag_lower(frame)
        c.tag_raise("switch")

    def _answer_switch(self, yes: bool) -> str:
        self.model.answer_switch(yes)
        self.canvas.delete("switch")
        self._prompt_drawn = None
        return "break"

    def _box_press(self, event) -> str:
        self._box_grab = (event.x, event.y)
        return "break"

    def _box_drag(self, event) -> None:
        if self._box_grab:
            dx, dy = event.x - self._box_grab[0], event.y - self._box_grab[1]
            self.canvas.move("features", dx, dy)
            self._box_grab = (event.x, event.y)

    def _box_release(self, event) -> None:
        if self._box_grab:
            self._box_grab = None
            box = self.canvas.bbox("features")
            if box:
                self.box_pos = (round(box[0]), round(box[1]))
                mapping.update_config({"updater": list(self.box_pos)})   # the key of the first build that had a box
            self._box_drawn = None

    def _draw_toast(self) -> None:
        if time.monotonic() >= self._toast_until:
            if self._toast_drawn is not None:
                self.canvas.delete("toast")
                self._toast_drawn = None
                self._place()
            return
        if self.hidden or not self.rect:
            return
        size = self.rect[2:]
        if self._toast_drawn == size:
            return
        c = self.canvas
        c.delete("toast")
        key = self.hotkeys["tracker" if self._toast_text == TRACKER_HIDDEN_TOAST else "nodes"]
        text = c.create_text(self.rect[2] / 2, 32, text=t(self._toast_text, key=key), anchor="n", justify="center",
                             font=self.bold, fill=TEXT, width=max(80, min(420, self.rect[2] - 48)), tags="toast")
        left, top, right, bottom = c.bbox(text)
        box = c.create_rectangle(left - 14, top - 9, right + 14, bottom + 9, fill=PANEL_BG, outline=OK, tags="toast")
        c.tag_lower(box, text)
        c.tag_raise("toast")
        self._toast_drawn = size

    # ------------------------------------------------------------------ what to show

    def _think(self) -> None:
        try:
            if self.demo:
                self.arrows = list(self.model.demo_arrows)
            else:
                map_id, _cell, actors = self.model.position()
                self._alert_archmonsters(map_id, actors)
                guide = self.model.guide() or {}
                current = (guide.get("guide") or {}).get("current")
                self.arrows = guide_mod.arrows(current, map_id, actors, self._plan)
            self._read_nodes()
            self._check_cover()
            self._follow_language()
            self._draw_panel()
            self._draw_tip()
            self._draw_box()
            self._draw_perceptors()
            self._draw_macros()
            self._draw_switch_prompt()
        except Exception as e:   # noqa: BLE001
            self._once("think", e)
        self.root.after(100, self._think)


    def _follow_language(self) -> None:
        """The language changed (Settings, or the linked account's): every box is drawn again in it. The guide's own text follows when the
        site answers in the new language (the model asks at once). An open macro window keeps its language until it is opened again."""
        if i18n.current() == self._lang:
            return
        self._lang = i18n.current()
        self._toast_drawn = self._perc_toast_drawn = self._perc_drawn = self._mac_drawn = self._box_drawn = None
        self._prompt_drawn = None
        self._draw_panel(force=True)

    def _alert_archmonsters(self, map_id, actors) -> None:
        """Play the Archmonster chime (sound.py) once when an Archmonster appears on the current map."""
        present = {(map_id, actor.id) for actor in actors
                   if actor.kind == 5 and actor.monster_id in self._archmonster_ids}
        if present - self._archmonsters:
            from kamakit.helper.overlay.sound import play_archmonster_alert
            play_archmonster_alert()
        self._archmonsters = present

    @staticmethod
    def _load_archmonster_ids() -> set[int]:
        path = Path(__file__).resolve().parents[2] / "pathing" / "packed" / "archmonsters.json.z"
        try:
            return set(json.loads(zlib.decompress(path.read_bytes())))
        except (OSError, ValueError, zlib.error):
            return set()

    def _once(self, where: str, error: Exception) -> None:
        if where not in self._errors:
            self._errors.add(where)
            self.log(f"helper: overlay {where}: {type(error).__name__}: {error}")



    # ------------------------------------------------------------------ arrows

    def _frame(self) -> None:
        try:
            self._draw_nodes()
            self._draw_arrows()
            self._draw_toast()
        except Exception as e:   # noqa: BLE001
            self._once("draw", e)
        self.root.after(33, self._frame)

    def _draw_arrows(self) -> None:
        c = self.canvas
        c.delete("arrow")
        c.delete("cal")
        if self.hidden or not self.tracker_visible or not self.show_arrows or not self.view or not self.rect:
            if self.layer:
                self.layer.hide()
            return
        k = max(0.8, min(1.6, self.rect[3] / 1080))   # arrows grow with the window
        phase = (time.monotonic() % HOP_SECONDS) / HOP_SECONDS
        hop = 4 * phase * (1 - phase) * HOP * k        # up and back down along a parabola: a slow, soft bounce
        placed = []
        for a in self.arrows:
            x, y = self.view.to_px(a.cell)
            if a.kind != "edge":      # over the target: its top, a gap, and the hop
                placed.append((x, y - self.tip_height[a.kind] * self.view.scale - GAP * k - hop, ARROW_FILL[a.kind], a.heading))
            else:                     # a map transition: on the exit cell, pointing out of the map, hopping the way it points
                dx, dy = arrowshape.UNIT[a.heading]
                shift = hop - GAP * k
                placed.append((x + dx * shift, y + dy * shift, ARROW_FILL[a.kind], a.heading))
        if self.layer:
            self.layer.show([(self.rect[0] + x, self.rect[1] + y, k, fill, heading) for x, y, fill, heading in placed])
        else:
            for x, y, fill, heading in placed:
                self._arrow(x, y, k, fill, heading)
        if self.cal:
            self._draw_calibration()


    def _arrow(self, tip_x: float, tip_y: float, k: float, fill: str, heading: str = "down") -> None:
        """The arrow with tkinter (no anti-aliasing): rounded, tip at the given point, with a black outline."""
        self.canvas.create_polygon([(tip_x + x, tip_y + y) for x, y in arrowshape.shape(k, heading)], fill=fill, outline="#000000",
                                   width=max(2, round(arrowshape.STROKE * k)), joinstyle="round", tags="arrow")

    # ------------------------------------------------------------------ calibration

    def _calibrate(self) -> None:
        if self.cal:
            return
        _map, cell, actors = self.model.position() if not self.demo else (1, 300, self.model.demo_actors)
        targets = [(t("your character"), cell)] if cell is not None else []
        seen_cells = {cell}
        for a in actors:
            if a.kind == guide_mod.ACTOR_NPC and a.cell is not None and a.cell not in seen_cells:
                targets.append((a.name or t("an NPC"), a.cell))
                seen_cells.add(a.cell)
        if not targets or not self.rect:
            self.log("helper: nothing to calibrate against yet (no character position seen).")
            return
        self.cal = {"targets": targets[:3], "i": 0, "points": [], "before": self.view}
        self.cap = cap = tk.Toplevel(self.root)   # almost invisible, catches the clicks the see-through window lets through
        cap.overrideredirect(True)
        cap.configure(bg="black")
        cap.attributes("-topmost", True)
        cap.attributes("-alpha", 0.01)
        cap.geometry("%dx%d+%d+%d" % (self.rect[2], self.rect[3], self.rect[0], self.rect[1]))
        cap.bind("<Button-1>", self._cal_click)
        cap.bind("<Button-3>", lambda e: self._cal_end(save=True))
        cap.bind("<Button-2>", lambda e: self._cal_end(save=False))
        cap.update_idletasks()
        winapi.make_unobtrusive(winapi.toplevel_of(cap.winfo_id()))
        self.root.attributes("-topmost", True)   # our drawing stays above the click layer

    def _cal_click(self, event) -> None:
        cal = self.cal
        if not cal:
            return
        _label, cell = cal["targets"][cal["i"]]
        cal["points"].append((cell, (event.x_root - self.rect[0], event.y_root - self.rect[1])))
        self.view = mapping.fit(cal["points"], self.base_view)
        cal["i"] += 1
        if cal["i"] >= len(cal["targets"]):
            self._cal_end(save=True)

    def _cal_end(self, save: bool) -> None:
        cal, self.cal = self.cal, None
        if self.cap:
            self.cap.destroy()
            self.cap = None
        if not cal:
            return
        if save and cal["points"]:
            mapping.save(self.rect[2], self.rect[3], self.view)
            self.base_view = self.view
            self.log(f"helper: calibration saved for {self.rect[2]}x{self.rect[3]} ({len(cal['points'])} point(s)).")
        else:
            self.view = cal["before"]

    def _draw_calibration(self) -> None:
        cal, c = self.cal, self.canvas
        if cal["i"] < len(cal["targets"]):
            label, cell = cal["targets"][cal["i"]]
            x, y = self.view.to_px(cell)
            r = 16 + 5 * math.sin(time.monotonic() * 6)
            c.create_oval(x - r, y - r, x + r, y + r, outline="#000000", width=6, tags="cal")
            c.create_oval(x - r, y - r, x + r, y + r, outline="#ff4d6d", width=3, tags="cal")
            text = t("Calibrating {n}/{total}: click the feet of {target}", n=cal["i"] + 1, total=len(cal["targets"]), target=label)
        else:
            text = t("Calibrating")
        text += "\n" + t("Left click: place   ·   Right click: save and finish   ·   Middle click: cancel")
        cx = self.rect[2] / 2
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            c.create_text(cx + dx, 40 + dy, text=text, font=self.big, fill="#000000", justify="center", tags="cal")
        c.create_text(cx, 40, text=text, font=self.big, fill="#ffffff", justify="center", tags="cal")
