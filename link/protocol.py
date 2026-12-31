"""Nishro Link wire protocol v2. See DESIGN.md section 6.

Newline-delimited JSON over a persistent TCP socket. Chosen deliberately: input
volume is tiny (~1 KB/s while moving), and reading the wire with `nc` during a
2 a.m. debugging session is worth more than the bytes a binary frame would save.

Canonical key codes on the wire are **Linux evdev KEY_ codes** (see keymap.py).
Windows maps its VK codes to and from these; Linux uses them as-is. So one
machine's keyboard layout never leaks into the protocol.

KEY NAMING. Hot-path messages - positions, buttons, keys, sent hundreds of times
a second - use short keys ("s", "x", "e"). Control messages, sent rarely, spell
their fields out ("screen", "holder", "epoch"). Terseness where it is measured,
readability where it is read.

EPOCHS. Every input message carries "e", the baton epoch it was produced under.
A receiver discards anything whose epoch is not current (is_stale), which is what
makes a handover atomic: events still in flight from the previous holder cannot
land after the baton has moved.

Message shapes:
  handshake  {"t":"auth","v":2,"node":..,"nonce":..}          listener speaks first
             {"t":"hello","v":2,"node":..,"screens":[..],"policy":{..},
              "proof":..,"nonce":..,"resume":<session id>}
             {"t":"welcome","v":2,"node":..,"epoch":N,"holder":..,"layout":{..},
              "screen":..,"x":..,"y":..,"resumed":bool,"session":..}
             {"t":"err","msg":..,"code":..}   code: auth | removed | busy | name
  joining    hello with "join":true      a pairing someone just asked for, not a
                                         reconnect - lets a removed device back in
  inviting   hello with "invite":true    "join MY group": answered by
             {"t":"invite_ok","node":..,"proof":..}, then
             {"t":"invite","hub":..,"hub_id":..,"addr":..,"port":N,"secret":{..}}
             {"t":"invite_done","ok":bool}
  leaving    {"t":"leave"}   peer -> hub          {"t":"removed","by":..} hub -> peer
  editing    {"t":"rename","name":..}             hub -> peer: you are called this now
             {"t":"set_policy","may_drive":b,"may_be_driven":b}   hub -> peer
             {"t":"policy","may_drive":b,"may_be_driven":b}       peer -> hub: mine
  managing   {"t":"manage","rid":..,"op":"rename|remove|rights",..}  peer -> hub
             {"t":"manage_result","rid":..,"ok":b,"error":..}      hub -> that peer
             Any device manages any other; the hub, which keeps the group,
             carries it out.
  checking   hello with "probe":true    "is this the password?" - answered by
             {"t":"probe_ok","node":..,"proof":..} and nothing else: nobody
             joins, so a wrong guess changes nothing on either side
  baton      {"t":"claim","node":..,"reason":"motion"|"click"|"hotkey"}
             {"t":"baton","holder":..,"epoch":N,"screen":..,"x":..,"y":..,
              "held":[..]}
             {"t":"release","node":..}
  input      {"t":"p","e":N,"s":<screen>,"x":0..1,"y":0..1}   absolute, normalised
             {"t":"b","e":N,"k":"left"|"right"|"middle","d":1|0}
             {"t":"w","e":N,"x":dx,"y":dy}                    wheel notches
             {"t":"k","e":N,"c":<evdev code>,"d":1|0|2}  2 = auto-repeat
  caps lock  {"t":"capsnow","on":b,"n":N}             member -> hub: mine changed
             {"t":"caps","on":b,"by":..,"n":N}        hub -> all: the group's
  game mode  {"t":"gamenow","on":b}                   member -> hub: switched there
             {"t":"game","on":b,"by":..}              hub -> all: the group's
             {"t":"held","e":N,"on":b,"s":<screen>,"x":0..1,"y":0..1}
                 -> the computer driving: a game holds the pointer here (or has
                    let it go, and it is at x, y)
             {"t":"r","e":N,"x":dx,"y":dy}            -> that screen's owner: the
                 driving mouse's own counts, for the game holding the pointer
  health     {"t":"ping","i":N} / {"t":"pong","i":N}
  geometry   {"t":"geom","screens":[..]}
  clipboard  {"t":"clipmeta","origin":..,"seq":N,"formats":[..],"bytes":N}
             {"t":"clipget","seq":N,"format":..}
             {"t":"clipdata","seq":N,"format":..,"i":N,"n":N,"v":..}
"""
from __future__ import annotations

