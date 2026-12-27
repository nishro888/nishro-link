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
# A call GTK marks deprecated fails here, not as a line among the warnings:
# four of them sat in CI's warnings, run after run, until 1.2.0. Only the
# calls made here and in link: on Python 3.14, PyGObject's own event glue
# (gi.events) touches asyncio calls deprecated there, and every test in the
# file failed on the AIO (2026-12-26) for code that is not ours.
pytestmark = pytest.mark.filterwarnings(
    r"error:.* is deprecated:DeprecationWarning:(link|test_dragpic_gtk)\b")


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
    # The monitors as GTK has them; on X11 they lie from 0, 0.
    display = Gdk.Display.get_default()
    areas = [display.get_monitor(i).get_geometry() for i in range(display.get_n_monitors())]
    assert w.get_position() == (0, 0)
    assert tuple(w.get_size()) == (max(a.x + a.width for a in areas),
                                   max(a.y + a.height for a in areas) - 1)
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


# --------------------------------------- the sign by the pointer (signs.py)
from link import signs                                          # noqa: E402


def test_the_sign_stands_at_the_arrows_tail_comes_in_and_goes():
    now = [100.0]
    sign = dragpic_gtk.Sign(Gdk, GLib, Gtk, clock=lambda: now[0])
    sign.handle({"t": "sign", "text": "Copied", "icon": "copy", "x": 300, "y": 200})
    settle(0.1)
    w = sign.window
    assert w is not None and w.get_visible()
    assert w.get_window_type() == Gtk.WindowType.POPUP and not w.get_accept_focus()
    assert w.get_position() == (300 + signs.TAIL[0], 200 + signs.TAIL[1])
    assert sign.label.get_text() == "Copied"
    now[0] += signs.IN_S + 0.1
    settle(0.1)
    assert abs(Gtk.Widget.get_opacity(w) - signs.OPACITY / 255) < 0.01
    now[0] += signs.HOLD_S + signs.OUT_S
    settle(0.1)
    assert not w.get_visible() and sign._timer is None, "gone, and its timer with it"
    sign.close()


def test_a_warning_has_its_own_colour_and_a_long_text_is_cut():
    sign = dragpic_gtk.Sign(Gdk, GLib, Gtk)
    sign.handle({"t": "sign", "text": "Not pasted", "icon": "warn", "x": 10, "y": 10})
    settle(0.1)
    assert sign.box.get_style_context().has_class("nl-warn")
    sign.handle({"t": "sign", "text": "x" * 200, "icon": "copy", "x": 10, "y": 10})
    settle(0.1)
    assert not sign.box.get_style_context().has_class("nl-warn")
    assert len(sign.label.get_text()) == 60
    sign.close()
    assert sign.window is None


def test_near_the_edge_of_the_screen_the_sign_stays_on_it():
    area = Gdk.Display.get_default().get_monitor(0).get_workarea()
    sign = dragpic_gtk.Sign(Gdk, GLib, Gtk)
    sign.handle({"t": "sign", "text": "Pasted from aio", "icon": "paste",
                 "x": area.x + area.width - 1, "y": area.y + area.height - 1})
    settle(0.1)
    x, y = sign.window.get_position()
    w, h = sign.window.get_size()
    assert x + w <= area.x + area.width and y + h <= area.y + area.height
    sign.close()


def test_after_a_long_sign_a_short_one_has_its_own_size():
    """Seen on the AIO (2026-12-26): after "Pasted from <a long name>", every
    later "Copied" and "Cut" was drawn as a dark bar three times the word,
    away from the arrow's tail - a GTK window grows to what it holds but never
    shrinks back, while the place was worked out for the word's own width.
    Whether the long one is still up or has gone."""
    sign = dragpic_gtk.Sign(Gdk, GLib, Gtk)
    sign.handle({"t": "sign", "text": "Copied", "icon": "copy", "x": 300, "y": 200})
    settle(0.1)
    short = tuple(sign.window.get_size())
    for gone in (False, True):
        sign.handle({"t": "sign", "text": "Pasted from a-computer-with-a-long-name",
                     "icon": "paste", "x": 300, "y": 200})
        settle(0.1)
        assert sign.window.get_size()[0] > short[0] * 2
        if gone:
            sign.hide()
            settle(0.1)
        sign.handle({"t": "sign", "text": "Copied", "icon": "copy", "x": 300, "y": 200})
        settle(0.1)
        assert tuple(sign.window.get_size()) == short, "the word's own size"
        assert sign.window.get_position() == (300 + signs.TAIL[0], 200 + signs.TAIL[1])
    sign.close()
