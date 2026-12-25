"""On Linux the pointer follows the desktop's size as it changes: at a login
that shows more monitors than the kernel's first, and when a monitor is
plugged in or out.

Found (2026-12-24) while checking the pointer at a login: the service starts
at boot, before anyone logs in, when there is no session to ask for the
monitors (xrandr runs in it). It took the first monitor the kernel lists,
and the capture and the virtual pointer kept that size until the program
restarted. On a computer with two monitors the pointer was then worked out
on one monitor's size after every boot: stopped in the middle of the
desktop, placed too far when driven from another computer, crossing to the
next computer in the wrong place. One monitor, like the AIO's, is the same
size either way. The maintainer's choice (2026-12-24): fix it in 1.2.0.
"""
import math
import sys
import types

import pytest

from link import desktop, inject
from link import node as node_module
from link import session
from link.desk import simple
from link.inject import LinuxInjector
from link.node import Node, NodeCore

from test_capture_linux import a_mouse, cap, frame  # noqa: F401 - cap: a fixture
from test_node_live import FakeCapture, FakeInjector, Pair
from test_pointer_start import SOCKET, Sessions, person, run_looks

TWO = [(0, 0, 1920, 1080), (1920, 0, 1366, 768)]      # a monitor, a panel to its right
# What the service saw at boot: nobody logged in, so the first monitor the
# kernel lists - of the two it lists.
GUESS = desktop.Desktop(0, 0, 1920, 1080, guessed=2)
# What xrandr says in the person's session: both, the panel the main one.
SEEN = desktop.from_monitors(TWO, primary=TWO[1])
SPOT = (1920 + 1229, 691)            # nine tenths of the panel, where GNOME starts it


# ------------------------------------------------------------ the capture
def test_the_count_goes_on_past_the_old_edge_once_the_desktop_grew(cap):
    """Stopped at 1919, the pointer could not be seen to reach the second
    monitor's far edge, so it never crossed there."""
    mouse = a_mouse(cap)                         # made for 1920x1080
    cap._mouse_settings = ("flat", 0.0)          # a count a pixel
    cap.set_screen(3286, 1080)
    cap.note_injected(1915, 500)
    frame(cap, mouse, dx=10)
    assert cap.sink.at[-1][:2] == (1925, 500), "stopped at the old edge"
    cap.note_injected(3280, 500)
    frame(cap, mouse, dx=10)
    assert cap.sink.at[-1][:2] == (3285, 500)    # the new edge's last pixel


