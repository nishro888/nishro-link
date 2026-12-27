"""On Linux the pointer is put where Nishro Link starts working it out from,
once someone's desktop has started (Node._pointer_in_step).

Seen on the AIO (2026-12-24): Wayland tells no program where the pointer is,
so the capture works it out from the mouse (capture_linux), and has nowhere
to read a start from. After an update made while someone works, or a new
session, the pointer was somewhere else: the sign after a copy showed away
from it, and the pointer crossed to the next computer early or late, until
it next went over or met an edge. The maintainer's choice (2026-12-24): put
the pointer at the start - where GNOME starts its pointer in a new desktop,
nine tenths of the way across and down the main display (Mutter's
init_pointer_position), so that at a login nothing visibly moves.

And when: GNOME puts its pointer there as its desktop sets itself up, then
makes the desktop's Wayland socket (Mutter 50.1: meta_context_setup, then
meta_context_start), and only later draws the desktop. logind lists the
session before any of it. So the pointer is put in step
once the socket is there - watched for between looks, so that it is done
before the person has the desktop in front of them.
"""
import os
import sys
import time

import pytest

from link import desktop
from link import node as node_module
from link import protocol
from link import session
from link.desk import simple
from link.node import Node, NodeCore

from test_node_live import FakeCapture, FakeInjector

START = (1728, 972)              # nine tenths of 1920x1080
SOCKET = ("/run/user/1000/wayland-0", 41)
TWO = [(0, 0, 1920, 1080), (1920, 0, 1366, 768)]      # a monitor, a panel to its right


class Sessions:
    """What Node asks of the session module: who is in front of the screen
    (active), whether their desktop has started (desktop_up), the desktops
    running (desktops), and to ask logind again (forget)."""

    def __init__(self, now=None, up=True):
        self.now = now           # a session, None, or an Exception to raise
        self.up = up
        self.running = frozenset()
        self.forgot = 0

    def active(self):
        if isinstance(self.now, Exception):
            raise self.now
        return self.now

    def desktop_up(self, s):
        return self.up

    def desktops(self):
        if isinstance(self.running, Exception):
            raise self.running
        return self.running

    def forget(self):
        self.forgot += 1


class Clock:
    """node.py's time, with sleep moving it on at once. `then(t)` runs after
    each sleep; `steps` are the times the pointer was put in step."""

    def __init__(self, node, then=lambda t: None, until=30.0):
        self.t = 0.0
        self.node, self.then, self.until = node, then, until
        self.steps = []
        self._seen = 0

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic(self):
        return self.t

    def sleep(self, s):
        n = len(moves(self.node))
        if n > self._seen:
            self.steps.append(self.t)
            self._seen = n
        self.t += s
        self.then(self.t)
        if self.t >= self.until:
            self.node._stop = True


def person(sid="2", user="person"):
    return {"id": sid, "user": user, "uid": 1000, "type": "wayland", "env": {}}


def make_aio(lay=None):
    lay = lay or simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    core = NodeCore("aio", lay,
                    {"may_drive": True, "may_be_driven": True, "claim": "motion"},
                    is_hub=False, side="right")
    return Node(core, FakeCapture(), FakeInjector(), port=0)


@pytest.fixture
def aio():
    n = make_aio()
    n.at_screen = Sessions(person())
    yield n
    n.stop()


def moves(n):
    return [c for c in n.injector.calls if c[0] == "move_abs"]


def run_looks(n, monkeypatch, **clock):
    """The displays' thread, on a clock of its own, until `until`."""
    c = Clock(n, **clock)
    monkeypatch.setattr(node_module, "time", c)
    if n.detect_desktop is None:
        n.detect_desktop = lambda: None
    n._watch_displays()
    return c


# ------------------------------------------------------------ where, and once
def test_a_start_with_someone_at_work_puts_the_pointer_where_the_count_starts(aio):
    """After an update: the pointer jumps there once, and the capture counts
    from where it really is. A pixel off first: the same place twice is no
    movement to the kernel, which drops it."""
    aio._pointer_in_step()
    assert moves(aio) == [("move_abs", 1728, 973), ("move_abs", 1728, 972)]
    assert aio.capture.injected[-1] == START       # the capture counts from there
    assert (aio.core.cursor.x, aio.core.cursor.y) == START


def test_once_for_a_session_not_at_every_look(aio):
    for _ in range(5):
        aio._pointer_in_step()
    assert len(moves(aio)) == 2


def test_a_new_session_is_put_in_step_again(aio):
    """A login, or a switch to another person: a new desktop, its pointer
    where it put it, and the count still where the last one left it."""
    aio._pointer_in_step()
    aio.at_screen.now = person(sid="7")             # logged out and in again
    aio._pointer_in_step()
    aio.at_screen.now = person(sid="8", user="someone")
    aio._pointer_in_step()
    assert len(moves(aio)) == 6


