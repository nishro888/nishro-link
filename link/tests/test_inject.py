"""Injection: the parts that are decidable without a real device.

LinuxInjector normally needs /dev/uinput, but the interesting logic - what a
repeat actually turns into - is reachable by standing in a fake uinput in place
of the real one.
"""
import sys
import types

import pytest

from link.inject import MODIFIER_CODES, REPEAT, LinuxInjector


class FakeUInput:
    def __init__(self):
        self.writes = []

    def write(self, etype, code, value):
        self.writes.append((etype, code, value))

    def syn(self):
        self.writes.append(("syn",))

    def close(self):
        pass


EV_KEY = 1
KEY_G, KEY_LEFTSHIFT = 34, 42


def linux_injector():
    """A LinuxInjector without evdev: only .key() is exercised here."""
    inj = LinuxInjector.__new__(LinuxInjector)
    inj.e = types.SimpleNamespace(EV_KEY=EV_KEY)
    inj.ui = FakeUInput()
    inj.abs = True
    inj._btn = {}
    from link.keymap import NumpadDigits
    inj._numpad = NumpadDigits(lambda: True)
    return inj, inj.ui


def keys(ui):
    return [(c, v) for w in ui.writes if len(w) == 3 for _, c, v in [w]]


# ------------------------------------------ a held key must keep typing
def test_a_repeat_becomes_a_release_then_a_press():
    """Reported twice: holding 'g' printed one 'g' on the other machine.

    Passing evdev's repeat value (2) through does not work. libinput discards
    kernel auto-repeat and documents repeat as the compositor's job, but the
    compositor does not repeat for this device in practice. A release followed by
    a press cannot be filtered, and is what an application receives from
    auto-repeat anyway.
    """
    inj, ui = linux_injector()
    inj.key(KEY_G, REPEAT)
    assert keys(ui) == [(KEY_G, 0), (KEY_G, 1)]


def test_each_half_of_the_repeat_is_flushed_separately():
    """One syn per event, or the release and press arrive in the same frame and
    the application sees no change at all."""
    inj, ui = linux_injector()
    inj.key(KEY_G, REPEAT)
    assert ui.writes == [(EV_KEY, KEY_G, 0), ("syn",), (EV_KEY, KEY_G, 1), ("syn",)]


def test_a_held_key_produces_one_character_per_repeat():
    inj, ui = linux_injector()
    inj.key(KEY_G, 1)
    for _ in range(5):
        inj.key(KEY_G, REPEAT)
    inj.key(KEY_G, 0)
    presses = [v for c, v in keys(ui) if c == KEY_G and v == 1]
    assert len(presses) == 6, "one real press plus one per repeat"


# ------------------------------------------------ but never a modifier
def test_a_repeating_modifier_is_ignored():
    """Windows sends repeats for a held Shift too. Bouncing it up and down mid
    chord would break Shift+key for as long as the finger was down."""
    inj, ui = linux_injector()
    inj.key(KEY_LEFTSHIFT, REPEAT)
    assert ui.writes == []


@pytest.mark.parametrize("code", sorted(MODIFIER_CODES))
def test_no_modifier_is_ever_bounced(code):
    inj, ui = linux_injector()
    inj.key(code, REPEAT)
    assert ui.writes == []


def test_modifiers_still_press_and_release_normally():
    inj, ui = linux_injector()
    inj.key(KEY_LEFTSHIFT, 1)
    inj.key(KEY_LEFTSHIFT, 0)
    assert keys(ui) == [(KEY_LEFTSHIFT, 1), (KEY_LEFTSHIFT, 0)]


# ------------------------------------------------- ordinary presses
def test_press_and_release_pass_straight_through():
    inj, ui = linux_injector()
    inj.key(KEY_G, True)
    inj.key(KEY_G, False)
    assert keys(ui) == [(KEY_G, 1), (KEY_G, 0)]


def test_bools_and_ints_mean_the_same_thing():
    inj, ui = linux_injector()
    inj.key(KEY_G, True)
    inj.key(KEY_G, 1)
    assert keys(ui) == [(KEY_G, 1), (KEY_G, 1)]


