"""The window: its pages, sizing, the look, and that it shows what is true.

Driven headless against a real Tk. Most of these are things that were wrong in
an earlier version and invisible until someone opened it on a small screen or a
dark desktop, or with the machines in a state nobody had tried.
"""
import contextlib
import copy
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" and not (os.environ.get("DISPLAY")
                                     or os.environ.get("WAYLAND_DISPLAY")),
    reason="no display for Tk")

import tkinter as tk                                       # noqa: E402
from tkinter import ttk                                    # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))

from link import config, control_api, ui_theme, ui_tk      # noqa: E402
from link.desk import simple                               # noqa: E402
from link.node import Node, NodeCore                       # noqa: E402
from link.runtime import RunLog                            # noqa: E402
from link.ui_kit import Button                             # noqa: E402
from test_node_live import FakeCapture, FakeInjector       # noqa: E402


@pytest.fixture(scope="module")
def tk_root(tk_session):
    """The one shared interpreter - see conftest.py. Each App gets a Toplevel."""
    return tk_session


@pytest.fixture
def app(tmp_path, tk_root):
    cfg = config.merge(config.DEFAULTS, {
        "node": "laptop", "peer": "aio", "hub": True, "side": "right",
        "pin": "k7qm-2xvp-9hdt", "port": 8770})
    lay = simple("laptop", (1366, 768), "aio", (1920, 1080), "right")
    core = NodeCore("laptop", lay, cfg["policy"], is_hub=True, side="right")
    node = Node(core, FakeCapture(), FakeInjector(), port=8770)
    node.capture.start(node)
    log = RunLog(tmp_path / "link.log", echo=False)
    for i in range(40):
        log(f"line {i}")
    log("peer connected: aio (password verified both ways)")
    log("rejected x at y: wrong password")
    api = control_api.ControlAPI(node, cfg, log, cfg_path=tmp_path / "c.json",
                                 port=0)
    a = ui_tk.App(api, root=tk.Toplevel(tk_root))
    a._nearby_search = lambda: {"devices": []}     # never the real network
    a.root.update()
    try:
        yield a
    finally:
        # The class's own close, not the instance's: a test that replaces
        # close() to see that Quit calls it still has its window closed.
        # Called through the instance, four stayed open for the rest of the
        # run, and slowed every window after them (conftest.py).
        ui_tk.App.close(a)
        node.stop()


def all_text(widget, out=None):
    out = [] if out is None else out
    try:
        t = widget.cget("text")
        if t:
            out.append(str(t))
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        all_text(child, out)
    return out


def _walk(w):
    yield w
    for c in w.winfo_children():
        yield from _walk(c)


def _until(app, cond, timeout=10.0):
    """Run the window until cond() holds, for at most `timeout` seconds by the
    clock. What these tests wait for comes from another thread, through Tk's
    own polling. The wait counted 100 rounds of 20 ms before, and a round is
    one Tk update, of no fixed length: the same 100 rounds once lasted 3.4 s,
    so a test meant to outlast them passed against them (2026-12-23). A wait
    that holds ends at once, so a long one costs a passing test nothing."""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        try:
            app.root.update()
        except tk.TclError:
            pass
        time.sleep(0.02)
    return cond()


# ------------------------------------------------------------------ pages
def test_one_navigation_with_settings_and_help_at_its_foot(app):
    """Reported: a menu bar AND five tabs looked a mess - most things were
    there twice. One pane now, as in Windows' own Settings."""
    assert set(app.nav) == {"overview", "devices", "arrange", "activity",
                            "settings", "help"}
    assert app.page == "overview"
    assert not hasattr(app, "menubar")
    ys = {n: app.nav[n]["row"].winfo_y() for n in app.nav}
    top = max(ys[n] for n in ("overview", "devices", "arrange", "activity"))
    assert ys["settings"] > top and ys["help"] > ys["settings"]


def test_the_page_showing_is_marked(app):
    app.show_page("devices")
    app.root.update()
    assert app.nav["devices"]["bar"].winfo_manager() == "place"
    assert not app.nav["overview"]["bar"].winfo_manager()


def test_switching_pages_shows_one_at_a_time(app):
    for name in app.nav:
        app.show_page(name)
        app.root.update()
        shown = [n for n, p in app.pages.items() if p.winfo_manager()]
        assert shown == [name]
        assert app.title.cget("text") == dict(
            (n, t) for n, t, _ in ui_tk.PAGES)[name]


def test_keyboard_shortcuts_are_bound_for_every_page(app):
    for i in range(1, len(ui_tk.PAGES) + 1):
        assert app.root.bind(f"<Control-Key-{i}>")


# ----------------------------------------------------------------- sizing
def test_the_window_fits_the_screen(app):
    """The first version asked for 780 pixels of height on a 768-pixel laptop."""
    assert app.root.winfo_height() <= app.root.winfo_screenheight()
    assert app.root.winfo_width() <= app.root.winfo_screenwidth()


def test_the_minimum_fits_a_small_laptop(app):
    w, h = app.root.minsize()
    assert w <= 800 and h <= 600


def test_a_narrow_window_folds_the_sidebar_to_icons(app):
    app.root.geometry("600x500")
    app.root.update()
    app._reflow()
    assert int(app.sidebar.cget("width")) == 64
    assert not app.nav["devices"]["text"].winfo_manager()
    app.root.geometry("1000x650")
    app.root.update()
    app._reflow()
    assert int(app.sidebar.cget("width")) == 200
    assert app.nav["devices"]["text"].winfo_manager()


@pytest.mark.parametrize("size", [(600, 460), (800, 600), (1200, 800)])
def test_text_wraps_to_the_window_at_any_size(app, size):
    """Labels do not wrap on their own: without this every explanation is
    clipped when narrow and one long line when wide."""
    w, h = size
    app.root.geometry(f"{w}x{h}")
    app.root.update()
    app._reflow()
    assert app.arr_info in app._wrapped
    for lb in app._wrapped:
        wl = int(lb.cget("wraplength"))
        assert 0 < wl <= w, f"{wl} does not fit {w}"


# ------------------------------------------------------------------ the look
def test_one_theme_everywhere(app):
    C = ui_theme.palette()
    assert app.root.cget("bg") == C["bg"]
    assert app.arranger.C["surface"] == C["surface"]
    assert app.log.cget("background") == C["surface"]


def test_both_themes_have_every_colour_and_are_readable(tk_root):
    """Light and Dark name the same colours, so no page can work in one and
    break in the other - and text stands out from what it is written on."""
    assert set(ui_theme.DARK) == set(ui_theme.LIGHT)
    L = lambda c: ui_theme.luminance(tk_root, c)            # noqa: E731
    for C, dark in ((ui_theme.DARK, True), (ui_theme.LIGHT, False)):
        assert C["dark"] is dark
        assert (L(C["bg"]) < 0.15) if dark else (L(C["bg"]) > 0.9)
        for surface in ("bg", "panel", "card", "sidebar"):
            assert abs(L(C["ink"]) - L(C[surface])) > 0.75, surface
            assert abs(L(C["dim"]) - L(C[surface])) > 0.35, surface
        assert abs(L(C["accent_ink"]) - L(C["accent"])) > 0.4
    assert ui_theme.luminance(tk_root, "not-a-colour") == 1.0


def test_fonts_are_chosen_from_what_the_machine_has(tk_root):
    F = ui_theme.fonts(tk_root)
    for role in ("h1", "body", "small", "mono", "metric"):
        assert role in F


def test_a_button_does_its_job_and_can_be_disabled(app):
    hits = []
    b = Button(app.main, app.kit, "Press", lambda: hits.append(1))
    b.invoke()
    b.set_enabled(False)
    b.invoke()
    assert hits == [1]


