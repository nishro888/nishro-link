"""Linux input capture via evdev: reads /dev/input, grabs (EVIOCGRAB) to suppress.

The Wayland-safe counterpart to capture_win.py, and the same contract: report
local physical input to a Node sink, swallow it when told to, decide nothing.

Needs `pip install evdev` and read access to /dev/input/* - add the user to the
`input` group (`sudo usermod -aG input $USER`) and log back in. Unlike injection,
there is no portal-free alternative to this.

P6 lives here: should_capture() refuses our own uinput device. Every node
captures AND injects at once, so without that check a node reads back its own
injections, claims the baton, and feeds back forever at wire speed.

Unlike Windows there is no absolute pointer to read - evdev gives relative
deltas - so on_pointer() is synthesised from a position this module tracks
itself while unsuppressed.

Mice can be left with the desktop while input otherwise goes elsewhere
(open_mice): a drag of files from here, let go of on another computer, must
end here, and the desktop sees the button come up only from the mouse that
pressed it.
"""
from __future__ import annotations

import glob
import os
import selectors
import threading
import time

from . import keymap
from .inject import VIRTUAL_DEVICE_NAME

KEY_LEFTCTRL, KEY_RIGHTCTRL = 29, 97
KEY_A, BTN_LEFT, REL_X = 30, 272, 0   # for should_capture, which takes no evdev
# A keyboard's media keys - mute, volume, play, next, previous, stop, and
# brightness with them - usually come on a device of their own ("... Consumer
# Control"), with no letter keys. Not read, they always acted on THIS
# computer, wherever the pointer was. Reported on the AIO. Such a device is
# known by its sound and playback keys: brightness alone is the display's own
# device ("Video Bus"), which is not a keyboard and is left alone.
MEDIA_KEYS = frozenset({113, 114, 115, 163, 164, 165, 166})
# ...but not a device that also carries power, sleep or wake - grabbed while the
# pointer is elsewhere, the machine's own buttons would go with it - unless it
# is a keyboard's media collection ("... Consumer Control"). Cheap keyboards
# declare the whole consumer range there, power and sleep included, with no
# such keys on them: skipping it left the AIO keyboard's volume dial acting on
# the AIO wherever the pointer was. Power, sleep and wake never leave this
# computer anyway (NodeCore.local_key presses them here again).
SYSTEM_KEYS = keymap.SYSTEM
RESCAN_S = 2.0      # how often to look for a keyboard or mouse that has just appeared
# The keys that make a device a keyboard: the letters. A mouse's side buttons
# may be keys, a keyboard's media device has no letters and no pointer.
TYPING_KEYS = frozenset(range(16, 26)) | frozenset(range(30, 39)) | \
    frozenset(range(44, 51))


def is_own_virtual_device(name: str) -> bool:
    """P6: is this the uinput device WE created?

    Prefix, not equality, because the kernel may suffix a name when a stale
    device from a crashed run still holds the original.
    """
    return (name or "").startswith(VIRTUAL_DEVICE_NAME)


def should_capture(name: str, key_codes, rel_codes) -> bool:
    """Is this device a real keyboard or mouse we should read?

    Pure, so P6 is testable on any machine - unlike the bug it prevents.
    """
    if is_own_virtual_device(name):
        return False
    if KEY_A in key_codes or REL_X in rel_codes or BTN_LEFT in key_codes:
        return True
    keys = set(key_codes)
    if not keys & MEDIA_KEYS:
        return False
    return not keys & SYSTEM_KEYS or (name or "").rstrip().endswith("Consumer Control")


