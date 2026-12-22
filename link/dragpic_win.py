"""The drag picture on Windows: files another computer is dragging, shown
following this computer's pointer as Explorer draws a drag - their icons,
see-through, a count when there are several, and where they are going.

Asked for: "a normal dragging scene ... the source pc shows it but the
destination pc should also show that." The drag itself stays on the
computer it began on (its drop pad, paste_win); this is its picture here.
Letting go copies the files into Nishro Link Files, whatever is under the
pointer, so the tip beside it says so, in Explorer's words.

One window of the layered kind with an alpha for every pixel
(UpdateLayeredWindow). It never takes a click (WS_EX_TRANSPARENT), the
focus (WS_EX_NOACTIVATE) or a taskbar button (WS_EX_TOOLWINDOW). The
pointer sits on the middle of the icon, as on a file picked up, and is
drawn above it by Windows. Shown by the paste helper, which runs as the
person on their desktop - so the icons are the ones their Explorer shows.

Every Win32 call has its argument and return types declared: without that
ctypes passes plain C ints, and a 64-bit handle is cut in half.
"""
from __future__ import annotations

import ctypes
import math
from ctypes import wintypes as W

from . import files

ICON_PX = 64                    # each icon, at 96 dpi
STACK_PX = 7                    # how far each of a stack sits from the one before
MOST = 3                        # icons stacked, at most
BADGE_PX = 11                   # the count's circle, radius
TIP_X, TIP_GAP = 14, 3           # the tip: right of the pointer, below the icons
ICON_ALPHA = 0.8                # how solid the icons are; the tip is solid
BLUE = (0xD7, 0x78, 0x00)       # Windows' blue, 0078D7, as B, G, R
FOLLOW_MS = 15

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOPMOST = 0x00080000, 0x00000020, 0x00000008
WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x00000080, 0x08000000
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 2, 0, 1
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOACTIVATE = 0x0001, 0x0010
HWND_TOPMOST = -1
DI_NORMAL = 3
SHGFI_ICON, SHGFI_SYSICONINDEX, SHGFI_USEFILEATTRIBUTES = 0x100, 0x4000, 0x10
FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_NORMAL = 0x10, 0x80
SHIL_EXTRALARGE, SHIL_JUMBO = 2, 4
JUMBO_PX, EXTRALARGE_PX = 256, 48
ILD_TRANSPARENT = 1
FW_NORMAL, FW_BOLD = 400, 700
ANTIALIASED_QUALITY, CLEARTYPE_QUALITY = 4, 5
TRANSPARENT = 1


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG),
                ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", W.DWORD * 3)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", W.HICON), ("iIcon", ctypes.c_int), ("dwAttributes", W.DWORD),
                ("szDisplayName", W.WCHAR * 260), ("szTypeName", W.WCHAR * 80)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> GUID:
    h = text.replace("-", "")
    return GUID(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16),
                (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:])))


IID_IIMAGELIST = _guid("46EB5926-582E-4017-9FDF-E8998DAA0950")

_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", _WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE),
                ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]


_API = None
_PROC = None                    # the window procedure: one per process, kept for ever
CLASS = "NishroLinkDragPicture"