# --------------------------------------------------------------- overview
def test_the_overview_says_who_has_control(app):
    app._render(app.api.status())
    assert app.hero_name.cget("text") == "laptop"       # the hub starts in control
    assert app.hero_pill.cget("text") == "You"
    assert "online" in app.m_online.caption.cget("text")


def test_the_header_says_whether_sharing_is_on(app):
    """A switch showing the state, not a button naming its opposite."""
    app._render(app.api.status())
    assert app.chip.cget("text") == "Waiting"
    assert app.sharing.get() is True
    assert app.sharing_label.cget("text") == "Sharing on"
    app.api.node.set_enabled(False)
    app._render(app.api.status())
    assert app.chip.cget("text") == "Paused"
    assert app.sharing.get() is False
    assert app.sharing_label.cget("text") == "Sharing off"


def test_flipping_the_switch_turns_sharing_off_and_on(app):
    app._render(app.api.status())
    app.sharing_switch._flip()
    assert app.api.node.enabled is False
    app.sharing_switch._flip()
    assert app.api.node.enabled is True


def test_the_preview_is_a_picture_not_an_editor(app):
    assert app.preview.readonly is True
    assert not app.preview.canvas.bind("<ButtonPress-1>")


# ---------------------------------------------------------------- devices
def test_every_other_machine_gets_a_card_with_its_displays(app):
    app.show_page("devices")
    app._render(app.api.status())
    text = all_text(app.dev_list)
    assert "aio" in text and "laptop" not in text, "this device has its own card"
    assert any("1920×1080" in t for t in text)
    assert any("offline" in t for t in text), "the AIO is not connected here"


def test_this_device_shows_what_another_needs_to_add_it(app):
    """Its name and its password, big - with the dashes, and a note that they
    do not matter. Reported: "password contains -, not sure that has to be
    entered or not"."""
    app.show_page("devices")
    app._render(app.api.status())
    assert app.me_name.cget("text") == "laptop"
    assert app.me_pill.cget("text") == "Hub"
    assert app.me_password.cget("text") == app.api.command("/api/password", {})["pin"]
    assert "dashes are ignored" in app.me_hint.tip.text, "one hover away"


def test_the_hub_can_remove_any_other_device(app):
    app._render(app.api.status())
    buttons = [w for w in _walk(app.dev_list)
               if isinstance(w, Button) and w.cget("text") == "Remove"]
    assert len(buttons) == 1, "the AIO's card - this device is not in the list"


def test_removing_a_device_asks_first_then_takes_it_off_the_page(app):
    app._render(app.api.status())
    asked = []
    app._confirm = lambda title, text: asked.append(text) or False
    app._remove_device("aio")
    assert asked and "aio" in app.api.node.core.layout.names(), "declined: kept"
    app._confirm = lambda title, text: True
    app._remove_device("aio")
    assert "aio" not in app.api.node.core.layout.names()
    assert "aio" not in all_text(app.dev_list)


def test_a_device_on_its_own_says_how_to_add_one(app):
    app.api.node.core.alone()
    app.show_page("overview")
    app._render(app.api.status())
    assert app.chip.cget("text") == "Ready"
    assert app.start_card.winfo_manager() == "pack", "the first thing on Overview"
    assert "No other devices yet" in all_text(app.dev_list)


def test_a_member_can_leave_but_not_change_the_password(app):
    app.api.node.core.set_hub(False)
    app.api.node.peer_name = "desk"
    app._render(app.api.status())
    assert app.btn_leave.winfo_manager() == "pack"
    assert app.btn_new_pw.enabled is False
    assert "Only desk" in app.new_pw_tip.text


def test_a_rejected_password_is_shown_with_the_way_to_fix_it(app):
    app.api.node.core.set_hub(False)
    app.api.node.peer_name = "desk"
    app.api.node.dial = {"phase": "failed", "reason": "wrong_password"}
    app._render(app.api.status())
    assert app.me_problem.winfo_manager() == "pack"
    assert app.me_problem_text.cget("text") == "desk rejected this device's password"
    assert "changed" in app.me_problem_info.tip.text
    assert app.me_problem_btn.winfo_manager() == "pack"
    assert app.chip.cget("text") == "Not connected"


def test_what_happens_is_shown_once_as_a_notice(app):
    app._render(app.api.status())                  # the first look: nothing old
    app.api._on_event("joined", {"name": "aio", "first": True})
    app._render(app.api.status())
    assert len(app._toasts) == 1
    assert "aio joined" in all_text(app.toasts)
    app._render(app.api.status())
    assert len(app._toasts) == 1, "once"


def test_cards_are_not_rebuilt_every_poll(app):
    app._render(app.api.status())
    first = app.dev_list.winfo_children()
    app._render(app.api.status())
    assert app.dev_list.winfo_children() == first, "a rebuild every poll flickers"


@contextlib.contextmanager
def _widget_changes():
    """Every request to change a widget made inside the block, as text: a
    configure with options (Tk redraws a widget at each one, even to what it
    already shows), a ttk state given (redrawn the same way), a Tk variable set
    (its traces run, and what shows it is redrawn), a canvas, text or entry
    edited, a widget made, placed, taken away or destroyed."""
    seen = []

    def say(o, name, a, k):
        try:
            return f"{o} {name} {a} {k}".rstrip(" {}")
        except Exception:                       # one not made yet: no name
            return f"a {type(o).__name__} {name}"

    with pytest.MonkeyPatch.context() as m:
        def spy(cls, name, matters=lambda *a, **k: True):
            real = getattr(cls, name)

            def call(self, *a, **k):
                if matters(self, *a, **k):
                    seen.append(say(self, name, a, k))
                return real(self, *a, **k)
            m.setattr(cls, name, call)

        spy(tk.Misc, "_configure",              # configure, itemconfigure, ...
            lambda self, cmd, cnf, kw: bool(kw) or (isinstance(cnf, dict)
                                                    and bool(cnf)))
        spy(tk.Variable, "set")
        spy(tk.BooleanVar, "set")               # its own, not Variable's
        spy(ttk.Widget, "state", lambda self, spec=None: spec is not None)
        spy(tk.Canvas, "_create")
        spy(tk.Canvas, "delete")
        spy(tk.Canvas, "coords", lambda self, *a: len(a) > 1)
        for cls in (tk.Text, tk.Entry):
            spy(cls, "insert")
            spy(cls, "delete")
        for cls, names in ((tk.Pack, ("pack", "pack_configure", "pack_forget")),
                           (tk.Grid, ("grid", "grid_configure", "grid_forget",
                                      "grid_remove")),
                           (tk.Place, ("place", "place_configure", "place_forget"))):
            for name in names:                  # pack names the same function as
                spy(cls, name)                  # pack_configure: each is spied
        spy(tk.BaseWidget, "_setup")            # every widget made
        spy(tk.BaseWidget, "destroy")
        yield seen


def _busy(s):
    """A status with something in every part of the window: another device
    online with a round trip, setup to do, a public network, a firewall block."""
    s = copy.deepcopy(s)
    for d in s["devices"]:
        d["online"] = True
    s["peers"] = [{"name": "aio", "rtt_ms": 3.2}]
    s["connected"] = True
    s["setup"] = {"ok": False, "relogin": False, "fixable": True,
                  "problems": ["It cannot read this computer's keyboard and mouse."]}
    s["network_public"] = ["Home-WiFi"]
    s["firewall_blocked"] = ["nishrolink.exe (TCP, private networks)"]
    return s


def _member(s):
    """A member whose hub keeps refusing its password: the problem box shows."""
    s = copy.deepcopy(s)
    s.update(role="member", group="desktop-1", connected=False,
             dial={"phase": "failed", "reason": "wrong_password"})
    return s


