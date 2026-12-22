"""Windows VK  <->  Linux evdev KEY_ code mapping.

The wire protocol speaks evdev codes (see protocol.py). Windows capture turns
its VK codes into evdev codes before sending; Windows injection turns received
evdev codes back into VKs. The Linux side already speaks evdev.

Covers the standard PC keyboard, and the media keys: volume, mute, play and
pause, next, previous, stop. Unmapped keys are dropped rather than mis-fired;
extend the table as needed. Brightness has an evdev code but no Windows key:
WindowsInjector sets the screen's brightness itself (inject.py).
"""
from __future__ import annotations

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
}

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
}
# Media keys are "extended" keys: injected without the flag, some programs
# take them for something else.
MEDIA_VKS = frozenset({0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3})
BRIGHTNESS = {E["BRIGHTNESSDOWN"]: -10, E["BRIGHTNESSUP"]: +10}   # percent a press
# Power, sleep and wake are about the computer the keyboard is on: they never
# go to another one (NodeCore.local_key), so they need no Windows key.
SYSTEM = frozenset({116, 142, 143})     # KEY_POWER, KEY_SLEEP, KEY_WAKEUP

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
# function keys F1-F12 (VK 0x70-0x7B)
for _i in range(12):
    _VK_NAME[0x70 + _i] = f"F{_i + 1}"

VK_TO_EVDEV = {vk: E[name] for vk, name in _VK_NAME.items() if name in E}
EVDEV_TO_VK = {}
for _vk, _code in VK_TO_EVDEV.items():
    EVDEV_TO_VK.setdefault(_code, _vk)   # first VK wins (L variants precede generic)


def vk_to_evdev(vk: int):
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
    "KP_Enter": "ENTER", "space": "SPACE", "minus": "MINUS", "equal": "EQUAL",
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
}
for _i in range(1, 13):
    _TK_NAME[f"F{_i}"] = f"F{_i}"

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
