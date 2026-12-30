"""A paste's progress in a window, with Cancel (progress_tk: Linux's paste
helper shows it). Asked for (2026-12-30): "a proper window with proper view
there, and can be cancelled there by choosing close button or close it".
What it says needs no Tk (Shown); the windows are driven against a real Tk,
on a clock of the test's own.
"""
import os
import sys

import pytest

from link import progress_tk, ui_kit, ui_theme, ui_tk
from link.progress_tk import Shown, short, time_left

MB = 1024 * 1024


def told(shown, n, of=1_000_000, now=0.0, who="laptop", name="big.iso"):
    shown.told({"n": n, "of": of, "who": who, "name": name}, now)


# ------------------------------------------------------------ what it says
def test_it_says_who_it_comes_from_what_and_how_far():
    s = Shown(7, 0.0)
    assert s.share() == 0, "nothing told yet"
    told(s, 0)
    assert (s.heading(), s.what, s.share()) == ("Pasting from laptop", "big.iso", 0)
    told(s, 456_000, now=0.5)
    assert s.share() == 45
    told(s, 1_000_000, now=1.0)
    assert s.share() == 99, "at 100 the paste is done and its window gone"
    told(s, 5, of=0, now=1.1)
    assert s.share() == 0, "a size not known: nothing to divide by"


def test_it_says_how_much_of_how_much():
    s = Shown(1, 0.0)
    told(s, 412 * MB, of=916 * MB)
    assert s.detail(0.0) == "412 MB of 916 MB"
    told(s, 917 * MB, of=916 * MB)
    assert s.detail(0.0) == "916 MB of 916 MB", "never more than all of it"


def test_the_time_left_comes_once_the_speed_has_been_seen():
    s = Shown(1, 0.0)
    told(s, 0, of=100 * MB, now=0.0)
    told(s, MB, of=100 * MB, now=1.0)
    assert s.left(1.0) == "", "not before RATE_MIN_S"
    told(s, 2 * MB, of=100 * MB, now=2.0)           # 1 MB a second, 98 MB to come
    assert s.left(2.0) == "about 2 min left"
    assert s.detail(2.0) == "2 MB of 100 MB  \u00b7  about 2 min left"


def test_the_speed_is_the_recent_one():
    s = Shown(1, 0.0)
    for t in range(11):                             # 1 MB a second for 10 s
        told(s, t * MB, of=1000 * MB, now=float(t))
    for t in range(11, 21):                         # then 4 MB a second
        told(s, (10 + 4 * (t - 10)) * MB, of=1000 * MB, now=float(t))
    left = (1000 - 50) / 4                          # at 4 MB a second, not the average
    assert s.left(20.0) == time_left(left)


def test_the_time_left_reads_as_people_say_it():
    assert time_left(3) == "a few seconds left"
    assert time_left(23) == "about 25 s left"
    assert time_left(70) == "about 1 min left"
    assert time_left(150) == "about 3 min left"
    assert time_left(3600) == "about 1 h left"
    assert time_left(3900) == "about 1 h 5 min left"


def test_a_long_name_is_cut_in_the_middle_and_keeps_its_end():
    name = "a" * 60 + ".mkv"
    cut = short(name)
    assert len(cut) == progress_tk.NAME_MOST and cut.endswith(".mkv") and "\u2026" in cut
    assert short("big.iso") == "big.iso"
    s = Shown(1, 0.0)
    told(s, 0, who="x" * 100)
    assert s.heading() == "Pasting from " + "x" * 40


# ------------------------------------------------------------- the windows
needs_display = pytest.mark.skipif(
    sys.platform != "win32" and not (os.environ.get("DISPLAY")
                                     or os.environ.get("WAYLAND_DISPLAY")),
    reason="no display for Tk")


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def windows(tk_session):
    said, logged, clock = [], [], Clock()
    w = progress_tk.Windows(tk_session, said.append, logged.append, clock=clock)
    w.said, w.logged, w.now = said, logged, clock
    try:
        yield w
    finally:
        w.close()
        tk_session.update()


def progress(windows, seq=3, n=0, of=1_000_000):
    windows.told({"t": "progress", "seq": seq, "n": n, "of": of, "who": "laptop",
                  "name": "big.iso"})