import collections
import hashlib
import hmac
import json
import queue
import secrets
import select
import socket
import threading
import time

VERSION = 8
# v8: the link's encryption is X25519 + HKDF-SHA256 + ChaCha20-Poly1305 from
# the `cryptography` library (secure.py); a v7 peer would derive other keys.
# v7: boxes can be resized and machines placed again as copies (desk.py): the
# pointer crosses through compiled doorways, in proportion along a border. A
# v6 peer would read copies as broken screens and cross in the wrong places.
# v6: the link is encrypted (secure.py). "auth" and "hello" carry each side's
# Diffie-Hellman public value, both are bound into the password proofs, and
# every frame after "welcome" is sealed.
# v4: passwords are compared without their dashes (pairing.normalise), and a
# device can be added from either side (invite). A v3 peer would prove a
# different secret and fail as "wrong password" - refused as a version instead.
# v5: what is proved is a slow key derived from the password (pairing.key),
# salted with the hub's ID - which is why "auth" must always carry it.
# v3: the layout is machines with POSITIONS and displays (desk.py), and the
# pointer crosses wherever displays touch. A v2 peer would read that layout as
# screens with no links and could never cross, so it is refused outright, with
# a message saying to update both sides, instead of half working.

# A peer that sends more than this without a newline is not slow, it is broken or
# hostile: drop the connection rather than buffer it. (Input Leap caps at 4 MiB
# and disconnects; the principle is theirs, the number is ours, because our
# messages are small and bulk data does not travel on this channel.)
MAX_LINE = 128 * 1024           # an encrypted line is base64: a third longer

# Clipboard chunk payload, in CHARACTERS. Far under MAX_LINE because JSON
# escaping inflates text badly: json.dumps defaults to ensure_ascii, so a BMP
# character costs 6 bytes (\uXXXX) and an astral one - any emoji - costs 12, as a
# surrogate pair, despite being a single Python character. 4096 * 12 plus frame
# overhead still fits a 64 KiB line with room to spare. Sizing this by len() of
# the raw string would overflow the cap on the first emoji anyone copied.
CLIP_CHUNK = 4096


class ProtocolError(Exception):
    """The peer broke the protocol. Always fatal to the connection."""


def encode(event: dict) -> bytes:
    line = (json.dumps(event, separators=(",", ":")) + "\n").encode("utf-8")
    if len(line) > MAX_LINE:
        raise ProtocolError(f"outbound frame is {len(line)}B, over the {MAX_LINE}B cap")
    return line


def decode(line: bytes) -> dict:
    return json.loads(line.decode("utf-8"))


# ------------------------------------------------------------- negotiation
def check_version(msg: dict) -> int:
    """Validate a peer's hello/welcome. Raises rather than failing later.

    Strict equality: a mismatch is a clean, explainable error instead of a
    puzzling parse failure three messages in. Widen this to a range only when
    there is a real older version worth speaking.
    """
    v = msg.get("v")
    if v != VERSION:
        raise ProtocolError(
            f"protocol version mismatch: peer speaks v{v}, we speak v{VERSION}")
    return v


def is_stale(msg: dict, epoch: int) -> bool:
    """Should this message be discarded because the baton has since moved?

    Control messages carry no epoch and are never stale - they are how the epoch
    changes in the first place.
    """
    e = msg.get("e")
    return e is not None and e != epoch


def _tag(ev: dict, epoch) -> dict:
    if epoch is not None:
        ev["e"] = int(epoch)
    return ev


# -------------------------------------------------------------- the secret
# The shared secret is never sent. Each side proves it knows the secret by
# answering the other's nonce, which means a passive listener on the LAN learns
# nothing they can replay or reuse - and, just as important, the answer goes BOTH
# ways, so a machine will not accept injected keystrokes from something that
# cannot prove it knows the password.
#
# The node names are folded into what gets signed. Without them, a proof made by
# the hub could be reflected straight back at the hub as if the attacker had
# made it.
#
# This is authentication, NOT encryption. Once the two sides trust each other the
# input stream still travels in clear, so this is a trusted-LAN tool until TLS
# lands (DESIGN.md section 8). Saying otherwise would be worse than the gap.


def nonce() -> str:
    return secrets.token_hex(16)


