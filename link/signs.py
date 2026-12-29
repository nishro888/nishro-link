"""The sign by the pointer: copied, cut, pasted - and where the keyboard went.

Asked for (2026-12-23): "on copy/cut/paste, mouse arrow's tail should have a
signal or something optimal animation as a sign of successfull copy/cut/paste,
optimally, to any device that has nishro link installed".

What it says, how it comes and goes, and which keys ask for it - shared by
its two drawings: Windows' (sign_win, drawn by the desk agent) and Linux's
(dragpic_gtk.Sign, drawn by the paste helper's GTK process). Node decides
when (Node._sign_asked): only for what really happened.

- Copied, Cut: a copy or cut shortcut reached this computer's programs and
  the clipboard changed after it. A shortcut alone proves nothing - Ctrl+C
  in a terminal stops a program, and Shift+Delete in a file manager deletes.
- Pasted from <computer>: a paste shortcut, with what this clipboard holds
  brought from that computer and nothing copied here since. A paste of
  something copied on this computer is this computer's own business. Files
  promised from over there (paste.py) are signed when they have arrived -
  or "Not pasted" when they cannot.
- Pasting from <computer>... 45%: on Linux, while Files waits for files
  pasted from over there - how far they have come, said again and again
  until they have. Files' own bar cannot move within one file: it reads a
  whole file in one call (docs/design-decisions.md, "Not each read held").
  The maintainer's choice (2026-12-29).
- Keyboard -> <computer>: the pointer has just come to this computer's
  screen from another's - across an edge, by this computer's own mouse, or
  brought home when a link dropped - so the typing goes here now
  (Node._keyboard_moved). The maintainer's choice (2026-12-29): by the
  pointer, every time, and a switch to turn it off.

Pure: no toolkit, so every system can import it and the tests can read it.
"""
from __future__ import annotations

IN_S, HOLD_S, OUT_S = 0.12, 0.95, 0.30      # comes in, stays, fades
OPACITY = 240                               # at its most, of 255
# Where it stands: at the tail of the arrow - below it and to its right - in
# units of 1/96 inch, scaled to the screen.
TAIL = (14, 20)
ICONS = ("copy", "cut", "paste", "warn", "game", "keyboard")   # game: game.sign


def copied(cut: bool = False) -> tuple:
    return ("Cut", "cut") if cut else ("Copied", "copy")


def pasted(who: str) -> tuple:
    return (f"Pasted from {who}"[:60], "paste")


NOT_PASTED = ("Not pasted", "warn")

# Pasting from: said first once a paste has waited PASTING_AFTER_S - a
# quicker one shows only its "Pasted from" - then every PASTING_S, less than
# HOLD_S, so it stays up, following the pointer, while the paste goes on.
PASTING_AFTER_S = 0.5
PASTING_S = 0.5


def pasting(who: str, done: float) -> tuple:
    """`done` (0 to 1) of what is pasted from `who` has come. Never 100%:
    that is "Pasted from". The name is cut, never the share."""
    share = min(99, max(0, int(done * 100)))
    return (f"Pasting from {who[:40]}\u2026 {share}%", "paste")


def keyboard(where: str) -> tuple:
    return (f"Keyboard \u2192 {where}"[:60], "keyboard")


def opacity(elapsed: float):
    """Its opacity `elapsed` seconds in (0 to OPACITY), or None once it has
    gone."""
    if elapsed < 0:
        return 0
    if elapsed < IN_S:
        return round(OPACITY * elapsed / IN_S)
    if elapsed < IN_S + HOLD_S:
        return OPACITY
    if elapsed < IN_S + HOLD_S + OUT_S:
        k = (elapsed - IN_S - HOLD_S) / OUT_S
        return round(OPACITY * (1 - k) ** 2)
    return None


# evdev codes - what every keyboard is known by here (keymap.py).
CTRL, SHIFT, OTHERS = frozenset({29, 97}), frozenset({42, 54}), frozenset({56, 100, 125, 126})
MODIFIERS = CTRL | SHIFT | OTHERS               # and Alt, AltGr and the Windows keys
KEY_X, KEY_C, KEY_V, KEY_INSERT, KEY_DELETE = 45, 46, 47, 110, 111
KEY_COPY, KEY_PASTE, KEY_CUT = 133, 135, 137    # the keys some keyboards have for them
# How long after a copy shortcut the clipboard may take to change, and how
# long before it a change may have been seen - the program can be quicker to
# copy than the key is to reach the service from the desk agent.
WAIT_S, EARLY_S = 1.5, 0.2
# Where looking at the clipboard runs a program (Linux), it is looked at
# this long after the shortcut, and again while nothing has changed yet. The
# first comes almost at once: a look there is two runs of xclip, 8 to 18 ms
# each (measured on the AIO, 2026-12-29), and at 0.25 s a copy made with the
# pointer then taken straight to another computer was seen too late - its
# sign is shown only where the pointer is (Node._sign_here).
LOOKS_S = (0.05, 0.25, 0.9)


class Shortcuts:
    """Which modifiers are held, and what a key pressed now means for the
    clipboard: "copy", "cut", "paste" or None. Told every key that reaches
    this computer's programs, whichever keyboard it was typed on: Ctrl held
    on one and C pressed on the other is a Ctrl+C to the programs here too.
    A repeat says nothing new; Alt, AltGr or a Windows key held makes it
    something else."""

    def __init__(self):
        self.held = set()

    def key(self, code: int, value: int):
        if value == 0:
            self.held.discard(code)
            return None
        if value != 1:
            return None
        if code in MODIFIERS:
            self.held.add(code)
            return None
        ctrl, shift = bool(self.held & CTRL), bool(self.held & SHIFT)
        if self.held & OTHERS:
            return None
        if code in (KEY_COPY, KEY_CUT, KEY_PASTE):
            return {KEY_COPY: "copy", KEY_CUT: "cut", KEY_PASTE: "paste"}[code]
        if ctrl:                                    # with Shift as well: terminals
            return {KEY_C: "copy", KEY_X: "cut", KEY_V: "paste",
                    KEY_INSERT: None if shift else "copy"}.get(code)
        if shift:
            return {KEY_INSERT: "paste", KEY_DELETE: "cut"}.get(code)
        return None

    def reset(self) -> None:
        self.held.clear()


def place(pointer, size, work, scale: float = 1.0) -> tuple:
    """Where its top-left corner goes: at the tail of the arrow, kept on the
    screen's work area - going to the left of the pointer, or above it, where
    there is no room."""
    px, py = pointer
    w, h = size
    left, top, right, bottom = work
    x, y = px + round(TAIL[0] * scale), py + round(TAIL[1] * scale)
    if x + w > right:
        x = px - w - round(4 * scale)
    if y + h > bottom:
        y = py - h - round(4 * scale)
    return max(left, min(x, right - w)), max(top, min(y, bottom - h))
