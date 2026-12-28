"""Game mode on Windows: a game's movement played as a mouse's own, and a
game holding the pointer seen and said (inject.WindowsInjector, game.py).

Windows' calls are a stand-in here, so what is asked of Windows can be read
back; test_game_win_real.py plays the real thing to a real raw-input window.
"""
import sys
import types

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows' injector")


class FakeUser32:
    """What the injector asks of user32, written down."""

    def __init__(self):
        self.calls = []
        self.at = (500, 300)

    def SetCursorPos(self, x, y):
        self.calls.append(("put", x, y))
        self.at = (x, y)
        return 1

    def SendInput(self, n, ref, size):
        one = ref._obj
        mi = one.u.mi
        self.calls.append(("input", mi.dx, mi.dy, mi.dwFlags))
        return n

    def GetCursorPos(self, ref):
        pt = ref._obj
        pt.x, pt.y = self.at
        return 1

    def GetSystemMetrics(self, i):
        return {76: 0, 77: 0, 78: 1920, 79: 1080}.get(i, 0)


def injector(held=False):
    from link.inject import WindowsInjector
    inj = WindowsInjector()
    inj.u = FakeUser32()
    inj._woken = True
    inj._last_move_at = 10 ** 9      # driving already: no arrow to wake
    box = types.SimpleNamespace(held=held, told=[])
    inj.held_now = lambda: box.held
    inj.on_held = lambda on, x=None, y=None: box.told.append((on, x, y))
    return inj, box


def moves(inj):
    return [c for c in inj.u.calls if c[0] == "input"]


def test_a_games_movement_is_mouse_movement_not_a_position():
    """MOUSEEVENTF_MOVE without ABSOLUTE: relative input, which Windows'
    raw input passes to a game as it passes a mouse's."""
    inj, _ = injector()
    inj.game(True)
    inj.move_rel(7, -3)
    assert moves(inj) == [("input", 7, -3, inj.MOVE)]
    assert not [c for c in inj.u.calls if c[0] == "put"]


def test_out_of_game_mode_a_position_is_put_exactly_as_before():
    inj, box = injector(held=True)
    inj.move_abs(100, 200)
    assert inj.u.calls == [("put", 100, 200)]
    assert box.told == []                 # nobody watches out of game mode


def test_a_hold_is_seen_at_a_move_and_said_once():
    inj, box = injector()
    inj.game(True)
    inj.move_abs(100, 200)                # a desktop: put
    box.held = True
    inj.move_abs(110, 200)                # the game took it: not put, said
    inj.move_abs(125, 190)
    inj.move_abs(130, 190)
    assert box.told == [(True, None, None)]
    assert [c for c in inj.u.calls if c[0] == "put"] == [("put", 100, 200)]
    # While it holds, a position from a computer that does not know yet is
    # played as movement: by as much as it moved, from the first one seen.
    assert moves(inj) == [("input", 15, -10, inj.MOVE), ("input", 5, 0, inj.MOVE)]


def test_a_game_letting_go_is_said_with_where_the_pointer_is():
    inj, box = injector(held=True)
    inj.game(True)
    inj.move_rel(1, 1)
    box.held = False
    inj.u.at = (640, 360)
    inj.move_rel(2, 2)
    assert box.told == [(True, None, None), (False, 640, 360)]


def test_game_mode_off_ends_a_hold_and_says_so():
    inj, box = injector(held=True)
    inj.game(True)
    inj.move_rel(1, 1)
    inj.u.at = (10, 20)
    inj.game(False)
    assert box.told[-1] == (False, 10, 20)
    assert inj.holding() is False
    inj.move_abs(30, 40)
    assert inj.u.calls[-1] == ("put", 30, 40)


def test_a_hold_that_cannot_be_read_is_no_hold():
    inj, box = injector()

    def broken():
        raise OSError("no desktop")
    inj.held_now = broken
    inj.game(True)
    inj.move_abs(1, 2)
    assert inj.u.calls == [("put", 1, 2)] and box.told == []


# ============================================================ the shortcut
class Sink:
    def __init__(self):
        self.keys, self.hot = [], []

    def on_key(self, code, value):
        self.keys.append((code, value))

    def on_hotkey(self, name):
        self.hot.append(name)

    def on_failsafe(self):
        pass


def press(cap, vk, down, extended=False):
    from link import capture_win as cw
    kb = types.SimpleNamespace(vkCode=vk, flags=cw.LLKHF_EXTENDED if extended else 0)
    return cap._handle_key(cw.WM_KEYDOWN if down else cw.WM_KEYUP, kb)


def capture():
    from link.capture_win import WinCapture
    cap = WinCapture(u=types.SimpleNamespace(GetSystemMetrics=lambda i: 1920))
    cap.sink = Sink()
    return cap


def test_ctrl_left_alt_g_switches_game_mode_and_no_program_gets_the_g():
    from link import capture_win as cw
    cap = capture()
    press(cap, cw.VK_LCTRL, True)
    press(cap, cw.VK_LMENU, True)
    assert press(cap, cw.VK_G, True) is True          # swallowed
    assert press(cap, cw.VK_G, True) is True          # its repeat too
    assert press(cap, cw.VK_G, False) is True         # and its release
    press(cap, cw.VK_LMENU, False)
    press(cap, cw.VK_LCTRL, False)
    assert cap.sink.hot == ["game"]
    assert 34 not in [c for c, _v in cap.sink.keys]   # never sent anywhere


def test_altgr_g_is_a_letter_not_the_shortcut():
    """Windows makes AltGr out of the left Ctrl and the right Alt."""
    from link import capture_win as cw
    cap = capture()
    press(cap, cw.VK_LCTRL, True)
    press(cap, cw.VK_RMENU, True)
    press(cap, cw.VK_G, True)
    press(cap, cw.VK_G, False)
    assert cap.sink.hot == []
    assert (34, 1) in cap.sink.keys


def test_g_alone_or_with_ctrl_only_is_a_g():
    from link import capture_win as cw
    cap = capture()
    press(cap, cw.VK_G, True)
    press(cap, cw.VK_G, False)
    press(cap, cw.VK_LCTRL, True)
    press(cap, cw.VK_G, True)
    press(cap, cw.VK_G, False)
    assert cap.sink.hot == []
    assert cap.sink.keys.count((34, 1)) == 2
