"""Game mode against the real Windows: what a game reads (game.py, inject.py).

A game that turns with the mouse reads Raw Input - so does a browser's
pointer lock, with unadjusted movement - not where the pointer is. These
register a hidden window for raw mouse input, as a game does, and look at
what arrives. The pointer is moved a few pixels and put back; only this
test's own events (they carry MARK) are looked at, so a person using the
computer meanwhile, or Nishro Link playing another computer's mouse here,
changes nothing.

Asked for (2026-12-29): "raw mouse for games, also for browser games". The
first test is why: a placed pointer is no movement to a game.
"""
import sys
import threading
import time

import pytest

# As test_inject_win: off Windows even importing what is below fails.
if sys.platform != "win32":
    pytest.skip("Windows' raw input", allow_module_level=True)

import ctypes                                                # noqa: E402
import ctypes.wintypes as wt                                 # noqa: E402

from link import game                                        # noqa: E402
from link.inject import WindowsInjector                      # noqa: E402

MARK = 0x4E4C5447
WM_INPUT, RID_INPUT, RIM_TYPEMOUSE = 0x00FF, 0x10000003, 0
RIDEV_INPUTSINK, HWND_MESSAGE = 0x00000100, -3
MOUSE_MOVE_ABSOLUTE = 0x01


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT),
                ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD),
                ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", wt.USHORT), ("usButtonFlags", wt.USHORT),
                ("usButtonData", wt.USHORT), ("_pad", wt.USHORT),
                ("ulRawButtons", wt.ULONG), ("lLastX", wt.LONG),
                ("lLastY", wt.LONG), ("ulExtraInformation", wt.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


class RawWatcher:
    """A hidden window that gets the mouse's raw input, as a game's does -
    with RIDEV_INPUTSINK, so also while another window is in front. On its
    own thread, which made the window and so gets its messages."""

    def __init__(self):
        self.seen = []
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.u.CreateWindowExW.restype = wt.HWND
        self.u.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        self.u.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p,
                                           ctypes.POINTER(wt.UINT), wt.UINT]
        self.u.GetRawInputData.restype = wt.UINT
        self.u.DestroyWindow.argtypes = [wt.HWND]
        self.ok = False
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        self._ready.wait(5)
        time.sleep(0.2)

    def _pump(self):
        hwnd = self.u.CreateWindowExW(0, "STATIC", "raw input", 0, 0, 0, 0, 0,
                                      wt.HWND(HWND_MESSAGE), None, None, None)
        dev = RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK, hwnd)    # the mouse
        self.ok = bool(hwnd) and bool(self.u.RegisterRawInputDevices(
            ctypes.byref(dev), 1, ctypes.sizeof(dev)))
        self._ready.set()
        msg = wt.MSG()
        try:
            while self.ok and not self._stop.is_set():
                while self.u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == WM_INPUT:
                        self._read(msg.lParam)
                    self.u.TranslateMessage(ctypes.byref(msg))
                    self.u.DispatchMessageW(ctypes.byref(msg))
                self._stop.wait(0.01)
        finally:
            if hwnd:
                # Raw input for this process ends with its window.
                dev = RAWINPUTDEVICE(1, 2, 0x00000001, None)   # RIDEV_REMOVE
                self.u.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev))
                self.u.DestroyWindow(hwnd)

    def _read(self, handle):
        ri = RAWINPUT()
        size = wt.UINT(ctypes.sizeof(ri))
        n = self.u.GetRawInputData(wt.HANDLE(handle), RID_INPUT, ctypes.byref(ri),
                                   ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
        if n in (0, 0xFFFFFFFF) or ri.header.dwType != RIM_TYPEMOUSE:
            return
        m = ri.mouse
        if m.ulExtraInformation == MARK:
            self.seen.append({"absolute": bool(m.usFlags & MOUSE_MOVE_ABSOLUTE),
                              "x": m.lLastX, "y": m.lLastY})

    def moves(self, timeout=2.0, how_many=0):
        end = time.monotonic() + timeout
        while time.monotonic() < end and len(self.seen) < how_many:
            time.sleep(0.02)
        time.sleep(0.1)
        return list(self.seen)

    def stop(self):
        self._stop.set()
        self._thread.join(2)


@pytest.fixture
def raw():
    w = RawWatcher()
    if not w.ok:
        w.stop()
        pytest.skip("could not register for raw input")
    try:
        yield w
    finally:
        w.stop()


@pytest.fixture
def injector():
    inj = WindowsInjector()
    inj.MARK = MARK
    home = inj._pos()
    try:
        yield inj
    finally:
        inj.u.SetCursorPos(*home)


def test_a_placed_pointer_is_no_movement_to_a_game(raw, injector):
    """Why game mode exists: the pointer put somewhere, as it is for another
    computer's mouse, gives a game nothing to turn by. (Windows may be given
    one absolute movement, to keep the arrow drawn; a game reading the
    mouse's counts takes no movement from it.)"""
    x, y = injector._pos()
    for i in range(1, 6):
        injector.move_abs(x + 4 * i - injector.ox, y - injector.oy)
    moved = [m for m in raw.moves() if not m["absolute"]]
    assert moved == []


def test_a_games_movement_reaches_raw_input_as_the_counts_sent(raw, injector):
    """In game mode the driving mouse's counts are played as movement: a game
    reading raw input gets exactly them, one by one, in order."""
    sent = [(7, -3), (5, 4), (-2, 0), (0, -9)]
    for dx, dy in sent:
        injector.move_rel(dx, dy)
    got = raw.moves(how_many=len(sent))
    assert [(m["x"], m["y"]) for m in got] == sent
    assert not any(m["absolute"] for m in got)


def test_positions_from_an_older_computer_become_movement_while_a_game_holds_it(raw, injector):
    """A 1.2 driving sends positions only. While a game holds the pointer,
    each is played as the movement from the one before."""
    injector.held_now = lambda: True
    injector.game(True)
    try:
        x, y = injector._pos()
        for px in (x, x + 6, x + 10, x + 7):
            injector.move_abs(px - injector.ox, y + 2 - injector.oy)
        got = [(m["x"], m["y"]) for m in raw.moves(how_many=3) if not m["absolute"]]
        assert got == [(6, 0), (4, 0), (-3, 0)]
    finally:
        injector.game(False)


def _cursor_showing(u):
    class CURSORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD),
                    ("hCursor", wt.HANDLE), ("ptScreenPos", wt.POINT)]
    info = CURSORINFO()
    info.cbSize = ctypes.sizeof(CURSORINFO)
    return bool(u.GetCursorInfo(ctypes.byref(info))) and bool(info.flags & 1)


