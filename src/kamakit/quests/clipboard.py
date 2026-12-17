"""Copy a travel command or an item's name to the clipboard of the computer the dashboard runs on.

A web page cannot do this while the player is in the game: browsers only allow clipboard writes from the focused window. The
dashboard runs on the same computer as the game, so it does it itself. Only `/travel x,y`, names from the game data and the player's own
macros (one printable line) are ever copied.
"""

import re
import shutil
import subprocess
import sys
import time

TRAVEL = re.compile(r"/travel -?\d+,-?\d+")   # the chat command the guide hands out (since build 3.8.2.5 the game takes the Zaaps on the way itself)


def _tool(data: bytes) -> bool:
    if sys.platform == "win32":
        tool = ["clip"]
    elif sys.platform == "darwin":
        tool = ["pbcopy"]
    else:
        tool = next(([t, *args] for t, args in (("wl-copy", ()), ("xclip", ("-selection", "clipboard")), ("xsel", ("--clipboard", "--input"))) if shutil.which(t)), None)
        if tool is None:
            return False
    try:
        # a program without a console that starts one (clip.exe) makes a window flash on screen: ask for none
        return subprocess.run(tool, input=data, timeout=5, capture_output=True, creationflags=0x08000000 if sys.platform == "win32" else 0).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _windows_text(text: str) -> bool:
    """Through the Windows API: `clip` garbles accents and keeps a byte-order mark, which would break a search in the game."""
    import ctypes
    from ctypes import wintypes

    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel32.GlobalAlloc.argtypes, kernel32.GlobalAlloc.restype = (wintypes.UINT, ctypes.c_size_t), wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = (wintypes.HGLOBAL,), ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
    user32.OpenClipboard.argtypes = (wintypes.HWND,)
    user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = (wintypes.UINT, wintypes.HANDLE), wintypes.HANDLE
    data = text.encode("utf-16-le") + b"\0\0"
    for _ in range(10):   # another program may have it open for a moment
        if user32.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return False
    try:
        user32.EmptyClipboard()
        memory = kernel32.GlobalAlloc(0x0002, len(data))   # GMEM_MOVEABLE
        target = kernel32.GlobalLock(memory) if memory else None
        if not target:
            return False
        ctypes.memmove(target, data, len(data))
        kernel32.GlobalUnlock(memory)
        if not user32.SetClipboardData(13, memory):   # CF_UNICODETEXT; on success the clipboard owns the memory
            kernel32.GlobalFree(memory)
            return False
        return True
    finally:
        user32.CloseClipboard()


def copy_command(command: str) -> bool:
    """True if `command` (`/travel x,y`) is now on the clipboard."""
    if not TRAVEL.fullmatch(command):
        return False
    return _windows_text(command) if sys.platform == "win32" else _tool(command.encode("ascii"))   # no child process on Windows: nothing can flash


def copy_text(text: str, limit: int = 500) -> bool:
    """True if `text` (one printable line, at most `limit` characters: a macro's chat command) is now on the clipboard."""
    if not text or len(text) > limit or not text.isprintable():
        return False
    return _windows_text(text) if sys.platform == "win32" else _tool(text.encode("utf-8"))


def copy_item_name(name: str) -> bool:
    """True if `name`, an item's name from the game data, is now on the clipboard."""
    return copy_text(name, 200)
