"""The drag helper on Linux: the drag picture, and the drop pad.

The picture: files another computer is dragging, shown
following this computer's pointer as GNOME draws a drag - the icons Files
shows for them, a count when there are several, and where they are going.

Asked for: "a normal dragging scene ... the source pc shows it but the
destination pc should also show that." The drag itself stays on the
computer it began on; this is its picture here. Letting go copies the
files into Nishro Link Files, whatever is under the pointer, so a label
under the icons says so.

Under Wayland only the compositor may put a window where it likes, draw
over everything, or know where the pointer is. A window of the X11 kind,
through XWayland, may still stand where it says, above the rest - a popup,
as menus and tooltips are. So this is GTK 3 on X11 with a see-through
background, and it is told where the pointer is (Node._picture_moved, by
way of paste_tk). It has a process of its own, started by the paste helper
at the first drag pictured here - Tk and GTK in one process would be two
toolkits on one display, each wanting its own loop - and is told what to
do one JSON line at a time on its standard input. It ends when that closes.

The pad (Pad): files dragged from here in Files, over the edge, let go of
on another computer, go to that computer's folder. While the pointer is
over there with the button held here, a window nobody sees lies over the
screen, and the pointer is put on it and held there (Node.pad_ready); a
drag of files rests on it - GNOME hands Files' drag to an X11 window
through XWayland - and what is dragged is read at once, for the picture
over there. Letting go, seen here because the mouse is left with the
desktop meanwhile, drops them on it, as a copy: nothing is taken from
here. What it learns goes back one JSON line at a time on its standard
output - the pad is up, what is dragged, dropped, or gone - each with the
number the service gave the showing it is about.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.parse

from . import files, signs

PAD_LINGER_MS = 1500            # the pad stays this long after "down", for a drop still coming
LEAVE_MS = 400                  # off the pad this long, a drag has left it (it leaves to drop, too)
UP_AFTER_MS = 50                # "up" said this long after it is shown, so it is there to take the pointer
# And never up longer than this: a pad nobody sees must not stay. The node
# takes it down when its drag ends; this is for a node that never says so -
# long, because a drag still held over there needs it under its release.
PAD_MOST_MS = 15 * 60_000

ICON_PX = 64                    # each icon
STACK_PX = 7                    # how far each of a stack sits from the one before
MOST = 3                        # icons stacked, at most
LABEL_X = 14                    # the label, right of the pointer
ICON_OPACITY = 0.8

CSS = b"""
window.nl-drag { background-color: transparent; }
label.nl-count { background-color: #3584e4; color: white; font-weight: bold;
                 border-radius: 999px; padding: 1px 7px; }
label.nl-where { background-color: rgba(0, 0, 0, 0.75); color: white;
                 border-radius: 6px; padding: 3px 8px; }
window.nl-sign { background-color: transparent; }
box.nl-sign { background-color: rgb(32, 32, 36); color: white;
              border-radius: 9px; padding: 4px 9px; }
