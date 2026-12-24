"""The drop pad on Linux (dragpic_gtk.Pad): what it does with a drag of
files resting on it and dropped on it. GTK's part is played here by
stand-ins, so this runs anywhere; the real window is in test_dragpic_gtk
(Linux with a display) and on the AIO."""
from link import dragpic_gtk


class FakeGLib:
    def __init__(self):
        self.timers, self.idle, self.next = {}, [], 1

    def timeout_add(self, ms, fn):
        self.next += 1
        self.timers[self.next] = (ms, fn)
        return self.next

    def source_remove(self, source):
        assert source in self.timers, "a source removed twice (GLib warns)"
        del self.timers[source]

    def idle_add(self, fn):
        self.idle.append(fn)

    def fire(self, ms):
        """Run the timers set for `ms`, as GLib would once that has passed."""
        for source, (when, fn) in list(self.timers.items()):
            if when == ms and source in self.timers:
                del self.timers[source]
                fn()

    def run_idle(self):
        while self.idle:
            self.idle.pop(0)()


class FakeGtk:
    def __init__(self):
        self.finished = []

    def drag_finish(self, ctx, ok, delete, t):
        self.finished.append((ok, delete))


class FakeGdk:
    class Atom:
        @staticmethod
        def intern(name, only_if_exists):
            return name


