"""Input injection: replay received events into the local OS.

Windows: user32 SendInput-style calls (ctypes, stdlib) - the same proven
approach the Nishro companion already uses.
Linux: a /dev/uinput virtual device via python-evdev. uinput is chosen over
XTEST because it works under BOTH X11 and Wayland. Needs `pip install evdev`
and the user in the `input` group (or run with sudo once to test).
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time

from . import keymap

# The name our Linux virtual device advertises. capture_linux.py must refuse to
# read from any device whose name starts with this, or a node reads back its own
# injections (P6). Defined here, next to the UInput() call that uses it, so the
# two can never drift apart.
VIRTUAL_DEVICE_NAME = "Nishro Link Virtual Input"
# Game mode's relative mouse on Linux (LinuxInjector.game). Not named after
# the one above: X.Org's setting for that one (MatchProduct, which matches
# any name containing it) would make this one absolute too.
GAME_DEVICE_NAME = "Nishro Link Game Mouse"


def game_device_caps(e) -> dict:
    """What the game mouse declares: relative axes and nothing absolute -
    a device with both is taken by libinput for neither. Buttons declared and
    never sent (they are the main device's): with none, udev calls it no
    mouse, and the desktop does not take it."""
    return {e.EV_REL: [e.REL_X, e.REL_Y],
            e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE]}

REPEAT = 2      # evdev's auto-repeat value, as it arrives on the wire

# The Linux virtual pointer's absolute axes: 0..65535 whatever the desktop's
# size, which the desktop spreads over the whole of it. Made to the desktop's
# size, the device kept the size the program started with - at boot, one
# monitor, before anyone logs in - and a desktop that grew was reached at
# that many times the distance. A device made again would be a moment the
# desktop does not have it, and any key held through the old one let go.
ABS_STEPS = 65536


def _abs_value(v, size: int) -> int:
    """The axis value that lands in pixel `v` of a desktop `size` pixels
    across: the smallest at or past v * ABS_STEPS / size. Mutter 50.1 asks
    libinput for the position on the stage's width (meta-seat-impl.c), which
    libinput works out as value * width / (max - min + 1) (absinfo_scale_axis):
    from this value, a fraction of a pixel into `v`, never in the one before,
    for any size up to ABS_STEPS. Off the desktop: its edge, as the desktop
    would stop it."""
    p = min(max(int(v), 0), size - 1)
    return (p * ABS_STEPS + size - 1) // size

# Keys that must never be bounced to synthesise a repeat - see
# LinuxInjector._repeat. Held modifiers do get repeat events from the OS, and
# releasing one mid-chord would break every combination using it.
MODIFIER_CODES = frozenset({
    29,    # left ctrl
    42,    # left shift
    54,    # right shift
    56,    # left alt
    58,    # caps lock
    97,    # right ctrl
    100,   # right alt
    125,   # left meta
    126,   # right meta
})


class CapsKeeper:
    """Makes this computer's Caps Lock the group's (NodeCore.local_caps): a
    press of the key, where it is not that already.

    Read before each press, so none is made blind. A reading lags the press
    - Linux's light is set by the desktop once it has had the key - so the
    presses on their way are counted, and what they will leave is believed
    until they are seen or SETTLE_S has passed. Two asks for the same are
    one press; an ask that undoes the one before is a second press, not
    none: a Caps Lock pressed by mistake on another computer, and at once
    again, can reach this one as two words in a moment (over Wi-Fi they come
    together), and only a second press leaves it as the second word said.

    What the group is told of this computer's (reading) waits for those
    presses: a moment of them half done would look like the person's own
    change, and every computer would be set by it.

    Where the key does something else - Caps Lock made a Ctrl or an Escape
    in the desktop's settings, or taken by a program that remaps keys - a
    press changes nothing that can be read, and each one would be a stray
    Ctrl or Escape in the person's program. So once one has not worked, no
    more are made here, until this computer's Caps Lock is seen to change by
    other means, which shows the key works again."""

    SETTLE_S = 0.5

    def __init__(self, read, press, clock=time.monotonic):
        self._read, self._press, self._clock = read, press, clock
        self._lock = threading.Lock()   # asked from the link, read from the heartbeat
        self._flying = None      # (since, reading before, presses): ours, not all seen
        self._stuck = None       # the reading a press of ours did not change

    def _settle(self, seen, now):
        """Caps Lock as it is here, or will be once our presses on their way
        have landed - taking account of what the reading `seen` shows."""
        if self._flying is None:
            return seen
        since, before, presses = self._flying
        will_be = before if presses % 2 == 0 else not before
        if presses == 1 and seen is not None and seen != before:
            self._flying = None                      # seen to land
            return seen
        if now - since < self.SETTLE_S:
            return will_be                           # on its way: believed
        self._flying = None    # two presses look like none: these are waited out
        if seen is not None and seen != will_be:
            self._stuck = seen                       # pressed, and nothing came of it
        return seen

    def __call__(self, on) -> bool:
        """Caps Lock `on` here. True if a press was made for it."""
        on = bool(on)
        with self._lock:
            seen, now = self._read(), self._clock()
            state = self._settle(seen, now)
            if self._stuck is not None:
                if seen is None or seen == self._stuck:
                    return False
                self._stuck = None                   # changed by other means
            if state is None or state == on:
                return False
            self._press()
            f = self._flying
            self._flying = (now, f[1], f[2] + 1) if f else (now, state, 1)
            return True

    def reading(self):
        """This computer's Caps Lock, for the group to be told (Node.on_caps):
        None - cannot tell - while presses made to match may be landing."""
        with self._lock:
            seen = self._read()
            self._settle(seen, self._clock())
            return seen if self._flying is None else None


class Injector:
    def move(self, dx: int, dy: int) -> None: ...
    def move_abs(self, x: int, y: int) -> None: ...   # absolute (edge-crossing)
    def button(self, name: str, down: bool) -> None: ...
    def wheel(self, dx: int, dy: int) -> None: ...
    def key(self, evdev_code: int, down: bool) -> None: ...
    def spotlight(self, x: int, y: int) -> None: ...  # show where the pointer is
    def caps(self, on: bool) -> None: ...             # Caps Lock made `on` here
    def capslock_now(self): ...                       # True, False; None: cannot tell
    def close(self) -> None: ...

    # Game mode (game.py). `on_held(on, x, y)` is told when a program here
    # starts or stops holding the pointer, as a game does; an injector that
    # cannot tell says nothing - and with GAME_BY_HAND, in game mode its
    # screen holds the pointer from when it comes until game mode goes off
    # (NodeCore._by_hand).
    on_held = None
    GAME_BY_HAND = False

    def move_rel(self, dx: int, dy: int) -> None:
        """A game's movement, played as a mouse's own where there is a way."""
        self.move(dx, dy)

    def game(self, on: bool) -> None:
        """Game mode on or off: watch for a game holding the pointer, or stop."""


# ------------------------------------------------------------------- Windows
class WindowsInjector(Injector):
    MOVE = 0x0001
    LDOWN, LUP = 0x0002, 0x0004
    RDOWN, RUP = 0x0008, 0x0010
    MDOWN, MUP = 0x0020, 0x0040
    XDOWN, XUP = 0x0080, 0x0100                    # back and forward, by XBUTTON
    XBUTTON = {"back": 1, "forward": 2}
    WHEEL, HWHEEL = 0x0800, 0x1000

    # SendInput's own numbers, used for keys (so they carry a scan code) and
    # to wake a cursor Windows has stopped drawing.
    INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
    KEYEVENTF_EXTENDED, KEYEVENTF_KEYUP = 0x0001, 0x0002
    KEYEVENTF_UNICODE = 0x0004
    MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x8000, 0x4000
    # Windows' "extra information" on every event played: nought for the
    # program itself. A test gives its injector a mark of its own, to tell
    # its events from those the running service plays for another
    # computer's keyboard and mouse (test_inject_win).
    MARK = 0
    MAPVK_VK_TO_VSC_EX = 4
    CURSOR_SHOWING = 0x0001
    # A gap this long means driving has stopped and started again - the
    # pointer arrives from the other computer many times a second while it
    # is being driven, so this costs one extra pair of calls per spell.
    WAKE_AFTER_IDLE_S = 1.0

    def __init__(self, origin=(0, 0)):
        import ctypes
        import ctypes.wintypes
        self.c = ctypes
        self.u = ctypes.windll.user32
        self._b_lock = threading.Lock()
        self._b_pending, self._b_busy = 0, False
        # Link positions count from the desktop's corner; SetCursorPos counts
        # from the primary monitor's. See desktop.py.
        self.ox, self.oy = int(origin[0]), int(origin[1])
        self._types()
        self._last_move_at = 0.0
        self._woken = False
        # The modifiers held, as played here, and the keys swallowed for
        # what Windows keeps for itself (keymap.WINDOWS_RESERVED).
        self._mods = {}
        self._swallowed = set()
        self._caps = CapsKeeper(self._caps_state, self._caps_press)
        # Game mode (game.py): watching for a game holding the pointer, one
        # holding it now, and the last position asked for while one does.
        self._game = False
        self._held = False
        self._abs_last = None
        self.held_now = None          # () -> bool; game.held_now, or a test's

    def _types(self):
        """The structures SendInput takes. INPUT must be EXACTLY the size
        Windows expects - it is a union, not a struct with padding added, and
        sized wrongly SendInput quietly does nothing at all."""
        ctypes, wt = self.c, self.c.wintypes

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                        ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                        ("time", wt.DWORD), ("extra", ctypes.c_void_p)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD),
                        ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                        ("extra", ctypes.c_void_p)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD),
                        ("wParamH", wt.WORD)]

        class BODY(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT),
                        ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wt.DWORD), ("u", BODY)]

        class CURSORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD),
                        ("hCursor", ctypes.c_void_p),
                        ("ptScreenPos", wt.POINT)]

        self._MOUSEINPUT, self._KEYBDINPUT = MOUSEINPUT, KEYBDINPUT
        self._INPUT, self._CURSORINFO = INPUT, CURSORINFO
        self.u.MapVirtualKeyW.argtypes = [wt.UINT, wt.UINT]
        self.u.MapVirtualKeyW.restype = wt.UINT
        self.u.SendInput.argtypes = [wt.UINT, ctypes.c_void_p, ctypes.c_int]
        self.u.SendInput.restype = wt.UINT
        self.u.GetCursorInfo.argtypes = [ctypes.c_void_p]

    def _send(self, one) -> bool:
        return self.u.SendInput(1, self.c.byref(one),
                                self.c.sizeof(self._INPUT)) == 1

    def text(self, s: str) -> None:
        """Type CHARACTERS, not keys: SendInput with KEYEVENTF_UNICODE.

        A character asks no keyboard layout and no input method for
        anything, so nothing can turn it into something else or ignore it.
        That is the whole reason it exists here: Avro Keyboard ignores every
        injected key, so Bangla from another computer's keyboard is typed as
        Bangla characters instead (bangla.py). Measured landing exactly in
        Notepad: four Bangla code points in, the same four read back.

        One press and one release per UTF-16 unit, all in one SendInput call
        so nothing can come between them. Characters outside the BMP go as
        their two surrogates, which Windows puts back together.
        """
        if not s:
            return
        units = []
        data = s.encode("utf-16-le")
        for i in range(0, len(data), 2):
            units.append(int.from_bytes(data[i:i + 2], "little"))
        n = len(units) * 2
        batch = (self._INPUT * n)()
        for i, u in enumerate(units):
            for j, up in enumerate((0, self.KEYEVENTF_KEYUP)):
                one = batch[i * 2 + j]
                one.type = self.INPUT_KEYBOARD
                one.u.ki = self._KEYBDINPUT(0, u, self.KEYEVENTF_UNICODE | up,
                                            0, self.MARK or None)
        sent = self.u.SendInput(n, batch, self.c.sizeof(self._INPUT))
        if sent != n:
            raise OSError(f"only {sent} of {n} character events were sent")

    def _pos(self):
        pt = self.c.wintypes.POINT()
        self.u.GetCursorPos(self.c.byref(pt))
        return pt.x, pt.y

    def move(self, dx, dy):
        x, y = self._pos()
        self.u.SetCursorPos(int(x + dx), int(y + dy))  # SetCursorPos dodges accel
        self._keep_the_arrow_drawn(int(x + dx), int(y + dy))

    def move_abs(self, x, y):
        if self._game and self._check_held():
            # A game holds the pointer, and the computer driving does not
            # know yet - it is told (on_held), and sends the mouse's own
            # movement from then on - or is older than game mode. Put
            # anywhere, the pointer would turn the game's view; so the move
            # is played as movement, by as much as the position moved.
            last, self._abs_last = self._abs_last, (int(x), int(y))
            if last is not None and (x, y) != last:
                self._rel(int(x) - last[0], int(y) - last[1])
            return
        self._abs_last = None
        where = (int(x) + self.ox, int(y) + self.oy)
        self.u.SetCursorPos(*where)
        self._keep_the_arrow_drawn(*where)

    # ------------------------------------------------- game mode (game.py)
    def game(self, on: bool) -> None:
        """Game mode on or off. A hold under way ends here either way - said,
        so the computer driving picks the pointer up where it is - and the
        next movement looks again."""
        from . import game
        self._game = bool(on)
        self._abs_last = None
        if self._held:
            self._held = False
            self._tell_held(False)
        game.priority(on)

    def holding(self) -> bool:
        """Does a game hold the pointer here, as last seen?"""
        return self._held

    def where(self):
        """Where the pointer is now, in the link's pixels."""
        x, y = self._pos()
        return x - self.ox, y - self.oy

    def move_rel(self, dx, dy):
        """The driving mouse's own counts, played as mouse movement: Windows'
        raw input - what games and a browser's pointer lock read - sees it as
        it sees a mouse's. Looked at first: a game that has let go is told at
        its first movement after (on_held)."""
        self._check_held()
        self._rel(dx, dy)

    def _rel(self, dx, dy) -> None:
        one = self._INPUT(type=self.INPUT_MOUSE)
        one.u.mi = self._MOUSEINPUT(int(dx), int(dy), 0, self.MOVE, 0, self.MARK or None)
        self._send(one)

    def _check_held(self) -> bool:
        if not self._game:
            return False
        from . import game
        try:
            now = bool((self.held_now or game.held_now)())
        except Exception:
            now = False               # cannot tell: as a desktop, as before
        if now != self._held:
            self._held = now
            self._abs_last = None
            self._tell_held(now)
        return now

    def _tell_held(self, on: bool) -> None:
        tell = self.on_held
        if tell is None:
            return
        try:
            x, y = (None, None) if on else self.where()
            tell(bool(on), x, y)
        except Exception:
            pass                      # never worth failing a move over

    # ------------------------------------------------- the arrow, after a boot
    def _keep_the_arrow_drawn(self, x, y) -> None:
        """Make sure Windows is actually DRAWING the pointer.

        Reported: after restarting the laptop, the other computer's mouse
        moved it and clicked perfectly but no arrow was drawn, until the
        laptop's own touchpad was touched. Measured: SetCursorPos moves the
        cursor without the system seeing any mouse INPUT at all (a low-level
        mouse hook sees nothing), so whatever decides to draw the arrow is
        never told. SendInput's absolute move IS input - but it rounds
        through a 0-65535 grid and lands a pixel out, which will not do for
        a pointer crossing an edge.

        So: only when the arrow is not being drawn, send that input and then
        put the pointer back exactly. Looked at once a second at most, so a
        pointer being driven costs nothing, and it mends itself whenever this
        happens - after a boot, after a lock, at any time.
        """
        now = time.monotonic()
        gap = now - self._last_move_at
        self._last_move_at = now
        # The first movement of a spell of driving, and no more often than
        # that. GetCursorInfo is NOT asked any more: it reported the arrow as
        # showing while it plainly was not being drawn, so the wake never
        # happened - after the first fix the maintainer still had no arrow
        # until a CLICK from the other computer's mouse brought it back, a
        # click being mouse input where our movement was not. So the input
        # goes whenever driving starts, whatever Windows claims to know.
        if self._woken and gap < self.WAKE_AFTER_IDLE_S:
            return
        self._woken = True
        try:
            self._as_real_mouse_input(x, y)
            self.u.SetCursorPos(x, y)      # undo the grid's rounding
        except Exception:
            pass                            # never worth failing a move over

    def _arrow_is_drawn(self) -> bool:
        info = self._CURSORINFO()
        info.cbSize = self.c.sizeof(self._CURSORINFO)
        if not self.u.GetCursorInfo(self.c.byref(info)):
            return True                     # cannot tell: leave well alone
        return bool(info.flags & self.CURSOR_SHOWING)

    def _as_real_mouse_input(self, x, y) -> None:
        """One absolute move through SendInput: movement the system counts as
        mouse input, wherever the pointer already is."""
        vx = self.u.GetSystemMetrics(76)    # SM_XVIRTUALSCREEN
        vy = self.u.GetSystemMetrics(77)
        vw = max(self.u.GetSystemMetrics(78) - 1, 1)
        vh = max(self.u.GetSystemMetrics(79) - 1, 1)
        one = self._INPUT(type=self.INPUT_MOUSE)
        one.u.mi = self._MOUSEINPUT(
            int(round((x - vx) * 65535.0 / vw)),
            int(round((y - vy) * 65535.0 / vh)), 0,
            self.MOVE | self.MOUSEEVENTF_ABSOLUTE | self.MOUSEEVENTF_VIRTUALDESK,
            0, self.MARK or None)
        self._send(one)

    def set_origin(self, ox, oy):
        """See WinCapture.set_origin: a monitor change moved the desktop's corner."""
        self.ox, self.oy = int(ox), int(oy)

    def button(self, name, down):
        which = self.XBUTTON.get(name)
        if which is not None:
            self.u.mouse_event(self.XDOWN if down else self.XUP, 0, 0, which, self.MARK)
            return
        flags = {
            ("left", True): self.LDOWN, ("left", False): self.LUP,
            ("right", True): self.RDOWN, ("right", False): self.RUP,
            ("middle", True): self.MDOWN, ("middle", False): self.MUP,
        }.get((name, down))
        if flags is not None:
            self.u.mouse_event(flags, 0, 0, 0, self.MARK)

    def wheel(self, dx, dy):
        if dy:
            self.u.mouse_event(self.WHEEL, 0, 0, int(dy) * 120, self.MARK)
        if dx:
            self.u.mouse_event(self.HWHEEL, 0, 0, int(dx) * 120, self.MARK)

    def capslock_now(self):
        """This computer's Caps Lock, for the group (CapsKeeper.reading):
        None while a press made to match is landing."""
        return self._caps.reading()

    def caps(self, on):
        """The group's Caps Lock, made this computer's (CapsKeeper)."""
        self._caps(on)

    def _caps_state(self):
        """Windows' own Caps Lock (keymap.capslock_now) - in the session this
        runs in, which under the service is the desk agent's."""
        return keymap.capslock_now()

    def _caps_press(self):
        # Played like any key, so the capture passes it by (P6): it is not
        # sent on to the computer the pointer is on.
        self.key(keymap.E["CAPSLOCK"], True)
        self.key(keymap.E["CAPSLOCK"], False)

    def key(self, evdev_code, down):
        kind = keymap.MOD_KIND.get(evdev_code)
        if kind:
            if down:
                self._mods[evdev_code] = kind
            else:
                self._mods.pop(evdev_code, None)
        elif evdev_code in self._swallowed:
            if not down:
                self._swallowed.discard(evdev_code)
            return                        # its repeats and its release go too
        elif down:
            action = keymap.WINDOWS_RESERVED.get(
                (frozenset(self._mods.values()), evdev_code))
            if action:
                self._swallowed.add(evdev_code)
                self.reserved(action)
                return
        step = keymap.BRIGHTNESS.get(evdev_code)
        if step is not None:
            if down:                      # a press, or a repeat of one held
                self._brightness(step)
            return
        vk = keymap.evdev_to_vk(evdev_code)
        if vk is None:
            return
        # Windows does not auto-repeat injected keys itself, so a repeat (2) has
        # to become another keydown - which is what any truthy value does here.
        flags = 0 if down else self.KEYEVENTF_KEYUP
        # WITH ITS SCAN CODE. keybd_event(vk, 0, ...) sends scan code zero,
        # and a program that reads the scan code to know which physical key
        # was struck then cannot tell. Reported: Avro Keyboard's F12 did not
        # switch between Bangla and English from the other computer's
        # keyboard, and with Bangla on, that keyboard still typed English,
        # while the laptop's own keyboard was fine. Measured: our keys
        # carried scan code 0 where the hardware sends 30 for A, 88 for F12.
        # The virtual key goes along with it, so what each key MEANS is still
        # ours to say and does not depend on the layout Windows has loaded.
        scan = self.u.MapVirtualKeyW(vk, self.MAPVK_VK_TO_VSC_EX)
        if (scan >> 8) == 0xE0 or vk in keymap.WINDOWS_EXTENDED \
                or vk in keymap.MEDIA_VKS or evdev_code in keymap.EXTENDED_CODES:
            # Without this an arrow IS a number-pad key: they share a scan
            # code, and the prefix is the only difference (keymap.py).
            flags |= self.KEYEVENTF_EXTENDED
        scan &= 0xFF
        one = self._INPUT(type=self.INPUT_KEYBOARD)
        one.u.ki = self._KEYBDINPUT(vk, scan, flags, 0, self.MARK or None)
        if not self._send(one):
            # Whatever went wrong, a key the person pressed must still land.
            self.u.keybd_event(vk, scan, flags, self.MARK)

    # An unassigned virtual key. Played while the Windows key is held, it
    # makes letting go of that key a combination rather than a press of its
    # own - which would open Start.
    MASK_VK = 0xE8

    def reserved(self, action):
        """Do what Windows will not take as keys from a program
        (keymap.WINDOWS_RESERVED), the way it offers instead."""
        if action == "lock":
            self._tap(self.MASK_VK)       # Win is held: letting it go must not open Start
            self._lock()

    def _tap(self, vk):
        for flags in (0, self.KEYEVENTF_KEYUP):
            one = self._INPUT(type=self.INPUT_KEYBOARD)
            one.u.ki = self._KEYBDINPUT(vk, 0, flags, 0, self.MARK or None)
            self._send(one)

    def _lock(self):
        """Lock the screen. Allowed to a program on the person's desktop; the
        desk agent is SYSTEM, so if Windows refuses it there, it is asked of
        a program run as the person (winsvc.run_as_person)."""
        if self.u.LockWorkStation():
            return

        def as_person():
            import os
            from . import winsvc
            rundll = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                  "System32", "rundll32.exe")
            winsvc.run_as_person([rundll, "user32.dll,LockWorkStation"])
        threading.Thread(target=as_person, daemon=True).start()

    def _brightness(self, step):
        """Windows has no brightness key a program can send: a laptop's are
        read by its firmware. So set the built-in screen's brightness directly,
        through WMI - on a worker, as PowerShell takes a moment, with presses
        that arrive meanwhile added together. (External monitors don't take
        it; Windows shows no slider for it either.)"""
        with self._b_lock:
            self._b_pending += step
            if self._b_busy:
                return
            self._b_busy = True
        threading.Thread(target=self._brightness_worker, daemon=True).start()

    def _brightness_worker(self):
        while True:
            with self._b_lock:
                step, self._b_pending = self._b_pending, 0
                if not step:
                    self._b_busy = False
                    return
            try:
                subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                                "-Command", brightness_script(step)],
                               capture_output=True, timeout=20,
                               creationflags=0x08000000)       # no window
            except Exception:
                pass

    def spotlight(self, x, y):
        """Darken every screen but a circle round the pointer (spotlight_win)
        - wherever the pointer really is, so (x, y) is only a hint."""
        from .spotlight_win import show
        show()

    def sign(self, text, icon="copy"):
        """The sign by the pointer - copied, cut, pasted (sign_win) - at the
        pointer, wherever it really is. Never waits."""
        from .sign_win import show
        show(text, icon)

    def close(self):
        pass


