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
deltas, and Wayland tells no program where the pointer is - so on_pointer()
is synthesised from a position this module keeps itself while unsuppressed:
the mouse's counts, accelerated as the desktop accelerates them
(pointer_accel), with the desktop's own settings (MouseSettings).

Mice can be left with the desktop while input otherwise goes elsewhere
(open_mice): a drag of files from here, let go of on another computer, must
end here, and the desktop sees the button come up only from the mouse that
pressed it.
"""
from __future__ import annotations

import glob
import os
import selectors
import subprocess
import threading
import time

from . import keymap, pointer_accel
from .inject import GAME_DEVICE_NAME, VIRTUAL_DEVICE_NAME

KEY_LEFTCTRL, KEY_RIGHTCTRL = 29, 97
KEY_LEFTALT, KEY_RIGHTALT, KEY_G = 56, 100, 34   # game mode: Ctrl + left Alt + G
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
EV_SYN, EV_LED = 0, 0x11
SYN_REPORT = 0      # the end of a frame: the desktop moves the pointer once per frame
LED_NUML, LED_CAPSL = 0, 1
LAMPS = frozenset({LED_NUML, LED_CAPSL})   # the lamps shown on a held keyboard (show_lights)
SETTINGS_S = 10.0   # how often to look whether GNOME's mouse settings may have changed
SETTINGS_RETRY_S = 60.0   # ...and, when they could not be read, to try again
UDEV_DATA = "/run/udev/data"   # udev's database: what it knows of each device
# A device's events not yet read when it is grabbed or let go are at most
# this old: the kernel keeps a reader only a few hundred of them.
BACKLOG_US = 1000000
GRABS_KEPT = 4       # ...and the grabs and let-gos a frame is judged by, per device
# A device taken or given back: _IOW('E', 0x90, int), as <linux/input.h> has
# it - made here so the call can be the standard library's (_hand_back).
EVIOCGRAB = 0x40044590
# The longest the reading thread waits for the devices to be given back. It
# takes milliseconds; a call stuck in the kernel must not hold the thread (P1).
LET_GO_WAIT_S = 0.5
# The keys that make a device a keyboard: the letters. A mouse's side buttons
# may be keys, a keyboard's media device has no letters and no pointer.
TYPING_KEYS = frozenset(range(16, 26)) | frozenset(range(30, 39)) | \
    frozenset(range(44, 51))


def is_own_virtual_device(name: str) -> bool:
    """P6: is this the uinput device WE created?

    Prefix, not equality, because the kernel may suffix a name when a stale
    device from a crashed run still holds the original. Game mode's mouse is
    ours too: read back, a game's movement would claim the pointer.
    """
    name = name or ""
    return name.startswith(VIRTUAL_DEVICE_NAME) or name.startswith(GAME_DEVICE_NAME)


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
    def __init__(self, screen=(1920, 1080), settings=None):
        self.sink = None
        # The desktop's size, the whole of it: where the pointer is kept
        # (set_screen). One pair, read once a frame.
        self._size = (int(screen[0]), int(screen[1]))
        self._sup_mouse = False
        self._sup_kb = False
        w, h = self._size
        self._x, self._y = w // 2, h // 2   # our own idea of the pointer
        # ...to a fraction of a pixel, as the desktop keeps it: a slow
        # crawl moves it less than a pixel a count.
        self._fx, self._fy = float(self._x), float(self._y)
        self._counts = {}         # path -> [dx, dy]: a frame's counts, until its SYN_REPORT
        # path -> pointer_accel.MouseAccel, one per mouse as libinput keeps
        # one, or None for a trackpoint (its counts as they are).
        self._accel = {}
        # GNOME's accel-profile and speed, as last read - libinput's
        # defaults until then - and where they are read from.
        self._mouse_settings = ("adaptive", 0.0)
        self._settings = settings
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
        # path -> ((when, taken), ...): each device's last few grabs and
        # let-gos, oldest first, on the clock the kernel stamps its events
        # with - evdev's own for a reader that never asked for another, the
        # wall clock. A frame belongs to the desktop or to us by when it was
        # made, not when it is read (_desktop_saw). A tuple, swapped whole:
        # the reading thread sees the old one or the new.
        self._grabbed_at = {}
        self._event_clock = time.time
        self._lamps = {}          # path -> the LAMPS it has, for show_lights
        self._held = set()
        self._hot = set()            # a shortcut's key, kept from the computer it goes to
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
        if self._settings is None:
            self._settings = MouseSettings()
        threading.Thread(target=self._watch_settings, daemon=True).start()

    def stop(self):
        self._stop = True

    def _watch_settings(self):
        """GNOME's mouse settings, looked at every SETTINGS_S. On a thread
        of its own: reading them may start a program, and the reading thread
        must never wait (P1). A tuple, swapped whole, so the reading thread
        sees the old settings or the new, never half of each."""
        while not self._stop:
            try:
                got = self._settings.poll()
                if got is not None:
                    self._mouse_settings = got
            except Exception:
                pass                     # P4: fail open - the last settings stand
            time.sleep(SETTINGS_S)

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
        self._fx, self._fy = float(self._x), float(self._y)

    def set_screen(self, w: int, h: int) -> None:
        """The desktop has a new size (Node._displays_changed): a monitor
        plugged in or out, or a login showing more of them than the kernel's
        first, which is all there is to go by before anyone logs in. Kept
        to the old size, the pointer worked out here stopped in the middle
        of a desktop that grew. Where it is now is not known: the count goes
        on from where it was, inside the new edges."""
        w, h = max(1, int(w)), max(1, int(h))
        self._size = (w, h)
        self._fx, self._fy = _clamp(self._fx, w), _clamp(self._fy, h)
        self._x, self._y = int(self._fx), int(self._fy)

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

    def show_lights(self, lit) -> None:
        """The desktop's Caps Lock and Num Lock lamps (`lit`: the LED codes
        it has on - LinuxInjector.lights_now), shown on this computer's
        keyboards while they are held for another computer. The desktop sets
        every keyboard's lamps itself, but its word does not reach one that
        is held: the kernel passes a grabbed device nothing but from whoever
        grabbed it (input_inject_event). And while one is held, its Caps Lock
        still follows the group's (NodeCore.local_caps) and its Num Lock is
        pressed here (local_key): left as they were, its lamps would say the
        opposite of what its keys now do - and still say it when the pointer
        came home. Only a lamp that differs is set. Asked on the heartbeat."""
        if lit is None:
            return
        with self._lock:
            held = [(self._paths[p], self._lamps[p]) for p in self._taken
                    if p in self._paths and p in self._lamps]
        for d, lamps in held:
            try:
                on = set(d.leds())
                wrong = [c for c in sorted(lamps) if (c in lit) != (c in on)]
                for c in wrong:
                    d.write(EV_LED, c, int(c in lit))
                if wrong:
                    d.write(EV_SYN, SYN_REPORT, 0)
            except Exception:
                pass                     # unplugged, or opened only for reading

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
                lamps = frozenset(caps.get(EV_LED, [])) & LAMPS
            except Exception:
                mouse = types = False
                lamps = frozenset()
            with self._lock:
                self._devs.append(d)
                self._paths[path] = d
                if lamps:
                    self._lamps[path] = lamps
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
                    self._lamps.pop(path, None)
                    for code in [c for c, p in self._here.items() if p == path]:
                        del self._here[code]     # nothing held on a device gone
                    # A device plugged in at this path later is another
                    # device, with an acceleration of its own (libinput's too).
                    self._accel.pop(path, None)
                    self._counts.pop(path, None)
                    self._grabbed_at.pop(path, None)
        _close(d)

    def _regrab(self):
        """Lock held. Each device taken, or given back, as things now stand:
        a mouse while the mouse is swallowed, anything else while the keys
        are - except a mouse left open, or a keyboard with a key held here."""
        holding = set(self._here.values())
        going = []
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
                    self._note_grab(path, True)
                except Exception:
                    pass
            elif not want and path in self._taken:
                going.append((path, d))
        if going:
            self._let_go(going)

    def _let_go(self, going) -> None:
        """Lock held. Give devices back to the desktop, all at once.

        Each let-go hands its device back at the start of its call, then
        waits out two RCU grace periods, milliseconds each, before it
        returns. One after another, the waits added up: seen on the AIO
        (2026-12-26), after a return the desktop got the mouse 52 and 55 ms
        after the pointer was put - four of the keyboard's devices were let
        go before it - so the pointer stood still that long, and a key
        pressed meanwhile was lost (taken still, the desktop never had it;
        the pointer home, it was not sent on). Each on a thread of its own,
        the kernel hands them all back at once and their waits overlap; this
        thread waits for the longest, not the sum, and never longer than
        LET_GO_WAIT_S. A device not back by then counts as given back, as
        one whose call failed always has.

        Each is timed at the start of its own call: the frames made during
        its wait already go to the desktop. Timed after the call, they were
        taken for ours (seen on the AIO, 2026-12-26: after each return the
        pointer counted 24 to 136 px further on than it was). Taking a
        device is the other way round: done at the end of its call, which
        does not wait."""
        began = {}

        def hand_back(path, d):
            began[path] = self._event_clock()
            _hand_back(d)
        threads = [threading.Thread(target=hand_back, args=(path, d), daemon=True,
                                    name="let go of " + str(path))
                   for path, d in going]
        at = self._event_clock()
        for t in threads:
            t.start()
        until = time.monotonic() + LET_GO_WAIT_S
        for t in threads:
            t.join(max(0.0, until - time.monotonic()))
        for path, _ in going:
            self._taken.discard(path)
            self._note_grab(path, False, began.get(path, at))

    def _note_grab(self, path, taken: bool, at: float = None) -> None:
        was = self._grabbed_at.get(path, ())
        when = self._event_clock() if at is None else at
        now = (int(when * 1000000), taken)
        self._grabbed_at[path] = (was + (now,))[-GRABS_KEPT:]

    def _desktop_saw(self, path, t_us: int) -> bool:
        """Did the desktop get the frame `path` sent at `t_us`? A grabbed
        device's events go to the grabber alone, and the ones it has not read
        yet stay its own after it lets go - and the other way round when it
        takes the device. Measured on the AIO (2026-12-26): every sign 103 px
        right of the pointer, the height right to the pixel. The count that
        brought the pointer home was read while the mouse was taken; Node put
        the pointer where it came in and let the mouse go in the middle of
        that frame, and the frame's end, and the frames queued behind it, all
        made while the mouse was taken, moved the position on - where the
        desktop had seen none of them."""
        taken = path in self._taken
        # Back from the last change, while the frame was made before it: as
        # it was before that one. Over the edge and back twice in a second
        # is three changes; a frame read late is judged by its own moment.
        # Made longer before than anything left unread can be - or stamped
        # on another clock than the one asked - as the device is now.
        for when, after in reversed(self._grabbed_at.get(path, ())):
            if not 0 < when - t_us <= BACKLOG_US:
                break
            taken = not after
        return not taken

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
            if code == KEY_G and (code in self._hot or (
                    val == 1 and game_keys(self._held))):
                # Game mode's shortcut (game.py): never sent to the computer
                # the keys go to, nor its repeats or its release. A keyboard
                # this computer's desktop has - the pointer here - gets it
                # too: nothing can be kept from it without taking the
                # keyboard, and GNOME gives Ctrl+Alt+G to nothing.
                if val == 1 and code not in self._hot:
                    self._hot.add(code)
                    self.sink.on_hotkey("game")
                elif val == 0:
                    self._hot.discard(code)
                return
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
                self._motion(e.value, 0, dev)
            elif e.code == ec.REL_Y:
                self._motion(0, e.value, dev)
            elif e.code == ec.REL_WHEEL:
                self.sink.on_wheel(0, e.value)
            elif e.code == ec.REL_HWHEEL:
                self.sink.on_wheel(e.value, 0)

        elif e.type == ec.EV_SYN and e.code == SYN_REPORT:
            self._moved(dev, e)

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

    def _motion(self, dx, dy, dev=None):
        if self._sup_mouse:
            self.sink.on_motion(dx, dy)
        # Added up until the frame's end, as libinput adds them: the desktop
        # moves the pointer once a frame, by the whole frame (_moved).
        path = getattr(dev, "path", None)
        counts = self._counts.get(path)
        if counts is None:
            self._counts[path] = [dx, dy]
        else:
            counts[0] += dx
            counts[1] += dy

    def _moved(self, dev, e):
        """A frame's end. Not suppressing, the desktop is moving the real
        pointer and will not say where it put it, so the move is worked out
        here as the desktop works it out. Stopping at the screen's edge here
        is what lets NodeCore see the movement the edge ate, which is what
        carries the cursor onto the next machine."""
        path = getattr(dev, "path", None)
        counts = self._counts.pop(path, None)
        if counts is None:
            return
        if not self._desktop_saw(path, e.sec * 1000000 + e.usec):
            return                # grabbed when made: the desktop never saw it
        dx, dy = counts
        acc = self._accel_for(path)
        if acc is None:
            ax, ay = float(dx), float(dy)
        else:
            ax, ay = acc.move(dx, dy, e.sec * 1000000 + e.usec)
        if self._sup_mouse:
            # A mouse left with the desktop (open_mice): the desktop moved the
            # pointer, and NodeCore puts it back on the pad - note_injected.
            # Only the acceleration had to see the frame, as libinput did.
            return
        w, h = self._size
        self._fx = _clamp(self._fx + ax, w)
        self._fy = _clamp(self._fy + ay, h)
        self._x, self._y = int(self._fx), int(self._fy)
        self.sink.on_pointer(self._x, self._y, dx, dy)

    def _accel_for(self, path):
        """This mouse's acceleration: made at its first move - udev has long
        finished describing the device by then - and kept up with GNOME's
        settings. None for a trackpoint, whose curve is not ported."""
        settings = self._mouse_settings
        if path not in self._accel:
            props = _udev_props(path) if path else {}
            if props.get("ID_INPUT_POINTINGSTICK") == "1":
                self._accel[path] = None
            else:
                dpi = pointer_accel.mouse_dpi(props.get("MOUSE_DPI"))
                self._accel[path] = pointer_accel.MouseAccel(
                    *settings, dpi=dpi or pointer_accel.DEFAULT_DPI)
        acc = self._accel[path]
        if acc is not None and acc.settings != settings:
            acc.configure(*settings)
        return acc


def game_keys(held) -> bool:
    """Ctrl, and the LEFT Alt without the right one (AltGr on many
    layouts), held: with G, game mode's shortcut."""
    return (bool(held & {KEY_LEFTCTRL, KEY_RIGHTCTRL}) and KEY_LEFTALT in held
            and KEY_RIGHTALT not in held)


