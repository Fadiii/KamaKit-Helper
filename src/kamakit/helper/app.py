"""The packaged Helper's face: no console, no main window, one icon in the notification area. This ties that icon to what the program is
doing (sender, pipeline) and to the few things a user can ask of it. The menu itself is built by menu.py; the icon is drawn by tray.py."""

import ctypes
import os
import subprocess
import sys
import threading
import time
import webbrowser
from ctypes import wintypes

from kamakit import __version__
from kamakit.helper import autostart, config, i18n, login, menu, tray
from kamakit.helper.i18n import t

MUTEX = "Local\\KamaKitHelper"
ERROR_ALREADY_EXISTS = 183
ACCOUNT_EVERY = 30   # ten-second ticks between two reads of the account (its language): 5 minutes


def message_box(text: str, title: str = "KamaKit Helper", error: bool = False) -> None:   # the product name is not translated
    """A window for the rare thing a user must read when there is no console: the program could not start, or is already running."""
    if tray.available:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 if error else 0x40)
    else:
        print(f"{title}: {text}", file=sys.stderr)


def already_running() -> bool:
    if not tray.available:
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)   # the error code is only reliable read through ctypes
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    already_running.handle = kernel32.CreateMutexW(None, False, MUTEX)   # held for the life of the process
    return ctypes.get_last_error() == ERROR_ALREADY_EXISTS


def release_lock() -> None:
    """Let a new copy of the Helper start before this one has quit (linking a different account restarts it)."""
    handle = getattr(already_running, "handle", None)
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
        already_running.handle = None


