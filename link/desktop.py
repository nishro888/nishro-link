"""A machine's desktop: every monitor it has, as one screen with parts.

The link used to describe a machine by its PRIMARY monitor. On the test laptop that
is the 1366x768 panel, with a 1920x1080 display to its left - so the panel's
left edge, which Windows treats as the way onto the external display, was also
the link's left edge. Put the AIO on the left and every move onto the external
display went to the AIO instead.

So a machine's screen is its whole desktop: the bounding box of all its
monitors, with each monitor recorded as a part. Edges between monitors belong to
the operating system; the link only crosses at the outside of the box.

Coordinates: the OS numbers pixels from the primary monitor's corner, so a
display to the left has negative x. The link numbers them from the box's corner,
so everything is >= 0. to_os / from_os convert.
"""
from __future__ import annotations

import glob
import os
import sys
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Desktop:
    x: int                  # the bounding box, in the OS's own coordinates
    y: int
    w: int
    h: int
    parts: tuple = ()       # monitors as (x, y, w, h) inside the box; () = one
    # The main monitor, as one of the parts; () = one monitor, or not known.
    # Where GNOME starts its pointer (NodeCore.pointer_to_start). Not compared:
    # another main monitor changes no size, and the group need not hear of it.
    primary: tuple = field(default=(), compare=False)
    # Linux: a guess, made when the monitors could not be asked - nobody is
    # logged in yet, or xrandr failed: the first monitor the kernel lists,
    # and how many it lists (_linux). More than one, and the guess is short
    # of the desktop. 0: the monitors as the desktop has them. Not compared:
    # a guess the same size is the same desktop.
    guessed: int = field(default=0, compare=False)

    @property
    def size(self) -> tuple:
        return self.w, self.h

    def to_os(self, x: int, y: int) -> tuple:
        return int(x) + self.x, int(y) + self.y

    def from_os(self, x: int, y: int) -> tuple:
        return int(x) - self.x, int(y) - self.y


def from_monitors(rects, primary=None) -> Desktop:
    """The desktop spanned by these monitors, each (x, y, w, h) in OS terms;
    `primary` is the main one's, if known."""
    rects = [(int(x), int(y), int(w), int(h)) for x, y, w, h in rects
             if int(w) > 0 and int(h) > 0]
    if not rects:
        return Desktop(0, 0, 1920, 1080)
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[0] + r[2] for r in rects)
    y1 = max(r[1] + r[3] for r in rects)
    parts = tuple(sorted((x - x0, y - y0, w, h) for x, y, w, h in rects))
    if len(parts) == 1:
        parts = ()                      # one monitor filling the box
    main = ()
    if parts and primary is not None:
        px, py, pw, ph = (int(v) for v in primary)
        if (px, py, pw, ph) in rects:
            main = (px - x0, py - y0, pw, ph)
    return Desktop(x0, y0, x1 - x0, y1 - y0, parts, main)


def detect() -> Desktop:
    if sys.platform == "win32":
        return _windows()
    return _linux()


def _windows() -> Desktop:
    import ctypes
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    try:
        # Before any metric: on a scaled display GetSystemMetrics returns
        # logical pixels while the mouse hook reports physical ones.
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    rects = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wt.HMONITOR, wt.HDC,
                              ctypes.POINTER(wt.RECT), wt.LPARAM)

    def found(_mon, _dc, rc, _data):
        r = rc.contents
        rects.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1

    try:
        u.EnumDisplayMonitors(None, None, proc(found), 0)
    except Exception:
        rects = []
    if not rects:
        rects = [(0, 0, u.GetSystemMetrics(0) or 1920, u.GetSystemMetrics(1) or 1080)]
    return from_monitors(rects)


def parse_xrandr(text: str) -> list:
    """Monitor rectangles from `xrandr --listmonitors`, whose lines look like

        Monitors: 2
         0: +*DP-1 1920/527x1080/296+0+0  DP-1
         1: +HDMI-1 1366/344x768/193+1920+148  HDMI-1
    """
    import re
    out = []
    for line in (text or "").splitlines():
        m = re.search(r"(\d+)/\d+x(\d+)/\d+\+(-?\d+)\+(-?\d+)", line)
        if m:
            w, h, x, y = (int(v) for v in m.groups())
            out.append((x, y, w, h))
    return out