def test_a_desktop_that_shrank_takes_the_count_inside_it(cap):
    """The second monitor unplugged with the pointer on it: the count is
    kept, inside the edges that are left."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap.set_screen(3286, 1080)
    cap.note_injected(3000, 900)
    cap.set_screen(1920, 1080)
    frame(cap, mouse, dx=-10)
    assert cap.sink.at[-1][:2] == (1909, 900)


# ----------------------------------------------------- the virtual pointer
@pytest.mark.parametrize("size", [1, 2, 3, 768, 1080, 1366, 1920, 2160, 3286,
                                  3840, 5120, 7680, 65536])
def test_every_pixel_is_reached_whatever_the_desktops_size(size):
    """The virtual pointer's axes are 0..65535, made once; the desktop spreads
    them over its whole size. Mutter 50.1 (meta-seat-impl.c) asks libinput
    for the absolute position on the stage's width, which libinput works out
    as value * width / (max - min + 1) (absinfo_scale_axis), and the pointer
    is in the pixel that falls in. Each pixel's value lands in that pixel, a
    fraction of one into it - never in the one before."""
    steps = inject.ABS_STEPS
    last = -1
    for p in range(size):
        v = inject._abs_value(p, size)
        assert 0 <= v < steps
        at = v * size / steps                   # exactly libinput's arithmetic
        assert math.floor(at) == p, (p, v, at)
        assert at - p < size / steps            # a fraction of a pixel in
        assert v > last
        last = v


class Made:
    """evdev, standing in: the devices made, and what is written to them."""

    def __init__(self):
        self.devices, self.writes = [], []
        made = self

        class UInput:
            def __init__(self, cap, name):
                made.devices.append(cap)

            def write(self, etype, code, value):
                made.writes.append((etype, code, value))

            def syn(self):
                pass

        self.module = types.SimpleNamespace(
            UInput=UInput, AbsInfo=lambda *a: a, ecodes=types.SimpleNamespace(
                EV_KEY=1, EV_REL=2, EV_ABS=3, ABS_X=0, ABS_Y=1, REL_X=0, REL_Y=1,
                REL_WHEEL=8, REL_HWHEEL=6, BTN_LEFT=272, BTN_RIGHT=273,
                BTN_MIDDLE=274, BTN_SIDE=275, BTN_EXTRA=276, BTN_TOUCH=330,
                EV_LED=17, LED_NUML=0, LED_CAPSL=1))

    def placed(self, w, h):
        """Where the last move put the pointer, on a desktop w x h."""
        x = [v for t, c, v in self.writes if (t, c) == (3, 0)][-1]
        y = [v for t, c, v in self.writes if (t, c) == (3, 1)][-1]
        return (math.floor(x * w / inject.ABS_STEPS),
                math.floor(y * h / inject.ABS_STEPS))


@pytest.fixture
def made(monkeypatch):
    m = Made()
    monkeypatch.setitem(sys.modules, "evdev", m.module)
    return m


def test_the_virtual_pointer_follows_the_desktop_without_a_new_device(made):
    """A new device would be a moment the desktop does not have it yet, and
    any key held through the old one let go: the one device stays, and
    only the size its moves are worked out on changes."""
    inj = LinuxInjector(screen=(1920, 1080))
    axes = dict(made.devices[0][3])
    assert axes == {0: (0, 0, 65535, 0, 0, 0), 1: (0, 0, 65535, 0, 0, 0)}
    inj.move_abs(1000, 500)
    assert made.placed(1920, 1080) == (1000, 500)
    inj.set_screen(3286, 1080)
    inj.move_abs(3000, 540)
    assert made.placed(3286, 1080) == (3000, 540), "worked out on the old size: too far"
    assert len(made.devices) == 1


def test_a_place_off_the_desktop_is_its_edge(made):
    """As the desktop would stop it: on the last pixel."""
    inj = LinuxInjector(screen=(1920, 1080))
    inj.move_abs(-5, 99999)
    assert made.placed(1920, 1080) == (0, 1079)


# --------------------------------------------------------- the desktop's size
class Follows(FakeCapture):
    def __init__(self, calls):
        super().__init__()
        self.calls = calls

    def set_screen(self, w, h):
        self.calls.append(("capture", w, h))


class Places(FakeInjector):
    def set_screen(self, w, h):
        self.calls.append(("set_screen", w, h))


def make_aio(lay=None):
    """The AIO as a peer, its capture and its virtual pointer on one list:
    what changed when."""
    lay = lay or simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    core = NodeCore("aio", lay, {"may_drive": True, "may_be_driven": True,
                                 "claim": "motion"}, is_hub=False, side="right")
    inj = Places()
    return Node(core, Follows(inj.calls), inj, port=0)


@pytest.fixture
def aio():
    n = make_aio()
    yield n
    n.stop()


def logged(n):
    return list(n._log_q.queue)


def test_a_monitor_plugged_in_on_linux_needs_no_restart(aio):
    """The log used to ask for a restart for the pointer to use the new size."""
    aio._displays_changed(SEEN)
    assert aio.injector.calls == [("capture", 3286, 1080), ("set_screen", 3286, 1080)]
    assert not any("restart" in line for line in logged(aio)), logged(aio)
    assert "displays changed: 2 displays, desktop 3286x1080" in logged(aio)


def test_a_peer_keeps_its_new_size_while_the_hub_has_not_answered():
    """A computer's size is its own to know. Kept only when the hub sent the
    arrangement back, the pointer was worked out on the new size and crossed
    on the old one meanwhile - and with the hub away, until the next change."""
    core = NodeCore("aio", simple("aio", (1920, 1080), "laptop", (1366, 768), "right"),
                    {}, is_hub=False, side="right")
    a = core.own_geom(3286, 1080, TWO)
    me = core.layout.get("aio")
    assert (me.w, me.h, me.parts) == (3286, 1080, tuple(TWO))
    assert [m["t"] for m in a.send] == ["geom"]          # and the hub is told


def test_a_peer_whose_monitors_changed_while_the_hub_was_away_tells_it_on_connecting():
    """Logged in with the hub switched off: the change could not be sent. The
    handshake says what this computer is, and said the boot's size."""
    p = Pair()
    try:
        p.aio._displays_changed(SEEN)                    # nobody to tell
        p.start().connected()
        p.wait(lambda: p.hub_core.layout.get("aio").w == 3286,
               what="the hub to learn the AIO's two monitors")
        assert p.hub_core.layout.get("aio").parts == tuple(TWO)
    finally:
        p.stop()