def _hand_back(d) -> None:
    """d.ungrab(): the same call, through the standard library, which lets
    go of Python's lock while the kernel waits. python-evdev's own keeps it
    (its C call never allows other threads: evdev 1.9.3, input.c), so the
    devices would still be given back one after another, and every other
    thread of the service would stand still with them. Where that cannot be
    done - no fcntl, no descriptor, a kernel that numbers the call another
    way - python-evdev's. Never raises."""
    try:
        import fcntl
        fcntl.ioctl(int(d.fd), EVIOCGRAB, 0)
        return
    except Exception:
        pass
    try:
        d.ungrab()
    except Exception:
        pass


def _clamp(v: float, size: int) -> float:
    """Where the desktop (Mutter) keeps the pointer: anywhere on the screen,
    to a fraction of a pixel; past an edge, on that edge's last pixel."""
    if v < 0:
        return 0.0
    if v >= size:
        return float(size - 1)
    return v


def _udev_props(path) -> dict:
    """What udev knows of a device - MOUSE_DPI, ID_INPUT_POINTINGSTICK -
    from its own database, where libinput gets it too. {} if not there."""
    try:
        rdev = os.stat(path).st_rdev
        name = "%s/c%d:%d" % (UDEV_DATA, os.major(rdev), os.minor(rdev))
        with open(name, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError, AttributeError):   # AttributeError: no os.major here
        return {}
    props = {}
    for line in lines:
        if line.startswith("E:"):
            key, sep, value = line[2:].partition("=")
            if sep:
                props[key] = value
    return props


