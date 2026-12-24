"""The same position again, from the computer driving this one, is not put
again while nothing has moved the pointer since (Node._inject).

Noted in the AIO's check of #46 (2026-12-24): since every move of the Linux
pointer counts - LinuxInjector.move_abs steps one value off first when the
values are the ones it last sent - a move to exactly those values costs two
frames where the kernel used to drop it. And such moves come in a stream:
while the mouse driving another computer pushes against an edge of it with
nothing beyond, the driving computer sends the same position at every mouse
report (NodeCore._advance), so the AIO had two frames for each one.

Now a position of that stream (`DRIVEN`) is not put again while it is where
the pointer was last put and none of this computer's own mice has moved the
pointer since - the capture reports each of their frames (on_pointer,
on_motion) - and never for longer than REPUT_AFTER_S in a row, for whatever
moves the pointer unseen. The pointer put any other way - a handover, a
lost link, the drop pad - is put as it always was.
"""
import sys
import time

import pytest

from link import node as node_module
from link import protocol
from link.desk import simple
from link.inject import LinuxInjector
from link.node import DRIVEN, Node, NodeCore

from test_linux_moves_count import Desktop
from test_node_live import FakeCapture, FakeInjector

WALL = (1.0, 0.5)              # the AIO's right edge, half way down
AT_WALL = ("move_abs", 1919, 540)
GRANTED = ("move_abs", 960, 540)


class Clock:
    """node.py's time, standing still until a test moves it on."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(node_module, "time", c)
    return c


def make_aio(injector):
    lay = simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    core = NodeCore("aio", lay,
                    {"may_drive": True, "may_be_driven": True, "claim": "motion"},
                    is_hub=False, side="right")
    return Node(core, FakeCapture(), injector, port=0)


@pytest.fixture
def aio(clock):
    n = make_aio(FakeInjector())
    yield n
    n.stop()


def moves(n):
    return [c for c in n.injector.calls if c[0] == "move_abs"]


def driven(n, epoch=2, x=960, y=540):
    """The laptop takes the pointer, onto the AIO."""
    n._act(n.core.on_message, protocol.baton("laptop", epoch, "aio", x, y))


def at(n, nx, ny, epoch=2):
    """A position the laptop sends."""
    n._act(n.core.on_message, protocol.pos("aio", nx, ny, epoch=epoch))


# ------------------------------------------------------------- the stream
def test_a_position_from_the_driving_computer_is_marked_as_one():
    """What tells the stream from every other way the pointer is put."""
    core = make_aio(FakeInjector()).core
    core.on_message(protocol.baton("laptop", 2, "aio", 960, 540))
    a = core.on_message(protocol.pos("aio", *WALL, epoch=2))
    assert a.inject == [AT_WALL + (DRIVEN,)]


def test_pushing_against_an_edge_puts_the_pointer_there_once(aio):
    """The laptop's mouse pushing against the AIO's right edge, nothing
    beyond it: ten reports, ten times the same position - one move."""
    driven(aio)
    for _ in range(10):
        at(aio, *WALL)
    assert moves(aio) == [GRANTED, AT_WALL], "the same position put again"
    assert aio.capture.injected == [(960, 540), (1919, 540)]


def test_every_new_position_is_put_and_one_put_before_too(aio):
    """Only the same position twice running is left out: one the pointer
    was put on before, and has left since, is put."""
    driven(aio)
    for nx in (0.6, 0.6, 0.7, 0.6):
        at(aio, nx, 0.5)
    assert moves(aio) == [GRANTED, ("move_abs", 1151, 540), ("move_abs", 1343, 540),
                          ("move_abs", 1151, 540)]


def test_the_first_position_after_the_handover_is_put_unless_it_is_the_same(aio):
    """The handover put the pointer at 960,540; the stream's first position,
    the very same, finds it there."""
    driven(aio)
    at(aio, 0.5, 0.5)
    assert moves(aio) == [GRANTED]


# --------------------------------------- what moved the pointer meanwhile
@pytest.mark.parametrize("how", ["with the desktop", "held off it"])
def test_this_computers_own_mouse_moving_it_has_it_put_back(aio, how):
    """#46's case must stay mended: this computer's own mouse moved the
    pointer since it was put, so the same position puts it back - once."""
    driven(aio)
    at(aio, *WALL)
    if how == "with the desktop":
        aio.on_pointer(1900, 540, -19, 0)     # the desktop moved it; the capture says where
    else:
        aio.on_motion(-19, 0)                 # suppressed: raw deltas only
    at(aio, *WALL)
    at(aio, *WALL)
    assert moves(aio) == [GRANTED, AT_WALL, AT_WALL]


class Busy(FakeInjector):
    """A frame of this computer's own mouse comes in while a move is put."""

    def __init__(self):
        super().__init__()
        self.node, self.armed = None, False

    def move_abs(self, x, y):
        super().move_abs(x, y)
        if self.armed:
            self.armed = False
            self.node.on_motion(1, 0)


