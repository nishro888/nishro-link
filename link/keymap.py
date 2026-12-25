"""Windows VK  <->  Linux evdev KEY_ code mapping.

The wire protocol speaks evdev codes (see protocol.py). Windows capture turns
its VK codes into evdev codes before sending; Windows injection turns received
evdev codes back into VKs. The Linux side already speaks evdev.

Covers a full PC keyboard - number pad, Print Screen, Pause, the Menu key,
F13-F24 - and the media keys: volume, mute, play and pause, next, previous,
stop. Unmapped keys are dropped rather than mis-fired; extend the table as
needed. Brightness has an evdev code but no Windows key: WindowsInjector
sets the screen's brightness itself (inject.py).

The number pad goes as the keyboard it was typed on means it (the
maintainer's choice, 2026-12-23): with that keyboard's Num Lock on, a digit;
off, the key it stands for - Home, the arrows (NUMPAD_OFF). So on the wire a
number-pad digit always means the digit, and Num Lock itself stays with its
keyboard (LOCAL). Reported: the laptop's number pad typed nothing on the
AIO - its keys were in no table here, and were dropped both ways.
"""
from __future__ import annotations

import glob
import os
import sys

# --- evdev KEY_ codes we care about (from linux/input-event-codes.h) ---
E = {
    "ESC": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9,
    "9": 10, "0": 11, "MINUS": 12, "EQUAL": 13, "BACKSPACE": 14, "TAB": 15,
    "Q": 16, "W": 17, "E": 18, "R": 19, "T": 20, "Y": 21, "U": 22, "I": 23,
    "O": 24, "P": 25, "LEFTBRACE": 26, "RIGHTBRACE": 27, "ENTER": 28,
    "LEFTCTRL": 29, "A": 30, "S": 31, "D": 32, "F": 33, "G": 34, "H": 35,
    "J": 36, "K": 37, "L": 38, "SEMICOLON": 39, "APOSTROPHE": 40, "GRAVE": 41,
    "LEFTSHIFT": 42, "BACKSLASH": 43, "Z": 44, "X": 45, "C": 46, "V": 47,
    "B": 48, "N": 49, "M": 50, "COMMA": 51, "DOT": 52, "SLASH": 53,
    "RIGHTSHIFT": 54, "KPASTERISK": 55, "LEFTALT": 56, "SPACE": 57,
    "CAPSLOCK": 58, "F1": 59, "F2": 60, "F3": 61, "F4": 62, "F5": 63, "F6": 64,
    "F7": 65, "F8": 66, "F9": 67, "F10": 68, "NUMLOCK": 69, "SCROLLLOCK": 70,
    "F11": 87, "F12": 88, "RIGHTCTRL": 97, "RIGHTALT": 100, "HOME": 102,
    "UP": 103, "PAGEUP": 104, "LEFT": 105, "RIGHT": 106, "END": 107,
    "DOWN": 108, "PAGEDOWN": 109, "INSERT": 110, "DELETE": 111,
    "LEFTMETA": 125, "RIGHTMETA": 126,
    # media keys - on most keyboards a device of their own on Linux
    # ("... Consumer Control"); see capture_linux.MEDIA_KEYS
    "MUTE": 113, "VOLUMEDOWN": 114, "VOLUMEUP": 115, "NEXTSONG": 163,
    "PLAYPAUSE": 164, "PREVIOUSSONG": 165, "STOPCD": 166,
    "BRIGHTNESSDOWN": 224, "BRIGHTNESSUP": 225,
    # the number pad (KPASTERISK is above, among the main keys' numbers)
    "KP7": 71, "KP8": 72, "KP9": 73, "KPMINUS": 74, "KP4": 75, "KP5": 76,
    "KP6": 77, "KPPLUS": 78, "KP1": 79, "KP2": 80, "KP3": 81, "KP0": 82,
    "KPDOT": 83, "KPENTER": 96, "KPSLASH": 98,
    # the rest of a full keyboard
    "102ND": 86,          # the extra key of European keyboards, by the left Shift
    "SYSRQ": 99,          # Print Screen
    "PAUSE": 119,
    "COMPOSE": 127,       # the Menu key
}
for _i in range(13, 25):
    E[f"F{_i}"] = 170 + _i                  # F13 is 183, F24 is 194