def test_with_nobody_logged_in_nothing_moves_until_someone_is(aio):
    """The login screen is nobody's session; the person's desktop starts
    after it, with its own pointer."""
    aio.at_screen.now = None
    aio._pointer_in_step()
    assert moves(aio) == []
    aio.at_screen.now = person()
    aio._pointer_in_step()
    assert moves(aio)[-1] == ("move_abs", *START)


def test_not_before_the_sessions_desktop_has_started(aio):
    """logind lists a session before its desktop starts. Put in step
    then, the mouse moved in between would be counted here and lost there:
    GNOME starts its pointer afresh as its desktop sets itself up."""
    aio.at_screen.up = False
    aio._pointer_in_step()
    assert moves(aio) == []
    aio.at_screen.up = True
    aio._pointer_in_step()
    assert moves(aio)[-1] == ("move_abs", *START)


def test_the_cursor_on_another_computer_is_left_alone(aio):
    """It is put in place on this screen as it comes back - nothing to do
    here, and the pointer here is not taken from under anyone."""
    aio.core.cursor.warp("laptop", 10, 10)
    aio._pointer_in_step()
    aio._pointer_in_step()
    assert moves(aio) == []
    assert aio.core.cursor.screen == "laptop"


def test_another_computer_driving_this_one_places_it_already(aio):
    aio.driven_from = lambda: "laptop"
    aio._pointer_in_step()
    assert moves(aio) == []


@pytest.mark.parametrize("back, spot", [
    ("taken with its own mouse", (960, 540)),       # granted in the middle
    ("crossed over from the laptop", (0, 540)),     # put where it crosses
])
def test_after_a_restart_with_another_computer_it_comes_back_in_place(aio, back, spot):
    """Seen on the AIO (2026-12-24), restarted by an update with the laptop
    connected: the laptop had taken the cursor back while the AIO was away,
    and had it at the two-second mark - so nothing moved then, and the docs'
    "jumps once" did not show. The pointer is put in place, and the capture
    counts from there, as the cursor comes back, as at any handover; and it
    does not jump to the start later in that session."""
    aio._act(aio.core.on_message, protocol.baton("laptop", 3, "laptop", 10, 10))
    aio._pointer_in_step()                            # the two-second mark
    assert moves(aio) == []
    if back.startswith("taken"):
        aio._act(aio.core.on_message, protocol.baton("aio", 4, "aio", *spot))
    else:
        aio._act(aio.core.on_message, protocol.pos("aio", 0.0, 0.5, epoch=3))
    assert moves(aio) == [("move_abs", *spot)]
    assert aio.capture.injected[-1] == spot           # the capture counts from there
    aio._pointer_in_step()                            # a later look
    assert moves(aio) == [("move_abs", *spot)], "jumped to the start after all"


def test_not_in_the_middle_of_a_drag_but_at_the_next_look(aio):
    """Moving the pointer while the button is down would drag whatever it
    holds across the screen."""
    aio._left_held = True
    aio._pointer_in_step()
    assert moves(aio) == []
    aio._left_held = False
    aio._pointer_in_step()
    assert moves(aio)[-1] == ("move_abs", *START)


def test_a_look_that_fails_changes_nothing(aio):
    aio.at_screen.now = OSError("loginctl is not there")
    aio._pointer_in_step()
    assert moves(aio) == []


def test_on_the_first_display_somewhere_the_pointer_can_be():
    """A big monitor and a laptop's panel to its right, their tops lined
    up: nine tenths of the way across and down the whole desktop, (3533,
    1296), is below the panel - on no display, and the desktop would stop
    the pointer somewhere else. Worked out from a display, it is on it."""
    lay = simple("aio", (3926, 1440), "laptop", (1366, 768), "right",
                 parts=[(0, 0, 2560, 1440), (2560, 0, 1366, 768)])
    core = NodeCore("aio", lay, {}, is_hub=False, side="right")
    assert core.pointer_to_start() == (2304, 1296)
    assert (core.cursor.screen, core.cursor.x, core.cursor.y) == ("aio", 2304, 1296)
    # A main display that is none of these (an old answer): the first.
    assert core.pointer_to_start((5, 5, 100, 100)) == (2304, 1296)


def test_on_the_main_display_where_gnome_starts_it():
    """Two displays, the main one on the right: GNOME starts its pointer on
    that one (xrandr marks it, under Wayland too), so it is put there."""
    n = make_aio(simple("aio", (3286, 1080), "laptop", (1366, 768), "right",
                        parts=TWO))
    n.at_screen = Sessions(person())
    n.desktop_now = desktop.from_monitors(TWO, primary=TWO[1])
    try:
        n._pointer_in_step()
    finally:
        n.stop()
    assert moves(n)[-1] == ("move_abs", 1920 + 1229, 691)     # 9/10 of 1366x768


