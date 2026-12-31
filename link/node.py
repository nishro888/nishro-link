"""One Nishro Link node: captures AND injects, and may hold the baton.

This replaces the old server.py/client.py split. Under the peer model there is
no server build and no client build - every machine runs this, and what differs
is configuration plus one token that moves. See DESIGN.md section 2.

NodeCore here is the pure state machine: local input and wire messages go in,
`Actions` come out, and nothing touches a socket or an OS. The I/O shell that
drives it lives in Node (sockets, threads, capture, injection). Keeping them
apart is what makes the interesting half - who is suppressed, what crosses which
edge, which messages are stale - provable in tests.

Coordinate note. Two different things move, and confusing them is how cursors
drift:

    the VIRTUAL cursor   what cursor.py tracks, spanning every screen
    the OS pointer       what the local windowing system draws

While we hold the baton and the virtual cursor is on one of our own screens we
do not suppress, so the OS pointer moves under its own acceleration curve and is
the truth: we slave the virtual cursor to it. The OS clamps that pointer at the
screen edge, so pushing further produces movement the OS throws away - and that
discarded part is exactly what carries the cursor onto the next screen.
"""
from __future__ import annotations

import contextlib
import os
import queue
import secrets
import socket
import sys
import threading
import time
from dataclasses import dataclass, field

from . import features, files, keymap, pairing, protocol, runtime, secure, signs, winmove
from .baton import Arbiter, BatonState, ClaimDetector, Grant, now_ms
from .clip import NO_ANSWER, ClipboardSync
from .motion import Cursor, exits, to_pixels
from .desk import Desk, beside, normal_parts
from .reconnect import Backoff, SessionStore
from .runtime import firewall_hint
from .shake import Shake

CLAIM_RETRY_MS = 400     # how long to wait before asking for control again
CLAIM_TRIES = 4          # then stop waiting: ~1.6s from first ask to self-rescue
PICTURE_FRAME_S = 1 / 60  # a drag's picture is told where the pointer is at most this often
PIN_MARGIN = 120          # px: the pointer held for a drop pad stays this far inside its screen
PAD_WAIT_S = 1.0          # a release owed to a drop pad waits this long for it to be up
GATE_MOST_S = 2.0         # a drag kept at the edge waits this long, at most, for its pad
GATE_BAND = 48            # px: moved this far from where it waited, a drag is staying here
DROP_WAIT_S = 5.0         # a drop is taken this long after the release that made it
KEY_ESC = 1               # evdev's number, as keymap counts keys on both systems
# What a copy, cut or paste shortcut puts on the clipboard's queue (_sign_key):
# never anything from a link, which only ever puts what starts with "clip".
SIGN_ASKS = ("_copy", "_cut", "_paste")

# "Leave this setting alone". Needed because None is a value reconfigure() has to
# be able to SET - unpairing is peer_addr = None - and a sentinel that collides
# with a real value silently drops the change.
KEEP = object()

# The fourth part of a ("move_abs", x, y, DRIVEN): a position from the
# computer driving this one, one of a stream. The same one again finds the
# pointer there, unless something has moved it since (Node._put_already).
DRIVEN = "driven"


@dataclass
class Actions:
    """What the shell should do about whatever just happened.

    `inject` entries are ("move_abs", x, y) | ("move_abs", x, y, DRIVEN)
    | ("button", name, down) | ("key", code, down) | ("wheel", dx, dy)
    | ("caps", on) - Caps Lock made `on` here (NodeCore.local_caps)
    | ("move_rel", dx, dy) - a game's movement, as a mouse's own (NodeCore._on_input)
    | ("game", on) - game mode on or off here: watch for a game holding the
      pointer, or stop (NodeCore.set_game).
    | ("game_watch", on) - the same for the injector alone, switching nothing:
      a hold here ended with the pointer gone, and is watched for afresh.
    """
    send: list = field(default_factory=list)
    inject: list = field(default_factory=list)
    gave_up: bool = False        # we stopped waiting for control and took it back
    placement_changed: bool = False   # the hub's arrangement changed; persist it
    # A move kept from leaving this machine (NodeCore.crossing_held): it
    # pushed against an edge with a doorway behind it.
    held_at_edge: bool = False
    # Buttons held here for another were let go of by us, not by the person
    # (a handover, a lost link): whatever they were dragging is abandoned.
    forced_release: bool = False

    def __bool__(self) -> bool:
        return bool(self.send or self.inject or self.placement_changed
                    or self.held_at_edge or self.forced_release)


