"""The drag picture on Windows (dragpic_win): files another computer is
dragging, drawn as Explorer draws a drag, in a window that never takes a
click or the focus, following the pointer. The real window - kept far off
every screen, at a pointer the test makes up: the person's pointer is never
moved, and nothing shows."""
import ctypes
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from ctypes import wintypes as W                                # noqa: E402

from link import dragpic_win                                    # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongPtrW.argtypes, user32.GetWindowLongPtrW.restype = \
    [W.HWND, ctypes.c_int], ctypes.c_ssize_t
user32.GetWindowRect.argtypes, user32.GetWindowRect.restype = \
    [W.HWND, ctypes.POINTER(W.RECT)], W.BOOL
user32.IsWindowVisible.argtypes, user32.IsWindowVisible.restype = [W.HWND], W.BOOL
user32.IsWindow.argtypes, user32.IsWindow.restype = [W.HWND], W.BOOL
user32.GetForegroundWindow.restype = W.HWND
GWL_EXSTYLE = -20


def pixel(dib, x, y):
    i = (y * dib.w + x) * 4
    return tuple(dib.bits[i:i + 4])             # blue, green, red, alpha


def most_alpha(dib, x0, y0, x1, y1):
    return max(pixel(dib, x, y)[3] for y in range(y0, y1) for x in range(x0, x1))


def test_one_file_is_its_icon_see_through_and_where_it_goes():
    dib, hot = dragpic_win.render({"n": 1, "names": ["report.pdf"], "dirs": [False]})
    try:
        icon = hot[0] * 2
        top = most_alpha(dib, 0, 0, icon, icon)
        assert 0 < top <= int(255 * dragpic_win.ICON_ALPHA) + 1, "the icon, see-through"
        assert pixel(dib, dib.w - 1, 0)[3] == 0, "nothing drawn beside it"
        assert pixel(dib, dib.w - 2, dib.h - 2)[3] == 255, "the tip below, solid"
    finally:
        dib.close()


def test_several_carry_their_count():
    api = dragpic_win._api()
    s = dragpic_win._scale(api)
    r = round(dragpic_win.BADGE_PX * s)
    one, _ = dragpic_win.render({"n": 1, "names": ["a.txt"], "dirs": [False]})
    many, hot = dragpic_win.render({"n": 5, "names": ["Album", "a.txt", "b.txt"],
                                    "dirs": [True, False, False]})
    try:
        stack = hot[0] * 2 + round(dragpic_win.STACK_PX * s) * 2
        b, g, red, a = pixel(many, stack - r, r - r // 2)       # in the circle, above its digit
        assert a == 255 and b > 150 and red < 60, "a blue count"
        assert pixel(one, one.w - 1, 0)[3] == 0, "and none for one file"
    finally:
        one.close()
        many.close()


def test_a_folder_and_a_name_nothing_knows_still_have_a_picture():
    for info in ({"n": 1, "names": ["Holiday"], "dirs": [True]},
                 {"n": 1, "names": ["data.zzqq9"], "dirs": [False]},
                 {"n": 2, "names": [], "dirs": []}):
        dib, hot = dragpic_win.render(info)
        try:
            assert most_alpha(dib, 0, 0, hot[0] * 2, hot[1] * 2) > 0, info
        finally:
            dib.close()


def test_the_window_never_takes_a_click_or_the_focus_and_follows():
    spot = [(-4000, -4000)]
    pic = dragpic_win.Picture(cursor=lambda: spot[0])
    before = user32.GetForegroundWindow()
    try:
        pic.show({"n": 1, "names": ["a.txt"], "dirs": [False]})
        assert user32.IsWindowVisible(pic.hwnd)
        ex = user32.GetWindowLongPtrW(pic.hwnd, GWL_EXSTYLE)
        for flag in (dragpic_win.WS_EX_TRANSPARENT, dragpic_win.WS_EX_LAYERED,
                     dragpic_win.WS_EX_NOACTIVATE, dragpic_win.WS_EX_TOOLWINDOW,
                     dragpic_win.WS_EX_TOPMOST):
            assert ex & flag, hex(flag)
        rect = W.RECT()
        user32.GetWindowRect(pic.hwnd, ctypes.byref(rect))
        assert (rect.left, rect.top) == (-4000 - pic.hot[0], -4000 - pic.hot[1]), \
            "the pointer on the middle of the icon"
        spot[0] = (-3500, -3600)
        pic.follow()
        user32.GetWindowRect(pic.hwnd, ctypes.byref(rect))
        assert (rect.left, rect.top) == (-3500 - pic.hot[0], -3600 - pic.hot[1])
        assert user32.GetForegroundWindow() == before, "the focus stays where it was"
        hwnd = pic.hwnd
        pic.hide()
        assert not user32.IsWindowVisible(hwnd)
        pic.follow()                                # hidden: it stays put
        pic.show({"n": 3, "names": ["a.txt"], "dirs": [False]})
        assert pic.hwnd == hwnd, "one window, kept for the next drag"
    finally:
        pic.close()
    assert not user32.IsWindow(hwnd)