def shown_window(windows, seq=3, n=450_000):
    progress(windows, seq=seq)
    windows.now.t += progress_tk.SHOW_S
    progress(windows, seq=seq, n=n)
    windows.tick()
    return windows.open[seq]


@needs_display
def test_a_quick_paste_shows_no_window(windows):
    progress(windows)
    windows.tick()
    windows.now.t += progress_tk.SHOW_S / 2
    windows.tick()
    assert windows.open == {}
    windows.told({"t": "done", "seq": 3})
    windows.now.t += progress_tk.SHOW_S
    windows.tick()
    assert windows.open == {} and windows.shown == {}


@needs_display
def test_a_paste_going_on_has_a_window_saying_how_far(windows, tk_session):
    w = shown_window(windows)
    tk_session.update()
    assert w.top.winfo_exists() and w.top.title() == "Nishro Link"
    assert w.heading.cget("text") == "Pasting from laptop"
    assert w.what.cget("text") == "big.iso"
    assert w.share.cget("text") == "45%" and float(w.bar.cget("value")) == 45
    assert w.detail.cget("text") == "439 KB of 977 KB"
    assert isinstance(w.button, ui_kit.Button) and w.button.cget("text") == "Cancel"
    progress(windows, n=900_000)
    windows.tick()
    assert w.share.cget("text") == "90%" and float(w.bar.cget("value")) == 90
    windows.told({"t": "done", "seq": 3})
    assert not w.top.winfo_exists()
    assert windows.open == {} and windows.said == []


@needs_display
def test_it_is_drawn_in_nishro_links_own_look(windows):
    w = shown_window(windows)
    C = ui_theme.palette()
    assert str(w.top.cget("bg")) == C["bg"]
    assert str(w.heading.cget("fg")) == C["ink"] and str(w.what.cget("fg")) == C["dim"]
    assert w.top.winfo_class() == progress_tk.WM_CLASS == ui_tk.WM_CLASS.capitalize(), \
        "the main window's class: the dock shows Nishro Link's name and icon"


@needs_display
def test_cancel_says_so_and_the_window_goes(windows):
    w = shown_window(windows)
    w.button.invoke()
    assert windows.said == [{"t": "cancel", "seq": 3}]
    assert not w.top.winfo_exists() and windows.open == {} and windows.shown == {}
    windows.told({"t": "failed", "seq": 3, "why": "the paste was cancelled"})
    progress(windows, n=500_000)                    # one already on its way
    windows.now.t += progress_tk.SHOW_S / 2
    windows.tick()
    assert windows.said == [{"t": "cancel", "seq": 3}], "said once"


@needs_display
def test_its_close_button_is_cancel_too(windows):
    w = shown_window(windows)
    w.top.tk.call(w.top.protocol("WM_DELETE_WINDOW"))
    assert windows.said == [{"t": "cancel", "seq": 3}]
    assert not w.top.winfo_exists()


@needs_display
def test_a_paste_that_fails_takes_its_window_with_it(windows):
    w = shown_window(windows)
    windows.told({"t": "failed", "seq": 3, "why": "the connection dropped"})
    assert not w.top.winfo_exists() and windows.said == []


@needs_display
def test_two_pastes_have_a_window_each_one_beside_the_other(windows, tk_session):
    a = shown_window(windows, seq=3)
    b = shown_window(windows, seq=4)
    tk_session.update()
    assert a is not b and a.top.winfo_exists() and b.top.winfo_exists()
    assert (b.top.winfo_x(), b.top.winfo_y()) != (a.top.winfo_x(), a.top.winfo_y())
    b.button.invoke()
    assert windows.said == [{"t": "cancel", "seq": 4}] and a.top.winfo_exists()


@needs_display
def test_a_window_that_cannot_be_shown_is_said_once_and_the_paste_goes_on(
        windows, monkeypatch):
    def cannot(*a, **k):
        raise RuntimeError("no display")
    monkeypatch.setattr(progress_tk, "Window", cannot)
    progress(windows)
    windows.now.t += progress_tk.SHOW_S
    for n in (100, 200, 300):
        progress(windows, n=n)
        windows.tick()
    assert len(windows.logged) == 1 and "could not be shown" in windows.logged[0]
    assert windows.open == {3: None}
    windows.told({"t": "done", "seq": 3})
    assert windows.open == {} and windows.shown == {}