def _home_of(user: str) -> str:
    import pwd
    return pwd.getpwnam(user).pw_dir


class MouseSettings:
    """GNOME's mouse settings - accel-profile and speed - read when they may
    have changed. dconf keeps a person's settings in one file, written anew
    whenever one of them changes: looking at its time costs nothing, while
    starting gsettings does (as the service, through runuser: a login
    session each time, and two lines in the journal). So it is read once
    for each person who logs in, and again only when that file changes.

    Not GNOME (no such settings) or no one logged in: libinput's defaults,
    which the caller keeps. Blocks - it may start gsettings - so never on
    the reading thread."""

    SCHEMA = "org.gnome.desktop.peripherals.mouse"

    def __init__(self, run=None, active=None, home=None, stat=os.stat,
                 clock=time.monotonic):
        self._run, self._active, self._home = run, active, home or _home_of
        self._stat, self._clock = stat, clock
        self._seen = None        # (user, the file's time) when last read
        self._retry_at = None

    def poll(self):
        """(profile, speed) when read anew, else None."""
        from . import session
        s = (self._active or session.active)()
        if not s or not s.get("user"):
            return None
        user = s["user"]
        try:
            home = self._home(user).rstrip("/")
            changed = self._stat(home + "/.config/dconf/user").st_mtime_ns
        except (OSError, KeyError, ImportError):
            changed = None       # none yet: everything at its default, read once
        key = (user, changed)
        if key == self._seen:
            return None
        now = self._clock()
        if self._retry_at is not None and now < self._retry_at:
            return None
        try:
            r = (self._run or session.run)(
                ["gsettings", "list-recursively", self.SCHEMA],
                capture_output=True, text=True, timeout=5)
            got = (pointer_accel.parse_mouse_settings(r.stdout)
                   if r.returncode == 0 else None)
        except (OSError, LookupError, subprocess.SubprocessError):
            got = None
        if got is None:
            # Not GNOME, or its session not up yet: again later, not at
            # every look.
            self._retry_at = now + SETTINGS_RETRY_S
            return None
        self._seen, self._retry_at = key, None
        return got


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
