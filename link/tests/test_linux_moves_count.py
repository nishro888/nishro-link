"""Linux: every move of the virtual pointer counts, even back to where it was.

The kernel drops an absolute value that an axis already has (the input
core's input_handle_abs_event), so a move to the very values the device
last sent is no movement at all. That is right while nothing else has moved
the pointer, and wrong once the computer's own mouse has: the pointer stays
where that mouse left it. Seen on the AIO (2026-12-24): a live check of the
virtual pointer's axes saw no motion at its first spot, 0,0 - a new
device's axes start at 0 - while 0 landed right on each axis later in the
same run. The same happens when the pointer comes onto this computer at
the very pixel it last put the pointer on, after its own mouse moved it
away.

The kernel and the desktop behind it are stood in for here: an unchanged
value dropped; at each frame with a change, the pointer put where the axes
say (libinput's absolute motion carries both axes, the one unchanged too,
and libinput scales value * size / 65536 - absinfo_scale_axis).
"""
import math
import sys
import types

import pytest

from link import inject
from link.inject import ABS_STEPS, LinuxInjector

EV_ABS, ABS_X, ABS_Y = 3, 0, 1


class Desktop:
    """The kernel's input core and the desktop behind it, standing in."""

    def __init__(self, w, h, pointer):
        self.w, self.h = w, h
        self.axis = {ABS_X: 0, ABS_Y: 0}      # a new device's axes start at 0
        self.changed = False
        self.pointer = pointer                # where the desktop has it
        self.frames = []                      # every place a frame put it
        self.writes = 0
        self.sent = []                        # every axis value written: (axis, value)
        desk = self

        class UInput:
            def __init__(self, cap, name):
                pass

            def write(self, etype, code, value):
                desk.writes += 1
                if etype != EV_ABS:
                    return
                desk.sent.append((code, value))
                if desk.axis[code] == value:
                    return                    # the kernel: no change, dropped
                desk.axis[code] = value
                desk.changed = True

            def syn(self):
                if desk.changed:
                    desk.pointer = (desk.axis[ABS_X] * desk.w / ABS_STEPS,
                                    desk.axis[ABS_Y] * desk.h / ABS_STEPS)
                    desk.frames.append(desk.pointer)
                    desk.changed = False

        self.module = types.SimpleNamespace(
            UInput=UInput, AbsInfo=lambda *a: a, ecodes=types.SimpleNamespace(
                EV_KEY=1, EV_REL=2, EV_ABS=EV_ABS, ABS_X=ABS_X, ABS_Y=ABS_Y, REL_X=0,
                REL_Y=1, REL_WHEEL=8, REL_HWHEEL=6, BTN_LEFT=272, BTN_RIGHT=273,
                BTN_MIDDLE=274, BTN_SIDE=275, BTN_EXTRA=276, BTN_TOUCH=330,
                EV_LED=17, LED_NUML=0, LED_CAPSL=1))

    def own_mouse(self, x, y):
        """The computer's own mouse moves the pointer; the device knows nothing."""
        self.pointer = (x, y)

    def pixel(self):
        return (math.floor(self.pointer[0]), math.floor(self.pointer[1]))


@pytest.fixture
def desk(monkeypatch):
    d = Desktop(1920, 1080, pointer=(1728, 972))    # where GNOME starts it
    monkeypatch.setitem(sys.modules, "evdev", d.module)
    return d


def test_a_move_back_to_where_it_last_put_the_pointer_counts(desk):
    """The pointer comes onto this computer at the very pixel the device last
    put it on, after this computer's own mouse moved it away: it goes there,
    not left where that mouse put it."""
    inj = LinuxInjector(screen=(1920, 1080))
    inj.move_abs(0, 500)                        # driven, then gone at the left edge
    assert desk.pixel() == (0, 500)
    desk.own_mouse(800.4, 300.7)                # the person's own mouse
    inj.move_abs(0, 500)                        # back, at the same pixel
    assert desk.pixel() == (0, 500), "left where the own mouse had put it"


