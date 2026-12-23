"""Light and dark, and controls that are real controls.

Asked for as "dark/night mode, proper buttons, proper software UI for Windows,
not just looking like a webpage". The buttons were coloured labels: no focus,
no keyboard, no pressed state. They are ttk widgets in Windows 11's look now.
"""
import json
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

from link import ui_theme                                  # noqa: E402
from link.ui_kit import Button, Segmented, Toggle, field   # noqa: E402
from test_ui_tk import all_text, app, tk_root              # noqa: E402,F401


def saved():
    return json.loads(open(ui_theme.PREF_PATH, encoding="utf-8").read())["mode"]


# ------------------------------------------------------------ the modes
def test_it_starts_in_the_mode_chosen_last(app):
    assert app.theme_pref == "dark" and ui_theme.current() == "dark"
    assert app.root.cget("bg") == ui_theme.DARK["bg"]
    assert ttk.Style(app.root).theme_use() == "sun-valley-dark", ui_theme.problem


def test_switching_redraws_everything_in_the_other_theme(app):
    app.show_page("devices")
    app.set_theme("light")
    app.root.update()
    try:
        assert ui_theme.current() == "light" and saved() == "light"
        assert ttk.Style(app.root).theme_use() == "sun-valley-light", ui_theme.problem
        assert app.C["bg"] == ui_theme.LIGHT["bg"]
        assert app.root.cget("bg") == ui_theme.LIGHT["bg"]
        assert app.sidebar.cget("bg") == ui_theme.LIGHT["sidebar"]
        assert app.page == "devices", "the same page, redrawn"
        assert app.arranger.C["surface"] == ui_theme.LIGHT["surface"]
    finally:
        app.set_theme("dark")
    assert app.root.cget("bg") == ui_theme.DARK["bg"]


def test_the_window_works_after_a_switch(app):
    app.set_theme("light")
    try:
        app._render(app.api.status())
        for name in app.nav:
            app.show_page(name)
            app.root.update()
        assert "laptop" in " ".join(all_text(app.pages["devices"]))
        app.sharing_switch._flip()
        assert app.api.status()["enabled"] is False
        app.sharing_switch._flip()
    finally:
        app.set_theme("dark")


def test_a_switch_closes_open_dialogs_first(app):
    details = app._details("aio")
    app.set_theme("light")
    try:
        assert not details._alive
        assert app._dialogs == []
    finally:
        app.set_theme("dark")


def test_system_follows_the_computer(app, monkeypatch):
    monkeypatch.setattr(ui_theme, "system_mode", lambda: "light")
    app.set_theme("system")
    try:
        assert saved() == "system" and ui_theme.current() == "light"
    finally:
        app.set_theme("dark")


def test_choosing_what_is_already_shown_redraws_nothing(app, monkeypatch):
    monkeypatch.setattr(ui_theme, "system_mode", lambda: "dark")
    before = app.sidebar
    app.set_theme("system")
    assert app.sidebar is before and saved() == "system"


def test_an_unknown_or_unreadable_choice_is_system(tmp_path, monkeypatch):
    p = tmp_path / "ui.json"
    monkeypatch.setattr(ui_theme, "PREF_PATH", str(p))
    assert ui_theme.load_pref() == "system"            # none yet
    p.write_text("{not json", encoding="utf-8")
    assert ui_theme.load_pref() == "system"
    p.write_text('{"mode": "purple"}', encoding="utf-8")
    assert ui_theme.load_pref() == "system"
    ui_theme.save_pref("light")
    assert ui_theme.load_pref() == "light"


# ------------------------------------------------------- where to choose
def test_the_theme_is_chosen_in_settings(app):
    app._theme_var.set("light")
    app.set_theme(app._theme_var.get())
    try:
        assert ui_theme.current() == "light" and saved() == "light"
    finally:
        app.set_theme("dark")


def test_settings_has_the_theme_under_appearance(app):
    text = all_text(app.pages["settings"])
    assert "Appearance" in text
    for word in ("System", "Light", "Dark"):
        assert word in text


# ------------------------------------------------------ real controls
def test_the_controls_are_real_widgets(app):
    frame = tk.Frame(app.main, bg=app.C["bg"])
    b = Button(frame, app.kit, "Go", kind="primary")
    t = Toggle(frame, app.kit, tk.BooleanVar(master=frame))
    e = field(frame, app.kit)
    s = Segmented(frame, app.kit, (("a", "A"), ("b", "B")),
                  tk.StringVar(master=frame, value="a"))
    assert isinstance(b, ttk.Button) and b.cget("style") == "Accent.TButton"
    assert isinstance(t, ttk.Checkbutton) and "Switch" in t.cget("style")
    assert isinstance(e, ttk.Entry)
    assert all(isinstance(r, ttk.Radiobutton) for r in s._items.values())
    b.set_enabled(False)
    assert "disabled" in b.state()
    frame.destroy()