class LinuxCapture:
    def __init__(self, screen=(1920, 1080)):
        self.sink = None
        self.sw, self.sh = screen
        self._sup_mouse = False
        self._sup_kb = False
        self._x, self._y = self.sw // 2, self.sh // 2   # our own idea of the pointer
        self._devs = []
        self._paths = {}          # /dev/input/eventN -> the device open there
        self._skipped = {}        # path -> inode: looked at, not a keyboard or mouse
        self._lock = threading.Lock()   # the device list: the reader vs set_suppress
        # Taken with the mouse: devices that point and do not type. Every
        # other device - a keyboard, its media keys, a keyboard with a pad
        # of its own - is taken with the keys. See _regrab.
        self._pointing = set()
        # By path: evdev's devices compare equal by what they are, and so
        # cannot go in a set.
        self._mice = set()        # the devices that move the pointer
        self._mice_open = False   # ...left with the desktop all the same (open_mice)
        self._taken = set()       # the devices grabbed now
        self._held = set()
        # Keys pressed while their keyboard was the desktop's: code -> the
        # device. Its keyboard is not taken until they are let go - see _regrab.
        self._here = {}
        self._perm_denied = False
        self._sel = selectors.DefaultSelector()
        # Number-pad keys held, as their press was sent (_numpad).
        self._numpad_as = {}
        self._stop = False
        # Back and forward: BTN_SIDE and BTN_EXTRA on most mice, BTN_BACK
        # and BTN_FORWARD on some. They used to be read and dropped.
        self._btn = {272: "left", 273: "right", 274: "middle",
                     275: "back", 276: "forward", 277: "forward", 278: "back"}

    # ---- lifecycle ----
    def start(self, sink):
        self.sink = sink
        self._open_devices()
        if not self._devs:
            if self._perm_denied:
                raise PermissionError(
                    "Can't read /dev/input/* - add your user to the 'input' group "
                    "(sudo usermod -aG input $USER) and log back in.")
            raise RuntimeError("No keyboard or mouse input devices found.")
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop = True

    def set_suppress(self, mouse: bool, keyboard: bool,
                     cursor_here: bool = False):
        """Take the mice while `mouse` is swallowed, the keyboards while
        `keyboard` is. cursor_here is unused: evdev grabs whole devices and
        forwards raw deltas, so there is no anchor to place and no screen
        edge to be pinned against. Windows needs it; this does not.

        Driven from another computer with the pointer here, only the mouse
        is swallowed - its moves only ask for control back - and the
        keyboard types here, as it is. This took both, once: evdev takes a
        whole device, and the keyboard went with the mouse. Its keys came to
        NodeCore, which plays nothing for the computer the pointer is on, so
        they were lost (reported 2026-12-23: the AIO's keyboard dead under
        the laptop's mouse; so since 0.9). A device is one or the other -
        _regrab - so the two are taken apart."""
        with self._lock:
            if (bool(mouse), bool(keyboard)) == (self._sup_mouse, self._sup_kb):
                return
            self._sup_mouse, self._sup_kb = bool(mouse), bool(keyboard)
            self._regrab()

    def note_injected(self, x: int, y: int) -> None:
        """We just placed the pointer ourselves; track it, or the next real
        movement is measured from a position the pointer left long ago. Same
        hazard as on Windows - see WinCapture.note_injected."""
        self._x, self._y = int(x), int(y)

    def open_mice(self, on: bool) -> None:
        """Leave this computer's mice with the desktop while input otherwise
        goes elsewhere - or take them again. Files dragged from here and let
        go of on another computer: taken, the desktop never sees the button
        come up, and the drag stays stuck here; left with it, the release
        drops them on the drop pad (Node.pad_ready). They are still read, so
        the pointer over there still moves. Keyboards stay taken."""
        with self._lock:
            if bool(on) == self._mice_open:
                return
            self._mice_open = bool(on)
            self._regrab()

    # ---- internals ----
    def _open_devices(self):
        """Open every keyboard and mouse not open already: at start, and every
        RESCAN_S after it. Once was not enough - a keyboard that appears later
        (a wireless one waking, a Bluetooth one connecting after login, one
        plugged back in) was never read, so its keys typed here while the
        pointer was on another computer. Seen on the AIO.

        glob directly rather than evdev.list_devices(), which silently hides
        nodes we cannot read - making a permission problem invisible."""
        from evdev import InputDevice, ecodes as ec
        present = sorted(glob.glob("/dev/input/event*"))
        for path in list(self._skipped):
            if path not in present:
                del self._skipped[path]
        for path in present:
            if path in self._paths:
                continue
            ino = _inode(path)
            if ino is not None and self._skipped.get(path) == ino:
                continue                 # the same node as last time: still not ours
            try:
                d = InputDevice(path)
            except PermissionError:
                self._perm_denied = True
                continue
            except OSError:
                continue
            try:
                caps = d.capabilities()
                wanted = should_capture(d.name, caps.get(ec.EV_KEY, []),
                                        caps.get(ec.EV_REL, []))
            except Exception:
                wanted = False
            if not wanted:
                self._skipped[path] = ino
                _close(d)
                continue
            try:
                keys = set(caps.get(ec.EV_KEY, []))
                mouse = BTN_LEFT in keys or REL_X in caps.get(ec.EV_REL, [])
                types = bool(keys & TYPING_KEYS)
            except Exception:
                mouse = types = False
            with self._lock:
                self._devs.append(d)
                self._paths[path] = d
                self._sel.register(d, selectors.EVENT_READ)
                if mouse:
                    self._mice.add(path)
                    if not types:
                        self._pointing.add(path)
                self._regrab()           # arrived while input is going elsewhere

    def _prune_here(self):
        """Keys held here whose release never came - the kernel's queue
        overflowing, say - would keep their keyboard here for good while the
        pointer is away. The kernel knows what is held; ask it."""
        with self._lock:
            gone = []
            for code, path in self._here.items():
                d = self._paths.get(path)
                try:
                    if d is None or code not in d.active_keys():
                        gone.append(code)
                except Exception:
                    continue                     # cannot tell: leave it
            for code in gone:
                del self._here[code]
            if gone:
                self._regrab()

    def _drop(self, d):
        """A device that went away. Left registered, select() spins at 100% CPU."""
        with self._lock:
            try:
                self._sel.unregister(d)
            except (KeyError, ValueError):
                pass
            if d in self._devs:
                self._devs.remove(d)
            for path, dev in list(self._paths.items()):
                if dev is d:
                    del self._paths[path]
                    self._mice.discard(path)
                    self._pointing.discard(path)
                    self._taken.discard(path)
                    for code in [c for c, p in self._here.items() if p == path]:
                        del self._here[code]     # nothing held on a device gone
        _close(d)

    def _regrab(self):
        """Lock held. Each device taken, or given back, as things now stand:
        a mouse while the mouse is swallowed, anything else while the keys
        are - except a mouse left open, or a keyboard with a key held here."""
        holding = set(self._here.values())
        for path, d in list(self._paths.items()):
            # A device is a mouse only if it points and cannot type: a
            # keyboard with a touchpad goes with the keys, or its keys would
            # be lost whenever another computer drives this one - a touch on
            # its pad still asks for control back (_motion).
            taken = self._sup_mouse if path in self._pointing else self._sup_kb
            # A keyboard with a key held here waits for it: taken, the
            # desktop would never see that key come up, and it would stay
            # pressed here (reported 2026-11-21: Ctrl held while the pointer
            # crossed - scrolling zoomed until Ctrl was pressed again). The
            # maintainer's choice: a key stays where it was pressed until let
            # go. A whole device is taken or none of it, so the keyboard
            # meanwhile still types here.
            want = (taken and not (self._mice_open and path in self._mice)
                    and path not in holding)
            if want and path not in self._taken:
                try:
                    d.grab()
                    self._taken.add(path)
                except Exception:
                    pass
            elif not want and path in self._taken:
                try:
                    d.ungrab()
                except Exception:
                    pass
                self._taken.discard(path)

    def _run(self):
        from evdev import ecodes as ec
        next_scan = time.monotonic() + RESCAN_S
        while not self._stop:
            for k, _ in self._sel.select(timeout=0.2):
                try:
                    for e in k.fileobj.read():
                        self._handle(e, ec, k.fileobj)
                except OSError:
                    self._drop(k.fileobj)                  # unplugged
                except Exception:
                    pass                                   # P4: fail open
            if time.monotonic() >= next_scan:
                next_scan = time.monotonic() + RESCAN_S
                try:
                    self._open_devices()
                    self._prune_here()
                except Exception:
                    pass                                   # P4: fail open
        self.set_suppress(False, False)

    def _handle(self, e, ec, dev=None):
        if e.type == ec.EV_KEY:
            code, val = e.code, e.value          # 1 down, 2 autorepeat, 0 up
            if code in self._btn:
                if val != 2:                     # buttons do not auto-repeat
                    self.sink.on_button(self._btn[code], val == 1)
                return
            path = getattr(dev, "path", None)
            here = path is not None and path not in self._taken
            if val == 1:
                self._held.add(code)
                if here:
                    with self._lock:
                        self._here[code] = path  # the desktop saw it go down
            elif val == 0:
                self._held.discard(code)
                if code in self._here:
                    with self._lock:
                        self._here.pop(code, None)
                        self._regrab()           # its keyboard may go over now
            # Only a FRESH press can trip the failsafe; otherwise holding both
            # Ctrls would fire it over and over as the repeats arrived.
            if val == 1 and {KEY_LEFTCTRL, KEY_RIGHTCTRL} <= self._held:
                self.sink.on_failsafe()
                return
            if here and self._sup_kb and val:
                return       # typed on a keyboard still waiting: the desktop's
            code = self._numpad(code, val)
            if code is None:
                return       # a number-pad 5 with Num Lock off: nothing at all
            # val passes through as itself, repeats included: dropping them meant
            # a key held on THIS machine also typed only one character over there.
            self.sink.on_key(code, val)

        elif e.type == ec.EV_REL:
            if e.code == ec.REL_X:
                self._motion(e.value, 0)
            elif e.code == ec.REL_Y:
                self._motion(0, e.value)
            elif e.code == ec.REL_WHEEL:
                self.sink.on_wheel(0, e.value)
            elif e.code == ec.REL_HWHEEL:
                self.sink.on_wheel(e.value, 0)

    def _numpad(self, code, val):
        """A number-pad key as this computer's Num Lock means it - the
        keyboard it is typed on decides (the maintainer's choice,
        2026-12-23): the digit with it on, the key it stands for with it off
        (keymap.NUMPAD_OFF). Not known: a number pad is used for numbers.
        Decided at the press, so its repeats and its release say the same
        even if Num Lock changes while it is held."""
        if code not in keymap.NUMPAD_OFF:
            return code
        if val == 1:
            meant = code if keymap.numlock_now() is not False else keymap.NUMPAD_OFF[code]
            self._numpad_as[code] = meant
            return meant
        meant = self._numpad_as.get(code, code)
        if val == 0:
            self._numpad_as.pop(code, None)
        return meant

    def _motion(self, dx, dy):
        if self._sup_mouse:
            self.sink.on_motion(dx, dy)
            return
        # Not suppressing: the compositor is moving the real pointer and we
        # cannot read where it put it, so we track it ourselves. Clamping here is
        # what lets NodeCore see movement the screen edge ate, which is what
        # carries the cursor onto the next machine.
        self._x = max(0, min(self.sw - 1, self._x + dx))
        self._y = max(0, min(self.sh - 1, self._y + dy))
        self.sink.on_pointer(self._x, self._y, dx, dy)


def _inode(path):
    """Which device node this is: udev makes a new one for a new device, even
    at a path an old one used."""
    try:
        return os.stat(path).st_ino
    except OSError:
        return None


def _close(d):
    try:
        d.close()
    except Exception:
        pass