def _api():
    global _API
    if _API is not None:
        return _API
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for fn, args, res in (
        (user32.CreateWindowExW, [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND,
                                  W.HMENU, W.HINSTANCE, W.LPVOID], W.HWND),
        (user32.DestroyWindow, [W.HWND], W.BOOL),
        (user32.ShowWindow, [W.HWND, ctypes.c_int], W.BOOL),
        (user32.IsWindowVisible, [W.HWND], W.BOOL),
        (user32.SetWindowPos, [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, W.UINT], W.BOOL),
        (user32.UpdateLayeredWindow, [W.HWND, W.HDC, ctypes.POINTER(W.POINT),
                                      ctypes.POINTER(W.SIZE), W.HDC,
                                      ctypes.POINTER(W.POINT), W.DWORD,
                                      ctypes.POINTER(BLENDFUNCTION), W.DWORD], W.BOOL),
        (user32.GetDC, [W.HWND], W.HDC),
        (user32.ReleaseDC, [W.HWND, W.HDC], ctypes.c_int),
        (user32.GetCursorPos, [ctypes.POINTER(W.POINT)], W.BOOL),
        (user32.RegisterClassExW, [ctypes.POINTER(WNDCLASSEXW)], W.ATOM),
        (user32.DefWindowProcW, [W.HWND, W.UINT, W.WPARAM, W.LPARAM], ctypes.c_ssize_t),
        (user32.DrawIconEx, [W.HDC, ctypes.c_int, ctypes.c_int, W.HICON, ctypes.c_int,
                             ctypes.c_int, W.UINT, W.HBRUSH, W.UINT], W.BOOL),
        (user32.DestroyIcon, [W.HICON], W.BOOL),
        (user32.FillRect, [W.HDC, ctypes.POINTER(W.RECT), W.HBRUSH], ctypes.c_int),
        (user32.FrameRect, [W.HDC, ctypes.POINTER(W.RECT), W.HBRUSH], ctypes.c_int),
        (gdi32.CreateCompatibleDC, [W.HDC], W.HDC),
        (gdi32.DeleteDC, [W.HDC], W.BOOL),
        (gdi32.CreateDIBSection, [W.HDC, ctypes.POINTER(BITMAPINFO), W.UINT,
                                  ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD],
         W.HBITMAP),
        (gdi32.SelectObject, [W.HDC, W.HGDIOBJ], W.HGDIOBJ),
        (gdi32.DeleteObject, [W.HGDIOBJ], W.BOOL),
        (gdi32.CreateFontW, [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD,
                             W.DWORD, W.DWORD, W.DWORD, W.LPCWSTR], W.HFONT),
        (gdi32.CreateSolidBrush, [W.COLORREF], W.HBRUSH),
        (gdi32.SetTextColor, [W.HDC, W.COLORREF], W.COLORREF),
        (gdi32.SetBkMode, [W.HDC, ctypes.c_int], ctypes.c_int),
        (gdi32.TextOutW, [W.HDC, ctypes.c_int, ctypes.c_int, W.LPCWSTR, ctypes.c_int],
         W.BOOL),
        (gdi32.GetTextExtentPoint32W, [W.HDC, W.LPCWSTR, ctypes.c_int,
                                       ctypes.POINTER(W.SIZE)], W.BOOL),
        (gdi32.GdiFlush, [], W.BOOL),
        (shell32.SHGetFileInfoW, [W.LPCWSTR, W.DWORD, ctypes.POINTER(SHFILEINFOW), W.UINT,
                                  W.UINT], ctypes.c_size_t),
        (shell32.SHGetImageList, [ctypes.c_int, ctypes.POINTER(GUID),
                                  ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long),
        (kernel32.GetModuleHandleW, [W.LPCWSTR], W.HMODULE),
    ):
        fn.argtypes, fn.restype = args, res
    dpi = getattr(user32, "GetDpiForSystem", None)
    if dpi is not None:
        dpi.argtypes, dpi.restype = [], W.UINT
    _API = {"user32": user32, "gdi32": gdi32, "shell32": shell32, "kernel32": kernel32,
            "dpi": dpi}
    return _API


def _scale(api) -> float:
    dpi = api["dpi"]() if api["dpi"] is not None else 96
    return max(1.0, (dpi or 96) / 96.0)


class _Dib:
    """A 32-bit picture to draw in, top row first: GDI draws into `dc`, and
    `bits` are its pixels - blue, green, red, alpha, alpha premultiplied."""

    def __init__(self, api, w, h):
        self.api, self.w, self.h = api, w, h
        bmi = BITMAPINFO()
        hdr = bmi.bmiHeader
        hdr.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        hdr.biWidth, hdr.biHeight = w, -h
        hdr.biPlanes, hdr.biBitCount = 1, 32
        self.dc = api["gdi32"].CreateCompatibleDC(None)
        ptr = ctypes.c_void_p()
        self.bmp = api["gdi32"].CreateDIBSection(self.dc, ctypes.byref(bmi), 0,
                                                 ctypes.byref(ptr), None, 0)
        if not self.bmp or not ptr.value:
            api["gdi32"].DeleteDC(self.dc)
            raise OSError("could not make a picture to draw in")
        self.old = api["gdi32"].SelectObject(self.dc, self.bmp)
        ctypes.memset(ptr.value, 0, w * h * 4)
        self.bits = (ctypes.c_ubyte * (w * h * 4)).from_address(ptr.value)

    def flush(self):
        self.api["gdi32"].GdiFlush()

    def close(self):
        if self.dc:
            self.api["gdi32"].SelectObject(self.dc, self.old)
            self.api["gdi32"].DeleteObject(self.bmp)
            self.api["gdi32"].DeleteDC(self.dc)
            self.dc = None


def _icon(api, name: str, is_dir: bool):
    """(HICON, its size in pixels) for a name - Explorer's icon for its kind;
    the file need not exist. The caller destroys it. (None, 0) if none."""
    sfi = SHFILEINFOW()
    attrs = FILE_ATTRIBUTE_DIRECTORY if is_dir else FILE_ATTRIBUTE_NORMAL
    name = name or ("folder" if is_dir else "file")
    if api["shell32"].SHGetFileInfoW(name, attrs, ctypes.byref(sfi), ctypes.sizeof(sfi),
                                     SHGFI_SYSICONINDEX | SHGFI_USEFILEATTRIBUTES):
        for shil, px in ((SHIL_JUMBO, JUMBO_PX), (SHIL_EXTRALARGE, EXTRALARGE_PX)):
            got = _from_image_list(api, shil, sfi.iIcon)
            if got and (shil != SHIL_JUMBO or not _small_in_big(api, got)):
                return got, px
            if got:
                api["user32"].DestroyIcon(got)
    sfi = SHFILEINFOW()
    if api["shell32"].SHGetFileInfoW(name, attrs, ctypes.byref(sfi), ctypes.sizeof(sfi),
                                     SHGFI_ICON | SHGFI_USEFILEATTRIBUTES) and sfi.hIcon:
        return sfi.hIcon, 32
    return None, 0


def _from_image_list(api, shil, index):
    il = ctypes.c_void_p()
    if api["shell32"].SHGetImageList(shil, ctypes.byref(IID_IIMAGELIST),
                                     ctypes.byref(il)) != 0 or not il.value:
        return None
    vtbl = ctypes.cast(ctypes.c_void_p.from_address(il.value).value,
                       ctypes.POINTER(ctypes.c_void_p))
    get_icon = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, W.UINT,
                                  ctypes.POINTER(W.HICON))(vtbl[10])
    release = ctypes.WINFUNCTYPE(W.ULONG, ctypes.c_void_p)(vtbl[2])
    hicon = W.HICON()
    try:
        hr = get_icon(il, index, ILD_TRANSPARENT, ctypes.byref(hicon))
    finally:
        release(il)
    return hicon if hr == 0 and hicon else None