class HelperApp:
    startup = True

    def __init__(self, base: str, token: str | None, log=print, startup: bool = True):
        """`startup`: whether this build may be the one Windows starts at logon (extensions.startup_offered)."""
        self.startup = startup
        self.on_quit: list = []   # called once when the program ends, however it is asked to (quit, Windows closing): `quit` ends the process at once, so atexit and `finally` never run
        self._quit_lock = threading.Lock()
        self.base, self.token, self.log = base.rstrip("/"), token, log
        self.sender = self.pipeline = None
        self.account: str | None = None
        self.linking = False
        self.started = time.time()
        self.on_settings = None   # set when the overlay runs: it opens the Settings window on its own thread (window.OverlayWindow.open_settings)
        self.tray = tray.Tray(self._items, self._tip, self._action, on_open=lambda: self._open("/market"), log=log, on_end=self.clean_up)
        i18n.listeners.append(self.tray.refresh)   # the tooltip in the new language at once (the menu is built at each right click)

    # ------------------------------------------------------------------ life

    def start(self) -> bool:
        ok = self.tray.start()
        threading.Thread(target=self._keep_fresh, daemon=True).start()
        if self.startup and getattr(sys, "frozen", False):   # a newer download replaces the copy Windows starts at logon (autostart.py)
            threading.Thread(target=autostart.refresh, args=(sys.executable,), daemon=True).start()
        return ok

    def attach(self, sender, pipeline) -> None:
        """Once the program is watching the game: the icon starts reporting what they do."""
        self.sender, self.pipeline = sender, pipeline
        if self.token:
            threading.Thread(target=self._learn_account, daemon=True).start()

    def balloon(self, title: str, text: str) -> None:
        self.tray.balloon(title, text)

    def clean_up(self) -> None:
        """What must not outlive the program (`on_quit`), once; one that fails does not keep the others from running."""
        with self._quit_lock:
            hooks, self.on_quit = self.on_quit, []
            for hook in hooks:
                try:
                    hook()
                except Exception as e:   # noqa: BLE001
                    self.log(f"helper: while quitting: {e}")

    def quit(self) -> None:
        self.log("helper: quitting")
        try:
            self.clean_up()
            if self.sender:
                self.sender.flush(2.0)
        finally:
            self.tray.stop()
            os._exit(0)

    def _learn_account(self) -> None:
        """Who the token belongs to, and the language that account uses on the site (the Helper's language when it is on Automatic)."""
        found = login.me(self.base, self.token)
        if found is not None:
            self.account = found.get("email") if isinstance(found.get("email"), str) else None
            i18n.set_account(found.get("lang"))
        self.tray.refresh()

    def _keep_fresh(self) -> None:
        ticks = 0
        while True:
            time.sleep(10)
            ticks += 1
            if self.token and ticks % ACCOUNT_EVERY == 0:   # the account's language may have changed on the site
                self._learn_account()
            self.tray.refresh()

    # ------------------------------------------------------------------ what the icon says

    def state(self) -> dict:
        status = self.pipeline.status() if self.pipeline else {}
        sender = self.sender
        return {"version": __version__, "account": self.account, "account_linked": bool(self.token), "linking": self.linking,
                "site_ok": sender.site_ok if sender else None, "character": status.get("name") if status.get("character") else None,
                "game_seen": bool(status.get("character") or status.get("quests") or status.get("map_id") is not None),
                "game_unreadable": bool(status.get("unreadable")), "game_hidden": bool(status.get("hidden")),
                "last_sent": (time.time() - sender.last_ok) if sender and sender.last_ok else None,
                "startup": None if not self.startup else autostart.enabled() if getattr(sys, "frozen", False) else False}   # None: not offered

    def _items(self):
        return menu.menu(self.state())

    def _tip(self) -> str:
        return menu.tooltip({**self.state(), "startup": False})

    # ------------------------------------------------------------------ what a click does

    def _open(self, path: str) -> None:
        webbrowser.open(self.base + path)

    def _action(self, name: str) -> None:
        try:
            if name == "open_site":
                self._open("/market")
            elif name == "open_quests":
                self._open("/quests")
            elif name == "open_helper":
                self._open("/helper")
            elif name == "open_settings":
                self.open_settings()
            elif name == "open_log":
                if config.log_path().exists():
                    os.startfile(str(config.log_path()))   # noqa: S606 - the user's own log, in their own folder
            elif name == "toggle_startup":
                self._toggle_startup()
            elif name == "relink":
                self._relink()
            elif name == "quit":
                self.quit()
        except Exception as e:   # noqa: BLE001 - a menu choice never takes the Helper down
            self.log(f"helper: {name}: {e}")

    def open_settings(self) -> None:
        """The Settings window: the menu's details and the keyboard shortcuts (helper/settings.py)."""
        startup = self.set_startup if self.startup and getattr(sys, "frozen", False) else None
        if self.on_settings is not None:
            self.on_settings(self.state, startup)
        else:
            from kamakit.helper import settings
            settings.open_standalone(self.state, startup, log=self.log)

    def set_startup(self, want: bool) -> None:
        if not autostart.set_enabled(want, sys.executable):
            self.balloon("KamaKit Helper", t("Windows would not change that."))

    def _toggle_startup(self) -> None:
        if not getattr(sys, "frozen", False):
            self.balloon("KamaKit Helper", t("Starting with Windows is for the downloaded program."))
            return
        want = not autostart.enabled()
        ok = autostart.set_enabled(want, sys.executable)
        self.balloon("KamaKit Helper", (t("It will start when you log in to Windows.") if want else t("It will no longer start with Windows.")) if ok else t("Windows would not change that."))

    def _relink(self) -> None:
        if not getattr(sys, "frozen", False):
            self.balloon("KamaKit Helper", t("Run it with --login to link another account."))
            return
        config.forget()
        self.balloon("KamaKit Helper", t("Restarting to link a different account…"))
        release_lock()   # else the new process may find this one still running and quit
        # a fresh one-file program, not this one's child: else it reuses this process's unpacked folder, which goes when this one quits,
        # and the new one crashes at its next import (base_library.zip missing, a player's log, 2026-12-25)
        subprocess.Popen([sys.executable], close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        time.sleep(1.0)
        self.quit()
