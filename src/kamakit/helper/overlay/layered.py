"""Anti-aliased arrows: one small layered window per arrow, with per-pixel alpha (Windows, needs Pillow).

tkinter cannot blend: a see-through colour is all-or-nothing, so its edges are jagged. A layered window (UpdateLayeredWindow) takes a
bitmap with an alpha channel, so the arrow's edge fades into whatever the game draws behind it. The arrow is drawn once at 4x size,
shrunk with a good filter, cached, and then only moved each frame (the bounce), which is cheap. The windows are click-through,
topmost and never take focus. They are created on the thread that runs tkinter, whose event loop also serves their messages.
"""

import ctypes
import math
import sys
from ctypes import wintypes

from kamakit.helper.overlay import arrowshape

try:
    from PIL import Image, ImageDraw
except ImportError:   # the Helper then draws the arrows with tkinter (rounded, but not smooth)
    Image = ImageDraw = None

available = sys.platform == "win32" and Image is not None
SUPERSAMPLE = 4
WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x8, 0x80, 0x20, 0x80000, 0x08000000
SW_HIDE, SW_SHOWNA = 0, 8
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 2, 0, 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x1, 0x2, 0x10
HWND_TOPMOST = -1


def render(scale: float, fill: str, heading: str = "down") -> tuple[bytes, int, int, int, int]:
    """(premultiplied BGRA bytes, width, height, tip x, tip y): the arrow with its black outline, drawn at 4x and shrunk. The tip is
    the outline's extreme point in the direction the arrow points."""
    poly = arrowshape.shape(scale, heading)
    stroke = arrowshape.STROKE * scale
    pad = stroke / 2 + 2
    min_x, max_x = min(x for x, _ in poly), max(x for x, _ in poly)
    min_y, max_y = min(y for _, y in poly), max(y for _, y in poly)
    width, height = math.ceil(max_x - min_x + 2 * pad), math.ceil(max_y - min_y + 2 * pad)
    dx, dy = pad - min_x, pad - min_y
    points = [((x + dx) * SUPERSAMPLE, (y + dy) * SUPERSAMPLE) for x, y in poly]
    rgb = tuple(int(fill.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    big = Image.new("RGBA", (width * SUPERSAMPLE, height * SUPERSAMPLE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    draw.polygon(points, fill=rgb + (255,))
    draw.line(points + [points[0]], fill=(0, 0, 0, 255), width=max(1, round(stroke * SUPERSAMPLE)), joint="curve")   # the outline, round at the joints
    small = big.resize((width, height), Image.LANCZOS)   # Pillow shrinks RGBA with its alpha taken into account
    r, g, b, a = small.convert("RGBa").split()           # premultiplied, as UpdateLayeredWindow wants
    tip = {"down": (dx, max_y + dy + stroke / 2), "up": (dx, pad - stroke / 2), "right": (max_x + dx + stroke / 2, dy), "left": (pad - stroke / 2, dy)}[heading]
    return Image.merge("RGBA", (b, g, r, a)).tobytes(), width, height, round(tip[0]), round(tip[1])


if available:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    HANDLE = ctypes.c_void_p
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, HANDLE, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                    ("hInstance", HANDLE), ("hIcon", HANDLE), ("hCursor", HANDLE), ("hbrBackground", HANDLE),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    user32.DefWindowProcW.argtypes = [HANDLE, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, HANDLE, HANDLE, HANDLE, HANDLE]
    user32.CreateWindowExW.restype = HANDLE
    user32.ShowWindow.argtypes = [HANDLE, ctypes.c_int]
    user32.DestroyWindow.argtypes = [HANDLE]
    user32.GetDC.argtypes = [HANDLE]
    user32.GetDC.restype = HANDLE
    user32.ReleaseDC.argtypes = [HANDLE, HANDLE]
    user32.SetWindowPos.argtypes = [HANDLE, HANDLE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.UpdateLayeredWindow.argtypes = [HANDLE, HANDLE, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE), HANDLE,
                                           ctypes.POINTER(wintypes.POINT), wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    gdi32.CreateCompatibleDC.argtypes = [HANDLE]
    gdi32.CreateCompatibleDC.restype = HANDLE
    gdi32.CreateDIBSection.argtypes = [HANDLE, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = HANDLE
    gdi32.SelectObject.argtypes = [HANDLE, HANDLE]
    gdi32.SelectObject.restype = HANDLE
    gdi32.DeleteObject.argtypes = [HANDLE]
    gdi32.DeleteDC.argtypes = [HANDLE]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = HANDLE

CLASS_NAME = "KamaKitArrow"
MAX_ARROWS = 4


class ArrowLayer:
    """`show([(tip x, tip y, scale, colour, heading)])` puts an arrow's tip at each screen point; `hide()` removes them all."""

    def __init__(self):
        self._proc = WNDPROC(lambda hwnd, msg, w, l: user32.DefWindowProcW(hwnd, msg, w, l))   # kept alive: Windows calls it
        cls = WNDCLASSW(0, self._proc, 0, 0, kernel32.GetModuleHandleW(None), None, None, None, None, CLASS_NAME)
        user32.RegisterClassW(ctypes.byref(cls))   # fails harmlessly if an earlier layer of this process registered it already
        self._screen = user32.GetDC(None)
        self._memory = gdi32.CreateCompatibleDC(self._screen)
        self._windows: list[int] = []
        self._shown: list[bool] = []
        self._sprites: dict[tuple, tuple] = {}

    def _sprite(self, scale: float, fill: str, heading: str = "down"):
        key = (round(scale, 2), fill, heading)
        if key not in self._sprites:
            data, w, h, tx, ty = render(scale, fill, heading)
            header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, len(data), 0, 0, 0, 0)   # top-down 32-bit
            bits = ctypes.c_void_p()
            bitmap = gdi32.CreateDIBSection(self._memory, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
            ctypes.memmove(bits, data, len(data))
            self._sprites[key] = (bitmap, w, h, tx, ty)
        return self._sprites[key]

    def _window(self, index: int) -> int:
        while len(self._windows) <= index:
            style = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE
            self._windows.append(user32.CreateWindowExW(style, CLASS_NAME, "KamaKit arrow", WS_POPUP, 0, 0, 1, 1, None, None,
                                                        kernel32.GetModuleHandleW(None), None))
            self._shown.append(False)
        return self._windows[index]

    def show(self, arrows: list[tuple]) -> None:   # (tip x, tip y, scale, colour[, heading])
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        for i, (x, y, scale, fill, *heading) in enumerate(arrows[:MAX_ARROWS]):
            hwnd = self._window(i)
            bitmap, w, h, tx, ty = self._sprite(scale, fill, *heading)
            old = gdi32.SelectObject(self._memory, bitmap)
            position, size, origin = wintypes.POINT(round(x) - tx, round(y) - ty), wintypes.SIZE(w, h), wintypes.POINT(0, 0)
            user32.UpdateLayeredWindow(hwnd, self._screen, ctypes.byref(position), ctypes.byref(size), self._memory, ctypes.byref(origin), 0,
                                       ctypes.byref(blend), ULW_ALPHA)
            gdi32.SelectObject(self._memory, old)
            if not self._shown[i]:
                user32.ShowWindow(hwnd, SW_SHOWNA)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                self._shown[i] = True
        self.hide(keep=len(arrows[:MAX_ARROWS]))

    def hide(self, keep: int = 0) -> None:
        for i in range(keep, len(self._windows)):
            if self._shown[i]:
                user32.ShowWindow(self._windows[i], SW_HIDE)
                self._shown[i] = False

    def close(self) -> None:
        for hwnd in self._windows:
            user32.DestroyWindow(hwnd)
        for bitmap, *_ in self._sprites.values():
            gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(self._memory)
        user32.ReleaseDC(None, self._screen)
        self._windows, self._shown, self._sprites = [], [], {}


GLOW_CLASS = "KamaKitGlow"
MAX_GLOWS = 120   # windows: a glow and a label per node


class GlowLayer:
    """The resource highlight's glows (helper/nodeglow.py): one layered window per node, under the overlay's own window (its panel and
    labels stay on top). `show([(left, top, key, make)])`: `make()` gives (premultiplied BGRA bytes, width, height), called only for a
    key not seen before; a picture is drawn once and then only placed. Nothing runs between two changes: no CPU while the map stays."""

    def __init__(self, above: int):
        self.above = above   # the overlay's window: the glows go right below it
        self._proc = WNDPROC(lambda hwnd, msg, w, l: user32.DefWindowProcW(hwnd, msg, w, l))
        cls = WNDCLASSW(0, self._proc, 0, 0, kernel32.GetModuleHandleW(None), None, None, None, None, GLOW_CLASS)
        user32.RegisterClassW(ctypes.byref(cls))
        self._screen = user32.GetDC(None)
        self._memory = gdi32.CreateCompatibleDC(self._screen)
        self._windows: list[int] = []
        self._shown: list[bool] = []
        self._bitmaps: dict = {}
        self._placed: list = []

    def _bitmap(self, key, make):
        if key not in self._bitmaps:
            if len(self._bitmaps) > 4 * MAX_GLOWS:   # another zoom or many maps: start again
                for bitmap, *_ in self._bitmaps.values():
                    gdi32.DeleteObject(bitmap)
                self._bitmaps = {}
            data, w, h = make()
            header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, len(data), 0, 0, 0, 0)
            bits = ctypes.c_void_p()
            bitmap = gdi32.CreateDIBSection(self._memory, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
            ctypes.memmove(bits, data, len(data))
            self._bitmaps[key] = (bitmap, w, h)
        return self._bitmaps[key]

    def _window(self, index: int) -> int:
        while len(self._windows) <= index:
            style = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE
            self._windows.append(user32.CreateWindowExW(style, GLOW_CLASS, "KamaKit glow", WS_POPUP, 0, 0, 1, 1, None, None,
                                                        kernel32.GetModuleHandleW(None), None))
            self._shown.append(False)
        return self._windows[index]

    def show(self, glows: list[tuple]) -> None:
        glows = glows[:MAX_GLOWS]
        placed = [(round(x), round(y), key) for x, y, key, _ in glows]
        if placed == self._placed and all(self._shown[:len(placed)]):
            return
        self._placed = placed
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        for i, (x, y, key, make) in enumerate(glows):
            hwnd = self._window(i)
            bitmap, w, h = self._bitmap(key, make)
            old = gdi32.SelectObject(self._memory, bitmap)
            position, size, origin = wintypes.POINT(round(x), round(y)), wintypes.SIZE(w, h), wintypes.POINT(0, 0)
            user32.UpdateLayeredWindow(hwnd, self._screen, ctypes.byref(position), ctypes.byref(size), self._memory, ctypes.byref(origin), 0,
                                       ctypes.byref(blend), ULW_ALPHA)
            gdi32.SelectObject(self._memory, old)
            if not self._shown[i]:
                user32.ShowWindow(hwnd, SW_SHOWNA)
                self._shown[i] = True
            user32.SetWindowPos(hwnd, self.above, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)   # under the panel and labels
        self.hide(keep=len(glows))

    def hide(self, keep: int = 0) -> None:
        if keep == 0:
            self._placed = []
        for i in range(keep, len(self._windows)):
            if self._shown[i]:
                user32.ShowWindow(self._windows[i], SW_HIDE)
                self._shown[i] = False

    def close(self) -> None:
        for hwnd in self._windows:
            user32.DestroyWindow(hwnd)
        for bitmap, *_ in self._bitmaps.values():
            gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(self._memory)
        user32.ReleaseDC(None, self._screen)
        self._windows, self._shown, self._bitmaps, self._placed = [], [], {}, []