def test_windows_reads_its_pointer_and_never_asks(monkeypatch):
    """Only Linux works its pointer out; on Windows the hook gives the real
    one."""
    for platform, want in (("linux", session), ("win32", None)):
        monkeypatch.setattr(sys, "platform", platform)
        n = make_aio()
        assert n.at_screen is want
        n.stop()


# ------------------------------------------------------------------- when
def test_the_first_look_comes_soon_after_the_start(aio, monkeypatch):
    """A moment for the desktop to see the new virtual device first - a move
    sent before that goes nowhere - but well before the displays' next look,
    as long as fifteen seconds in Lite. The desktop already running is no
    desktop starting: it does not cut that moment short."""
    aio.at_screen.running = frozenset({SOCKET})
    clock = run_looks(aio, monkeypatch, until=10.0)
    assert clock.steps == [aio.STEP_AFTER_S]
    assert aio.STEP_AFTER_S < aio._displays_every()


@pytest.mark.parametrize("every", [3.0, 15.0])          # the looks; in Lite
def test_a_desktop_starting_is_put_in_step_within_half_a_second(aio, monkeypatch, every):
    """A login: logind lists the session (the first look, 2 s in, leaves it),
    and its desktop starts at 3.2 s. GNOME has its pointer at its start then,
    and only later draws the desktop; the next look, at 5 s (17 s in Lite),
    could come after the person had moved the pointer, which would jump
    back. Seen within half a second instead - with logind asked again:
    cached, its answer could still be the login screen's."""
    aio.DISPLAYS_EVERY_S = every
    aio.at_screen.up = False

    def desktop_starts(t):
        if t >= 3.2 and not aio.at_screen.up:
            aio.at_screen.up = True
            aio.at_screen.running = frozenset({SOCKET})

    clock = run_looks(aio, monkeypatch, then=desktop_starts)
    assert clock.steps == [3.5]
    assert aio.at_screen.forgot == 1


def test_a_desktop_started_during_a_look_counts_too(aio, monkeypatch):
    """Against the last check, whenever it was: started while the displays
    were being looked at (2 s in), it is not taken for one already there -
    logind, asked from its cache, still said the login screen."""
    aio.at_screen.up = False
    aio.at_screen.now = None

    def look():
        if not aio.at_screen.up:
            aio.at_screen.up = True
            aio.at_screen.running = frozenset({SOCKET})

    def forget():
        aio.at_screen.now = person()

    aio.detect_desktop = look
    aio.at_screen.forget = forget
    clock = run_looks(aio, monkeypatch, until=10.0)
    assert clock.steps == [aio.STEP_AFTER_S + aio.DESKTOPS_EVERY_S]   # not at 5 s


def test_a_desktop_ending_is_no_start(aio, monkeypatch):
    """A logout: its socket goes. Nothing to put in step, nothing to ask."""
    aio.at_screen.running = frozenset({SOCKET})

    def logout(t):
        if t >= 3.2:
            aio.at_screen.running = frozenset()

    run_looks(aio, monkeypatch, then=logout, until=10.0)
    assert aio.at_screen.forgot == 0


class Broker:
    """The paste broker's part here: told that a desktop has started."""

    def __init__(self):
        self.revived = 0

    def revive(self):
        self.revived += 1


def test_a_desktop_starting_brings_the_signs_helper_back(aio, monkeypatch):
    """Seen on the AIO (2026-12-27): after a logout and a login no sign came
    by the pointer - the helper that draws it had gone with the old session.
    The broker is told as the new desktop starts, so one is there for the
    first copy."""
    aio.paste = Broker()
    aio.at_screen.up = False

    def desktop_starts(t):
        if t >= 3.2 and not aio.at_screen.up:
            aio.at_screen.up = True
            aio.at_screen.running = frozenset({SOCKET})

    run_looks(aio, monkeypatch, then=desktop_starts, until=10.0)
    assert aio.paste.revived == 1


def test_a_desktop_there_from_the_start_or_ending_brings_nothing(aio, monkeypatch):
    aio.paste = Broker()
    aio.at_screen.running = frozenset({SOCKET})

    def logout(t):
        if t >= 3.2:
            aio.at_screen.running = frozenset()

    run_looks(aio, monkeypatch, then=logout, until=10.0)
    assert aio.paste.revived == 0


def test_a_failing_directory_read_leaves_the_looks(aio, monkeypatch):
    aio.at_screen.running = OSError("no /run/user")
    clock = run_looks(aio, monkeypatch, until=10.0)
    assert clock.steps == [aio.STEP_AFTER_S]