class NodeCore:
    def __init__(self, node: str, layout: Desk, policy: dict = None,
                 is_hub: bool = False, screen: str = None, clock=None,
                 side: str = "left", placement=None):
        self.node = node
        self.layout = layout
        self.policy = dict(policy or {})
        self.is_hub = is_hub
        self.side = side              # where the peer sits; only the hub uses it
        # Boxes on a shared desk, if the layout came from the arrangement editor.
        # When set, this is the source of truth and the layout is derived from it.
        # `placement` is accepted and ignored: the desk carries every position
        # itself now, and self.placement is read from it.
        self._clock = clock or now_ms
        # An unanswered request for control of our own machine. See check_claim:
        # this is what stops a refused claim leaving someone with a computer
        # they cannot type on.
        self._claim_at = None
        self._claim_tries = 0
        # Shaking the mouse shows where the pointer is (shake.py). A setting.
        self.shake = Shake()
        self.find_on_shake = True
        # Peer NODES connected right now. The pointer may enter only their
        # machines and ours: an arrangement lists machines that are switched
        # off, and pushing into one of those flipped the cursor between the
        # two machines dozens of times a second - seen on the laptop, with
        # linking off - or, with linking on, froze this machine's pointer while
        # it steered a screen that was not there.
        self.online = set()
        self.devices = []             # the group as the hub last described it
        # The other machines' control rights: name -> {"may_drive",
        # "may_be_driven"}. One that may not be driven is a wall, like one that
        # is switched off - it refuses input anyway (P6), but the pointer should
        # not try to go where it cannot arrive.
        self.rights = {}
        # Computers files are not dragged from (features.py): the pointer
        # stays on one while the left button pressed on it is held.
        self.no_dragging = set()

        mine = layout.mine()
        if not mine:
            raise ValueError(f"node {node!r} owns no screen in this layout")
        start = screen or mine[0]
        s = layout.get(start)

        kw = {"clock": clock} if clock else {}
        self._clock_kw = kw
        self.cursor = Cursor(layout, start, s.w // 2, s.h // 2)
        self.baton = BatonState(node, **kw)
        self.claims = ClaimDetector(self.policy.get("claim", "motion"), **kw)
        self.arbiter = Arbiter(node, start, s.w // 2, s.h // 2, **kw) if is_hub else None

        # Where our own pointer sits when the cursor is elsewhere, so a claim can
        # bring it back to where we left off rather than to an arbitrary corner.
        self.home = (start, s.w // 2, s.h // 2)

        # What WE have injected and not yet released. P3 hangs off this: a key
        # latched on a uinput device outlives the process that set it.
        self._held_keys: set = set()
        self._home_keys: set = set()      # power/sleep/wake pressed here for us
        self._held_buttons: set = set()
        # Buttons of OURS pressed on another computer: name -> that computer.
        # Its release goes there too, wherever the pointer is by then.
        self._pressed_on: dict = {}
        # Keys of ours the same way (local_key): pressed for another computer
        # (code -> that computer), or here.
        self._keys_on: dict = {}
        self._keys_here: set = set()
        # Set by the shell (Node._drag_follows): the pointer may not leave
        # this machine for now - a drag of files from here waits at the edge
        # until its drop pad is up to catch it.
        self.crossing_held = False
        # Caps Lock, one for the group (local_caps): the group's as the hub
        # last said - on the hub, the group's own - and this computer's as
        # last read. None: not known yet.
        self.caps_group = None
        self.caps_here = None
        self._caps_n = 0                  # changes made here, numbered
        self._caps_waiting = None         # (n, on, when): ours, not yet answered
        self._caps_unsaid = False         # one made with nobody to tell
        # Game mode, one for the group (set_game): the group's as the hub
        # last said - on the hub, its own. Off whenever the program starts.
        self.game = False
        # A game holds the pointer on one of our screens now, as the injector
        # last said (local_held), and when the computer driving was last told.
        self.held_here = False
        self._held_told = None
        # Driving: computers whose game holds the pointer, owner -> when they
        # last said so. Movement for one of them goes as its mouse's own
        # counts, and the pointer stays there (_advance).
        self._held_there = {}

        if is_hub:                       # the hub starts out holding its own baton
            self.baton.apply(self.arbiter.grant)

    # ------------------------------------------------------------- queries
    @property
    def epoch(self) -> int:
        return self.baton.epoch

    def holds(self) -> bool:
        return self.baton.holds()

    def cursor_is_remote(self) -> bool:
        """Is the shared cursor somewhere other than one of OUR screens?"""
        return not self.layout.is_local(self.cursor.screen)

    def pointer_to_start(self, main=()):
        """The cursor put where GNOME starts its pointer in a new desktop -
        nine tenths of the way across and down the main display, out of the
        way of the login screen's list of people (Mutter's
        init_pointer_position; the same spot from GNOME 3.36 to 50, on X11
        and Wayland) - and that spot (x, y) to put the real pointer on. So at
        a login nothing visibly moves. None while the cursor is on another
        machine, which puts it in place as it comes back.

        `main` is the main display as a part of this screen (Desktop.primary);
        not given or not one of the displays, the first. Always one display,
        never the whole desktop: with displays of different sizes, a spot
        worked out from the whole can be on none of them, and the desktop
        would stop the pointer elsewhere."""
        if self.cursor_is_remote():
            return None
        screen = self.local_screen()
        shown = self.layout.get(screen).displays()
        want = tuple(main or ())
        d = next((r for r in shown if (r.x, r.y, r.w, r.h) == want), shown[0])
        x, y = d.x + d.w * 9 // 10, d.y + d.h * 9 // 10
        self.cursor.warp(screen, x, y)
        return x, y

    # ------------------------------------------------- learning the layout
    def adopt_layout(self, lay: Desk, keep_cursor: bool = False) -> None:
        """Replace the screen graph.

        In a handshake nothing has crossed yet, so the cursor starts fresh on our
        own screen. A change made mid-session is different: the cursor is in
        use, maybe on the other machine, and jumping it home because someone
        dragged a box in a window would be a surprise. With keep_cursor it stays
        where it is, as long as that screen still exists.
        """
        old = getattr(self, "cursor", None)
        self.layout = lay
        if keep_cursor and old is not None and old.screen in lay.names():
            self.cursor = Cursor(lay, old.screen, old.x, old.y)
            if self.home[0] not in lay.names() or not lay.is_local(self.home[0]):
                mine = lay.mine()[0]
                s = lay.get(mine)
                self.home = (mine, s.w // 2, s.h // 2)
            return
        start = lay.mine()[0]
        s = lay.get(start)
        self.cursor = Cursor(lay, start, s.w // 2, s.h // 2)
        self.home = (start, s.w // 2, s.h // 2)
        if self.arbiter:
            self.arbiter.move_cursor(start, s.w // 2, s.h // 2)

    @property
    def placement(self) -> list:
        """The arrangement as boxes - what the config saves and the window draws.
        Read from the desk, which carries every position itself."""
        return self.layout.boxes()

    def adopt_peer(self, name: str, w: int, h: int, parts=(),
                   keep_cursor: bool = False) -> bool:
        """Learn a machine's name and desktop from its handshake.

        Both are already on the wire in `hello`, so asking a person to type them
        is asking for a fact the machines have and a chance to get it wrong.
        Where it SITS is the arrangement's business, and kept: a machine already
        on the desk keeps its place (resize() moves neighbours so nothing ends
        up underneath it), the placeholder for "the other machine" takes its
        real name, and a machine the desk has never seen goes against the edge
        of everything, on `side`, until someone drags it. Returns True if
        anything changed.
        """
        desk = self.layout
        w, h = int(w), int(h)
        want = normal_parts(parts, w, h)
        if name not in desk.names():
            owned = [n for n in desk.names()
                     if desk.get(n).owner == name and not desk.is_local(n)]
            placeholder = [n for n in desk.names()
                           if n == "peer" and not desk.is_local(n)]
            if owned or placeholder:
                desk.rename((owned or placeholder)[0], name, owner=name)
            else:
                beside(desk, name, w, h, name, self.side, want)
                self.adopt_layout(desk, keep_cursor=True)
                return True
        m = desk.get(name)
        if (m.w, m.h, m.parts, m.owner) == (w, h, want, name):
            return False
        desk.resize(name, w, h, want)
        self.adopt_layout(desk, keep_cursor=keep_cursor)
        return True

    def set_hub(self, on: bool) -> None:
        """Become - or stop being - the machine that listens and arbitrates.

        Pairing has to be able to do this without a restart: the whole point of
        "show my details" versus "enter theirs" is that the choice is made in the
        UI, once, and then it works. The arbiter is the state that differs, so it
        is created or dropped here and the baton is reset either way - keeping a
        grant issued under the old arrangement would be worse than starting over.
        """
        on = bool(on)
        if on == self.is_hub:
            return
        self.is_hub = on
        start = self.cursor.screen
        if on:
            self.arbiter = Arbiter(self.node, start, self.cursor.x, self.cursor.y,
                                   **self._clock_kw)
            self.baton.apply(self.arbiter.grant)
        else:
            self.arbiter = None
            self.baton.lost()            # P2: nothing suppressed until told again

    def rename(self, new: str) -> None:
        """This machine is called `new` now - in the arrangement, the baton and
        the arbiter. Only with no links up: the caller reconnects, and every
        other machine learns the name in the handshake."""
        old = self.node
        if new == old:
            return
        for m in list(self.layout.machines()):
            if m.owner == old:
                self.layout.rename(m.name, new if m.name == old else m.name,
                                   owner=new)
        self.layout.node = new
        self.node = new
        hub = self.is_hub
        self.arbiter, self.is_hub = None, False
        self.baton = BatonState(new, **self._clock_kw)
        start = self.layout.mine()[0]
        s = self.layout.get(start)
        self.cursor = Cursor(self.layout, start, s.w // 2, s.h // 2)
        self.home = (start, s.w // 2, s.h // 2)
        if hub:
            self.set_hub(True)

    def rename_peer(self, old: str, new: str) -> Actions:
        """The hub: another machine is called `new` now. Only while it is not
        connected - the caller makes sure - so neither the cursor nor the baton
        can be on it."""
        a = Actions()
        if not self.arbiter or old == new or old not in self.layout.owners():
            return a
        if new in self.layout.names():
            self.layout.remove(new)        # a stale machine under that name
        for m in list(self.layout.machines()):
            if m.owner == old:
                self.layout.rename(m.name, new if m.name == old else m.name,
                                   owner=new)
        self.online.discard(old)
        if old in self.rights:
            self.rights[new] = self.rights.pop(old)
        if old in self.no_dragging:
            self.set_dragging(old, True)
            self.set_dragging(new, False)
        self.adopt_layout(self.layout, keep_cursor=True)
        a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))
        a.placement_changed = True
        return a

    def alone(self) -> None:
        """Only this machine left on the arrangement - after leaving a group or
        being removed from one. The cursor comes home if it was elsewhere."""
        for m in list(self.layout.machines()):
            if m.owner != self.node:
                self.layout.remove(m.name)
        self.online.clear()
        self.devices = []
        self.adopt_layout(self.layout, keep_cursor=True)

    def set_placement(self, boxes, keep_cursor: bool = True) -> None:
        """Replace the arrangement."""
        self.adopt_layout(self.check_arrangement(boxes), keep_cursor=keep_cursor)

    def check_arrangement(self, boxes):
        """The desk these boxes describe, or ValueError saying what is wrong."""
        from . import desk as _desk
        if not boxes or not isinstance(boxes, (list, tuple)):
            raise ValueError("no screens given")
        for b in boxes:
            if not isinstance(b, dict):
                raise ValueError("a screen is not described properly")
            need = ({"copy_of", "x", "y"} if "copy_of" in b
                    else {"name", "w", "h", "x", "y"})
            missing = need - set(b)
            if missing:
                raise ValueError(f"a screen is missing {sorted(missing)}")
        names = [b["name"] for b in boxes if "copy_of" not in b]
        if len(set(names)) != len(names):
            raise ValueError("two screens have the same name")
        try:
            lay = _desk.place(self.node, boxes)
        except (KeyError, TypeError) as e:
            raise ValueError(str(e)) from e
        lay.check()          # no screen of ours, an overlap, a border to two places
        return lay

    def arrange(self, boxes) -> Actions:
        """Rearrange the desk, from this machine's window.

        The hub keeps the one true layout. So on the hub this applies it and
        tells the peer at once; anywhere else it asks the hub, which applies it
        and sends it back. Both machines change together - the failure this
        replaces was an arrangement that reached one of them.
        """
        a = Actions()
        self.check_arrangement(boxes)             # refuse here, before anything
        if self.arbiter:
            self.set_placement(boxes)
            a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))
            a.placement_changed = True
        else:
            a.send.append(protocol.arrange(boxes))
        return a

    def local_screen(self) -> str:
        """Which of our screens the OS pointer is on.

        v1 assumes one screen per node. Supporting several needs the capture to
        report which monitor a position came from; the layout model already
        handles it, so only the capture side is missing.
        """
        return self.layout.mine()[0]

    def suppress_mouse(self) -> bool:
        return self.baton.suppress_mouse(self.cursor_is_remote())

    def suppress_keyboard(self) -> bool:
        return self.baton.suppress_keyboard(self.cursor_is_remote())

    def may_drive(self) -> bool:
        return bool(self.policy.get("may_drive", True))

    def may_be_driven(self) -> bool:
        return bool(self.policy.get("may_be_driven", True))

    # --------------------------------------------------------- local input
    def local_pointer(self, screen: str, x: int, y: int, dx: int, dy: int) -> Actions:
        """The OS pointer moved on one of our screens, and we are NOT suppressing.

        The OS pointer is authoritative here - it has already applied whatever
        acceleration curve the user configured, and fighting it would make the
        virtual cursor disagree with what they can see. So we slave to it, and
        cross edges only on the movement the OS discarded at the boundary.
        """
        a = Actions()
        if not self.holds():
            return self._maybe_claim(a, self.claims.motion(dx, dy), "motion")

        self.cursor.warp(screen, x, y)
        self.home = (screen, x, y)
        eat_x, eat_y = exits(self.layout.get(screen), x, y, dx, dy)
        if eat_x or eat_y:
            self._advance(a, eat_x, eat_y)
        self._shaken(a, dx, dy)
        return a

    def local_motion(self, dx: int, dy: int) -> Actions:
        """A raw delta while we ARE suppressing - the OS pointer is pinned, so
        these deltas are the only movement information that exists."""
        a = Actions()
        if not self.holds():
            return self._maybe_claim(a, self.claims.motion(dx, dy), "motion")
        self._advance(a, dx, dy)
        self._shaken(a, dx, dy)
        return a

    def _shaken(self, a: Actions, dx: int, dy: int) -> None:
        """Only movement of a machine that is driving counts: movement that
        merely asks for control has not taken the pointer anywhere yet, and
        the spotlight would go up where the pointer used to be."""
        if self.game:
            return     # in a game a mouse shakes all the time: that is playing
        if self.find_on_shake and self.shake.feed(dx, dy, self._clock()):
            self.find(a)

    def find(self, a: Actions = None) -> Actions:
        """Show where the pointer is: a spotlight round it, on the machine it
        is on - this one, or another, which is told to."""
        a = a if a is not None else Actions()
        screen = self.cursor.screen
        if self.layout.is_local(screen):
            a.inject.append(("spotlight", self.cursor.x, self.cursor.y))
        else:
            nx, ny = self.cursor.norm()
            msg = protocol.find(screen, nx, ny)
            msg["to"] = self.layout.get(screen).owner
            a.send.append(msg)
        return a

    def local_button(self, name: str, down: bool) -> Actions:
        """A button goes up where it went down. Pressed over there and let go
        of after the pointer left - for a drag of files from that computer,
        let go of on this one - the release still goes to the computer that
        has it held; otherwise it stays down there and the drag with it."""
        a = Actions()
        if not self.holds():
            return self._maybe_claim(a, self.claims.button(down), "click")
        went = self._pressed_on.pop(name, None)
        now = None
        if self.cursor_is_remote():
            msg = self._to_owner(protocol.button(name, down, epoch=self.epoch))
            now = msg["to"]
            a.send.append(msg)
            if down:
                self._pressed_on[name] = now
        if not down and went and went != now:
            a.send.append(dict(protocol.button(name, False, epoch=self.epoch), to=went))
        return a

    def pressed_here_for_another(self, name: str) -> bool:
        """Is `name` held down on this computer for the one driving it?"""
        return name in self._held_buttons

    def local_wheel(self, dx: int, dy: int) -> Actions:
        a = Actions()
        if self.holds() and self.cursor_is_remote():
            a.send.append(self._to_owner(protocol.wheel(dx, dy, epoch=self.epoch)))
        return a

    def local_key(self, code: int, down: bool) -> Actions:
        """Keyboard follows the CURSOR, not the baton - so this forwards whenever
        the cursor is elsewhere, whether or not we are the one driving.

        A key belongs to the computer it was pressed on until it is let go:
        its repeats and its release go there, wherever the cursor is by then
        (the maintainer's choice, 2026-11-21). Reported: Ctrl held while the
        pointer crossed stayed pressed - its release went to the other
        computer - and scrolling zoomed the page until Ctrl was pressed again.
        `down` is the key's value: 1 pressed, 2 repeating, 0 let go."""
        a = Actions()
        if code in keymap.LOCAL:
            # Power, sleep and wake are about THIS computer, and so is Num Lock
            # (keymap.LOCAL). While the cursor is away its keyboard is held for
            # the other one, so they are pressed here again - and a release
            # follows its press here even if the cursor came home in between,
            # or the key would stay down.
            if self.cursor_is_remote() or code in self._home_keys:
                a.inject.append(("key", code, down))
                (self._home_keys.add if down else self._home_keys.discard)(code)
            return a
        value = int(down)
        if value == 1:                       # a fresh press: where the key lives
            self._keys_on.pop(code, None)
            self._keys_here.discard(code)
            if self.cursor_is_remote():
                msg = self._to_owner(protocol.key(code, down, epoch=self.epoch))
                self._keys_on[code] = msg["to"]
                a.send.append(msg)
            else:
                self._keys_here.add(code)
            return a
        went, here = self._keys_on.get(code), code in self._keys_here
        if not value:
            self._keys_on.pop(code, None)
            self._keys_here.discard(code)
        if went:
            a.send.append(dict(protocol.key(code, down, epoch=self.epoch), to=went))
        elif not here and self.cursor_is_remote():
            # Its press was never seen - held before this started: as it comes.
            a.send.append(self._to_owner(protocol.key(code, down, epoch=self.epoch)))
        return a

    # ------------------------------------------------------------ Caps Lock
    # One for the whole group (the maintainer's choice, 2026-12-25: "caps lock
    # change should affect all connected device, and states should be same
    # everywhere"). The key itself still goes where the pointer is, so what is
    # typed just after it comes out right there. Each computer reads its own
    # Caps Lock (Node.on_caps); a change it did not make to match the group
    # becomes the group's - the hub's at once, a member's through the hub,
    # which decides in the order they reach it and tells everyone
    # (protocol.caps). Every other computer then makes its own the same
    # (Injector.caps, which reads it first and presses Caps Lock once if it
    # differs). Only changes are told, and a press made to match is no
    # change: nothing goes round for ever, not even where Caps Lock does
    # nothing.
    CAPS_ANSWER_MS = 3000       # a member's change unanswered this long: none is coming

    def local_caps(self, on) -> Actions:
        """This computer's Caps Lock, as just read - None for cannot tell."""
        a = Actions()
        if on is None:
            return a
        on = bool(on)
        was, self.caps_here = self.caps_here, on
        if was is None:
            # The first reading: nothing has changed. With no group's known
            # yet the hub's own is it - if it may drive the others; a
            # computer that has joined takes the group's.
            if self.caps_group is None:
                if self.is_hub and self.may_drive():
                    self._caps_decided(a, on, self.node, self._caps_next())
            elif on != self.caps_group:
                self._caps_follow(a, self.caps_group)
            return a
        if on == was or on == self._caps_expected():
            return a                     # no change, or a press made to match
        if not self.may_drive():
            return a                     # its own: it changes no other computer
        if self.is_hub:
            self._caps_decided(a, on, self.node, self._caps_next())
        elif self.online:                # a member, with the hub there to tell
            self._caps_tell(a, on)
        else:
            # Nobody to tell. When the hub is back this is the newest change,
            # and the group takes it rather than undoing it (_on_caps).
            self._caps_unsaid = True
        return a

    def caps_reported(self, by: str, on, n) -> Actions:
        """The hub: a member's Caps Lock changed there (protocol.caps_now).
        Each becomes the group's, in the order they arrive - but not one from
        a computer that may not drive the others: that one is answered with
        the group's as it is, and keeps its own."""
        a = Actions()
        if not self.is_hub:
            return a
        try:
            n = int(n)
        except (TypeError, ValueError):
            return a
        if not self.rights.get(by, {}).get("may_drive", True):
            if self.caps_group is not None:
                a.send.append(dict(protocol.caps(self.caps_group, by, n), to=by))
            return a
        self._caps_decided(a, bool(on), by, n)
        return a

    def _on_caps(self, a: Actions, msg: dict) -> None:
        """A member: the hub's word on the group's Caps Lock. While a change of
        ours is on its way, what was decided before it reached the hub is
        older than ours and is not followed; the hub's answer to ours makes
        ours the group's."""
        if self.is_hub:
            return
        on = bool(msg.get("on"))
        w = self._caps_waiting
        if w and self._clock() - w[2] < self.CAPS_ANSWER_MS:
            if msg.get("by") == self.node and msg.get("n") == w[0]:
                self._caps_waiting = None
                self.caps_group = on
            return
        self._caps_waiting = None
        self.caps_group = on
        if self._caps_unsaid:
            self._caps_unsaid = False
            if self.caps_here is not None and self.caps_here != on:
                self._caps_tell(a, self.caps_here)
                return
        self._caps_follow(a, on)

    def _caps_tell(self, a: Actions, on: bool) -> None:
        """A member: its own change, for the hub to make the group's."""
        n = self._caps_next()
        self._caps_waiting = (n, on, self._clock())
        self._caps_unsaid = False        # said now, and newer
        a.send.append(protocol.caps_now(on, n))

    def _caps_decided(self, a: Actions, on: bool, by: str, n: int) -> None:
        """The hub: the group's Caps Lock is `on`, as `by` made it - told to
        everyone, the one who made it too: that is its answer."""
        self.caps_group = on
        a.send.append(protocol.caps(on, by, n))
        if by != self.node:
            self._caps_follow(a, on)

    def _caps_follow(self, a: Actions, on: bool) -> None:
        """This computer's Caps Lock made `on`, where it may be driven from
        outside. Asked whenever the group's is told: the injector reads it
        first, and presses only where it differs (inject.CapsKeeper) - a
        reading here can be a moment old, and the injector's is not."""
        if self.may_be_driven():
            a.inject.append(("caps", on))

    def _caps_expected(self):
        """The group's Caps Lock as this computer expects it: its own change
        while that is on its way to the hub; the hub's last word otherwise."""
        w = self._caps_waiting
        if w and self._clock() - w[2] < self.CAPS_ANSWER_MS:
            return w[1]
        return self.caps_group

    def _caps_next(self) -> int:
        self._caps_n += 1
        return self._caps_n

    # ------------------------------------------------------------ game mode
    # Asked for (2026-12-29): "start raw mouse for games, also for browser
    # games, and need a game mode so mouse and keyboard inputs gets
    # prioritized properly" - switched by the person: in the window, the
    # tray menu, and a shortcut. One for the group, as Caps Lock is: the hub
    # decides, in the order the switches reach it, and tells everyone.
    HELD_SAY_MS = 1000      # a hold is said again this often while it lasts
    HELD_TTL_MS = 3000      # and forgotten by the driving computer after this
    # Set from the injector (Injector.GAME_BY_HAND): it cannot tell a game
    # holding the pointer - on Wayland only the desktop knows - so in game
    # mode this screen holds the pointer from when it comes until game mode
    # goes off. The maintainer's choice (2026-12-29): "only switchable mode".
    game_by_hand = False

    def set_game(self, on) -> Actions:
        """This computer's switch moved. The hub's is the group's at once; a
        member's is taken here too while the hub's answer comes, so with a
        hub too old to answer, this computer is in game mode all the same."""
        a = Actions()
        on = bool(on)
        if self.is_hub:
            self._game_decided(a, on, self.node)
        else:
            self._game_is(a, on)
            if self.online:
                a.send.append(protocol.game_now(on))
        return a

    def game_reported(self, by: str, on) -> Actions:
        """The hub: a member's switch moved there (protocol.game_now)."""
        a = Actions()
        if self.is_hub:
            self._game_decided(a, bool(on), by)
        return a

    def _on_game(self, a: Actions, msg: dict) -> None:
        if not self.is_hub:
            self._game_is(a, bool(msg.get("on")))

    def _game_decided(self, a: Actions, on: bool, by: str) -> None:
        a.send.append(protocol.game(on, by))
        self._game_is(a, on)

    def _game_is(self, a: Actions, on: bool) -> None:
        if on == self.game:
            return
        self.game = on
        # The injector watches for a game holding the pointer only now, and
        # says when one lets go even after this (local_held). A hold there
        # is not forgotten here at the switch: until that computer says where
        # the game left the pointer - at once, as its injector lets go - the
        # moves go on as the game's, or they would be positions from where
        # the hold began, and the pointer would go back there for a moment.
        # Never said, it is forgotten all the same (game_tick).
        a.inject.append(("game", on))
        self._by_hand(a)

    def _by_hand(self, a: Actions) -> None:
        """Held by hand (game_by_hand): in game mode, while the pointer is on
        our screen. Let go, the driving computer carries on from where the
        hold began - where a game left the pointer nobody can read."""
        if not self.game_by_hand:
            return
        on = self.game and self.layout.is_local(self.cursor.screen)
        if on == self.held_here:
            return
        self.held_here = on
        self._say_held(a)

    def local_held(self, on, x=None, y=None) -> Actions:
        """The injector here: a game holds the pointer on our screen now - or
        has let it go, and it is at x, y (pixels of our screen). The computer
        driving is told: it sends its mouse's own movement while a game holds
        the pointer, and picks the pointer up where the game left it."""
        a = Actions()
        on = bool(on) and self.game
        was, self.held_here = self.held_here, on
        screen = self.cursor.screen
        if not self.layout.is_local(screen):
            self.held_here = False
            return a
        if not on and x is not None and y is not None:
            self.cursor.warp(screen, int(x), int(y))
        if on == was:
            return a
        self._say_held(a)
        return a

    def _say_held(self, a: Actions) -> None:
        holder = self.baton.holder
        self._held_told = self._clock()
        if holder in (None, self.node):
            return               # our own mouse: the game has it already
        nx, ny = self.cursor.norm()
        a.send.append(dict(protocol.held(self.held_here, self.cursor.screen, nx, ny,
                                         epoch=self.epoch), to=holder))

    def _on_held(self, a: Actions, msg: dict) -> None:
        """Driving: a game on that computer holds the pointer, or let it go."""
        if protocol.is_stale(msg, self.epoch):
            return
        s = msg.get("s")
        if s not in self.layout.names():
            return
        owner = self.layout.get(s).owner
        if owner == self.node or not self.holds():
            return
        if msg.get("on"):
            if self.game and self.layout.get(self.cursor.screen).owner == owner:
                self._held_there[owner] = self._clock()
            return
        self._held_there.pop(owner, None)
        if self.cursor.screen == s:
            m = self.layout.get(s)
            x, y = to_pixels(msg.get("x", 0.5), msg.get("y", 0.5), m.w, m.h)
            self.cursor.warp(s, x, y)
            if self.arbiter:
                self.arbiter.move_cursor(s, x, y)

    def game_tick(self) -> Actions:
        """On the heartbeat: a hold said again while it lasts - to a new
        holder at once - and one not said for HELD_TTL_MS forgotten, so a
        computer that went quiet mid-game cannot keep the pointer for good."""
        a = Actions()
        now = self._clock()
        self._by_hand(a)
        if self.held_here:
            if not self.game:
                # Switched off mid-game: the injector lets go and says where
                # the game left the pointer (local_held), which the computer
                # driving carries on from. Not dropped before that - nothing
                # would be said, and the pointer would jump - only if it
                # never comes.
                if self._held_told is None or now - self._held_told > self.HELD_TTL_MS:
                    self.held_here = False
            elif not self.layout.is_local(self.cursor.screen):
                self.held_here = False
                a.inject.append(("game_watch", True))   # watched afresh, not switched
            elif self._held_told is None or now - self._held_told >= self.HELD_SAY_MS:
                self._say_held(a)
        for owner, at in list(self._held_there.items()):
            if now - at > self.HELD_TTL_MS:
                del self._held_there[owner]
        return a

    def game_held_there(self) -> bool:
        """Is a game holding the pointer where it is now (we drive it)?"""
        if not self._held_there or not self.cursor_is_remote():
            return False
        return self.layout.get(self.cursor.screen).owner in self._held_there

    def local_failsafe(self) -> Actions:
        """Panic hotkey. Give up the baton and stop touching anything.

        Every node has one, not just the hub - in the peer model every node can
        be the one that is stuck.
        """
        a = Actions()
        if self.arbiter:
            # The hub cannot "let go" the way a peer does: the arbiter would go on
            # recording it as holder while its own state said nobody, so its next
            # claim was "already yours", nothing was granted, and it ended up
            # self-rescuing and unable to drive the other screen. Seen live. Here
            # the failsafe means what the person meant - this machine, now,
            # cursor home - and goes through the arbiter so everyone agrees.
            screen, x, y = self.home
            g = _grant_msg(self.arbiter.take(self.node, screen, x, y))
            a.send.append(g)
            self._apply_grant(a, g)             # releases injected keys (P3)
            self._claim_at, self._claim_tries = None, 0
            return a
        self._release_injected(a)
        self.baton.lost()
        a.send.append(protocol.release(self.node))
        return a

    # --------------------------------------------------------- wire input
    def on_message(self, msg: dict) -> Actions:
        a = Actions()
        t = msg.get("t")

        if t == "baton":
            self._apply_grant(a, msg)
        elif t == "claim":
            self._arbitrate(a, msg)
        elif t == "release":
            self._on_release(a, msg)
        elif t == "layout":
            if self._on_layout(msg):
                a.placement_changed = True
        elif t == "arrange":
            self._on_arrange(a, msg)
        elif t == "roster":
            self._on_roster(msg)
        elif t == "geom":
            self._on_geom(a, msg)
        elif t == "caps":
            self._on_caps(a, msg)
        elif t == "game":
            self._on_game(a, msg)
        elif t == "held":
            self._on_held(a, msg)
        elif t == "ping":
            a.send.append(protocol.pong(msg.get("i", 0)))
        elif t in ("p", "b", "w", "k", "r"):
            self._on_input(a, msg, t)
        elif t == "find":
            s = msg.get("s")
            if s in self.layout.names() and self.layout.is_local(s):
                m = self.layout.get(s)
                x, y = to_pixels(msg.get("x", 0.5), msg.get("y", 0.5), m.w, m.h)
                a.inject.append(("spotlight", x, y))
        return a

    def _on_input(self, a: Actions, msg: dict, t: str) -> None:
        if protocol.is_stale(msg, self.epoch):
            return                       # from a holder that no longer holds
        self.baton.touch()               # traffic from the holder feeds the watchdog

        if t == "p":
            # Track the cursor even when it is on SOMEONE ELSE'S screen. That is
            # how we learn it has left ours - and therefore to stop typing
            # locally and start forwarding again. Ignoring those used to leave a
            # machine convinced it still hosted a cursor that had long gone.
            if msg["s"] not in self.layout.names():
                return                   # a screen we have never heard of
            s = self.layout.get(msg["s"])
            x, y = to_pixels(msg["x"], msg["y"], s.w, s.h)
            self.cursor.warp(msg["s"], x, y)
            if self.layout.is_local(msg["s"]) and self.may_be_driven():
                a.inject.append(("move_abs", x, y, DRIVEN))
            return

        if not self.may_be_driven():
            return                       # policy: nothing is injected here, ever
        if t == "r":
            # A game here holds the pointer: the driving mouse's own counts,
            # played as a mouse's - which a game reads, and a position is not.
            if self.layout.is_local(self.cursor.screen):
                a.inject.append(("move_rel", int(msg.get("x", 0)), int(msg.get("y", 0))))
            return
        if t == "b":
            down = bool(msg["d"])
            # Always accept an UP, even if we think we should not: refusing one
            # is how a button gets stuck down forever.
            if down and self.cursor_is_remote():
                return
            a.inject.append(("button", msg["k"], down))
            (self._held_buttons.add if down else self._held_buttons.discard)(msg["k"])
        elif t == "w":
            a.inject.append(("wheel", msg["x"], msg["y"]))
        elif t == "k":
            # 0 up, 1 down, 2 auto-repeat. The value travels to the injector
            # intact; flattening a repeat into another press is the bug this
            # field exists to avoid.
            value = int(msg["d"])
            if value and self.cursor_is_remote():
                return                   # same reasoning as buttons
            a.inject.append(("key", msg["c"], value))
            if value:
                self._held_keys.add(msg["c"])
            else:
                self._held_keys.discard(msg["c"])

    # ------------------------------------------------------------ the hub
    def _arbitrate(self, a: Actions, msg: dict) -> None:
        """Only the hub answers claims. Serial arbitration is what makes
        split-brain impossible rather than merely unlikely."""
        if not self.arbiter:
            return
        who = msg.get("node")
        screen, x, y = self._home_of(who)
        allowed = (self.may_drive() if who == self.node else
                   self.rights.get(who, {}).get("may_drive", True))
        grant = self.arbiter.claim(who, screen, x, y, may_drive=allowed)
        if grant:
            a.send.append(_grant_msg(grant))
            self._apply_grant(a, _grant_msg(grant))
        elif (who == self.node and self.arbiter.holder == self.node
              and not self.holds()):
            # The arbiter says we hold it and our own state says we do not. On
            # the hub those two are meant to be the same fact, and when they
            # drift the hub can never win its own claim ("already yours"). The
            # arbiter is the truth; adopt it.
            self._apply_grant(a, _grant_msg(self.arbiter.grant))

    def _on_layout(self, msg: dict) -> None:
        """The hub's arrangement. Adopted as it stands - the hub is the truth."""
        if self.arbiter:
            return False                  # we ARE the truth; nobody overrides it
        try:
            lay = Desk.from_dict(msg.get("layout") or {}, node=self.node)
        except (KeyError, ValueError, TypeError):
            return False
        if not lay.mine():
            return False                  # a layout without us in it is not ours
        self.adopt_layout(lay, keep_cursor=True)
        return True

    def _on_arrange(self, a: Actions, msg: dict) -> None:
        """The peer rearranged the desk in its own window."""
        if not self.arbiter:
            return
        try:
            self.set_placement(msg.get("placement") or [])
            a.placement_changed = True
        except ValueError:
            pass                          # answered below with what still stands
        # Either way the peer gets the layout that is now in force, so a refused
        # arrangement snaps back in its window instead of lingering there.
        a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))

    def _on_roster(self, msg: dict) -> None:
        """Who is connected, as the hub sees it. Peers only hear from the hub,
        so this is the only way they learn which other machines are there."""
        if self.arbiter:
            return
        self.online = {n for n in msg.get("online") or [] if n != self.node}
        self.devices = list(msg.get("devices") or [])
        self.rights = {d["name"]: {"may_drive": d.get("may_drive", True),
                                   "may_be_driven": d.get("may_be_driven", True)}
                       for d in self.devices
                       if d.get("name") and d["name"] != self.node}
        self.no_dragging = {d["name"] for d in self.devices
                            if d.get("name") and d.get("dragging") is False}

    def set_dragging(self, who: str, on: bool) -> None:
        """Can files be dragged from `who` over the edge?"""
        # A new set each time: _advance may be reading the old one.
        self.no_dragging = (self.no_dragging - {who} if on
                            else self.no_dragging | {who})

    def _on_geom(self, a: Actions, msg: dict) -> None:
        """A peer's displays changed. The hub updates the arrangement, which
        then reaches everyone."""
        if not self.arbiter:
            return
        who = msg.get("from")
        screens = msg.get("screens") or []
        if not who or not screens:
            return
        s = screens[0]
        if self.adopt_peer(who, s["w"], s["h"], s.get("parts") or (), keep_cursor=True):
            a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))
            a.placement_changed = True

    def own_geom(self, w: int, h: int, parts=()) -> Actions:
        """THIS machine's displays changed. The hub applies it and tells everyone;
        a peer tells the hub, which does the same."""
        a = Actions()
        me = self.layout.mine()[0]
        m = self.layout.get(me)
        want = normal_parts(parts, w, h)
        if (m.w, m.h, m.parts) == (int(w), int(h), want):
            return a
        # A machine's size is its own to know (where it sits is the hub's),
        # so a peer keeps the new one at once as well as telling the hub. It
        # used to wait for the hub's answer: meanwhile the pointer was worked
        # out on the new size but crossed on the old one - and with the hub
        # away the change was lost, as the handshake tells the hub this
        # machine's size from the arrangement (Node._say_hello).
        self.layout.resize(me, w, h, want)
        self.adopt_layout(self.layout, keep_cursor=True)
        if self.arbiter:
            a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))
            a.placement_changed = True
        else:
            a.send.append(protocol.geom([dict({"name": me, "w": int(w), "h": int(h)},
                                              **({"parts": [list(p) for p in want]}
                                                 if want else {}))]))
        return a

    def forget_machine(self, name: str) -> Actions:
        """Take a machine that is not connected off the arrangement (the hub
        only; everyone else hears it as a new layout)."""
        a = Actions()
        if (not self.arbiter or name not in self.layout.names()
                or self.layout.is_local(name)
                or self.layout.get(name).owner in self.online):
            return a
        self.layout.remove(name)
        self.adopt_layout(self.layout, keep_cursor=True)
        a.send.append(protocol.layout_msg(self.layout.to_dict(), self.placement))
        a.placement_changed = True
        return a

    def peer_lost(self, node: str) -> Actions:
        """One peer left - the others are still here. (A peer losing the hub
        is link_lost: everything goes then.)

        If it held control, or the cursor was on its machine, the hub takes
        control back and puts the cursor home - broadcast, so every machine
        agrees and releases anything it was holding down for the one that left.
        Otherwise it is simply a wall from now on.
        """
        a = Actions()
        self.online.discard(node)
        if not self.arbiter:
            return a
        on_it = (self.cursor.screen in self.layout.names()
                 and self.layout.get(self.cursor.screen).owner == node)
        if self.arbiter.holder == node or on_it:
            screen, x, y = self.home
            g = _grant_msg(self.arbiter.take(self.node, screen, x, y))
            a.send.append(g)
            self._apply_grant(a, g)
        return a

    def _on_release(self, a: Actions, msg: dict) -> None:
        if not self.arbiter or msg.get("node") != self.arbiter.holder:
            return
        screen, x, y = self.home
        grant = self.arbiter.claim(self.node, screen, x, y)   # hub takes it back
        if grant:
            a.send.append(_grant_msg(grant))
            self._apply_grant(a, _grant_msg(grant))

    def _home_of(self, who: str):
        """Where the cursor should appear when `who` claims: their remembered
        home, because the cursor jumps to the machine you touched."""
        if who == self.node:
            return self.home
        for name in self.layout.names():
            s = self.layout.get(name)
            if s.owner == who:
                return name, s.w // 2, s.h // 2
        return self.cursor.screen, self.cursor.x, self.cursor.y

    # --------------------------------------------------------- transitions
    def _apply_grant(self, a: Actions, msg: dict) -> None:
        g = Grant(msg["holder"], msg["epoch"], msg["screen"],
                  msg.get("x", 0), msg.get("y", 0), tuple(msg.get("held", ())))
        if g.screen not in self.layout.names():
            # A screen we have never heard of: the two machines were started with
            # names that do not agree. Ignore rather than raise, so a misconfigured
            # peer cannot take our input down with it.
            return
        if not self.baton.apply(g):
            return                       # stale grant, ignore
        # Holds were told to the old holder; the new one hears of a game
        # still holding here from us (game_tick, at once).
        self._held_there.clear()
        self._held_told = None
        if g.holder == self.node:
            # Our request is answered - settled HERE, not when check_claim next
            # looks. Left for it, a handover that came first (the hub taking
            # control back when a machine left) found the request still open
            # and "retried" it: control jumped back to a machine nobody had
            # touched. Seen as a test that passed only by that accident.
            self._claim_at, self._claim_tries = None, 0
        # P3: whatever we were holding down on behalf of the old holder goes up.
        # The grant's own `held` set is authoritative for what should be down,
        # and across a handover that set is empty by construction.
        self._release_injected(a)
        self._pressed_on.clear()     # released there, as the line above does here
        self._keys_on.clear()
        self.cursor.warp(g.screen, g.x, g.y)
        if self.layout.is_local(g.screen):
            a.inject.append(("move_abs", g.x, g.y))
            self.home = (g.screen, g.x, g.y)
        self.claims.reset()

    def _advance(self, a: Actions, dx: int, dy: int) -> None:
        """Move the virtual cursor and say what that means on the wire."""
        if self._held_there and self.cursor_is_remote():
            owner = self.layout.get(self.cursor.screen).owner
            if owner in self._held_there:
                # A game there holds the pointer: its own mouse's movement,
                # and the cursor stays where it is - no edge, no doorway,
                # until the game lets go (_on_held). The maintainer's choice
                # (2026-12-29): "Edge paused".
                if dx or dy:
                    a.send.append(self._to_owner(protocol.rel(dx, dy, epoch=self.epoch)))
                return
        was_remote = self.cursor_is_remote()
        allowed = self.reachable()
        if self.crossing_held and not was_remote:
            # Kept on this machine for now: tried first as it would go, and
            # if that leaves, done again with only our own screens open - the
            # pointer slides along the edge, as at a wall - and said.
            probe = Cursor(self.layout, self.cursor.screen, self.cursor.x, self.cursor.y)
            if not self.layout.is_local(probe.move(dx, dy, allowed=allowed).screen):
                allowed = {m.name for m in self.layout.machines() if m.owner == self.node}
                a.held_at_edge = True
        elif was_remote:
            # Pressed on a computer files are not dragged from: nothing there
            # could catch a drag that left, so the pointer stays on it until
            # the button comes up - as it does with that computer's own mouse
            # (Node._drag_follows).
            there = self.layout.get(self.cursor.screen).owner
            if there in self.no_dragging and self._pressed_on.get("left") == there:
                allowed = {m.name for m in self.layout.machines() if m.owner == there}
        spot = self.cursor.move(dx, dy, allowed=allowed)
        if self.arbiter:
            self.arbiter.move_cursor(spot.screen, spot.x, spot.y)
        if self.cursor_is_remote():
            nx, ny = self.cursor.norm()
            m = protocol.pos(spot.screen, nx, ny, epoch=self.epoch)
            # A crossing goes to everyone - every machine's keyboard follows the
            # cursor, so each must learn it has moved. Movement within one
            # machine goes only to that machine, which is the one that injects.
            a.send.append(m if spot.crossed else self._to_owner(m))
        else:
            self.home = (spot.screen, spot.x, spot.y)
            if spot.crossed and not was_remote:
                # Through a copy of this machine and back onto it - the wrap
                # round. The OS pointer is still at the border it left by.
                a.inject.append(("move_abs", spot.x, spot.y))
            if was_remote:
                # It came home. Put the real pointer where the virtual one is,
                # or it would resume from wherever we parked it.
                a.inject.append(("move_abs", spot.x, spot.y))
                # And tell everyone else, once. While the cursor is on our own
                # screen we send nothing - that is the whole point - so without
                # this one message the machine we just left would go on believing
                # it still hosts the cursor, and keep typing locally.
                nx, ny = self.cursor.norm()
                a.send.append(protocol.pos(spot.screen, nx, ny, epoch=self.epoch))

    def _to_owner(self, msg: dict) -> dict:
        """Address a message to the node driving the machine the cursor is on."""
        msg["to"] = self.layout.get(self.cursor.screen).owner
        return msg

    def _maybe_claim(self, a: Actions, fired: bool, reason: str) -> Actions:
        if not (fired and self.may_drive()):
            return a
        self._claim_at = self._clock()
        self._claim_tries = 1
        if self.arbiter:
            # We ARE the hub. Arbitrating our own claim locally rather than
            # posting it to a peer that cannot answer it - which is what used to
            # happen, so the hub could give the baton away but never take it back.
            self._arbitrate(a, {"node": self.node})
        else:
            a.send.append(protocol.claim(self.node, reason))
        return a

    def check_claim(self) -> Actions:
        """Chase an unanswered request for control, and give up safely.

        A claim refused by the hub's anti-thrash guard is SILENT - the claimer
        is told nothing and nothing retries it. A real mouse papers over that by
        streaming events, but if the claim is lost, or the hub is wedged, or the
        link is half dead, the result is a machine whose mouse and keyboard both
        go nowhere and whose only escape is a hotkey nobody remembers.

        So: ask again, a few times. If control still has not arrived after
        CLAIM_GIVE_UP_MS, stop waiting and un-suppress locally. Handing the user
        back their own keyboard is always right; the worst case is that two
        machines are briefly both live, which is recoverable, unlike the
        alternative.
        """
        a = Actions()
        if self._claim_at is None:
            return a
        if self.holds():                      # granted; nothing left to chase
            self._claim_at, self._claim_tries = None, 0
            return a
        now = self._clock()
        if now - self._claim_at < CLAIM_RETRY_MS:
            return a
        if self._claim_tries < CLAIM_TRIES:
            self._claim_tries += 1
            self._claim_at = now
            if self.arbiter:
                # The hub decides its own claims, same as in _maybe_claim.
                # Retries used to go out over the wire, to a peer that cannot
                # grant anything - so a hub refused once by the anti-thrash
                # guard never asked the one party that could say yes.
                self._arbitrate(a, {"node": self.node})
            else:
                a.send.append(protocol.claim(self.node, "retry"))
            return a
        self._claim_at, self._claim_tries = None, 0
        self._release_injected(a)
        self.baton.lost()                     # P2 path: local input wins
        a.send.append(protocol.release(self.node))
        a.gave_up = True
        return a

    def _release_injected(self, a: Actions) -> None:
        """Let go of everything we put down. Any transition, without exception."""
        for code in sorted(self._held_keys):
            a.inject.append(("key", code, False))
        for name in sorted(self._held_buttons):
            a.inject.append(("button", name, False))
            a.forced_release = True
        self._held_keys.clear()
        self._held_buttons.clear()

    def peer_online(self, node: str, on: bool = True) -> None:
        if on:
            self.online.add(node)
        else:
            self.online.discard(node)
            self._held_there.pop(node, None)

    def reachable(self) -> set:
        """Machines the pointer may enter now: ours, and connected peers' that
        may be driven."""
        return {m.name for m in self.layout.machines()
                if m.owner == self.node
                or (m.owner in self.online
                    and self.rights.get(m.owner, {}).get("may_be_driven", True))}

    def link_lost(self) -> Actions:
        """The connection died. P2 and P3, immediately and without asking anyone."""
        a = Actions()
        self._release_injected(a)
        self._pressed_on.clear()
        self._keys_on.clear()
        self.baton.lost()
        self.online.clear()
        self._held_there.clear()
        if self._caps_waiting:
            # A change of ours the hub may never have had: told again when
            # it is back, if the group's is not ours by then (_on_caps).
            self._caps_waiting = None
            self._caps_unsaid = True
        if self.cursor.screen not in self.reachable():
            # The machine the cursor was on is gone. Bring it home - to where it
            # left this machine - and the real pointer with it, rather than
            # leave the cursor "on" a screen that is no longer there until
            # someone happens to claim control back.
            screen, x, y = self.home
            self.cursor.warp(screen, x, y)
            a.inject.append(("move_abs", self.cursor.x, self.cursor.y))
        return a

    def new_session(self) -> None:
        """A fresh, authenticated connection is about to hand us its grant.

        Adopt its epochs as they are - the hub may be a new process counting from
        1 - and drop any claim still being chased from the last link, which would
        otherwise run out its retries against a hub that never saw it and fire a
        self-rescue on a connection that had done nothing wrong.
        """
        self.baton.restart()
        self._claim_at, self._claim_tries = None, 0


class _Link:
    """One live connection: to the hub (on a peer) or to one peer (on the hub)."""

    __slots__ = ("name", "ch", "addr", "since", "rtt_ms", "ping_at")

    def __init__(self, name, ch, addr):
        self.name, self.ch, self.addr = name, ch, addr
        self.since = time.time()
        self.rtt_ms = None
        self.ping_at = {}