def test_a_control_on_a_card_is_drawn_for_the_card(app):
    card = tk.Frame(app.main, bg=app.C["card"])
    b = Button(card, app.kit, "Go")
    style = str(b.cget("style"))
    assert style.endswith(".TButton") and style != "TButton"
    assert ttk.Style(app.root).lookup(style, "background") == app.C["card"]
    card.destroy()


def test_the_title_bar_follows_the_theme(app, monkeypatch):
    calls = []
    monkeypatch.setattr(ui_theme, "title_bar", lambda w, **kw: calls.append(
        ui_theme.current()))
    app.set_theme("light")
    app.set_theme("dark")
    assert calls == ["light", "dark"]


def test_the_theme_files_ship_with_their_licence():
    for name in ("sv.tcl", "light.tcl", "dark.tcl", "sprites_light.tcl",
                 "sprites_dark.tcl", "spritesheet_light.png",
                 "spritesheet_dark.png", "LICENSE"):
        assert (ui_theme.THEME_DIR / name).is_file(), name
    assert "MIT License" in (ui_theme.THEME_DIR / "LICENSE").read_text()


# ------------------------------------------------------------ drawing cost
# What the theme hands ttk, recorded while sv.tcl loads, in a Tk of its own:
# every image element it creates, with its pictures and options, and each
# theme's pictures by name - I, as cut from the sprite sheet, and T, tiled.
_RECORD = r"""
import base64, json, sys
import tkinter as tk
r = tk.Tk()
r.withdraw()
calls = []
cb = r.register(lambda *a: calls.append(a[0]))
r.tk.call("trace", "add", "execution", "ttk::style", "enter", cb)
r.tk.call("source", sys.argv[1])
r.tk.call("trace", "remove", "execution", "ttk::style", "enter", cb)
out, theme, wanted = {}, None, set()
words = lambda s: [str(x) for x in r.tk.splitlist(s)]   # s: a string
for c in calls:
    w = words(c)
    if w[1:3] == ["theme", "create"]:
        theme = w[3]
        out[theme] = {"elements": {}}
    elif w[1:3] == ["element", "create"] and len(w) > 5 and w[4] == "image":
        spec = words(w[5])
        images = [spec[0]] + list(spec[2::2])
        out[theme]["elements"][w[3]] = {"images": images,
                                        "options": dict(zip(w[6::2], w[7::2]))}
        wanted.update(images)
for theme, ns in (("sun-valley-dark", "sv_dark"), ("sun-valley-light", "sv_light")):
    for k in ("I", "T"):
        out[theme][k] = dict(zip(*[iter(words(            # eval: a string
            r.tk.eval(f"array get ttk::theme::{ns}::{k}")))] * 2))
        wanted.update(out[theme][k].values())
pictures, sizes = {}, {}
for name in wanted:
    png = r.tk.call(name, "data", "-format", "png")
    if isinstance(png, bytes):
        png = base64.b64encode(png).decode()
    pictures[name] = png
    sizes[name] = [int(r.tk.call("image", d, name)) for d in ("width", "height")]
print(json.dumps({"themes": out, "pictures": pictures, "sizes": sizes}))
"""

# The elements the windows use; sizes they are drawn at in the main window,
# and the pieces each may take there. Measured: buttons up to 140 x 30, boxes
# mostly up to 200 wide but one 1212 x 38, a scrollbar up to 12 x 886.
_USED = {"Button.button": [((150, 32), 9)],
         "Toolbutton.button": [((150, 32), 9)],
         "AccentButton.button": [((150, 32), 9)],
         "ToggleButton.button": [((150, 32), 9)],
         "Entry.field": [((200, 40), 9), ((1212, 38), 30)],
         "Vertical.Scrollbar.trough": [((12, 886), 9)],
         "Vertical.Scrollbar.thumb": [((12, 886), 9)]}


