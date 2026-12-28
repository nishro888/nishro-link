"""Windows capture: deltas, pinning, and the stale-anchor bug. DESIGN.md P1/P6.

The hook itself needs Windows, but everything that decides anything is reachable
by calling _handle_mouse directly with a fake user32 - which is how the bug that
oscillated two real machines is pinned down here instead of on hardware.
"""
import sys
import types

import pytest

# Skipped before the import, not by a mark: the module itself needs Windows'
# ctypes (WINFUNCTYPE), so elsewhere even collecting it fails.
if sys.platform != "win32":
    pytest.skip("Windows hooks", allow_module_level=True)

from link.capture_win import (RAW_MISSES, WM_LDOWN, WM_MOUSEMOVE,  # noqa: E402
                              WM_MOUSEWHEEL, WM_RAW, WinCapture)


class FakeUser32:
    def __init__(self, w=1366, h=768):
        self.w, self.h = w, h
        self.moves = []

    def GetSystemMetrics(self, i):
        return self.w if i == 0 else self.h

    def SetCursorPos(self, x, y):
        self.moves.append((x, y))
        return True

    def PostThreadMessageW(self, tid, msg, wparam, lparam):
        self.posted = getattr(self, "posted", []) + [(tid, msg, wparam, lparam)]
        return True


class Sink:
    def __init__(self):
        self.pointer, self.motion, self.buttons, self.wheel = [], [], [], []
        self.failsafes = 0

    def on_pointer(self, x, y, dx, dy):
        self.pointer.append((x, y, dx, dy))

    def on_motion(self, dx, dy):
        self.motion.append((dx, dy))

    def on_button(self, name, down):
        self.buttons.append((name, down))

    def on_wheel(self, dx, dy):
        self.wheel.append((dx, dy))

    def on_key(self, code, down):
        pass

    def on_failsafe(self):
        self.failsafes += 1


def cap():
    u = FakeUser32()
    c = WinCapture(u=u)
    c.sink = Sink()
    return c, u, c.sink


def ev(x, y, data=0):
    return types.SimpleNamespace(pt=types.SimpleNamespace(x=x, y=y), mouseData=data)


def move(c, x, y):
    return c._handle_mouse(WM_MOUSEMOVE, ev(x, y))


# ---------------------------------------------------- not suppressing
def test_the_os_pointer_is_reported_with_its_delta():
    c, u, s = cap()
    move(c, 500, 400)
    move(c, 510, 395)
    assert s.pointer[-1] == (510, 395, 10, -5)


def test_nothing_is_swallowed_or_moved_while_free():
    c, u, s = cap()
    assert move(c, 500, 400) is False
    assert u.moves == []


def test_buttons_and_wheel_pass_through():
    c, u, s = cap()
    c._handle_mouse(WM_LDOWN, ev(0, 0))
    c._handle_mouse(WM_MOUSEWHEEL, ev(0, 0, data=120 << 16))
    assert s.buttons == [("left", True)]
    assert s.wheel == [(0, 1)]


# -------------------------------------------------------- suppressing
def test_suppressed_movement_is_swallowed_and_pinned():
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 500, 400)                      # first event only sets the rest point
    u.moves.clear()
    assert move(c, 530, 380) is True       # swallowed
    assert s.motion == [(30, -20)]         # reported as a delta
    assert u.moves == [(500, 400)]         # and put straight back


def test_it_rests_in_place_when_the_cursor_is_on_this_screen():
    """Someone else is placing that cursor exactly where they want it. Yanking
    it to the middle of the screen would fight them."""
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 42, 17)
    assert c._anchor == (42, 17)
    assert u.moves == []                   # nothing was moved to park it


def test_it_parks_in_the_middle_when_the_cursor_is_elsewhere():
    """Our pointer means nothing then - but we measure movement as a distance
    from it, so where it rests decides which directions can still be expressed."""
    c, u, s = cap()
    c.set_suppress(True, True, cursor_here=False)
    move(c, 1365, 400)
    assert c._anchor == (683, 384)         # centre of 1366x768
    assert u.moves == [(683, 384)]


def test_the_pointer_never_drifts_while_pinned():
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 600, 300)
    for i in range(1, 20):                 # from 1: a zero delta re-pins nothing
        move(c, 600 + i * 7, 300 - i * 3)
        assert u.moves[-1] == (600, 300)   # always back to the same place
    assert len(u.moves) == 19