def _small_in_big(api, hicon) -> bool:
    """A kind with no big icon comes back from the jumbo list as its 48-pixel
    one in the corner of a 256-pixel square: scaled down, a speck."""
    dib = _Dib(api, JUMBO_PX, JUMBO_PX)
    try:
        api["user32"].DrawIconEx(dib.dc, 0, 0, hicon, JUMBO_PX, JUMBO_PX, 0, None, DI_NORMAL)
        dib.flush()
        b, n = dib.bits, JUMBO_PX
        for y in range(0, n, 4):
            row = y * n * 4
            start = 0 if y >= EXTRALARGE_PX else EXTRALARGE_PX
            for x in range(start, n, 4):
                i = row + x * 4
                if b[i + 3] or b[i] or b[i + 1] or b[i + 2]:
                    return False
        return True
    finally:
        dib.close()


def _font(api, px: int, bold: bool, quality: int):
    return api["gdi32"].CreateFontW(-px, 0, 0, 0, FW_BOLD if bold else FW_NORMAL, 0, 0, 0,
                                    1, 0, 0, quality, 0, "Segoe UI")


def _measure(api, dc, text: str):
    size = W.SIZE()
    api["gdi32"].GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(size))
    return size.cx, size.cy


def _rgb(b, g, r) -> int:
    return r | (g << 8) | (b << 16)


