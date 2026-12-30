"""What is on: two modes, and a switch for each feature that costs something.

Asked for (2026-12-01): "run litely including basic things like mouse and
keyboard sharing all features and clipboard or file copy paste, the rarely
used and high intensity features should be stopped" - "controllable", and
fit for computers with 8 GB of memory.

Each mode keeps switches of its own (Settings -> Developer options), so
trying something in Lite changes nothing in Full, and going back brings back
what was there. The mouse, the keyboard, and copying text and files have no
switch: they are what Nishro Link is.

**Nothing else in the program asks which mode it is.** A feature asks whether
it is on, and a limited one asks for its limit; both are given to the node in
one call (Node.set_features), which does whatever a change needs - windows
brought home, a drag left to end first. A mode asked about in twenty places
is a mode that is wrong in one of them.

PROCESSES and LOOPS below list what runs, and when. A new helper process, or
a new loop that looks at something again and again, has to be added there
with the feature it belongs to: test_features.py compares both with the
source, so nothing starts running in Lite without anyone deciding it should.
"""
from __future__ import annotations

import sys
from typing import NamedTuple

from . import winmove

FULL, LITE = "full", "lite"
MODES = (FULL, LITE)


class Feature(NamedTuple):
    key: str
    label: str              # in the window
    full: bool              # each mode's switch, until someone sets it
    lite: bool
    about: str              # one sentence: what it costs


FEATURES = (
    Feature("move_windows", "Move windows between computers", False, False,
            "Switch it on on both computers. A moved window's pictures, and "
            "what you type into it, travel to the other computer, encrypted "
            "like everything else. The heaviest feature while it is used; in "
            "Lite, one window at a time and up to 10 pictures a second."),
    # On Windows the helper runs anyway while another computer is linked
    # (Node._keep_helper): dragging keeps it up only while none is.
    Feature("drag_files", "Drag files to another computer", True, False,
            ("Keeps a small helper running even with no other computer "
             "linked. " if sys.platform == "win32" else
             "Keeps a small helper running all the time. ")
            + "With this off, the pointer stays on this computer while the "
            "left button is held. Copying and pasting files works either way."),
    Feature("copy_images", "Copy images", True, True,
            "Only while one is copied - a 4K screenshot then takes about "
            "60 MB for a moment."),
    # Drawn by the desk agent on Windows, which is there anyway; on Linux by
    # the paste helper's GTK process, which then has to stay up.
    Feature("copy_signs", "Signs by the pointer", True, sys.platform == "win32",
            "Copied, Cut, Pasted: a small sign at the arrow for a second. On "
            "Windows it costs nothing worth counting; on Linux it keeps the "
            "small helper running, as dragging files does."),
    # Off until switched on (2026-12-30, the maintainer: "no needed, you can
    # keep it but can be enabled/disabled, by default disabled").
    Feature("keyboard_sign", "Keyboard sign", False, False,
            "Keyboard \u2192 aio by the arrow for a second, when the typing "
            "moves to another computer. It costs what the signs above do."),
)
KEYS = tuple(f.key for f in FEATURES)


class Limits(NamedTuple):
    windows: int            # on another screen, or shown here, at once
    fps: float              # pictures a second of each, at most
    # Linux, where asking for the monitors runs a program: how often while
    # they may be changing (a sign of it seen: Node._watch_displays) - and
    # otherwise, for what no sign shows.
    displays_s: float
    displays_quiet_s: float


LIMITS = {
    FULL: Limits(windows=winmove.MOST_AWAY, fps=winmove.MAX_FPS, displays_s=3.0,
                 displays_quiet_s=30.0),
    LITE: Limits(windows=1, fps=10.0, displays_s=15.0, displays_quiet_s=60.0),
}


# When something runs: always, in both modes; only while something is under
# way, ending by itself; or - a feature's key, or a few - only for those.
ALWAYS, BRIEFLY = "always", "briefly"
HELPER = ("drag_files", "copy_signs", "keyboard_sign")   # the paste helper: signs only on Linux

