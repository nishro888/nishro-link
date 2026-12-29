"""A sign by the pointer on Windows: copied, cut, pasted.

Asked for (2026-12-23): "on copy/cut/paste, mouse arrow's tail should have a
signal or something optimal animation as a sign of successfull copy/cut/paste,
optimally, to any device that has nishro link installed".

A small rounded badge at the tail of the arrow - an icon and a word - that
comes in where the pointer is, stays a second and fades. Node decides when
(_show_sign), signs.py what it says and how it comes and goes; this only
draws. Its Linux twin is dragpic_gtk.Sign.

One window of the layered kind, drawn once per sign into a 32-bit bitmap
that carries its own transparency (UpdateLayeredWindow), so its rounded
edges are smooth on any background; then only moved and faded. Plain GDI:
the text is drawn on the badge's own colour, and the transparency - the
round corners, smoothed - is worked out here, a few thousand pixels once.
It never takes a click (WS_EX_TRANSPARENT), the focus (WS_EX_NOACTIVATE) or
a taskbar button (WS_EX_TOOLWINDOW), and lives on its own thread with its
own message loop: show() only posts a message. Sized for the monitor the
pointer is on.

In the service, the desk agent draws it (agent.py), as it draws the
spotlight (spotlight_win.py), whose patterns this follows.
"""
from __future__ import annotations

import ctypes
import math
import threading
import time
from ctypes import wintypes as W

from .signs import IN_S, opacity, place

FRAME_MS = 16
BG = (32, 32, 36)                           # its colour (R, G, B)
TEXT = (255, 255, 255)
ACCENT = {"warn": (255, 185, 0)}            # the icon's colour; others ACCENT_OK
ACCENT_OK = (96, 205, 255)
# Segoe MDL2 Assets: Copy, Cut, Paste, Warning, Game - Windows 10's own icons.
GLYPH = {"copy": "\uE8C8", "cut": "\uE8C6", "paste": "\uE77F", "warn": "\uE7BA",
         "game": "\uE7FC", "keyboard": "\uE765"}
# In units of 1/96 inch, scaled to the monitor: the badge's padding,
# corner and text.
PAD_X, PAD_Y, GAP, RADIUS, POINT_SIZE = 9, 5, 7, 9, 10

WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TRANSPARENT = 0x00080000, 0x00000020
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
WM_TIMER = 0x0113
WM_APP_SHOW = 0x8000 + 2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 0x2, 0x0, 0x1
MONITOR_DEFAULTTONEAREST, MDT_EFFECTIVE_DPI = 2, 0
TRANSPARENT_BK, DIB_RGB_COLORS, BI_RGB = 1, 0, 0

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR),
                ("hIconSm", W.HICON)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT),
                ("dwFlags", W.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG),
                ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


# ------------------------------------------------------- the pure parts
def coverage(x: int, y: int, w: int, h: int, r: float) -> float:
    """How much of pixel (x, y) the rounded badge covers, 0 to 1: the corners
    smoothed by distance, everything else whole."""
    cx = r if x < r else (w - r if x >= w - r else None)
    cy = r if y < r else (h - r if y >= h - r else None)
    if cx is None or cy is None:
        return 1.0
    d = math.hypot(x + 0.5 - cx, y + 0.5 - cy)
    return max(0.0, min(1.0, r - d + 0.5))


def alpha_pass(pixels: bytearray, w: int, h: int, r: float, most: int = 255) -> None:
    """Give a bitmap drawn opaque - the badge's colour, the text on it - its
    transparency: round corners, smoothed, and every channel premultiplied,
    as UpdateLayeredWindow wants. In place; BGRA, top row first."""
    for y in range(h):
        row = y * w * 4
        edge_y = y < r or y >= h - r
        for x in range(w):
            cov = coverage(x, y, w, h, r) if edge_y else 1.0
            a = round(most * cov)
            i = row + x * 4
            if a >= 255:
                pixels[i + 3] = 255
                continue
            pixels[i] = pixels[i] * a // 255
            pixels[i + 1] = pixels[i + 1] * a // 255
            pixels[i + 2] = pixels[i + 2] * a // 255
            pixels[i + 3] = a