def proof(secret: str, challenge: str, prover: str, verifier: str,
          bind: str = "") -> str:
    """Prove to `verifier` that we know the secret, for this challenge only.
    `bind` ties the proof to both sides' key-exchange values, so a machine in
    the middle cannot swap its own in: it could not remake the proof."""
    msg = f"{challenge}|{prover}|{verifier}" + (f"|{bind}" if bind else "")
    return hmac.new((secret or "").encode(), msg.encode(), hashlib.sha256).hexdigest()


def verify(secret: str, challenge: str, prover: str, verifier: str,
           given: str, bind: str = "") -> bool:
    expect = proof(secret, challenge, prover, verifier, bind)
    return hmac.compare_digest(expect, given or "")


def auth(node: str, chal: str, dev_id: str = None, dh: str = None) -> dict:
    """The listener speaks first, so the caller has something to answer.

    `id` is the device's permanent ID. The caller checks it before going any
    further: an address found by name, or remembered from last time, may since
    have been handed to a different machine, and connecting to the wrong one
    should end here rather than at a password failure nobody can explain.
    """
    ev = {"t": "auth", "v": VERSION, "node": node, "nonce": chal}
    if dev_id:
        ev["id"] = dev_id
    if dh:
        ev["dh"] = dh
    return ev


# --------------------------------------------------------------- handshake
def hello(node: str, screens, policy: dict = None, pin: str = "",
          resume: str = None, proof: str = None, chal: str = None,
          dev_id: str = None, join: bool = False, invite: bool = False,
          probe: bool = False, version: str = None, dh: str = None,
          files: dict = None, window: dict = None,
          windows: bool = False, dragging: bool = True) -> dict:
    """Both peers send this; neither is 'the client'.

    `proof` answers the listener's challenge; `chal` is our own challenge for it
    to answer in return. `pin` is the old plaintext field, kept only so a v2 peer
    that has not been updated still gets a clear rejection rather than a
    confusing hang.

    `resume` is a session id from a previous connection. It gates BULK state
    only - file offsets, the last clipboard announcement. Input state is never
    resumed.
    """
    ev = {"t": "hello", "v": VERSION, "node": node, "screens": list(screens)}
    if dev_id:
        ev["id"] = dev_id
    if policy:
        ev["policy"] = dict(policy)
    if proof:
        ev["proof"] = proof
    if chal:
        ev["nonce"] = chal
    if pin:
        ev["pin"] = pin
    if resume:
        ev["resume"] = resume
    if join:
        ev["join"] = True
    if invite:
        ev["invite"] = True
    if probe:
        ev["probe"] = True
    if version:
        ev["version"] = version         # the program's, for the device list
    if dh:
        ev["dh"] = dh
    if files:
        ev["files"] = dict(files)       # {"want": "pull"|"push", "seq": n}
    if window:
        ev["window"] = dict(window)     # {"id": n} - a moved window's channel
    if windows:
        ev["windows"] = True            # this computer will move windows (R1)
    if not dragging:
        ev["dragging"] = False          # files are not dragged from it: can()
    return ev


def can(windows: bool, dragging: bool) -> dict:
    """What this computer will do from now on - to the hub, and from the hub
    to its members - sent when a switch or the mode changes. The handshake
    says the same, but a change used to wait for the next one.

    `windows`: it moves windows to and from the other (R1). `dragging`:
    files can be dragged from it over the edge. Where they cannot, nothing
    over there could catch the drag, so whoever drives it keeps the pointer
    on it while the left button is held (NodeCore._advance) - which is why
    every computer is told, by the hub, in its list of devices. An older one
    ignores all of this, and a drag it lets leave is stopped with Esc where
    it is let go of (Node._play_owed), as a drag with no pad always was.
    """
    return {"t": "can", "windows": bool(windows), "dragging": bool(dragging)}


def welcome(node: str, epoch: int, holder: str, layout: dict, screen: str,
            x: int = 0, y: int = 0, resumed: bool = False,
            session: str = None, proof: str = None, windows: bool = False) -> dict:
    ev = {"t": "welcome", "v": VERSION, "node": node, "epoch": int(epoch),
          "holder": holder, "layout": layout, "screen": screen,
          "x": int(x), "y": int(y), "resumed": bool(resumed)}
    if windows:
        # This computer will move windows to and from the other (R1). Absent
        # on an older peer, which is how it says it cannot (N6).
        ev["windows"] = True
    if session:
        ev["session"] = session
    if proof:
        ev["proof"] = proof          # our answer to the caller's challenge
    return ev