class Area:
    def __init__(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height


class Monitor:
    def __init__(self, *area):
        self.area = Area(*area)

    def get_geometry(self):
        return self.area


class Display:
    """Gdk.Display as the pad asks it: its monitors, where they are."""

    def __init__(self, *areas):
        self.monitors = [Monitor(*a) for a in areas]

    def get_n_monitors(self):
        return len(self.monitors)

    def get_monitor(self, i):
        return self.monitors[i]


class Window:
    def __init__(self, monitors=None):
        self.asked = 0
        self.destroyed = False
        self.mapped = False
        self.maps = 0
        self.size = None
        self.at = None
        self.display = Display(*([(0, 0, 1920, 1080)] if monitors is None else monitors))

    def drag_get_data(self, ctx, atom, t):
        assert atom == "text/uri-list"
        self.asked += 1

    def get_display(self):
        return self.display

    def move(self, x, y):
        self.at = (x, y)

    def set_size_request(self, w, h):
        self.size = (w, h)

    def show_all(self):
        self.mapped = True
        self.maps += 1

    def hide(self):
        self.mapped = False

    def destroy(self):
        self.destroyed = True


class Data:
    def __init__(self, uris):
        self.uris = uris

    def get_uris(self):
        return self.uris


URIS = ["file:///home/p/My%20Letter.docx", "file:///home/p/Album",
        "https://example.com/page", "file://otherhost/x"]
PATHS = ["/home/p/My Letter.docx", "/home/p/Album"]


def pad_up(gen=1, monitors=None):
    """A pad with its window made (the real one: test_dragpic_gtk), shown
    for showing `gen` - on one monitor of 1920 x 1080 unless told."""
    told, glib, gtk = [], FakeGLib(), FakeGtk()
    pad = dragpic_gtk.Pad(FakeGdk, glib, gtk, told.append)
    pad.window = w = Window(monitors)
    pad.handle({"t": "pad", "on": True, "gen": gen})
    return pad, w, told, glib, gtk


def test_only_files_on_this_computer_are_taken_from_a_drag():
    assert dragpic_gtk.local_paths(URIS) == PATHS
    assert dragpic_gtk.local_paths(["file://localhost/tmp/a"]) == ["/tmp/a"]
    assert dragpic_gtk.local_paths(None) == []


def test_shown_it_covers_the_screen_but_one_row():
    pad, w, told, glib, gtk = pad_up()
    assert w.mapped and w.at == (0, 0)
    assert w.size == (1920, 1079), "a full-screen window hides GNOME's top bar"


def test_it_covers_every_monitor_where_they_are():
    """Two monitors side by side, the second shorter and lower: the pad
    lies over the box around both, as the screen's size used to say."""
    pad, w, told, glib, gtk = pad_up(monitors=[(0, 0, 1920, 1080), (1920, 312, 1366, 768)])
    assert (w.at, w.size) == ((0, 0), (3286, 1079))


def test_monitors_away_from_the_corner_are_covered_from_where_they_start():
    pad, w, told, glib, gtk = pad_up(monitors=[(1366, 0, 1920, 1080), (0, 200, 1366, 768)])
    assert (w.at, w.size) == ((0, 0), (3286, 1079))
    pad, w, told, glib, gtk = pad_up(monitors=[(100, 50, 800, 600)])
    assert (w.at, w.size) == ((100, 50), (800, 599))


def test_with_no_monitor_it_covers_next_to_nothing():
    pad, w, told, glib, gtk = pad_up(monitors=[])
    assert w.at == (0, 0) and w.size == (1, 1)


def test_what_is_dragged_is_read_while_it_moves_once_and_said():
    """For the picture over there: names before any drop."""
    pad, w, told, glib, gtk = pad_up()
    pad._motion(w, None, 10, 10, 1)
    pad._motion(w, None, 12, 10, 2)
    assert w.asked == 1, "asked once a drag, not at every movement"
    pad._received(w, None, 12, 10, Data(URIS), 0, 2)
    assert told == [{"t": "dragging", "paths": PATHS, "gen": 1}]
    assert gtk.finished == [], "nothing finished while it moves"


def test_a_drop_is_taken_as_a_copy_said_and_the_pad_goes():
    pad, w, told, glib, gtk = pad_up()
    pad._motion(w, None, 10, 10, 1)
    pad._received(w, None, 10, 10, Data(URIS), 0, 1)
    assert pad._drop(w, None, 10, 10, 3) is True
    assert w.asked == 2
    pad._received(w, None, 10, 10, Data(URIS), 0, 3)
    assert gtk.finished == [(True, False)], "done, and nothing deleted: a copy"
    assert told[-1] == {"t": "dropped", "paths": PATHS, "gen": 1}
    assert w.mapped, "not inside GTK's own call"
    glib.run_idle()
    assert not w.mapped and not pad.showing
    assert pad.window is w and not w.destroyed, "hidden, kept for the next drag"


def test_a_list_asked_for_while_moving_and_answered_after_the_drop_is_not_news():
    """Dropped the moment it arrived: the first answer serves the drop, and
    the late one must not tell the other computer the drag is back."""
    pad, w, told, glib, gtk = pad_up()
    pad._motion(w, None, 10, 10, 1)            # asked, answer still coming
    pad._drop(w, None, 10, 10, 2)              # asked again
    pad._received(w, None, 10, 10, Data(URIS), 0, 1)
    pad._received(w, None, 10, 10, Data(URIS), 0, 2)
    assert [m["t"] for m in told] == ["dropped"]
    assert gtk.finished == [(True, False)]


def test_a_drag_that_leaves_the_pad_is_said_to_have_left_after_a_moment():
    pad, w, told, glib, gtk = pad_up()
    pad._motion(w, None, 10, 10, 1)
    pad._left(w, None, 2)
    assert told == []
    pad._motion(w, None, 11, 10, 3)            # back at once: it never left
    glib.fire(dragpic_gtk.LEAVE_MS)
    assert told == []
    pad._left(w, None, 4)
    glib.fire(dragpic_gtk.LEAVE_MS)
    assert told == [{"t": "drag_left", "paths": [], "gen": 1}]
    pad._motion(w, None, 10, 10, 5)
    assert w.asked == 2, "a new visit: asked again"


def test_leaving_to_drop_is_not_leaving():
    """GTK says a drag left just before it drops."""
    pad, w, told, glib, gtk = pad_up()
    pad._motion(w, None, 10, 10, 1)
    pad._left(w, None, 2)
    pad._drop(w, None, 10, 10, 3)
    glib.fire(dragpic_gtk.LEAVE_MS)
    pad._received(w, None, 10, 10, Data(URIS), 0, 3)
    assert [m["t"] for m in told] == ["dropped"]


def test_down_now_or_after_a_moment_for_a_drop_still_coming():
    pad, w, told, glib, gtk = pad_up()
    pad.handle({"t": "pad", "on": False, "linger": True})
    assert w.mapped and pad.showing, "the release's drop may still come"
    glib.fire(dragpic_gtk.PAD_LINGER_MS)
    assert not w.mapped and not pad.showing
    pad, w, told, glib, gtk = pad_up()
    pad.handle({"t": "pad", "on": False, "linger": False})
    assert not w.mapped and not pad.showing, "come home: at once"
    assert glib.timers == {}, "nothing left to run"


def test_up_is_said_for_its_showing_and_only_while_it_is_shown():
    pad, w, told, glib, gtk = pad_up(gen=4)
    pad._up()                                  # mapped (map-event)
    glib.fire(dragpic_gtk.UP_AFTER_MS)
    assert told == [{"t": "pad_up", "gen": 4}]
    pad._up()
    pad.handle({"t": "pad", "on": False, "linger": False})
    glib.fire(dragpic_gtk.UP_AFTER_MS)
    assert told == [{"t": "pad_up", "gen": 4}], "hidden before it was said: not said"


def test_shown_again_it_is_the_same_window_for_a_new_showing():
    """A drag over, home, and over again: the window GNOME was handing it
    to stays the same one, and the new showing starts afresh."""
    pad, w, told, glib, gtk = pad_up(gen=1)
    pad._motion(w, None, 10, 10, 1)
    pad.handle({"t": "pad", "on": False, "linger": False})     # home, held
    pad.handle({"t": "pad", "on": True, "gen": 2})             # over again
    assert pad.window is w and w.mapped and w.maps == 2 and not w.destroyed
    pad._motion(w, None, 10, 10, 2)
    assert w.asked == 2, "asked again: a new showing"
    pad._received(w, None, 10, 10, Data(URIS), 0, 2)
    assert told[-1] == {"t": "dragging", "paths": PATHS, "gen": 2}


def test_asked_up_while_still_up_says_so_for_the_new_showing():
    """Let go of over there and grabbed again within the linger: up already,
    so "up" is said again at once, with the new number."""
    pad, w, told, glib, gtk = pad_up(gen=1)
    pad.handle({"t": "pad", "on": False, "linger": True})
    pad.handle({"t": "pad", "on": True, "gen": 2})
    assert w.maps == 1 and dragpic_gtk.PAD_LINGER_MS not in [t for t, _ in glib.timers.values()]
    glib.fire(dragpic_gtk.UP_AFTER_MS)
    assert told == [{"t": "pad_up", "gen": 2}]


def test_a_leave_seen_as_it_is_hidden_is_not_said():
    pad, w, told, glib, gtk = pad_up(gen=1)
    pad._motion(w, None, 10, 10, 1)
    w.hide = lambda: pad._left(w, None, 2)     # GTK may say a drag left as it unmaps
    pad.handle({"t": "pad", "on": False, "linger": False})
    pad.window = w = Window()
    pad.handle({"t": "pad", "on": True, "gen": 2})
    glib.fire(dragpic_gtk.LEAVE_MS)
    assert [m["t"] for m in told] == [], "no word of a leave, least of all for the new showing"


def test_a_pad_never_stays_up_for_ever():
    pad, w, told, glib, gtk = pad_up()
    glib.fire(dragpic_gtk.PAD_MOST_MS)
    assert not w.mapped and not pad.showing
    assert glib.timers == {}