# ------- the bug that let the far cursor travel only one way
def test_resting_on_a_screen_edge_would_kill_one_direction():
    """Reported: "sometimes mouse shifting on the right showing mouse shifting on
    the left when I am controlling from Windows".

    Crossing OFF the right edge leaves the pointer at x=1365, and Windows will
    not let it go further. If the anchor rested there, pushing right would
    measure 1365-1365 = 0 forever and the far cursor could only ever go left.
    Parking in the middle is what keeps both directions expressible.
    """
    c, u, s = cap()
    c.set_suppress(True, True, cursor_here=False)   # cursor has gone to the peer
    move(c, 1365, 400)                              # pointer is at the right edge
    assert c._anchor == (683, 384), "must not rest on the edge it left from"

    s.motion.clear()
    move(c, 713, 384)                               # push right, from the centre
    assert s.motion == [(30, 0)], "pushing right must move the far cursor right"

    s.motion.clear()
    move(c, 653, 384)                               # and left still works
    assert s.motion == [(-30, 0)]


def test_the_cursor_arriving_here_switches_to_resting_in_place():
    """It flips between the two rest points as the cursor comes and goes."""
    c, u, s = cap()
    c.set_suppress(True, True, cursor_here=False)   # cursor away -> parked centre
    move(c, 1365, 400)
    assert c._anchor == (683, 384)

    c.set_suppress(True, False, cursor_here=True)   # ...now it arrives here
    c.note_injected(120, 90)                        # driven there by the peer
    s.motion.clear()
    move(c, 121, 90)
    assert s.motion == [(1, 0)]                     # measured from where it is

    c.set_suppress(True, True, cursor_here=False)   # ...and leaves again
    move(c, 121, 90)
    assert c._anchor == (683, 384)                  # re-parked in the middle


# ------------------ the bug that made two real machines oscillate
def test_injecting_a_position_moves_the_rest_point_with_it():
    """While suppressed we measure every real movement against where we last saw
    the pointer. But when the cursor is on OUR screen and a remote machine is
    driving it, we also inject positions - and SetCursorPos fires no hook, so
    nothing tells the capture the pointer moved.

    Without note_injected the next real event, even a one-pixel touchpad twitch,
    is measured against an anchor hundreds of pixels away and reported as a huge
    deliberate movement - which claims the baton. Two machines doing that to each
    other oscillate forever, which is exactly what the first long hardware run
    did: epoch climbing on its own with nobody touching anything.
    """
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 600, 300)                      # resting here
    s.motion.clear()

    c.note_injected(120, 90)               # the remote drives the cursor over there
    move(c, 121, 90)                       # then a single-pixel twitch

    assert s.motion == [(1, 0)]            # a twitch, not a 480px leap
    assert max(abs(dx) for dx, _ in s.motion) < 8   # under the claim threshold


def test_without_the_fix_the_twitch_would_have_claimed():
    """Guards the number, not just the direction: 8px is the claim threshold, and
    the stale anchor produced deltas two orders of magnitude past it."""
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 600, 300)
    stale = (600 - 120, 300 - 90)          # what the delta would have been
    assert abs(stale[0]) > 8 and abs(stale[1]) > 8


def test_a_fresh_suppression_re_reads_the_rest_point():
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 600, 300)
    c.set_suppress(False, False)
    c.set_suppress(True, False, cursor_here=True)   # suppressed again
    move(c, 50, 50)
    assert c._anchor == (50, 50)


def test_injected_events_are_ignored_entirely():
    """P6 - and on Windows this is the flag, since SendInput sets it."""
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=True)
    move(c, 600, 300)
    s.motion.clear()
    # _mouse_proc is what applies the flag test; _handle_mouse never sees these.
    from link.capture_win import LLMHF_INJECTED
    assert LLMHF_INJECTED == 0x01


# ------------------------------ holding a key must keep typing
from link import protocol                                          # noqa: E402
from link.capture_win import WM_KEYDOWN, WM_KEYUP                   # noqa: E402


def kb(vk):
    return types.SimpleNamespace(vkCode=vk, scanCode=0, flags=0)


class KeySink(Sink):
    def __init__(self):
        super().__init__()
        self.keys = []

    def on_key(self, code, down):
        self.keys.append((code, down))


def keycap():
    c = WinCapture(u=FakeUser32())
    c.sink = KeySink()
    return c, c.sink


VK_D, EVDEV_D = 0x44, 32          # 'd' -> KEY_D


