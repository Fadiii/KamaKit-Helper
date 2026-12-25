"""The Helper's only window: an icon in the Windows notification area (next to the clock), with a tooltip, balloon messages and a right-click
menu. No console and no main window: the program lives here. Plain ctypes, nothing to install. Windows only; `available` is False elsewhere.

The icon runs its own message loop on its own thread. A menu choice is handled on yet another thread, so a slow action (opening the
browser, linking an account) never freezes the menu."""

import ctypes
import sys
import threading
from ctypes import wintypes
from pathlib import Path

available = sys.platform == "win32"
ICON_FILE = Path(__file__).parent / "helper.ico"

WM_DESTROY, WM_COMMAND, WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_CONTEXTMENU, WM_NULL, WM_APP = 0x2, 0x111, 0x203, 0x205, 0x7B, 0x0, 0x8000
WM_ENDSESSION = 0x16
CALLBACK = WM_APP + 1
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
NIIF_INFO = 0x1
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x800
TPM_RETURNCMD, TPM_NONOTIFY, TPM_RIGHTBUTTON = 0x100, 0x80, 0x2
IMAGE_ICON, LR_LOADFROMFILE, LR_DEFAULTSIZE = 1, 0x10, 0x40
HWND_ICON_ID = 1

if available:
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                    ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                    ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                    ("uTimeout", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE


class Tray:
    """`items()` returns the current menu (menu.Item list), `tip()` the tooltip, `on_action(name)` runs a chosen action, `on_open()` a double-click."""

    def __init__(self, items, tip, on_action, on_open=None, log=print, on_end=None):
        self.items, self.tip, self.on_action, self.on_open, self.log = items, tip, on_action, on_open, log
        self.on_end = on_end   # called when Windows closes the session (shut down, sign out): the process ends right after
        self.hwnd = None
        self._icon = None
        self._ready = threading.Event()
        self._proc = None   # kept referenced: ctypes would free the callback

    def start(self, timeout: float = 5.0) -> bool:
        if not available:
            return False
        threading.Thread(target=self._run, daemon=True).start()
        return self._ready.wait(timeout) and self.hwnd is not None

    def stop(self) -> None:
        if available and self.hwnd:
            self._notify(NIM_DELETE)
            user32.PostMessageW(self.hwnd, WM_DESTROY, 0, 0)

    def refresh(self) -> None:
        """Say the tooltip again (the status changed)."""
        if available and self.hwnd:
            self._notify(NIM_MODIFY, NIF_TIP)

    def balloon(self, title: str, text: str) -> None:
        """A short message from the icon, which Windows shows as a notification for a few seconds."""
        if available and self.hwnd:
            self._notify(NIM_MODIFY, NIF_INFO, title=title, text=text)

    # ------------------------------------------------------------------ the window and its loop

    def _data(self, flags: int, title: str = "", text: str = "") -> "NOTIFYICONDATAW":
        d = NOTIFYICONDATAW()
        d.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        d.hWnd, d.uID, d.uFlags, d.uCallbackMessage, d.hIcon = self.hwnd, HWND_ICON_ID, flags, CALLBACK, self._icon
        d.szTip = (self.tip() or "KamaKit Helper")[:127]
        d.szInfo, d.szInfoTitle, d.dwInfoFlags = text[:255], title[:63], NIIF_INFO
        return d

    def _notify(self, message: int, flags: int = NIF_MESSAGE | NIF_ICON | NIF_TIP, title: str = "", text: str = "") -> bool:
        try:
            return bool(shell32.Shell_NotifyIconW(message, ctypes.byref(self._data(flags, title, text))))
        except Exception as e:   # noqa: BLE001 - an icon problem never stops the Helper
            self.log(f"helper: notification icon: {e}")
            return False

    def _run(self) -> None:
        try:
            self._create()
        except Exception as e:   # noqa: BLE001
            self.log(f"helper: could not create the notification icon: {e}")
            self._ready.set()
            return
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _create(self) -> None:
        instance = kernel32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)
        cls = WNDCLASSW()
        cls.lpfnWndProc, cls.hInstance, cls.lpszClassName = self._proc, instance, "KamaKitHelperTray"
        if not user32.RegisterClassW(ctypes.byref(cls)):
            raise OSError(f"RegisterClassW failed ({ctypes.get_last_error()})")
        self.hwnd = user32.CreateWindowExW(0, "KamaKitHelperTray", "KamaKit Helper", 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            raise OSError(f"CreateWindowExW failed ({ctypes.get_last_error()})")
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")   # Explorer restarted: the icon must be added again
        small = user32.GetSystemMetrics(49) or 16   # SM_CXSMICON: the size the notification area draws
        self._icon = user32.LoadImageW(None, str(ICON_FILE), IMAGE_ICON, small, small, LR_LOADFROMFILE) if ICON_FILE.exists() else None
        if not self._notify(NIM_ADD):
            raise OSError("Shell_NotifyIcon refused the icon")

    def _wndproc(self, hwnd, message, wparam, lparam):
        try:
            if message == CALLBACK:
                event = lparam & 0xFFFF
                if event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_menu(hwnd)
                elif event == WM_LBUTTONDBLCLK and self.on_open:
                    threading.Thread(target=self.on_open, daemon=True).start()
                return 0
            if message == getattr(self, "_taskbar_created", -1):
                self._notify(NIM_ADD)
                return 0
            if message == WM_ENDSESSION and wparam and self.on_end:
                self.on_end()   # here, not in a thread: Windows ends the process once this returns
                return 0
            if message == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception as e:   # noqa: BLE001 - never let an exception unwind through Windows' callback
            self.log(f"helper: notification icon: {e}")
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _show_menu(self, hwnd) -> None:
        items = self.items()
        menu = user32.CreatePopupMenu()
        for number, item in enumerate(items, start=1):
            if item.separator:
                user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            else:
                flags = MF_STRING | (0 if item.enabled and item.action else MF_GRAYED) | (MF_CHECKED if item.checked else 0)
                user32.AppendMenuW(menu, flags, number, item.label)
        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(hwnd)   # without this the menu would not close when the user clicks elsewhere
        chosen = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON, point.x, point.y, 0, hwnd, None)
        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        if chosen and 0 < chosen <= len(items) and items[chosen - 1].action:
            threading.Thread(target=self.on_action, args=(items[chosen - 1].action,), daemon=True).start()