def windows_injector_on_paper(sent, scan=30):
    """A WindowsInjector with nothing of Windows in it but the structures.

    SendInput is answered rather than called, so what WOULD have been sent is
    what the test reads. The structures themselves are real: INPUT must be
    exactly the size Windows expects or SendInput quietly does nothing, so a
    fake of those would hide the one thing most worth getting right.
    """
    import ctypes
    import ctypes.wintypes  # noqa: F401 - __init__ imports it, and _types() reads it
    from link.inject import WindowsInjector
    inj = WindowsInjector.__new__(WindowsInjector)
    inj.c = ctypes
    inj._mods, inj._swallowed = {}, set()   # the keys held, as __init__ starts them

    def map_virtual_key(vk, how):
        return scan

    def keybd_event(vk, sc, fl, x):
        sent.append(("keybd_event", vk, sc, fl))

    # _types() sets argtypes on these, so they have to be there first - and
    # SendInput is never reached: _send is answered below.
    inj.u = types.SimpleNamespace(
        MapVirtualKeyW=map_virtual_key, keybd_event=keybd_event,
        SendInput=lambda *a: 1, GetCursorInfo=lambda *a: 0)
    inj._types()

    def send(one):
        ki = one.u.ki
        sent.append((int(ki.wVk), int(ki.wScan), int(ki.dwFlags)))
        return True
    inj._send = send
    return inj


def test_windows_treats_a_repeat_as_another_keydown():
    """Windows does not auto-repeat injected keys itself, so a repeat has to be
    another keydown - and any truthy value already is one."""
    from link.inject import WindowsInjector
    sent = []
    inj = windows_injector_on_paper(sent)
    inj.key(KEY_G, REPEAT)
    inj.key(KEY_G, True)
    inj.key(KEY_G, False)
    assert sent[0][2] == 0 and sent[1][2] == 0, "repeat and press are both keydowns"
    assert sent[2][2] == WindowsInjector.KEYEVENTF_KEYUP


def test_windows_keys_carry_a_scan_code_not_zero():
    """The fix for Avro Keyboard: a program that reads the scan code to know
    which physical key was struck learns nothing from zero. Proved against
    real hooks in test_inject_win.py; here it is the plain shape of what is
    sent, on any machine."""
    sent = []
    inj = windows_injector_on_paper(sent, scan=88)        # F12's
    inj.key(KEY_G, True)
    assert sent == [(ord("G"), 88, 0)]


def test_a_key_falls_back_to_the_old_way_if_sendinput_will_not_have_it():
    """Whatever goes wrong, a key the person pressed must still land."""
    sent = []
    inj = windows_injector_on_paper(sent)
    inj._send = lambda one: False
    inj.key(KEY_G, True)
    assert sent == [("keybd_event", ord("G"), 30, 0)]



# ------------------------------------------------------------ media keys
def test_media_keys_travel_both_ways():
    """Volume, mute and playback keys map to Windows' and back; brightness has
    no Windows key at all - it is set instead (see the next test)."""
    from link import keymap
    for vk, code in ((0xAD, 113), (0xAE, 114), (0xAF, 115), (0xB0, 163),
                     (0xB1, 165), (0xB2, 166), (0xB3, 164)):
        assert keymap.vk_to_evdev(vk) == code and keymap.evdev_to_vk(code) == vk
    assert keymap.evdev_to_vk(224) is None and keymap.evdev_to_vk(225) is None
    assert set(keymap.BRIGHTNESS) == {224, 225}


def test_linux_can_play_media_keys():
    """Its virtual device must declare them, or uinput drops them."""
    from link import keymap
    assert {113, 114, 115, 163, 164, 165, 166, 224, 225} <= set(keymap.E.values())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_windows_plays_media_keys_as_extended_keys_and_sets_brightness():
    import threading
    from link.inject import WindowsInjector
    sent, steps = [], []
    inj = windows_injector_on_paper(sent, scan=0)
    inj._b_lock = threading.Lock()
    inj._b_pending, inj._b_busy = 0, False
    inj._brightness = lambda step: steps.append(step)
    inj.key(115, 1)                                   # volume up
    inj.key(115, 0)
    ext = WindowsInjector.KEYEVENTF_EXTENDED
    assert sent == [(0xAF, 0, ext),
                    (0xAF, 0, ext | WindowsInjector.KEYEVENTF_KEYUP)]
    inj.key(225, 1)
    inj.key(225, 2)                                   # held: a repeat
    inj.key(225, 0)                                   # its release does nothing
    inj.key(224, 1)
    assert steps == [10, 10, -10]


