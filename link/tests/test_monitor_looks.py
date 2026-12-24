"""On Linux the monitors are asked when there is a sign that they may have
changed, not every three seconds (Node._watch_displays).

Seen on the AIO (2026-12-24): each look runs xrandr as the person, through
runuser, and each runuser writes a session opened and closed to the journal
- every three seconds, about 2,400 lines an hour, and a program started each
time. Now small files are read every half second instead (desktop.signs: the
kernel's connectors, a change kept in GNOME's Settings): the monitors are
asked at once when they change, at the usual pace while the desktop settles,
and otherwise only twice a minute, for what no sign shows.
"""
import os
import sys
import time

import pytest

from link import desktop, features
from link import node as node_module

from test_pointer_start import SOCKET, Sessions, make_aio, person

ONE = desktop.from_monitors([(0, 0, 1920, 1080)])
TWO = desktop.from_monitors([(0, 0, 1920, 1080), (1920, 0, 1366, 768)])


@pytest.fixture
def aio():
    n = make_aio()
    n.at_screen = Sessions(person())
    n.desktop_now = ONE
    yield n
    n.stop()


class Run:
    """The displays' thread on a clock of its own - sleep moves it on at
    once - until `until`. `signs(t)` is what the small files say at t,
    `shown(t)` the monitors a look finds; `looks` are when one was made."""

    def __init__(self, n, monkeypatch, signs=None, shown=lambda t: ONE, until=100.0,
                 then=lambda t: None):
        self.t = 0.0
        self.n, self.until, self.then = n, until, then
        self.looks = []

        def look():
            self.looks.append(self.t)
            return shown(self.t)

        n.detect_desktop = look
        if signs is not None:
            n.monitor_signs = lambda: signs(self.t)
        monkeypatch.setattr(node_module, "time", self)
        n._watch_displays()

    def __getattr__(self, name):
        return getattr(time, name)

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s
        self.then(self.t)
        if self.t >= self.until:
            self.n._stop = True


def gaps(looks):
    return [b - a for a, b in zip(looks, looks[1:])]


# ------------------------------------------------------------ how often
def test_with_no_sign_the_monitors_are_asked_twice_a_minute(aio, monkeypatch):
    """Not every three seconds: each look a program, and on the AIO two
    lines in the journal."""
    run = Run(aio, monkeypatch, signs=lambda t: "the same")
    assert run.looks == [2.0, 32.0, 62.0, 92.0]


def test_a_monitor_plugged_in_is_asked_about_within_half_a_second(aio, monkeypatch):
    """Plugged in at 40.2 s: the kernel's connector says so, the monitors are
    asked at the next check, then at the usual pace while the desktop sets
    the new arrangement up - and twice a minute again after."""
    run = Run(aio, monkeypatch, until=100.0,
              signs=lambda t: "one" if t < 40.2 else "two",
              shown=lambda t: ONE if t < 40.2 else TWO)
    assert run.looks == [2.0, 32.0, 40.5, 43.5, 46.5, 49.5, 52.5, 82.5]
    assert aio.desktop_now == TWO                     # and the group told


def test_signs_that_keep_coming_ask_no_more_often_than_the_usual_pace(aio, monkeypatch):
    """A connector that flickers, or a desktop rewriting its settings: never
    more looks than before."""
    run = Run(aio, monkeypatch, signs=lambda t: t, until=60.0)
    assert min(gaps(run.looks)) >= aio._displays_every()
    assert run.looks[0] == aio.STEP_AFTER_S


def test_a_sign_before_the_first_look_waits_for_it_and_still_counts(aio, monkeypatch):
    """The first look waits STEP_AFTER_S, for the desktop to have seen the
    new virtual device: a move sent before that goes nowhere. The sign still
    counts: by then the desktop may not have set the new arrangement up."""
    run = Run(aio, monkeypatch, signs=lambda t: "one" if t < 1.0 else "two", until=20.0)
    assert run.looks == [2.0, 5.0, 8.0, 11.0]


def test_a_change_a_look_finds_is_a_sign_too(aio, monkeypatch):
    """Changed where no sign shows (another desktop's settings): found at a
    quiet look, and asked again at the usual pace while it settles."""
    run = Run(aio, monkeypatch, signs=lambda t: "the same", until=80.0,
              shown=lambda t: ONE if t < 30.0 else TWO)
    assert run.looks == [2.0, 32.0, 35.0, 38.0, 41.0, 44.0, 74.0]


def test_a_desktop_just_started_is_watched_as_it_sets_itself_up(aio, monkeypatch):
    """A login: GNOME sets the person's own arrangement up as their desktop
    starts, and no sign shows it (monitors.xml is read then, not written) -
    so the usual pace for a while after, as after a sign."""
    def then(t):
        if t >= 40.2:
            aio.at_screen.running = frozenset({SOCKET})

    run = Run(aio, monkeypatch, signs=lambda t: "the same", then=then, until=100.0)
    assert run.looks == [2.0, 32.0, 40.5, 43.5, 46.5, 49.5, 52.5, 82.5]


def test_without_signs_the_monitors_are_asked_at_the_usual_pace(aio, monkeypatch):
    """Windows, where a look costs a millisecond and no program: as before."""
    run = Run(aio, monkeypatch, until=12.0)
    assert run.looks == [2.0, 5.0, 8.0, 11.0]


