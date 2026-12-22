"""The sign by the pointer on Windows (sign_win): a badge drawn once into a
bitmap that carries its own transparency, shown where the pointer is, then
only faded. The real window - put far off every screen: the person's
pointer is never moved, and nothing shows."""
import ctypes
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from ctypes import wintypes as W                                # noqa: E402

from link import sign_win, signs                                # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongPtrW.argtypes, user32.GetWindowLongPtrW.restype = \
    [W.HWND, ctypes.c_int], ctypes.c_ssize_t
user32.IsWindowVisible.argtypes, user32.IsWindowVisible.restype = [W.HWND], W.BOOL
user32.GetWindowRect.argtypes, user32.GetWindowRect.restype = \
    [W.HWND, ctypes.POINTER(W.RECT)], W.BOOL
user32.GetForegroundWindow.restype = W.HWND
GWL_EXSTYLE = -20


def test_its_corners_are_round_and_smooth_and_the_rest_whole():
    w, h, r = 80, 28, 9
    assert sign_win.coverage(0, 0, w, h, r) == 0.0
    assert sign_win.coverage(w - 1, h - 1, w, h, r) == 0.0
    assert sign_win.coverage(w // 2, 0, w, h, r) == 1.0, "a straight edge is whole"
    assert sign_win.coverage(0, h // 2, w, h, r) == 1.0
    assert 0.0 < sign_win.coverage(1, 3, w, h, r) < 1.0, "the arc is smoothed"


def test_its_transparency_is_premultiplied_as_windows_wants():
    w = h = 20
    px = bytearray([200, 100, 50, 0] * (w * h))
    sign_win.alpha_pass(px, w, h, 9)
    assert tuple(px[0:4]) == (0, 0, 0, 0), "outside the corner: nothing"
    mid = (10 * w + 10) * 4
    assert tuple(px[mid:mid + 4]) == (200, 100, 50, 255)
    edge = (3 * w + 1) * 4
    a = px[edge + 3]
    assert 0 < a < 255 and px[edge] == 200 * a // 255


def test_shown_it_never_takes_a_click_or_the_focus_and_goes_by_itself(monkeypatch):
    monkeypatch.setattr(sign_win, "place", lambda *a, **k: (-32000, -32000))
    sign = sign_win.Sign(pointer=lambda: (100, 100))
    before = user32.GetForegroundWindow()
    t = time.monotonic()
    sign.show("Copied", "copy")
    assert time.monotonic() - t < 0.05, "it never waits: the agent plays keys after it"
    end = time.monotonic() + 3
    while time.monotonic() < end and not (sign._hwnd and user32.IsWindowVisible(sign._hwnd)):
        time.sleep(0.01)
    hwnd = sign._hwnd
    assert hwnd and user32.IsWindowVisible(hwnd), "the first one is shown too"
    ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    for flag in (sign_win.WS_EX_LAYERED, sign_win.WS_EX_TRANSPARENT, sign_win.WS_EX_TOPMOST,
                 sign_win.WS_EX_TOOLWINDOW, sign_win.WS_EX_NOACTIVATE):
        assert ex & flag, hex(flag)
    rect = W.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    assert (rect.left, rect.top) == (-32000, -32000), "where it was put, off every screen"
    assert rect.right - rect.left > rect.bottom - rect.top > 10, "a badge, its text in it"
    assert user32.GetForegroundWindow() == before
    sign.show("Pasted from aio", "paste")                  # again while it shows
    life = signs.IN_S + signs.HOLD_S + signs.OUT_S
    time.sleep(life + 0.5)
    assert not user32.IsWindowVisible(hwnd), "gone by itself"
    assert sign._bitmap is None, "and what it was drawn in, let go of"