def err(msg: str, code: str = None) -> dict:
    """A refusal. `code` is for the program - "auth" is a wrong password, which
    the dialling side must stop retrying and ask a person about - and `msg` is
    for the person."""
    ev = {"t": "err", "msg": msg}
    if code:
        ev["code"] = code
    return ev


# ----------------------------------------------------- joining and leaving
# Adding a device from EITHER side. "Join" is the simple one: the new device
# types the group's password and dials the hub. "Invite" is the other way
# round: a device already in a group types the NEW device's password, proves
# it, and tells the new device where the group is and what its password is.
#
# That password must not cross the network in the clear - anything that heard
# it could join the group. So it is wrapped under a key only the two ends can
# make: the new device's password, which both know and never send, mixed with
# both challenges from this handshake. An eavesdropper has the challenges and
# the proofs, which let it guess the new device's password offline - the same
# exposure every handshake has, and the reason passwords are generated (59
# bits). HMAC-SHA256 as a keystream and as a MAC: the standard library only.

def wrap(secret: str, pin: str, chal_a: str, chal_b: str) -> dict:
    """`secret` sealed under `pin` and two fresh challenges (secure.wrap:
    HKDF-SHA256 and ChaCha20-Poly1305)."""
    from . import secure
    return {"ct": secure.wrap((secret or "").encode("utf-8"), pin, chal_a, chal_b)}


def unwrap(box: dict, pin: str, chal_a: str, chal_b: str) -> str:
    """The secret, or ValueError if it was not sealed with this pin."""
    from . import secure
    try:
        ct = box["ct"]
    except (KeyError, TypeError) as e:
        raise ValueError(f"not a wrapped secret: {e!r}") from None
    try:
        return secure.unwrap(ct, pin, chal_a, chal_b).decode("utf-8")
    except secure.SecureError as e:
        raise ValueError(f"the secret was not sealed with this password ({e})") \
            from None
    except UnicodeDecodeError:
        raise ValueError("the secret is not text") from None


def invite_ok(node: str, proof: str) -> dict:
    return {"t": "invite_ok", "v": VERSION, "node": node, "proof": proof}


def invite(hub: str, hub_id: str, addr: str, port: int, secret: dict) -> dict:
    return {"t": "invite", "hub": hub, "hub_id": hub_id, "addr": addr,
            "port": int(port), "secret": secret}


def invite_done(ok: bool, msg: str = "") -> dict:
    ev = {"t": "invite_done", "ok": bool(ok)}
    if msg:
        ev["msg"] = msg
    return ev


def removed(by: str) -> dict:
    return {"t": "removed", "by": by}


def leave() -> dict:
    return {"t": "leave"}


# ------------------------------------------------------------------- baton
def claim(node: str, reason: str = "motion") -> dict:
    return {"t": "claim", "node": node, "reason": reason}


def baton(holder: str, epoch: int, screen: str, x: int = 0, y: int = 0,
          held=()) -> dict:
    """The hub's authoritative answer to who is driving.

    Carries the held-key set so the new holder makes its state match rather than
    inferring it from a stream whose start it may have missed - the self-healing
    form of P3. (It once had room for the lock keys too, "toggles", which no
    version ever filled; Caps Lock has messages of its own, caps and capsnow.)
    """
    return {"t": "baton", "holder": holder, "epoch": int(epoch), "screen": screen,
            "x": int(x), "y": int(y), "held": [int(c) for c in held]}


def release(node: str) -> dict:
    """Hand the baton back voluntarily (failsafe, sleep, policy change)."""
    return {"t": "release", "node": node}


# ------------------------------------------------------------------- input
def pos(screen: str, nx: float, ny: float, epoch=None) -> dict:
    """Absolute cursor position, normalised to the destination screen.

    Normalised rather than pixels so a peer that changes resolution mid-session
    lands somewhere sane instead of off-screen. Absolute rather than a delta
    because LineChannel drops under pressure by design, and a dropped delta is a
    permanent offset while a dropped position costs one stale frame.
    """
    return _tag({"t": "p", "s": screen,
                 "x": round(float(nx), 5), "y": round(float(ny), 5)}, epoch)


def button(k: str, down: bool, epoch=None) -> dict:
    return _tag({"t": "b", "k": k, "d": 1 if down else 0}, epoch)


def wheel(dx: int, dy: int, epoch=None) -> dict:
    return _tag({"t": "w", "x": int(dx), "y": int(dy)}, epoch)


KEY_UP, KEY_DOWN, KEY_REPEAT = 0, 1, 2