def test_brightness_stays_within_its_range():
    from link.inject import brightness_script
    s = brightness_script(-10)
    assert "[Math]::Max(0, [Math]::Min(100" in s and "+ (-10)" in s
    assert "WmiSetBrightness" in s


@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_brightness_presses_that_arrive_together_are_added_up(monkeypatch):
    import threading
    from link import inject
    ran = []
    running, gate = threading.Event(), threading.Event()

    def run(cmd, **kw):
        running.set()
        gate.wait(10)
        ran.append(cmd[-1])
    monkeypatch.setattr(inject.subprocess, "run", run)
    inj = inject.WindowsInjector.__new__(inject.WindowsInjector)
    inj._b_lock = threading.Lock()
    inj._b_pending, inj._b_busy = 0, False
    inj._brightness(10)                               # starts the worker
    # Until PowerShell runs - not 50 ms, which stood for it: on a busy machine
    # the worker can start later, and all three presses would go as one.
    assert running.wait(10), "the worker never ran PowerShell"
    inj._brightness(10)                               # while PowerShell runs
    inj._brightness(10)
    gate.set()
    import time
    end = time.monotonic() + 10                       # by the clock
    while inj._b_busy and time.monotonic() < end:
        time.sleep(0.02)
    assert len(ran) == 2 and "+ (10)" in ran[0] and "+ (20)" in ran[1]



def test_linux_can_press_power_sleep_and_wake_here():
    """They stay on this computer while its keyboard is held for another
    (NodeCore.local_key), so its virtual device must declare them."""
    from link import keymap
    assert {116, 142, 143} <= keymap.SYSTEM
    assert keymap.SYSTEM <= set(keymap.linux_keys())


# ============================================== the number pad (2026-12-23)
# Reported: the laptop's number pad typed nothing on the AIO. Its keys were
# in no table, so they were dropped - both ways, in every version. What a
# number-pad key does depends on Num Lock; the maintainer's choice: the Num
# Lock of the keyboard it is typed on decides, on whichever computer the
# pointer is, and neither computer's Num Lock is changed for it.
NUMPAD_VKS = {0x60: 82, 0x61: 79, 0x62: 80, 0x63: 81, 0x64: 75, 0x65: 76,
              0x66: 77, 0x67: 71, 0x68: 72, 0x69: 73, 0x6A: 55, 0x6B: 78,
              0x6D: 74, 0x6E: 83, 0x6F: 98}


def test_the_number_pad_travels_both_ways():
    from link import keymap
    for vk, code in NUMPAD_VKS.items():
        assert keymap.vk_to_evdev(vk) == code, hex(vk)
        assert keymap.evdev_to_vk(code) == vk, code


def test_the_number_pads_enter_is_told_apart_by_its_extended_flag():
    """Windows gives both Enters one virtual key; only the flag says which."""
    from link import keymap
    assert keymap.vk_to_evdev(0x0D) == 28
    assert keymap.vk_to_evdev(0x0D, extended=True) == 96
    assert keymap.evdev_to_vk(96) == 0x0D and 96 in keymap.EXTENDED_CODES


def test_the_rest_of_a_full_keyboard_travels_too():
    from link import keymap
    for vk, code in ((0x2C, 99), (0x13, 119), (0x5D, 127), (0xE2, 86),
                     (0x7C, 183), (0x87, 194)):
        assert keymap.vk_to_evdev(vk) == code and keymap.evdev_to_vk(code) == vk, hex(vk)


def test_linux_can_play_every_key_it_may_be_sent():
    from link import keymap
    assert set(NUMPAD_VKS.values()) | {96, 99, 119, 127, 86, 183, 194} \
        <= set(keymap.linux_keys())


