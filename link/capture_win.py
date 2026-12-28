"""Windows input capture via low-level hooks (WH_MOUSE_LL / WH_KEYBOARD_LL).

Reports local physical input to a Node sink and, when told to, swallows it so it
does not also drive this machine. It decides nothing: no edges, no baton, no
protocol. That all lives in NodeCore, which is testable without a second computer.

P1 GOVERNS THIS FILE. Windows freezes ALL mouse input system-wide for as long as
a WH_MOUSE_LL callback runs, so nothing in a hook may block: no network send, no
print, no clipboard, no lock that a slow thread might hold. The sink callbacks
obey the same rule - they do arithmetic and one queued put.

P6: injected events carry LLMHF_INJECTED / LLKHF_INJECTED and are dropped here.
Without that a node reads back its own injections and claims the baton forever.

P4: any exception in a hook falls through to CallNextHookEx, passing the event
on. Failing open means a bug costs you a lost feature, not a dead keyboard.

Game mode (game.py): while a game on the computer we drive holds its pointer,
the movement sent is the mouse's own counts, read as raw input - what a game
reads from its own mouse - not the hook's, which come after Windows' pointer
speed (7 counts arrived as 6 pixels on the laptop). Raw input still arrives
for a movement the hook swallows, so this computer's pointer stays still.
Asked for only then (set_raw), on the hook's own thread.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading

from . import keymap, protocol

# DPI awareness BEFORE any metric or hook use. On a scaled display (125/150%)
# GetSystemMetrics returns LOGICAL pixels while the hook reports PHYSICAL ones,
# so every coordinate would be wrong by the scale factor.
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

WH_MOUSE_LL, WH_KEYBOARD_LL = 14, 13
WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x0200, 0x020A, 0x020E
WM_LDOWN, WM_LUP = 0x0201, 0x0202
WM_RDOWN, WM_RUP = 0x0204, 0x0205
WM_MDOWN, WM_MUP = 0x0207, 0x0208
# A mouse's back and forward buttons; which one, in mouseData's high word.
WM_XDOWN, WM_XUP = 0x020B, 0x020C
_XBUTTONS = {1: "back", 2: "forward"}
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
LLMHF_INJECTED, LLKHF_INJECTED = 0x00000001, 0x00000010
LLKHF_EXTENDED = 0x00000001     # the number pad's Enter, told from the main one
VK_LCTRL, VK_RCTRL = 0xA2, 0xA3
VK_LMENU, VK_RMENU = 0xA4, 0xA5        # the left Alt; the right one, AltGr on many layouts
VK_G = 0x47                            # game mode: Ctrl + left Alt + G (game.py)

# Raw input, for game mode (set_raw).
WM_INPUT = 0x00FF
WM_RAW = 0x8000 + 0x4E                 # WM_APP + 'N': "raw input on/off", to the hook thread
RID_INPUT, RIM_TYPEMOUSE = 0x10000003, 0
RIDEV_INPUTSINK, RIDEV_REMOVE = 0x00000100, 0x00000001
MOUSE_MOVE_ABSOLUTE = 0x0001
HWND_MESSAGE = -3
# Hook movements with no raw input between them before raw input is taken to
# have stopped, and the hook's movement is sent again. Each movement comes as
# one of each, in turn, on the hook's thread; a mouse that gives no raw input
# (some remote-desktop or tablet drivers) costs this many small moves, once.
RAW_MISSES = 4

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t

_BUTTONS = {WM_LDOWN: ("left", True), WM_LUP: ("left", False),
            WM_RDOWN: ("right", True), WM_RUP: ("right", False),
            WM_MDOWN: ("middle", True), WM_MUP: ("middle", False)}


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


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


def _raw_user32():
    """user32 with the raw-input calls typed - an instance of its own, so
    these argtypes are no other module's (a window or a handle passed as a
    plain int is cut to 32 bits)."""
    u = ctypes.WinDLL("user32")
    u.CreateWindowExW.restype = wt.HWND
    u.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    u.DestroyWindow.argtypes = [wt.HWND]
    u.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
    u.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.POINTER(RAWINPUT),
                                  ctypes.POINTER(wt.UINT), wt.UINT]
    u.GetRawInputData.restype = wt.UINT
    u.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    return u


class WinCapture:
    def __init__(self, u=None, origin=(0, 0)):
        self.sink = None
        self._u = u or ctypes.windll.user32
        # Positions go to the link relative to the DESKTOP's corner (see
        # desktop.py): with a monitor to the left of the primary, the OS reports
        # negative x there, and the link's screen starts at 0.
        self._ox, self._oy = int(origin[0]), int(origin[1])
        # The primary monitor, for parking only: its centre is always on a real
        # monitor, which the centre of the whole desktop need not be.
        self.sw = self._u.GetSystemMetrics(0) or 1920
        self.sh = self._u.GetSystemMetrics(1) or 1080
        self._sup_mouse = False
        self._sup_kb = False
        self._cursor_here = False   # is the shared cursor on OUR screen?
        self._anchor = None          # where the pointer is pinned while suppressed
        self._last = None            # last seen position, for deltas
        self._down_ctrl = set()
        self._hot = set()            # a shortcut's key, kept from the programs
        self._down_keys = set()      # to tell a repeat from a fresh press
        self._keys_here = set()      # pressed while Windows had the keyboard
        self._keys_away = set()      # pressed for another computer
        self._mhook = self._khook = None
        self._tid = None
        # Game mode: raw input asked for (set_raw), and had - registered on
        # the hook's thread, for its hidden window; hook movements since the
        # last raw one (RAW_MISSES).
        self._raw_want = False
        self._raw = False
        self._raw_misses = 0
        self._raw_hwnd = None
        self._raw_u = None
        self._mproc = HOOKPROC(self._mouse_proc)   # keep refs or they are GC'd
        self._kproc = HOOKPROC(self._key_proc)

    # ---- lifecycle ----
    def start(self, sink):
        self.sink = sink
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        if self._tid:
            self._u.PostThreadMessageW(self._tid, 0x0012, 0, 0)   # WM_QUIT

    def set_suppress(self, mouse: bool, keyboard: bool, cursor_here: bool = False):
        """Called several times a second, including from the P2 watchdog tick.
        Must stay cheap and must never block a hook.

        `cursor_here` says whether the shared cursor is on one of OUR screens.
        It decides where the pointer rests while suppressed, and the two cases
        want opposite things - see _handle_mouse.
        """
        was_mouse, was_here = self._sup_mouse, self._cursor_here
        self._sup_mouse = bool(mouse)
        self._sup_kb = bool(keyboard)
        self._cursor_here = bool(cursor_here)
        if not mouse:
            self._anchor = None
        elif (not was_mouse) or (was_here and not cursor_here):
            # Starting to suppress, or the cursor has just left our screen and
            # the pointer is now parked rather than driven. Re-choose where it
            # rests on the next event.
            self._anchor = None

    def set_raw(self, on: bool) -> None:
        """Game mode: a game on the computer we drive holds its pointer
        (NodeCore.game_held_there), so send the mouse's own counts. Called as
        often as set_suppress; only a change goes to the hook's thread, which
        registers for raw input itself - never blocking a hook."""
        on = bool(on)
        if on == self._raw_want:
            return
        self._raw_want = on
        if self._tid:
            self._u.PostThreadMessageW(self._tid, WM_RAW, int(on), 0)

    def set_origin(self, ox: int, oy: int) -> None:
        """The desktop's corner moved - a monitor was added or removed on the
        LEFT or ABOVE, which shifts where Windows starts counting. Positions
        reported from now on count from the new corner."""
        self._ox, self._oy = int(ox), int(oy)
        self._anchor = None

    def note_injected(self, x: int, y: int) -> None:
        """We just moved the pointer ourselves - that is its new rest position.

        Without this the anchor silently goes stale. While suppressed we hold
        the pointer at the anchor and measure every real movement against it,
        but when the cursor is on OUR screen and a remote machine is driving it,
        we also inject positions - and SetCursorPos fires no hook, so nothing
        tells us the pointer has moved. The next real event, even a touchpad
        twitch of one pixel, then measures against an anchor hundreds of pixels
        away, reports that as genuine movement, and claims the baton. Two
        machines doing that to each other oscillate forever, which is exactly
        what the first long hardware run did.
        """
        self._anchor = (int(x) + self._ox, int(y) + self._oy)   # link -> OS
        self._last = self._anchor

    # ---- hooks ----
    def _run(self):
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        u = self._u
        u.SetWindowsHookExW.restype = wt.HHOOK
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
        u.CallNextHookEx.restype = LRESULT
        u.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
        self._mhook = u.SetWindowsHookExW(WH_MOUSE_LL, self._mproc, None, 0)
        self._khook = u.SetWindowsHookExW(WH_KEYBOARD_LL, self._kproc, None, 0)
        try:
            self._pump()
        finally:
            for h in (self._mhook, self._khook):
                if h:
                    u.UnhookWindowsHookEx(h)

    def _pump(self):
        """The hook thread's messages - the hooks are called from inside
        GetMessageW - and game mode's raw input, read here, between them."""
        u = self._u
        if self._raw_want:
            self._raw_register(True)
        msg = wt.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_INPUT:
                    self._on_raw(msg.lParam)
                    # Windows' own tidying up after raw input (DefWindowProc).
                    self._raw_u.DispatchMessageW(ctypes.byref(msg))
                elif msg.message == WM_RAW and not msg.hWnd:
                    self._raw_register(bool(msg.wParam))
        finally:
            self._raw_register(False)
            if self._raw_hwnd and self._raw_u is not None:
                self._raw_u.DestroyWindow(self._raw_hwnd)
            self._raw_hwnd = None

    def _raw_register(self, on: bool) -> None:
        """Raw input from the mice, for a hidden window of this thread - with
        RIDEV_INPUTSINK, so while any other window is in front. Not had, the
        hook's movement goes as it always has."""
        ok = False
        try:
            if on and self._raw_u is None:
                self._raw_u = _raw_user32()
            r = self._raw_u
            if on and not self._raw_hwnd:
                self._raw_hwnd = r.CreateWindowExW(0, "STATIC", "Nishro Link raw input",
                                                   0, 0, 0, 0, 0, wt.HWND(HWND_MESSAGE),
                                                   None, None, None)
            if self._raw_hwnd and (on or self._raw):
                dev = RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK if on else RIDEV_REMOVE,
                                     self._raw_hwnd if on else None)
                ok = bool(r.RegisterRawInputDevices(ctypes.byref(dev), 1,
                                                    ctypes.sizeof(dev)))
        except Exception:
            ok = False
        self._raw = bool(on and ok)
        self._raw_misses = 0

    def _on_raw(self, handle) -> None:
        try:
            ri = RAWINPUT()
            size = wt.UINT(ctypes.sizeof(ri))
            n = self._raw_u.GetRawInputData(handle, RID_INPUT, ctypes.byref(ri),
                                            ctypes.byref(size),
                                            ctypes.sizeof(RAWINPUTHEADER))
            if n in (0, 0xFFFFFFFF) or ri.header.dwType != RIM_TYPEMOUSE:
                return
            m = ri.mouse
            if not m.usFlags & MOUSE_MOVE_ABSOLUTE:      # a pen's, a remote desktop's: the hook's
                self._raw_counts(m.lLastX, m.lLastY)
        except Exception:
            pass                                          # P4: the hook's movement still goes

    def _raw_counts(self, dx: int, dy: int) -> None:
        """A mouse's own movement, from raw input: sent while a game holds
        the pointer we drive, in place of the hook's."""
        if not (dx or dy):
            return                                        # a button or the wheel
        self._raw_misses = 0
        if self._raw and self._sup_mouse and not self._cursor_here:
            self.sink.on_motion(int(dx), int(dy))

    def _mouse_proc(self, nCode, wParam, lParam):
        try:
            if nCode == 0:
                ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not (ms.flags & LLMHF_INJECTED):      # P6
                    if self._handle_mouse(wParam, ms):
                        return 1
        except Exception:
            pass                                          # P4: fail open
        return self._u.CallNextHookEx(None, nCode, wParam, lParam)

    def _handle_mouse(self, msg, ms) -> bool:
        """True to swallow the event."""
        if msg == WM_MOUSEMOVE:
            if not self._sup_mouse:
                last = self._last or (ms.pt.x, ms.pt.y)
                self._last = (ms.pt.x, ms.pt.y)
                self.sink.on_pointer(ms.pt.x - self._ox, ms.pt.y - self._oy,
                                     ms.pt.x - last[0], ms.pt.y - last[1])
                return False
            if self._anchor is None:
                if self._cursor_here:
                    # The cursor is on this screen and someone else is placing
                    # it. Rest wherever it already is; moving it would fight
                    # them, and note_injected keeps this current as they drive.
                    self._anchor = (ms.pt.x, ms.pt.y)
                else:
                    # Our pointer is parked and means nothing - the cursor is on
                    # another machine. Park it in the MIDDLE, because we measure
                    # movement as a distance from the anchor and then pin the
                    # pointer back: resting against a screen edge makes the
                    # direction pointing off-screen produce a delta of zero
                    # forever, so the far cursor could only ever travel the
                    # other way. Crossing out leaves the pointer exactly there,
                    # on the edge, so this is the common case, not a corner one.
                    self._anchor = (self.sw // 2, self.sh // 2)
                    self._u.SetCursorPos(*self._anchor)
                self._last = self._anchor
                return True
            ax, ay = self._anchor
            dx, dy = ms.pt.x - ax, ms.pt.y - ay
            if dx or dy:
                self._u.SetCursorPos(ax, ay)              # pin it back
                if self._raw and not self._cursor_here and self._raw_misses < RAW_MISSES:
                    self._raw_misses += 1                 # raw input sends this one
                else:
                    self.sink.on_motion(dx, dy)
            return True

        if msg in _BUTTONS:
            name, down = _BUTTONS[msg]
            self.sink.on_button(name, down)
        elif msg in (WM_XDOWN, WM_XUP):
            # Back and forward, which follow the pointer like any button.
            # They used to be swallowed while it was away, and sent nowhere.
            name = _XBUTTONS.get((ms.mouseData >> 16) & 0xFFFF)
            if name is None:
                return self._sup_mouse        # one we do not know: as before
            self.sink.on_button(name, msg == WM_XDOWN)
        elif msg == WM_MOUSEWHEEL:
            self.sink.on_wheel(0, _wheel_delta(ms.mouseData))
        elif msg == WM_MOUSEHWHEEL:
            self.sink.on_wheel(_wheel_delta(ms.mouseData), 0)
        return self._sup_mouse

    def _key_proc(self, nCode, wParam, lParam):
        try:
            if nCode == 0:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED):      # P6
                    if self._handle_key(wParam, kb):
                        return 1
        except Exception:
            pass                                          # P4: fail open
        return self._u.CallNextHookEx(None, nCode, wParam, lParam)

    def _game_keys(self, down: bool, vk: int) -> bool:
        """A fresh G with Ctrl and the left Alt held: the shortcut."""
        return (down and vk not in self._down_keys
                and _game_keys_held(self._down_keys, self._down_ctrl))

    def _handle_key(self, msg, kb) -> bool:
        down = msg in (WM_KEYDOWN, WM_SYSKEYDOWN)
        vk = kb.vkCode
        if vk in (VK_LCTRL, VK_RCTRL):
            self._down_ctrl.add(vk) if down else self._down_ctrl.discard(vk)
            if len(self._down_ctrl) == 2:                 # failsafe: both Ctrls
                self.sink.on_failsafe()
                return False                              # never swallow the escape
        if vk == VK_G and (vk in self._hot or self._game_keys(down, vk)):
            # Game mode's shortcut (game.py): kept from every program - here,
            # and from the computer the keys go to - with its repeats and its
            # release. Ctrl and Alt went as they were; alone they do nothing.
            if down and vk not in self._hot:
                self._hot.add(vk)
                self.sink.on_hotkey("game")
            elif not down:
                self._hot.discard(vk)
            return True
        # KBDLLHOOKSTRUCT carries no "this is a repeat" flag, so we work it out:
        # a keydown for a key we already hold IS the auto-repeat. Forwarding those
        # as fresh presses is what made a held key type exactly one character on
        # the other machine.
        if down:
            fresh = vk not in self._down_keys
            value = protocol.KEY_DOWN if fresh else protocol.KEY_REPEAT
            self._down_keys.add(vk)
            if fresh:
                # Where a key is pressed, it stays until let go (the
                # maintainer's choice, 2026-11-21): Windows has all of it,
                # or none. Reported: Ctrl held while the pointer crossed had
                # its release swallowed for the other computer - Windows saw
                # it go down and never come up, and scrolling zoomed.
                (self._keys_away if self._sup_kb else self._keys_here).add(vk)
        else:
            value = protocol.KEY_UP
            self._down_keys.discard(vk)

        code = keymap.vk_to_evdev(vk, bool(kb.flags & LLKHF_EXTENDED))
        if code is not None:
            self.sink.on_key(code, value)
        if vk in self._keys_here:
            if not down:
                self._keys_here.discard(vk)
            return False
        if vk in self._keys_away:
            if not down:
                self._keys_away.discard(vk)
            return True
        # A release whose press was never seen - held before this started:
        # Windows may have the key down, and one release too many is harmless.
        return self._sup_kb and down


def _game_keys_held(down_keys, down_ctrl) -> bool:
    """Ctrl, and the LEFT Alt without the right one: AltGr is Ctrl and the
    right Alt to Windows, and AltGr+G types a letter on some layouts."""
    return bool(down_ctrl) and VK_LMENU in down_keys and VK_RMENU not in down_keys


def _wheel_delta(mouse_data: int) -> int:
    hi = (mouse_data >> 16) & 0xFFFF
    if hi >= 0x8000:
        hi -= 0x10000
    return hi // 120