def test_a_new_devices_first_move_to_where_its_axes_start_counts(desk):
    """The live check's first spot: 0,0 straight after the device was made."""
    inj = LinuxInjector(screen=(1920, 1080))
    inj.move_abs(0, 0)
    assert desk.pixel() == (0, 0), "no motion at all: the axes were already 0"


@pytest.mark.parametrize("size", [(1920, 1080), (3286, 1080), (1366, 768),
                                  (7680, 4320), (2560, 1440), (16384, 16384)])
def test_the_step_that_makes_it_count_stays_in_the_pixel(monkeypatch, size):
    """Nothing visibly moves: the step first is one value, a fraction of a
    pixel, and every frame lands in the pixel asked - the last ones too."""
    w, h = size
    d = Desktop(w, h, pointer=(0.5, 0.5))
    monkeypatch.setitem(sys.modules, "evdev", d.module)
    inj = LinuxInjector(screen=size)
    for x, y in [(0, 0), (w - 1, h - 1), (w // 2, h // 3), (0, h - 1), (w - 1, 0)]:
        inj.move_abs(x, y)
        d.own_mouse(w / 7, h / 5)
        d.frames.clear()
        inj.move_abs(x, y)
        assert d.pixel() == (x, y), (size, x, y)
        assert [(math.floor(fx), math.floor(fy)) for fx, fy in d.frames] == \
            [(x, y)] * len(d.frames), (size, x, y, d.frames)


def test_the_largest_desktop_steps_back_from_its_last_value(monkeypatch):
    """On a desktop as wide as the axes, the last pixel is the last value:
    the step is the one before it, and the move still lands."""
    d = Desktop(ABS_STEPS, ABS_STEPS, pointer=(5.0, 5.0))
    monkeypatch.setitem(sys.modules, "evdev", d.module)
    inj = LinuxInjector(screen=(ABS_STEPS, ABS_STEPS))
    inj.move_abs(ABS_STEPS - 1, ABS_STEPS - 1)
    d.own_mouse(5.0, 5.0)
    inj.move_abs(ABS_STEPS - 1, ABS_STEPS - 1)
    assert d.pixel() == (ABS_STEPS - 1, ABS_STEPS - 1)
    assert all(0 <= v < ABS_STEPS for _axis, v in d.sent), "a value past the axis"


def test_moves_that_change_an_axis_send_nothing_more(desk):
    """Only a move with both axes unchanged needs the step: with one changed,
    the desktop gets both anyway. A stream of moves is one frame each."""
    inj = LinuxInjector(screen=(1920, 1080))
    path = [(100, 100), (101, 100), (101, 102), (101, 102 + 1), (640, 102 + 1)]
    for x, y in path:
        inj.move_abs(x, y)
    assert len(desk.frames) == len(path)
    assert desk.writes == 2 * len(path)          # ABS_X and ABS_Y: nothing more
    desk.own_mouse(5, 5)
    inj.move_abs(640, 700)                       # x unchanged, y changed
    assert desk.pixel() == (640, 700)
    assert desk.writes == 2 * (len(path) + 1)


def test_the_step_is_one_value(desk):
    """One value off, then back: the smallest change there is, and only one."""
    inj = LinuxInjector(screen=(1920, 1080))
    inj.move_abs(960, 540)
    target = {ABS_X: inject._abs_value(960, 1920), ABS_Y: inject._abs_value(540, 1080)}
    desk.own_mouse(10, 10)
    del desk.sent[:]
    inj.move_abs(960, 540)
    extra = list(desk.sent)
    for axis in (ABS_X, ABS_Y):
        extra.remove((axis, target[axis]))       # the move itself
    assert len(extra) == 1, desk.sent
    axis, value = extra[0]
    assert abs(value - target[axis]) == 1, desk.sent
    assert desk.sent[-2:] == [(ABS_X, target[ABS_X]), (ABS_Y, target[ABS_Y])], \
        "the step first, the move last"