def brightness_script(step: int) -> str:
    """PowerShell that moves the built-in screen's brightness by `step` percent,
    kept within 0-100."""
    step = int(step)
    return ("$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
            "| Select-Object -First 1; "
            f"$n = [Math]::Max(0, [Math]::Min(100, [int]$m.CurrentBrightness + ({step}))); "
            "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
            "| Select-Object -First 1 | Invoke-CimMethod -MethodName WmiSetBrightness "
            "-Arguments @{Timeout = [uint32]0; Brightness = [byte]$n} | Out-Null")


# --------------------------------------------------------------------- Linux
class LinuxInjector(Injector):
    # On Wayland only the desktop knows a window has taken the pointer.
    GAME_BY_HAND = True
    def __init__(self, screen=None):
        # screen=(w,h) -> ABSOLUTE device (edge-crossing, drift-free). None ->
        # relative device (L1 / hotkey mode). Mixing REL_X/REL_Y with ABS_X/ABS_Y
        # on one node confuses libinput, so it is one or the other.
        from evdev import UInput, ecodes as e, AbsInfo
        self.e = e
        self.abs = screen is not None
        keys = keymap.linux_keys() + [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE,
                                      e.BTN_SIDE, e.BTN_EXTRA]
        if self.abs:
            self.set_screen(*screen)
            cap = {
                # BTN_TOUCH declared, never sent. The kernel's joystick driver
                # takes any device with an X axis for a joystick unless it is
                # a plain absolute mouse - three buttons and nothing more - and
                # gave this one /dev/input/js0: to a program reading joysticks
                # there, a second controller with its stick wherever the
                # pointer was. It leaves alone a device with BTN_TOUCH ("Avoid
                # touchpads and touchscreens"); udev comes to the mouse buttons
                # before touch, so to libinput and the desktops this is still a
                # mouse and a keyboard. X.Org's old evdev driver would take it
                # for a touchpad and move it by distances: the package tells
                # it otherwise (packaging/deb/nishro-link-xorg.conf). One
                # device, not a pointer beside a keyboard: libinput takes each
                # device's waiting events in a run, one device after another,
                # so Ctrl and then a click could come out as the click first.
                e.EV_KEY: keys + [e.BTN_TOUCH],
                e.EV_ABS: [(e.ABS_X, AbsInfo(0, 0, ABS_STEPS - 1, 0, 0, 0)),
                           (e.ABS_Y, AbsInfo(0, 0, ABS_STEPS - 1, 0, 0, 0))],
                e.EV_REL: [e.REL_WHEEL, e.REL_HWHEEL],
            }
        else:
            cap = {e.EV_KEY: keys, e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]}
        # Lights, as a keyboard has. The desktop keeps them in step with its
        # Caps Lock and Num Lock on every keyboard it has - this one from the
        # moment it takes it (mutter: meta_seat_impl_take_device) - so this
        # computer's Caps Lock can be read from here (_caps_light), with no
        # keyboard plugged in and whatever program holds the real ones. udev,
        # the joystick driver and X.Org's drivers do not look at lights.
        cap[e.EV_LED] = [e.LED_NUML, e.LED_CAPSL]
        self.ui = UInput(cap, name=VIRTUAL_DEVICE_NAME)
        self._sent = (0, 0)          # the axes' values as the kernel has them: 0 when made
        self._btn = {"left": e.BTN_LEFT, "right": e.BTN_RIGHT, "middle": e.BTN_MIDDLE,
                     "back": e.BTN_SIDE, "forward": e.BTN_EXTRA}
        # A number-pad digit is a digit here whatever this computer's Num Lock
        # is: the keyboard it was typed on has decided (keymap.NumpadDigits).
        self._numpad = keymap.NumpadDigits()
        self._caps = CapsKeeper(self._caps_light, self._caps_press)
        # Game mode's relative mouse: made the first time game mode comes on.
        self._game_ui = None
        self._game_lock = threading.Lock()
        self._game_making = False

    def game(self, on: bool) -> None:
        """Game mode: a game reads its mouse's own movement, which this
        device's absolute axes do not give, and one device cannot have both.
        So a second one, relative only, is made the first time game mode
        comes on - in the background: the kernel and the desktop take a
        moment over a new device - and kept until the program ends."""
        if not (on and self.abs):
            return
        with self._game_lock:
            if self._game_ui is not None or self._game_making:
                return
            self._game_making = True
        threading.Thread(target=self._make_game_device, daemon=True).start()

    def _make_game_device(self) -> None:
        try:
            ui = self._new_game_device()
        except Exception:
            ui = None                 # tried again the next time game mode comes on
        with self._game_lock:
            self._game_ui, self._game_making = ui, False

    def _new_game_device(self):
        from evdev import UInput, ecodes as e
        return UInput(game_device_caps(e), name=GAME_DEVICE_NAME)

    def move_rel(self, dx, dy):
        """A game's movement: the driving mouse's counts, on the game mouse,
        which the desktop gives a game that holds the pointer as its own
        mouse's. Before that device is there, nothing: moved by a position
        instead, the pointer would turn the game's view."""
        ui = self._game_ui
        if ui is None:
            if not self.abs:
                self.move(dx, dy)     # a relative main device can do it itself
            return
        e = self.e
        if dx:
            ui.write(e.EV_REL, e.REL_X, int(dx))
        if dy:
            ui.write(e.EV_REL, e.REL_Y, int(dy))
        ui.syn()

    def move(self, dx, dy):
        if self.abs:
            return
        e = self.e
        if dx:
            self.ui.write(e.EV_REL, e.REL_X, int(dx))
        if dy:
            self.ui.write(e.EV_REL, e.REL_Y, int(dy))
        self.ui.syn()

    def set_screen(self, w, h) -> None:
        """The desktop's size, the whole of it, that the moves are worked out
        on (ABS_STEPS): a monitor plugged in or out, or a login showing more
        than the kernel's first (Node._displays_changed). One pair, read once
        a move."""
        self._size = (max(1, int(w)), max(1, int(h)))

    def move_abs(self, x, y):
        if not self.abs:
            return
        e = self.e
        w, h = self._size
        vx, vy = _abs_value(x, w), _abs_value(y, h)
        if (vx, vy) == self._sent:
            # The kernel drops a value an axis already has, so a move to the
            # values this device last sent would be no movement at all - and
            # this computer's own mouse may have moved the pointer since. Seen
            # on the AIO: no motion for a new device's first move, to 0,0.
            # One value off first, a fraction of a pixel, makes it count. With
            # one axis changed nothing more is needed: the desktop is given
            # both, the unchanged one as it was last sent.
            self.ui.write(e.EV_ABS, e.ABS_Y, vy + 1 if vy < ABS_STEPS - 1 else vy - 1)
            self.ui.syn()
        self.ui.write(e.EV_ABS, e.ABS_X, vx)
        self.ui.write(e.EV_ABS, e.ABS_Y, vy)
        self.ui.syn()
        self._sent = (vx, vy)

    def button(self, name, down):
        code = self._btn.get(name)
        if code is not None:
            self.ui.write(self.e.EV_KEY, code, 1 if down else 0)
            self.ui.syn()

    def wheel(self, dx, dy):
        e = self.e
        if dy:
            self.ui.write(e.EV_REL, e.REL_WHEEL, int(dy))
        if dx:
            self.ui.write(e.EV_REL, e.REL_HWHEEL, int(dx))
        self.ui.syn()

    def key(self, evdev_code, down):
        code, value = int(evdev_code), int(down)
        code = self._numpad(code, value)
        if value == REPEAT:
            return self._repeat(code)
        self.ui.write(self.e.EV_KEY, code, value)
        self.ui.syn()

    def lights_now(self):
        """The lamps the desktop has lit on this device (see EV_LED above),
        as evdev's LED codes - or None, where it cannot be read."""
        dev = getattr(self.ui, "device", None)
        if dev is None:
            return None
        try:
            return frozenset(dev.leds())
        except Exception:
            return None

    def capslock_now(self):
        """This computer's Caps Lock, for the group (CapsKeeper.reading):
        None while a press made to match is landing."""
        return self._caps.reading()

    def caps(self, on):
        """The group's Caps Lock, made this computer's (CapsKeeper)."""
        self._caps(on)

    def _caps_light(self):
        """This device's Caps Lock light, which the desktop sets - not a
        keyboard's, which a program can hold so that the desktop's word never
        reaches it (Nishro Link itself does, for another computer:
        LinuxCapture.show_lights). Where this device cannot be read, the
        keyboards' lights."""
        lit = self.lights_now()
        if lit is not None:
            return self.e.LED_CAPSL in lit
        return keymap.capslock_now()

    def _caps_press(self):
        code = keymap.E["CAPSLOCK"]
        self.ui.write(self.e.EV_KEY, code, 1)
        self.ui.syn()
        self.ui.write(self.e.EV_KEY, code, 0)
        self.ui.syn()

    def _repeat(self, code: int) -> None:
        """Make one more character appear for a key held on the other machine.

        Passing the kernel's repeat value (2) straight through does NOT work, and
        it took real hardware to find out: libinput discards kernel auto-repeat
        and documents that repeat is the compositor's job, but the compositor
        does not repeat for this device in practice. A key held on the other
        machine produced exactly one character either way.

        So emit a release followed by a press. That is what an application
        actually receives from auto-repeat anyway - X11 and Wayland both deliver
        repeats as further key-press events - and unlike value 2 it cannot be
        filtered on the way through.

        Modifiers are skipped: Windows sends repeats for a held Shift too, and
        bouncing it up and down in the middle of a chord would break Shift+key
        for as long as the finger was down. Nothing needs a repeating modifier.
        """
        if code in MODIFIER_CODES:
            return
        self.ui.write(self.e.EV_KEY, code, 0)
        self.ui.syn()
        self.ui.write(self.e.EV_KEY, code, 1)
        self.ui.syn()

    def spotlight(self, x, y):
        """Show where the pointer is - by GNOME's own Locate Pointer: a Ctrl
        pressed and let go on its own sends a ripple out from the pointer. On
        Wayland only the compositor may draw over everything, so this is the
        way that works, and it knows where the pointer really is. Off the
        main path: it asks and sets GNOME's settings, which takes a moment."""
        import threading
        threading.Thread(target=locate_gnome, args=(self,), daemon=True).start()

    def close(self):
        for ui in (self.ui, getattr(self, "_game_ui", None)):
            try:
                if ui is not None:
                    ui.close()
            except Exception:
                pass