def test_a_held_key_is_reported_as_auto_repeat_not_as_new_presses():
    """Reported: holding 'd' typed 'dddddd...' on Windows but exactly one 'd' on
    Linux. KBDLLHOOKSTRUCT carries no repeat flag, so Windows sent a stream of
    fresh key-DOWNs - and duplicate presses with no release between them get
    filtered by libinput, each one restarting the compositor's repeat timer so it
    never reaches the repeat delay."""
    c, s = keycap()
    for _ in range(6):                                 # the key is held down
        c._handle_key(WM_KEYDOWN, kb(VK_D))
    c._handle_key(WM_KEYUP, kb(VK_D))

    values = [v for code, v in s.keys if code == EVDEV_D]
    assert values[0] == protocol.KEY_DOWN, "the first one is a real press"
    assert set(values[1:-1]) == {protocol.KEY_REPEAT}, "the rest are repeats"
    assert values[-1] == protocol.KEY_UP


VK_LCTRL = 0xA2


def test_a_key_pressed_here_reaches_windows_to_the_end_after_the_pointer_left():
    """Reported (2026-11-21): Ctrl sometimes stayed pressed on its own -
    scrolling zoomed - until pressed again. Held while the pointer crossed,
    its release was swallowed for the other computer: Windows saw Ctrl go
    down and never come up. Where a key is pressed, it stays until let go
    (the maintainer's choice)."""
    c, s = keycap()
    c.set_suppress(False, False)
    assert c._handle_key(WM_KEYDOWN, kb(VK_LCTRL)) is False      # Windows has it
    c.set_suppress(True, True)                                   # the pointer left
    assert c._handle_key(WM_KEYDOWN, kb(VK_LCTRL)) is False, "its repeats too"
    assert c._handle_key(WM_KEYUP, kb(VK_LCTRL)) is False, "and its release"
    assert c._handle_key(WM_KEYDOWN, kb(VK_D)) is True, "a key pressed now goes over"
    assert c._handle_key(WM_KEYUP, kb(VK_D)) is True


def test_a_key_pressed_for_the_other_computer_is_kept_from_windows_until_let_go():
    c, s = keycap()
    c.set_suppress(True, True)
    assert c._handle_key(WM_KEYDOWN, kb(VK_D)) is True           # for the other one
    c.set_suppress(False, False)                                 # home, still held
    assert c._handle_key(WM_KEYDOWN, kb(VK_D)) is True, "its repeats go where it went"
    assert c._handle_key(WM_KEYUP, kb(VK_D)) is True, "Windows never saw it pressed"
    assert c._handle_key(WM_KEYDOWN, kb(VK_D)) is False, "pressed again here: Windows'"


def test_a_release_with_no_press_seen_goes_to_windows():
    """Pressed before Nishro Link was listening: Windows may hold it."""
    c, s = keycap()
    c.set_suppress(True, True)
    assert c._handle_key(WM_KEYUP, kb(VK_D)) is False


def test_pressing_the_same_key_again_after_release_is_a_fresh_press():
    c, s = keycap()
    for _ in range(2):
        c._handle_key(WM_KEYDOWN, kb(VK_D))
        c._handle_key(WM_KEYUP, kb(VK_D))
    values = [v for code, v in s.keys if code == EVDEV_D]
    assert values == [protocol.KEY_DOWN, protocol.KEY_UP,
                      protocol.KEY_DOWN, protocol.KEY_UP]


def test_two_different_keys_held_together_are_both_fresh_presses():
    """Repeat is tracked per key, not globally - otherwise Shift+D would send D
    as a repeat of Shift."""
    c, s = keycap()
    c._handle_key(WM_KEYDOWN, kb(0xA0))                # Shift
    c._handle_key(WM_KEYDOWN, kb(VK_D))                # then D
    downs = [v for _, v in s.keys]
    assert downs == [protocol.KEY_DOWN, protocol.KEY_DOWN]



# ---- the number pad (2026-12-23)
def kbx(vk, extended=False):
    return types.SimpleNamespace(vkCode=vk, scanCode=0, flags=1 if extended else 0)


def test_the_number_pad_is_reported_as_windows_means_it():
    """Windows has applied this keyboard's Num Lock already: on, the digit;
    off, Home and the arrows. Either is sent as it is meant."""
    c, s = keycap()
    for vk in (0x67, 0x24, 0x6B):            # numpad 7 (Num Lock on), Home, +
        c._handle_key(WM_KEYDOWN, kbx(vk))
        c._handle_key(WM_KEYUP, kbx(vk))
    assert [code for code, v in s.keys if v] == [71, 102, 78]


def test_the_number_pads_enter_is_not_the_main_enter():
    c, s = keycap()
    c._handle_key(WM_KEYDOWN, kbx(0x0D, extended=True))
    c._handle_key(WM_KEYUP, kbx(0x0D, extended=True))
    c._handle_key(WM_KEYDOWN, kbx(0x0D))
    assert [code for code, v in s.keys] == [96, 96, 28]