# --- Windows virtual-key -> evdev name ---
_VK_NAME = {
    0x1B: "ESC", 0x08: "BACKSPACE", 0x09: "TAB", 0x0D: "ENTER", 0x20: "SPACE",
    0x14: "CAPSLOCK", 0x90: "NUMLOCK", 0x91: "SCROLLLOCK",
    # modifiers (LL hook reports L/R specific; keep generic fallbacks too)
    0xA0: "LEFTSHIFT", 0xA1: "RIGHTSHIFT", 0x10: "LEFTSHIFT",
    0xA2: "LEFTCTRL", 0xA3: "RIGHTCTRL", 0x11: "LEFTCTRL",
    0xA4: "LEFTALT", 0xA5: "RIGHTALT", 0x12: "LEFTALT",
    0x5B: "LEFTMETA", 0x5C: "RIGHTMETA",
    # navigation
    0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN",
    0x24: "HOME", 0x23: "END", 0x21: "PAGEUP", 0x22: "PAGEDOWN",
    0x2D: "INSERT", 0x2E: "DELETE",
    # OEM punctuation (US layout)
    0xBD: "MINUS", 0xBB: "EQUAL", 0xDB: "LEFTBRACE", 0xDD: "RIGHTBRACE",
    0xBA: "SEMICOLON", 0xDE: "APOSTROPHE", 0xC0: "GRAVE", 0xDC: "BACKSLASH",
    0xBC: "COMMA", 0xBE: "DOT", 0xBF: "SLASH",
    # media keys
    0xAD: "MUTE", 0xAE: "VOLUMEDOWN", 0xAF: "VOLUMEUP", 0xB0: "NEXTSONG",
    0xB1: "PREVIOUSSONG", 0xB2: "STOPCD", 0xB3: "PLAYPAUSE",
    # the number pad as Windows reports it with Num Lock on - with it off,
    # Windows reports what the key then is (Home, the arrows) by itself.
    # Its Enter is the main Enter's virtual key, extended: vk_to_evdev.
    0x6A: "KPASTERISK", 0x6B: "KPPLUS", 0x6D: "KPMINUS", 0x6E: "KPDOT",
    0x6F: "KPSLASH",
    # the rest of a full keyboard
    0x2C: "SYSRQ", 0x13: "PAUSE", 0x5D: "COMPOSE", 0xE2: "102ND",
}
for _d in range(10):
    _VK_NAME[0x60 + _d] = f"KP{_d}"         # VK_NUMPAD0-9
# Media keys are "extended" keys: injected without the flag, some programs
# take them for something else.
MEDIA_VKS = frozenset({0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3})
BRIGHTNESS = {E["BRIGHTNESSDOWN"]: -10, E["BRIGHTNESSUP"]: +10}   # percent a press
# Power, sleep and wake are about the computer the keyboard is on: they never
# go to another one (NodeCore.local_key), so they need no Windows key.
SYSTEM = frozenset({116, 142, 143})     # KEY_POWER, KEY_SLEEP, KEY_WAKEUP
# ...and so is Num Lock, now that a number-pad key is sent as its keyboard's
# Num Lock means it: pressed with the pointer elsewhere, it used to change
# the other computer's Num Lock, and the number pad in the person's hand did
# not change at all.
LOCAL = SYSTEM | {E["NUMLOCK"]}

# What a number-pad key is with Num Lock off: the key it stands for (5 is
# nothing to send). The sender decides it, from its own Num Lock.
NUMPAD_OFF = {
    E["KP7"]: E["HOME"], E["KP8"]: E["UP"], E["KP9"]: E["PAGEUP"],
    E["KP4"]: E["LEFT"], E["KP5"]: None, E["KP6"]: E["RIGHT"],
    E["KP1"]: E["END"], E["KP2"]: E["DOWN"], E["KP3"]: E["PAGEDOWN"],
    E["KP0"]: E["INSERT"], E["KPDOT"]: E["DELETE"],
}
# And a number-pad digit from the main rows, for a computer whose own Num
# Lock is off (NumpadDigits): there the number pad's would move the cursor.
NUMPAD_DIGITS = {E[f"KP{_d}"]: E[str(_d)] for _d in range(10)}
NUMPAD_DIGITS[E["KPDOT"]] = E["DOT"]

# Keys whose virtual key Windows shares with another, told apart by the
# extended flag alone: the number pad's Enter is VK_RETURN, extended.
EXTENDED_CODES = frozenset({E["KPENTER"]})

# Where Linux shows the keyboards' lights: input<N>::numlock and its kin.
LEDS = "/sys/class/leds"
VK_CAPITAL = 0x14               # Windows' Caps Lock


def numlock_now():
    """Is Num Lock on here - True, False, or None for cannot tell? Read from
    the keyboards' lights, which the desktop keeps alike on every keyboard -
    Nishro Link's own virtual one too, which has lights for this
    (LinuxInjector), so a computer with no keyboard plugged in can tell as
    well. Windows has none of these files. Cheap, and asked only at a
    number-pad key's press."""
    return _lit(_numlock_lights())