def test_a_refresh_with_nothing_new_changes_no_widget(app):
    """The window looks again every 0.7 s, and Tk redraws a widget at every
    configure - even to what it already shows. Each look set every label,
    light and figure again, and a window nobody touched cost 9-24% of a core
    on the laptop (2026-12-23); under 1% once a look set only what changed.
    A second look at the same status asks Tk for nothing."""
    app.root.after_cancel(app._poll_id)     # every look here is the test's own
    app._search_nearby = lambda force=False: None   # on its own 8 s clock
    plain = app.api.status()
    for page in ("overview", "devices"):
        app.show_page(page)
        for name, s in (("plain", plain), ("busy", _busy(plain)),
                        ("member", _member(plain))):
            app._render(copy.deepcopy(s))
            app.root.update()               # what follows a look: layout, redraw
            with _widget_changes() as seen:
                app._render(copy.deepcopy(s))
            assert seen == [], f"{name}, on {page}:\n" + "\n".join(seen)


def _looks(w):
    """What a widget and everything in it show, in order: each one's kind,
    text and colours, and a canvas's shapes - to compare two of them."""
    out = []
    for x in _walk(w):
        seen = [x.winfo_class()]
        for opt in ("text", "fg", "bg", "highlightbackground"):
            try:
                seen.append(str(x.cget(opt)))
            except tk.TclError:                 # a ttk widget: no fg or bg
                pass
        if isinstance(x, tk.Canvas):
            seen += [(x.type(i), [round(c, 1) for c in x.coords(i)],
                      x.itemcget(i, "fill"), x.itemcget(i, "outline"))
                     for i in x.find_all()]
        out.append(seen)
    return out


def _card_of(app, name):
    w = app._dev_rows[name]["state"]
    while w.master is not app.dev_list:
        w = w.master
    return w


def test_a_device_coming_or_going_changes_its_card_in_place(app):
    """Every device card was built again when a device came online or went
    offline: about 20 widgets a card, each a window of its own on Windows -
    0.12-0.24 s of the window's time on the laptop (2026-12-23). What changes
    is the card's picture and its state line: changed in place, and the card
    then shows just what a card built afresh shows."""
    app.root.after_cancel(app._poll_id)     # every look here is the test's own
    app._search_nearby = lambda force=False: None   # on its own 8 s clock
    app.show_page("devices")
    plain = app.api.status()
    app._render(copy.deepcopy(plain))
    app.root.update()
    for on in (True, False, True):
        s = copy.deepcopy(plain)
        for d in s["devices"]:
            if not d["me"]:
                d["online"], d["rtt_ms"] = on, 3.2 if on else None
        with _widget_changes() as seen:
            app._render(copy.deepcopy(s))
        made = [x for x in seen if " _setup" in x or " destroy" in x]
        assert made == [], f"online={on}: widgets made or destroyed:\n" + \
            "\n".join(made)
        app.root.update()
        got = _looks(_card_of(app, "aio"))
        app._dev_sig = None                 # and the same card, built afresh
        app._render(copy.deepcopy(s))
        app.root.update()
        assert got == _looks(_card_of(app, "aio")), f"online={on}"


def test_a_cards_picture_follows_its_displays_as_they_are_moved(app):
    """Where a device's displays sit is not what its card is built from - their
    sizes are - so a card built only when that changed went on showing them
    where they had been. Its picture is drawn from where they are, in place."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("devices")
    s = copy.deepcopy(app.api.status())
    aio = next(d for d in s["devices"] if d["name"] == "aio")
    aio["displays"] = [[1920, 1080], [1280, 1024]]
    aio["rects"] = [[0, 0, 1920, 1080], [1920, 0, 1280, 1024]]     # side by side
    app._render(copy.deepcopy(s))
    app.root.update()
    before = _looks(_card_of(app, "aio"))
    aio["rects"] = [[0, 0, 1920, 1080], [0, 1080, 1280, 1024]]     # one under the other
    with _widget_changes() as seen:
        app._render(copy.deepcopy(s))
    assert [x for x in seen if " _setup" in x or " destroy" in x] == []
    app.root.update()
    got = _looks(_card_of(app, "aio"))
    assert got != before, "the picture shows them where they are now"
    app._dev_sig = None
    app._render(copy.deepcopy(s))
    app.root.update()
    assert got == _looks(_card_of(app, "aio")), "as a card built afresh"


def test_the_status_card_is_one_width_whatever_it_says(app, monkeypatch):
    """Sized to its words, the Status card grew and shrank as they changed -
    a device coming online, the pointer going to another computer, an error
    and back - and each time moved the Control card beside it, and every
    widget in both: a device coming online cost the open window 54 ms on the
    laptop (2026-12-25), 14 with the card at one width. Its values have a
    column of one width, and wrap in it, with room kept in it for each
    hint's (i), shown or not."""
    app.root.after_cancel(app._poll_id)     # every look here is the test's own
    app._search_nearby = lambda force=False: None   # on its own 8 s clock
    app.show_page("overview")
    plain = app.api.status()
    widths = {}
    for words in ("", "On", "Waiting for devices", "Connecting to desktop-1…",
                  "a-computer-with-a-long-name isn't accepting connections",
                  # a name as long as one may be, with no space to wrap at:
                  # its lines fill the column, to the last pixel
                  "Can't reach the-longest-name-a-device-can-be"):
        for hint in (None, "Why, in a few more words."):
            said = {k: (words, "ok", hint) for k in app.status_rows}
            monkeypatch.setattr(ui_tk, "_status", lambda _s, said=said: said)
            app._render(copy.deepcopy(plain))
            app.root.update_idletasks()         # the rows' layout, and the card's
            widths[(words, hint)] = app.stat_card.winfo_reqwidth()
            for key, (_dot, _value, tip) in app.status_rows.items():
                assert bool(tip.winfo_manager()) == bool(hint), \
                    f"{key}: its (i) shows only when there is more to say"
    assert len(set(widths.values())) == 1, \
        "\n".join(f"{w} px: {k}" for k, w in widths.items())


def _changes_of_state(plain):
    """The status as it often changes - a device coming online, the pointer
    going to it, sharing switched off - and in the rarer states whose words
    are longest: a member refused, or not let in by a hub with a long name."""
    online = copy.deepcopy(plain)
    for d in online["devices"]:
        if not d["me"]:
            d["online"], d["rtt_ms"] = True, 3.2
    online.update(peers=[{"name": "aio", "rtt_ms": 3.2}], connected=True)
    away = copy.deepcopy(online)
    away.update(holds=False, holder="aio", cursor={"screen": "aio", "remote": True})
    off = copy.deepcopy(plain)
    off["enabled"] = False
    shut = copy.deepcopy(plain)
    shut.update(role="member", group="a-computer-with-a-long-name", connected=False,
                dial={"phase": "retrying", "attempts": 3, "reason": "not_waiting"})
    return [plain, online, away, online, plain, off, _member(plain), shut, plain]