# --------------------------------------------- the main monitor, on Linux
def test_xrandr_marks_the_main_monitor():
    text = ("Monitors: 2\n"
            " 0: +DP-1 1920/527x1080/296+0+0  DP-1\n"
            " 1: +*HDMI-1 1366/344x768/193+1920+148  HDMI-1\n")
    assert desktop.xrandr_primary(text) == (1920, 148, 1366, 768)
    assert desktop.xrandr_primary(text.replace("*", "")) is None
    # One made with --setmonitor has no "+" before its "*".
    assert desktop.xrandr_primary(" 0: *TV 1280/700x720/400+0+0  HDMI-2") == (0, 0, 1280, 720)


def test_the_desktop_on_linux_knows_its_main_monitor(monkeypatch):
    """Asked of xrandr inside the person's session, as the service does."""
    text = (" 0: +DP-1 1920/527x1080/296+0+0  DP-1\n"
            " 1: +*HDMI-1 1366/344x768/193+1920+0  HDMI-1\n")

    class Done:
        returncode, stdout = 0, text

    monkeypatch.setattr(session, "run", lambda *a, **k: Done())
    d = desktop._linux()
    assert (d.w, d.h, d.parts, d.primary) == (3286, 1080, tuple(TWO), TWO[1])


def test_the_main_monitor_is_kept_in_the_desktops_terms():
    d = desktop.from_monitors([(-1920, 0, 1920, 1080), (0, 0, 1366, 768)],
                              primary=(0, 0, 1366, 768))
    assert d.primary == (1920, 0, 1366, 768)
    # One monitor, or none of them: no main one to name.
    assert desktop.from_monitors([TWO[0]], primary=TWO[0]).primary == ()
    assert desktop.from_monitors(TWO, primary=(7, 7, 7, 7)).primary == ()


def test_another_main_monitor_is_kept_but_not_told(aio, monkeypatch):
    """A new main monitor changes no size: the group is not told, nor the
    pointer's edges moved, but the next desktop's start is worked out on
    it."""
    aio.desktop_now = desktop.from_monitors(TWO, primary=TWO[0])
    aio.detect_desktop = lambda: desktop.from_monitors(TWO, primary=TWO[1])
    told = []
    aio._displays_changed = told.append
    run_looks(aio, monkeypatch, until=2.5)
    assert told == []
    assert aio.desktop_now.primary == TWO[1]


# -------------------------------------------------- what logind and /run say
def test_the_session_is_known_by_its_id(monkeypatch):
    """The same person logging out and in again is a new session, with a new
    desktop and a pointer of its own: logind's id tells them apart."""
    said = {"show-seat": "5\n",
            "show-session": "Name=person\nUser=1000\nType=wayland\nClass=user\nDisplay=\n"}
    monkeypatch.setattr(session, "_loginctl", lambda *a: said[a[0]])
    monkeypatch.setitem(session._CACHE, "at", float("-inf"))
    monkeypatch.setitem(session._CACHE, "value", None)
    got = session.active()
    assert (got["id"], got["user"]) == ("5", "person")


def test_logind_is_asked_again_after_forget(monkeypatch):
    asked = []
    said = {"show-seat": "5\n",
            "show-session": "Name=person\nUser=1000\nType=wayland\nClass=user\nDisplay=\n"}

    def loginctl(*a):
        asked.append(a[0])
        return said[a[0]]

    monkeypatch.setattr(session, "_loginctl", loginctl)
    monkeypatch.setitem(session._CACHE, "at", time.monotonic())   # just asked...
    monkeypatch.setitem(session._CACHE, "value", None)            # ...the login screen
    assert session.active() is None and asked == []
    session.forget()
    assert session.active()["id"] == "5"
    assert asked == ["show-seat", "show-session"]


def test_a_wayland_desktop_has_started_once_its_socket_is_there(tmp_path):
    s = {"type": "wayland", "env": {"XDG_RUNTIME_DIR": str(tmp_path)}}
    assert session.desktop_up(s) is False
    (tmp_path / "wayland-0").write_text("")
    assert session.desktop_up(s) is True
    assert session.desktop_up({"type": "wayland", "env": {}}) is False
    assert session.desktop_up({"type": "x11", "env": {}}) is True     # no such sign


def test_the_desktops_running_are_the_peoples_sockets(tmp_path):
    """The login screen's own desktop (a system user's) is not counted, and
    each socket is told apart by its inode: one made again is another."""
    for uid in ("120", "1000", "1001"):
        (tmp_path / uid).mkdir()
    (tmp_path / "120" / "wayland-0").write_text("")      # the login screen's
    first = tmp_path / "1000" / "wayland-0"
    first.write_text("")

    def running():
        return {(os.path.basename(os.path.dirname(p)), ino)
                for p, ino in session.desktops(runtime=str(tmp_path))}

    assert running() == {("1000", os.stat(first).st_ino)}
    (tmp_path / "1001" / "wayland-0").write_text("")
    assert len(running()) == 2