def test_what_a_number_pad_key_means_with_num_lock_off():
    from link import keymap
    E = keymap.E
    assert keymap.NUMPAD_OFF == {
        E["KP7"]: E["HOME"], E["KP8"]: E["UP"], E["KP9"]: E["PAGEUP"],
        E["KP4"]: E["LEFT"], E["KP5"]: None, E["KP6"]: E["RIGHT"],
        E["KP1"]: E["END"], E["KP2"]: E["DOWN"], E["KP3"]: E["PAGEDOWN"],
        E["KP0"]: E["INSERT"], E["KPDOT"]: E["DELETE"]}
    assert keymap.NUMPAD_DIGITS == {
        E["KP0"]: E["0"], E["KP1"]: E["1"], E["KP2"]: E["2"], E["KP3"]: E["3"],
        E["KP4"]: E["4"], E["KP5"]: E["5"], E["KP6"]: E["6"], E["KP7"]: E["7"],
        E["KP8"]: E["8"], E["KP9"]: E["9"], E["KPDOT"]: E["DOT"]}


def test_num_lock_is_this_keyboards_own():
    from link import keymap
    assert keymap.E["NUMLOCK"] in keymap.LOCAL and keymap.SYSTEM <= keymap.LOCAL


def test_num_lock_is_read_from_the_keyboards_lights(tmp_path, monkeypatch):
    """Linux shows each keyboard's Num Lock light as
    /sys/class/leds/input<N>::numlock/brightness. (Stood in for by files
    here: Windows allows no ':' in a name.)"""
    import os
    from link import keymap
    asked = []
    monkeypatch.setattr(keymap.glob, "glob", lambda pattern: asked.append(pattern) or [])
    keymap._numlock_lights()
    assert asked == [os.path.join("/sys/class/leds", "*::numlock", "brightness")]
    lights = []
    monkeypatch.setattr(keymap, "_numlock_lights", lambda: list(lights))
    assert keymap.numlock_now() is None, "no keyboard light: cannot tell"
    off, on, broken = tmp_path / "input3", tmp_path / "input9", tmp_path / "gone"
    off.write_text("0\n")
    on.write_text("1\n")
    lights[:] = [str(broken), str(off)]
    assert keymap.numlock_now() is False, "one that cannot be read is passed over"
    lights.append(str(on))
    assert keymap.numlock_now() is True, "the desktop lights every keyboard alike"


# --- played on Linux: the digit, whatever Num Lock is here
KP7, KEY_7, KPDOT, KEY_DOT, KPPLUS = 71, 8, 83, 52, 78


def numpad_injector(numlock):
    inj, ui = linux_injector()
    state = {"on": numlock}
    inj._numpad = __import__("link.keymap", fromlist=["NumpadDigits"]).NumpadDigits(
        lambda: state["on"])
    return inj, ui, state


def test_a_digit_from_the_number_pad_is_a_digit_here_with_num_lock_on():
    inj, ui, _ = numpad_injector(True)
    inj.key(KP7, 1)
    inj.key(KP7, 0)
    assert keys(ui) == [(KP7, 1), (KP7, 0)], "the number pad's own key"


@pytest.mark.parametrize("numlock", [False, None])
def test_with_num_lock_off_here_the_digit_comes_from_the_main_row(numlock):
    """Off - or not known - a number-pad 7 here would be Home."""
    inj, ui, _ = numpad_injector(numlock)
    inj.key(KP7, 1)
    inj.key(KPDOT, 1)
    inj.key(KPDOT, 0)
    inj.key(KP7, 0)
    assert keys(ui) == [(KEY_7, 1), (KEY_DOT, 1), (KEY_DOT, 0), (KEY_7, 0)]


def test_a_number_pad_key_is_let_go_as_it_was_pressed():
    """Num Lock pressed here while a digit is held: its release must still
    be the key that went down, or that key stays down."""
    inj, ui, state = numpad_injector(False)
    inj.key(KP7, 1)
    state["on"] = True
    inj.key(KP7, REPEAT)
    inj.key(KP7, 0)
    assert all(code == KEY_7 for code, _ in keys(ui)), keys(ui)
    assert keys(ui)[-1] == (KEY_7, 0)