def test_a_pointer_shut_in_a_rectangle_is_seen_as_held():
    """Games, and Chrome's pointer lock, shut the pointer in their window
    (ClipCursor). Shut here for a moment in the primary screen less a pixel
    all round - the person can barely tell - and let go in a finally."""
    u = ctypes.WinDLL("user32")
    u.ClipCursor.argtypes = [ctypes.c_void_p]
    w, h = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    if w < 4 or h < 4:
        pytest.skip("no screen")
    was = game.held_now()
    home = wt.POINT()
    u.GetCursorPos(ctypes.byref(home))
    r = wt.RECT(1, 1, w - 1, h - 1)
    try:
        assert u.ClipCursor(ctypes.byref(r))
        assert game.held_now() is True
    finally:
        u.ClipCursor(None)
        u.SetCursorPos(home.x, home.y)     # shut in, it was moved inside
    # Let go, an ordinary desktop is no hold - where the arrow shows (a
    # computer with no mouse plugged in, CI's, may show none at all).
    if not was and _cursor_showing(u):
        assert game.held_now() is False


def test_the_capture_sends_a_games_counts_from_raw_input():
    """capture_win in game mode, against the real Windows: its hidden window
    gets raw input, and the counts are what it sends. No hook is set here -
    the person's mouse and keyboard are never held by a test - only the
    capture's own thread, with its window and its raw input. Movement the
    person makes meanwhile is sent too, so ours are looked for in order."""
    from link.capture_win import WinCapture

    class Sink:
        def __init__(self):
            self.motion = []

        def on_motion(self, dx, dy):
            self.motion.append((dx, dy))

    cap = WinCapture()
    cap.sink = Sink()
    up = threading.Event()

    def thread():
        cap._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        u = ctypes.WinDLL("user32")
        u.PeekMessageW(ctypes.byref(wt.MSG()), None, 0, 0, 0)   # its message queue
        up.set()
        cap._pump()

    t = threading.Thread(target=thread, daemon=True)
    t.start()
    assert up.wait(5)
    inj = WindowsInjector()
    inj.MARK = MARK
    home = inj._pos()
    try:
        cap.set_suppress(True, False, cursor_here=False)   # flags only: no hook
        cap.set_raw(True)
        end = time.monotonic() + 3
        while time.monotonic() < end and not cap._raw:
            time.sleep(0.02)
        assert cap._raw, "raw input was not had"
        sent = [(7, -3), (5, 4), (-2, 0), (0, -9)]
        for dx, dy in sent:
            inj._rel(dx, dy)
        end = time.monotonic() + 3
        while time.monotonic() < end and not _in_order(sent, cap.sink.motion):
            time.sleep(0.02)
        assert _in_order(sent, cap.sink.motion), cap.sink.motion
    finally:
        inj.u.SetCursorPos(*home)
        cap.stop()
        t.join(3)
    assert not t.is_alive() and not cap._raw


def _in_order(want, got):
    it = iter(got)
    return all(any(g == w for g in it) for w in want)