# ------------------------------------------------------------ a login
def booted(n, looks, boot=GUESS):
    """The service as it starts at boot: nobody logged in, the kernel's first
    monitor (`boot`); the desktop starts at 3.2 s, and from then on xrandr
    says what `looks` says, one answer a look (the last again and again)."""
    n.desktop_now = boot
    n.at_screen = Sessions(None)
    n.at_screen.up = False
    asked = []

    def detect():
        if n.at_screen.now is None:
            return boot                          # no session to ask
        asked.append(node_module.time.monotonic())
        return looks.pop(0) if len(looks) > 1 else looks[0]

    n.detect_desktop = detect

    def login(t):
        if t >= 3.2 and n.at_screen.now is None:
            n.at_screen.now = person()
            n.at_screen.up = True
            n.at_screen.running = frozenset({SOCKET})

    return asked, login


def moves(n):
    return [c for c in n.injector.calls if c[0] == "move_abs"]


def test_a_login_on_two_monitors_puts_the_pointer_in_step_on_them(aio, monkeypatch):
    """The monitors first, then the pointer on them: the capture and the
    virtual pointer on the whole desktop, the pointer at nine tenths of the
    main monitor - where GNOME started it - and the count from there. Put
    in step on the boot's one monitor, (1728, 972), it was put somewhere
    else on the real desktop, and counted from the wrong place."""
    asked, login = booted(aio, [SEEN])
    clock = run_looks(aio, monkeypatch, then=login, until=8.0)
    assert clock.steps == [3.5]
    assert aio.injector.calls[:4] == [
        ("capture", 3286, 1080), ("set_screen", 3286, 1080),
        ("move_abs", SPOT[0], SPOT[1] + 1), ("move_abs", *SPOT)]
    assert aio.capture.injected[-1] == SPOT
    me = aio.core.layout.get("aio")
    assert (me.w, me.parts) == (3286, tuple(TWO))


def test_monitors_slow_to_answer_at_a_login_are_waited_for(aio, monkeypatch):
    """xrandr in a desktop that has just started can take a moment, or fail
    once. Put in step on the guess, the pointer would be off on the real
    desktop; so the monitors are asked again every second meanwhile - not
    at the next look, as late as fifteen seconds in Lite."""
    asked, login = booted(aio, [GUESS, GUESS, SEEN])
    clock = run_looks(aio, monkeypatch, then=login, until=8.0)
    assert asked[:3] == [3.5, 4.5, 5.5]
    assert clock.steps == [5.5]
    assert moves(aio)[-1] == ("move_abs", *SPOT)


def test_one_monitor_not_seen_is_put_in_step_at_once(aio, monkeypatch):
    """The kernel lists one monitor: its size is the desktop's, nothing to
    wait for - the pointer is put in step as the desktop starts."""
    one = desktop.Desktop(0, 0, 1920, 1080, guessed=1)
    asked, login = booted(aio, [one], boot=one)
    clock = run_looks(aio, monkeypatch, then=login, until=8.0)
    assert clock.steps == [3.5]
    assert moves(aio)[-1] == ("move_abs", 1728, 972)