def _tip(api, s: float) -> _Dib:
    """Explorer's tip beside a drag: "+ Copy to Nishro Link Files", solid."""
    parts = (("+ ", True, BLUE), ("Copy to ", False, (0x33, 0x33, 0x33)),
             (files.FOLDER, False, BLUE))
    px, pad_x, pad_y = round(12 * s), round(6 * s), round(3 * s)
    probe = api["gdi32"].CreateCompatibleDC(None)
    fonts = {b: _font(api, px, b, CLEARTYPE_QUALITY) for b in (True, False)}
    widths, height = [], 0
    try:
        for text, bold, _ in parts:
            old = api["gdi32"].SelectObject(probe, fonts[bold])
            w, h = _measure(api, probe, text)
            api["gdi32"].SelectObject(probe, old)
            widths.append(w)
            height = max(height, h)
        dib = _Dib(api, sum(widths) + 2 * pad_x, height + 2 * pad_y)
        rect = W.RECT(0, 0, dib.w, dib.h)
        white = api["gdi32"].CreateSolidBrush(_rgb(0xFF, 0xFF, 0xFF))
        edge = api["gdi32"].CreateSolidBrush(_rgb(0xBB, 0xBB, 0xBB))
        api["user32"].FillRect(dib.dc, ctypes.byref(rect), white)
        api["user32"].FrameRect(dib.dc, ctypes.byref(rect), edge)
        api["gdi32"].DeleteObject(white)
        api["gdi32"].DeleteObject(edge)
        api["gdi32"].SetBkMode(dib.dc, TRANSPARENT)
        x = pad_x
        for (text, bold, colour), w in zip(parts, widths):
            old = api["gdi32"].SelectObject(dib.dc, fonts[bold])
            api["gdi32"].SetTextColor(dib.dc, _rgb(*colour))
            api["gdi32"].TextOutW(dib.dc, x, pad_y, text, len(text))
            api["gdi32"].SelectObject(dib.dc, old)
            x += w
        dib.flush()
        b = dib.bits
        for i in range(3, len(b), 4):
            b[i] = 255                      # solid: GDI leaves its alpha at nought
        return dib
    finally:
        for f in fonts.values():
            api["gdi32"].DeleteObject(f)
        api["gdi32"].DeleteDC(probe)


def _count_mask(api, text: str, px: int):
    """(width, height, coverage 0-255 per pixel) of `text` in white."""
    probe = api["gdi32"].CreateCompatibleDC(None)
    font = _font(api, px, True, ANTIALIASED_QUALITY)
    try:
        old = api["gdi32"].SelectObject(probe, font)
        w, h = _measure(api, probe, text)
        api["gdi32"].SelectObject(probe, old)
        dib = _Dib(api, max(1, w), max(1, h))
        try:
            old = api["gdi32"].SelectObject(dib.dc, font)
            api["gdi32"].SetBkMode(dib.dc, TRANSPARENT)
            api["gdi32"].SetTextColor(dib.dc, _rgb(0xFF, 0xFF, 0xFF))
            api["gdi32"].TextOutW(dib.dc, 0, 0, text, len(text))
            api["gdi32"].SelectObject(dib.dc, old)
            dib.flush()
            return dib.w, dib.h, bytes(dib.bits[1::4])     # green: the coverage
        finally:
            dib.close()
    finally:
        api["gdi32"].DeleteObject(font)
        api["gdi32"].DeleteDC(probe)


def _over(b, i, cb, cg, cr, a):
    """Paint one premultiplied pixel over another, at coverage a (0-1)."""
    keep = 1.0 - a
    b[i] = min(255, int(cb * a + b[i] * keep + 0.5))
    b[i + 1] = min(255, int(cg * a + b[i + 1] * keep + 0.5))
    b[i + 2] = min(255, int(cr * a + b[i + 2] * keep + 0.5))
    b[i + 3] = min(255, int(255 * a + b[i + 3] * keep + 0.5))