# GNOME's Locate Pointer as it is being shown (locate_gnome): is one showing,
# is the setting on for it yet, and until when it is kept on.
_LOCATE = {"lock": threading.Lock(), "showing": False, "on": False, "until": 0.0}


def _ripple(injector) -> None:
    """A lone Ctrl, down and up: GNOME sends a ripple out from the pointer."""
    ctrl = keymap.E["LEFTCTRL"]
    injector.key(ctrl, True)
    time.sleep(0.03)
    injector.key(ctrl, False)


def _not_shown(injector, why: str) -> None:
    """Into the log, with the true reason (the service's: `on_log`)."""
    log = getattr(injector, "on_log", None)
    if log:
        log(f"find the pointer: GNOME's Locate Pointer could not be used here ({why})")


def _why(e) -> str:
    """A failure in a few words - not a timed-out command's whole line, which
    holds the session's environment."""
    if isinstance(e, subprocess.TimeoutExpired):
        return f"gsettings gave no answer in {e.timeout:g} s"
    return str(e) or type(e).__name__


def locate_gnome(injector, settle: float = 0.15, restore_after: float = 1.6,
                 run=None) -> bool:
    """GNOME's Locate Pointer, shown once. If the person has it off, it is
    turned on for the moment and back off after, so their setting stands -
    also when something fails on the way. False, and the reason told to the
    log, when nothing could be shown.

    One asked for while another shows - a second shake, which the shake's
    cooldown lets come 1.5 s after the first - is shown too: Ctrl again,
    with the setting kept on until that ripple is done as well. Seen on the
    AIO (2026-12-24): it was dropped while the first kept the setting on,
    and the log said "not GNOME, or no one logged in", which it was not.
    Asked for before the setting is on, the first's ripple, about to come,
    is the one: a Ctrl then could show nothing.
    """
    if run is None:
        from . import session
        run = session.run

    def gs(verb, *more):
        return run(["gsettings", verb, "org.gnome.desktop.interface",
                    "locate-pointer", *more],
                   capture_output=True, text=True, timeout=3)
    st = _LOCATE
    with st["lock"]:
        if st["showing"]:
            if st["on"]:
                try:
                    _ripple(injector)
                except Exception as e:     # the device gone: told, not raised
                    _not_shown(injector, _why(e))
                    return False
            st["until"] = max(st["until"], time.monotonic() + restore_after)
            return True
        st.update(showing=True, on=False, until=0.0)
    turned_on = False
    try:
        r = gs("get")
        if r.returncode != 0:              # not GNOME, or GNOME without it
            said = (getattr(r, "stderr", None) or "").strip().splitlines()
            _not_shown(injector, said[0][:120] if said else
                       f"gsettings ended with {r.returncode}")
            return False
        if r.stdout.strip() != "true":
            turned_on = True               # from here on, put back at the end
            gs("set", "true")
            time.sleep(settle)             # for the compositor to hear it
        with st["lock"]:
            st["on"] = True
            _ripple(injector)
            st["until"] = max(st["until"], time.monotonic() + restore_after)
        return True
    except Exception as e:                 # nobody logged in; the device gone
        _not_shown(injector, _why(e))
        return False
    finally:
        # Kept on while the ripples asked for go on (about a second each).
        # The last look, the setting put back and the showing over are one
        # step under the lock: one asked for after it starts afresh, and none
        # presses Ctrl once the setting is off again.
        while True:
            with st["lock"]:
                left = st["until"] - time.monotonic() if turned_on else 0.0
                if left <= 0:
                    st.update(showing=False, on=False)
                    if turned_on:
                        try:
                            gs("set", "false")
                        except Exception:
                            pass
                    break
            time.sleep(left)


def make_injector(screen=None, origin=(0, 0)) -> Injector:
    if sys.platform == "win32":
        return WindowsInjector(origin=origin)
    return LinuxInjector(screen=screen)