def test_in_lite_a_change_waits_for_lites_pace_and_quiet_is_quieter(aio, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    aio.limits = features.LIMITS[features.LITE]
    run = Run(aio, monkeypatch, until=160.0,
              signs=lambda t: "one" if t < 70.2 else "two",
              shown=lambda t: ONE if t < 70.2 else TWO)
    assert run.looks == [2.0, 62.0, 77.0, 92.0, 152.0]


def test_lite_looks_less_often_than_full_in_both_paces():
    full, lite = features.LIMITS[features.FULL], features.LIMITS[features.LITE]
    assert lite.displays_s > full.displays_s
    assert lite.displays_quiet_s > full.displays_quiet_s
    for mode in (full, lite):                      # quiet is the slower of the two
        assert mode.displays_quiet_s > mode.displays_s


def test_a_failing_sign_is_no_sign(aio, monkeypatch):
    def broken(t):
        raise OSError("no /sys here")

    run = Run(aio, monkeypatch, signs=broken, until=70.0)
    assert run.looks == [2.0, 32.0, 62.0]


def test_the_signs_are_read_without_the_session_module_too(aio, monkeypatch):
    """Read every half second wherever they are set, not only where a
    desktop starting is watched for as well."""
    aio.at_screen = None
    run = Run(aio, monkeypatch, until=60.0,
              signs=lambda t: "one" if t < 40.2 else "two")
    assert 40.5 in run.looks


# ------------------------------------------------------------ the signs
@pytest.fixture
def machine(tmp_path):
    """/sys/class/drm with two connectors, /run/user with the login screen's
    and a person's, and the person's home."""
    drm = tmp_path / "drm"
    for name, status, enabled in (("card1-eDP-1", "connected", "enabled"),
                                  ("card1-HDMI-A-1", "disconnected", "disabled")):
        (drm / name).mkdir(parents=True)
        (drm / name / "status").write_text(status + "\n")
        (drm / name / "enabled").write_text(enabled + "\n")
    (drm / "card1").mkdir()                          # the card itself, no connector
    run = tmp_path / "run"
    (run / "120").mkdir(parents=True)                # the login screen's
    (run / "1000").mkdir()
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)

    def signs():
        return desktop.signs(drm=str(drm / "card*-*"), runtime=str(run),
                             home_of=lambda uid: str(home))

    signs.drm, signs.home = drm, home
    return signs


def test_the_signs_stay_the_same_while_nothing_changes(machine):
    assert machine() == machine()


def test_a_monitor_plugged_in_changes_the_signs(machine):
    before = machine()
    (machine.drm / "card1-HDMI-A-1" / "status").write_text("connected\n")
    plugged = machine()
    (machine.drm / "card1-HDMI-A-1" / "enabled").write_text("enabled\n")
    assert before != plugged != machine()             # and the desktop using it


def test_a_change_kept_in_gnomes_settings_changes_the_signs(machine):
    saved = machine.home / ".config" / "monitors.xml"
    saved.write_text("<monitors/>")
    os.utime(saved, ns=(1_000_000_000, 1_000_000_000))
    before = machine()
    os.utime(saved, ns=(2_000_000_000, 2_000_000_000))
    assert machine() != before


def test_the_signs_are_the_connectors_and_the_people_logged_in(machine):
    kernel, kept = machine()
    assert [row[0] for row in kernel] == ["card1-HDMI-A-1", "card1-eDP-1"]
    assert kept == ((1000, None),)                   # nothing kept yet; not the greeter's


def test_a_file_that_cannot_be_read_is_no_failure(machine, tmp_path):
    (machine.drm / "card1-eDP-1" / "enabled").unlink()
    kernel, _ = machine()
    assert ("card1-eDP-1", "connected", None) in kernel

    def nobody(uid):
        raise KeyError(uid)

    run = tmp_path / "run"
    assert desktop.signs(drm=str(machine.drm / "card*-*"), runtime=str(run),
                         home_of=nobody)[1] == ((1000, None),)


def test_a_persons_home_is_asked_of_the_system_once(machine, tmp_path, monkeypatch):
    """Twice a second, every second: the answer is kept, as a home stays put
    (and where people's accounts are on a server, each question is one)."""
    asked = []

    class Pwd:
        @staticmethod
        def getpwuid(uid):
            asked.append(uid)
            return type("Entry", (), {"pw_dir": str(machine.home)})

    monkeypatch.setitem(sys.modules, "pwd", Pwd)
    monkeypatch.setattr(desktop, "_HOMES", {})
    saved = machine.home / ".config" / "monitors.xml"
    saved.write_text("<monitors/>")
    for _ in range(3):
        _, kept = desktop.signs(drm=str(machine.drm / "card*-*"),
                                runtime=str(tmp_path / "run"))
    assert kept == ((1000, saved.stat().st_mtime_ns),)
    assert asked == [1000]


def test_the_signs_can_be_read_on_this_computer():
    """Whatever it is: on Windows nothing to read, which is no failure."""
    kernel, kept = desktop.signs()
    assert isinstance(kernel, tuple) and isinstance(kept, tuple)
