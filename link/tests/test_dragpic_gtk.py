"""The drag picture on Linux (dragpic_gtk): files another computer is
dragging, drawn as GNOME draws a drag, in a popup of the X11 kind that
stands where the pointer is said to be. Needs GTK 3 and a display - CI's
old-system containers have both, under xvfb; skipped where either is
missing. Whether GNOME itself shows it above everything is a question for
the real desktop (TESTLOG)."""
import os
import sys
import time

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("Linux only", allow_module_level=True)
os.environ.setdefault("GDK_BACKEND", "x11")
try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gio, GLib, Gtk
except (ImportError, ValueError):
    pytest.skip("no GTK 3 here", allow_module_level=True)
if not Gtk.init_check(sys.argv)[0]:
    pytest.skip("no display", allow_module_level=True)

from link import dragpic_gtk                                    # noqa: E402

HALF = dragpic_gtk.ICON_PX // 2


def settle(seconds=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def test_it_stands_where_the_pointer_is_follows_it_and_goes():
    pic = dragpic_gtk.Picture(Gdk, Gio, Gtk)
    pic.handle({"t": "at", "x": 300, "y": 200})
    pic.handle({"t": "picture", "info": {"n": 3, "names": ["a.pdf", "Album", "b.txt"],
                                         "dirs": [False, True, False]}})
    settle()
    w = pic.window
    assert w is not None and w.get_visible()
    assert w.get_window_type() == Gtk.WindowType.POPUP, "placed where it says"
    assert not w.get_accept_focus()
    assert w.get_position() == (300 - HALF, 200 - HALF), "the pointer on the icon's middle"
    pic.handle({"t": "at", "x": 500, "y": 410})
    settle()
    assert w.get_position() == (500 - HALF, 410 - HALF)
    pic.handle({"t": "picture", "info": None})
    settle()
    assert pic.window is None


def test_one_file_has_no_count_and_a_name_nothing_knows_still_a_picture():
    pic = dragpic_gtk.Picture(Gdk, Gio, Gtk)
    for info in ({"n": 1, "names": ["report.zzqq9"], "dirs": [False]},
                 {"n": 2, "names": [], "dirs": []}):
        pic.handle({"t": "picture", "info": info})
        settle(0.2)
        labels = []

        def walk(widget):
            if isinstance(widget, Gtk.Label):
                labels.append(widget.get_text())
            if isinstance(widget, Gtk.Container):
                widget.foreach(walk)
        walk(pic.window)
        assert ("Copy to " + dragpic_gtk.files.FOLDER) in labels
        assert ("2" in labels) == (info["n"] == 2)
    pic.handle({"t": "picture", "info": None})


# ================================================================ the pad
def pad_window(told):
    if Gdk.Screen.get_default().get_rgba_visual() is None:
        pytest.skip("no see-through windows on this display")
    pad = dragpic_gtk.Pad(Gdk, GLib, Gtk, told.append)
    pad.handle({"t": "pad", "on": True, "at": "parked", "x": 300, "y": 200, "gen": 3})
    settle()
    return pad


def test_the_pad_lies_over_the_screen_says_it_is_up_and_goes():
    """Files dragged from here: the pad lies over the whole screen, so a
    drop cannot land beside it - one pixel short of it, or GNOME takes it
    for a full-screen window and hides its top bar."""
    told = []
    pad = pad_window(told)
    w = pad.window
    assert w is not None and w.get_visible()
    assert w.get_window_type() == Gtk.WindowType.POPUP and not w.get_accept_focus()
    screen = w.get_screen()
    assert w.get_position() == (0, 0)
    assert tuple(w.get_size()) == (screen.get_width(), screen.get_height() - 1)
    assert told and told[0] == {"t": "pad_up", "gen": 3}, "said once it is there"
    pad.handle({"t": "pad", "on": False, "linger": False})
    settle(0.2)
    assert not w.get_visible() and pad.window is w, "hidden, kept for the next drag"
    pad.handle({"t": "pad", "on": True, "gen": 4})
    settle()
    assert pad.window is w and w.get_visible(), "the same window shown again"
    assert told[-1] == {"t": "pad_up", "gen": 4}
    pad.close()


def test_a_click_on_the_pad_takes_it_away():
    """A click is someone using this screen, not a drag: the pad, which
    nobody sees, must not stand in their way."""
    told = []
    pad = pad_window(told)
    pad.window.emit("button-press-event", Gdk.Event.new(Gdk.EventType.BUTTON_PRESS))
    settle(0.2)
    assert not pad.window.get_visible() and not pad.showing
    pad.close()