def capslock_now():
    """Is Caps Lock on here - True, False, or None for cannot tell? On
    Windows, Windows' own word (GetKeyState), counted on to be the same for
    every program in a session (checked by hand: RELEASING.md) - read in the
    person's, by the desk agent, since the service's own session is not
    where anyone types. On Linux, the keyboards' own lights
    (input*::capslock), which the desktop sets; a light named otherwise is
    not one of them, and can follow the text console instead. Nishro Link's
    own device reads its own light first (LinuxInjector._caps_light). Asked
    a few times a second (NodeCore.local_caps)."""
    if sys.platform == "win32":
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetKeyState(VK_CAPITAL) & 1)
        except Exception:
            return None
    return _lit(_capslock_lights())


def _lit(paths):
    """True if any of these lights is lit, False if none is but one could be
    read, None if none could be."""
    seen = None
    for path in paths:
        try:
            with open(path, encoding="ascii") as f:
                lit = int(f.read().strip() or 0) > 0
        except (OSError, ValueError):
            continue
        if lit:
            return True
        seen = False
    return seen


def _numlock_lights() -> list:
    return glob.glob(os.path.join(LEDS, "*::numlock", "brightness"))


def _capslock_lights() -> list:
    return glob.glob(os.path.join(LEDS, "input*::capslock", "brightness"))


class NumpadDigits:
    """Plays a number-pad digit as a digit where Num Lock may be off: on, the
    number pad's own key; off or not known, the same digit from the main
    rows - the number pad's would be Home, or an arrow. Decided at the
    press, so its repeats and its release are the key that went down, even
    if Num Lock changes while it is held. Every other key passes as it is."""

    def __init__(self, numlock=None):
        self._numlock = numlock or (lambda: numlock_now())
        self._held = {}

    def __call__(self, code: int, value: int) -> int:
        if code not in NUMPAD_DIGITS:
            return code
        if value == 1:
            played = code if self._numlock() is True else NUMPAD_DIGITS[code]
            self._held[code] = played
            return played
        played = self._held.get(code, code)
        if value == 0:
            self._held.pop(code, None)
        return played

# --- what Windows keeps for itself ---
# A few combinations Windows takes before any program sees them, and will not
# take from a program at all: played, they do nothing - on purpose, so that
# no program can lock the screen by "typing" Win+L. From another computer's
# keyboard each is done the way Windows offers instead
# (WindowsInjector.reserved). Every other combination - Win, Ctrl, Shift and
# Alt with any key - is played as pressed. A combination is the kinds of
# modifier held, and the key struck.
MOD_KIND = {29: "ctrl", 97: "ctrl", 42: "shift", 54: "shift", 56: "alt", 100: "alt",
            125: "win", 126: "win"}
WINDOWS_RESERVED = {
    (frozenset({"win"}), E["L"]): "lock",
}
# letters A-Z  (VK 0x41-0x5A) and digits 0-9 (VK 0x30-0x39)
for _c in range(0x41, 0x5B):
    _VK_NAME[_c] = chr(_c)
for _d in range(0x30, 0x3A):
    _VK_NAME[_d] = chr(_d)
# function keys F1-F24 (VK 0x70-0x87)
for _i in range(24):
    _VK_NAME[0x70 + _i] = f"F{_i + 1}"

VK_TO_EVDEV = {vk: E[name] for vk, name in _VK_NAME.items() if name in E}
EVDEV_TO_VK = {}
for _vk, _code in VK_TO_EVDEV.items():
    EVDEV_TO_VK.setdefault(_code, _vk)   # first VK wins (L variants precede generic)
EVDEV_TO_VK[E["KPENTER"]] = 0x0D         # VK_RETURN, played extended (EXTENDED_CODES)


def vk_to_evdev(vk: int, extended: bool = False):
    """The evdev code for a Windows key. `extended` is the hook's flag, which
    alone tells the number pad's Enter from the main one."""
    if vk == 0x0D and extended:
        return E["KPENTER"]
    return VK_TO_EVDEV.get(vk)


def evdev_to_vk(code: int):
    return EVDEV_TO_VK.get(code)


def linux_keys() -> list:
    """Every key the Linux virtual device must declare - uinput drops the rest."""
    return sorted(set(E.values()) | SYSTEM)


# --- the keys Windows calls "extended" ---
# A real keyboard sends these with an E0 prefix, which is the ONLY thing that
# tells the arrows apart from the number pad (Left Arrow and numpad 4 share
# scan code 75) and the right Ctrl from the left. MapVirtualKey(VSC_EX) marks
# the right-hand modifiers, the Windows keys and the media keys for us, but
# NOT the navigation keys - measured on Windows 10 - so those are listed.
# It matters because inject.py now sends real scan codes: with scan code
# zero, as before, a program had only the virtual key to go on and the
# distinction never arose.
_EXTENDED_NAMES = ("LEFT", "RIGHT", "UP", "DOWN", "HOME", "END", "PAGEUP",
                   "PAGEDOWN", "INSERT", "DELETE", "NUMLOCK")