def test_a_frame_of_its_own_mouse_while_the_pointer_is_put_counts(clock):
    """The capture's thread can report a frame of this computer's own mouse
    while a move is being put. It may have moved the pointer after the
    move, so the same position again is put."""
    inj = Busy()
    n = make_aio(inj)
    inj.node = n
    try:
        driven(n)
        inj.armed = True
        at(n, *WALL)                     # a frame comes while this one is put
        at(n, *WALL)
        assert moves(n) == [GRANTED, AT_WALL, AT_WALL]
    finally:
        n.stop()


def test_never_left_unput_for_longer_than_reput_after_s(aio, clock):
    """Whatever moves the pointer unseen - a touchscreen, another program,
    the desktop itself - the same position puts it back within
    REPUT_AFTER_S. Pushing against an edge then costs a move a second."""
    driven(aio)
    at(aio, *WALL)
    clock.t += aio.REPUT_AFTER_S / 2
    at(aio, *WALL)                                  # left out
    clock.t += aio.REPUT_AFTER_S / 2
    at(aio, *WALL)                                  # REPUT_AFTER_S since it was put
    at(aio, *WALL)                                  # just put: left out
    assert moves(aio) == [GRANTED, AT_WALL, AT_WALL]


def test_a_handover_to_the_same_spot_is_put_all_the_same(aio):
    """Only the stream is thinned. A handover - as a lost link, or the drop
    pad - is where the pointer must be put whatever happened before."""
    driven(aio)
    at(aio, *WALL)
    driven(aio, epoch=3, x=1919, y=540)
    assert moves(aio) == [GRANTED, AT_WALL, AT_WALL]


# ------------------------------------------ end to end, the kernel stood in
@pytest.fixture
def desk(monkeypatch, clock):
    d = Desktop(1920, 1080, pointer=(1728, 972))      # test_linux_moves_count
    monkeypatch.setitem(sys.modules, "evdev", d.module)
    return d


@pytest.fixture
def real_aio(desk):
    n = make_aio(LinuxInjector(screen=(1920, 1080)))
    yield n
    n.stop()


def test_pushing_against_an_edge_costs_the_desktop_no_frame_a_report(real_aio, desk):
    """The AIO's note, with the real virtual pointer: twenty reports pushing
    against the edge, and the desktop gets not one frame for them."""
    driven(real_aio)
    at(real_aio, *WALL)
    before = len(desk.frames)
    for _ in range(20):
        at(real_aio, *WALL)
    assert len(desk.frames) == before, (
        f"{len(desk.frames) - before} frames for 20 reports at the edge")
    assert desk.pixel() == (1919, 540)


def test_after_its_own_mouse_moved_it_the_pointer_is_put_back(real_aio, desk):
    """...and #46's fix holds with it: moved by this computer's own mouse,
    the pointer goes back to the edge at the next report."""
    driven(real_aio)
    at(real_aio, *WALL)
    desk.own_mouse(1500.0, 540.0)
    real_aio.on_pointer(1500, 540, -419, 0)
    at(real_aio, *WALL)
    assert desk.pixel() == (1919, 540)