def _rgb(c) -> int:
    return c[0] | (c[1] << 8) | (c[2] << 16)          # COLORREF 0x00BBGGRR


# ---------------------------------------------------------------- Win32
def _api():
    u, g, k = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("kernel32")
    sig = [
        (u.RegisterClassExW, [ctypes.POINTER(WNDCLASSEXW)], W.ATOM),
        (u.CreateWindowExW, [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND,
                             W.HMENU, W.HINSTANCE, W.LPVOID], W.HWND),
        (u.DefWindowProcW, [W.HWND, W.UINT, W.WPARAM, W.LPARAM], LRESULT),
        (u.ShowWindow, [W.HWND, ctypes.c_int], W.BOOL),
        (u.SetTimer, [W.HWND, ctypes.c_size_t, W.UINT, W.LPVOID], ctypes.c_size_t),
        (u.KillTimer, [W.HWND, ctypes.c_size_t], W.BOOL),
        (u.GetMessageW, [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT], W.BOOL),
        (u.TranslateMessage, [ctypes.POINTER(W.MSG)], W.BOOL),
        (u.DispatchMessageW, [ctypes.POINTER(W.MSG)], LRESULT),
        (u.PostMessageW, [W.HWND, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
        (u.GetCursorPos, [ctypes.POINTER(W.POINT)], W.BOOL),
        (u.MonitorFromPoint, [W.POINT, W.DWORD], W.HMONITOR),
        (u.GetMonitorInfoW, [W.HMONITOR, ctypes.POINTER(MONITORINFO)], W.BOOL),
        (u.GetDC, [W.HWND], W.HDC),
        (u.ReleaseDC, [W.HWND, W.HDC], ctypes.c_int),
        (u.FillRect, [W.HDC, ctypes.POINTER(W.RECT), W.HBRUSH], ctypes.c_int),
        (u.UpdateLayeredWindow, [W.HWND, W.HDC, ctypes.POINTER(W.POINT),
                                 ctypes.POINTER(W.SIZE), W.HDC, ctypes.POINTER(W.POINT),
                                 W.COLORREF, ctypes.POINTER(BLENDFUNCTION), W.DWORD],
         W.BOOL),
        (g.CreateCompatibleDC, [W.HDC], W.HDC),
        (g.CreateDIBSection, [W.HDC, ctypes.POINTER(BITMAPINFOHEADER), W.UINT,
                              ctypes.POINTER(ctypes.c_void_p), W.HANDLE, W.DWORD],
         W.HBITMAP),
        (g.SelectObject, [W.HDC, W.HGDIOBJ], W.HGDIOBJ),
        (g.DeleteObject, [W.HGDIOBJ], W.BOOL),
        (g.DeleteDC, [W.HDC], W.BOOL),
        (g.CreateSolidBrush, [W.COLORREF], W.HBRUSH),
        (g.CreateFontW, [ctypes.c_int] * 5 + [W.DWORD] * 8 + [W.LPCWSTR], W.HFONT),
        (g.SetBkMode, [W.HDC, ctypes.c_int], ctypes.c_int),
        (g.SetTextColor, [W.HDC, W.COLORREF], W.COLORREF),
        (g.TextOutW, [W.HDC, ctypes.c_int, ctypes.c_int, W.LPCWSTR, ctypes.c_int], W.BOOL),
        (g.GetTextExtentPoint32W, [W.HDC, W.LPCWSTR, ctypes.c_int,
                                   ctypes.POINTER(W.SIZE)], W.BOOL),
        (k.GetModuleHandleW, [W.LPCWSTR], W.HMODULE),
    ]
    for fn, args, res in sig:
        fn.argtypes, fn.restype = args, res
    try:
        dpi = ctypes.WinDLL("shcore").GetDpiForMonitor
        dpi.argtypes = [W.HMONITOR, ctypes.c_int, ctypes.POINTER(W.UINT),
                        ctypes.POINTER(W.UINT)]
        dpi.restype = ctypes.c_long
    except (OSError, AttributeError):
        dpi = None                               # before Windows 8.1: 96 it is
    return u, g, k, dpi


class Sign:
    """show() from any thread; the drawing happens on the sign's own."""

    def __init__(self, pointer=None):
        self._where = pointer         # () -> (x, y): the tests' pointer; else the real one
        self._hwnd = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._thread = None
        self._asked = None            # (text, icon) waiting for the sign's thread
        self._t0 = None               # when the one showing came in
        self._bitmap = None           # (dc, bitmap, old, w, h) it is drawn in
        self._work = None             # the monitor it is on: (left, top, right, bottom)
        self._scale = 1.0
        self._at = None               # where it stands

    # ------------------------------------------------------------ outside
    def show(self, text: str, icon: str = "copy") -> None:
        """Never waits: called on the desk agent's reader, which plays every
        key after it. The first one is shown once the window is made."""
        with self._lock:
            self._asked = (str(text)[:60], icon)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name="sign")
                self._thread.start()
                return                        # _run shows it when it is ready
        if self._ready.is_set() and self._hwnd:
            self._u.PostMessageW(self._hwnd, WM_APP_SHOW, 0, 0)

    # ------------------------------------------------------------- its own
    def _run(self) -> None:
        try:
            self._u, self._g, k, self._dpi = _api()
            try:
                # Physical pixels on every monitor, as the cursor reports them.
                aware = self._u.SetThreadDpiAwarenessContext
                aware.argtypes, aware.restype = [ctypes.c_void_p], ctypes.c_void_p
                aware(ctypes.c_void_p(-4))
            except (AttributeError, OSError):
                pass                          # before Windows 10 1607
            hinst = k.GetModuleHandleW(None)
            self._proc = WNDPROC(self._wndproc)       # kept, or it is collected
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = "NishroLinkSign"
            self._u.RegisterClassExW(ctypes.byref(wc))
            self._hwnd = self._u.CreateWindowExW(
                WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST
                | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                "NishroLinkSign", "", WS_POPUP, 0, 0, 1, 1, None, None, hinst, None)
        except Exception:
            self._hwnd = None
        finally:
            self._ready.set()
        if not self._hwnd:
            return
        self._u.PostMessageW(self._hwnd, WM_APP_SHOW, 0, 0)   # the one that started it
        msg = W.MSG()
        while self._u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            self._u.TranslateMessage(ctypes.byref(msg))
            self._u.DispatchMessageW(ctypes.byref(msg))

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_APP_SHOW:
                self._start(hwnd)
                return 0
            if msg == WM_TIMER:
                self._tick(hwnd)
                return 0
        except Exception:
            pass                              # never take the desktop down
        return self._u.DefWindowProcW(hwnd, msg, wp, lp)

    def _pointer(self):
        if self._where is not None:
            return W.POINT(*self._where())
        pt = W.POINT()
        self._u.GetCursorPos(ctypes.byref(pt))
        return pt

    def _start(self, hwnd) -> None:
        with self._lock:
            asked, self._asked = self._asked, None
        if asked is None:
            return
        pt = self._pointer()
        mon = self._u.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if mon and self._u.GetMonitorInfoW(mon, ctypes.byref(info)):
            r = info.rcWork
            self._work = (r.left, r.top, r.right, r.bottom)
        else:
            self._work = (-10 ** 6, -10 ** 6, 10 ** 6, 10 ** 6)
        self._scale = 1.0
        if self._dpi is not None and mon:
            dx, dy = W.UINT(), W.UINT()
            if self._dpi(mon, MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                self._scale = max(1.0, dx.value / 96.0)
        self._free()
        self._bitmap = self._draw(*asked)
        if self._bitmap is None:
            return
        # Shown again while it shows: it stays in, with what is said now.
        showing = self._t0 is not None and opacity(time.monotonic() - self._t0)
        self._t0 = time.monotonic() - (IN_S if showing else 0.0)
        w, h = self._bitmap[3], self._bitmap[4]
        # Where the pointer is now, and there it stays: a sign that chased the
        # pointer would be one more thing moving where the person looks.
        self._at = place((pt.x, pt.y), (w, h), self._work, self._scale)
        self._update(hwnd)
        self._u.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        self._u.SetTimer(hwnd, 1, FRAME_MS, None)

    def _tick(self, hwnd) -> None:
        if self._t0 is None or self._bitmap is None:
            self._u.KillTimer(hwnd, 1)
            return
        if opacity(time.monotonic() - self._t0) is None:
            self._u.KillTimer(hwnd, 1)
            self._u.ShowWindow(hwnd, SW_HIDE)
            self._t0 = None
            self._free()
            return
        self._update(hwnd)

    def _update(self, hwnd) -> None:
        """At the opacity of the moment."""
        dc, _bmp, _old, w, h = self._bitmap
        a = opacity(time.monotonic() - self._t0) or 0
        x, y = self._at
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, a, AC_SRC_ALPHA)
        self._u.UpdateLayeredWindow(hwnd, None, ctypes.byref(W.POINT(x, y)),
                                    ctypes.byref(W.SIZE(w, h)), dc,
                                    ctypes.byref(W.POINT(0, 0)), 0,
                                    ctypes.byref(blend), ULW_ALPHA)

    def _font(self, face: str, bold: bool = False):
        height = -round(POINT_SIZE * 96 * self._scale / 72)
        return self._g.CreateFontW(height, 0, 0, 0, 600 if bold else 400, 0, 0, 0,
                                   1, 0, 0, 5, 0, face)    # CLEARTYPE_QUALITY

    def _draw(self, text: str, icon: str):
        """The badge, opaque, then given its transparency (alpha_pass)."""
        g, u, s = self._g, self._u, self._scale
        screen = u.GetDC(None)
        dc = g.CreateCompatibleDC(screen)
        u.ReleaseDC(None, screen)
        if not dc:
            return None
        word = self._font("Segoe UI", bold=True)
        mark = self._font("Segoe MDL2 Assets")
        glyph = GLYPH.get(icon, GLYPH["copy"])
        ts, gs = W.SIZE(), W.SIZE()
        old_font = g.SelectObject(dc, word)
        g.GetTextExtentPoint32W(dc, text, len(text), ctypes.byref(ts))
        g.SelectObject(dc, mark)
        g.GetTextExtentPoint32W(dc, glyph, len(glyph), ctypes.byref(gs))
        pad_x, pad_y, gap = round(PAD_X * s), round(PAD_Y * s), round(GAP * s)
        w = pad_x + gs.cx + gap + ts.cx + pad_x
        h = pad_y + max(ts.cy, gs.cy) + pad_y
        head = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, BI_RGB,
                                0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        bmp = g.CreateDIBSection(dc, ctypes.byref(head), DIB_RGB_COLORS,
                                 ctypes.byref(bits), None, 0)
        if not bmp or not bits.value:
            g.SelectObject(dc, old_font)
            for f in (word, mark):
                g.DeleteObject(f)
            g.DeleteDC(dc)
            return None
        old_bmp = g.SelectObject(dc, bmp)
        brush = g.CreateSolidBrush(_rgb(BG))
        u.FillRect(dc, ctypes.byref(W.RECT(0, 0, w, h)), brush)
        g.DeleteObject(brush)
        g.SetBkMode(dc, TRANSPARENT_BK)
        g.SetTextColor(dc, _rgb(ACCENT.get(icon, ACCENT_OK)))
        g.TextOutW(dc, pad_x, (h - gs.cy) // 2, glyph, len(glyph))
        g.SelectObject(dc, word)
        g.SetTextColor(dc, _rgb(TEXT))
        g.TextOutW(dc, pad_x + gs.cx + gap, (h - ts.cy) // 2, text, len(text))
        g.SelectObject(dc, old_font)
        for f in (word, mark):
            g.DeleteObject(f)
        size = w * h * 4
        pixels = bytearray(ctypes.string_at(bits.value, size))
        alpha_pass(pixels, w, h, RADIUS * s)
        ctypes.memmove(bits.value, bytes(pixels), size)
        return (dc, bmp, old_bmp, w, h)

    def _free(self) -> None:
        if self._bitmap is not None:
            dc, bmp, old, _w, _h = self._bitmap
            self._g.SelectObject(dc, old)
            self._g.DeleteObject(bmp)
            self._g.DeleteDC(dc)
            self._bitmap = None


_ONE = None
_ONE_LOCK = threading.Lock()


def show(text: str, icon: str = "copy") -> None:
    """Show a sign by the pointer, now. One per process."""
    global _ONE
    with _ONE_LOCK:
        if _ONE is None:
            _ONE = Sign()
    _ONE.show(text, icon)
