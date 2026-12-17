"""A small piece of the screen as the game draws it, for helper/occlusion.py (is a resource node covered by a menu?).

BitBlt from the screen, without CAPTUREBLT. With today's composited desktop that may still include the Helper's own layered windows
(its overlay, glows and labels), so occlusion.py only reads points the Helper never draws on. Only reads pixels; Windows only
(`available`).
"""

import ctypes
import sys
from ctypes import wintypes

available = sys.platform == "win32"
SRCCOPY = 0x00CC0020   # without CAPTUREBLT (0x40000000): layered windows are not copied
MAX_SIDE = 1200

if available:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    HANDLE = ctypes.c_void_p

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    user32.GetDC.argtypes = [HANDLE]
    user32.GetDC.restype = HANDLE
    user32.ReleaseDC.argtypes = [HANDLE, HANDLE]
    gdi32.CreateCompatibleDC.argtypes = [HANDLE]
    gdi32.CreateCompatibleDC.restype = HANDLE
    gdi32.CreateDIBSection.argtypes = [HANDLE, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = HANDLE
    gdi32.SelectObject.argtypes = [HANDLE, HANDLE]
    gdi32.SelectObject.restype = HANDLE
    gdi32.DeleteObject.argtypes = [HANDLE]
    gdi32.DeleteDC.argtypes = [HANDLE]
    gdi32.BitBlt.argtypes = [HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HANDLE, ctypes.c_int, ctypes.c_int, wintypes.DWORD]


class Grabber:
    """`grab(x, y, w, h)` -> (BGRX bytes, width, height) of that piece of the screen, or None."""

    def __init__(self):
        self._screen = user32.GetDC(None)
        self._memory = gdi32.CreateCompatibleDC(self._screen)

    def grab(self, x: float, y: float, w: float, h: float):
        """(BGRX bytes, width, height) of that piece of the screen, or None."""
        x, y, w, h = round(x), round(y), min(MAX_SIDE, max(1, round(w))), min(MAX_SIDE, max(1, round(h)))
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        bitmap = gdi32.CreateDIBSection(self._memory, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        if not bitmap:
            return None
        try:
            old = gdi32.SelectObject(self._memory, bitmap)
            ok = gdi32.BitBlt(self._memory, 0, 0, w, h, self._screen, x, y, SRCCOPY)
            gdi32.SelectObject(self._memory, old)
            if not ok:
                return None
            return ctypes.string_at(bits, w * h * 4), w, h
        finally:
            gdi32.DeleteObject(bitmap)

    def close(self) -> None:
        gdi32.DeleteDC(self._memory)
        user32.ReleaseDC(None, self._screen)