def test_the_number_pads_other_keys_are_played_as_they_are():
    inj, ui, _ = numpad_injector(False)
    inj.key(KPPLUS, 1)
    inj.key(KPPLUS, 0)
    assert keys(ui) == [(KPPLUS, 1), (KPPLUS, 0)], "+ is + with Num Lock off too"


# --- played on Windows
@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_windows_plays_the_number_pad_and_its_enter():
    from link.inject import WindowsInjector
    sent = []
    inj = windows_injector_on_paper(sent, scan=0x47)
    inj.key(KP7, 1)
    inj.key(96, 1)                                    # the number pad's Enter
    ext = WindowsInjector.KEYEVENTF_EXTENDED
    assert sent[0] == (0x67, 0x47, 0), "VK_NUMPAD7: a digit, whatever Num Lock is"
    assert sent[1][0] == 0x0D and sent[1][2] & ext, "Enter, extended: the number pad's"



# ============================================ a mouse's side buttons (2026-12-23)
def test_linux_plays_back_and_forward_as_a_mouse_does():
    inj, ui = linux_injector()
    inj._btn = {"left": 272, "back": 275, "forward": 276}
    inj.button("back", True)
    inj.button("back", False)
    inj.button("forward", True)
    assert [w for w in ui.writes if w != ("syn",)] == [(EV_KEY, 275, 1), (EV_KEY, 275, 0),
                                                       (EV_KEY, 276, 1)]
    inj.button("sideways", True)                       # a newer computer's: dropped
    assert (EV_KEY, None, 1) not in ui.writes


def _fake_evdev(monkeypatch):
    """evdev without a kernel: what LinuxInjector asks uinput for, kept in
    the dict returned - its capabilities under "cap", its name under "name"."""
    made = {}

    class UInput:
        def __init__(self, cap, name):
            made["cap"], made["name"] = cap, name

    ecodes = types.SimpleNamespace(
        EV_KEY=EV_KEY, EV_REL=EV_REL, EV_ABS=EV_ABS, ABS_X=ABS_X, ABS_Y=ABS_Y,
        REL_X=REL_X, REL_Y=REL_Y, REL_WHEEL=REL_WHEEL, REL_HWHEEL=REL_HWHEEL,
        BTN_LEFT=BTN_LEFT, BTN_RIGHT=BTN_RIGHT, BTN_MIDDLE=BTN_MIDDLE,
        BTN_SIDE=BTN_SIDE, BTN_EXTRA=BTN_EXTRA, BTN_TOUCH=BTN_TOUCH,
        EV_LED=EV_LED, LED_NUML=LED_NUML, LED_CAPSL=LED_CAPSL)
    monkeypatch.setitem(sys.modules, "evdev", types.SimpleNamespace(
        UInput=UInput, ecodes=ecodes, AbsInfo=lambda *a: a))
    return made


def test_linuxs_own_device_declares_the_side_buttons(monkeypatch):
    """uinput drops a key or button its device did not declare."""
    made = _fake_evdev(monkeypatch)
    for screen in ((1920, 1080), None):
        inj = LinuxInjector(screen=screen)
        assert {275, 276} <= set(made["cap"][1]), screen
        assert inj._btn["back"] == 275 and inj._btn["forward"] == 276


@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_windows_plays_back_and_forward_as_x_buttons():
    from link.inject import WindowsInjector
    sent = []
    inj = windows_injector_on_paper([])
    inj.u.mouse_event = lambda *a: sent.append(a)
    inj.MARK = 7
    inj.button("back", True)
    inj.button("forward", False)
    inj.button("left", True)
    assert sent == [(WindowsInjector.XDOWN, 0, 0, 1, 7), (WindowsInjector.XUP, 0, 0, 2, 7),
                    (WindowsInjector.LDOWN, 0, 0, 0, 7)]