def test_nothing_on_the_overview_moves_as_the_status_changes(app):
    """As it looks: Control and Status side by side, and neither moves as a
    device comes and goes, the pointer goes to another computer and back,
    or a hub turns this device away."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)        # a small test screen would hold it in
    app.root.geometry("1000x900")
    app.root.update()
    assert app._ov_wide, "a window this wide has them side by side"
    seen = []
    for s in _changes_of_state(app.api.status()):
        app._render(copy.deepcopy(s))
        app.root.update()
        seen.append((app.status_rows["connection"][1].cget("text"),
                     [(c.winfo_x(), c.winfo_width())
                      for c in (app.hero_card, app.stat_card)]))
    assert len({str(where) for _, where in seen}) == 1, \
        "\n".join(f"{where}: {text}" for text, where in seen)


LONGEST = "the-longest-name-a-device-can-be"       # 32 characters, the most


def _driven_by(app, name):
    s = copy.deepcopy(app.api.status())
    s.update(holds=False, holder=name, cursor={"screen": name, "remote": True})
    app._render(s)


def test_control_and_status_both_fit_at_any_width(app):
    """Neither card is cut off at its edge, side by side or one above the
    other. Status is one width whatever it says, so the narrowest window
    that sets it beside Control must have room for both: seen on Linux (CI,
    DejaVu Sans), side by side from a fixed width, Status got 329 of the 446
    pixels it needs. Driven by a computer with as long a name as there is."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)
    _driven_by(app, LONGEST)
    ways = set()
    for w in [1400, 1200, 1040] + list(range(1000, 950, -2)) + [900, 700, 560]:
        app.root.geometry(f"{w}x700")
        app.root.update()
        (hero, hero_wants), (stat, stat_wants) = [
            (c.winfo_width(), c.winfo_reqwidth()) for c in (app.hero_card, app.stat_card)]
        way = "side by side" if app._ov_wide else "stacked"
        ways.add(way)
        assert hero >= hero_wants and stat >= stat_wants, \
            f"at {w} px, {way}: Control {hero} of {hero_wants}, Status {stat} of {stat_wants}"
        if app._ov_wide:
            assert hero >= stat, f"at {w} px: Control {hero}, Status {stat}"
    assert ways == {"side by side", "stacked"}


def test_beside_control_status_takes_at_most_half_the_row(app, monkeypatch):
    """With fonts a quarter wider than Segoe UI - Linux's DejaVu Sans - the
    Status card at its full width is wider than half the row on the window
    most people open, and left Control too little for a name: beside
    Control it takes at most half, and its values wrap sooner - in a column
    still of one width, whatever they say. Here its values' column is made
    as much wider than half the row as such fonts make it, on any fonts -
    on a window tall enough that no scroll bar comes, so Control too is of
    one width."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)
    app.root.geometry("1040x1000")
    app.root.update()
    half = (app._ov_page.steady_width() - ui_tk.CARD_GAP) // 2
    full = 2 * (half - app._stat_fixed - app._value_edge)       # side by side still
    for key, value in (("_value_full", full), ("_value_w", full)):
        monkeypatch.setattr(app, key, value)        # the card as such fonts build it
    app._stat_table.columnconfigure(2, minsize=full + app._value_edge + app._tip_w)
    for _dot, lb, _tip in app.status_rows.values():
        lb.configure(wraplength=full)
    plain = app.api.status()
    seen = set()
    for words in ("On", "Connecting to desktop-1…",
                  "a-computer-with-a-long-name isn't accepting connections"):
        said = {k: (words, "ok", None) for k in app.status_rows}
        monkeypatch.setattr(ui_tk, "_status", lambda _s, said=said: said)
        app._render(copy.deepcopy(plain))
        app._fit_overview()
        app.root.update()
        assert app._ov_wide
        (hero, hero_wants), (stat, stat_wants) = [
            (c.winfo_width(), c.winfo_reqwidth()) for c in (app.hero_card, app.stat_card)]
        assert stat <= half <= hero, (words, hero, stat)
        assert hero >= hero_wants and stat >= stat_wants, (words, hero_wants, stat_wants)
        seen.add((hero, stat, stat_wants))
    assert len(seen) == 1, seen


def test_the_cards_are_the_same_with_the_pages_scroll_bar_or_without(app, monkeypatch):
    """The page's scroll bar comes and goes with its height, and the height
    with what Status says. Laid out for the row as it is with the bar, shown
    or not, the cards are the same either way. Seen on CI's Linux
    (2026-12-25): on DejaVu Sans the Status card is held to what the row
    gives it, and values long enough to bring the bar made it 382 px wide,
    388 with short ones. Here a page made taller brings the bar, with the
    values' column as wide as such fonts make it: side by side, and one
    above the other."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)
    page = app._ov_page
    for size, side_by_side in (("1040x1000", True), ("700x1400", False)):
        app.root.geometry(size)
        app.root.update()
        room = page.steady_width()
        half = (room - ui_tk.CARD_GAP) // 2
        # More than the row gives it: beside Control held to half the row,
        # under it to the row.
        full = 2 * (half - app._stat_fixed - app._value_edge) if side_by_side else room
        monkeypatch.setattr(app, "_value_full", full)
        app._fit_overview()
        app.root.update()
        seen = {}
        for height in (1, 3000):
            spacer = tk.Frame(page.inner, height=height, width=1)
            spacer.pack()
            app.root.update()
            seen[bool(page._bar.winfo_manager())] = (
                app._ov_wide, app._value_w, app._hero_room, app.stat_card.winfo_reqwidth())
            spacer.destroy()
            app.root.update()
        assert set(seen) == {False, True}, f"{size}: the bar comes with the page's height"
        assert seen[False][0] is side_by_side, size
        assert seen[False] == seen[True], size