WINDOWS_EXTENDED = frozenset(
    vk for vk, name in _VK_NAME.items() if name in _EXTENDED_NAMES)


# --- Tk keysym -> evdev name ---
# What a frame showing a moved window gets from its own system (Tk reports a
# keysym per key) turned into the evdev codes Nishro Link speaks everywhere.
# Letters and digits are worked out rather than listed; this is the rest.
_TK_NAME = {
    "Escape": "ESC", "BackSpace": "BACKSPACE", "Tab": "TAB", "Return": "ENTER",
    "KP_Enter": "KPENTER", "space": "SPACE", "minus": "MINUS", "equal": "EQUAL",
    "bracketleft": "LEFTBRACE", "bracketright": "RIGHTBRACE",
    "semicolon": "SEMICOLON", "apostrophe": "APOSTROPHE", "grave": "GRAVE",
    "backslash": "BACKSLASH", "comma": "COMMA", "period": "DOT",
    "slash": "SLASH", "Caps_Lock": "CAPSLOCK", "Num_Lock": "NUMLOCK",
    "Scroll_Lock": "SCROLLLOCK", "Shift_L": "LEFTSHIFT", "Shift_R": "RIGHTSHIFT",
    "Control_L": "LEFTCTRL", "Control_R": "RIGHTCTRL", "Alt_L": "LEFTALT",
    "Alt_R": "RIGHTALT", "Super_L": "LEFTMETA", "Super_R": "RIGHTMETA",
    "Win_L": "LEFTMETA", "Win_R": "RIGHTMETA", "Meta_L": "LEFTMETA",
    "Meta_R": "RIGHTMETA", "Home": "HOME", "End": "END", "Prior": "PAGEUP",
    "Next": "PAGEDOWN", "Up": "UP", "Down": "DOWN", "Left": "LEFT",
    "Right": "RIGHT", "Insert": "INSERT", "Delete": "DELETE",
    # The shifted punctuation Tk names differently, but it is the same key:
    # the far side is sent the key, and holds Shift itself.
    "exclam": "1", "at": "2", "numbersign": "3", "dollar": "4", "percent": "5",
    "asciicircum": "6", "ampersand": "7", "asterisk": "8", "parenleft": "9",
    "parenright": "0", "underscore": "MINUS", "plus": "EQUAL",
    "braceleft": "LEFTBRACE", "braceright": "RIGHTBRACE", "colon": "SEMICOLON",
    "quotedbl": "APOSTROPHE", "asciitilde": "GRAVE", "bar": "BACKSLASH",
    "less": "COMMA", "greater": "DOT", "question": "SLASH",
    # The number pad, as Num Lock where the frame is has made it: KP_7 with it
    # on, KP_Home with it off - each sent as what it is (see the top).
    "KP_Decimal": "KPDOT", "KP_Add": "KPPLUS", "KP_Subtract": "KPMINUS",
    "KP_Multiply": "KPASTERISK", "KP_Divide": "KPSLASH",
    "KP_Home": "HOME", "KP_Up": "UP", "KP_Prior": "PAGEUP", "KP_Left": "LEFT",
    "KP_Right": "RIGHT", "KP_End": "END", "KP_Down": "DOWN", "KP_Next": "PAGEDOWN",
    "KP_Insert": "INSERT", "KP_Delete": "DELETE",
    "Print": "SYSRQ", "Pause": "PAUSE", "Menu": "COMPOSE", "App": "COMPOSE",
}
for _i in range(1, 25):
    _TK_NAME[f"F{_i}"] = f"F{_i}"
for _d in range(10):
    _TK_NAME[f"KP_{_d}"] = f"KP{_d}"

TK_TO_EVDEV = {}
for _sym, _name in _TK_NAME.items():
    if _name in E:
        TK_TO_EVDEV[_sym] = E[_name]
for _ch in "abcdefghijklmnopqrstuvwxyz":
    TK_TO_EVDEV[_ch] = E[_ch.upper()]
    TK_TO_EVDEV[_ch.upper()] = E[_ch.upper()]
for _ch in "0123456789":
    TK_TO_EVDEV[_ch] = E[_ch]


def tk_to_evdev(keysym: str):
    """The evdev code for a Tk keysym, or None for a key we do not carry."""
    return TK_TO_EVDEV.get(keysym)