def key(code: int, down, epoch=None) -> dict:
    """`down` is a bool, or KEY_REPEAT for auto-repeat.

    Auto-repeat has to travel as its own value, not as another KEY_DOWN. Holding
    a key on Windows produces a stream of key-DOWN events, and forwarding those
    verbatim gave Linux duplicate presses with no release between them: libinput
    filters them, and each one restarts the compositor's repeat timer so it never
    reaches the repeat delay. Holding "d" typed exactly one d.

    int() over both bool and int: True is 1 and False is 0 in Python, so one
    field carries all three states without callers having to care which they hold.
    """
    return _tag({"t": "k", "c": int(code), "d": int(down)}, epoch)


# ---------------------------------------------------------------- Caps Lock
# One for the whole group (NodeCore.local_caps): a member says its own
# changed, the hub decides in the order they reach it and tells everyone.
# Both are new in 1.2.0: an older computer ignores them, and keeps its own.
def caps_now(on: bool, n: int) -> dict:
    """A member's Caps Lock changed there - its change number `n` - for the
    hub. An older hub passes it on to everyone, who take no notice."""
    return {"t": "capsnow", "on": bool(on), "n": int(n)}


def caps(on: bool, by: str = "", n: int = 0) -> dict:
    """The group's Caps Lock, from the hub: `by` changed it, in its change
    number `n` - so a member can tell the answer to its own change from what
    was decided before it reached the hub. Nobody's (by "") for a computer
    that has just joined."""
    return {"t": "caps", "on": bool(on), "by": str(by), "n": int(n)}



# --------------------------------------------------------------- game mode
# One switch for the whole group, like Caps Lock (NodeCore.set_game): a member
# says its switch moved, the hub decides and tells everyone. While it is on,
# a computer whose screen has the pointer watches for a game holding it -
# hidden and held in place, as a game or a browser's pointer lock does - and
# tells the computer driving; that one then sends its mouse's own movement,
# `r`, instead of positions, and the pointer stays in the game: no edge is
# crossed until the game lets go. All four are new in 1.3.0. An older
# computer ignores them: it never says `held`, so it is never sent `r`.
def game_now(on: bool) -> dict:
    """A member's game mode switch moved there, for the hub to make the
    group's. An older hub passes it on to everyone, who take no notice."""
    return {"t": "gamenow", "on": bool(on)}


def game(on: bool, by: str = "") -> dict:
    """The group's game mode, from the hub; `by` switched it (empty for a
    computer that has just joined)."""
    return {"t": "game", "on": bool(on), "by": str(by)}


def held(on: bool, screen: str, nx: float, ny: float, epoch=None) -> dict:
    """From the computer the pointer is on, to the one driving it: a game
    holds the pointer here now - or has let go of it, and it is at nx, ny on
    `screen` (normalised, as `pos`), where the driving computer picks it up."""
    return _tag({"t": "held", "on": bool(on), "s": screen,
                 "x": round(float(nx), 5), "y": round(float(ny), 5)}, epoch)


def rel(dx: int, dy: int, epoch=None) -> dict:
    """Movement for a game that holds the pointer: the driving mouse's own
    counts, which a game reads as its own mouse's. Unlike a position, no
    frame of these may be lost - each is part of a turn - so they are added
    together, never dropped (collapse, LineChannel.send)."""
    return _tag({"t": "r", "x": int(dx), "y": int(dy)}, epoch)

# ------------------------------------------------------------------ health
def ping(i: int) -> dict:
    return {"t": "ping", "i": int(i)}


def pong(i: int) -> dict:
    return {"t": "pong", "i": int(i)}


def layout_msg(layout: dict, placement=None) -> dict:
    """The arrangement, from the hub, which keeps the one true copy.

    Sent after the handshake and again whenever the arrangement changes. It used
    to travel only in the handshake, so a change made mid-session reached the
    hub and not the peer - and whichever machine held the baton decided where
    the cursor crossed, using its own copy. The user dragged the AIO to the left,
    pressed Apply, and pushing right still went to the AIO.
    """
    return {"t": "layout", "layout": layout, "placement": list(placement or [])}


def roster(online, devices=None) -> dict:
    """Who is connected, from the hub, to everyone - on every join and leave.

    A peer talks only to the hub, so without this it could not know which
    other machines are there: pushing the pointer at a device that had left
    would freeze it, and one that had just joined could not be reached.
    """
    ev = {"t": "roster", "online": sorted(online)}
    if devices is not None:
        ev["devices"] = list(devices)
    return ev