# ======================= what Linux makes of its own device (2026-12-25)
# Three readings of what a device declares, cut down to the codes here: the
# kernel's joystick driver (drivers/input/joydev.c: joydev_match, its
# blacklist and its exception for an absolute mouse), which gives a device a
# joystick node, /dev/input/jsN; udev's input_id (systemd,
# src/udev/udev-builtin-input_id.c), which names what it is - libinput, and
# so every Wayland desktop, goes by those names; and X.Org's old evdev driver
# (xf86-input-evdev, EvdevProbe), which looks for itself.
EV_SYN, EV_REL, EV_ABS, EV_MSC, EV_LED = 0, 2, 3, 4, 0x11
LED_NUML, LED_CAPSL = 0, 1
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_THROTTLE, ABS_WHEEL, ABS_PRESSURE = 0, 1, 2, 3, 6, 8, 0x18
REL_X, REL_Y, REL_HWHEEL, REL_WHEEL = 0, 1, 6, 8
BTN_MISC, BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_SIDE, BTN_EXTRA = (
    0x100, 0x110, 0x111, 0x112, 0x113, 0x114)
BTN_JOYSTICK, BTN_GAMEPAD, BTN_DIGI, BTN_TOOL_PEN = 0x120, 0x130, 0x140, 0x140
BTN_TOOL_FINGER, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2 = 0x145, 0x14a, 0x14b, 0x14c
BTN_DPAD_UP, BTN_DPAD_RIGHT, BTN_TRIGGER_HAPPY, BTN_TRIGGER_HAPPY40 = 0x220, 0x223, 0x2c0, 0x2e7


def _codes(cap, ev):
    return {c[0] if isinstance(c, tuple) else c for c in cap.get(ev, ())}


def _gets_a_joystick_node(cap):
    """joydev_match: any X, Z, wheel or throttle axis, or joystick buttons -
    unless the device has BTN_TOUCH or BTN_DIGI ("Avoid touchpads and
    touchscreens"), or is an absolute mouse and nothing more."""
    ev = {EV_SYN} | set(cap)                    # the kernel sets EV_SYN itself
    keys, axes = _codes(cap, EV_KEY), _codes(cap, EV_ABS)
    if not (axes & {ABS_X, ABS_Z, ABS_WHEEL, ABS_THROTTLE}
            or keys & {BTN_JOYSTICK, BTN_GAMEPAD, BTN_TRIGGER_HAPPY}):
        return False
    if keys & {BTN_TOUCH, BTN_DIGI}:
        return False
    just_a_mouse = (ev in ({EV_SYN, EV_KEY, EV_ABS}, {EV_SYN, EV_KEY, EV_ABS, EV_MSC},
                           {EV_SYN, EV_KEY, EV_ABS, EV_MSC, EV_REL})
                    and axes == {ABS_X, ABS_Y}
                    and keys == {BTN_LEFT, BTN_RIGHT, BTN_MIDDLE})
    return not just_a_mouse


def _what_udev_calls_it(cap):
    """input_id's ID_INPUT_* names for the device."""
    keys, axes, rel = _codes(cap, EV_KEY), _codes(cap, EV_ABS), _codes(cap, EV_REL)
    pen = BTN_STYLUS in keys or BTN_TOOL_PEN in keys
    finger = BTN_TOOL_FINGER in keys and BTN_TOOL_PEN not in keys
    mouse_button = any(BTN_LEFT <= k < BTN_JOYSTICK for k in keys)
    buttons = 0 if (BTN_JOYSTICK - 1) in keys else sum(
        1 for k in keys if BTN_JOYSTICK <= k < BTN_DIGI
        or BTN_TRIGGER_HAPPY <= k <= BTN_TRIGGER_HAPPY40 or BTN_DPAD_UP <= k <= BTN_DPAD_RIGHT)
    sticks = sum(1 for a in axes if ABS_RX <= a < ABS_PRESSURE)
    names = set()
    if {ABS_X, ABS_Y} <= axes:
        if pen:
            names.add("TABLET")
        elif finger:
            names.add("TOUCHPAD")
        elif mouse_button:
            names.add("MOUSE")                  # an absolute one: VMware's, ours
        elif BTN_TOUCH in keys:
            names.add("TOUCHSCREEN")
        elif buttons or sticks:
            names.add("JOYSTICK")
    elif buttons or sticks:
        names.add("JOYSTICK")
    if (not names & {"TABLET", "TOUCHPAD", "JOYSTICK"} and mouse_button
            and ({REL_X, REL_Y} <= rel or not {ABS_X, ABS_Y} <= axes)):
        names.add("MOUSE")
    if "JOYSTICK" in names:
        known = {29, 58, 69, 110, 113, 140, 144, 155, 164, 224}   # a keyboard's
        if len(keys & known) >= 4 or buttons + sticks < 2:
            names.discard("JOYSTICK")
    if any(k < BTN_MISC for k in keys):
        names.add("KEY")
    if set(range(1, 32)) <= keys:
        names.add("KEYBOARD")
    return names