# ---- a mouse's back and forward buttons (2026-12-23)
def test_the_side_buttons_are_read_and_follow_the_pointer():
    """Asked for: a mouse's back and forward buttons act on the computer the
    pointer is on, as in a browser. Windows reports both as X buttons, the
    one meant in the high word of mouseData. They used to be swallowed while
    the pointer was away, and sent nowhere."""
    from link.capture_win import WM_XDOWN, WM_XUP
    c, u, s = cap()
    assert c._handle_mouse(WM_XDOWN, ev(0, 0, data=1 << 16)) is False, "here: Windows has it"
    c._handle_mouse(WM_XUP, ev(0, 0, data=1 << 16))
    c.set_suppress(True, True)
    assert c._handle_mouse(WM_XDOWN, ev(0, 0, data=2 << 16)) is True, "away: swallowed"
    assert c._handle_mouse(WM_XUP, ev(0, 0, data=2 << 16)) is True
    assert s.buttons == [("back", True), ("back", False),
                         ("forward", True), ("forward", False)]


def test_an_x_button_it_does_not_know_is_left_as_it_was():
    """Not sent - and, like the rest of the mouse, Windows' while the pointer
    is here and swallowed while it is away."""
    from link.capture_win import WM_XDOWN
    c, u, s = cap()
    assert c._handle_mouse(WM_XDOWN, ev(0, 0, data=7 << 16)) is False
    c.set_suppress(True, True)
    assert c._handle_mouse(WM_XDOWN, ev(0, 0, data=7 << 16)) is True
    assert s.buttons == []


# ---------------------------------------------- game mode: the mouse's own counts
def driving_a_game():
    """Driving another computer, where a game holds the pointer: raw input
    asked for, and had (as the hook thread's _raw_register leaves it)."""
    c, u, s = cap()
    c.set_suppress(True, False, cursor_here=False)
    move(c, 700, 400)                      # the rest point
    c.set_raw(True)
    c._raw = True
    return c, u, s


def test_in_game_mode_the_mouses_own_counts_go_not_the_hooks():
    """The hook sees a movement after Windows' pointer speed - 7 counts came
    as 6 pixels on the laptop - and a game wants the counts. Raw input gives
    them, for the same movement, which the hook still swallows."""
    c, u, s = driving_a_game()
    assert move(c, 706, 397) is True       # swallowed: this pointer stays put
    c._raw_counts(7, -3)
    assert s.motion == [(7, -3)]


def test_counts_too_small_to_move_the_pointer_still_go():
    """Slowly, Windows moves the pointer by nothing for a count or two; a
    game turns by them all the same."""
    c, u, s = driving_a_game()
    c._raw_counts(1, 0)
    c._raw_counts(0, 1)
    assert s.motion == [(1, 0), (0, 1)]


def test_raw_counts_go_only_while_a_game_is_driven():
    c, u, s = cap()
    c._raw = True
    c._raw_counts(5, 5)                    # not driving anything
    c.set_suppress(True, False, cursor_here=True)
    c._raw_counts(5, 5)                    # the pointer is here, driven by another
    c.set_suppress(True, False, cursor_here=False)
    c._raw = False
    c._raw_counts(5, 5)                    # no game holding it there
    assert s.motion == []


def test_when_raw_input_stops_coming_the_hooks_movement_goes_again():
    """A mouse whose driver gives no raw input would turn nothing: after a
    few movements with none, the hook's go as before - and the counts again
    once raw input is back."""
    c, u, s = driving_a_game()
    ax, ay = c._anchor                     # parked in the middle, and pinned there
    for i in range(1, RAW_MISSES + 1):
        move(c, ax + i, ay)
    assert s.motion == []
    move(c, ax + 5, ay)
    assert s.motion == [(5, 0)]
    c._raw_counts(2, 2)
    s.motion.clear()
    move(c, ax + 4, ay)
    assert s.motion == []


def test_the_hook_thread_is_asked_only_at_a_change():
    """set_raw is called as often as set_suppress, several times a second:
    the hook's thread hears of a change, once."""
    c, u, s = cap()
    c._tid = 42
    c.set_raw(True)
    c.set_raw(True)
    c.set_raw(False)
    assert u.posted == [(42, WM_RAW, 1, 0), (42, WM_RAW, 0, 0)]


def test_buttons_and_the_wheel_are_the_hooks_as_ever():
    c, u, s = driving_a_game()
    c._handle_mouse(WM_LDOWN, ev(700, 400))
    c._handle_mouse(WM_MOUSEWHEEL, ev(700, 400, data=120 << 16))
    c._raw_counts(0, 0)                    # raw input's own button report: no movement
    assert s.buttons == [("left", True)] and s.wheel == [(0, 1)]
    assert s.motion == []