def test_side_by_side_only_while_each_has_the_least_it_needs(app, monkeypatch):
    """Larger fonts - a bigger text size, a high-resolution screen - widen both
    cards, while the width that sets them side by side is in pixels: they
    stand side by side only while Control has room for its buttons and
    Status for half its values' column, not squeezed past them."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)
    app.root.geometry("1400x700")
    app.root.update()
    assert app._ov_wide
    half = (app._ov_page.steady_width() - ui_tk.CARD_GAP) // 2
    for least, more in (("_control_min", half + 1),
                        ("_stat_fixed", half - app._value_full // 2 - app._value_edge + 1)):
        with monkeypatch.context() as m:
            m.setattr(app, least, more)
            app._fit_overview()
            assert not app._ov_wide, least
        app._fit_overview()
        assert app._ov_wide, least


@pytest.mark.parametrize("size", [(600, 460), (1040, 700), (1400, 800)])
def test_controls_name_and_the_line_under_it_fit_it_at_any_size(app, size):
    """One line each, and cut short where the card is narrower: wrapped, they
    made the card taller as the pointer went to a computer with a longer
    name, and moved everything under it. A short name is never cut."""
    app.root.after_cancel(app._poll_id)
    app._search_nearby = lambda force=False: None
    app.show_page("overview")
    app.root.maxsize(4000, 4000)
    app.root.geometry("%dx%d" % size)
    heights = set()
    for name in ("aio", LONGEST, "aio"):
        _driven_by(app, name)
        app.root.update()
        room = app.hero_card.body.winfo_width()
        assert app.hero_name.master.winfo_reqwidth() <= room, "the name and its pill"
        assert app.hero_sub.winfo_reqwidth() <= room
        heights.add(app.hero_card.winfo_reqheight())
        shown, under = app.hero_name.cget("text"), app.hero_sub.cget("text")
        if name == "aio":
            assert (shown, under) == ("aio", "Pointer on aio  ·  keyboard follows it")
        for line, whole in ((shown, name),
                            (under, f"Pointer on {name}  ·  keyboard follows it")):
            assert line == whole or (line.endswith("…")
                                     and whole.startswith(line[:-1])), line
    assert len(heights) == 1, heights


def test_a_line_cut_short_is_as_much_as_fits(tk_root):
    lb = tk.Label(tk_root, font=("TkDefaultFont", 10))
    edge = ui_tk._edge(lb)
    px = lambda t: int(lb.tk.call("font", "measure", lb.cget("font"), t))   # noqa: E731
    text = "Pointer on workstation-12  ·  keyboard follows it"
    assert ui_tk._cut(lb, text, px(text) + edge) == text
    for width in (px(text) + edge - 1, 200, 120, 60):
        cut = ui_tk._cut(lb, text, width)
        assert px(cut) + edge <= width, (width, cut)
        fits = [text[:k].rstrip() + "…" for k in range(len(text))
                if px(text[:k].rstrip() + "…") + edge <= width]
        assert cut == fits[-1], (width, cut, "the most that fits")
    assert ui_tk._cut(lb, text, 3) == "…"
    lb.destroy()


# ------------------------------------------------------------ arrangement
def _move_aio_left(app):
    a = app.arranger
    aio, lap = a.desk.get("aio"), a.desk.get("laptop")
    a.desk.move("aio", lap.x - aio.w, lap.y)       # to the laptop's LEFT
    a.dirty = True
    return {b["name"]: (b["x"], b["y"]) for b in a.boxes}


def test_a_drop_is_in_force_at_once_with_no_apply(app):
    """Reported: "changing arrangement in one device instantly isn't synced".
    A drop reaches the program - and so every device - straight away."""
    app._render(app.api.status())
    wanted = _move_aio_left(app)
    app._arranged(app.arranger.boxes)
    assert app._apply_id is not None, "applied after a short pause, not on Apply"
    app._apply_arrangement()
    sides = {(c.a, c.side) for c in app.api.node.core.layout.crossings()}
    assert sides == {("laptop", "left")} or sides == {("aio", "right")}, sides
    assert "Applied" in app.arr_saved.cget("text")
    app._render(app.api.status())                  # the echo
    assert {b["name"]: (b["x"], b["y"]) for b in app.arranger.boxes} == wanted
    assert app.arranger.dirty is False, "following the program again"


def test_undo_puts_back_the_arrangement_before(app):
    app._render(app.api.status())
    before = {b["name"]: (b["x"], b["y"]) for b in app.arranger.boxes}
    _move_aio_left(app)
    app._apply_arrangement()
    assert app.btn_undo.enabled
    app._undo_arrangement()
    app._render(app.api.status())
    assert {b["name"]: (b["x"], b["y"])
            for b in app.api.node.core.placement} == before
    assert not app.btn_undo.enabled


def test_a_refused_arrangement_snaps_back_and_says_why(app):
    app._render(app.api.status())
    before = app.api.node.core.placement
    a = app.arranger
    a.desk.move("aio", a.desk.get("laptop").x, a.desk.get("laptop").y)  # on top
    a.dirty = True
    app._apply_arrangement()
    assert app.api.node.core.placement == before
    assert app.arr_saved.cget("text")
    assert a.dirty is False


def test_problems_with_the_arrangement_are_spelled_out(app):
    app._render(app.api.status())
    m = app.arranger.desk.get("aio")
    app.arranger.desk.move("aio", m.x + 9000, m.y)
    app._arr_text()
    assert "aio does not touch anything" in app.arr_problems.cget("text")


# --------------------------------------------------------------- activity
def test_the_log_is_shown_and_coloured_by_what_happened(app):
    app._render(app.api.status())
    body = app.log.get("1.0", "end-1c")
    assert "line 39" in body
    assert app.log.tag_ranges("ok") and app.log.tag_ranges("bad"), \
        "a connection in green, a rejection in red"


def test_the_log_says_where_the_file_is(app):
    app._render(app.api.status())
    assert "link.log" in app.logpath.cget("text")


# --------------------------------------------------------------- settings
def test_settings_are_filled_from_status(app):
    app._render(app.api.status())
    assert app.node_name.get() == "laptop"
    assert app.port.get() == "8770"
    assert app.claim.get() == "motion"
    assert app.password.cget("show") == "•"


def test_a_field_being_edited_is_not_overwritten_by_a_poll(app):
    """Status arrives every 700ms and must not fight the keyboard."""
    app._render(app.api.status())
    app.node_name.delete(0, "end")
    app.node_name.insert(0, "half-typed-na")
    app.touched.add("node")
    app._render(app.api.status())
    assert app.node_name.get() == "half-typed-na"


def test_saving_a_setting_applies_it(app):
    app._render(app.api.status())
    app.claim.set("click")
    app.touched.add("claim")
    app._save()
    assert app.api.node.core.policy["claim"] == "click"
    assert app.touched == set()


# ----------------------------------------------------------------- safety
def test_a_firewall_block_is_shown_with_a_way_out(app):
    """The failure that otherwise looks exactly like a device switched off."""
    s = app.api.status()
    app._render(dict(s, firewall_blocked=[]))
    assert app.fw_box.winfo_manager() == ""
    app._render(dict(s, firewall_blocked=["nishrolink.exe (TCP, private networks)"]))
    assert app.fw_box.winfo_manager() == "pack"
    assert "Allow" in app.fw_btn.cget("text")
    app._render(dict(s, firewall_blocked=[]))
    assert app.fw_box.winfo_manager() == "", "and goes once the block is gone"


def test_release_is_always_in_reach(app):
    """The failsafe as a button, in the sidebar, on every page."""
    assert app.btn_release.cget("text") == "Release input"
    app.btn_release.invoke()
    assert app.api.node.core.suppress_mouse() is False


def test_reconnect_is_on_home_under_the_status_it_acts_on(app):
    """In the Status card, not beside Release input: a third button there
    made the Control card too wide to stand beside Status in Linux's font
    (the maintainer's choice, 2027-01-01)."""
    assert app.btn_reconnect.cget("text") == "Reconnect"
    assert str(app.btn_reconnect.master) == str(app.stat_card.body)
    app.btn_reconnect.invoke()
    assert "Not connected" in app.msg.cget("text"), "nothing linked: said so"


def test_the_window_stops_polling_when_it_closes(app):
    """An after() callback landing after destroy prints 'invalid command name'
    from inside Tcl - noise that reads like a crash."""
    app._alive = True
    app.close()
    assert app._alive is False
    assert app._poll_id is None


def test_a_disconnect_is_not_shown_as_good_news():
    """It contains the word "connected"."""
    assert ui_tk._tone("aio2 disconnected - 1 still connected") == "warn"
    assert ui_tk._tone("peer connected: aio1 (password verified both ways)") == "ok"
    assert ui_tk._tone("rejected x: wrong password") == "bad"


def test_a_device_card_draws_its_real_monitor_layout(app):
    s = app.api.status()
    lap = next(d for d in s["devices"] if d["name"] == "laptop")
    assert lap["rects"] == [[0, 0, 1366, 768]]


# ------------------------------------------------------------ Linux setup
def test_missing_permissions_are_shown_with_the_fix(app):
    s = app.api.status()
    app._render(dict(s, setup={"ok": False, "relogin": False, "fixable": True,
                               "problems": ["It cannot read this computer's "
                                            "keyboard and mouse."]}))
    assert app.setup_box.winfo_manager() == "pack"
    assert app.setup_text.cget("text") == "Keyboard and mouse access needed"
    assert "cannot read" in app.setup_info.tip.text
    assert app.setup_btn.winfo_manager() == "pack"
    assert app.chip.cget("text") == "Setup needed"
    app._render(dict(s, setup=None))
    assert app.setup_box.winfo_manager() == "", "and goes once it is done"


def test_after_setup_it_asks_for_a_new_login_not_the_button_again(app):
    s = app.api.status()
    app._render(dict(s, setup={"ok": False, "relogin": True, "fixable": False,
                               "problems": ["Setup is done - log out and back "
                                            "in once to finish it."]}))
    assert app.setup_text.cget("text").startswith("Almost ready")
    assert app.setup_btn.winfo_manager() == ""


# ---------------------------------------------------- start when I log in
@pytest.fixture
def login_store(monkeypatch):
    """Stands in for the Run key / autostart folder: tests must not change
    what really starts at login."""
    from link import autostart
    stored = {}

    def switch(on, cmd=None, where=None):
        if on:
            stored["cmd"] = list(cmd)
        else:
            stored.pop("cmd", None)

    def state(cmd=None, where=None):
        return {"available": True, "on": "cmd" in stored,
                "current": stored.get("cmd") == list(cmd or [])}
    monkeypatch.setattr(autostart, "switch", switch)
    monkeypatch.setattr(autostart, "state", state)
    return stored


def test_the_login_switch_applies_at_once(app, login_store):
    app.show_page("settings")
    assert app.autostart is not None
    app._render(app.api.status())
    assert app.autostart.get() is False
    assert app.autostart_note.cget("text") == ""

    app.autostart.set(True)
    app._set_autostart()
    assert "--background" in login_store["cmd"]
    app._render(app.api.status())
    assert app.autostart.get() is True
    assert app.autostart_note.cget("text") == "starts hidden"

    app.autostart.set(False)
    app._set_autostart()
    assert "cmd" not in login_store


def test_a_login_entry_for_another_copy_is_pointed_out(app, login_store):
    login_store["cmd"] = ["C:/old/NishroLink.exe", "--background"]
    app._render(app.api.status())
    assert app.autostart.get() is True
    assert "older copy" in app.autostart_note.cget("text")


def test_the_login_command_keeps_this_runs_config_file(app, login_store):
    app.autostart.set(True)
    app._set_autostart()
    cmd = login_store["cmd"]
    assert cmd[cmd.index("--config") + 1] == str(app.api.cfg_path)


# ---------------------------------------------------------------- editing
def test_this_device_is_renamed_where_its_name_is_shown(app):
    app.show_page("devices")
    app._render(app.api.status())
    app._rename_me()
    app.f_me_name.delete(0, "end")
    app.f_me_name.insert(0, "workshop")
    app._rename_me_save()
    assert app.api.node.core.node == "workshop"
    app._render(app.api.status())
    assert app.me_name.cget("text") == "workshop"
    assert app.me_name.winfo_manager() == "pack", "back from editing"


def test_a_bad_name_keeps_the_editor_open_and_says_why(app):
    app._render(app.api.status())
    app._rename_me()
    app.f_me_name.delete(0, "end")
    app.f_me_name.insert(0, "aio")
    app._rename_me_save()
    assert app._renaming
    assert any("already a device called aio" in t for t in all_text(app.toasts))
    app._rename_me_done()


def test_each_card_opens_its_details(app):
    app._render(app.api.status())
    d = app._details("aio")
    try:
        assert d.name == "aio"
    finally:
        d.close()


def test_a_device_with_limits_says_so_on_its_card(app):
    app.api.node.core.rights["aio"] = {"may_drive": True, "may_be_driven": False}
    app._render(app.api.status())
    assert "cannot be controlled" in all_text(app.dev_list)


def test_two_limits_on_a_card_are_parted_by_a_dot(app):
    """Seen (2026-12-23): the dot between them had been saved encoded twice,
    so the card showed an A with a circumflex before it (test_text_files)."""
    app.api.node.core.rights["aio"] = {"may_drive": False, "may_be_driven": False}
    app._render(app.api.status())
    assert "cannot take control  ·  cannot be controlled" in all_text(app.dev_list)


def test_nearby_devices_are_listed_with_what_adding_means(app):
    app._nearby_search = lambda: {"devices": [
        {"name": "kitchen", "waiting": True, "alone": True, "group": "kitchen"},
        {"name": "aio", "waiting": False, "group": "laptop"}]}
    app.show_page("devices")
    app._render(app.api.status())
    _until(app, lambda: "kitchen" in all_text(app.nearby_list))
    text = all_text(app.nearby_list)
    assert "kitchen" in text and "  On its own" in text
    assert "aio" not in text, "already in this group: not 'nearby'"
    buttons = [w for w in _walk(app.nearby_list)
               if isinstance(w, Button) and w.cget("text") == "Add"]
    assert len(buttons) == 1


def test_a_card_lights_up_under_the_pointer(app):
    app.show_page("devices")
    app._render(app.api.status())
    app.root.update()
    card = app.dev_list.winfo_children()[0]
    card.event_generate("<Enter>")
    app.root.update()
    assert card.cget("highlightbackground") == app.C["accent"]


def test_a_right_click_offers_everything_that_can_be_done(app):
    app._render(app.api.status())
    card = app.dev_list.winfo_children()[0]

    class E:
        x_root = y_root = 0
    app._card_menu(E(), "aio")
    m = app._menu.items
    try:
        items = {label: m.state(label) for label in m.labels()}
        assert items["Details…"] == "normal" and items["Rename…"] == "normal"
        assert items["Remove from the group…"] == "normal"
        assert items["Control rights…"] == "disabled", "aio is switched off"
        assert card
    finally:
        app._menu.close()


# ------------------------------------------------------------ the copy
# Reported: "placing long sentence as description isn't good. Should be
# optimal, professional and impressive." Labels are short; the reasons are
# one hover away.

def _labels(w, out=None):
    out = [] if out is None else out
    try:
        t = w.cget("text")
        if t and isinstance(w, tk.Label):
            out.append(str(t))
    except tk.TclError:
        pass
    for c in w.winfo_children():
        _labels(c, out)
    return out


@pytest.mark.parametrize("page", ["overview", "devices", "arrange", "settings"])
def test_no_page_reads_like_a_paragraph(app, page):
    app.show_page(page)
    app._render(app.api.status())
    long = [t for t in _labels(app.pages[page]) if len(t) > 70]
    assert long == [], long


def test_the_overview_says_its_status_in_a_few_words(app):
    app._render(app.api.status())
    values = {k: row[1].cget("text") for k, row in app.status_rows.items()}
    assert values == {"sharing": "On", "connection": "Waiting for devices",
                      "security": "Password set", "control": "This device"}
    assert "Encrypted with a fresh key" in app.status_rows["security"][2].tip.text


def test_a_tooltip_shows_on_hover_and_goes(app):
    app.show_page("devices")
    app._render(app.api.status())
    app.root.update()
    tip = app.me_hint.tip
    tip.show()
    assert tip._tip is not None and tip._tip.winfo_exists()
    tip.hide()
    assert tip._tip is None


def test_a_placeholder_is_shown_but_never_read(tk_root):
    from link import ui_theme
    from link.ui_kit import Kit, field, placeholder
    top = tk.Toplevel(tk_root)
    try:
        kit = Kit(ui_theme.palette(top), ui_theme.fonts(top))
        e = field(top, kit)
        e.pack()
        hint = placeholder(e, kit, "word-word-word-word")
        top.update()
        assert e.get() == "" and hint.winfo_manager() == "place"
        e.insert(0, "tiger")
        assert e.get() == "tiger" and hint.winfo_manager() == ""
        e.delete(0, "end")
        assert hint.winfo_manager() == "place"
    finally:
        top.destroy()


def test_a_field_keeps_its_look_while_the_pointer_is_on_its_example_text(tk_root):
    """Reported: the password field "flashes". Its example text is a label of
    its own, laid over the field. Moving onto it, Tk tells the field the
    pointer has left - for a child of it - and ttk drew the field as if no one
    pointed at it, round an example still lit; moving off, lit again. Crossing
    the text made the box blink. These are the events Windows' Tk sends."""
    from link import ui_theme
    from link.ui_kit import Kit, field, placeholder
    top = tk.Toplevel(tk_root)
    try:
        kit = Kit(ui_theme.palette(top), ui_theme.fonts(top))
        e = field(top, kit)
        e.pack()
        hint = placeholder(e, kit, "word-word-word-word")
        top.update()
        lit, rest = kit.C["field_hover"], kit.C["field"]
        e.event_generate("<Enter>", detail="NotifyAncestor")
        top.update()
        assert "hover" in e.state() and hint.cget("bg") == lit
        e.event_generate("<Leave>", detail="NotifyInferior")      # onto the text
        hint.event_generate("<Enter>", detail="NotifyAncestor")
        assert "hover" in e.state(), "lit before anything is drawn, not after"
        top.update()
        assert "hover" in e.state() and hint.cget("bg") == lit
        hint.event_generate("<Leave>", detail="NotifyAncestor")   # off it
        e.event_generate("<Enter>", detail="NotifyInferior")
        top.update()
        assert "hover" in e.state() and hint.cget("bg") == lit
        e.event_generate("<Leave>", detail="NotifyAncestor")      # away
        top.update()
        assert "hover" not in e.state() and hint.cget("bg") == rest
        # Straight off the text and out of the field, in one move:
        e.event_generate("<Enter>", detail="NotifyVirtual")
        hint.event_generate("<Enter>", detail="NotifyNonlinear")
        top.update()
        hint.event_generate("<Leave>", detail="NotifyNonlinear")
        e.event_generate("<Leave>", detail="NotifyNonlinearVirtual")
        top.update()
        assert "hover" not in e.state() and hint.cget("bg") == rest
    finally:
        top.destroy()


# ------------------------------------------- resizing and copies, end to end
def test_a_copy_placed_on_the_page_is_in_force_on_the_link(app):
    app._render(app.api.status())
    app.show_page("arrange")
    app.arranger.select("aio")
    assert app.arr_btns["copy"].enabled
    app._arr_do("copy")
    app._apply_arrangement()
    lay = app.api.node.core.layout
    assert [p.key for p in lay.copies()] == [("aio", 1)]
    assert "copy_of" in str(app.api.status()["placement"])


def test_a_resized_box_is_in_force_on_the_link(app):
    app._render(app.api.status())
    app.arranger.desk.set_size("aio", 960, 540)
    app._apply_arrangement(app.arranger.boxes)
    m = app.api.node.core.layout.get("aio")
    assert (m.ww, m.wh) == (960, 540) and (m.w, m.h) == (1920, 1080)


def test_the_right_click_menu_offers_what_applies(app):
    app._render(app.api.status())
    app.show_page("arrange")
    app.arranger.select("aio")

    class E:
        x_root = y_root = 20
    app._arr_menu(E())
    try:
        m = app._menu.items
        assert m.state("Add a copy of aio") == "normal"
        assert m.state("Remove this copy") == "disabled"
        assert m.state("Actual size") == "disabled"
    finally:
        app._menu.close()


# ------------------------------------------------- finding the pointer
def test_find_the_pointer_is_always_in_reach(app, monkeypatch):
    called = []
    monkeypatch.setattr(app.api.node.core, "find",
                        lambda a=None: called.append(1) or __import__(
                            "link.node", fromlist=["Actions"]).Actions())
    for page in ("overview", "settings"):
        app.show_page(page)
        app.btn_find.invoke()
    assert called == [1, 1]


def test_shake_to_find_is_a_switch_that_applies_at_once(app):
    app._render(app.api.status())
    assert app.find_shake.get() is True
    app.find_shake.set(False)
    app._set_find_shake()
    assert app.api.node.core.find_on_shake is False
    assert app.api.cfg["find_on_shake"] is False
    assert app.api.status()["find_on_shake"] is False
    app.find_shake.set(True)
    app._set_find_shake()
    assert app.api.node.core.find_on_shake is True


def test_a_window_onto_the_service_points_at_the_services_log():
    """Help > Open log folder, and the Activity page, name the file the
    service writes - not this person's folder, where an old log may be."""
    here = ui_tk._log_path(False)
    there = ui_tk._log_path(True)
    assert here != there
    if sys.platform == "win32":
        assert there.lower().endswith(r"programdata\nishrolink\link.log")
    else:
        assert there == "/var/log/nishro-link/link.log"


def test_the_navigation_pane_holds_only_navigation(app):
    """Reported: Settings and Help looked no different from the status line
    and the two buttons under them. The pane is pages only now; the actions
    are on Home, next to who has control. The one exception, asked for later:
    Quit, at the very foot, under Help - it quits Nishro Link, not the window."""
    def texts(w, out):
        try:
            t = w.cget("text")
            if t:
                out.append(str(t))
        except tk.TclError:
            pass
        for c in w.winfo_children():
            texts(c, out)
        return out
    side = texts(app.sidebar, [])
    for gone in ("Release input", "Find the pointer", "Hide", "online"):
        assert not any(gone in t for t in side), gone
    assert "Quit" in side and "quit" not in app.nav, "an action, not a page"
    app.root.update()
    rows = [app.nav["settings"]["row"], app.nav["help"]["row"], app.actions["quit"]["row"]]
    ys = [r.winfo_y() for r in rows]
    assert ys == sorted(ys) and len(set(ys)) == 3, "Settings, Help, then Quit"
    for page in ("Home", "Devices", "Arrangement", "Activity", "Settings", "Help"):
        assert page in side
    home = app.pages["overview"]
    for btn in (app.btn_find, app.btn_release):
        w = btn
        while w is not None and w is not home:
            w = w.master
        assert w is home, "on the Home page"


# ---------------------------------------------------------------- Quit
def test_quit_in_the_window_stops_everything(app, monkeypatch, tmp_path):
    """Asked for: "an option in the app and the taskbar to quit Nishro Link
    fully". A window onto the service: Quit stops the service, then closes."""
    from link import service
    monkeypatch.setattr(service, "_quit_marker", lambda: tmp_path / "quit")
    app.remote = True
    monkeypatch.setattr(ui_tk.messagebox, "askokcancel", lambda *a, **k: True)
    asked, closed = [], []
    monkeypatch.setattr(service, "quit_everything",
                        lambda: asked.append(1) or {"ok": True})
    monkeypatch.setattr(app, "close", lambda: closed.append(1))
    app._quit_all()
    assert _until(app, lambda: closed), "the window closed"
    assert asked == [1]


def test_a_quit_that_failed_leaves_the_window_saying_why(app, monkeypatch, tmp_path):
    from link import service
    monkeypatch.setattr(service, "_quit_marker", lambda: tmp_path / "quit")
    app.remote = True
    monkeypatch.setattr(ui_tk.messagebox, "askokcancel", lambda *a, **k: True)
    monkeypatch.setattr(service, "quit_everything",
                        lambda: {"ok": False, "error": "access denied"})
    closed = []
    monkeypatch.setattr(app, "close", lambda: closed.append(1))
    app._quit_all()
    assert _until(app, lambda: "access denied" in app.msg.cget("text"))
    assert not closed


def test_a_quit_from_the_tray_closes_the_window(app, monkeypatch, tmp_path):
    import time
    from link import service
    monkeypatch.setattr(service, "_quit_marker", lambda: tmp_path / "quit")
    monkeypatch.setattr(service, "installed", lambda: False)
    app.remote = True
    closed = []
    monkeypatch.setattr(app, "close", lambda: closed.append(1))
    app._poll()
    assert not closed
    time.sleep(0.05)                           # Windows' clock ticks every 16 ms
    service.quit_everything()                  # what the tray's Quit does
    app._poll()
    assert closed


# ------------------------------------------------------- a public network
def test_a_public_network_is_shown_with_a_way_out(app):
    """Seen: five hours of "not connected" with nothing on screen to say why -
    the laptop's Wi-Fi had moved to a network Windows called Public."""
    s = app.api.status()
    app._render(dict(s, network_public=[]))
    assert app.net_box.winfo_manager() == ""
    app._render(dict(s, network_public=["Home-WiFi"]))
    assert app.net_box.winfo_manager() == "pack"
    assert "Home-WiFi" in app.net_text.cget("text")
    assert app.net_btn.cget("text") == "Make it private"
    app._render(dict(s, network_public=[]))
    assert app.net_box.winfo_manager() == ""


def test_make_it_private_asks_windows_then_looks_again(app, monkeypatch):
    from link import runtime
    asked = []
    monkeypatch.setattr(runtime, "make_private", lambda names: asked.append(names) or True)
    monkeypatch.setattr(runtime, "public_networks", lambda *a: [])
    app._render(dict(app.api.status(), network_public=["Home-WiFi"]))
    app._fix_network()
    assert _until(app, lambda: "Done" in app.msg.cget("text"))
    assert asked == [["Home-WiFi"]]


def test_a_declined_permission_prompt_does_not_claim_a_fix(app, monkeypatch):
    """Windows' prompt answered No: the network is still Public, and the window
    must say nothing changed - and let the person try again."""
    import threading
    from link import runtime
    answered = threading.Event()               # the prompt waits for the person
    monkeypatch.setattr(runtime, "make_private", lambda names: answered.wait(5) and False)
    monkeypatch.setattr(runtime, "public_networks", lambda *a: ["Home-WiFi"])
    app._render(dict(app.api.status(), network_public=["Home-WiFi"]))
    app._fix_network()
    assert not app.net_btn.enabled, "one prompt at a time"
    answered.set()
    assert _until(app, lambda: "declined" in app.msg.cget("text"))
    assert "Done" not in app.msg.cget("text")
    assert app.net_btn.enabled


def test_a_prompt_answered_after_a_while_is_still_heard(app, monkeypatch):
    """Windows' prompt waits for the person, for as long as they take, and the
    window waits with it: an answer 3 s on is still shown. (The tests' old
    wait, 100 rounds of about 20 ms, gave up first in 4 runs of 5.)"""
    import time
    from link import runtime

    def make_private(names):
        time.sleep(3)                  # the person reads it, then says No
        return False
    monkeypatch.setattr(runtime, "make_private", make_private)
    monkeypatch.setattr(runtime, "public_networks", lambda *a: ["Home-WiFi"])
    app._render(dict(app.api.status(), network_public=["Home-WiFi"]))
    app._fix_network()
    assert _until(app, lambda: "declined" in app.msg.cget("text")), \
        "an answer 3 s on never reached the window"
    assert app.net_btn.enabled


def test_a_network_windows_still_calls_public_is_said_so(app, monkeypatch):
    from link import runtime
    monkeypatch.setattr(runtime, "make_private", lambda names: True)
    monkeypatch.setattr(runtime, "public_networks", lambda *a: ["Home-WiFi"])
    app._render(dict(app.api.status(), network_public=["Home-WiFi"]))
    app._fix_network()
    assert _until(app, lambda: "still calls it a public network" in app.msg.cget("text"))


def test_make_it_private_with_nothing_public_asks_nothing(app, monkeypatch):
    from link import runtime
    asked = []
    monkeypatch.setattr(runtime, "make_private", lambda names: asked.append(names) or True)
    app._render(dict(app.api.status(), network_public=[]))
    app._fix_network()
    _until(app, lambda: False, timeout=0.2)
    assert asked == [], "no permission prompt for nothing"


def test_cancelling_quit_stops_nothing(app, monkeypatch, tmp_path):
    from link import service
    monkeypatch.setattr(service, "_quit_marker", lambda: tmp_path / "quit")
    app.remote = True
    monkeypatch.setattr(ui_tk.messagebox, "askokcancel", lambda *a, **k: False)
    asked, closed = [], []
    monkeypatch.setattr(service, "quit_everything", lambda: asked.append(1) or {"ok": True})
    monkeypatch.setattr(app, "close", lambda: closed.append(1))
    app._quit_all()
    _until(app, lambda: False, timeout=0.2)
    assert asked == [] and closed == []
    assert not (tmp_path / "quit").exists()


def test_quit_in_a_window_that_is_the_engine_quits_it_without_the_service(app, monkeypatch):
    """Started without the service (from source): this window's process runs
    the link itself, so Quit is its own quit - there is no service to stop."""
    from link import service
    app.remote = False
    quits = []
    monkeypatch.setattr(app, "_quit", lambda: quits.append(1))
    monkeypatch.setattr(service, "quit_everything", lambda: pytest.fail("stopped a service"))
    app._quit_all()
    assert quits == [1]


def test_the_quit_row_lights_up_under_the_pointer_like_the_pages(app):
    row = app.actions["quit"]["row"]
    app._nav_hover("quit", True)
    assert row.cget("bg") == app.C["card"]
    app._nav_hover("quit", False)
    assert row.cget("bg") == app.C["sidebar"]


def test_notifications_are_a_switch_that_applies_at_once(app):
    app._render(app.api.status())
    assert app.notify.get() is True
    app.notify.set(False)
    app._set_notify()
    assert app.api.cfg["notify"] is False
    assert app.api.status()["notify"] is False
    app.notify.set(True)
    app._set_notify()
    assert app.api.status()["notify"] is True


def test_the_notifications_switch_follows_the_service(app):
    s = app.api.status()
    app._render(dict(s, notify=False))
    assert app.notify.get() is False
    app._render(dict(s, notify=True))
    assert app.notify.get() is True


def test_a_refused_notifications_change_says_why(app, monkeypatch):
    monkeypatch.setattr(app.api, "command", lambda path, body: {"error": "the settings file is read-only"})
    app.notify.set(False)
    app._set_notify()
    assert "read-only" in app.msg.cget("text")


# ----------------------------------------------- Full, Lite and their switches
def test_the_mode_and_its_switches_apply_at_once_and_are_kept_apart(app):
    from link import features
    app._render(app.api.status())
    assert app.run_mode.get() == "full" and app.features_of.cget("text") == "In Full mode"
    assert {k: v.get() for k, v in app.feature_vars.items()} == \
        features.switches({"mode": "full"})
    app.feature_vars["move_windows"].set(True)
    app._set_feature("move_windows")
    assert app.api.node.move_windows is True

    app.run_mode.set("lite")
    app._set_run_mode()
    assert app.api.cfg["mode"] == "lite" and app.api.status()["mode"] == "lite"
    assert app.api.node.move_windows is False and app.api.node.drag_files is False
    assert app.features_of.cget("text") == "In Lite mode"
    assert {k: v.get() for k, v in app.feature_vars.items()} == \
        {"move_windows": False, "drag_files": False, "copy_images": True,
         "copy_signs": sys.platform == "win32",     # on where it costs nothing
         "keyboard_sign": False}
    app.feature_vars["copy_images"].set(False)
    app._set_feature("copy_images")
    assert app.api.node.copy_images is False

    app.run_mode.set("full")
    app._set_run_mode()
    assert {k: v.get() for k, v in app.feature_vars.items()} == \
        {"move_windows": True, "drag_files": True, "copy_images": True,
         "copy_signs": True, "keyboard_sign": False}
    assert app.api.node.copy_images is True, "Lite's switch, not Full's"


def test_the_window_follows_a_mode_changed_from_the_tray(app):
    s = app.api.status()
    app._render(dict(s, mode="lite", features={"move_windows": False, "drag_files": True,
                                               "copy_images": False}))
    assert app.run_mode.get() == "lite" and app.features_of.cget("text") == "In Lite mode"
    assert app.feature_vars["drag_files"].get() and not app.feature_vars["copy_images"].get()


def test_settings_show_each_feature_by_name(app):
    from link import features
    app.show_page("settings")
    said = " | ".join(all_text(app.root))
    for words in ["Performance", "Developer options", *[f.label for f in features.FEATURES]]:
        assert words in said, words