def _what_x_evdev_takes_it_for(cap):
    """What X.Org's evdev driver takes a device with absolute X and Y for -
    and a touchpad's pointer it moves by distances ("Mode", relative by
    default for a touchpad); anything else, to the place the axes say."""
    keys, axes, rel = _codes(cap, EV_KEY), _codes(cap, EV_ABS), _codes(cap, EV_REL)
    if not {ABS_X, ABS_Y} <= axes:
        return None
    lmr = bool(keys & {BTN_LEFT, BTN_RIGHT, BTN_MIDDLE})
    if keys & {BTN_TOOL_PEN, BTN_STYLUS, BTN_STYLUS2}:
        return "tablet"
    if ABS_PRESSURE in axes or BTN_TOUCH in keys:
        return "touchpad" if lmr or BTN_TOOL_FINGER in keys else "touchscreen"
    if lmr and not {REL_X, REL_Y} <= rel:
        return "touchscreen"                    # "some use BTN_LEFT, not BTN_TOUCH"
    return None


def test_the_readings_of_a_device_are_linuxs():
    """The readings above, on devices whose names are known."""
    qemu_tablet = {EV_KEY: [BTN_LEFT, BTN_RIGHT, BTN_MIDDLE],
                   EV_ABS: [ABS_X, ABS_Y], EV_REL: [REL_WHEEL], EV_MSC: [4]}
    gamepad = {EV_KEY: list(range(BTN_GAMEPAD, BTN_GAMEPAD + 11)),
               EV_ABS: [ABS_X, ABS_Y, ABS_Z, ABS_RX, 4, 5]}
    touchscreen = {EV_KEY: [BTN_TOUCH], EV_ABS: [ABS_X, ABS_Y]}
    touchpad = {EV_KEY: [BTN_LEFT, BTN_TOOL_FINGER, BTN_TOUCH],
                EV_ABS: [ABS_X, ABS_Y, ABS_PRESSURE]}
    mouse = {EV_KEY: [BTN_LEFT, BTN_RIGHT, BTN_MIDDLE], EV_REL: [REL_X, REL_Y, REL_WHEEL]}
    keyboard = {EV_KEY: list(range(1, 128))}
    seen = {name: (_gets_a_joystick_node(cap), _what_udev_calls_it(cap),
                   _what_x_evdev_takes_it_for(cap))
            for name, cap in (("qemu tablet", qemu_tablet), ("gamepad", gamepad),
                              ("touchscreen", touchscreen), ("touchpad", touchpad),
                              ("mouse", mouse), ("keyboard", keyboard))}
    assert seen == {
        "qemu tablet": (False, {"MOUSE"}, "touchscreen"),
        "gamepad": (True, {"JOYSTICK"}, None),
        "touchscreen": (False, {"TOUCHSCREEN"}, "touchscreen"),
        "touchpad": (False, {"TOUCHPAD"}, "touchpad"),
        "mouse": (False, {"MOUSE"}, None),
        "keyboard": (False, {"KEY", "KEYBOARD"}, None),
    }


def test_linuxs_own_device_is_no_joystick(monkeypatch):
    """Absolute, it had a joystick node: the kernel's joystick driver takes
    any device with an X axis for one unless it is a plain absolute mouse -
    three buttons and nothing more - so to a program reading joysticks
    there it was /dev/input/js0, a second controller with its stick wherever
    the pointer was (seen on the AIO, 2026-12-25). Declaring BTN_TOUCH keeps
    the driver off it, and udev still calls it what it is: a mouse and a
    keyboard."""
    made = _fake_evdev(monkeypatch)
    for screen in ((1920, 1080), None):
        LinuxInjector(screen=screen)
        assert not _gets_a_joystick_node(made["cap"]), screen
        assert _what_udev_calls_it(made["cap"]) == {"MOUSE", "KEY", "KEYBOARD"}, screen