class _FolderTarget:
    """Files dropped here from another computer go to the folder - Desktop >
    Nishro Link Files - and are the person's (Node.files_fetch)."""

    watch = None

    def __init__(self, node, who):
        self.node, self.who = node, who
        self.dest = node._files_folder()

    def done(self, tops):
        self.node._log(f"files: {len(tops)} item(s) dropped from {self.who} "
                       f"are in {files.FOLDER}")
        if self.node.on_files:
            try:
                self.node.on_files(tops, self.who)
            except Exception:
                pass

    def failed(self, why):
        self.node._log(f"files: what {self.who} dropped did not arrive: {why}")


class Node:
    """The I/O shell around NodeCore: sockets, threads, capture and injection.

    Everything that decides anything lives in NodeCore. This part only moves
    bytes and calls the OS, so when something misbehaves there are two places to
    look and only one of them needs a second machine to reproduce.

    A `capture` must provide:
        start(sink)                     sink gets the on_* callbacks below
        stop()
        set_suppress(mouse, keyboard)   cheap; called several times a second

    and call, from its own thread:
        sink.on_pointer(x, y, dx, dy)   OS pointer moved, we are NOT suppressing
        sink.on_motion(dx, dy)          raw delta while we ARE suppressing
        sink.on_button(name, down) / on_wheel(dx, dy) / on_key(code, down)
        sink.on_failsafe()              panic hotkey
    """

    TICK_S = 0.2          # how often suppression is re-evaluated (P2 is on a clock)
    # Ticks between keep-alives. This MUST stay well under BatonState.ttl_ms:
    # the ping is the only traffic on an idle link, and it is what stops an idle
    # holder looking like a dead one. 2 ticks = 400ms against a 1500ms TTL.
    PING_EVERY = 2
    # A link that has carried nothing at all for this long is dead, even if the
    # connection still looks open: both ends ping every PING_EVERY ticks, so a
    # quiet but healthy link is never this silent. Seen: the laptop slept for
    # 14 hours - Windows kept the connection answering while Nishro Link was
    # frozen - and the AIO noticed only when Linux gave up on the connection,
    # 16 minutes after the laptop woke. Dropped, the link dials again at once.
    LINK_DEAD_S = 8.0
    # How long a member's connection for one moved window may take to
    # connect - and no more than that: the channel itself then waits as long
    # as it takes (_window_channel).
    WINDOW_DIAL_S = 5.0
    # While the pointer is on another machine's screen: a tiny frame this
    # often, from BOTH ends. Wi-Fi power saving lets a radio that has been
    # quiet doze, and what crosses it then waits for it - measured between the
    # laptop and the AIO: one packet in ten held back 65 ms or more, the worst
    # 126 ms, exactly when the mouse starts moving again after a rest. Sending
    # every 40 ms keeps the radio awake: one in ten then 14-21 ms, the worst
    # 49-53. About 2.5 KB/s, and only while a pointer is across.
    #
    # At first only the machine being driven sent it. Reported later: with
    # the AIO's mouse on the laptop's screen, the pointer was slow to start
    # moving after a rest - the DRIVING machine's radio dozed while its mouse
    # was still, and its first movements waited for it to wake.
    KEEP_AWAKE_S = 0.04
    # Where a hub listens: on every network, since a peer can be on any of
    # them. The test suite sets loopback (conftest.py), where its own peers
    # dial: its hubs ran on every network of the computer the tests ran on.
    LISTEN_ON = "0.0.0.0"

    def __init__(self, core: NodeCore, capture, injector, port: int = 8770,
                 pin: str = "", peer_addr: str = None, on_log=None,
                 device_id: str = "", peer_name: str = None, peer_id: str = None):
        self.core = core
        self.capture = capture
        self.injector = injector
        # A game holding the pointer here (game.py): an injector in this
        # process tells the node; the desk agent's says so over its channel.
        if hasattr(injector, "on_held"):
            injector.on_held = self.on_held
        core.game_by_hand = bool(getattr(injector, "GAME_BY_HAND", False))
        # Bangla from another computer's keyboard (bangla.py). Every key this
        # node plays goes through it; it only does anything while `bangla_ok`
        # says so - set by whoever starts the node, because only they know
        # whether Avro Keyboard is running and the setting is on. Until then
        # it is off, and every key passes through exactly as before.
        from . import bangla
        self.bangla_ok = lambda: False
        # Told when another computer takes over here, on the input path: a
        # flag raised, never a wait (bangla_gate.Gate.wake).
        self.on_driven = lambda: None
        self.typing_bangla = False          # Avro starts in English, so do we
        self.typing = bangla.Composer(
            press=lambda code, value: self.injector.key(code, value),
            type_text=self._type_text,
            active=lambda: self.bangla_ok(),
            on_mode=self._bangla_mode, log=self._log_async_safe)
        self.port = port
        # Compared without dashes, spaces or capitals - see pairing.py.
        self.pin = pairing.normalise(pin)
        # Who we dial, as a NAME and a permanent ID. peer_addr is only where it
        # was last found: DHCP moves machines, so it is tried first because it
        # is usually still right, and looked up again when it is not.
        self.peer_name = peer_name or None
        self.peer_id = peer_id or None
        self.peer_addr = peer_addr
        self.device_id = device_id or secrets.token_hex(8)
        self._log = on_log or (lambda *a: None)

        # Live connections by the name of the node at the other end. A peer has
        # one - to the hub. The hub has one per connected peer, and routes
        # between them: a peer only ever talks to the hub.
        self.links: dict = {}
        self._links_lock = threading.Lock()
        # () -> desktop.Desktop, to notice monitors being plugged in or out.
        # Set by the program; tests leave it unset and nothing is watched.
        self.detect_desktop = None
        self.desktop_now = None
        self.DISPLAYS_EVERY_S = 3.0
        # Linux: () -> a value that changes when the monitors may have
        # (desktop.signs: files only, no program). Set, the monitors are asked
        # when it changes, at the usual pace for SETTLE_S after, and otherwise
        # only every displays_quiet_s (features.Limits). None: every look at
        # the usual pace, as on Windows, where a look costs nothing.
        self.monitor_signs = None
        self.SETTLE_S = 10.0
        self._signs_seen = None         # monitor_signs() at the last check
        self._settle_until = 0.0
        # () -> this computer's Caps Lock, True, False or None for cannot
        # tell (Injector.capslock_now), read on the heartbeat. Set by the
        # program where this process can read it; under the Windows service
        # the desk agent reads it in the person's session and says so
        # (on_caps). None: nothing is read here.
        self.caps_read = None
        self._caps_seen = None           # what on_caps was last given
        self._caps_unreadable = False
        # Linux: () -> the lamps the desktop has lit (LinuxInjector.
        # lights_now), shown on this computer's keyboards while they are held
        # for another computer, which the desktop's word cannot reach
        # (capture.show_lights). None elsewhere.
        self.lights_read = None
        # On Linux, the session module (active, desktop_up, desktops, forget):
        # the pointer is put in step at a start and in each new desktop
        # (_pointer_in_step). None elsewhere. The first look is STEP_AFTER_S
        # after the start, for the desktop to have seen the new virtual device
        # (a move sent before that goes nowhere); between looks, a desktop
        # starting is watched for every DESKTOPS_EVERY_S (_desktop_started).
        self.at_screen = _linux_sessions()
        self.STEP_AFTER_S = 2.0
        self.DESKTOPS_EVERY_S = 0.5
        # A session's monitors not seen yet, where the kernel lists more than
        # one (Desktop.guessed): asked every MONITORS_RETRY_S for up to
        # MONITORS_WAIT_S before the pointer is put in step.
        self.MONITORS_WAIT_S = 10.0
        self.MONITORS_RETRY_S = 1.0
        self._in_step_for = None      # the session the pointer was put in step in
        self._monitors_for = None     # ...the one its monitors are waited for in
        self._monitors_by = 0.0       # ...until then
        self._desktops_seen = None    # session.desktops() at the last check
        self.on_devices = None        # (event, name, info) - a device joined or left
        self.session = None
        # Two misses at the remembered address and we look for the peer by name
        # instead of waiting out four more - a lease that moved will not move back.
        self.backoff = Backoff(rediscover_after=2)
        self.responder = None
        self.on_paired = None         # (name, id, addr) once a dial has worked
        # Where discovery asks. Tests point it at loopback; everything else
        # leaves it alone and broadcasts on the local network.
        self.discover_hints = ()
        self.discover_broadcast = True
        self.last_found = None        # what the most recent search turned up
        self.sessions = SessionStore() if core.is_hub else None
        self.rtt_ms = None
        self.trusted_peer = None      # the last to prove itself, for the UI
        self.on_placement = None      # called with the hub's new arrangement

        # What dialling is doing, for the window - so that pairing ends in
        # "connected" or in the reason it is not, rather than in a dialog that
        # closed itself and left the person guessing. phase: idle, searching,
        # connecting, verifying, connected, retrying (why) or failed (why).
        self.dial = {"phase": "idle"}
        # Set when trying again cannot help: a wrong password, removed from the
        # group, a name already taken. Dialling waits until the next pairing
        # instead of hammering the hub with the same refusal forever.
        self.blocked = None
        self.joining = False          # the next hello is a pairing someone asked for
        self.removed_ids = set()      # hub: devices removed from the group
        self._leaving = set()         # hub: forget these when they disconnect
        self.on_event = None          # (kind, info) - for the window's notices
        # Files over the clipboard: the copies this machine offers, by number;
        # where arrivals go; who is told when a copy has arrived.
        self.file_offers = {}
        # What is crossing as files now, and how the last copy ended - for
        # the tray and the window ("files" in the status).
        self.files_now = None         # {"way", "who", "done", "total", "since"}
        self.files_last = None        # {"id", "way", "who", "ok", "why", "items", "total"}
        self._files_seq = 0
        self.files_dest = None        # () -> the "Nishro Link Files" folder
        self.on_files = None          # (top-level paths, from whom)
        # How files copied here are read: with the rights of the person who
        # copied them, never the service's own (userdirs.reading_as_person).
        self.reading_as = contextlib.nullcontext
        # And how files that arrive are written: as that person too, made
        # theirs as they are made (userdirs.writing_as_person).
        self.writing_as = contextlib.nullcontext
        # Copies fetched for a paste (paste.py) rather than for the folder:
        # (from whom, copy number) -> where they go and who is told.
        self._file_targets = {}
        self.paste = None              # paste.PasteBroker, where there is one
        # Dragging files over the edge (docs/manual.md, "Dragging files
        # across"; _drag_follows). A drag is one press of the left button
        # made here - by this computer's own mouse, where its desktop saw it
        # go down, or by the computer driving this one, pressed here for it -
        # and it ends when that button comes up, however that happens:
        # nothing of it outlives the release.
        self._left_held = False         # our own mouse's left button is down
        self._left_home = False         # ...and this desktop saw it go down
        self._drag_held = False         # a drag, as _drag_follows last saw it
        self._drag_how = None           # ...made by "parked" (our mouse) or "pointer"
        self._cancelled = False         # stopped (Esc, a handover): it lands nowhere
        self._dropped = False           # its drop came: one per drag
        # The drop pad (paste_win, dragpic_gtk), asked up for a drag over the
        # edge - each showing with a new number, which everything the pad
        # says carries, so news of an older showing is never taken for this
        # one's.
        self._pad_on = None             # None, or where it is: "parked", "pointer"
        self._pad_gen = 0               # the latest showing asked for
        self._pad_ready_gen = 0         # the latest that said it is up
        self._pad_asked = None          # this drag's showing, once it has one
        # Where the pad cannot find the pointer (Wayland tells nobody where it
        # is): the pad is told where to stand, and the pointer is put on it
        # once it is up (pad_ready) - and, for this computer's own mouse,
        # held there while the mice are left with the desktop, so that letting
        # go is seen here. The program sets pad_pins on Linux.
        self.pad_pins = False
        self._pad_spot = None           # where the pad stands, in our pixels
        self._gate_at = None            # where a drag waits at the edge for it (Linux)
        self._gate_until = None         # ...until then at most
        self._gate_gave_up = False
        self._pin = None                # where the pointer is held, while it is
        self._pin_flip = 0
        self._mice_open = False         # capture_linux.open_mice, as we last set it
        self._abs_at = None             # where we last put the pointer ourselves
        self._abs_put_at = 0.0          # ...when (time.monotonic)
        # This computer's own mice moved the pointer since it was put: the
        # capture reports each of their frames (on_pointer, on_motion). Set
        # on its thread, cleared before each move is put (_inject).
        self._own_moved = False
        # The same position again from the computer driving this one is put
        # again after this long all the same, for what moves the pointer unseen.
        self.REPUT_AFTER_S = 1.0
        # Can files be dragged from here over the edge (features.py)? As in
        # force, and as set: taken up only between drags (_drag_follows) - one
        # that began with a drop pad has to end with it, and one that began
        # without has to stay here.
        self.drag_files = True
        self._drag_files_set = True
        # What else is on, and the mode's limits: set_features.
        self.copy_images = True
        self.limits = features.LIMITS[features.FULL]
        # The sign by the pointer (signs.py): (text, icon, x, y) -> shown on
        # this computer's screen by whatever draws there - the desk agent on
        # Windows, the paste helper on Linux, which then has to be kept up
        # (sign_needs_helper). Unset, there is none.
        self.copy_signs = True
        self.sign = None
        self.sign_needs_helper = False
        # The keyboard sign (_keyboard_moved): off until switched on, and
        # whether the pointer was on this computer's screen at the last look
        # (None: not looked).
        self.keyboard_sign = False
        self._kbd_here = None
        self._shortcuts = signs.Shortcuts()
        self._sign_due = None           # a copy shortcut waiting for the clipboard to change
        # A release this desktop is owed for a drag that went over the edge:
        # played here onto the pad only - and, while it waits for the pad,
        # whatever was to be played here after it waits too, in order.
        self._owed = False
        self._owed_gen = None
        self._owed_spot = None
        self._held_back = []
        self._held_for = None           # the showing they wait for
        self._held_spot = None
        self._held_until = None
        # Where a drop goes: the computer the pointer was on when the button
        # came up - for that drag's showing, and for DROP_WAIT_S.
        self._drop_to = None
        self._drop_gen = None
        self._drop_until = 0.0
        self.dragging = None            # the files dragged, once the pad has said
        self._drops = 0
        self._esc_eaten = False         # an Esc that stopped a drag: its release is ours too
        # And its picture on the computer the pointer is on (Node._picture_follows
        # there, _picture_news here): what is said of the drag, the computer
        # showing it now, and - here - who is dragging what is shown.
        self._drag_info = None
        self._picture_to = None
        self._picture_from = None
        self.picture = None           # (info or None) -> shown following the pointer, or not
        self.picture_at = None        # (x, y) -> where the pointer is, for a picture
        self._picture_spot = None     # that cannot ask (Wayland): the latest, to send
        self._picture_wake = threading.Event()
        self._picture_thread = None
        # Moving windows between computers (docs/moving-windows.md). Off until
        # both sides switch it on; the program fills these in, and a machine
        # that cannot do either side simply leaves them unset.
        self.move_windows = False     # the switch (R1)
        # (channel, "lend"|"show", which, whose) -> "" or why it could not.
        # In the real program this relays to the part of Nishro Link that sits
        # in the signed-in session, where windows and frames exist
        # (window_service.attach); the tests put a pair of sessions here.
        self.serve_window = None
        # Why the last window could not be shown, so the tray can say it
        # rather than claiming the window went. {"device", "why", "when"}.
        self.window_trouble = None
        self.window_sides = ()        # "home", "away", or both
        self.window_pick = False      # our window is chosen in the desktop's dialog
        self.list_windows = None      # () -> [(which, title)] that could move
        self.windows_away = {}        # key -> {"who", "mine"}
        self.window_peers = {}        # name -> will that computer move windows?
        self.on_invited = None        # (hub, hub_id, addr, port, secret, by) -> bool
        self.on_removed = None        # (by) - this device was removed from its group
        # Adding a device, either way - invite() or probe() - for the window.
        self.adding = {"phase": "idle"}
        self._miss = None             # why the last search found nothing usable
        self._hub_id = None           # a member: its hub's ID, the key's salt
        # The hub: each device's name by its permanent ID, so one that comes
        # back under a new name is the same machine renamed, not a new one.
        self.names_by_id = {}
        self.pending_names = {}       # hub: ID -> the name it is to take
        self.versions = {}            # hub: name -> the version it runs
        from . import __version__
        self.version = __version__
        self.on_rename = None         # (new) - this device was renamed from the hub
        self.on_manage = None         # hub: (op, args, by) -> {"ok"} or {"error"}
        self._asked = {}              # member: request id -> [Event, result]
        self.on_policy = None         # (policy) - its rights were set from the hub

        self._stop = False
        self._reconfig = False
        self._srv_sock = None
        self._noted = None            # last (holder, screen, suppression) we logged
        # Linking can be turned off while the process keeps running. A tray or
        # settings UI needs that: killing the process would take the UI with it.
        self.enabled = True
        self.clip = ClipboardSync(core.node)
        # Clipboard work never runs on the reader or a hook: clip.get()/set()
        # shell out (~200ms on Windows), which would stall input for as long as
        # it takes. The reader only ever enqueues.
        self._clip_q: queue.Queue = queue.Queue(maxsize=256)
        self._was_remote = False      # where the cursor was at the last clipboard tick
        # Log lines go to one worker, not a thread each. Spawning a thread per
        # line is fine at one line a minute and ruinous during a fault, which is
        # exactly when logging matters: the oscillation bug would have created
        # thousands of them a second while we were trying to diagnose it.
        self._log_q: queue.Queue = queue.Queue(maxsize=256)
        # NodeCore is not thread-safe and two threads reach it: the capture's
        # hook thread and the socket reader. Critical sections are pure
        # arithmetic plus queued sends, so this is worth well under a
        # millisecond - inside the P1 budget for a WH_MOUSE_LL callback.
        self._lock = threading.RLock()

    # ------------------------------------------------------------ lifecycle
    def run(self) -> None:
        self.capture.start(self)
        # On its own thread: finding this machine's addresses to join the
        # multicast group can take a while on a slow resolver, and nothing about
        # being found by name may delay the link itself. It did, by a few ms -
        # enough for a peer to dial before we listened, and on Windows a refused
        # local connect is retried only after 500ms.
        threading.Thread(target=self._start_responder, daemon=True).start()
        threading.Thread(target=self._heartbeat, daemon=True).start()
        threading.Thread(target=self._keep_awake, daemon=True).start()
        if hasattr(self.injector, "spotlight"):
            try:
                self.injector.on_log = self._log_async   # its own failures, told
            except AttributeError:
                pass
        threading.Thread(target=self._clipboard, daemon=True).start()
        if self.detect_desktop is not None:
            threading.Thread(target=self._watch_displays, daemon=True).start()
        threading.Thread(target=self._log_worker, daemon=True).start()
        # A supervisor rather than one long-lived loop: pairing changes the role,
        # the address and the port, and each of those decides WHICH loop should be
        # running. Letting reconfigure() break us out and come back round here is
        # what makes "pair, and it connects" possible without a restart.
        try:
            while not self._stop:
                self._reconfig = False
                if not self.enabled or not self.paired():
                    time.sleep(0.25)
                    continue
                try:
                    if self.core.is_hub:
                        self._serve()
                    else:
                        self._connect_loop()
                except protocol.ProtocolError as e:
                    self._log_async(f"protocol error: {e}")
                    time.sleep(0.5)
                except OSError as e:
                    # reconfigure() closes the listening socket on purpose, to
                    # break accept() out of its wait. The OSError that follows is
                    # us, not a fault, and logging it as "link loop stopped" made
                    # every ordinary re-pair look like a crash in the log - the
                    # one place someone goes to find out what actually broke.
                    if not self._reconfig:
                        self._log_async(f"link loop stopped: {e}")
                        time.sleep(0.5)
        finally:
            self.stop()

    # ---------------------------------------------------------------- links
    @property
    def ch(self):
        """A channel, or None when nothing is connected. Kept for everything that
        only needs to know whether a link is up - and for a peer, whose only link
        this is."""
        with self._links_lock:
            for link in self.links.values():
                return link.ch
        return None

    def connected(self) -> bool:
        return bool(self.links)

    def link_stats(self) -> tuple:
        """(messages dropped, messages queued) across every link - summed, now
        that there can be several; it used to read whichever came first."""
        with self._links_lock:
            chans = [l.ch for l in self.links.values()]
        dropped = sum(getattr(c, "dropped", 0) for c in chans)
        queued = 0
        for c in chans:
            q = getattr(c, "_q", None)
            queued += q.qsize() if q is not None else 0
        return dropped, queued

    def peers(self) -> list:
        """The live links, for the window."""
        with self._links_lock:
            return [{"name": l.name, "addr": l.addr[0] if l.addr else None,
                     "rtt_ms": round(l.rtt_ms, 2) if l.rtt_ms else None,
                     "since": l.since} for l in self.links.values()]

    def _register(self, name, ch, addr) -> None:
        with self._links_lock:
            old = self.links.get(name)
            self.links[name] = _Link(name, ch, addr)
        if old is None:
            self._keep_helper(linked=True)
        if old is not None and old.ch is not ch:
            # The same machine connected again before its old link was noticed
            # dead - a laptop waking from sleep. The new link wins.
            old.ch.close()

    def _unregister(self, name, ch) -> bool:
        """Forget a link - only if it is still THIS channel. A reconnect may
        already have replaced it, and must not be torn down by the old one."""
        with self._links_lock:
            cur = self.links.get(name)
            if cur is None or cur.ch is not ch:
                return False
            del self.links[name]
        self._keep_helper(linked=True)
        return True

    def _close_links(self) -> None:
        with self._links_lock:
            chans = [l.ch for l in self.links.values()]
        for ch in chans:
            ch.close()

    def _send(self, msg: dict, skip=None) -> None:
        """Route one message. Never blocks: each channel queues.

        On a peer, everything goes to the hub, which routes it. On the hub, `to`
        says who: one node, or - with no `to` - every connected node except
        `skip`, the one it came from.
        """
        msg.setdefault("from", self.core.node)
        to = msg.get("to")
        with self._links_lock:
            links = list(self.links.values())
        if not self.core.is_hub:
            for l in links:
                l.ch.send(msg)
            return
        for l in links:
            if l.name == skip:
                continue
            if to is None or l.name == to:
                l.ch.send(msg)

    def _broadcast_group(self) -> None:
        """The hub tells everyone who is here and how things are arranged.
        Called on every join and leave."""
        if not self.core.is_hub:
            return
        # Who is here, read and written in one step under the lock a join
        # holds from "who else is here?" to its registration. Read before
        # the lock, a list taken just before another member registered could
        # be written after that member's own, newer one - and the member was
        # dropped from `online`, unreachable, until the next join or leave.
        with self._lock:
            with self._links_lock:
                online = [self.core.node] + list(self.links)
            lay = protocol.layout_msg(self.core.layout.to_dict(), self.core.placement)
            self.core.online = set(online) - {self.core.node}
        self._send(protocol.roster(online, self.roster_devices() or None))
        self._send(lay)

    def roster_devices(self) -> list:
        """The group as the hub describes it, with each device's rights and
        version: every window shows them, and every driver needs the rights."""
        listed = [dict(d) for d in self.core.devices or [] if d.get("name")]
        names = {d["name"] for d in listed}
        # Everyone on the arrangement, whether or not the saved list has caught
        # up: a device's rights must reach the others even so.
        if self.core.node not in names:
            listed.insert(0, {"name": self.core.node, "id": self.device_id,
                              "hub": True})
        for owner in self.core.layout.owners():
            if owner not in names and owner != self.core.node:
                listed.append({"name": owner})
        out = []
        for d in listed:
            name = d.get("name")
            rights = (dict(may_drive=self.core.may_drive(),
                           may_be_driven=self.core.may_be_driven())
                      if name == self.core.node else self.core.rights.get(name, {}))
            version = self.version if name == self.core.node else \
                self.versions.get(name)
            # As it is now, never as a saved list has it.
            d.pop("dragging", None)
            drags = (self._drag_files_set if name == self.core.node
                     else name not in self.core.no_dragging)
            out.append(dict(d, **rights, **({"version": version} if version
                                             else {}),
                            **({} if drags else {"dragging": False})))
        return out

    def paired(self) -> bool:
        """Is there enough to try a connection at all?

        A fresh install has no device paired, and must still start and show its
        window - refusing to run is how someone ends up with no way to pair.
        """
        return bool(self.core.is_hub or self.peer_addr or self.peer_name
                    or self.peer_id)

    # ------------------------------------------------------------ discovery
    def identity(self) -> dict:
        """What this device says when asked who it is. Read fresh every time,
        so a rename or a change of role is answered correctly at once."""
        hub = self.core.is_hub
        return {"name": self.core.node, "id": self.device_id, "port": self.port,
                "waiting": bool(hub and self.enabled),
                "group": self.core.node if hub else (self.trusted_peer
                                                     or self.peer_name),
                "alone": bool(hub and not self.members())}

    def members(self) -> list:
        """The hub's other machines: everyone on the arrangement but us."""
        if not self.core.is_hub:
            return []
        return sorted(m.owner for m in self.core.layout.machines()
                      if m.owner != self.core.node)

    def _own_key(self) -> str:
        """The key this device's password proves, as a hub: salted with its
        own ID. See pairing.key."""
        return pairing.key(self.pin, self.device_id)

    # ------------------------------------------------------------- files
    def _files_folder(self):
        dest = self.files_dest() if self.files_dest else None
        return dest or os.path.join(os.path.expanduser("~"), "Desktop", files.FOLDER)

    def _files_serve(self, ch, who: str, want: dict) -> None:
        """The hub's side of a files connection: send a copy it offers, or
        receive one a member sends - into the folder, or for a paste
        (files_fetch)."""
        kind, seq = want.get("want"), want.get("seq")
        rec = None
        target = self._file_targets.pop((who, seq), None) if kind == "push" else None
        try:
            if kind == "pull":
                offer = self.file_offers.get(seq)
                if offer is None:
                    ch.send({"t": "ferr", "msg": "that copy is no longer offered"})
                    return
                rec, progress = self._files_track("out", who)
                with self.reading_as():
                    sent = files.send_over(ch, offer, seq, progress,
                                           stopped=lambda: self._stop)
                self._files_done(rec, True, items=len(sent.items))
                self._files_sent(sent, offer, who)
            elif kind == "push":
                rec, progress = self._files_track("in", who, paste=target is not None)
                told = {}
                dest = target.dest if target else self._files_folder()
                with self.writing_as():
                    tops = files.receive_over(ch, dest, progress, told,
                                              target.watch if target else None)
                self._files_done(rec, True, items=len(tops), told=told)
                if target:
                    target.done(tops)
                else:
                    self._files_arrived(tops, who)
        except (files.FilesError, OSError) as e:
            if rec is not None:
                self._files_done(rec, False, why=str(e))
            if target:
                target.failed(str(e))
            self._log(f"files: {who}: {e}")

    def _files_sent(self, sent, offer, who: str) -> None:
        """Said where a copy was sent from: how much went - read at the
        paste, so not always what was copied - and what could not go."""
        self._log(f"files: sent {sent.files} file(s), {files._size(sent.total)}, to {who}")
        left = sent.left_since(offer)
        if left:
            shown = ", ".join(f"{p} ({why})" for p, why in left[:5])
            more = len(left) - 5
            self._log(f"files: {len(left)} item(s) copied here could not go: {shown}"
                      + (f" and {more} more" if more > 0 else ""))

    def _files_track(self, way: str, who: str, paste: bool = False):
        """One copy crossing, as the status shows it: its record, and the
        progress callback that keeps it current. `paste`: brought for a
        paste here, which shows it coming - the tray says nothing of it."""
        rec = {"way": way, "who": who, "done": 0, "total": 0, "since": time.time(),
               "paste": bool(paste)}
        self.files_now = rec

        def progress(done, total):
            rec["done"], rec["total"] = int(done), int(total)
        return rec, progress

    def _files_done(self, rec: dict, ok: bool, why: str = None, items: int = 0,
                    told: dict = None) -> None:
        if self.files_now is rec:
            self.files_now = None
        told = told or {}
        left_n = int(told.get("left_n") or 0)
        left = [p for p, _why in told.get("left_out") or []]
        self._files_seq += 1
        self.files_last = {"id": self._files_seq, "way": rec["way"], "who": rec["who"],
                           "ok": bool(ok), "why": why, "items": int(items),
                           "total": rec["total"], "left_n": left_n, "left": left,
                           "paste": rec["paste"]}
        if left_n:
            self._log(f"files: {left_n} item(s) {rec['who']} copied could not come: "
                      + ", ".join(f"{p} ({w})" for p, w in told.get("left_out") or []))
        if rec["way"] == "in":
            self._event("files_in" if ok else "files_failed", name=rec["who"],
                        items=int(items), total=rec["total"], why=why, left_n=left_n)

    def _files_arrived(self, tops, who: str) -> None:
        self._log(f"files: {len(tops)} item(s) from {who} are in {files.FOLDER}")
        if self.on_files:
            try:
                self.on_files(tops, who)
            except Exception:
                pass
        try:
            self.clip.files_arrived(tops, who)    # and onto this clipboard
        except Exception as e:
            self._log(f"files: they could not be put on the clipboard: {e!r}")

    @property
    def clip(self) -> ClipboardSync:
        return self._clip

    @clip.setter
    def clip(self, sync: ClipboardSync) -> None:
        """Whichever clipboard the node is given - its own, or the desk
        agent's that the service puts in - carries files the node's way, on a
        files connection, which only the node can open; and what it does is
        in the node's log."""
        self._clip = sync
        sync.log = self._log_async
        sync.offer_files = self._clip_offer_files
        sync.fetch_files = self._clip_fetch_files
        sync.offer_paste = self._clip_offer_paste
        sync.files_tops = self._clip_files_tops
        sync.deliver = self._clip_deliver
        sync.ours = self._clip_ours
        sync.unsaid = self._clip_unsaid
        sync.images = lambda: self.copy_images

    # How many copies of files are still offered: an older one asked for
    # after a newer copy is simply gone.
    FILE_OFFERS_KEPT = 4

    def _clip_offer_paste(self, msg: dict):
        """Onto this clipboard as a promise, fetched at a paste - where there
        is a paste helper: files copied over there once the pointer is here,
        text and images as soon as they are copied. paste.LATER while the
        helper is on its way (PasteBroker.offer)."""
        return self.paste is not None and self.paste.offer(msg)

    def clip_ask(self, offer: dict) -> None:
        """A paste here wants text or an image promised from over there
        (paste.py): asked for on the clipboard's thread, which sends it to
        the computer that copied it. From the broker's threads; never waits."""
        self._clip_q.put({"t": "_clipask", "seq": offer.get("seq"),
                          "origin": offer.get("origin"), "from": offer.get("from")})

    def _clip_deliver(self, seq, fmt, value, who) -> None:
        """What that paste asked for has come: to the paste helper - and the
        sign by the pointer, as for files pasted. On the clipboard's thread."""
        paste = self.paste
        if paste is not None and paste.value(who, seq, fmt, value):
            self._show_sign(*signs.pasted(who))

    def _clip_ours(self) -> bool:
        return self.paste is not None and self.paste.owned()

    def _clip_unsaid(self, on) -> bool:
        """The clipboard says our promise is not on it (clip.marked: False),
        or whoever holds it does not answer (NO_ANSWER) - and the paste
        helper said neither. Gone: let go of, and the clipboard is read.
        No answer: the helper is stuck, and is started over - unless a paste
        is taking from it (PasteBroker.fresh). True if the clipboard is free
        to read now. On the clipboard's thread."""
        paste = self.paste
        if paste is None:
            return False
        if on is False:
            return paste.left_unsaid()
        if on == NO_ANSWER:
            return paste.fresh("it did not answer for the clipboard", unless_busy=True)
        return False

    def _clip_files_tops(self, seq: int):
        offer = self.file_offers.get(seq)
        return offer.tops() if offer is not None else None

    def _clip_offer_files(self, seq: int, paths) -> int:
        with self.reading_as():
            offer = files.Offer(paths)    # FilesError if it is more than one copy carries
        if offer.left_out:
            shown = ", ".join(f"{p} ({why})" for p, why in offer.left_out[:5])
            more = len(offer.left_out) - 5
            self._log(f"files: {len(offer.left_out)} item(s) copied here are left out of "
                      f"the copy: {shown}" + (f" and {more} more" if more > 0 else ""))
        if not offer.items:
            raise files.FilesError("nothing there can be copied (links and devices are not)")
        self.file_offers[seq] = offer
        for old in sorted(self.file_offers)[:-self.FILE_OFFERS_KEPT]:
            self.file_offers.pop(old, None)
        return offer.total

    def _clip_fetch_files(self, msg: dict) -> None:
        """Files copied over there, and the pointer is here now: the hub asks
        the member for them (it cannot dial a member); a member takes the
        hub's. Only from the computer at the other end of a link: a copy
        made on another member would have to be passed on by the hub, which
        it does not do yet - and its number means nothing to the hub."""
        seq = msg.get("seq")
        who = msg.get("origin") or msg.get("from")
        if self.core.is_hub:
            with self._links_lock:
                linked = who in self.links
            if not linked:
                raise files.FilesError(f"{who} is not connected")
            self.files_request(who, seq)
            return
        if who != self.trusted_peer:
            raise files.FilesError(f"files copied on {who} would have to come "
                                   f"through {self.trusted_peer}, which does not pass them on yet")
        threading.Thread(target=self._files_pull_quietly, args=(seq,),
                         daemon=True, name="files-pull").start()

    def _files_pull_quietly(self, seq) -> None:
        try:
            self.files_pull(seq)
        except (files.FilesError, OSError) as e:
            self._log(f"files: could not fetch copy {seq}: {e}")

    def files_request(self, name: str, seq: int) -> None:
        """The hub asks a member for its copy; the member pushes it."""
        self._send({"t": "fwant", "seq": seq, "to": name})

    def _files_channel(self, want: str, seq: int):
        """A member's second connection to the hub, for one copy: proved both
        ways and sealed like the link itself."""
        hub = self.trusted_peer
        with self._links_lock:
            link = self.links.get(hub)
        if link is None or not isinstance(link.addr, tuple):
            raise files.FilesError("not connected")
        sock = socket.create_connection(link.addr, timeout=5)
        sock.settimeout(30)
        ch = protocol.LineChannel(sock)
        try:
            greet = ch.recv()
            if not greet or greet.get("t") != "auth" or not greet.get("dh"):
                raise files.FilesError((greet or {}).get("msg") or "no answer from the hub")
            if greet.get("node") != hub:
                raise files.FilesError(f"{link.addr[0]} is not {hub} any more")
            mine = protocol.nonce()
            dh_priv, dh_pub = secure.keypair()
            bind = f"{greet['dh']}|{dh_pub}"
            k = self._key_for(greet.get("id"))
            ch.send(protocol.hello(
                self.core.node, [], None,
                proof=protocol.proof(k, greet["nonce"], self.core.node, hub, bind),
                chal=mine, dev_id=self.device_id, version=self.version, dh=dh_pub,
                files={"want": want, "seq": seq}))
            reply = ch.recv()
            if not reply or reply.get("t") != "files_ok":
                raise files.FilesError((reply or {}).get("msg") or "the hub refused")
            if not protocol.verify(k, mine, hub, self.core.node, reply.get("proof", ""), bind):
                raise files.FilesError(f"{hub} could not prove it knows the password")
            ch.seal(*secure.session(secure.shared(dh_priv, greet["dh"]), k,
                                    greet["nonce"], mine, "dialer"))
            return ch, hub
        except Exception:
            ch.close()
            raise

    def files_pull(self, seq: int, progress=None, target=None) -> list:
        """A member takes the hub's copy `seq`; the top-level paths it saved -
        in the folder, or for a paste (`target`, files_fetch)."""
        ch, hub = self._files_channel("pull", seq)
        rec, track = self._files_track("in", hub, paste=target is not None)

        def both(done, total):
            track(done, total)
            if progress:
                progress(done, total)
        told = {}
        try:
            dest = target.dest if target else self._files_folder()
            with self.writing_as():
                tops = files.receive_over(ch, dest, both, told,
                                          target.watch if target else None)
        except (files.FilesError, OSError) as e:
            self._files_done(rec, False, why=str(e))
            raise
        finally:
            ch.close(flush=1.0)
        self._files_done(rec, True, items=len(tops), told=told)
        if target:
            target.done(tops)
        else:
            self._files_arrived(tops, hub)
        return tops

    # Numbers for copies dropped rather than copied, kept apart from the
    # clipboard's: both share file_offers.
    DROP_SEQ = 1 << 30

    def send_dropped(self, paths, to=None) -> bool:
        """Files dragged from here and dropped on another computer: sent to
        it - `to`, or the one the pointer is on - into its folder (Desktop >
        Nishro Link Files), not onto its clipboard. False if that is not
        another computer."""
        if to is None:
            with self._lock:
                screen = self.core.cursor.screen
                to = (self.core.layout.get(screen).owner
                      if screen in self.core.layout.names() else None)
        if not to or to == self.core.node:
            return False
        self._drops += 1
        seq = self.DROP_SEQ + self._drops
        total = self._clip_offer_files(seq, [str(p) for p in paths])
        self._send({"t": "fdrop", "seq": seq, "bytes": total, "n": len(paths), "to": to})
        self._log(f"files: {len(paths)} item(s) dropped on {to} ({files._size(total)})"
                  f" - sending")
        return True

    def _dropped_here(self, msg: dict, who: str) -> None:
        """Files dropped on this computer from another: fetched at once,
        into the folder - the tray says when they are there."""
        self._log(f"files: {who} dropped {msg.get('n', '?')} item(s) here "
                  f"({files._size(int(msg.get('bytes') or 0))})")
        try:
            self.files_fetch({"seq": msg.get("seq"), "origin": who},
                             _FolderTarget(self, who))
        except (files.FilesError, OSError) as e:
            self._log(f"files: what {who} dropped could not be fetched: {e}")

    def files_fetch(self, msg: dict, target) -> None:
        """Fetch the copy announced in `msg` for a paste: into `target.dest`,
        `target.watch` told as it comes, then target.done(tops) - or
        target.failed(why). Never onto this clipboard: the paste is there
        already (paste.py). The hub asks the member, which pushes; a member
        pulls from the hub."""
        seq, who = msg.get("seq"), msg.get("origin") or msg.get("from")
        if self.core.is_hub:
            with self._links_lock:
                linked = who in self.links
            if not linked:
                raise files.FilesError(f"{who} is not connected")
            self._file_targets[(who, seq)] = target
            self.files_request(who, seq)
            return
        if who != self.trusted_peer:
            raise files.FilesError(f"files copied on {who} would have to come "
                                   f"through {self.trusted_peer}, which does not "
                                   f"pass them on yet")

        def pull():
            try:
                self.files_pull(seq, target=target)
            except (files.FilesError, OSError) as e:
                self._log(f"files: could not fetch copy {seq}: {e}")
                target.failed(str(e))
        threading.Thread(target=pull, daemon=True, name="files-paste").start()

    def files_push(self, seq: int, progress=None) -> None:
        """A member sends its copy `seq` to the hub."""
        offer = self.file_offers.get(seq)
        if offer is None:
            raise files.FilesError("that copy is no longer offered")
        ch, hub = self._files_channel("push", seq)
        rec, track = self._files_track("out", hub)

        def both(done, total):
            track(done, total)
            if progress:
                progress(done, total)
        try:
            with self.reading_as():
                sent = files.send_over(ch, offer, seq, both, stopped=lambda: self._stop)
        except (files.FilesError, OSError) as e:
            self._files_done(rec, False, why=str(e))
            raise
        finally:
            ch.close(flush=1.0)
        self._files_done(rec, True, items=len(sent.items))
        self._files_sent(sent, offer, hub)

    def _files_push_quietly(self, seq) -> None:
        try:
            self.files_push(seq)
        except (files.FilesError, OSError) as e:
            self._log(f"files: could not send copy {seq}: {e}")

    # ----------------------------------------------------------- moved windows
    # docs/moving-windows.md. The window's program stays where it is; the
    # window is shown, and driven, on the other computer. The pictures travel
    # on a connection of their own, like a file copy.
    #
    # Only the hub listens, so the member always dials - whichever way the
    # window is going. When the window lives on the HUB, the hub asks the
    # member over the link to dial in and be shown it ("wopen"); when it lives
    # on a member, that member dials in and offers it.

    # ------------------------------------------------------ what is on
    def set_features(self, mode: str, on: dict) -> None:
        """What is on from now on, and the mode's limits (features.py). The
        one place anything changes when a switch or the mode does:

        - windows on another screen come home when moving them goes off, or
          when the limits get lower;
        - an image offered and never asked for is let go of;
        - dragging changes between drags, never during one, and the paste
          helper stays up only while it is on;
        - the other computers are told.
        """
        before = self.abilities()
        limits = features.LIMITS[mode]
        lower = limits.windows < self.limits.windows
        self.limits = limits
        moved, self.move_windows = self.move_windows, bool(on["move_windows"])
        if moved and (lower or not self.move_windows):
            self.bring_windows_home(None)
        self.copy_images = bool(on["copy_images"])
        if not self.copy_images:
            self.clip.forget_image()
        self.copy_signs = bool(on["copy_signs"])
        self.keyboard_sign = bool(on.get("keyboard_sign", False))
        with self._lock:
            self._drag_files_set = bool(on["drag_files"])
            if not self._drag_held:
                self._take_up_dragging()
            self._drag_follows()
        if self.abilities() != before:
            self._send(protocol.can(**self.abilities()))
            self._broadcast_group()

    def abilities(self) -> dict:
        """What the other computers are told this one will do."""
        return {"windows": self.window_can_move(), "dragging": self._drag_files_set}

    def _take_up_dragging(self) -> None:
        """Dragging as it was set, in force. Between drags, lock held."""
        self.drag_files = self._drag_files_set
        if not self.drag_files:
            self._show_picture(None)
        self._keep_helper()

    def _keep_helper(self, linked: bool = False) -> None:
        """Whether the paste helper stays up, asked each time something it
        is kept for changes: dragging, the signs, and - where it holds text
        and images as promises (Windows) - another computer being linked
        (`linked`: what changed is that). Not kept, it went 10 s after its
        last promise, and the next copy from over there waited for one to
        start: "Keep it while connected", in Full and Lite (the maintainer,
        2026-12-29). Where it holds only files (Linux), a link changes
        nothing. Under the links' lock, so a link coming and one going never
        tell it in the wrong order; keep() never waits."""
        keep = getattr(self.paste, "keep", None)
        if keep is None:
            return
        values = getattr(self.paste, "holds_values", None)
        values = values is not None and values()
        if linked and not values:
            return
        with self._links_lock:
            keep(self.drag_files
                 or ((self.copy_signs or self.keyboard_sign) and self.sign_needs_helper)
                 or (values and bool(self.links)))

    def _heard_can(self, who: str, msg: dict) -> None:
        """A computer linked to this one says what it will do from now on."""
        self.window_peers[who] = bool(msg.get("windows"))
        with self._lock:
            self.core.set_dragging(who, msg.get("dragging") is not False)
        self._broadcast_group()             # the hub: so everyone knows it

    def _windows_full(self) -> str:
        """Why one more window cannot be moved, or "" if it can."""
        most = self.limits.windows
        if len(self.windows_away) < most:
            return ""
        if most == 1:
            return "a window is already moved, and Lite mode moves one at a time"
        return (f"{most} windows are already on another screen, "
                f"which is as many as Nishro Link will move at once")

    def window_can_move(self) -> bool:
        """Is this computer willing and able to move windows either way?"""
        return bool(self.move_windows and self.serve_window and self.window_sides)

    def move_window_to(self, who: str, which) -> str:
        """Start showing one of OUR windows on `who`'s screen. "" if it is on
        its way, else why not."""
        if not self.move_windows:
            return "moving windows is switched off on this computer"
        if not self.serve_window or "home" not in self.window_sides:
            return "this computer cannot move its own windows"
        with self._links_lock:
            there = who in self.links
        if not there and who != self.trusted_peer:
            return f"{who} is not connected"
        if not self._peer_moves_windows(who):
            return (f"{who} cannot show a window from here - switch it on there, "
                    f"or update Nishro Link there")
        full = self._windows_full()
        if full:
            return full
        which_id = str(which)
        mine = f"{self.core.node}:{which_id}"
        if mine in self.windows_away:
            # The tray asks for "the window in front", and a moved window is
            # still one to Windows; the window's own part refuses as well.
            there = self.windows_away[mine].get("who") or "another screen"
            return f"that window is already on {there}"
        if self.core.is_hub:
            # We listen, so they must dial us: ask over the link.
            self._send({"t": "wopen", "id": which_id, "to": who,
                        "from": self.core.node})
            return ""
        threading.Thread(target=self._window_out, args=(which_id, True),
                         daemon=True, name="window-lend").start()
        return ""

    def _peer_moves_windows(self, who: str) -> bool:
        return bool(self.window_peers.get(who))

    def bring_windows_home(self, who: str = None, tell: bool = True) -> int:
        """Bring every moved window back (R5, R6). How many there were.

        `tell` says whether to ask the other computer to do the same. It is
        False when we are HANDLING such a request: answering `whome` with
        another `whome` made the two computers bounce it between them for
        ever. Measured: one "Bring windows home" became 28,451 messages in
        three seconds, and the flood closed the channel of every window moved
        afterwards - the second send from the tray simply never arrived.
        """
        keys = [k for k, s in list(self.windows_away.items())
                if who is None or s.get("who") == who]
        for key in keys:
            ch = self.windows_away.get(key, {}).get("ch")
            if ch is not None:
                try:
                    ch.close()        # the session on the other side ends, and
                except Exception:     # the window comes home at both ends
                    pass
            self.windows_away.pop(key, None)
        if tell and (who is None or self._peer_moves_windows(who)):
            self._send({"t": "whome", "to": who} if who else {"t": "whome"})
        return len(keys)

    def _window_serve(self, ch, who: str, want: dict) -> None:
        """Our end of a window connection, whichever way the window is going.

        `mine` in the ask means the window belongs to whoever dialled, so we
        are the one showing it; without it, they want to be shown one of ours.
        """
        which = str(want.get("id") or "")
        theirs = bool(want.get("mine"))
        kind = "show" if theirs else "lend"
        whose = who if theirs else self.core.node
        self._window_run(ch, kind, which, whose, who)

    def _window_run(self, ch, kind: str, which: str, whose: str,
                    with_whom: str) -> None:
        """Hand one window to the part of Nishro Link that has a screen, and
        keep it in the list while it is away."""
        key = f"{whose}:{which}"
        if (kind == "show" and key not in self.windows_away
                and self.limits.windows < winmove.MOST_AWAY):
            # Theirs counts here too where the limit is low: a frame costs
            # this computer as much as lending one does. Theirs to say why.
            full = self._windows_full()
            if full:
                self._log(f"a window from {whose} was not shown: {full}")
                winmove.refuse(ch, full)
                return
        # The SAME window can go again as soon as it is home, so two runs
        # share a key: the one finishing and the one starting. Each run
        # therefore carries a mark of its own, and only ever forgets its own
        # entry. Without it the finishing run's tidying up deleted the new
        # run's record - the window was away with nothing saying so, and
        # bringing it home then found nothing to bring. That is what the
        # maintainer saw as the second send from the tray doing nothing.
        mark = object()
        self.windows_away[key] = {"who": with_whom, "mine": kind == "lend",
                                  "ch": ch, "mark": mark}
        try:
            if not self.serve_window:
                ch.send(winmove.pack({"t": "gone", "why": winmove.FAILED}))
                return
            why = self.serve_window(ch, kind, which, whose,
                                    notes=lambda d: self._window_note(key, mark, d))
            if why:
                self._log(f"the window could not be shown: {why}")
                self.window_trouble = {"device": with_whom, "why": why,
                                       "when": time.time()}
                # Tell the OTHER computer, while there is still a channel to
                # tell it on. Otherwise all it ever learns is that a socket
                # went away, which it reports as a WinError to someone who
                # would much rather be told "nobody is signed in on aio".
                # No echo is possible: when the reason came from over there,
                # the relay has already closed this channel and the send
                # quietly fails.
                try:
                    ch.send(winmove.cannot(why))
                except Exception:
                    pass
            else:
                self._log(f"the window is back on its own screen ({whose})")
                self.window_trouble = None     # it went, and came home
        except (winmove.ChannelError, OSError) as e:
            self._log(f"the window shared with {with_whom} ended: {e}")
            self.window_trouble = {"device": with_whom, "why": str(e),
                                   "when": time.time()}
        except Exception as e:
            self._log(f"the window shared with {with_whom} went wrong: {e!r}")
        finally:
            if self.windows_away.get(key, {}).get("mark") is mark:
                self.windows_away.pop(key, None)
            try:
                ch.close()
            except Exception:
                pass

    # How long a frame counts as "in front" after it lost the keyboard: a
    # click on the tray takes the keyboard from it before the menu opens.
    FRONT_GRACE_S = 5.0

    def _window_note(self, key, mark, what: dict) -> None:
        """What the relay saw of one window: its title, or its frame (here)
        gaining or losing the keyboard. Only for this run of it - a window
        sent again has a mark of its own."""
        entry = self.windows_away.get(key)
        if entry is None or entry.get("mark") is not mark:
            return
        if "title" in what:
            entry["title"] = str(what["title"])[:120]
        if "focus" in what:
            now = time.monotonic()
            if what["focus"]:
                entry["focused"], entry["blurred"] = now, None
            else:
                entry["blurred"] = now

    def frame_in_front(self):
        """The window whose frame here had the keyboard last - still has it,
        or lost it a moment ago (FRONT_GRACE_S) - or None. Ours never: a
        window of ours that is away is hidden here, not in a frame."""
        best, now = None, time.monotonic()
        for key, s in list(self.windows_away.items()):
            focused, blurred = s.get("focused"), s.get("blurred")
            if s.get("mine") or not focused:
                continue
            if blurred is not None and now - blurred > self.FRONT_GRACE_S:
                continue
            if best is None or focused > best[1]:
                best = (key, focused)
        return best[0] if best else None

    def bring_window_home(self, key: str) -> bool:
        """Bring ONE window back where it belongs (docs/moving-windows.md
        9.3): from here, a frame goes back to its own computer; one of ours
        comes home. Its channel is closed, so both ends finish it - and
        nothing is said to the other computer about the rest, which stay
        where they are. False if there was no such window."""
        entry = self.windows_away.pop(str(key), None)
        if entry is None:
            return False
        ch = entry.get("ch")
        if ch is not None:
            try:
                ch.close()
            except Exception:
                pass
        return True

    def _window_out(self, which: str, mine: bool, whose: str = None) -> None:
        """A member dialling the hub for one window."""
        try:
            ch, hub = self._window_channel(which, mine=mine)
        except (winmove.ChannelError, OSError) as e:
            self._log(f"could not move a window with {self.trusted_peer}: {e}")
            return
        kind = "lend" if mine else "show"
        self._window_run(ch, kind, which, whose or (self.core.node if mine else hub),
                         hub)

    def _window_channel(self, which: str, mine: bool):
        """A member's connection to the hub for one window, proved both ways
        and sealed like the link itself."""
        hub = self.trusted_peer
        with self._links_lock:
            link = self.links.get(hub)
        if link is None or not isinstance(link.addr, tuple):
            raise winmove.ChannelError("not connected")
        sock = socket.create_connection(link.addr, timeout=self.WINDOW_DIAL_S)
        # The five seconds were for CONNECTING. Left on the socket they
        # become a read timeout, and a moved window that nobody is touching
        # sends nothing for far longer than that - so every window came home
        # after exactly five seconds, looking for all the world as though
        # the other computer had let go. A window channel waits as long as
        # it takes; that the other end is still there is the link's business,
        # and the end of this one is seen as the end of the connection.
        sock.settimeout(None)
        ch = protocol.LineChannel(sock)
        try:
            greet = ch.recv()
            if not greet or greet.get("t") != "auth" or not greet.get("dh"):
                raise winmove.ChannelError(
                    (greet or {}).get("msg") or "no answer from the hub")
            if greet.get("node") != hub:
                raise winmove.ChannelError(f"{link.addr[0]} is not {hub} any more")
            mine_chal = protocol.nonce()
            dh_priv, dh_pub = secure.keypair()
            bind = f"{greet['dh']}|{dh_pub}"
            k = self._key_for(greet.get("id"))
            ch.send(protocol.hello(
                self.core.node, [], None,
                proof=protocol.proof(k, greet["nonce"], self.core.node, hub, bind),
                chal=mine_chal, dev_id=self.device_id, version=self.version,
                dh=dh_pub, window={"id": str(which), "mine": bool(mine)}))
            reply = ch.recv()
            if not reply or reply.get("t") != "window_ok":
                raise winmove.ChannelError(
                    (reply or {}).get("msg") or "the hub refused")
            if not protocol.verify(k, mine_chal, hub, self.core.node,
                                   reply.get("proof", ""), bind):
                raise winmove.ChannelError(
                    f"{hub} could not prove it knows the password")
            sealer, opener = secure.session(secure.shared(dh_priv, greet["dh"]), k,
                                            greet["nonce"], mine_chal, "dialer")
            ch.seal(sealer, opener)
            raw, rest = ch.detach()
            return winmove.BinChannel(raw, sealer, opener, rest), hub
        except Exception:
            ch.close()
            raise

    def _window_dial_out(self, which: str) -> str:
        """A member lending one of its windows to the hub."""
        threading.Thread(target=self._window_lend_quietly, args=(which,),
                         daemon=True, name="window-lend").start()
        return ""

    def _window_lend_quietly(self, which: str) -> None:
        try:
            ch, hub = self._window_channel(which, mine=True)
        except (winmove.ChannelError, OSError) as e:
            self._log(f"could not show our window on {self.trusted_peer}: {e}")
            return
        self._window_lend(ch, which, hub)

    def _window_show_quietly(self, which: str, whose: str) -> None:
        """A member asked by the hub to come and be shown the hub's window."""
        try:
            ch, hub = self._window_channel(which, mine=False)
        except (winmove.ChannelError, OSError) as e:
            self._log(f"could not show {whose}'s window here: {e}")
            return
        self._window_show(ch, which, whose or hub)

    def _key_for(self, hub_id) -> str:
        """The key this device's password proves to a hub with that ID."""
        return pairing.key(self.pin, hub_id)

    def _type_text(self, s: str) -> None:
        text = getattr(self.injector, "text", None)
        if text is None:
            # This injector cannot type characters (uinput on Linux sends
            # keys only). Raising makes the composer play the key instead,
            # so nothing is lost - P4.
            raise OSError("this computer cannot type characters")
        text(s)

    def _bangla_mode(self, on: bool) -> None:
        self.typing_bangla = bool(on)
        self._log_async("typing from other computers: "
                        + ("Bangla (F12 for English)" if on
                           else "English (F12 for Bangla)"))
        self._event("typing", bangla=bool(on))

    def _log_async_safe(self, message: str) -> None:
        try:
            self._log_async(message)
        except Exception:
            pass

    def _event(self, kind: str, **info) -> None:
        cb = self.on_event
        if cb is not None:
            try:
                cb(kind, info)
            except Exception as e:
                self._log_async(f"event {kind} not delivered: {e!r}")

    def _dial_state(self, phase: str, reason: str = None, detail=None) -> None:
        self.dial = {"phase": phase, "reason": reason, "detail": detail,
                     "target": self.peer_name or self.peer_addr,
                     "attempts": self.backoff.failures, "since": time.time()}

    def _start_responder(self) -> None:
        from . import discovery
        r = discovery.Responder(self.port, self.identity, log=self._log_async)
        self.responder = r if r.start() else None

    def find(self, q: str = "*") -> list:
        """Devices on this network answering to `q`. Blocks for about a second."""
        from . import discovery
        hints = [h for h in (self.peer_addr, *self.discover_hints) if h]
        r = self.responder
        if r is not None:
            # From port 8770, so answers come back to 8770 - see discovery.py.
            return r.ask(q, self.port, self.device_id, hints=hints,
                         broadcast=self.discover_broadcast)
        return discovery.find(q, self.port, my_id=self.device_id, hints=hints,
                              broadcast=self.discover_broadcast)

    def reconfigure(self, hub=KEEP, peer_addr=KEEP, port=KEEP, pin=KEEP,
                    peer_name=KEEP, peer_id=KEEP, joining=KEEP) -> None:
        """Apply new connection settings now, not on the next restart.

        Drops whatever is in progress and lets run() pick the right loop again.

        KEEP, not None, means "leave this alone": None is a value callers need to
        SET. Forgetting a device is exactly "peer_addr = None", and with None as
        the sentinel that call did nothing at all - the config said nothing was
        paired while the node carried on believing it was.
        """
        if pin is not KEEP:
            self.pin = pairing.normalise(pin)
        if joining is not KEEP:
            self.joining = bool(joining)
        if peer_addr is not KEEP:
            self.peer_addr = peer_addr or None
        if peer_name is not KEEP:
            self.peer_name = peer_name or None
        if peer_id is not KEEP:
            self.peer_id = peer_id or None
        if port is not KEEP and port and int(port) != self.port:
            self.port = int(port)
            if self.responder is not None:     # answer on the new port too
                self.responder.stop()
                self._start_responder()
        if hub is not KEEP:
            self.core.set_hub(bool(hub))
        self._reconfig = True
        self.backoff.reset()
        self.blocked = None                # a new pairing deserves a new try
        self.dial = {"phase": "idle"}
        self._close_links()
        srv = self._srv_sock
        if srv is not None:
            try:
                srv.close()              # breaks accept() out of its timeout
            except OSError:
                pass
        self._log_async(
            f"reconfigured: {'listening' if self.core.is_hub else 'dialling ' + str(self.peer_addr)}"
            f" on port {self.port}")

    def set_enabled(self, on: bool) -> None:
        """Turn linking on or off without exiting.

        Off means: drop the peer, forget the baton, un-suppress everything, and
        stop dialling or accepting. The process stays up so its UI and its log
        stay up with it.
        """
        on = bool(on)
        if on == self.enabled:
            return
        self.enabled = on
        if on:
            self.blocked = None            # switching it on again means "try again"
        self._log_async(f"linking {'enabled' if on else 'DISABLED'}")
        if not on:
            self._close_links()          # the read loops notice and clean up
            self._act(self.core.link_lost)

    def reconnect(self) -> int:
        """Every link dropped and made again, and the paste helper started
        fresh - here, and at the other end of each link, which is told
        first (protocol.reconnect) - as a restart of Nishro Link would,
        with it left running. A computer older than this only sees its link
        drop, and links again. The one that dials does so at once: after a
        link that held, Backoff's first try waits nothing.

        Asked for (2027-01-01): "a feature to reset connection with
        connected devices for both devices", after the AIO's clipboard had
        stuck until its service was restarted - which a link dropped alone
        would not have cleared (PasteBroker.fresh does). Never waits: the
        links close on a thread of their own, each given a second for the
        word to go first. Returns how many links there were."""
        with self._links_lock:
            chans = [l.ch for l in self.links.values()]
        for ch in chans:
            try:
                ch.send(protocol.reconnect())
            except Exception:
                pass                    # going already: it drops all the same
        self._log_async(f"reconnect: {len(chans)} link(s) dropped, to connect again")
        if self.paste is not None:
            self.paste.fresh("Reconnect was chosen here")
        def close_them():
            for ch in chans:
                ch.close(flush=1.0)
        if chans:
            threading.Thread(target=close_them, daemon=True, name="reconnect").start()
        return len(chans)

    def _reconnect_asked(self, name: str, ch) -> None:
        """Reconnect was chosen on `name` (reconnect): this end of the link
        goes too - so it links again at once, whichever end dials - and the
        paste helper here starts fresh, as it does there. On that link's
        reader; nothing here waits."""
        self._log_async(f"reconnect: {name} asked for it - connecting again")
        if self.paste is not None:
            self.paste.fresh(f"{name} chose Reconnect")
        ch.close()

    def stop(self) -> None:
        self._stop = True
        if self.responder is not None:
            self.responder.stop()
        try:
            self.capture.stop()
        except Exception:
            pass
        self.capture.set_suppress(False, False)   # never exit leaving input dead

    # -------------------------------------------------- capture sink (P1!)
    # These run on the capture's hook thread. Nothing here may block: no
    # sendall, no print, no clipboard, no config write. See P1.
    def on_pointer(self, x, y, dx, dy):
        self._own_moved = True              # a flag: safe on the hook thread
        self._act(self.core.local_pointer, self.core.local_screen(), x, y, dx, dy)
        if self._picture_from is not None and self.picture_at is not None:
            # Another computer's drag pictured here, and this computer's own
            # mouse moving it: the picture follows it as it follows one moved
            # from over there (_inject).
            with self._lock:
                spot = (None if self.core.cursor_is_remote()
                        else (self.core.cursor.x, self.core.cursor.y))
            if spot is not None:
                self._picture_moved(*spot)

    def on_motion(self, dx, dy):
        self._own_moved = True              # held off the desktop, or left with it
        self._act(self.core.local_motion, dx, dy)
        if self._pin is not None:
            # The mice are with the desktop, which has moved the pointer too:
            # back onto the pad. Each time a pixel apart - the same place
            # twice is no movement at all to the kernel, which drops it.
            with self._lock:
                pin = self._pin
                if pin is not None:
                    self._pin_flip ^= 1
                    self._inject(("move_abs", pin[0], pin[1] + self._pin_flip))

    def on_button(self, name, down):
        if down:
            self.typing.interrupted()       # a flag: safe on the hook thread
        with self._lock:
            if name == "left":
                if down:
                    # A drag of files from here can begin only where this
                    # desktop saw the button go down - not with a press sent
                    # to another computer, which raised this one's pad for
                    # every click made over there.
                    self._left_home = not self.core.suppress_mouse() or self._pin is not None
                self._left_held = bool(down)
            self._act(self.core.local_button, name, down)
            if name == "left" and not down:
                if self._owed == "parked":
                    # Dragged from here with this computer's own mouse, let go
                    # of over there: the release went there and the desktop
                    # here never saw it (Windows takes it from it), so it is
                    # played here - onto the pad (_play_owed).
                    self._play_owed(("button", "left", False))
                self._left_home = False
                if self._picture_from is not None:
                    # Another computer's drag pictured here, and the mouse
                    # driving let go: over, whatever that computer says next.
                    self._picture_gone(self._picture_from)

    def on_wheel(self, dx, dy):
        self._act(self.core.local_wheel, dx, dy)

    def on_held(self, on, x=None, y=None):
        """The injector: a game holds the pointer here now, or let it go
        (NodeCore.local_held). From the desk agent's relay, never a hook."""
        self._act(self.core.local_held, bool(on), x, y)

    def on_hotkey(self, name):
        """A shortcut of ours was pressed, on this computer's keyboard: the
        capture has kept it from the programs. From a hook or a capture
        thread, so all it does is start a thread (P1)."""
        if name == "game":
            threading.Thread(target=self.toggle_game, daemon=True).start()

    def on_key(self, code, down):
        if down:
            self.typing.interrupted()       # this computer's own keyboard
        if code == KEY_ESC and self._esc_stops_a_drag(down):
            return
        self._act(self.core.local_key, code, down)
        with self._lock:
            # Typed into this computer's programs: a press with the pointer
            # here stays here (local_key), and a release ends whatever its
            # press began, wherever that went.
            if not down or not self.core.cursor_is_remote():
                self._sign_key(code, int(down))

    def on_caps(self, on):
        """This computer's Caps Lock, as read now (caps_read, or the desk
        agent's word): the group's is kept one (NodeCore.local_caps), and
        Bangla typing takes it, as it changes with no key passing there too."""
        if on is None or on == self._caps_seen:
            return
        self._caps_seen = on
        self.typing.caps_is(on)
        self._act(self.core.local_caps, on)

    def on_failsafe(self):
        self._act(self.core.local_failsafe)
        with self._lock:
            self._cancel_drag("the failsafe", esc=False)
        self._log_async("failsafe - control released, local input restored")

    def _esc_stops_a_drag(self, value) -> bool:
        """Esc while files dragged from here are over another computer stops
        the drag, as Esc stops any drag. This computer's own keyboard, its
        drag over there (whichever mouse made it): kept from going over too,
        being that drag's Esc. Another computer's drag pictured here, this
        computer's pointer: told to that computer, and left to this desktop
        as well. True if it was the drag's to keep."""
        with self._lock:
            if not value:
                eaten, self._esc_eaten = self._esc_eaten, False
                return eaten                   # its release with its press
            if value != 1:
                return self._esc_eaten         # the repeats of one kept
            if self._drag_held and self.core.cursor_is_remote():
                self._esc_eaten = True
                self._cancel_drag("Esc")
                return True
            if self._picture_from is not None and not self.core.cursor_is_remote():
                who = self._picture_from
                self._send({"t": "fstop", "to": who})
                self._picture_gone(who)
        return False

    # --------------------------------------------------------- the machinery
    def _act(self, fn, *args) -> None:
        """Run a NodeCore method and carry out whatever it asked for.

        The lock spans the call AND the effects, so injected key-ups cannot be
        reordered against a concurrent handover - that is how a modifier gets
        stuck down.
        """
        with self._lock:
            try:
                a = fn(*args)
            except Exception as e:                      # P4: never eat input
                self._log_async(f"core error (ignored): {e!r}")
                return
            self._apply(a)
            self._sync_suppression()

    def _drag_now(self):
        """(held, how): a drag possible here now - our own mouse's left
        button down where this desktop saw it go down ("parked": this
        computer parks its pointer while it drives another), or pressed here
        for the computer driving this one ("pointer")."""
        if self._left_held and self._left_home:
            return True, "parked"
        if self.core.pressed_here_for_another("left"):
            return True, "pointer"
        return False, None

    def _drag_follows(self, a: Actions = None) -> None:
        """The drag's life, read again after anything that may change it.
        Lock held; flags and messages only, never a wait.

        Begun: nothing is known of it yet. Over the edge: the drop pad is up
        to catch it - for our own mouse where this computer parks its
        pointer, for another's where the pointer was left - and the computer
        the pointer is on pictures it once the pad has said what it is
        (_picture_follows). Home again, still held: the pad goes at once, or
        it would catch the drop meant for this screen, and the picture with
        it. Let go of - anywhere, however - it is over: the picture goes that
        moment ("i released mouse button still while hovering on laptop it
        showed the dragging scene!" - it used to wait for the pad's word,
        which never came once the pad had gone first), the pad a moment
        later, for the drop that release is making, and the drop goes to the
        computer the pointer was on then (drop_news); let go of here,
        stopped, or abandoned, nowhere.

        On Linux, with this computer's own mouse, the drag waits at the edge
        until its pad is up (_gate_moves, _gate_shut): only then may the
        mice be left with the desktop, and a release over there before that
        was lost to it - the drag stayed stuck here until the next click."""
        held, how = self._drag_now()
        remote = self.core.cursor_is_remote()
        if held and not self._drag_held:
            self._drag_begun(how)
        elif not held and self._drag_held:
            self._drag_over(remote)
        if self.drag_files:
            self._drag_by_pad(a, held, how, remote)
        else:
            # Files are not dragged from here: no pad is coming to catch a
            # drag that left, so it must not leave - and nobody can tell a
            # drag of files from anything else done with the button held, so
            # the pointer stays here until it comes up. With our own mouse
            # that is this; the one driving us keeps it here itself
            # (NodeCore._advance). Only skipping the pad would bring the
            # stuck drag back: the button let go of over there, and this
            # desktop still waiting for it.
            self.core.crossing_held = held and how == "parked" and not remote
        # Last: what this drag put up has been taken down the way it went up.
        if not held and self.drag_files != self._drag_files_set:
            self._take_up_dragging()

    def _drag_by_pad(self, a, held: bool, how, remote: bool) -> None:
        """_drag_follows, where files can be dragged from here."""
        gated = held and how == "parked" and self.pad_pins
        if gated and not remote:
            self._gate_moves(a)
        else:
            self._gate_at = None
        want = None
        if held and remote:
            want = how
        elif gated and self._gate_at is not None:
            want = "parked"                     # up under it, where it waits
        if want != self._pad_on:
            if want is None:
                self._pad_down(linger=not held)     # still held: it came home
            else:
                self._pad_up(want)
        self._pin_follows(held, how, remote)
        self.core.crossing_held = gated and not remote and self._gate_shut()
        self._picture_follows()

    def _drag_begun(self, how: str) -> None:
        self._drag_held, self._drag_how = True, how
        self._cancelled = self._dropped = False
        self.dragging = self._drag_info = None
        self._pad_asked = None
        self._owed = False
        self._gate_at = self._gate_until = None
        self._gate_gave_up = False

    def _drag_over(self, remote: bool) -> None:
        """Let go of. Where its drop goes, and the release this desktop is
        still owed: one it never sees itself - the driving computer's, or on
        Windows our own mouse's, which went over there with the pointer."""
        self._drag_held = False
        self.dragging = self._drag_info = None
        self._gate_at = self._gate_until = None
        # Over the edge as it ended - its pad still up (a handover may have
        # just brought the pointer home) - or not at all.
        if not (remote or self._pad_on is not None):
            return
        if remote and self._pad_asked is not None and not (self._cancelled or self._dropped):
            self._drop_to = self.core.layout.get(self.core.cursor.screen).owner
            self._drop_gen = self._pad_asked
            self._drop_until = time.monotonic() + DROP_WAIT_S
        if self._drag_how == "pointer":
            self._owed = "pointer"              # played as it comes (_apply)
        elif not self.pad_pins:
            self._owed = "parked"               # played by on_button
        if self._owed:
            self._owed_gen, self._owed_spot = self._pad_asked, self._pad_spot

    def _gate_moves(self, a) -> None:
        """Linux, our own mouse's drag, still on this screen: where it waits
        at the edge. Pushed against an edge with another computer behind it
        (kept there by NodeCore.crossing_held): waiting there, and its pad
        comes up under it. Gone back in from there: not leaving after all."""
        if a is not None and a.held_at_edge:
            if self._gate_at is None:
                self._gate_until = time.monotonic() + GATE_MOST_S
            self._gate_at = (self.core.cursor.x, self.core.cursor.y)
        elif self._gate_at is not None:
            gx, gy = self._gate_at
            if abs(self.core.cursor.x - gx) + abs(self.core.cursor.y - gy) > GATE_BAND:
                self._gate_at = self._gate_until = None

    def _gate_shut(self) -> bool:
        """Kept on this screen for now? Until its pad is up - if one can come
        at all, and for GATE_MOST_S at most (_drag_timeouts)."""
        if self._gate_gave_up or not self._pad_possible():
            return False
        return not (self._pad_on is not None and self._pad_asked is not None
                    and self._pad_ready_gen == self._pad_asked)

    def _pad_possible(self) -> bool:
        ready = getattr(self.paste, "ready", None)
        return bool(ready and ready())

    def _pad_up(self, want: str) -> None:
        if self.paste is None:
            return
        self._pad_gen += 1
        self._pad_on, self._pad_asked = want, self._pad_gen
        self._pad_spot = self._pad_place(want) if self.pad_pins else None
        self.paste.pad(True, want, self._pad_spot, gen=self._pad_gen)
        self._log_async(f"files: a button held over the edge - the drop pad asked up ({want})")

    def _pad_down(self, linger: bool) -> None:
        """Let go of: down a moment later, for the drop that release makes.
        Come home with it still held: down at once."""
        self._pad_on = None
        if self.paste is not None:
            self.paste.pad(False, linger=linger, gen=self._pad_gen)

    def _pad_place(self, want: str):
        """Where the pad stands and the pointer is put, in this screen's
        pixels (pad_pins): where the pointer was left - by this computer's
        own mouse as it went over (home), or where the one driving this put
        it last - and kept PIN_MARGIN inside the screen, off its edges and
        corners, where the desktop keeps things of its own."""
        s = self.core.layout.get(self.core.layout.mine()[0])
        if want == "pointer" and self._abs_at is not None:
            x, y = self._abs_at
        else:
            _, x, y = self.core.home
        m = PIN_MARGIN
        return (min(max(int(x), m), max(m, s.w - 1 - m)),
                min(max(int(y), m), max(m, s.h - 1 - m)))

    def _pin_follows(self, held: bool, how, remote: bool) -> None:
        """Linux, our own mouse's drag over there, its pad up: the pointer
        here is held on the pad (on_motion) and the mice are left with the
        desktop (_sync_suppression), so that letting go is seen here and
        drops the files on the pad."""
        want = (held and how == "parked" and self.pad_pins and remote
                and self._pad_on is not None and self._pad_spot is not None
                and self._pad_asked == self._pad_ready_gen)
        if want and self._pin is None:
            self._pin = self._pad_spot
            x, y = self._pin
            self._inject(("move_abs", x, y + 1))   # a change, or it is no movement
            self._inject(("move_abs", x, y))
            self._log_async(f"files: the drop pad is up - the pointer held on it at "
                            f"{x},{y}, the mouse left with the desktop until it is let go")
        elif not want:
            self._pin = None

    def pad_ready(self, gen=None) -> None:
        """The pad says it is up (paste_win, dragpic_gtk). What waited for it
        goes on: a release owed to it is played onto it; a drag kept at the
        edge may go over (Linux); over there the pointer is put on it - the
        pad cannot come to the pointer, which Wayland shows nobody - and, for
        this computer's own mouse, held there while the mice are left with
        the desktop (_pin_follows): while they were taken the desktop never
        saw the button come up, and the drag stayed stuck here ("not in
        reverse"). A showing that is not this drag's changes nothing else."""
        with self._lock:
            if gen is None:
                gen = self._pad_gen             # a helper that does not number them
            if self._held_back and gen == self._held_for:
                self._flush_held(stopped=False)
            if gen != self._pad_asked or gen <= self._pad_ready_gen:
                return
            self._pad_ready_gen = gen
            if self._pad_on == "pointer" and self.pad_pins and self._pad_spot is not None:
                x, y = self._pad_spot
                self._inject(("move_abs", x, y + 1))
                self._inject(("move_abs", x, y))
                self._log_async(f"files: the drop pad is up - the pointer put on it at {x},{y}")
            elif self._pad_on == "parked" and not self.core.cursor_is_remote():
                self._log_async("files: the drop pad is up at the edge - the drag may go over")
            self._drag_follows()
            self._sync_suppression()

    def _play_owed(self, what) -> None:
        """The release this desktop is owed for a drag that went over the
        edge: played onto the pad and nowhere else - a release with nothing
        under the pointer to take it drops the files wherever that is. The
        pad up: now. Coming: when it says so (pad_ready), and whatever was to
        be played here after it waits with it, in order. None to be had, or
        none within PAD_WAIT_S: the drag is stopped first, with Esc."""
        self._owed = False
        gen = self._owed_gen
        if gen is not None and gen == self._pad_ready_gen:
            self._inject(what)
            return
        self._held_back = [what]
        self._held_for, self._held_spot = gen, self._owed_spot
        self._held_until = time.monotonic() + PAD_WAIT_S
        if gen is None:
            self._flush_held(stopped=True)

    def _flush_held(self, stopped: bool) -> None:
        held, self._held_back = self._held_back, []
        self._held_for = self._held_until = None
        if not held:
            return
        if stopped:
            self._log_async("files: no drop pad to let go on - the drag was stopped "
                            "with Esc first")
            self._inject(("key", KEY_ESC, 1))
            self._inject(("key", KEY_ESC, 0))
        elif self.pad_pins and self._held_spot is not None:
            # Onto the pad first: the desktop looks again at what is under
            # the pointer only when it moves.
            x, y = self._held_spot
            self._inject(("move_abs", x, y + 1))
            self._inject(("move_abs", x, y))
        for what in held:
            self._inject(what)

    def _cancel_drag(self, why, esc: bool = True) -> None:
        """Stop the drag in progress: it lands nowhere. Lock held. With
        `esc` it ends here at once too, as Esc ends a drag - played into
        this desktop, where the drag is."""
        if not self._drag_held or self._cancelled:
            return
        self._cancelled = True
        if why:
            self._log_async(f"files: the drag was stopped ({why}) - nothing is sent")
        if esc:
            self._inject(("key", KEY_ESC, 1))
            self._inject(("key", KEY_ESC, 0))
        self._picture_follows()

    def _drag_timeouts(self) -> None:
        """The heartbeat's: what waits for a pad does not wait for ever."""
        now = time.monotonic()
        if self._held_back and self._held_until is not None and now >= self._held_until:
            self._flush_held(stopped=True)
        if (self.core.crossing_held and self._gate_until is not None
                and now >= self._gate_until and not self._gate_gave_up):
            self._gate_gave_up = True
            self._log_async("files: the drop pad did not come up - the drag goes over "
                            "without it; let go of over there, it stays on this screen "
                            "until clicked or Esc")
            self._drag_follows()

    def drag_news(self, paths, gen=None) -> None:
        """The pad's news (paste.py): the files being dragged onto it, or none
        any more (None). Heard only from this drag's showing, and only while
        it is held: an older showing's word, or one that comes after the
        release, changes nothing."""
        info = _drag_info(paths) if paths else None
        with self._lock:
            if not self._drag_held or (gen is not None and gen != self._pad_asked):
                return
            self.dragging = list(paths) if paths else None
            self._drag_info = info
            self._picture_follows()

    def drop_news(self, paths, gen=None) -> bool:
        """The pad took a drop (paste.py): the files go to the computer the
        pointer was on when the button came up - decided then, not now, for
        it may have moved on since - once, for that drag's showing, and not
        long after. Dropped here, stopped or abandoned: nowhere. False if
        nothing was sent."""
        with self._lock:
            to = None
            if (self._drop_to and (gen is None or gen == self._drop_gen)
                    and time.monotonic() < self._drop_until):
                to = self._drop_to
            elif (self._drag_held and not (self._cancelled or self._dropped)
                  and self.core.cursor_is_remote()
                  and (gen is None or gen == self._pad_asked)):
                # Before its release has reached us: where the pointer is.
                to = self.core.layout.get(self.core.cursor.screen).owner
                self._dropped = True
                self._picture_follows()
            self._drop_to = None
        if not to or to == self.core.node:
            self._log("files: dropped here, not over another computer - nothing sent")
            return False
        return self.send_dropped(paths, to=to)

    def _picture_follows(self) -> None:
        """Files dragged from here, the pointer on another computer: that one
        shows them following its pointer, as a drag looks there
        (_picture_news) - and one the pointer has left stops, as does one
        whose drag is over or stopped, that moment. Asked for: "the source pc
        shows it but the destination pc should also show that". Lock held;
        messages only, never a wait."""
        want = None
        if (self._drag_held and self.dragging and not (self._cancelled or self._dropped)
                and self.core.cursor_is_remote()):
            screen = self.core.cursor.screen
            if screen in self.core.layout.names():
                owner = self.core.layout.get(screen).owner
                if owner and owner != self.core.node:
                    want = owner
        if want == self._picture_to:
            return
        if self._picture_to:
            self._send({"t": "fdrag", "to": self._picture_to, "on": False})
        if want:
            self._send(dict(self._drag_info or {}, t="fdrag", to=want, on=True))
        self._picture_to = want

    def _picture_news(self, msg: dict, who: str) -> None:
        """Files `who` is dragging, with the pointer here: their picture
        follows it - or no more. Letting go copies them into the folder
        (fdrop), whatever is under the pointer."""
        on = bool(msg.get("on"))
        with self._lock:
            if not on and self._picture_from != who:
                return                  # an older drag's, after a newer one began
            self._picture_from = who if on else None
            spot = (self.core.cursor.x, self.core.cursor.y) if on else None
        info = None
        if on:
            info = {"n": max(1, int(msg.get("n") or 1)), "who": who,
                    "names": [str(x)[:255] for x in (msg.get("names") or [])][:3],
                    "dirs": [bool(x) for x in (msg.get("dirs") or [])][:3]}
        self._show_picture(info)
        if spot is not None:
            self._picture_moved(*spot)

    def _picture_gone(self, who: str) -> None:
        """`who` dropped its files here, or its link went: no picture of its
        drag stays behind."""
        with self._lock:
            if who is None or self._picture_from != who:
                return
            self._picture_from = None
        self._show_picture(None)

    def _show_picture(self, info) -> None:
        show = self.picture
        if show is None or (info and not self.drag_files):
            return              # off: the files still come, unpictured
        try:
            show(info)
        except Exception as e:
            self._log_async(f"files: the picture of a drag could not be shown: {e!r}")

    def _picture_moved(self, x, y) -> None:
        """The pointer moved here while a drag's picture is up, and the
        picture cannot ask where it is: the latest spot goes to it from a
        thread of its own - never from the input path."""
        if self.picture_at is None or self._picture_from is None or not self.drag_files:
            return
        self._picture_spot = (int(x), int(y))
        self._picture_wake.set()
        if self._picture_thread is None:
            self._picture_thread = threading.Thread(target=self._picture_sender,
                                                    daemon=True, name="drag-picture")
            self._picture_thread.start()

    def _picture_sender(self) -> None:
        while not self._stop:
            self._picture_wake.wait(1.0)
            self._picture_wake.clear()
            spot, self._picture_spot = self._picture_spot, None
            if spot is not None and self._picture_from is not None:
                try:
                    self.picture_at(*spot)
                except Exception:
                    pass
                time.sleep(PICTURE_FRAME_S)

    def _apply(self, a: Actions) -> None:
        self._keyboard_moved()
        # Where the pointer went goes out first: a drag's picture told to the
        # computer it is now on must not get there before the pointer does.
        for msg in a.send:
            if msg.get("t") == "find":
                self._log_async(f"find the pointer: it is on {msg.get('s')} - "
                                f"asked it to show where")
            self._send(msg)                             # queued; never blocks
        if a.forced_release and self._drag_how == "pointer":
            self._cancel_drag(None, esc=False)      # let go of by us: it lands nowhere
        self._drag_follows(a)
        if self._picture_from is not None and self.core.cursor_is_remote():
            # Another computer's drag pictured here, and the pointer gone from
            # here: no picture of it stays behind, whatever that one says.
            self._picture_gone(self._picture_from)
        for what in a.inject:
            if self._held_back:
                self._held_back.append(what)    # behind a release waiting for its pad
            elif self._owed == "pointer" and what == ("button", "left", False):
                self._play_owed(what)
            else:
                self._inject(what)
        if self._owed == "pointer":
            self._owed = False                  # no release came with it: none owed
        if a.placement_changed and self.on_placement:
            try:
                self.on_placement([dict(b) for b in self.core.placement or []])
            except Exception as e:
                self._log_async(f"could not save the arrangement: {e!r}")

    def arrange(self, boxes):
        """Rearrange from the window. Returns an error to show, or None.

        Checked before it goes through _act, which - rightly, for input - logs
        and swallows any error. A refusal here needs to reach the person who
        dragged the boxes, not the log.
        """
        with self._lock:
            try:
                self.core.check_arrangement(boxes)
            except ValueError as e:
                return f"that arrangement does not work: {e}"
        if not self.core.is_hub and not self.connected():
            return ("not connected - the arrangement is kept by the machine this "
                    "one connects to, so connect first")
        self._act(self.core.arrange, boxes)
        return None

    def _put_already(self, x, y) -> bool:
        """The same position again, from the computer driving this one: the
        pointer is there already if this computer's own mice have not moved
        it since it was put there - and it is put again all the same once
        REPUT_AFTER_S has gone by, for what moves it unseen (a touchscreen,
        another program, the desktop itself).

        Noted in the AIO's check of #46 (2026-12-24): pushing against an edge
        with nothing beyond, the driving computer sends the same position at
        every mouse report (NodeCore._advance). The kernel used to drop such
        a move; since every move of the Linux pointer counts, each one cost
        the desktop two frames. Only that stream is thinned: a handover, a
        lost link, the drop pad put the pointer whatever came before."""
        return ((x, y) == self._abs_at and not self._own_moved
                and time.monotonic() - self._abs_put_at < self.REPUT_AFTER_S)

    def _inject(self, what) -> None:
        kind = what[0]
        try:
            if kind == "move_abs":
                if what[3:] == (DRIVEN,) and self._put_already(what[1], what[2]):
                    return
                # Cleared before the move, so a frame of our own mice that
                # comes while it is put counts as moving it afterwards.
                self._own_moved = False
                self.injector.move_abs(what[1], what[2])
                self._abs_at = (what[1], what[2])
                self._abs_put_at = time.monotonic()
                if self._picture_from is not None:
                    self._picture_moved(what[1], what[2])
                # The capture measures real movement against where it last saw
                # the pointer, so it has to hear about the ones we make.
                note = getattr(self.capture, "note_injected", None)
                if note:
                    note(what[1], what[2])
            elif kind == "button":
                if what[2]:
                    self.typing.interrupted()   # the caret is somewhere else
                self.injector.button(what[1], what[2])
            elif kind == "key":
                self._sign_key(what[1], what[2])
                self.typing.key(what[1], what[2])
            elif kind == "wheel":
                self.injector.wheel(what[1], what[2])
            elif kind == "spotlight":
                show = getattr(self.injector, "spotlight", None)
                if show:
                    show(what[1], what[2])
                    self._log_async("find the pointer: showing it here")
            elif kind == "caps":
                keep = getattr(self.injector, "caps", None)
                if keep:
                    keep(what[1])
            elif kind == "move_rel":
                # A game's movement, as a mouse's own (Injector.move_rel); an
                # injector without it moves the pointer by as much.
                rel = getattr(self.injector, "move_rel", None)
                (rel or self.injector.move)(what[1], what[2])
            elif kind in ("game", "game_watch"):
                watch = getattr(self.injector, "game", None)
                if watch:
                    watch(bool(what[1]))
                if kind == "game":           # a switch: said, and shown
                    self._game_changed(bool(what[1]))
        except Exception as e:
            self._log_async(f"inject {kind} failed: {e!r}")

    def _sync_suppression(self) -> None:
        m, k = self.core.suppress_mouse(), self.core.suppress_keyboard()
        # The mice are left with the desktop while the pointer is held on a
        # drop pad (_pin_follows): opened before anything is taken, and taken
        # again only after anything is given back, so that a release cannot
        # fall between the two.
        opener = getattr(self.capture, "open_mice", None)
        open_ = self._pin is not None and opener is not None
        if open_ and not self._mice_open:
            opener(True)
            self._mice_open = True
        self.capture.set_suppress(m, k, not self.core.cursor_is_remote())
        raw = getattr(self.capture, "set_raw", None)
        if raw is not None:
            # A game holds the pointer we drive: the mouse's own counts
            # (capture_win reads them as raw input; Linux's are already).
            raw(self.core.game_held_there())
        if not open_ and self._mice_open:
            self._mice_open = False
            if opener is not None:
                opener(False)
        self._note(m, k)

    def _note(self, m: bool, k: bool) -> None:
        """Log who is driving, whenever that changes.

        Without this the only way to tell what the software thinks is happening
        is to infer it from where the pointer ended up - which is guesswork the
        moment a human touches a mouse at the same time.
        """
        state = (self.core.baton.holder, self.core.cursor.screen, m, k)
        if state == self._noted:
            return
        self._noted = state
        holder, screen, _, _ = state
        if holder not in (None, self.core.node) and not self.core.cursor_is_remote():
            self.on_driven()
        who = "us" if self.core.holds() else (holder or "nobody")
        self._log_async(f"baton={who} epoch={self.core.epoch} cursor={screen} "
                        f"suppress(mouse={int(m)},kbd={int(k)})")

    def _log_async(self, msg) -> None:
        """Queue a log line. Never blocks, never allocates a thread.

        Console I/O must stay off the hook thread: a selected console window
        (Windows QuickEdit) blocks print() indefinitely, and on the hook thread
        that freezes every mouse on the machine. Dropping a line under pressure
        is better than either blocking or drowning in threads."""
        try:
            self._log_q.put_nowait(msg)
        except queue.Full:
            pass

    def _log_worker(self) -> None:
        while not self._stop:
            try:
                msg = self._log_q.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                self._log(msg)
            except Exception:
                pass

    def _displays_every(self) -> float:
        """How long between looks at the monitors while they may be changing.
        On Linux each one runs a program, so it is the mode's to say; on
        Windows it costs nothing."""
        if sys.platform == "win32":
            return self.DISPLAYS_EVERY_S
        return max(self.DISPLAYS_EVERY_S, self.limits.displays_s)

    def _displays_next(self, now: float) -> float:
        """The wait to the next look: the usual one (_displays_every) with no
        signs to go by - Windows - or while a change may still be settling;
        otherwise the mode's quiet one, for whatever no sign shows."""
        if self.monitor_signs is None or now < self._settle_until:
            return self._displays_every()
        return self.limits.displays_quiet_s

    def _monitors_signed(self) -> bool:
        """Linux: a sign since the last check that the monitors may have
        changed (monitor_signs: the kernel's connectors, a change kept in the
        desktop's Settings). The first check is no sign; nor is one that
        fails."""
        signs = self.monitor_signs
        if signs is None:
            return False
        try:
            now = signs()
        except Exception:
            return False
        seen, self._signs_seen = self._signs_seen, now
        return seen is not None and now != seen

    def _watch_displays(self) -> None:
        """Notice a monitor plugged in or unplugged, and tell the group - and on
        Linux a new session, to put the pointer in step (_pointer_in_step).

        On Windows every few seconds: enumerating monitors is a millisecond,
        and nobody minds the arrangement taking three seconds to catch up
        with a cable. On Linux a look runs a program as the person (xrandr,
        through runuser), and each runuser wrote a session opened and closed
        to the journal - every three seconds, about 2,400 lines an hour (seen
        on the AIO, 2026-12-24). So there the monitors are asked when there
        is a sign of a change (_monitors_signed, small files read every
        DESKTOPS_EVERY_S): at once, though never sooner than the usual pace
        after the last look. At that pace for SETTLE_S after a sign - and
        after a desktop starts, or a look finds a change - as the desktop
        sets the new arrangement up; otherwise every displays_quiet_s, for
        whatever no sign shows (a command, another desktop's settings).

        The first look comes soon (STEP_AFTER_S): after an update, the
        pointer is put in step then. On Linux the wait is cut short when a
        person's desktop starts (_desktop_started, every DESKTOPS_EVERY_S).

        The monitors first, then the pointer on them: at boot nobody is
        logged in to ask, and the desktop was the kernel's first monitor - on
        two, the pointer was put in step on one monitor's size, somewhere
        else on the real desktop. While a session's monitors are waited for
        (_pointer_in_step), they are asked every MONITORS_RETRY_S.
        """
        due = time.monotonic() + self.STEP_AFTER_S
        checks = self.at_screen is not None or self.monitor_signs is not None
        between = self.DESKTOPS_EVERY_S if checks else float("inf")
        last = None                             # when they were last asked
        while not self._stop:
            time.sleep(max(0.0, min(due - time.monotonic(), between)))
            started = self._desktop_started()
            now = time.monotonic()
            signed = self._monitors_signed()    # every check: against the newest
            if signed or started:
                # More may follow: a desktop starting sets its person's own
                # arrangement up, which no sign shows.
                self._settle_until = now + self.SETTLE_S
            if signed and last is not None:     # the first look keeps its time
                due = min(due, max(now, last + self._displays_every()))
            if not started and now < due:
                continue
            last = now
            d = self._look_at_displays()
            if d is not None:
                changed = d != self.desktop_now
                self.desktop_now = d        # the newest: its main display too
                if changed:
                    # A change seen is a sign too: more may follow, as the
                    # desktop sets the new arrangement up.
                    self._settle_until = now + self.SETTLE_S
                    self._displays_changed(d)
            due = now + self._displays_next(now)
            if self._pointer_in_step():
                due = min(due, time.monotonic() + self.MONITORS_RETRY_S)

    def _look_at_displays(self):
        """The displays as they are now; None to keep the ones known.

        On Linux they are asked in the person's session (xrandr), and failing
        that are a guess (Desktop.guessed): the kernel's first monitor, and
        how many it lists. A guess does not replace monitors seen while the
        kernel lists as many as were seen - nothing plugged in or out that it
        could tell. xrandr can fail once, in a desktop just started or a busy
        one, and at the login screen there is nobody to ask: taken for the
        desktop, one monitor would shrink the pointer's edges and the
        arrangement, and the group would be told twice."""
        try:
            d = self.detect_desktop()
        except Exception:
            return None
        now = self.desktop_now
        if (getattr(d, "guessed", 0) and now is not None
                and not getattr(now, "guessed", 0)
                and d.guessed == (len(now.parts) or 1)):
            return None
        return d

    def _desktop_started(self) -> bool:
        """Linux: has a person's desktop started since the last check
        (session.desktops, a directory read)? Then logind is asked again
        (session.forget): cached, its answer could still be the login
        screen's for three seconds.

        GNOME puts its pointer at its start as its desktop sets itself up, and
        only later draws the desktop: the moment to put the pointer in
        step, before the person has the desktop in front of them.
        A look every three seconds (fifteen in Lite) would often come after
        they had moved it, and the pointer would jump back. Against the last
        check, whenever it was: one started during a look counts too.
        """
        logins = self.at_screen
        if logins is None:
            return False
        try:
            now = logins.desktops()
        except Exception:
            return False
        seen, self._desktops_seen = self._desktops_seen, now
        if seen is None or not now - seen:
            return False                 # the first check; or none started
        logins.forget()
        # The helper that draws the sign by the pointer went with the last
        # session, or never started before anyone logged in: one in this
        # desktop, before its first copy (PasteBroker.revive).
        revive = getattr(self.paste, "revive", None)
        if revive is not None:
            try:
                revive()
            except Exception:
                pass
        return True

    def _pointer_in_step(self) -> bool:
        """Linux: put the pointer where this computer starts working it out
        from, once in each session, as soon as its desktop has started - and
        its monitors are known. True while they are waited for.

        Wayland tells no program where the pointer is, so the capture works it
        out from the mouse (capture_linux), and it has nowhere to read a start
        from. Seen on the AIO (2026-12-24): after an update made while someone
        worked, or in a new session, the pointer was somewhere else than the
        capture's start, and the sign after a copy - and the pointer's
        crossing to the next computer - stayed off until it next went over or
        met an edge. The maintainer's choice: put the pointer at the start,
        which is where GNOME starts it (NodeCore.pointer_to_start), so in a
        new session nothing visibly moves. Not before the session's desktop
        has started (session.desktop_up): logind lists the session before
        it starts, and the mouse moved in between would be counted here and
        lost there, as GNOME starts its pointer afresh. Not while the cursor
        is on another computer (it comes back put in place) or another
        computer drives this one (its moves put it in place); not in the
        middle of a drag, which would take whatever it holds along - the next
        look then.

        Nor on a guess short of the desktop (Desktop.guessed): the kernel
        lists more monitors than the one the desktop was taken for, before
        anyone logged in to ask. Put where GNOME starts it on one monitor's
        size, the pointer would be put somewhere else on the real desktop.
        The session's monitors are waited for, MONITORS_WAIT_S from its
        desktop's start; never seen, the pointer is left as it is, in step
        again once it meets an edge - and the log says why. One monitor
        listed is the desktop's size: nothing to wait for.
        """
        logins = self.at_screen
        if logins is None:
            return False
        try:
            s = logins.active()
            if not s:
                return False             # the login screen: nobody's session yet
            which = (s.get("id"), s.get("user"))
            if which == self._in_step_for or not logins.desktop_up(s):
                return False             # done; or GNOME has not put its pointer yet
        except Exception:
            return False
        if self.driven_from() is not None:
            self._in_step_for = which    # its moves put the pointer in place
            return False
        if getattr(self.desktop_now, "guessed", 0) > 1:
            if self._monitors_for != which:
                self._monitors_for = which
                self._monitors_by = time.monotonic() + self.MONITORS_WAIT_S
            if time.monotonic() < self._monitors_by:
                return True              # its monitors not seen yet: asked again soon
            self._in_step_for = which
            self._log_async(f"the pointer not put in step: this computer's monitors "
                            f"could not be seen in {self.MONITORS_WAIT_S:g} s (xrandr "
                            f"in the session); it is worked out from where it was")
            return False
        main = getattr(self.desktop_now, "primary", ())
        with self._lock:
            if self._left_held:
                return False             # a drag: at the next look
            self._in_step_for = which
            spot = self.core.pointer_to_start(main)
            if spot is None:
                return False             # the cursor is on another computer
            x, y = spot
            self._inject(("move_abs", x, y + 1))   # a change, or it is no movement
            self._inject(("move_abs", x, y))
        self._log_async(f"the pointer put at {x},{y}, where the desktop starts it: "
                        f"this computer works it out from there")
        return False

    def _displays_changed(self, d) -> None:
        n = len(d.parts) or 1
        self._log_async(f"displays changed: {n} display{'s' if n != 1 else ''}, "
                        f"desktop {d.w}x{d.h}")
        # Windows counts from the main monitor's corner, which a monitor to
        # its left moves (set_origin); Linux works the pointer out on the
        # desktop's size (set_screen).
        live = False
        for part in (self.capture, self.injector):
            f = getattr(part, "set_origin", None)
            if f is not None:
                f(d.x, d.y)
                live = True
            f = getattr(part, "set_screen", None)
            if f is not None:
                f(d.w, d.h)
                live = True
        if not live:
            self._log_async("the arrangement has the new displays; restart Nishro "
                            "Link on this machine for the pointer to use them")
        self._act(self.core.own_geom, d.w, d.h, d.parts)

    def remove(self, name: str):
        """From the hub's window: take a device out of the group. Connected, it
        is told first and forgets the group; switched off, it is refused when it
        next comes back. Returns an error to show, or None."""
        if not self.core.is_hub:
            return "only the hub can remove devices - ask it, or leave the group"
        if name == self.core.node or name not in self.core.layout.names():
            return f"{name} is not another device in this group"
        owner = self.core.layout.get(name).owner
        with self._links_lock:
            link = self.links.get(owner)
        if link is None:
            self._act(self.core.forget_machine, name)
            return None
        self._leaving.add(owner)           # forgotten once its link is gone
        link.ch.send(protocol.removed(self.core.node))
        threading.Thread(target=link.ch.close, kwargs={"flush": 1.0},
                         daemon=True).start()
        return None

    def leave(self) -> None:
        """From a peer's window: tell the hub, then go. The caller resets this
        device to a group of its own."""
        with self._links_lock:
            chans = [l.ch for l in self.links.values()]
        for ch in chans:
            ch.send(protocol.leave())
            ch.close(flush=1.0)

    def go_alone(self, pin: str) -> None:
        """Become a group of one: listening, with its own new password and only
        its own screens on the arrangement."""
        with self._links_lock:
            chans = [l.ch for l in self.links.values()]
        for ch in chans:
            ch.close()
        self.reconfigure(hub=True, peer_addr=None, peer_name=None, peer_id=None,
                         pin=pin, joining=False)
        with self._lock:
            self.core.alone()
        self.removed_ids = set()
        self.trusted_peer = None

    def rekey(self, pin: str) -> int:
        """The hub's new password, to every device connected now - sealed under
        the old one, which they all know and nobody else does. Devices that are
        switched off miss it and will have to be given it by hand. Returns how
        many were told."""
        old, new = self.pin, pairing.normalise(pin)
        with self._links_lock:
            links = list(self.links.values())
        for l in links:
            a, b = protocol.nonce(), protocol.nonce()
            l.ch.send({"t": "rekey", "to": l.name, "a": a, "b": b,
                       "secret": protocol.wrap(new, pairing.key(old, self.device_id),
                                               a, b)})
        self.pin = new
        return len(links)

    def rename(self, new: str) -> None:
        """Call this device `new` from now on, and reconnect so every other
        machine learns it."""
        with self._lock:
            self.core.rename(new)
        self.clip.node = new
        self.reconfigure()

    def rename_other(self, name: str, new: str):
        """The hub renames another device. Connected, it is told now and comes
        back under the new name; switched off, it is renamed here at once and
        told when it returns. Returns an error to show, or None."""
        if not self.core.is_hub:
            return "only the hub renames other devices"
        if name not in self.core.layout.owners() or name == self.core.node:
            return f"{name} is not another device in this group"
        dev_id = next((i for i, n in self.names_by_id.items() if n == name), None)
        with self._links_lock:
            link = self.links.get(name)
        if link is not None:
            link.ch.send({"t": "rename", "to": name, "name": new})
            return None
        if dev_id:
            self.pending_names[dev_id] = new
            self.names_by_id[dev_id] = new
        self._act(self.core.rename_peer, name, new)
        if name in self.versions:
            self.versions[new] = self.versions.pop(name)
        return None

    def set_rights(self, name: str, may_drive: bool, may_be_driven: bool):
        """Set what a device may do. This device's own, anywhere; another's,
        from the hub and while it is connected - it is the one that applies
        them. Returns an error to show, or None."""
        rights = {"may_drive": bool(may_drive), "may_be_driven": bool(may_be_driven)}
        if name == self.core.node:
            self.core.policy.update(rights)
            if self.core.is_hub:
                self._broadcast_group()
            else:
                self._send(dict({"t": "policy"}, **rights))
            return None
        if not self.core.is_hub:
            return "only the hub sets another device's rights"
        with self._links_lock:
            link = self.links.get(name)
        if link is None:
            return f"{name} is offline - rights can change when it's online"
        link.ch.send(dict({"t": "set_policy", "to": name}, **rights))
        return None

    def request(self, op: str, timeout: float = 5.0, **args) -> dict:
        """A member asks the hub to rename, remove or set the rights of a
        device, and waits for the answer - the window shows it."""
        if self.core.is_hub:
            return {"error": "this device is the hub"}
        if not self.connected():
            return {"error": f"not connected to {self.peer_name or 'the hub'}"}
        rid = secrets.token_hex(6)
        box = [threading.Event(), None]
        self._asked[rid] = box
        try:
            self._send(dict(args, t="manage", op=op, rid=rid))
            if not box[0].wait(timeout):
                return {"error": f"{self.peer_name or 'the hub'} did not answer"}
            return box[1] or {"error": "no answer"}
        finally:
            self._asked.pop(rid, None)

    def _manage(self, msg: dict, by: str) -> None:
        """The hub carries out a member's request, off the reader thread (it
        may rename, reconnect and save), and answers."""
        cb = self.on_manage
        try:
            args = {k: v for k, v in msg.items()
                    if k not in ("t", "op", "rid", "from", "to")}
            r = cb(msg.get("op"), args, by) if cb else {"error": "not supported"}
        except Exception as e:
            r = {"error": repr(e)}
        ok = bool(r and r.get("ok"))
        self._send({"t": "manage_result", "to": by, "rid": msg.get("rid"),
                    "ok": ok, "error": None if ok else (r or {}).get("error"),
                    "pending": bool((r or {}).get("pending"))})

    def _renamed_to(self, new: str) -> None:
        self._log(f"the hub renamed this device to {new!r}")
        self._event("renamed_by_hub", name=new)
        cb = self.on_rename
        if cb is not None:
            threading.Thread(target=cb, args=(new,), daemon=True).start()

    def _removed_by(self, by: str) -> None:
        """The hub removed this device, now or while it was switched off."""
        self.blocked = "removed"
        self._dial_state("failed", "removed", by)
        self._log(f"{by} removed this device from its group")
        self._event("removed", name=by)
        cb = self.on_removed
        if cb is not None:
            threading.Thread(target=cb, args=(by,), daemon=True).start()

    def forget_machine(self, name: str):
        """From the window: take an offline machine off the arrangement."""
        if not self.core.is_hub:
            return "only the machine the others connect to keeps the device list"
        with self._links_lock:
            if name in self.links:
                return (f"{name} is connected - it would only come straight back. "
                        f"To keep it out, make a new password.")
        self._act(self.core.forget_machine, name)
        return None

    def _heartbeat(self) -> None:
        """Re-evaluate suppression on a clock, and keep the link honest.

        P2 expires on TIME, not on events, so without this tick a silently dead
        link would leave the capture suppressed forever - nothing would arrive
        to tell it otherwise. This is the thread that actually un-freezes the
        mouse when the peer disappears.
        """
        i = 0
        while not self._stop:
            time.sleep(self.TICK_S)
            with self._lock:
                self._drag_timeouts()
                self._sync_suppression()
            if self.connected():
                a = None
                with self._lock:
                    a = self.core.check_claim()
                    if a:
                        self._apply(a)
                        self._sync_suppression()
                    held = self.core.game_tick()
                    if held:
                        self._apply(held)
                        self._sync_suppression()
                if a is not None and a.gave_up:
                    self._log_async(
                        "asked for control repeatedly and did not get it - "
                        "taking this machine back. Your mouse and keyboard are "
                        "live again here.")
            # Read linked or not: a change made with the hub away is told
            # when it is back, not undone (NodeCore.local_caps). A reading is
            # one light read or one call, and the lock is taken only when it
            # has changed.
            read = self.caps_read
            if read is not None:
                try:
                    self.on_caps(read())
                except Exception as e:
                    if not self._caps_unreadable:    # said once, not 5 times a second
                        self._caps_unreadable = True
                        self._log_async(f"cannot read Caps Lock here: {e!r}")
            lights, show = self.lights_read, getattr(self.capture, "show_lights", None)
            if lights is not None and show is not None:
                try:
                    show(lights())
                except Exception:
                    pass                 # a lamp is no reason to stop the heartbeat
            i += 1
            if i % self.PING_EVERY == 0:
                with self._links_lock:
                    links = list(self.links.values())
                now = time.monotonic()
                for l in links:          # per link: it is each link we measure
                    quiet = now - getattr(l.ch, "heard", now)
                    if quiet > self.LINK_DEAD_S:
                        if not getattr(l.ch, "dead", False):
                            l.ch.dead = True
                            self._log_async(
                                f"no word from {l.name} for {quiet:.0f} s - the link is "
                                f"dead (asleep, or the network dropped); closing it so "
                                f"it can connect again")
                            l.ch.close()
                        continue
                    # perf_counter, not monotonic: on Windows monotonic ticks
                    # every 15.6 ms, so a 3 ms round trip read 0 or 16 - and 0
                    # showed as no reading at all.
                    l.ping_at[i] = time.perf_counter()
                    if len(l.ping_at) > 16:
                        l.ping_at.pop(min(l.ping_at))
                    l.ch.send(protocol.ping(i))

    def _keep_awake(self) -> None:
        """While the pointer is across - another machine driving this one, or
        this one driving another's screen - keep this machine's radio awake:
        see KEEP_AWAKE_S. An idle link is left alone."""
        while not self._stop:
            time.sleep(self.KEEP_AWAKE_S)
            if self.driven_from() is None and not self.driving_elsewhere():
                continue
            with self._links_lock:
                links = list(self.links.values())
            for l in links:
                l.ch.send(protocol.keep_awake())

    def set_game(self, on: bool) -> None:
        """Game mode on or off - for the whole group (NodeCore.set_game)."""
        self._act(self.core.set_game, bool(on))

    def toggle_game(self) -> bool:
        with self._lock:
            on = not self.core.game
        self.set_game(on)
        return on

    def _game_changed(self, on: bool) -> None:
        """Game mode has just come on or gone off here, whoever switched it:
        said in the log, raised in priority (game_priority), and shown for a
        moment on the screen that has the pointer - "a notification or
        something like that should come for short time for user to see the
        current state" (the maintainer, 2026-12-29). Off the lock: the sign
        is a message to whatever draws it."""
        self._log_async(f"game mode {'on' if on else 'off'}")
        threading.Thread(target=self._game_said, args=(on,), daemon=True).start()

    def _game_said(self, on: bool) -> None:
        from . import game
        game.priority(on)
        if self.sign is None:
            return
        with self._lock:
            if self.core.cursor_is_remote():
                return               # that computer shows it, if it can
            x, y = self.core.cursor.x, self.core.cursor.y
        try:
            self.sign(*game.sign(on), int(x), int(y))
        except Exception as e:
            self._log_async(f"the game mode sign could not be shown: {e!r}")

    def driving_elsewhere(self) -> bool:
        """Is this machine's mouse driving another machine's screen now?"""
        core = self.core
        with self._lock:
            mine = core.baton.holder == core.node
            away = core.cursor_is_remote()
        return mine and away and self.connected()

    def driven_from(self):
        """The machine driving this one right now, or None."""
        core = self.core
        with self._lock:
            holder = core.baton.holder
            here = not core.cursor_is_remote()
        if holder in (None, core.node) or not here or not self.connected():
            return None
        return holder

    def _clipboard(self) -> None:
        """Watch our clipboard, and handle the other machine's.

        Both halves live here because both can block for a fifth of a second,
        and neither may ever do that on the reader or a hook. Idle cost is one
        GetClipboardSequenceNumber() call every 400ms on Windows - a function
        call, not a PowerShell process - so the expensive read only happens when
        something really has been copied.
        """
        while not self._stop:
            try:
                msg = self._clip_q.get(timeout=self._clip_wait())
            except queue.Empty:
                msg = None
            if not self.connected():
                self._was_remote = False
                self._sign_due = None
                continue                      # nobody to tell, nothing to fetch
            try:
                if msg is not None and msg.get("t") in SIGN_ASKS:
                    out, msg = self._sign_asked(msg), None
                else:
                    out = self.clip.on_message(msg) if msg else self._clip_look()
                out = out + self._sign_looks()
            except Exception as e:
                self._sign_due = None
                self._log_async(f"clipboard error: {e!r}")
                continue
            for m in out:
                # With several machines, a request goes to the one that copied
                # and the data back to the one that asked. Broadcast, a request
                # could be answered by a machine whose own clipboard happened to
                # carry the same sequence number.
                if msg is not None:
                    if m.get("t") == "clipget":
                        m["to"] = msg.get("origin") or msg.get("from")
                    elif m.get("t") == "clipdata":
                        m["to"] = msg.get("from")
                if m.get("t") == "clipdata":
                    self._clip_room()
                self._send(m)
                if m.get("t") == "clipdata":
                    time.sleep(len(m.get("v") or "") / self.CLIP_RATE)

    # An image is hundreds of chunks on the same link as the pointer. Sent at
    # once they filled its queue - and a full queue makes room by dropping its
    # oldest frame, which could have been a key - then the network's own
    # buffer, where the pointer would wait behind them. So each chunk waits
    # for the queue to be nearly empty, and they go no faster than this.
    CLIP_BACKLOG = 8
    CLIP_RATE = 3_000_000                # bytes a second

    def _clip_room(self, patience: float = 10.0) -> None:
        """Wait until the links have hardly anything waiting to go."""
        end = time.monotonic() + patience
        while time.monotonic() < end and not self._stop:
            with self._links_lock:
                busiest = max((getattr(l.ch, "backlog", int)() for l in self.links.values()),
                              default=0)
            if busiest < self.CLIP_BACKLOG:
                return
            time.sleep(0.002)

    # ---------------------------------------------- the sign by the pointer
    # "on copy/cut/paste, mouse arrow's tail should have a signal or something
    # optimal animation as a sign of successfull copy/cut/paste" (2026-12-23).
    # Only for what really happened - signs.py says what that is.

    def _sign_key(self, code: int, value: int) -> None:
        """Every key that reaches this computer's programs - typed here, or
        played here for the computer driving it. A copy, cut or paste among
        them: the clipboard's thread is told, and finds out what came of it
        (_sign_asked). On the input path: a set, a clock, a put that never
        waits - and nothing it does can cost the key."""
        try:
            what = self._shortcuts.key(code, value)
            if what is None or not self.copy_signs or self.sign is None:
                return
            self._clip_q.put_nowait({"t": "_" + what, "at": time.monotonic()})
        except Exception:
            pass                            # a full queue: no sign, the key goes on

    def _clip_wait(self) -> float:
        """How long the clipboard's thread waits for news: a tick - less while
        a copy shortcut waits for its sign, so it comes as the copy does."""
        due = self._sign_due
        if due is None:
            return 0.4
        if self.clip.cheap():
            return 0.05                     # a look is a function call: every tick
        at = due["looks"][0] if due["looks"] else due["until"]
        return min(0.4, max(0.01, at - time.monotonic()))

    def _sign_asked(self, msg: dict) -> list:
        """A copy, cut or paste shortcut reached this computer's programs.
        A copy waits for the clipboard to change (_sign_looks). A paste is
        signed now if this clipboard holds what came from another computer -
        looked at once more first, for a copy made since without a shortcut:
        nearly free where there is a change counter, a program run where
        there is not, and only then. Files promised from over there are
        signed by paste.py when they have arrived (pasted). On the
        clipboard's thread; returns what that look has to send."""
        what = msg["t"][1:]
        at = msg.get("at") if isinstance(msg.get("at"), float) else time.monotonic()
        if what != "paste":
            self._sign_due = {"what": what, "at": at, "until": at + signs.WAIT_S,
                              "looks": [at + s for s in signs.LOOKS_S]}
            return []
        if self.clip.ours is not None and self.clip.ours():
            # Our promise - not read: that would be reading ourselves. Text
            # or an image a paste has brought already: this is one more of
            # it (the first was signed as it came, _clip_deliver). Files say
            # how their paste went themselves (paste.py).
            who = self.clip.promise_came()
            if who is not None:
                self._show_sign(*signs.pasted(who))
            return []
        if self.clip.theirs() is None:
            return []
        out = self.clip.poll(force=not self.clip.cheap())
        who = self.clip.theirs()
        if who is not None:
            self._show_sign(*signs.pasted(who))
        return out

    def _sign_looks(self) -> list:
        """A copy shortcut waiting for its sign: shown once a change made here
        has been seen since the key (clip.changed_at), or forgotten after
        signs.WAIT_S. Where a look runs a program it is made at
        signs.LOOKS_S only; where it is a function call, every tick makes
        one (_clip_look). Returns what a look has to send."""
        due = self._sign_due
        if due is None:
            return []
        now, out = time.monotonic(), []
        if not self.clip.cheap() and due["looks"] and now >= due["looks"][0]:
            due["looks"].pop(0)
            out = self.clip.poll(force=True)
        seen = self.clip.changed_at
        if seen is not None and seen >= due["at"] - signs.EARLY_S:
            self._sign_due = None
            self._show_sign(*signs.copied(due["what"] == "cut"))
        elif now >= due["until"]:
            self._sign_due = None           # nothing was copied: no sign
        return out

    def pasted(self, who: str, ok: bool) -> None:
        """Files copied on `who` have been pasted here - or could not be
        (paste.py). From the broker's threads."""
        self._show_sign(*(signs.pasted(who) if ok else signs.NOT_PASTED))

    def _keyboard_moved(self) -> None:
        """The keyboard sign: the pointer has just come to this computer's
        screen from another computer's, so the typing goes here now - said
        by the pointer, where the person is looking. Every computer follows
        the shared pointer, so the one it comes to decides: no message, and
        an older computer shows nothing. On the input path: one comparison,
        and the sign is shown off it."""
        here = not self.core.cursor_is_remote()
        was, self._kbd_here = self._kbd_here, here
        if here and was is False and self.keyboard_sign and self.sign is not None:
            threading.Thread(target=self._keyboard_said, daemon=True,
                             name="keyboard-sign").start()

    def _keyboard_said(self) -> None:
        self._sign_here(*signs.keyboard(self.core.node))

    def _show_sign(self, text: str, icon: str) -> None:
        """A copy's, a cut's or a paste's sign (copy_signs) - and if the
        pointer has gone from here by the time it is due, the log says so.
        Nothing did, and a sign missed after a quick move looked like one
        that was broken (checked on both computers, 2026-12-29)."""
        if not self.copy_signs:
            return
        gone = self._sign_here(text, icon)
        if gone is not None:
            self._log_async(f'the sign "{text}" was not shown: '
                            f"the pointer had gone to {gone}")

    def _sign_here(self, text: str, icon: str):
        """The sign by the pointer, if the pointer is still on this screen:
        gone to another since, it would be shown to nobody - and the screen
        it went to is returned, else None. Never from the input path - it is
        a message to whatever draws it."""
        if self.sign is None:
            return None
        with self._lock:
            if self.core.cursor_is_remote():
                return self.core.cursor.screen
            x, y = self.core.cursor.x, self.core.cursor.y
        try:
            self.sign(text, icon, int(x), int(y))
        except Exception as e:
            self._log_async(f"the sign by the pointer could not be shown: {e!r}")
        return None

    def _clip_look(self) -> list:
        """One tick of watching our own clipboard.

        Where a look is nearly free (Windows' change counter), look every tick.
        Where it runs a program (Linux), look only when the pointer has just
        left this machine - the moment a copy made here can next be pasted
        anywhere else. Looking every 400ms made GNOME's dock flicker (clip.py).
        """
        remote = self.core.cursor_is_remote()
        left = remote and not self._was_remote
        self._was_remote = remote
        out = self.clip.waiting()             # a promise waiting for the paste helper
        if not remote:
            self.clip.pointer_here()          # files copied over there come now
        # On leaving, always a real look, whatever the change counter says:
        # the moment a copy made here can next be pasted elsewhere, and a
        # counter that is missing or wrong must not keep it back.
        return out + (self.clip.poll(force=left) if (self.clip.cheap() or left) else [])

    # ----------------------------------------------------------- networking
    def _serve(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Not a bare SO_REUSEADDR: on Windows that lets another program bind
        # 8770 alongside us and take some of the connections meant for the link.
        runtime.exclusive(srv)
        srv.bind((self.LISTEN_ON, self.port))
        srv.listen(8)
        self._log(f"hub '{self.core.node}' listening on {self.LISTEN_ON}:{self.port}")
        # Blocked inbound traffic is indistinguishable from a peer that is
        # switched off, so say the quiet part after a while rather than sitting
        # there looking healthy. Cost: one timer.
        self._ever_connected = False

        def nag():
            if not self._ever_connected and not self._stop:
                self._log(firewall_hint(self.port))
        threading.Timer(30.0, nag).start()
        self._srv_sock = srv
        srv.settimeout(0.5)              # so `enabled` is checked, not blocked on
        while not self._stop and not self._reconfig:
            if not self.enabled:
                time.sleep(0.2)
                continue
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            # One thread per peer. The accept loop goes straight back to
            # listening, so any number of machines can be connected at once.
            threading.Thread(target=self._serve_one, args=(conn, addr),
                             daemon=True).start()
        try:
            srv.close()                  # or a later rebind on this port fails
        except OSError:
            pass
        self._srv_sock = None
        self._close_links()

    def _serve_one(self, conn, addr) -> None:
        ch = protocol.LineChannel(conn)
        try:
            who = self._greet(ch, addr)
            if who:
                self._ever_connected = True
                self._pump(ch, who, addr)
        except protocol.ProtocolError as e:
            self._log(f"protocol error from {addr}: {e}")
        except OSError as e:
            self._log(f"link to {addr} lost during the handshake: {e}")
        finally:
            # Flushed: a refusal ("wrong password", "removed") is queued just
            # before this, and closing under it lost it - the other side then
            # saw a hang-up and retried forever instead of saying why.
            ch.close(flush=1.0)

    def _greet(self, ch, addr):
        """The hub's side of the handshake. The peer's name if it proved itself,
        else None."""
        # We speak first, with a challenge, so the caller has something to answer
        # and the password never crosses the wire.
        chal = protocol.nonce()
        dh_priv, dh_pub = secure.keypair()
        ch.send(protocol.auth(self.core.node, chal, self.device_id, dh=dh_pub))
        hello = ch.recv()
        if hello is None:
            return None
        protocol.check_version(hello)
        who = hello.get("node", str(addr))
        if hello.get("invite"):
            return self._invited(ch, addr, chal, hello, dh_priv, dh_pub)
        their_dh = hello.get("dh")
        if not their_dh:
            ch.send(protocol.err("no key exchange - update Nishro Link", code="auth"))
            return None
        bind = f"{dh_pub}|{their_dh}"

        if not protocol.verify(self._own_key(), chal, who, self.core.node,
                               hello.get("proof", ""), bind):
            ch.send(protocol.err("wrong password", code="auth"))
            self._log(f"rejected {who} at {addr}: wrong password"
                      + ("" if hello.get("proof") else
                         " (it sent no proof at all - older build?)"))
            self._event("rejected", name=who, reason="wrong_password")
            return None
        if hello.get("probe"):
            # Only checking the password before switching groups. Answer, prove
            # ourselves back, and change nothing - not even
            # a removed device's standing: only joining does that.
            if hello.get("nonce"):
                ch.send({"t": "probe_ok", "v": protocol.VERSION,
                         "node": self.core.node,
                         "proof": protocol.proof(self._own_key(), hello["nonce"],
                                                 self.core.node, who, bind)})
            return None
        if not self.enabled:
            # Sharing was switched off while this connection was being
            # accepted: the accept loop checks only between accepts, and a
            # member dials straight back when its link drops. Refuse - it tries
            # again later, as after any refusal - rather than link a paused
            # computer. Before anything about the device is changed.
            ch.send(protocol.err(f"sharing is off on {self.core.node}", code="paused"))
            return None
        their_id = hello.get("id")
        want = self.pending_names.get(their_id) if their_id else None
        if want and want != who:
            # Renamed from here while it was off: it takes the name first.
            # {**a, **b}, not a | b: dict union is Python 3.9, and on 3.8 this
            # killed the handshake of every device renamed while it was off.
            ch.send({**protocol.err(f"renamed to {want}", code="rename"), "name": want})
            return None
        if their_id and their_id in self.removed_ids:
            if not hello.get("join"):
                # Removed while it was switched off. It still knows the password,
                # so the password cannot keep it out; this does, until someone
                # pairs it again on purpose.
                ch.send(protocol.err(f"removed from {self.core.node}'s group",
                                     code="removed"))
                self._log(f"refused {who}: it was removed from this group")
                return None
            self.removed_ids.discard(their_id)

        # ...and prove ourselves back, so a machine never accepts injected
        # keystrokes from something that cannot prove it knows the password.
        their_chal = hello.get("nonce")
        if not their_chal:
            ch.send(protocol.err("challenge us back before we will drive you"))
            self._log(f"rejected {who}: it did not challenge us (older build?)")
            return None
        if who == self.core.node:
            ch.send(protocol.err(f"this group already has a machine called {who!r}",
                                 code="name"))
            self._log(f"rejected a machine calling itself {who!r} - that is our name")
            return None
        my_proof = protocol.proof(self._own_key(), their_chal, self.core.node, who,
                                  bind)
        try:
            dh_secret = secure.shared(dh_priv, their_dh)
        except secure.SecureError as e:
            ch.send(protocol.err(str(e)))
            return None
        if isinstance(hello.get("files"), dict):
            # A second connection, for files only: proved and sealed exactly
            # like a link, so a big copy never queues in front of the pointer -
            # but never a link: no baton, no session, no change to the group.
            ch.send({"t": "files_ok", "v": protocol.VERSION, "node": self.core.node,
                     "proof": my_proof})
            ch.seal(*secure.session(dh_secret, self._own_key(), chal, their_chal, "hub"))
            self._files_serve(ch, who, hello["files"])
            return None
        if isinstance(hello.get("window"), dict):
            # A connection for one moved window, for the same reason as the
            # files one: its pictures must never queue in front of the
            # pointer. Proved and sealed exactly like a link, and never a
            # link - no baton, no session, no change to the group.
            if not self.move_windows:
                ch.send(protocol.err("moving windows is switched off here",
                                     code="windows"))
                return None
            ch.send({"t": "window_ok", "v": protocol.VERSION, "node": self.core.node,
                     "proof": my_proof})
            sealer, opener = secure.session(dh_secret, self._own_key(), chal,
                                            their_chal, "hub")
            ch.seal(sealer, opener)
            # From here the connection carries pictures, so it is handed over
            # to frames of their own: a length and the sealed bytes, with no
            # base64 and no line cap (winmove.BinChannel). The answer above
            # goes out first, and whatever was read past it comes along.
            raw, rest = ch.detach()
            self._window_serve(winmove.BinChannel(raw, sealer, opener, rest),
                               who, hello["window"])
            return None
        if their_id:
            self.pending_names.pop(their_id, None)
            old = self.names_by_id.get(their_id)
            if old and old != who:
                # Renamed on its own screen. Same machine: keep its place.
                with self._links_lock:
                    stale = self.links.pop(old, None)
                if stale is not None:
                    stale.ch.close()
                    self._act(self.core.peer_lost, old)
                self._act(self.core.rename_peer, old, who)
                if old in self.versions:
                    self.versions[who] = self.versions.pop(old)
                if self.on_devices:
                    try:
                        self.on_devices("renamed", who, {"old": old, "id": their_id})
                    except Exception:
                        pass
                self._log(f"{old} is called {who} now")
                self._event("renamed", name=who, old=old)
            self.names_by_id[their_id] = who
        pol = hello.get("policy") or {}
        with self._lock:
            self.core.rights[who] = {"may_drive": pol.get("may_drive", True),
                                     "may_be_driven": pol.get("may_be_driven", True)}
        if hello.get("version"):
            self.versions[who] = hello["version"]
        self.window_peers[who] = bool(hello.get("windows"))
        with self._lock:
            self.core.set_dragging(who, hello.get("dragging") is not False)
        # Learn their name and screen size rather than making someone type them.
        screens = hello.get("screens") or []
        if who and screens:
            with self._lock:
                if self.core.adopt_peer(who, screens[0]["w"], screens[0]["h"],
                                        screens[0].get("parts") or ()):
                    self._log_async(f"peer '{who}' is {screens[0]['w']}x"
                                    f"{screens[0]['h']}, on our {self.core.side}")
        resume = hello.get("resume")
        resumed = bool(resume and self.sessions.can_resume(resume, who))
        sid = resume if resumed else self.sessions.open(who)
        with self._lock:
            with self._links_lock:
                others = [n for n in self.links if n != who]
            if others:
                # Others are connected and one of them may be driving. A fresh
                # epoch would have to be announced to all of them and would
                # snap the driver's cursor; the new link cannot carry stale
                # input anyway - it is a new socket. So it joins the epoch in
                # force.
                g = self.core.arbiter.grant
            else:
                g = self.core.arbiter.resume()   # fresh epoch; stale input dies
                self.core.on_message(_grant_msg(g))
            ch.send(protocol.welcome(self.core.node, g.epoch, g.holder,
                                     self.core.layout.to_dict(), g.screen,
                                     g.x, g.y, resumed=resumed, session=sid,
                                     proof=my_proof,
                                     windows=self.window_can_move()))
            # Everything after the welcome is encrypted, both ways.
            ch.seal(*secure.session(dh_secret, self._own_key(), chal, their_chal,
                                    "hub"))
            ch.send(_grant_msg(g))
            # The placement too, not just the graph: the peer's window draws
            # the desk from it, and without it showed a row of boxes that had
            # nothing to do with the arrangement in force.
            ch.send(protocol.layout_msg(self.core.layout.to_dict(),
                                        self.core.placement))
            # The group's Caps Lock, for it to take (NodeCore.local_caps) -
            # once there is one: nothing is pressed on a guess.
            if self.core.caps_group is not None:
                ch.send(protocol.caps(self.core.caps_group))
            # The group's game mode, on or off, as for Caps Lock: one that
            # kept it on through the hub's restart (it starts off) is told.
            ch.send(protocol.game(self.core.game))
            self.trusted_peer = who
            self.core.peer_online(who)
            # Registered before the lock is let go: "who else is here?" above
            # and this are one step. Two members joining at once - as when
            # all redial after the hub restarts - each found the other not
            # registered yet, each took a fresh epoch, and the one welcomed
            # first dropped every input from the hub as stale.
            self._register(who, ch, addr)
        if not self.enabled:
            # Switched off during the handshake, after the check above but
            # before this link was registered for set_enabled() to close.
            # Closed here instead; the pump sees it and cleans up.
            ch.close()
            return who
        if self.on_devices:
            try:
                self.on_devices("joined", who, {
                    "id": hello.get("id"), "addr": addr[0] if addr else None,
                    "screens": screens, "version": hello.get("version")})
            except Exception as e:
                self._log(f"could not save the device list: {e!r}")
        self._broadcast_group()          # everyone learns who joined, and the desk
        self._event("joined", name=who, first=bool(hello.get("join")))
        self._log(f"peer connected: {who} (password verified both ways)"
                  + ("  (resumed)" if resumed else "")
                  + (f" - {len(self.links)} connected" if len(self.links) > 1 else ""))
        if not self.pin:
            self._log("WARNING: no password is set, so anything on this network "
                      "that speaks the protocol can connect and type here")
        return who

    def _invited(self, ch, addr, chal, hello, dh_priv, dh_pub):
        """Another device typed OUR password and asks us to join ITS group.

        Only a device on its own accepts: one with devices of its own would
        strand them. Both sides prove the password - bound to both sides'
        key-exchange values, as on any link - before anything changes; the
        invitation is then sent encrypted, and the group's password inside it
        is sealed under ours as well (protocol.wrap)."""
        who = hello.get("node", "?")
        their_dh = hello.get("dh")
        if not their_dh:
            ch.send(protocol.err("no key exchange - update Nishro Link", code="auth"))
            return None
        bind = f"{dh_pub}|{their_dh}"
        if not protocol.verify(self._own_key(), chal, who, self.core.node,
                               hello.get("proof", ""), bind):
            ch.send(protocol.err("wrong password", code="auth"))
            self._log(f"{who} tried to add this device with the wrong password")
            self._event("rejected", name=who, reason="wrong_password")
            return None
        their_chal = hello.get("nonce")
        if not their_chal:
            ch.send(protocol.err("challenge us back", code="auth"))
            return None
        if self.members():
            ch.send(protocol.err(
                f"{self.core.node} already has devices in its own group "
                f"({', '.join(self.members())})", code="busy"))
            return None
        if self.on_invited is None:
            ch.send(protocol.err("this device cannot be added from elsewhere",
                                 code="busy"))
            return None
        try:
            keys = secure.session(secure.shared(dh_priv, their_dh),
                                  self._own_key(), chal, their_chal, "hub")
        except secure.SecureError as e:
            ch.send(protocol.err(str(e), code="auth"))
            self._log(f"{who} tried to add this device: {e}")
            return None
        ch.send(protocol.invite_ok(
            self.core.node, protocol.proof(self._own_key(), their_chal,
                                           self.core.node, who, bind)))
        # Everything after this is encrypted, both ways.
        ch.seal(*keys)
        msg = ch.recv()
        if not msg or msg.get("t") != "invite":
            return None
        try:
            secret = protocol.unwrap(msg.get("secret") or {}, self._own_key(),
                                     chal, their_chal)
            hub, port = str(msg["hub"]), int(msg.get("port") or self.port)
        except (KeyError, TypeError, ValueError) as e:
            ch.send(protocol.invite_done(False, f"could not read the invitation: {e}"))
            return None
        where = msg.get("addr") or (addr[0] if addr else None)
        ok = False
        try:
            ok = bool(self.on_invited(hub, msg.get("hub_id"), where, port, secret,
                                      who))
        except Exception as e:
            self._log(f"could not join {hub}'s group: {e!r}")
        ch.send(protocol.invite_done(ok))
        ch.close(flush=1.0)
        if ok:
            self._log(f"{who} added this device to {hub}'s group")
            self._event("invited", name=who, group=hub)
        return None

    # ------------------------------------------------------- adding, inviting
    _ADDING = {"searching": "looking for it on the network",
               "connecting": "connecting to {d}",
               "verifying": "checking the password with {d}",
               "joining": "the password is right - waiting for {d} to connect "
                          "and join",
               "checked": "the password is right",
               "connected": "done - {d} is in the group"}

    def _log_adding(self, mode, target, phase, reason, detail) -> None:
        """Adding a device leaves a trace in the log: each step, and how it
        ended. Seen: two attempts that stuck, with nothing in either computer's
        log to say where. Never the password - `detail` holds names, addresses
        and the other side's words."""
        what = f"adding {target}" if mode == "invite" else f"joining {target}'s group"
        if phase == "failed":
            self._log_async(f"{what}: failed - {reason}"
                            + (f" ({detail})" if detail else ""))
        elif phase in self._ADDING:
            self._log_async(f"{what}: "
                            + self._ADDING[phase].format(d=detail or target))

    def invite(self, name: str, pin: str, addr: str = None, port: int = None) -> dict:
        """Add a device that is on its own to THIS group, using the password it
        shows. Blocks for a few seconds; progress is in `adding`.

        {"ok": True} once it has joined, else {"ok": False, "reason", "detail"}.
        """
        pin = pairing.normalise(pin)

        def state(phase, reason=None, detail=None):
            self.adding = {"mode": "invite", "phase": phase, "reason": reason,
                           "detail": detail, "target": name, "since": time.time()}
            self._log_adding("invite", name, phase, reason, detail)
            return {"ok": phase == "connected", "reason": reason, "detail": detail}

        if self.core.is_hub:
            hub, hub_id, hub_addr, hub_port = (self.core.node, self.device_id, None,
                                               self.port)
        elif self.connected():
            hub = self.trusted_peer or self.peer_name
            hub_id, hub_addr, hub_port = self.peer_id, self.peer_addr, self.port
        else:
            return state("failed", "not_connected",
                         "this device is not connected to its group right now")
        if not self.pin:
            return state("failed", "no_password", "this group has no password")

        state("searching")
        if addr is None:
            found = [f for f in self.find(name)
                     if f.name.casefold() == name.casefold() or f.id == name]
            if not found:
                return state("failed", "not_found", name)
            f = found[0]
            if not f.waiting:
                return state("failed", "in_group", f.group)
            if not f.alone:
                return state("failed", "busy", f.name)
            addr, port = f.addr, f.port or self.port
        port = port or self.port

        state("connecting", detail=addr)
        try:
            sock = socket.create_connection((addr, port), timeout=3)
        except OSError as e:
            return state("failed", "unreachable", str(e))
        ch = protocol.LineChannel(sock)
        try:
            sock.settimeout(8)
            greet = ch.recv()
            if not greet or greet.get("t") != "auth" or not greet.get("nonce"):
                return state("failed", "refused",
                             (greet or {}).get("msg") or "it did not answer")
            protocol.check_version(greet)
            them = greet.get("node") or name
            state("verifying", detail=them)
            mine = protocol.nonce()
            theirs = pairing.key(pin, greet.get("id"))     # ITS password, ITS salt
            dh_priv, dh_pub = secure.keypair()
            bind = f"{greet.get('dh')}|{dh_pub}"
            ch.send(protocol.hello(
                self.core.node, [], proof=protocol.proof(theirs, greet["nonce"],
                                                         self.core.node, them, bind),
                chal=mine, dev_id=self.device_id, invite=True, dh=dh_pub))
            reply = ch.recv()
            if not reply:
                return state("failed", "refused", "it hung up")
            if reply.get("t") == "err":
                code = reply.get("code")
                return state("failed", {"auth": "wrong_password",
                                        "busy": "busy"}.get(code, "refused"),
                             reply.get("msg"))
            if reply.get("t") != "invite_ok" or not protocol.verify(
                    theirs, mine, them, self.core.node, reply.get("proof", ""),
                    bind):
                return state("failed", "impostor", them)
            try:
                ch.seal(*secure.session(secure.shared(dh_priv, greet.get("dh")),
                                        theirs, greet["nonce"], mine, "dialer"))
            except secure.SecureError as e:
                return state("failed", "impostor", f"{them}: {e}")
            ch.send(protocol.invite(hub, hub_id, hub_addr, hub_port,
                                    protocol.wrap(self.pin, theirs, greet["nonce"],
                                                  mine)))
            done = ch.recv()
            if not done or not done.get("ok"):
                return state("failed", "refused",
                             (done or {}).get("msg") or f"{them} did not accept")
        except protocol.ProtocolError as e:
            return state("failed", "version", str(e))
        except OSError as e:
            return state("failed", "unreachable", str(e))
        finally:
            ch.close()

        # It accepted and is now dialling the group. Say "connected" only when
        # it is: here, if this is the hub; in the roster, if not.
        state("joining", detail=them)
        end = time.monotonic() + 20
        while time.monotonic() < end and not self._stop:
            with self._links_lock:
                here = them in self.links
            if here or them in self.core.online:
                self._log(f"added {them} to the group")
                return state("connected", detail=them)
            time.sleep(0.1)
        return state("failed", "timeout", them)

    def probe(self, name: str, pin: str, addr: str = None, port: int = None) -> dict:
        """Before joining a group: find its hub and check the password with it,
        both ways, without joining. Blocks for a few seconds; progress is in
        `adding`. {"ok": True, "hub", "hub_id", "addr", "port"} or a reason.

        `name` may be any device in the group: one that is not the hub says
        which group it is in, and the hub is looked for instead.
        """
        pin = pairing.normalise(pin)
        target = name

        def state(phase, reason=None, detail=None, **extra):
            self.adding = {"mode": "join", "phase": phase, "reason": reason,
                           "detail": detail, "target": target, "since": time.time()}
            self._log_adding("join", target, phase, reason, detail)
            return dict({"ok": phase == "checked", "reason": reason,
                         "detail": detail}, **extra)

        state("searching")
        hub_id = None
        if addr is None:
            for _ in range(2):             # the device itself, then its hub
                found = [f for f in self.find(target)
                         if f.name.casefold() == target.casefold() or f.id == target]
                if not found:
                    return state("failed", "not_found", target)
                f = found[0]
                if f.waiting:
                    addr, port, hub_id = f.addr, f.port or self.port, f.id
                    break
                if not f.group or f.group.casefold() == target.casefold():
                    return state("failed", "paused", f.name)
                target = f.group
            else:
                return state("failed", "not_found", target)
        port = port or self.port

        state("connecting", detail=addr)
        try:
            sock = socket.create_connection((addr, port), timeout=3)
        except OSError as e:
            return state("failed", "unreachable", str(e))
        ch = protocol.LineChannel(sock)
        try:
            sock.settimeout(8)
            greet = ch.recv()
            if not greet or greet.get("t") != "auth" or not greet.get("nonce"):
                return state("failed", "refused",
                             (greet or {}).get("msg") or "it did not answer")
            protocol.check_version(greet)
            hub = greet.get("node") or target
            target = hub
            state("verifying", detail=hub)
            mine = protocol.nonce()
            k = pairing.key(pin, greet.get("id"))
            _priv, dh_pub = secure.keypair()
            bind = f"{greet.get('dh')}|{dh_pub}"
            ch.send(protocol.hello(
                self.core.node, [], proof=protocol.proof(k, greet["nonce"],
                                                         self.core.node, hub, bind),
                chal=mine, dev_id=self.device_id, join=True, probe=True,
                dh=dh_pub))
            reply = ch.recv()
            if not reply:
                return state("failed", "refused", "it hung up")
            if reply.get("t") == "err":
                return state("failed", {"auth": "wrong_password",
                                        "name": "name_taken"}.get(
                                            reply.get("code"), "refused"),
                             reply.get("msg"))
            if reply.get("t") != "probe_ok" or not protocol.verify(
                    k, mine, hub, self.core.node, reply.get("proof", ""), bind):
                return state("failed", "impostor", hub)
        except protocol.ProtocolError as e:
            return state("failed", "version", str(e))
        except OSError as e:
            return state("failed", "unreachable", str(e))
        finally:
            ch.close()
        return state("checked", detail=hub, hub=hub,
                     hub_id=greet.get("id") or hub_id, addr=addr, port=port)

    def _connect_loop(self) -> None:
        while not self._stop and not self._reconfig:
            if not self.enabled or self.blocked:
                time.sleep(0.2)
                continue
            delay = self.backoff.next_delay_ms() / 1000.0
            if delay:
                self._log(f"retrying in {delay:.1f}s "
                          f"(attempt {self.backoff.failures + 1}, "
                          f"via {self.backoff.target()})")
                time.sleep(delay)
            if self._stop or self._reconfig or self.blocked:
                continue
            target = self._target()
            if target is None:
                self.backoff.on_failure()
                reason, detail = self._miss or ("not_found", None)
                self._dial_state("retrying", reason, detail)
                if self.backoff.failures in (1, 4) or self.backoff.failures % 10 == 0:
                    self._log(f"cannot find '{self.peer_name or self.peer_id}' on this "
                              f"network - is it switched on and waiting for a "
                              f"connection? If it is, its firewall may be dropping "
                              f"the search (UDP {self.port}).")
                continue
            addr, port = target
            self._dial_state("connecting", detail=addr)
            try:
                sock = socket.create_connection((addr, port), timeout=2)
            except OSError as e:
                self.backoff.on_failure()
                self._dial_state("retrying", "unreachable", str(e))
                self._log(f"connect to {addr} failed: {e}")
                if self.backoff.failures == 3:
                    # Three in a row is not a blip. Name the usual cause once,
                    # rather than repeating the same unhelpful line forever. A
                    # firewalled hub looks exactly like a hub that is switched
                    # off, and four hours of "timed out" said neither.
                    self._log(f"three failures in a row - if the other machine "
                              f"IS running, it is probably firewalled. On it, "
                              f"allow inbound TCP {self.port} for Nishro Link.")
                continue
            # Two seconds to connect, but longer for the handshake: a hub's
            # first one after it starts derives its password key (PBKDF2,
            # half a second on a Celeron; more on a busy machine), and with
            # two seconds for that too every attempt could time out while
            # the hub was still working. The same 8 as adding a device.
            sock.settimeout(8)
            ch = protocol.LineChannel(sock)
            try:
                if not self._say_hello(ch, addr, port):
                    self.backoff.on_failure()
                    continue
                self.backoff.on_connected()
                sock.settimeout(None)
                hub = self.trusted_peer or self.peer_name or "hub"
                self._dial_state("connected", detail=hub)
                self._pump(ch, hub, (addr, port))          # registered in the hello
                self.backoff.on_disconnected()
                if not (self._stop or self._reconfig or self.blocked):
                    self._dial_state("retrying", "lost", hub)
            except protocol.ProtocolError as e:
                self._log(f"protocol error: {e}")
                self._dial_state("retrying", "version" if "version" in str(e)
                                 else "protocol", str(e))
                self.backoff.on_disconnected()
            except OSError as e:
                # The connection broke during the handshake: the other side
                # restarted, or closed its listening socket just as we reached
                # it. An ordinary failed attempt - counted, and retried after
                # the usual wait. Left to the supervisor it was logged as "link
                # loop stopped" and retried at once, with no backoff at all.
                self.backoff.on_failure()
                if not (self._stop or self._reconfig):
                    self._dial_state("retrying", "unreachable", str(e))
                    self._log(f"connection to {addr} lost during the handshake: {e}")
            finally:
                ch.close()

    def _target(self):
        """(address, port) to dial this time round, or None if not found.

        The remembered address first - it is usually still right, and trying it
        costs nothing. After it fails (Backoff escalates to "discovery"), or when
        there is none, the peer is looked up by ID, else by name.
        """
        if not (self.peer_name or self.peer_id):
            return (self.peer_addr, self.port) if self.peer_addr else None
        if self.peer_addr and self.backoff.target() == "address":
            return self.peer_addr, self.port
        q = self.peer_id or self.peer_name
        self._dial_state("searching")
        every = self.find(q)
        found = [f for f in every if f.waiting]
        self.last_found = found[0] if found else None
        if not found:
            # Found but not listening means it is in some other group now - a
            # different thing to tell a person than "switched off".
            self._miss = (("not_waiting", every[0].group) if every
                          else ("not_found", q))
            return None
        self._miss = None
        f = found[0]
        if f.addr != self.peer_addr:
            self._log(f"found '{f.name}' at {f.addr}")
        return f.addr, f.port or self.port

    def _expected(self, name: str, dev_id: str) -> bool:
        """Is the machine that answered at this address the one we paired with?"""
        if self.peer_id and dev_id:
            return dev_id == self.peer_id
        if self.peer_name and name:
            return name.casefold() == self.peer_name.casefold()
        return True                  # dialled by bare address: take what is there

    def _say_hello(self, ch, addr=None, port=None) -> bool:
        """The dialler's handshake: True once the hub is ours to be driven by.
        The link is registered inside it, as the hub is counted online; a
        hello that fails after that takes both back, or the pointer could
        cross to a screen with no link to it, and every switch be sent on
        nothing."""
        ok = False
        try:
            ok = self._hello(ch, addr, port)
            return ok
        finally:
            if not ok:
                self._hello_undone(ch)

    def _hello_undone(self, ch) -> None:
        with self._links_lock:
            names = [n for n, l in self.links.items() if l.ch is ch]
            for n in names:
                del self.links[n]
        if names:
            self.trusted_peer = None
            self._act(self.core.link_lost)

    def _hello(self, ch, addr, port) -> bool:
        # The listener challenges us first. Answer it, and challenge back.
        greet = ch.recv()
        if greet is None:
            return False
        if greet.get("t") == "err":
            self._log(f"refused by the other machine: {greet.get('msg')}")
            self._dial_state("retrying", "refused", greet.get("msg"))
            return False
        protocol.check_version(greet)
        if greet.get("t") != "auth" or not greet.get("nonce"):
            self._log("the other machine did not challenge us - it is running an "
                      "older build. Update both sides.")
            return False
        hub = greet.get("node") or "?"
        hub_id = greet.get("id")
        if not self._expected(hub, hub_id):
            # A remembered address that DHCP has since given to another machine
            # running Nishro Link. Nothing has been proved or sent yet; forget
            # the address and look for the right machine by name.
            self._log(f"{addr} is now '{hub}', not '{self.peer_name}' - looking "
                      f"for '{self.peer_name}' on the network instead")
            self.peer_addr = None
            return False
        mine = protocol.nonce()
        self._dial_state("verifying", detail=hub)
        if not greet.get("dh"):
            self._log(f"{hub} runs an older Nishro Link without encryption - "
                      f"update it")
            self._dial_state("retrying", "version", hub)
            return False
        dh_priv, dh_pub = secure.keypair()
        bind = f"{greet['dh']}|{dh_pub}"

        screens = []
        for n in self.core.layout.mine():
            s = self.core.layout.get(n)
            screens.append(dict({"name": n, "w": s.w, "h": s.h},
                                **({"parts": [list(p) for p in s.parts]}
                                   if s.parts else {})))
        k = self._key_for(hub_id)
        ch.send(protocol.hello(
            self.core.node, screens, self.core.policy,
            proof=protocol.proof(k, greet["nonce"], self.core.node, hub, bind),
            chal=mine, resume=self.session, dev_id=self.device_id,
            join=self.joining, version=self.version, dh=dh_pub,
            windows=self.window_can_move(), dragging=self._drag_files_set))

        reply = ch.recv()
        if reply is None:
            return False
        if reply.get("t") == "err":
            code = reply.get("code")
            self._log(f"refused by {hub}: {reply.get('msg')}")
            if code == "removed":
                self._removed_by(hub)
            elif code == "rename" and reply.get("name"):
                self._renamed_to(str(reply["name"]))
            elif code in ("auth", "name"):
                # The same attempt would get the same answer. Stop, and say so,
                # until someone pairs again or switches sharing off and on.
                self.blocked = "wrong_password" if code == "auth" else "name_taken"
                self._dial_state("failed", self.blocked, hub)
                self._event("dial_failed", name=hub, reason=self.blocked)
            else:
                self._dial_state("retrying", "refused", reply.get("msg"))
            return False
        protocol.check_version(reply)

        # Mutual: we do not let anything inject into this machine until it has
        # proved it knows the password too.
        if not protocol.verify(k, mine, hub, self.core.node,
                               reply.get("proof", ""), bind):
            self._log(f"{hub} could not prove it knows the password - refusing to "
                      f"be driven by it")
            self._dial_state("retrying", "impostor", hub)
            return False
        try:
            ch.seal(*secure.session(secure.shared(dh_priv, greet["dh"]), k,
                                    greet["nonce"], mine, "dialer"))
        except secure.SecureError as e:
            self._log(f"{hub}: {e}")
            return False
        self.trusted_peer = hub
        # Whether the hub will move windows with us (R1, N6: an older hub
        # says nothing, which means it will not).
        self.window_peers[hub] = bool(reply.get("windows"))
        self._hub_id = hub_id
        # The hub's layout is the shared truth. It already holds both screens -
        # ours as we reported it a moment ago, and its own - so adopting it
        # wholesale means this machine never has to be told the other one's
        # name, its screen size, or which side it is on. It also means the two
        # can no longer disagree about any of them.
        with self._lock:
            lay_d = reply.get("layout")
            if lay_d:
                try:
                    lay = Desk.from_dict(lay_d, node=self.core.node)
                    if not lay.mine():
                        raise ValueError(
                            f"the hub's layout has no screen owned by "
                            f"{self.core.node!r} - it knows {lay.owners()}")
                    self.core.adopt_layout(lay)
                except (KeyError, ValueError) as e:
                    self._log(f"cannot use the hub's layout: {e}")
                    return False
            if reply.get("screen") not in self.core.layout.names():
                self._log(f"the hub says the cursor is on screen "
                          f"{reply.get('screen')!r}, which is not in the layout "
                          f"it sent. Refusing to start.")
                return False
        self.session = reply.get("session") or self.session
        with self._lock:
            self.core.new_session()
            self.core.on_message(protocol.baton(
                reply["holder"], reply["epoch"], reply["screen"],
                reply.get("x", 0), reply.get("y", 0)))
            # Counted online and registered in one step, once all of the
            # above is taken. In between, a switch moved here (game mode,
            # Caps Lock) went on no link - the hub never heard it, and its
            # own, sent with the welcome, switched it back here. Found
            # running a test of three computers fifteen files at once
            # (2026-12-29). A switch moved before this is not told: the
            # hub's, sent with the welcome, is the group's (test_game).
            self._register(hub, ch, (addr or self.peer_addr, port or self.port))
            self.core.peer_online(hub)
        # Say it out loud, the same words the hub uses. This side used to log
        # only "connected", so the dialling machine's log was the same whether
        # the password had been checked or not - silence standing in for a
        # security property, which is how nobody notices when it stops holding.
        addr = addr or self.peer_addr
        learned = (hub, hub_id or self.peer_id, addr)
        if learned != (self.peer_name, self.peer_id, self.peer_addr):
            # First connection after pairing, or the peer moved or was renamed.
            # Remember all three: the ID so a rename cannot lose it, the address
            # so the next reconnect is instant.
            self.peer_name, self.peer_id, self.peer_addr = learned
            if self.on_paired:
                try:
                    self.on_paired(*learned)
                except Exception as e:
                    self._log(f"could not save the pairing: {e!r}")
        first = self.joining
        self.joining = False
        self._event("connected", name=hub, first=first)
        self._log(f"connected to {hub} at {addr}:{self.port} "
                  f"(password verified both ways)"
                  + ("  (session resumed)" if reply.get("resumed") else ""))
        if not self.pin:
            self._log("WARNING: no password is set, so anything on this network "
                      "that speaks the protocol can connect and drive this machine")
        return True

    def _pump(self, ch, name=None, addr=None) -> None:
        """Read one link until it goes away. Then P2 and P3, immediately.

        On the hub this also routes: a message for another node is passed on
        and not acted on here; one for everybody is passed on AND acted on.
        """
        if name is None:                  # a caller that registered nothing
            name = self.trusted_peer or "peer"
            self._register(name, ch, addr)
        hub = self.core.is_hub
        try:
            while not self._stop:
                msg = ch.recv()
                if msg is None:
                    break
                # Any message at all proves the link is alive, so it feeds the P2
                # watchdog - not just input. Otherwise a holder who is simply not
                # moving the mouse looks exactly like a crashed one.
                with self._lock:
                    self.core.baton.touch()
                t = msg.get("t", "")
                if t in protocol.HOP_LOCAL:
                    self._hop_local(ch, name, msg, t)
                    continue
                if t == "can":
                    # Only from the computer at the other end: a hub older
                    # than this passes on another member's as well.
                    if hub or msg.get("from") in (None, name):
                        self._heard_can(name, msg)
                    continue
                if not hub and t == "removed":
                    self._removed_by(msg.get("by") or name)
                    break
                if not hub and t == "rename" and msg.get("name"):
                    self._renamed_to(str(msg["name"]))
                    continue
                if not hub and t == "fwant":
                    threading.Thread(target=self._files_push_quietly,
                                     args=(msg.get("seq"),), daemon=True).start()
                    continue
                if not hub and t == "wopen":
                    # The hub is lending us a window: dial in to be shown it.
                    threading.Thread(
                        target=self._window_out,
                        args=(str(msg.get("id") or ""), False,
                              msg.get("from") or name),
                        daemon=True, name="window-show").start()
                    continue
                if t == "whome":
                    # tell=False: this IS the telling. Passing it on sent it
                    # straight back and the two of us bounced it for ever.
                    self.bring_windows_home(None, tell=False)
                    continue
                if not hub and t == "set_policy":
                    rights = {k: bool(msg[k]) for k in ("may_drive", "may_be_driven")
                              if k in msg}
                    with self._lock:
                        self.core.policy.update(rights)
                    self._send(dict({"t": "policy"}, **{
                        "may_drive": self.core.may_drive(),
                        "may_be_driven": self.core.may_be_driven()}))
                    self._log(f"{name} set this device's rights: {rights}")
                    self._event("rights_set", name=name)
                    if self.on_policy:
                        try:
                            self.on_policy(dict(self.core.policy))
                        except Exception:
                            pass
                    continue
                if hub and t == "manage":
                    threading.Thread(target=self._manage, args=(msg, name),
                                     daemon=True).start()
                    continue
                if not hub and t == "manage_result":
                    box = self._asked.get(msg.get("rid"))
                    if box is not None:
                        box[1] = {k: msg.get(k) for k in ("ok", "error", "pending")}
                        box[0].set()
                    continue
                if hub and t == "policy":
                    with self._lock:
                        self.core.rights[name] = {
                            "may_drive": bool(msg.get("may_drive", True)),
                            "may_be_driven": bool(msg.get("may_be_driven", True))}
                    self._broadcast_group()
                    continue
                if hub and t == "gamenow":
                    # A member's game mode switch moved there: the group's is
                    # decided here and told to everyone (NodeCore.set_game).
                    self._act(self.core.game_reported, name, msg.get("on"))
                    continue
                if hub and t == "capsnow":
                    # A member's Caps Lock changed there: the group's is
                    # decided here and told to everyone (NodeCore.local_caps)
                    # - never passed on as it came.
                    self._act(self.core.caps_reported, name, msg.get("on"),
                              msg.get("n"))
                    continue
                if not hub and t == "rekey":
                    try:
                        new = protocol.unwrap(
                            msg.get("secret") or {},
                            self._key_for(self._hub_id or self.peer_id),
                            msg.get("a", ""), msg.get("b", ""))
                    except ValueError as e:
                        self._log(f"ignored a new password from {name}: {e}")
                        continue
                    self.pin = pairing.normalise(new)
                    self._log(f"{name} changed the group's password - saved")
                    self._event("rekeyed", name=name, pin=new)
                    continue
                if hub and t == "leave":
                    self._leaving.add(name)   # forgotten as its link closes
                    self._event("left_group", name=name)
                    self._log(f"{name} left the group")
                    continue
                if hub:
                    if t in protocol.HUB_ONLY:
                        continue          # only the hub says these; see protocol
                    msg["from"] = name    # who it came from is ours to say
                    to = msg.get("to")
                    if to and to != self.core.node:
                        self._send(msg)   # someone else's: pass it on, and only that
                        continue
                    if not to:
                        self._send(msg, skip=name)   # everyone's: pass it on too
                if t == "fdrag":
                    self._picture_news(msg, msg.get("from") or name)
                    continue
                if t == "fstop":
                    # Esc where our drag is pictured (_esc_stops_a_drag there).
                    with self._lock:
                        self._cancel_drag(f"Esc on {msg.get('from') or name}")
                    continue
                if t == "fdrop":
                    self._picture_gone(msg.get("from") or name)
                    threading.Thread(target=self._dropped_here,
                                     args=(msg, msg.get("from") or name),
                                     daemon=True, name="files-drop").start()
                    continue
                if t.startswith("clip"):
                    try:
                        self._clip_q.put_nowait(msg)   # never block the reader
                    except queue.Full:
                        pass
                    continue
                self._act(self.core.on_message, msg)
                if (t == "b" and msg.get("k") == "left" and not msg.get("d")
                        and self._picture_from is not None):
                    # The mouse driving this one let go, with a drag pictured
                    # here: over, whatever the computer dragging says next.
                    self._picture_gone(self._picture_from)
                if t == "roster" and not hub and self.on_devices:
                    try:
                        self.on_devices("roster", None,
                                        {"devices": msg.get("devices") or []})
                    except Exception:
                        pass
        except OSError as e:
            self._log(f"link to {name} lost: {e}")
        finally:
            mine = self._unregister(name, ch)
            if mine:
                # A drag's picture from over there goes with the link - on a
                # member, every other computer's comes through this one.
                self._picture_gone(name if hub else self._picture_from)
                if hub:
                    self._act(self.core.peer_lost, name)
                    if name in self._leaving:
                        # Removed, or left on its own: off the arrangement and
                        # out of the list, now that its link is gone.
                        self._leaving.discard(name)
                        self._act(self.core.forget_machine, name)
                        if self.on_devices:
                            try:
                                self.on_devices("forgotten", name, {})
                            except Exception:
                                pass
                    if self.trusted_peer == name:
                        with self._links_lock:
                            self.trusted_peer = next(iter(self.links), None)
                    if self.on_devices:
                        try:
                            self.on_devices("left", name, {})
                        except Exception:
                            pass
                    self._broadcast_group()
                    self._log(f"{name} disconnected"
                              + (f" - {len(self.links)} still connected"
                                 if self.links else " - local input restored"))
                else:
                    self.trusted_peer = None
                    self._act(self.core.link_lost)
                    self._log("disconnected - local input restored")
                    if not (self._stop or self._reconfig or self.blocked):
                        self._event("disconnected", name=name)

    def _hop_local(self, ch, name, msg, t) -> None:
        """Keep-alives answer on the link they came from - routed, a pong would
        have gone to every machine connected to the hub."""
        if t == "ping":
            ch.send(protocol.pong(msg.get("i", 0)))
        elif t == "pong":
            with self._links_lock:
                l = self.links.get(name)
            sent = l.ping_at.pop(msg.get("i"), None) if l else None
            if sent:
                l.rtt_ms = self.rtt_ms = (time.perf_counter() - sent) * 1000.0
        elif t == "err":
            self._log(f"{name} says: {msg.get('msg')}")
        elif t == "reconnect":
            self._reconnect_asked(name, ch)
        # "ka": arriving was its whole job (and it fed the watchdog above)


def _drag_info(paths) -> dict:
    """What a drag's picture is drawn from over there: how many, and the
    first few names, folder or not - never the paths themselves."""
    first = [str(p) for p in list(paths)[:3]]
    return {"n": len(paths),
            "names": [os.path.basename(p.rstrip("/\\")) or p for p in first],
            "dirs": [os.path.isdir(p) for p in first]}


def _grant_msg(g: Grant) -> dict:
    return protocol.baton(g.holder, g.epoch, g.screen, g.x, g.y, g.held)


def _linux_sessions():
    """The session module on Linux, where the pointer is worked out and so is
    put in step (Node._pointer_in_step); None elsewhere, where it is read."""
    if not sys.platform.startswith("linux"):
        return None
    from . import session
    return session