box.nl-sign label { font-weight: bold; }
box.nl-sign image { color: #60cdff; }
box.nl-sign.nl-warn image { color: #ffb900; }
"""
# The sign by the pointer (Sign): the icon theme's own.
SIGN_ICONS = {"copy": "edit-copy-symbolic", "cut": "edit-cut-symbolic",
              "paste": "edit-paste-symbolic", "warn": "dialog-warning-symbolic",
              "game": "input-gaming-symbolic", "keyboard": "input-keyboard-symbolic"}
SIGN_FRAME_MS = 16


class Picture:
    """The picture; every call on GTK's own thread."""

    def __init__(self, Gdk, Gio, Gtk):
        self.Gdk, self.Gio, self.Gtk = Gdk, Gio, Gtk
        self.window = None
        self.hot = (0, 0)               # where the pointer sits in it
        self.at = None                  # the pointer, as last told
        screen = Gdk.Screen.get_default()
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(screen, css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def handle(self, msg: dict) -> bool:
        t = msg.get("t")
        if t == "picture":
            if msg.get("info"):
                self.show(msg["info"])
            else:
                self.hide()
        elif t == "at":
            self.move(int(msg.get("x", 0)), int(msg.get("y", 0)))
        return False                    # once, from GLib.idle_add

    def _icon(self, name: str, is_dir: bool):
        Gio, Gtk = self.Gio, self.Gtk
        if is_dir:
            gicon = Gio.ThemedIcon.new_with_default_fallbacks("folder")
        else:
            kind = Gio.content_type_guess(name or "file", None)[0]
            gicon = Gio.content_type_get_icon(kind)
        image = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DIALOG)
        image.set_pixel_size(ICON_PX)
        image.set_opacity(ICON_OPACITY)
        return image

    def show(self, info: dict) -> None:
        Gtk = self.Gtk
        self.hide()
        n = max(1, int(info.get("n") or 1))
        names = list(info.get("names") or [])[:MOST] or ["file"]
        dirs = list(info.get("dirs") or [])
        w = Gtk.Window(type=Gtk.WindowType.POPUP)
        visual = w.get_screen().get_rgba_visual()
        if visual is not None:
            w.set_visual(visual)        # see-through round the icons
        w.set_app_paintable(True)
        w.get_style_context().add_class("nl-drag")
        w.set_accept_focus(False)
        w.set_keep_above(True)
        stack = Gtk.Fixed()
        shown = len(names)
        for k in range(shown - 1, -1, -1):      # the first on top: drawn last
            stack.put(self._icon(names[k], bool(dirs[k]) if k < len(dirs) else False),
                      k * STACK_PX, k * STACK_PX)
        side = ICON_PX + STACK_PX * (shown - 1)
        stack.set_size_request(side, side)
        over = Gtk.Overlay()
        over.add(stack)
        if n > 1:
            count = Gtk.Label(label=str(n) if n < 100 else "99+")
            count.get_style_context().add_class("nl-count")
            count.set_halign(Gtk.Align.END)
            count.set_valign(Gtk.Align.START)
            over.add_overlay(count)
        over.set_halign(Gtk.Align.START)
        where = Gtk.Label(label="Copy to " + files.FOLDER)
        where.get_style_context().add_class("nl-where")
        where.set_halign(Gtk.Align.START)
        where.set_margin_start(ICON_PX // 2 + LABEL_X)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.pack_start(over, False, False, 0)
        box.pack_start(where, False, False, 0)
        w.add(box)
        self.window = w
        self.hot = (ICON_PX // 2, ICON_PX // 2)
        if self.at is not None:
            self._place()
        w.show_all()

    def move(self, x: int, y: int) -> None:
        self.at = (x, y)
        if self.window is not None:
            self._place()

    def _place(self) -> None:
        # Told in the screen's pixels; GTK places in its own units, which are
        # bigger by the scale on a screen scaled up.
        scale = max(1, self.window.get_scale_factor())
        x, y = self.at
        self.window.move(x // scale - self.hot[0], y // scale - self.hot[1])

    def hide(self) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = None


class Sign:
    """The sign by the pointer - copied, cut, pasted - as sign_win draws it on
    Windows: a small rounded badge at the arrow's tail that comes in, stays
    and fades (signs.py). A popup of the X11 kind, as the picture is, told
    where the pointer is: nothing under Wayland may ask. Every call on GTK's
    own thread."""

    def __init__(self, Gdk, GLib, Gtk, clock=None):
        import time
        self.Gdk, self.GLib, self.Gtk = Gdk, GLib, Gtk
        self.clock = clock or time.monotonic
        self.window = self.box = self.image = self.label = None
        self.t0 = None
        self._timer = None

    def handle(self, msg: dict) -> bool:
        self.show(str(msg.get("text") or "")[:60], str(msg.get("icon") or "copy"),
                  int(msg.get("x") or 0), int(msg.get("y") or 0))
        return False                    # once, from GLib.idle_add

    def _make(self) -> None:
        Gtk = self.Gtk
        w = Gtk.Window(type=Gtk.WindowType.POPUP)
        visual = w.get_screen().get_rgba_visual()
        if visual is not None:
            w.set_visual(visual)        # see-through round its corners
        w.set_app_paintable(True)
        w.get_style_context().add_class("nl-sign")
        w.set_accept_focus(False)
        w.set_keep_above(True)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.get_style_context().add_class("nl-sign")
        self.image, self.label = Gtk.Image(), Gtk.Label()
        box.pack_start(self.image, False, False, 0)
        box.pack_start(self.label, False, False, 0)
        w.add(box)
        self.window, self.box = w, box

    def show(self, text: str, icon: str, x: int, y: int) -> None:
        if self.window is None:
            self._make()
        style = self.box.get_style_context()
        (style.add_class if icon == "warn" else style.remove_class)("nl-warn")
        self.image.set_from_icon_name(SIGN_ICONS.get(icon, SIGN_ICONS["copy"]),
                                      self.Gtk.IconSize.MENU)
        self.label.set_text(text)
        self.box.show_all()
        natural = self.box.get_preferred_size()[1]
        w, h = natural.width, natural.height
        # Told in the screen's pixels; GTK places in its own units, which
        # are bigger by the scale on a screen scaled up.
        scale = max(1, self.window.get_scale_factor())
        px, py = x // scale, y // scale
        work = (-10 ** 6, -10 ** 6, 10 ** 6, 10 ** 6)
        try:
            display = self.Gdk.Display.get_default()
            area = display.get_monitor_at_point(px, py).get_workarea()
            work = (area.x, area.y, area.x + area.width, area.y + area.height)
        except Exception:
            pass                        # placed by the tail alone
        self.window.move(*signs.place((px, py), (w, h), work))
        # The size it is placed by. Seen on the AIO: a GTK window grows to
        # what it holds but never shrinks back, so after "Pasted from" a long
        # name every "Copied" was a dark bar three times the word.
        self.window.resize(w, h)
        showing = self.t0 is not None
        self.t0 = self.clock() - (signs.IN_S if showing else 0.0)
        self._opacity(0.0 if not showing else signs.OPACITY / 255)
        self.window.show_all()
        if self._timer is None:
            self._timer = self.GLib.timeout_add(SIGN_FRAME_MS, self._tick)

    def _tick(self) -> bool:
        a = None if self.t0 is None else signs.opacity(self.clock() - self.t0)
        if a is None:
            self._timer = None
            self.hide()
            return False                # GLib lets the timer go
        self._opacity(a / 255)
        return True

    def _opacity(self, value: float) -> None:
        # The widget's: Gtk.Window's own set_opacity, the same for a window,
        # is deprecated since GTK 3.8 - and Python finds it first.
        self.Gtk.Widget.set_opacity(self.window, value)

    def hide(self) -> None:
        self.t0 = None
        if self._timer is not None:
            self.GLib.source_remove(self._timer)
            self._timer = None
        if self.window is not None:
            self.window.hide()

    def close(self) -> None:
        self.hide()
        if self.window is not None:
            self.window.destroy()
            self.window = None


def local_paths(uris) -> list:
    """The files among a drag's addresses: file:// on this computer only."""
    out = []
    for u in uris or []:
        p = urllib.parse.urlparse(str(u))
        if p.scheme == "file" and p.netloc in ("", "localhost"):
            out.append(urllib.parse.unquote(p.path))
    return out


def desktop(display) -> tuple:
    """The whole desktop, every monitor's area together, in GTK's units:
    (x, y, width, height). The screen's size said the same here - X11, where
    the monitors lie within the screen from 0, 0 - but GTK 3.22 marks it
    deprecated, and CI's tests warned of it. With no monitor there is
    nothing to cover."""
    areas = [display.get_monitor(i).get_geometry()
             for i in range(display.get_n_monitors())]
    if not areas:
        return 0, 0, 1, 2
    left = min(a.x for a in areas)
    top = min(a.y for a in areas)
    return (left, top, max(a.x + a.width for a in areas) - left,
            max(a.y + a.height for a in areas) - top)


class Pad:
    """The drop pad; every call on GTK's own thread. `tell(msg)` says what
    it learns to the paste helper, with the number the service gave the
    showing it is about ("gen"), so that news of an older one is told apart.

    Over the screen, not round the pointer: the pointer is held on it, but
    the desktop moves it between, and a drop beside a small pad would land
    on whatever is there - Files would copy or move the files to it. One
    pixel short of the screen, though: a window covering it whole is "full
    screen" to GNOME, which hides its top bar for it.

    One window for the helper's life, shown and hidden - never destroyed
    under a drag. A drag that went over, came home and went over again
    found a new window the second time, and it was never dropped there
    ("went back to aio ... the dragging was stuck"); hidden and shown again,
    the window GNOME was handing the drag to is still the same one."""

    def __init__(self, Gdk, GLib, Gtk, tell):
        self.Gdk, self.GLib, self.Gtk = Gdk, GLib, Gtk
        self.tell = tell
        self.window = None
        self.showing = False
        self.gen = 0
        self.asked = False              # this showing's list asked for while it moves
        self.dropping = False
        self.finished = False           # dropped: a list asked for before it comes late
        self._linger = self._leave = self._most = None

    def handle(self, msg: dict) -> None:
        if msg.get("on"):
            self.show(int(msg.get("gen") or 0))
        elif msg.get("linger", True) and self.showing:
            self._stop("_linger")
            self._linger = self.GLib.timeout_add(PAD_LINGER_MS, self._lingered)
        else:
            self.hide()

    def show(self, gen: int = 0) -> None:
        self._stop("_linger")
        if self.window is None and not self._make():
            return                      # it would hide the screen: no pad, and the
                                        # mice stay taken - the drag stays here
        if gen != self.gen or not self.showing:
            self.asked = self.dropping = self.finished = False
        self.gen = gen
        x, y, w, h = desktop(self.window.get_display())
        self.window.move(x, y)
        self.window.set_size_request(max(1, w), max(1, h - 1))
        self._stop("_most")
        self._most = self.GLib.timeout_add(PAD_MOST_MS, self._too_long)
        if self.showing:
            self._up()                  # still up: said again, for this showing
            return
        self.showing = True
        self.window.show_all()          # "up" once it is on the screen (map-event)

    def _make(self) -> bool:
        Gdk, Gtk = self.Gdk, self.Gtk
        w = Gtk.Window(type=Gtk.WindowType.POPUP)
        visual = w.get_screen().get_rgba_visual()
        if visual is None:
            w.destroy()
            return False
        w.set_visual(visual)
        w.set_app_paintable(True)
        w.get_style_context().add_class("nl-drag")
        w.set_accept_focus(False)
        w.set_keep_above(True)
        w.drag_dest_set(Gtk.DestDefaults.MOTION,
                        [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY)
        w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        w.connect("drag-motion", self._motion)
        w.connect("drag-leave", self._left)
        w.connect("drag-drop", self._drop)
        w.connect("drag-data-received", self._received)
        w.connect("button-press-event", lambda *a: self._hide_soon())  # in use: no drag
        w.connect("map-event", lambda *a: self._up())
        self.window = w
        return True

    def _up(self) -> None:
        gen = self.gen

        def say():
            if self.showing and self.gen == gen:
                self.tell({"t": "pad_up", "gen": gen})
            return False
        self.GLib.timeout_add(UP_AFTER_MS, say)

    def _atom(self):
        return self.Gdk.Atom.intern("text/uri-list", False)

    def _motion(self, widget, ctx, x, y, t):
        self._stop("_leave")
        if not self.asked:
            self.asked = True
            widget.drag_get_data(ctx, self._atom(), t)   # what it is, before any drop
        return False

    def _left(self, widget, ctx, t):
        self._stop("_leave")
        if self.showing:
            gen = self.gen
            self._leave = self.GLib.timeout_add(LEAVE_MS, lambda: self._gone(gen))

    def _gone(self, gen):
        self._leave = None
        if not self.dropping and self.showing and gen == self.gen:
            self.asked = False
            self.tell({"t": "drag_left", "paths": [], "gen": gen})
        return False

    def _drop(self, widget, ctx, x, y, t):
        self._stop("_leave")
        self.dropping = True
        widget.drag_get_data(ctx, self._atom(), t)
        return True

    def _received(self, widget, ctx, x, y, data, info, t):
        paths = local_paths(data.get_uris())
        if self.finished:
            return
        if not self.dropping:
            if paths:
                self.tell({"t": "dragging", "paths": paths, "gen": self.gen})
            return
        self.dropping = self.asked = False
        self.finished = True
        self.Gtk.drag_finish(ctx, bool(paths), False, t)     # a copy: nothing moved
        self.tell({"t": "dropped", "paths": paths, "gen": self.gen})
        self._hide_soon()

    def _hide_soon(self) -> None:
        """Hidden once GTK has finished with the event in hand: it still
        uses the window after a handler returns."""
        def go():
            self.hide()
            return False
        self.GLib.idle_add(go)

    def _lingered(self):
        self._linger = None             # this one has run: GLib has let it go
        self.hide()
        return False

    def _too_long(self):
        self._most = None
        self.hide()
        return False

    def _stop(self, which: str) -> None:
        source = getattr(self, which)
        if source is not None:
            self.GLib.source_remove(source)
            setattr(self, which, None)

    def hide(self) -> None:
        for which in ("_linger", "_leave", "_most"):
            self._stop(which)
        self.asked = self.dropping = False
        was, self.showing = self.showing, False     # first: hiding it may say a drag left
        if self.window is not None and was:
            self.window.hide()

    def close(self) -> None:
        self.hide()
        if self.window is not None:
            self.window.destroy()
            self.window = None


def _say(msg: dict) -> None:
    """One line to the paste helper; nothing if it has gone."""
    try:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


def main() -> int:
    """`--drag-picture`: run by the paste helper, in the person's session."""
    os.environ["GDK_BACKEND"] = "x11"   # XWayland: a window that stands where it says
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gio, GLib, Gtk
    except (ImportError, ValueError) as e:
        print(f"drag picture: GTK 3 is missing ({e})", file=sys.stderr)
        return 1
    if not Gtk.init_check(sys.argv)[0]:
        print("drag picture: no display to show it on", file=sys.stderr)
        return 1
    picture = Picture(Gdk, Gio, Gtk)
    pad = Pad(Gdk, GLib, Gtk, _say)
    sign = Sign(Gdk, GLib, Gtk)

    def handle(msg):
        if msg.get("t") == "pad":
            pad.handle(msg)
        elif msg.get("t") == "sign":
            sign.handle(msg)
        else:
            picture.handle(msg)
        return False                    # once, from GLib.idle_add

    def reader():
        for line in sys.stdin:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict):
                GLib.idle_add(handle, msg)
        GLib.idle_add(Gtk.main_quit)    # the helper has gone

    threading.Thread(target=reader, daemon=True, name="drag-picture-in").start()
    Gtk.main()
    return 0