def test_monitors_never_seen_leave_the_pointer_alone_and_the_log_says_why(aio, monkeypatch):
    """Put where GNOME starts it on one monitor's size, it would be put
    somewhere else; left, it is in step again once it meets an edge."""
    asked, login = booted(aio, [GUESS])
    run_looks(aio, monkeypatch, then=login, until=20.0)
    assert moves(aio) == []
    end = 3.5 + aio.MONITORS_WAIT_S
    assert [t for t in asked if t <= end] == [3.5 + i for i in range(11)]
    assert [t for t in asked if t > end] == [end + 3.0, end + 6.0]   # the looks as before
    said = [line for line in logged(aio) if "not put in step" in line]
    assert len(said) == 1 and "monitors" in said[0], logged(aio)


def test_each_session_waits_for_its_own_monitors(aio, monkeypatch):
    """Logged out and in again, the new desktop's monitors are waited for
    afresh - not given up on at once, the last session's wait long over."""
    now = [100.0]
    monkeypatch.setattr(node_module, "time", types.SimpleNamespace(
        monotonic=lambda: now[0], sleep=lambda s: None))
    aio.desktop_now = GUESS
    aio.at_screen = Sessions(person())
    assert aio._pointer_in_step() is True              # waiting
    now[0] += aio.MONITORS_WAIT_S
    assert aio._pointer_in_step() is False             # given up on
    aio.at_screen.now = person(sid="7")
    assert aio._pointer_in_step() is True              # a new session: waiting
    assert moves(aio) == []


def test_a_guess_does_not_shrink_the_monitors_seen(aio):
    """xrandr can fail once, and at the login screen there is nobody to ask.
    Taken for the desktop, the kernel's first monitor would shrink the
    pointer's edges and the arrangement, and the group would be told twice.
    The kernel listing as many monitors as were seen, nothing was plugged in
    or out that it could tell: what was seen stands."""
    aio.desktop_now = SEEN
    aio.detect_desktop = lambda: GUESS                 # the first of two
    assert aio._look_at_displays() is None
    one = desktop.Desktop(0, 0, 1920, 1080, guessed=1)
    aio.detect_desktop = lambda: one                   # the panel unplugged
    assert aio._look_at_displays() is one
    aio.desktop_now = one
    aio.detect_desktop = lambda: GUESS                 # a guess for a guess
    assert aio._look_at_displays() is GUESS


def test_a_failed_look_in_the_loop_tells_nobody(aio, monkeypatch):
    aio.desktop_now = SEEN
    aio.at_screen = Sessions(person())
    aio.detect_desktop = lambda: GUESS
    told = []
    aio._displays_changed = told.append
    run_looks(aio, monkeypatch, until=8.0)
    assert told == [] and aio.desktop_now is SEEN


# ------------------------------------------------------ the kernel's guess
def test_the_kernels_guess_says_how_many_monitors_it_lists(tmp_path, monkeypatch):
    """Its first monitor - one of how many: two, and the guess is short of
    the desktop. A connector with nothing plugged in has no modes."""
    for name, modes in (("card1-DP-1", "1920x1080\n1280x720\n"),
                        ("card1-DP-2", ""),
                        ("card1-HDMI-A-1", "1366x768\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "modes").write_text(modes)
    monkeypatch.setattr(desktop, "DRM_MODES", str(tmp_path / "*" / "modes"))

    def nobody(*a, **k):
        raise LookupError("nobody is logged in")

    monkeypatch.setattr(session, "run", nobody)
    d = desktop._linux()
    assert (d.w, d.h, d.parts, d.guessed) == (1920, 1080, (), 2)
    assert d == desktop.from_monitors([(0, 0, 1920, 1080)])    # the same size, the same


def test_the_monitors_xrandr_gives_are_seen(monkeypatch):
    class Done:
        returncode, stdout = 0, (" 0: +*DP-1 1920/527x1080/296+0+0  DP-1\n"
                                 " 1: +HDMI-1 1366/344x768/193+1920+0  HDMI-1\n")

    monkeypatch.setattr(session, "run", lambda *a, **k: Done())
    assert desktop._linux().guessed == 0
