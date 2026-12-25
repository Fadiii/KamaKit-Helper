"""The few Windows calls the overlay needs, through ctypes: find the game's window, where it is, whether it is in front, and make our
own window stay on top without taking focus or showing in the taskbar. Windows only; elsewhere `available` is False."""

import ctypes
import os
import sys
from ctypes import wintypes

available = sys.platform == "win32"
GAME_EXE = "dofus.exe"   # not verified on a running game: if the window is not found, run with --window-title

if available:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

GWL_EXSTYLE, GA_ROOT = -20, 2
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
VK_F12 = 0x7B
VK_F11 = 0x7A
VK_F10 = 0x79


def key_down(key: int) -> bool:
    """Current physical key state, even though the non-activating overlay never gets key events.

    Only the high bit is reliable: https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getasynckeystate
    """
    return available and bool(user32.GetAsyncKeyState(key) & 0x8000)


def load_font(path) -> bool:
    """Make a font file usable by name in this process only (nothing is installed). Call before creating Tk fonts."""
    if not available or not os.path.exists(path):
        return False
    FR_PRIVATE = 0x10
    return bool(ctypes.windll.gdi32.AddFontResourceExW(str(path), FR_PRIVATE, 0))


def enable_dpi_awareness() -> None:
    """Pixels we draw must be the pixels the game window is measured in, or everything lands off by the display scale."""
    if not available:
        return
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        try:
            user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def _exe_of(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return exe_of_process(pid.value)


def exe_of_process(pid: int) -> str:
    """The file name of a running program, in lower case ("" when Windows does not say)."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(520), wintypes.DWORD(520)
        return os.path.basename(buf.value).lower() if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def _title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def find_game_window(title: str | None = None) -> int | None:
    """The game's top-level window: the one owned by dofus.exe, or (`title`) the visible window whose title contains it. A browser
    tab titled "KamaKit" never counts."""
    if not available:
        return None
    found: list[int] = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            name = _title(hwnd)
            if title:
                if title.lower() in name.lower() and "buddy" not in name.lower():
                    found.append(hwnd)
            elif name and _exe_of(hwnd) == GAME_EXE:
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
    return found[0] if found else None


def client_rect(hwnd) -> tuple[int, int, int, int] | None:
    """(x, y, width, height) of the window's drawing area in screen pixels, or None if it is gone or has no size."""
    rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    w, h = rect.right - rect.left, rect.bottom - rect.top
    return (origin.x, origin.y, w, h) if w > 0 and h > 0 else None


def is_minimized(hwnd) -> bool:
    return bool(user32.IsIconic(hwnd))


def in_front(*hwnds) -> bool:
    """Is the foreground window one of these (or inside one)? Used to hide the overlay when the player is in another program."""
    front = user32.GetForegroundWindow()
    return bool(front) and any(front == h or user32.GetAncestor(front, GA_ROOT) == h for h in hwnds if h)


def toplevel_of(widget_id: int) -> int:
    return user32.GetAncestor(widget_id, GA_ROOT) or widget_id


def make_unobtrusive(hwnd) -> None:
    """Always on top, never takes focus (the game keeps the keyboard), no taskbar button."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)


def focus(hwnd) -> None:
    """Give the keyboard back to a window (the game, after the macro configuration window had it)."""
    if available and hwnd:
        try:
            user32.SetForegroundWindow(hwnd)
        except OSError:
            pass
