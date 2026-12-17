"""The Helper's Settings window, opened from the tray icon's menu (right click > Settings): what the menu says about the link, the site and
the game, the language (helper/i18n.py: Automatic, English, Français), and the keyboard shortcuts of the windows over the game, which the
player can change. Both take effect at once and are kept (the overlay's config file).

Built on the overlay's tkinter root (tkinter belongs to one thread: the overlay hands it the work, window.OverlayWindow.open_settings), or
on a root of its own when the Helper runs without the overlay.
"""

import threading
import tkinter as tk

from kamakit.helper import hotkeys, i18n, menu
from kamakit.helper.i18n import t

BG, CARD, TEXT, MUTED, ACCENT, BAD, LINE = "#12151c", "#1a1f2b", "#e6e9ef", "#8791a6", "#ffb454", "#ff6b6b", "#2a3142"
REFRESH_MS = 2000


class SettingsWindow:
    def __init__(self, root, state, bindings: dict[str, str], actions: list[str], on_change, on_startup=None):
        """`state()`: what the tray menu shows (app.HelperApp.state); `bindings`: action -> key; `actions`: the ones to list;
        `on_change(bindings)`: new shortcuts to use; `on_startup(on)`: switch starting with Windows (None: not offered)."""
        self.state, self.bindings, self.actions, self.on_change, self.on_startup = state, dict(bindings), actions, on_change, on_startup
        self.recording: str | None = None
        self.win = win = tk.Toplevel(root)
        win.configure(bg=BG, padx=18, pady=14)
        win.resizable(False, False)
        win.attributes("-topmost", True)   # over the game, which is usually in front
        try:
            from kamakit.helper.overlay.window import FONT
        except Exception:   # noqa: BLE001 - the font is a nicety
            FONT = "Segoe UI"
        self.font, self.bold, self.title_font = (FONT, 10), (FONT, 10, "bold"), (FONT, 13, "bold")
        self.body: tk.Frame | None = None
        self.language = tk.StringVar(value=i18n.choice())
        self._build()
        win.bind("<KeyPress>", self._key)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self._refresh()
        self.lift()

    def _build(self) -> None:
        """Everything the window shows, in the Helper's language: built again when the language changes."""
        if self.body is not None:
            self.body.destroy()
        self.lang = i18n.current()
        self.win.title(t("KamaKit Helper settings"))
        self.body = body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)
        tk.Label(body, text="KamaKit Helper", font=self.title_font, bg=BG, fg=TEXT).pack(anchor="w")
        self.version = tk.Label(body, font=self.font, bg=BG, fg=MUTED)
        self.version.pack(anchor="w", pady=(0, 10))

        self._heading(t("Status"))
        status = self._card()
        self.status = tk.Label(status, font=self.font, bg=CARD, fg=TEXT, justify="left", anchor="w", wraplength=380)
        self.status.pack(anchor="w", fill="x")
        self.startup = tk.BooleanVar(value=bool(self.state().get("startup")))
        if self.on_startup is not None:
            tk.Checkbutton(status, text=t("Start with Windows"), variable=self.startup, command=lambda: self.on_startup(self.startup.get()),
                           font=self.font, bg=CARD, fg=TEXT, selectcolor=BG, activebackground=CARD, activeforeground=TEXT,
                           highlightthickness=0, bd=0).pack(anchor="w", pady=(8, 0))

        self._heading(t("Language"))
        language = self._card()
        self.language.set(i18n.choice())
        for value in i18n.CHOICES:
            tk.Radiobutton(language, text=t(i18n.CHOICE_LABELS[value]), value=value, variable=self.language, command=self._language_chosen,
                           font=self.font, bg=CARD, fg=TEXT, selectcolor=BG, activebackground=CARD, activeforeground=TEXT,
                           highlightthickness=0, bd=0).pack(anchor="w")

        self._heading(t("Keyboard shortcuts"))
        keys = self._card()
        tk.Label(keys, text=t("They work while the game is in front. Click a key, then press the new one (Esc cancels)."), font=self.font,
                 bg=CARD, fg=MUTED, wraplength=380, justify="left").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.buttons: dict[str, tk.Button] = {}
        for row, action in enumerate(self.actions, start=1):
            tk.Label(keys, text=hotkeys.label(action), font=self.font, bg=CARD, fg=TEXT, anchor="w").grid(row=row, column=0, sticky="w", pady=3)
            button = tk.Button(keys, width=14, font=self.bold, bg=BG, fg=TEXT, activebackground=LINE, activeforeground=TEXT, relief="flat",
                               bd=0, highlightthickness=1, highlightbackground=LINE, cursor="hand2", command=lambda a=action: self._record(a))
            button.grid(row=row, column=1, sticky="e", padx=(16, 0), pady=3)
            self.buttons[action] = button
        keys.columnconfigure(0, weight=1)
        self.message = tk.Label(keys, font=self.font, bg=CARD, fg=BAD, wraplength=380, justify="left", anchor="w")
        self.message.grid(row=len(self.actions) + 1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        tk.Button(keys, text=t("Reset to defaults"), font=self.font, bg=CARD, fg=MUTED, activebackground=CARD, activeforeground=TEXT,
                  relief="flat", bd=0, cursor="hand2", command=self._reset).grid(row=len(self.actions) + 2, column=0, sticky="w", pady=(4, 0))

        tk.Button(body, text=t("Close"), font=self.bold, width=10, bg=LINE, fg=TEXT, activebackground=ACCENT, relief="flat", bd=0,
                  cursor="hand2", command=self.close).pack(anchor="e", pady=(12, 0))
        self._draw_keys()
        self._show_status()

    def _language_chosen(self) -> None:
        """A language picked: kept, and the window (and everything else the Helper shows) speaks it at once."""
        i18n.set_choice(self.language.get())
        if i18n.current() != self.lang:
            self.recording = None
            self._build()

    # ------------------------------------------------------------------ layout

    def _heading(self, text: str) -> None:
        tk.Label(self.body, text=text.upper(), font=(self.bold[0], 8, "bold"), bg=BG, fg=MUTED).pack(anchor="w", pady=(6, 3))

    def _card(self) -> tk.Frame:
        frame = tk.Frame(self.body, bg=CARD, padx=12, pady=10, highlightthickness=1, highlightbackground=LINE)
        frame.pack(fill="x")
        return frame

    def _draw_keys(self) -> None:
        for action, button in self.buttons.items():
            waiting = action == self.recording
            button.configure(text=t("Press a key…") if waiting else self.bindings[action], fg=ACCENT if waiting else TEXT)

    def _refresh(self) -> None:
        """The status lines, as the tray menu shows them, read again every two seconds while the window is open; the whole window again
        when the language changed meanwhile (the linked account's, on Automatic)."""
        if not self.alive():
            return
        if i18n.current() != self.lang:
            self.recording = None
            self._build()
        else:
            self._show_status()
        self.win.after(REFRESH_MS, self._refresh)

    def _show_status(self) -> None:
        try:
            state = self.state()
            self.version.configure(text=t("Version {version}", version=state.get("version", "")).strip())
            self.status.configure(text="\n".join(menu.status_lines(state)))
        except Exception as e:   # noqa: BLE001 - a status that cannot be read is shown as such
            self.status.configure(text=t("Status unavailable ({error})", error=e))

    # ------------------------------------------------------------------ changing a shortcut

    def _record(self, action: str) -> None:
        self.recording = None if self.recording == action else action
        self.message.configure(text="")
        self._draw_keys()
        self.win.focus_force()

    def _key(self, event) -> str | None:
        if self.recording is None:
            return None
        if event.keysym == "Escape":
            self.recording = None
            self._draw_keys()
            return "break"
        key = hotkeys.from_tk(event.keysym, event.state)
        if key is None:   # a modifier alone: wait for the key it goes with
            return "break"
        self.set_key(self.recording, key)
        return "break"

    def set_key(self, action: str, key: str) -> bool:
        """Give `key` to `action` if it can have it (else say why); True when it changed."""
        why = hotkeys.problem(self.bindings, action, key)
        if why:
            self.message.configure(text=why)
            return False
        self.bindings[action] = hotkeys.name(key)
        self.recording = None
        self.message.configure(text="")
        self._draw_keys()
        self.on_change(dict(self.bindings))
        return True

    def _reset(self) -> None:
        self.bindings = {**self.bindings, **{a: hotkeys.DEFAULTS[a] for a in self.actions}}
        self.recording = None
        self.message.configure(text="")
        self._draw_keys()
        self.on_change(dict(self.bindings))

    # ------------------------------------------------------------------ the window

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def lift(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass


def open_standalone(state, on_startup=None, log=print) -> None:
    """The Settings window when the Helper runs without the overlay: its own tkinter root on its own thread. The shortcuts are listed
    (they are kept for when the overlay runs) but nothing watches them here."""
    from kamakit.helper.overlay import mapping

    def run():
        try:
            root = tk.Tk()
            root.withdraw()
            bindings = hotkeys.load(mapping.load_config())
            window = SettingsWindow(root, state, bindings, list(hotkeys.ACTIONS),
                                    lambda b: mapping.update_config({"hotkeys": b}), on_startup)
            window.win.bind("<Destroy>", lambda e: root.quit() if e.widget is window.win else None, add="+")
            root.mainloop()
            root.destroy()
        except Exception as e:   # noqa: BLE001 - a window that cannot open never takes the Helper down
            log(f"helper: settings: {e}")
    threading.Thread(target=run, daemon=True).start()