def xrandr_primary(text: str):
    """The main monitor's rectangle in `xrandr --listmonitors` - the one whose
    name is marked "*" - or None. Under GNOME's Wayland session too: Mutter
    marks XWayland's main output as its own main monitor (meta-xwayland.c)."""
    import re
    for line in (text or "").splitlines():
        if re.match(r"\s*\d+:\s*\+?\*", line):
            found = parse_xrandr(line)
            if found:
                return found[0]
    return None


def _linux() -> Desktop:
    # xrandr lists every monitor with its position, under X11 and under GNOME's
    # Wayland session (through XWayland), which is as much of the compositor's
    # arrangement as an ordinary program can see. Failing that, a guess: one
    # monitor from the kernel's mode list (Desktop.guessed).
    # As the system service there is no display of our own: ask inside the
    # logged-in session (session.py), and at the login screen fall through.
    try:
        import subprocess
        from . import session
        r = session.run(["xrandr", "--listmonitors"], capture_output=True,
                        text=True, timeout=3)
        rects = parse_xrandr(r.stdout) if r.returncode == 0 else []
        if rects:
            return from_monitors(rects, xrandr_primary(r.stdout))
    except (OSError, subprocess.SubprocessError, LookupError):
        pass
    found = _kernel_monitors()
    if found:
        w, h = found[0]
        return Desktop(0, 0, w, h, guessed=len(found))
    return Desktop(0, 0, 1920, 1080, guessed=1)


DRM_MODES = "/sys/class/drm/*/modes"   # a connector's modes, the preferred first
DRM_CONNECTORS = "/sys/class/drm/card*-*"   # one a connector: card1-HDMI-A-1
_HOMES = {}                                 # uid -> home, as the system has it


def signs(drm=DRM_CONNECTORS, runtime="/run/user", home_of=None) -> tuple:
    """Linux: a value that changes when the monitors may have - read from
    small files only, no program started, so it can be read every half
    second, and the monitors asked (xrandr, a program run as the person)
    only when it changes (Node._watch_displays).

    What the kernel says of each connector: a monitor in it or not
    (status), in use or not (enabled) - plugged in, unplugged, turned on or
    off. And when each person logged in last kept a change in GNOME's
    Settings (~/.config/monitors.xml): a new size, scale or arrangement,
    which the kernel does not see."""
    kernel = []
    for d in sorted(glob.glob(drm)):
        row = [os.path.basename(d)]
        for name in ("status", "enabled"):
            try:
                with open(os.path.join(d, name)) as f:
                    row.append(f.read().strip())
            except OSError:
                row.append(None)
        kernel.append(tuple(row))
    kept = []
    for d in sorted(glob.glob(os.path.join(runtime, "*"))):
        try:
            uid = int(os.path.basename(d))
        except ValueError:
            continue
        if uid < 1000:
            continue                        # the login screen's: a system user's
        try:
            home = (home_of or _home_of)(uid)
            saved = os.path.join(home, ".config", "monitors.xml")
            kept.append((uid, os.stat(saved).st_mtime_ns))
        except (OSError, KeyError):
            kept.append((uid, None))        # none kept yet, or not GNOME
    return tuple(kernel), tuple(kept)


def _home_of(uid: int) -> str:
    if uid not in _HOMES:
        import pwd
        _HOMES[uid] = pwd.getpwuid(uid).pw_dir
    return _HOMES[uid]


def _kernel_monitors() -> list:
    """The monitors plugged in, as the kernel lists them: each one's first
    mode (w, h), in the order of their connectors. Their arrangement is the
    desktop's to say. A connector with nothing in it has no modes."""
    out = []
    for f in sorted(glob.glob(DRM_MODES)):
        try:
            with open(f) as modes:
                line = modes.readline().strip().lower()
            if "x" in line:
                w, h = line.split("x")[:2]
                out.append((int(w), int(h.split()[0])))
        except Exception:
            continue
    return out