def render(info: dict, api=None):
    """The picture for `info` ({"n", "names", "dirs"}): a _Dib, and where the
    pointer sits in it (x, y). The caller closes the _Dib."""
    api = api or _api()
    s = _scale(api)
    n = max(1, int(info.get("n") or 1))
    names = list(info.get("names") or [])[:MOST] or ["file"]
    dirs = list(info.get("dirs") or [])
    icon, step = round(ICON_PX * s), round(STACK_PX * s)
    shown = min(len(names), MOST)
    stack = icon + step * (shown - 1)
    tip = _tip(api, s)
    try:
        tx, ty = icon // 2 + round(TIP_X * s), stack + round(TIP_GAP * s)
        dib = _Dib(api, max(stack, tx + tip.w), max(stack, ty + tip.h))
        b, width = dib.bits, dib.w
        # The icons, the first on top: the ones behind are drawn first.
        for k in range(shown - 1, -1, -1):
            hicon, _ = _icon(api, names[k], bool(dirs[k]) if k < len(dirs) else False)
            if hicon:
                api["user32"].DrawIconEx(dib.dc, k * step, k * step, hicon, icon, icon, 0,
                                         None, DI_NORMAL)
                api["user32"].DestroyIcon(hicon)
        dib.flush()
        fade = bytes(int(v * ICON_ALPHA) for v in range(256))
        for y in range(stack):
            row = y * width * 4
            seg = bytes(b[row:row + stack * 4])
            if any(seg[3::4]) or not any(seg):
                b[row:row + stack * 4] = seg.translate(fade)
            else:
                # An icon of the old kind leaves alpha at nought where it drew.
                fixed = bytearray(seg)
                for i in range(0, len(fixed), 4):
                    if fixed[i] or fixed[i + 1] or fixed[i + 2]:
                        fixed[i + 3] = 255
                b[row:row + stack * 4] = bytes(fixed).translate(fade)
        if n > 1:
            r = round(BADGE_PX * s)
            cx, cy = stack - r, r                  # the top right corner of the stack
            for y in range(max(0, cy - r - 1), min(dib.h, cy + r + 2)):
                for x in range(max(0, cx - r - 1), min(width, cx + r + 2)):
                    a = max(0.0, min(1.0, r + 0.5 - math.hypot(x - cx, y - cy)))
                    if a:
                        _over(b, (y * width + x) * 4, *BLUE, a)
            mw, mh, mask = _count_mask(api, str(n) if n < 100 else "99+", round(12 * s))
            ox, oy = cx - mw // 2, cy - mh // 2
            for y in range(mh):
                for x in range(mw):
                    c = mask[y * mw + x]
                    px, py = ox + x, oy + y
                    if c and 0 <= px < width and 0 <= py < dib.h:
                        _over(b, (py * width + px) * 4, 255, 255, 255, c / 255.0)
        for y in range(tip.h):
            src, dst = y * tip.w * 4, ((ty + y) * width + tx) * 4
            b[dst:dst + tip.w * 4] = bytes(tip.bits[src:src + tip.w * 4])
        return dib, (icon // 2, icon // 2)
    finally:
        tip.close()


def _register(api, hinst) -> None:
    global _PROC
    if _PROC is not None:
        return
    _PROC = _WNDPROC(lambda h, m, w, lp: _api()["user32"].DefWindowProcW(h, m, w, lp))
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _PROC
    wc.hInstance = hinst
    wc.lpszClassName = CLASS
    api["user32"].RegisterClassExW(ctypes.byref(wc))


class Picture:
    """The picture, made when first shown and kept for the next drag. Call it
    from one thread, the one with a message loop (paste_win.run)."""

    def __init__(self, cursor=None):
        self.hwnd = None
        self.hot = (0, 0)               # where the pointer sits in it
        self.at = None                  # where it was last put
        self.shown = False
        self._cursor = cursor           # () -> (x, y); Windows' pointer if None

    def show(self, info: dict) -> None:
        api = _api()
        if self.hwnd is None:
            hinst = api["kernel32"].GetModuleHandleW(None)
            _register(api, hinst)
            self.hwnd = api["user32"].CreateWindowExW(
                WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE, CLASS, "", WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
            if not self.hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
        dib, self.hot = render(info, api)
        try:
            x, y = self._spot()
            screen = api["user32"].GetDC(None)
            try:
                blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
                ok = api["user32"].UpdateLayeredWindow(
                    self.hwnd, screen, ctypes.byref(W.POINT(x, y)),
                    ctypes.byref(W.SIZE(dib.w, dib.h)), dib.dc,
                    ctypes.byref(W.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
            finally:
                api["user32"].ReleaseDC(None, screen)
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            dib.close()
        self.at = (x, y)
        api["user32"].SetWindowPos(self.hwnd, W.HWND(HWND_TOPMOST), x, y, 0, 0,
                                   SWP_NOSIZE | SWP_NOACTIVATE)
        api["user32"].ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        self.shown = True

    def follow(self) -> None:
        """Where the pointer is now - a timer calls this while it is shown."""
        if not self.shown or self.hwnd is None:
            return
        spot = self._spot()
        if spot != self.at:
            self.at = spot
            _api()["user32"].SetWindowPos(self.hwnd, W.HWND(HWND_TOPMOST), spot[0], spot[1],
                                          0, 0, SWP_NOSIZE | SWP_NOACTIVATE)

    def hide(self) -> None:
        if self.hwnd is not None and self.shown:
            _api()["user32"].ShowWindow(self.hwnd, SW_HIDE)
        self.shown = False

    def close(self) -> None:
        if self.hwnd is not None:
            _api()["user32"].DestroyWindow(self.hwnd)
            self.hwnd = None
        self.shown = False

    def _spot(self):
        if self._cursor is not None:
            x, y = self._cursor()
        else:
            pt = W.POINT()
            _api()["user32"].GetCursorPos(ctypes.byref(pt))
            x, y = pt.x, pt.y
        return x - self.hot[0], y - self.hot[1]