def test_x_orgs_evdev_driver_would_take_it_for_a_touchpad(monkeypatch):
    """Where X.Org drives pointers with its old evdev driver, BTN_TOUCH and
    mouse buttons make a touchpad, whose pointer it moves by distances: an
    axis step, 1/34 of a pixel on a 1920-pixel desktop, would move it a
    pixel or more. The package tells that driver "Mode" "Absolute" for this
    device alone (test_build_deb)."""
    made = _fake_evdev(monkeypatch)
    LinuxInjector(screen=(1920, 1080))
    assert _what_x_evdev_takes_it_for(made["cap"]) == "touchpad"


# ------------------------------------------------- game mode's mouse (Linux)
def game_injector(made=None):
    """A LinuxInjector with an absolute main device and no game mouse yet;
    `made` collects each game mouse it makes."""
    import threading
    inj, ui = linux_injector()
    inj.e = types.SimpleNamespace(EV_KEY=EV_KEY, EV_REL=2, REL_X=0, REL_Y=1)
    inj._game_ui, inj._game_making = None, False
    inj._game_lock = threading.Lock()

    def new():
        d = FakeUInput()
        if made is not None:
            made.append(d)
        return d
    inj._new_game_device = new
    return inj, ui


def wait_made(inj):
    import time
    end = time.monotonic() + 3
    while time.monotonic() < end and (inj._game_making or inj._game_ui is None):
        time.sleep(0.01)


def test_game_modes_mouse_is_made_once_and_kept():
    """A game reads its mouse's own movement; the absolute device cannot
    give it, so a second, relative one is made - once - when game mode first
    comes on, and kept when it goes off."""
    made = []
    inj, ui = game_injector(made)
    inj.game(True)
    wait_made(inj)
    inj.game(False)
    inj.game(True)
    wait_made(inj)
    assert len(made) == 1 and inj._game_ui is made[0]


def test_a_games_movement_goes_to_the_game_mouse_not_the_main_one():
    inj, ui = game_injector()
    inj.game(True)
    wait_made(inj)
    inj.move_rel(5, -3)
    assert inj._game_ui.writes == [(2, 0, 5), (2, 1, -3), ("syn",)]
    assert ui.writes == []


def test_before_the_game_mouse_is_there_a_games_movement_is_dropped():
    """Placed instead, the pointer would turn the game's view."""
    inj, ui = game_injector()
    inj.move_rel(5, -3)
    assert ui.writes == []


def test_the_game_mouse_is_relative_only_and_named_apart():
    """Relative axes and no absolute ones: libinput takes a device with both
    for neither (inject.py). And a name X.Org's setting for the main device
    does not match, which would make this one absolute."""
    from link.inject import GAME_DEVICE_NAME, VIRTUAL_DEVICE_NAME, game_device_caps
    e = types.SimpleNamespace(EV_REL=2, EV_KEY=1, EV_ABS=3, REL_X=0, REL_Y=1,
                              BTN_LEFT=272, BTN_RIGHT=273, BTN_MIDDLE=274)
    caps = game_device_caps(e)
    assert caps[2] == [0, 1] and 3 not in caps
    assert 272 in caps[1]                  # a mouse to udev, so the desktop takes it
    assert VIRTUAL_DEVICE_NAME not in GAME_DEVICE_NAME


def test_without_game_mode_no_game_mouse_is_made():
    made = []
    inj, ui = game_injector(made)
    inj.game(False)
    inj.abs = False
    inj.game(True)                         # a relative main device needs none
    assert made == []


def test_closing_closes_the_game_mouse_too():
    inj, ui = game_injector()
    inj.game(True)
    wait_made(inj)
    closed = []
    inj.ui.close = lambda: closed.append("main")
    inj._game_ui.close = lambda: closed.append("game")
    inj.close()
    assert closed == ["main", "game"]