def geom(screens) -> dict:
    """This machine's displays changed - a monitor plugged in or unplugged."""
    return {"t": "geom", "screens": list(screens)}


# Messages only the hub may originate. A peer that sends one is not relayed
# and not believed: every member of the group knows the password, but only the
# hub decides who holds control, what the arrangement is and who is here - and
# what the group's Caps Lock and game mode are, from what the members say.
HUB_ONLY = frozenset({"baton", "layout", "roster", "welcome", "removed",
                      "rekey", "rename", "set_policy", "manage_result", "caps",
                      "game"})

# Answered on the link they arrived on, never routed or relayed.
HOP_LOCAL = frozenset({"ping", "pong", "err", "ka", "reconnect"})


def reconnect() -> dict:
    """Reconnect was chosen at the other end of this link, which drops it
    now: drop it too, start the paste helper fresh, and link again
    (Node.reconnect). New after 1.3 - an older computer takes no notice,
    and only sees its link drop."""
    return {"t": "reconnect"}


def find(screen: str, nx: float, ny: float) -> dict:
    """Show where the pointer is, on `screen` - the machine it is on. Where
    it is, as for `p`; the machine showing it may look for itself."""
    return {"t": "find", "s": screen, "x": round(float(nx), 5),
            "y": round(float(ny), 5)}


def keep_awake() -> dict:
    """Nothing to say - said so that the radio stays awake. See
    Node._keep_awake: Wi-Fi power saving held back what arrived after a quiet
    moment by up to a tenth of a second."""
    return {"t": "ka"}


def arrange(placement) -> dict:
    """A machine that is not the hub asks the hub to rearrange the desk."""
    return {"t": "arrange", "placement": list(placement)}


# --------------------------------------------------------------- clipboard
def clipmeta(origin: str, seq: int, formats, nbytes: int, tops=None) -> dict:
    """Announce a clipboard change. The data itself is only sent if asked for.

    `origin` and `seq` stop a change echoing back to the machine it came from,
    which matters now that any node may originate one. `tops`, for files
    (files.Offer.tops, new in 1.3.0): their top-level names, kinds and sizes,
    for a computer that holds a paste as stand-ins of them until it comes
    (standins.py). An older one ignores it.
    """
    msg = {"t": "clipmeta", "origin": origin, "seq": int(seq),
           "formats": list(formats), "bytes": int(nbytes)}
    if tops:
        msg["tops"] = [{"n": str(t["n"]), "d": bool(t["d"]), "s": int(t["s"])}
                       for t in tops]
    return msg


def clipget(seq: int, fmt: str = "text") -> dict:
    return {"t": "clipget", "seq": int(seq), "format": fmt}


def clipdata(seq: int, fmt: str, i: int, n: int, v: str) -> dict:
    return {"t": "clipdata", "seq": int(seq), "format": fmt,
            "i": int(i), "n": int(n), "v": v}


def collapse(batch, stats=None) -> list:
    """A batch of queued frames, minus any position superseded by the very
    next frame: same screen, same epoch, same addressee, and nothing else
    between them. Order is kept; nothing but a stale position is removed.
    Movement for a game (`r`) next to more of the same is added into one
    frame: the same movement, in fewer frames."""
    out = []
    for ev in batch:
        prev = out[-1] if out else None
        if _adds_to(prev, ev):
            out[-1] = _added(prev, ev)
            if stats is not None:
                stats.coalesced += 1
            continue
        if (type(ev) is dict and type(prev) is dict and ev.get("t") == "p"
                and prev.get("t") == "p" and prev.get("s") == ev.get("s")
                and prev.get("e") == ev.get("e") and prev.get("to") == ev.get("to")
                and len(prev) == len(ev)):
            out[-1] = ev
            if stats is not None:
                stats.coalesced += 1
            continue
        out.append(ev)
    return out


class _Seal:
    """A marker in the send queue: encrypt everything after it."""

    def __init__(self, sealer):
        self.sealer = sealer


def _adds_to(prev, ev) -> bool:
    """Is `ev` more game movement for the same computer, in the same epoch,
    just after `prev`? Then the two are one movement (collapse)."""
    return (type(ev) is dict and type(prev) is dict and ev.get("t") == "r"
            and prev.get("t") == "r" and prev.get("e") == ev.get("e")
            and prev.get("to") == ev.get("to") and len(prev) == len(ev))


