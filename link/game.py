"""Game mode: a game holding the pointer gets the mouse's own movement.

Asked for (2026-12-29): "start raw mouse for games, also for browser games,
and need a game mode so mouse and keyboard inputs gets prioritized
properly". Reported before (2026-11-03): a browser game on the laptop saw no
movement from the AIO's mouse, while a mouse plugged into the laptop worked.

WHY A GAME SAW NOTHING. The computer being driven puts its pointer where the
driving mouse has taken it: SetCursorPos on Windows, an absolute position on
Linux. That is the right thing on a desktop - the pointer lands exactly, and
crossing an edge is exact - but it is no mouse movement. A game, or a
browser's pointer lock, reads the mouse's own movement (Windows' raw input,
Wayland's relative pointer), hides the pointer and holds it in place; a
pointer put somewhere is nothing to it.

WHAT GAME MODE DOES. Switched on for the whole group (NodeCore.set_game) -
in the window, the tray menu, or with GAME_KEYS - the computer whose screen
has the pointer watches for a game holding it (held_now, below), and says so
to the computer driving (protocol.held). That one then sends its mouse's own
counts (protocol.rel) instead of positions, which are played as mouse
movement (Injector.move_rel): what a game reads. While a game holds it the
pointer stays in the game - no edge is crossed - until the game lets go, as
it does at Esc, Alt+Tab or its own menu: the maintainer's choice, "Edge
paused". Then the pointer is picked up where the game left it.

And priority: the processes that carry the mouse and the keys are put ahead
of others on their computer (priority) - a game busy on every core must not
make the pointer wait for a turn - and shaking the mouse no longer finds the
pointer, since in a game a mouse is shaken all the time.

Pure where it can be: the decision is a function of what Windows says, so
the tests can ask it anything.
"""
from __future__ import annotations

import os
import sys

# The shortcut: Ctrl + the LEFT Alt + G, from any computer's keyboard. Left
# Alt only: Windows makes AltGr - the right Alt on many layouts - out of Ctrl
# and Alt, and AltGr+G types a letter on some of them.
GAME_KEY = 34                        # evdev KEY_G
SIGN_ON = ("Game mode on", "game")
SIGN_OFF = ("Game mode off", "game")


def sign(on: bool) -> tuple:
    return SIGN_ON if on else SIGN_OFF


# ------------------------------------------------------- a game holding it
def is_held(clip, screen, showing: bool, cursor, covers: bool) -> bool:
    """Does a program hold the pointer now, as a game does?

    `clip` is the rectangle the pointer is kept in (GetClipCursor) and
    `screen` the whole desktop's, both (left, top, right, bottom);
    `showing` whether the arrow is drawn and `cursor` its handle
    (GetCursorInfo); `covers` whether the window in front covers its whole
    monitor.

    Kept in a smaller rectangle than the desktop is a hold: games do it, and
    so does a browser's pointer lock. Hidden is one only in a window that
    fills its monitor: Windows also hides the arrow while someone types
    ("Hide pointer while typing"), and a film hides it when the mouse rests -
    in a window that does not fill the screen that is no game; and a hold
    that is not one is mended at the next movement, which shows the arrow.
    """
    if clip is not None and screen is not None:
        cw, ch = clip[2] - clip[0], clip[3] - clip[1]
        sw, sh = screen[2] - screen[0], screen[3] - screen[1]
        if 0 < cw < sw or 0 < ch < sh:
            return True
    hidden = (not showing) or not cursor
    return bool(hidden and covers)


def held_now(u=None) -> bool:
    """Windows: is the pointer held by the program in front now? Three
    calls, a few microseconds - asked at each movement played here."""
    import ctypes
    import ctypes.wintypes as wt
    u = u or ctypes.windll.user32

    class CURSORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD),
                    ("hCursor", wt.HANDLE), ("ptScreenPos", wt.POINT)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                    ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    r = wt.RECT()
    clip = None
    if u.GetClipCursor(ctypes.byref(r)):
        clip = (r.left, r.top, r.right, r.bottom)
    vx, vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    screen = (vx, vy, vx + u.GetSystemMetrics(78), vy + u.GetSystemMetrics(79))
    info = CURSORINFO()
    info.cbSize = ctypes.sizeof(CURSORINFO)
    showing, cursor = True, 1
    if u.GetCursorInfo(ctypes.byref(info)):
        showing, cursor = bool(info.flags & 0x1), info.hCursor
    covers = False
    if not showing or not cursor:
        hwnd = u.GetForegroundWindow()
        if hwnd:
            w = wt.RECT()
            m = MONITORINFO()
            m.cbSize = ctypes.sizeof(MONITORINFO)
            mon = u.MonitorFromWindow(hwnd, 2)          # MONITOR_DEFAULTTONEAREST
            if (u.GetWindowRect(hwnd, ctypes.byref(w)) and mon
                    and u.GetMonitorInfoW(mon, ctypes.byref(m))):
                mr = m.rcMonitor
                covers = (w.left <= mr.left and w.top <= mr.top
                          and w.right >= mr.right and w.bottom >= mr.bottom)
    return is_held(clip, screen, showing, cursor, covers)


# ------------------------------------------------------------- priority
_was = {}


def priority(on: bool) -> None:
    """Put this process ahead of others on its computer while game mode is
    on, and back after. A game keeps every core busy; the thread that plays
    the mouse here, or reads it to send, must not wait its turn behind it.
    Above normal, not real time: it never takes a core from Windows itself."""
    try:
        if sys.platform == "win32":
            _priority_windows(on)
        else:
            _priority_linux(on)
    except Exception:
        pass                         # a priority is never worth failing over


def _priority_windows(on: bool) -> None:
    import ctypes
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetPriorityClass.argtypes = [ctypes.c_void_p]
    k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    me = k.GetCurrentProcess()
    ABOVE_NORMAL = 0x8000
    if on:
        if "win" not in _was:
            _was["win"] = k.GetPriorityClass(me) or 0x20      # NORMAL
        k.SetPriorityClass(me, ABOVE_NORMAL)
    elif "win" in _was:
        k.SetPriorityClass(me, _was.pop("win"))


NICE_GAME = -5


def _priority_linux(on: bool) -> None:
    """Every thread of this process, as Linux keeps a nice value per thread:
    the service is root, so it may raise its own. Not root (run from source
    by a person), nothing changes. Back, every thread there is then - one
    started meanwhile took game mode's value from its maker - gets what it
    had, or the main thread's."""
    tasks = [int(t) for t in os.listdir("/proc/self/task")]
    if on:
        _was.setdefault("main", os.getpriority(os.PRIO_PROCESS, os.getpid()))
        for tid in tasks:
            _was.setdefault(tid, os.getpriority(os.PRIO_PROCESS, tid))
            os.setpriority(os.PRIO_PROCESS, tid, NICE_GAME)
    elif "main" in _was:
        main = _was.pop("main")
        for tid in tasks:
            try:
                os.setpriority(os.PRIO_PROCESS, tid, _was.get(tid, main))
            except OSError:
                pass                 # a thread that has ended since
        for tid in [t for t in _was if isinstance(t, int)]:
            _was.pop(tid)