PROCESSES = {               # start.HELPERS
    "--tray": ALWAYS,
    "--agent": ALWAYS,                  # Windows: its hands on the desktop
    # And while what was copied on another computer - files, text, an image
    # - may be pasted here: it holds the promise (paste.py). About 14 MB
    # (the laptop, 2026-12-29); it goes 10 s after the promise does. On
    # Windows, where it holds text and images too, it stays while another
    # computer is linked, in both modes (Node._keep_helper).
    "--paste-helper": HELPER,
    "--drag-picture": HELPER,           # Linux
    "--window-host": "move_windows",
    "--list-windows": BRIEFLY,
    "--windows-back": BRIEFLY,
    "--clipboard-files": BRIEFLY,
}

LOOPS = {                   # module.function: one that pauses and looks again
    "agent.AgentHub._supervise": ALWAYS,
    "agent.run": ALWAYS,
    "bangla_gate.Gate._run": ALWAYS,    # looks only while another computer drives
    # Linux: the desktop's mouse settings, which the pointer's place (edges,
    # the copy sign) is worked out with - a stat every 10 s, gsettings only
    # when that file changed.
    "capture_linux.LinuxCapture._watch_settings": ALWAYS,
    "control_api.ControlAPI.watch_network": ALWAYS,
    "node.Node.run": ALWAYS,
    "node.Node._serve": ALWAYS,
    "node.Node._connect_loop": ALWAYS,
    "node.Node._heartbeat": ALWAYS,
    "node.Node._keep_awake": ALWAYS,
    "node.Node._clipboard": ALWAYS,
    "node.Node._log_worker": ALWAYS,
    # Linux: small files every half second - the kernel's connectors, GNOME's
    # monitors.xml, a person's desktop starting (for the pointer's start, the
    # edges and the copy sign: logind only when one has) - and xrandr only
    # when one changed, or twice a minute; less often in Lite.
    "node.Node._watch_displays": ALWAYS,
    "service.follow_person": ALWAYS,
    "tray.Tray.loop": ALWAYS,
    "node.Node._picture_sender": "drag_files",
    "tray.Tray._arrived": "move_windows",
    "window_service._end": "move_windows",
    "window_win.Window._put_the_bit_back": "move_windows",
    "winmove.HomeSession._capture_loop": "move_windows",
    "winmove.AwaySession._send_events": "move_windows",
    "control_api.ControlAPI._join.run": BRIEFLY,
    "files.send_over": BRIEFLY,
    # Linux: while GNOME's ripple shows, its setting kept on for the last one.
    "inject.locate_gnome": BRIEFLY,
    "nishro_link.attach": BRIEFLY,
    "nishro_link._find_service": BRIEFLY,
    "node.Node._clip_room": BRIEFLY,
    "node.Node.invite": BRIEFLY,
    "paste.PasteBroker._watchdog": BRIEFLY,
    # While a paste waits for text or an image: 15 s and a second a MB at most.
    "paste.PasteBroker._value_watchdog": BRIEFLY,
    # Linux, the service, with fanotify: only while a paste is held on a
    # stand-in, a look each second for one with nothing coming.
    "standins.StandIns._watch": BRIEFLY,
    "service.control": BRIEFLY,
}


def mode(cfg: dict) -> str:
    """The mode in the settings - Full for anything else found there."""
    m = cfg.get("mode")
    return m if m in MODES else FULL


def set_mode(cfg: dict, which: str) -> None:
    if which not in MODES:
        raise ValueError(f"mode must be {' or '.join(MODES)}, not {which!r}")
    cfg["mode"] = which


def _saved(cfg: dict, which: str) -> dict:
    """Where a mode's switches are kept. Full's are the settings' own names,
    as move_windows always was, so an older version still finds it."""
    if which == FULL:
        return cfg
    kept = cfg.get(which)
    return kept if isinstance(kept, dict) else {}


def switches(cfg: dict, which: str = None) -> dict:
    """{feature: is it on} in a mode - the one in force unless said."""
    which = which or mode(cfg)
    saved = _saved(cfg, which)
    out = {}
    for f in FEATURES:
        on = saved.get(f.key)
        out[f.key] = getattr(f, which) if on is None else bool(on)
    return out


def set_switch(cfg: dict, key: str, on: bool, which: str = None) -> None:
    """Set one switch in a mode - the one in force unless said - and leave
    the other mode's alone."""
    if key not in KEYS:
        raise ValueError(f"there is no feature called {key!r}")
    which = which or mode(cfg)
    if which == FULL:
        cfg[key] = bool(on)
    else:
        cfg[which] = dict(_saved(cfg, which), **{key: bool(on)})