def _added(prev: dict, ev: dict) -> dict:
    return dict(prev, x=int(prev.get("x", 0)) + int(ev.get("x", 0)),
                y=int(prev.get("y", 0)) + int(ev.get("y", 0)))


def _sheddable(frame) -> bool:
    """May a full queue let this frame go? A pointer position only: the next
    one replaces it (pos). Never a key, a button, a marker or the close."""
    return type(frame) is dict and frame.get("t") == "p"


class LineChannel:
    """Buffered newline-delimited JSON over a socket.

    send() NEVER blocks the calling thread and never touches the socket
    directly: it enqueues onto a bounded queue that a single dedicated sender
    thread drains. This matters because capture calls send() from inside a
    WH_MOUSE_LL hook callback - if that callback blocks on real network I/O (a
    stalled Wi-Fi link, a slow receiver, a reconnect), Windows freezes ALL mouse
    input system-wide for as long as the callback takes to return. Queueing
    removes that class of bug entirely: a stalled connection can only fill the
    queue and start dropping the newest events (acceptable - a stale position is
    corrected by the next one; a frozen real mouse is not), never block the
    caller. That is P1.
    """

    def __init__(self, sock: socket.socket, queue_size: int = 512):
        self.sock = sock
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass     # not TCP (a local socket pair on Linux): nothing to delay
        self._buf = b""
        self._lines = collections.deque()   # complete frames not yet returned
        self.coalesced = 0                  # positions superseded before sending
        self._opener = None           # set once the handshake has keyed the link
        # When a frame last arrived. The link's owner reads it to tell a quiet
        # link (pings still coming) from a dead one (nothing at all).
        self.heard = time.monotonic()
        self._q: queue.Queue = queue.Queue(maxsize=queue_size)
        self._dropped = 0
        self._sender = threading.Thread(target=self._send_loop, daemon=True)
        self._sender.start()

    def backlog(self) -> int:
        """Frames queued and not yet sent."""
        return self._q.qsize()

    def ready(self) -> bool:
        """Would recv() return at once - a frame already read, the far side's
        bytes, or its hang-up? For a side that only sends, to hear a stop
        without waiting for one (files.send_over)."""
        if self._lines:
            return True
        try:
            readable, _, _ = select.select([self.sock], [], [], 0)
        except (OSError, ValueError):
            return True               # closed under us: recv() says so
        return bool(readable)

    @property
    def dropped(self) -> int:
        """How many events the queue has shed. The control API reports this -
        a rising number is the honest answer to 'why does it feel laggy'."""
        return self._dropped

    def send(self, event: dict) -> None:
        """Queue an event. Never blocks, and never keeps stale frames over fresh
        ones.

        When the queue is full the link is not keeping up, and what we discard
        matters. Dropping the INCOMING event leaves a backlog of stale positions
        to deliver, so the cursor arrives late and keeps arriving late - the
        queue becomes a latency buffer. Since positions are absolute, the newest
        frame is the only accurate one, so we make room by discarding the OLDEST
        instead. Queue depth then bounds how far behind we can ever be rather
        than how much lag we accumulate.
        """
        try:
            self._q.put_nowait(event)
            return
        except queue.Full:
            pass
        # Only a POSITION may go: the next one replaces it. A key's or a
        # button's release shed here stays down over there - reported
        # 2026-11-21, Ctrl held on after a stall of a few seconds, scrolling
        # zooming until it was pressed again. Still never a wait (P1).
        with self._q.mutex:
            q = self._q.queue
            if q and _adds_to(q[-1], event):
                # A game's movement is never lost: added to the last one
                # queued, it goes out with it - nothing is dropped.
                q[-1] = _added(q[-1], event)
                return
            for i, old in enumerate(q):
                if _sheddable(old):
                    del q[i]
                    break
            else:
                if _sheddable(event):
                    self._dropped += 1  # nothing else may go: the new position does
                    return
                if q:
                    q.popleft()         # only frames that matter: the oldest, as before
            self._dropped += 1
            q.append(event)
            self._q.not_empty.notify()

    def seal(self, sealer, opener) -> None:
        """Encrypt from here on. Sending switches in the queue - frames already
        queued (the welcome) go as they were - and receiving switches now: the
        caller does this between the last plain frame and the first sealed one."""
        self._opener = opener
        self._q.put(_Seal(sealer))

    def detach(self, flush: float = 2.0):
        """Hand the connection over to a channel that frames its own way from
        here on - the window channel's binary frames (winmove.BinChannel).

        What is queued goes out first (the handshake's last answer, the switch
        to sealing) and the sending thread stops. Bytes already read past the
        last line are handed over too: recv() splits each read at every
        newline, and binary bytes hold newlines, so they are put back exactly
        as they came. Returns (socket, those bytes)."""
        try:
            self._q.put(None, timeout=flush)
        except queue.Full:
            raise ProtocolError("could not hand the connection over: "
                                "its queue stayed full") from None
        self._sender.join(flush)
        if self._sender.is_alive():
            raise ProtocolError("could not hand the connection over: still sending")
        rest = b"".join(line + b"\n" for line in self._lines) + self._buf
        self._lines.clear()
        self._buf = b""
        return self.sock, rest

    def _send_loop(self) -> None:
        """Drain the queue into the socket.

        Whatever is waiting goes out in ONE write - one system call, and with
        TCP_NODELAY one packet, instead of one each. A mouse reports up to a
        thousand times a second; written one by one, the queue filled faster
        than it drained and the cursor ran tens of milliseconds behind.

        And a position that a newer one for the same screen replaces before it
        was sent is not sent at all (collapse): positions are absolute, so
        only the newest can matter. Nothing else is merged or reordered.
        """
        sealer = None
        while True:
            batch = [self._q.get()]
            while len(batch) < 512:
                try:
                    batch.append(self._q.get_nowait())
                except queue.Empty:
                    break
            out = []
            done = False
            for event in collapse(batch, self):
                if event is None:            # shutdown sentinel from close()
                    done = True
                    break
                if isinstance(event, _Seal):
                    sealer = event.sealer    # frames after it are sealed
                    continue
                try:
                    line = encode(event)
                    if sealer is not None:
                        line = sealer.seal(line[:-1]) + b"\n"
                    out.append(line)
                except ProtocolError:
                    self._dropped += 1   # our own bug: oversized frame. Don't die for it.
            if out:
                try:
                    self.sock.sendall(b"".join(out))
                except OSError:
                    pass  # connection is broken; recv() elsewhere will notice
            if done:
                return

    def recv(self) -> dict | None:
        """Return the next event, or None when the peer closes the connection.

        Raises ProtocolError on a frame that is oversized or undecodable. Without
        the cap a peer that never sends a newline grows _buf until the process
        dies - a free denial of service against a machine that owns a mouse.
        """
        # One read can carry many frames now that the sender batches them:
        # split them all at once, rather than copying the rest of the buffer
        # once per frame.
        while not self._lines:
            if len(self._buf) > MAX_LINE:
                raise ProtocolError(
                    f"peer sent {len(self._buf)}B with no frame end; cap is {MAX_LINE}B")
            chunk = self.sock.recv(65536)
            if not chunk:
                return None
            *frames, self._buf = (self._buf + chunk).split(b"\n")
            self._lines.extend(frames)
        line = self._lines.popleft()
        self.heard = time.monotonic()
        if len(line) > MAX_LINE:
            raise ProtocolError(f"frame is {len(line)}B, over the {MAX_LINE}B cap")
        if self._opener is not None:
            from .secure import SecureError
            try:
                line = self._opener.open(line)
            except SecureError as e:
                raise ProtocolError(str(e)) from None
        try:
            return decode(line)
        except (ValueError, UnicodeDecodeError) as e:
            raise ProtocolError(f"undecodable frame: {e}") from None

    def close(self, flush: float = 0.0) -> None:
        """Close. With `flush`, first give what is queued up to that many
        seconds to go out - a last "you were removed" or "I am leaving" is
        worthless if the socket closes under it."""
        try:
            if flush:
                self._q.put(None, timeout=flush)
                self._sender.join(flush)
            else:
                self._q.put_nowait(None)   # wake the sender to exit
        except queue.Full:
            # Full: the link has stalled, and what is queued will not go now -
            # the socket closes below. The word to stop must go in all the
            # same. Without it the sender, let go once the socket closed,
            # waited on its queue for as long as the program ran: one thread,
            # and every frame it held, for each link closed after a stall.
            with self._q.mutex:
                self._q.queue.clear()
                self._q.queue.append(None)
                self._q.not_empty.notify()
        try:
            # A reader blocked in recv() on another thread: on Windows close()
            # wakes it, on Linux only shutdown() does - without it, a link
            # closed because the far side went silent stays blocked for good.
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