@pytest.fixture(scope="module")
def theme_load():
    import subprocess
    done = subprocess.run([sys.executable, "-c", _RECORD,
                           str(ui_theme.THEME_DIR / "sv.tcl")],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _size(theme_load, name):
    return tuple(theme_load["sizes"][name])


def _picture(theme_load, name):
    """Its pixels, alpha included - which only a PNG of it gives in Tk 8.6;
    read with Pillow (the tests' own; a system's Python may lack it)."""
    import base64
    import io
    Image = pytest.importorskip("PIL.Image")
    return Image.open(io.BytesIO(base64.b64decode(
        theme_load["pictures"][name]))).convert("RGBA")


def _border(spec):
    """ttk's -border: one to four numbers, left top right bottom - right is
    left, top is left and bottom is top where they are not given."""
    v = [int(x) for x in str(spec).replace("{", "").replace("}", "").split()]
    left = v[0]
    top = v[1] if len(v) > 1 else left
    right = v[2] if len(v) > 2 else left
    return left, top, right, v[3] if len(v) > 3 else top


def _pieces(size, border, drawn):
    """How many times ttk draws from an image to fill `drawn`: the corners, then
    the edges and the middle each repeated in pieces the size of the image's."""
    import math
    (iw, ih), (left, top, right, bottom), (w, h) = size, border, drawn
    mw, mh = iw - left - right, ih - top - bottom
    across = math.ceil((w - left - right) / mw) if mw > 0 else 0
    down = math.ceil((h - top - bottom) / mh) if mh > 0 else 0
    cols = (left > 0) + across + (right > 0)
    rows = (top > 0) + down + (bottom > 0)
    return cols * rows


def test_a_control_is_drawn_in_a_few_pieces_not_hundreds(theme_load):
    """ttk draws an image element with -border by tiling its edges and middle,
    one piece at a time, at every redraw - and each piece goes through Tk
    8.6's alpha blending. The theme's pictures are 20 px (the flat button's
    10, with a middle of 2), so a 200 x 32 button was drawn in 72 pieces and a
    flat one in about 1,400: 5-240 ms a redraw on the laptop, where Windows'
    own theme takes 0.5-1.6 ms (2026-12-23). Drawn from pictures tiled once,
    about as large as the controls usually are, a control takes nine pieces,
    and the widest box a few more."""
    for theme, t in theme_load["themes"].items():
        for element, sizes in _USED.items():
            e = t["elements"][element]
            border = _border(e["options"]["-border"])
            for name in e["images"]:
                size = _size(theme_load, name)
                for drawn, most in sizes:
                    n = _pieces(size, border, drawn)
                    assert n <= most, f"{theme} {element} at {drawn}: {n} pieces from {size}"


def test_the_tiled_pictures_are_the_themes_own_pixels(theme_load):
    """Each is its picture from the sprite sheet tiled the way ttk tiles it:
    the corners as they are, each edge and the middle repeated from its own
    top left - so a control looks exactly as it did, pixel for pixel."""
    for theme, t in theme_load["themes"].items():
        tiled = {v: k for k, v in t["T"].items()}
        for element in _USED:
            e = t["elements"][element]
            left, top, right, bottom = _border(e["options"]["-border"])
            for name in e["images"]:
                assert name in tiled, f"{theme} {element}: {name} is not tiled"
                src = _picture(theme_load, t["I"][tiled[name]])
                got = _picture(theme_load, name)
                (iw, ih), (w, h) = src.size, got.size
                assert (w - left - right) % (iw - left - right) == 0 and \
                    (h - top - bottom) % (ih - top - bottom) == 0, \
                    "a whole number of middles, or a larger control breaks the pattern"

                def at(x, edge0, edge1, have, want):
                    if x < edge0:
                        return x
                    if x >= want - edge1:
                        return have - (want - x)
                    return edge0 + (x - edge0) % (have - edge0 - edge1)
                s, g = src.load(), got.load()
                for y in range(h):
                    sy = at(y, top, bottom, ih, h)
                    for x in range(w):
                        sx = at(x, left, right, iw, w)
                        assert g[x, y] == s[sx, sy], (theme, element, x, y)


def test_controls_ask_for_the_size_they_always_did(theme_load):
    """ttk takes an image element's size from its first picture, unless told
    -width and -height: a tiled one would make every button 152 x 32 at the
    least. The elements say the size of the picture they were made from."""
    for theme, t in theme_load["themes"].items():
        tiled = {v: k for k, v in t["T"].items()}
        for element in _USED:
            e = t["elements"][element]
            first = e["images"][0]
            want = _size(theme_load, t["I"][tiled[first]] if first in tiled else first)
            got = (int(e["options"].get("-width", -1)),
                   int(e["options"].get("-height", -1)))
            assert got == want, f"{theme} {element}: asks for {got}, was {want}"


@pytest.mark.parametrize("scheme, gtk, env, want", [
    ("'prefer-dark'", "'Yaru'", "", "dark"),
    ("'prefer-light'", "'Yaru-dark'", "", "light"),
    ("'default'", "'Yaru'", "", "light"),
    # The AIO: no colour-scheme key at all, dark only by the theme's name.
    (None, "'Yaru-sage-dark'", "", "dark"),
    (None, "'Adwaita'", "", "light"),
    (None, None, "Adwaita:dark", "dark"),
    (None, None, "", "light"),
])
def test_linux_desktops_are_read_as_they_say(monkeypatch, scheme, gtk, env, want):
    import subprocess

    class R:
        def __init__(self, out):
            self.stdout, self.returncode = (out or "") + "\n", 0 if out else 1

    def fake_run(args, **kw):
        if args[0] != "gsettings":
            raise OSError
        return R({"color-scheme": scheme, "gtk-theme": gtk}[args[-1]])
    monkeypatch.setattr(ui_theme.sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("GTK_THEME", env)
    assert ui_theme.system_mode() == want
