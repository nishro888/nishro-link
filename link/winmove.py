"""Moving windows between computers: the window channel.

The full design is docs/moving-windows.md. This module holds the one piece
that is the same on every system - the window channel's transport - so it can
be built and tested on its own, before any of the system-specific capture,
hiding or framing is written.

A moved window's pictures must never queue in front of the pointer, so they
travel on a connection of their own, dialled and proved exactly like the link
(node.py does the handshake, as it does for the files channel). Once proved,
the connection is handed to a BinChannel here: sealed binary frames, length
first, so a picture pays no base64 and no 128 KB line cap.
"""
from __future__ import annotations

import json
import os
import pathlib
import queue
import socket
import struct
import threading
import time


# A frame bigger than this is broken or hostile, not a picture: a whole
# 1920x1080 picture raw is ~8 MB, and pictures travel compressed. The cap is
# generous so a burst of changed regions still fits, but bounded so a bad
# length cannot make us try to read gigabytes.
MAX_FRAME = 48 * 1024 * 1024
_LEN = struct.Struct(">I")              # a frame's length: 4 bytes, big-endian
_HDR = struct.Struct(">H")              # the header's length inside a frame

MAX_SIDE = 8192                 # pixels; no real window is wider or taller
MAX_REGIONS = 256               # changed rectangles in one picture, at most
AHEAD = 2                       # pictures sent and not yet shown, at most
MOST_AWAY = 4                   # windows on another screen at once (R8)
# Every frame draws these eight pixels - green and magenta, alternating - in
# the bottom-right corner of the window it shows. GNOME's own dialog says
# nothing of the window the person chose to share, so a FRAME chosen there
# (another computer's window, shown here) can only be told by its picture,
# and is refused: it would be shown back to its own computer, or on, in a
# frame of a frame. No window draws exactly this in that place.
FRAME_MARK = ((0, 255, 0), (255, 0, 255)) * 4
TILE = 64                       # pictures are compared in squares this big
CODECS = ("jpeg", "png", "raw")

MAX_FPS = 25.0                  # pictures a second, at most
IDLE_S = 0.2                    # how often to look again while nothing changes
KEYFRAME_S = 10.0               # the whole picture again this often, regardless
READY_S = 20.0                  # how long home waits for the frame to appear
# How long either end of a moved window hears nothing before it takes the
# other end for gone: that computer asleep or off the network, or a part of
# Nishro Link hung, its connection still open. Nothing else would notice:
# a window channel waits as long as it takes (node._window_channel), and a
# link that drops leaves the window channels be. A live session is never
# this quiet - a still window's whole picture goes every KEYFRAME_S, and is
# acknowledged. While the frame opens, nothing comes, and READY_S decides.
QUIET_S = 15.0

# Why a moved window stopped being away - what the node logs and the tray says.
HOME = "home"                   # asked for, by either side
GONE = "gone"                   # the program's window ended
DROPPED = "dropped"             # the channel or the link broke
STOPPED = "stopped"             # Nishro Link is shutting down, or the switch went off
FAILED = "failed"               # something went wrong; the window comes home


class ChannelError(Exception):
    """The window channel broke: a bad length, a frame that would not
    decrypt, or the far end hung up. Always ends the channel (and with it the
    moved window, which comes home)."""


class BadMessage(ChannelError):
    """The far end sent something impossible - a region longer than the bytes
    that came, a header that is not an object, a picture before the size.

    Kept apart from a channel that merely broke, because the two mean
    different things to whoever reads the log: this is a peer that is newer,
    or has a bug, not a network that went away. Both bring the window home.
    """


# ------------------------------------------------------------------ messages
# Every frame is a 2-byte header length, a small JSON header, then the
# payload as it is - so a picture's bytes are never escaped into JSON (which
# would cost base64 again) and a header stays cheap to read.
#
# home -> away   meta (title, size), pic (a picture's changed regions), gone
# away -> home   ready, ack, in (input), size, close, home
#
# Unknown message types and unknown header fields are ignored by both ends,
# which is what lets a later 1.x add to this without breaking an older one.

def pack(header: dict, payload: bytes = b"") -> bytes:
    """One frame's bytes, for BinChannel.send."""
    head = json.dumps(header, separators=(",", ":")).encode("utf-8")
    if len(head) > 0xFFFF:
        raise ChannelError(f"a window message header is {len(head)}B, over 65535B")
    return _HDR.pack(len(head)) + head + payload


def unpack(frame: bytes):
    """(header, payload) from one frame. Raises ChannelError on anything
    malformed - the far end is proved, but a proved peer can still be a
    newer or buggier version, and a short frame must not raise IndexError
    deep inside a session."""
    if len(frame) < _HDR.size:
        raise BadMessage("a window message with no header length")
    (n,) = _HDR.unpack(frame[:_HDR.size])
    end = _HDR.size + n
    if len(frame) < end:
        raise BadMessage(f"a window message says its header is {n}B, "
                           f"but only {len(frame) - _HDR.size}B followed")
    try:
        header = json.loads(frame[_HDR.size:end].decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise BadMessage(f"a window message header that will not read: {e}") from None
    if not isinstance(header, dict):
        raise BadMessage("a window message header that is not an object")
    return header, frame[end:]


def pic(n: int, regions) -> bytes:
    """A picture frame. `regions` is (x, y, w, h, codec, bytes) for each
    changed rectangle; their bytes go in the payload one after another, and
    the header says how long each is."""
    if len(regions) > MAX_REGIONS:
        raise ChannelError(f"{len(regions)} changed regions, over {MAX_REGIONS}")
    out, parts = [], []
    for x, y, w, h, codec, data in regions:
        if codec not in CODECS:
            raise ChannelError(f"unknown codec {codec!r}")
        out.append([int(x), int(y), int(w), int(h), codec, len(data)])
        parts.append(bytes(data))
    return pack({"t": "pic", "n": int(n), "r": out}, b"".join(parts))


def regions(header: dict, payload: bytes):
    """The regions of a picture frame, as (x, y, w, h, codec, bytes).

    Every length and size is checked against the payload actually received:
    a header that claims more than arrived, or a rectangle outside any real
    window, is refused rather than trusted."""
    rows = header.get("r")
    if not isinstance(rows, list):
        raise BadMessage("a picture with no regions")
    if len(rows) > MAX_REGIONS:
        raise BadMessage(f"a picture with {len(rows)} regions, over {MAX_REGIONS}")
    out, at = [], 0
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            raise BadMessage("a picture region that is not x, y, w, h, codec, length")
        x, y, w, h, codec, length = row[:6]
        try:
            x, y, w, h, length = int(x), int(y), int(w), int(h), int(length)
        except (TypeError, ValueError):
            raise BadMessage("a picture region with numbers that are not numbers") \
                from None
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > MAX_SIDE or y + h > MAX_SIDE:
            raise BadMessage(f"a picture region outside any real window: "
                               f"{w}x{h} at {x},{y}")
        if codec not in CODECS:
            raise BadMessage(f"a picture region in an unknown codec {codec!r}")
        if length < 0 or at + length > len(payload):
            raise BadMessage("a picture region longer than the bytes that arrived")
        out.append((x, y, w, h, codec, payload[at:at + length]))
        at += length
    if at != len(payload):
        raise BadMessage(f"a picture with {len(payload) - at}B more than its "
                           f"regions account for")
    return out


def changed(old: bytes, new: bytes, w: int, h: int, tile: int = TILE, was=None):
    """The rectangles covering every pixel that differs between two pictures.

    Both are BGRA, top row first, 4 bytes a pixel, w*h*4 long. Compared in
    squares of `tile` pixels, because comparing and sending pixel-perfect
    rectangles costs more than sending a few unchanged pixels along with the
    changed ones. Neighbouring changed squares are joined into as few
    rectangles as possible: a run across a row first, then a run of identical
    runs down the rows, so a changed line of text becomes one rectangle
    rather than twenty.

    `old` empty means everything changed: the whole picture comes back as one
    rectangle. So does a resize - pass `was`, the (width, height) `old` was
    captured at, and the whole picture is sent whenever it differs. Length
    alone cannot tell: a window resized from 64x16 to 32x32 has a picture of
    exactly the same number of bytes, and comparing those tile by tile would
    report nothing changed and leave the frame showing the old shape for
    ever. The length check stays as a cheap second guard.
    """
    need = w * h * 4
    if w <= 0 or h <= 0:
        return []
    if len(new) < need:
        raise ValueError(f"a {w}x{h} picture needs {need}B, got {len(new)}B")
    if was is not None and tuple(was) != (w, h):
        return [(0, 0, w, h)]
    if len(old) != len(new):
        return [(0, 0, w, h)]
    if old == new:
        # By far the commonest case - a window nobody is touching. One
        # comparison of the whole picture, done in C, instead of walking
        # every square of it.
        return []
    stride = w * 4
    cols = (w + tile - 1) // tile
    rows = (h + tile - 1) // tile
    # Plain bytes slices, not memoryview: slicing copies, but then `==` is a
    # memcmp, where comparing two memoryviews goes a slower way round -
    # measured four times slower here, and this is the hot path of the whole
    # feature (a band of rows: 0.27 ms against 1.05 ms).
    o, n = bytes(old), bytes(new)
    out = []
    open_runs: dict = {}          # (first col, last col + 1) -> index in out
    for r in range(rows):
        y0, y1 = r * tile, min((r + 1) * tile, h)
        # The whole band of rows at once first: typing changes one band out
        # of ten, and skipping the other nine whole saves most of the work.
        if o[y0 * stride:y1 * stride] == n[y0 * stride:y1 * stride]:
            open_runs = {}
            continue
        # And within the band, which rows differ - a whole row at a time,
        # again in C. Typing changes a line or two of the sixty-four in a
        # band, and only those rows are then looked at square by square.
        hot = [y for y in range(y0, y1)
               if o[y * stride:(y + 1) * stride] != n[y * stride:(y + 1) * stride]]
        dirty = [False] * cols
        for c in range(cols):
            a, b = c * tile * 4, min((c + 1) * tile, w) * 4
            for y in hot:
                base = y * stride
                if o[base + a:base + b] != n[base + a:base + b]:
                    dirty[c] = True
                    break
        runs, c = [], 0
        while c < cols:
            if dirty[c]:
                start = c
                while c < cols and dirty[c]:
                    c += 1
                runs.append((start, c))
            else:
                c += 1
        still_open = {}
        for key in runs:
            c0, c1 = key
            x = c0 * tile
            rect_w = min(c1 * tile, w) - x
            if key in open_runs:
                i = open_runs[key]
                rx, ry, rw, _ = out[i]
                out[i] = (rx, ry, rw, y1 - ry)     # the same run again: grow it down
                still_open[key] = i
            else:
                out.append((x, y0, rect_w, y1 - y0))
                still_open[key] = len(out) - 1
        open_runs = still_open
    return out


def _fps(n) -> float:
    """A limit on pictures a second - from the settings, or from the other
    computer, so anything that is not one means no limit of its own."""
    if isinstance(n, bool) or not isinstance(n, (int, float)) or not 1 <= n <= MAX_FPS:
        return MAX_FPS
    return float(n)


class Pacer:
    """How far ahead home may get of the window the person is actually
    looking at.

    A moved window must never become a queue of old pictures: if the network
    or the away computer cannot keep up, the right thing is a slower but
    current window. So home sends a picture only while fewer than `ahead` of
    them are unacknowledged, and away acknowledges each one it has shown.
    Picture numbers only ever rise; an acknowledgement for one already
    acknowledged, or for one never sent, changes nothing.
    """

    def __init__(self, ahead: int = AHEAD):
        self.ahead = max(1, int(ahead))
        self.sent = 0                 # the last picture number handed to the channel
        self.shown = 0                # the last one away said it had shown

    def may_send(self) -> bool:
        return self.sent - self.shown < self.ahead

    def next_number(self) -> int:
        """The number for the picture about to be sent."""
        self.sent += 1
        return self.sent

    def acked(self, n) -> None:
        try:
            n = int(n)
        except (TypeError, ValueError):
            return
        if self.shown < n <= self.sent:
            self.shown = n

    @property
    def waiting(self) -> int:
        return self.sent - self.shown


class Rescue:
    """What is needed to put a hidden window back, written down before it is
    hidden.

    R6, never lose a window: hiding a window is a change to someone else's
    program, and if Nishro Link dies between hiding and showing - crash,
    power cut, killed - that window is invisible with nothing left running
    that knows how to bring it back. So home writes the undo down first, and
    at its next start puts back everything the file still lists.

    A plain JSON file, written whole and renamed over the old one, so a
    half-written one is never read. Keyed by whatever the system uses to name
    a window (on Windows, the handle as a string), with whatever that system
    needs to undo the hiding.
    """

    def __init__(self, path, log=None):
        self.path = pathlib.Path(path)
        self.log = log or (lambda *_: None)

    def _read(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                was = json.load(f)
            return was if isinstance(was, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            # Unreadable: say so and start again, rather than refuse to move
            # any window ever again.
            self.log(f"the record of moved windows could not be read ({e}); starting it again")
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".new")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    def remember(self, key, undo: dict) -> None:
        """Before hiding. `undo` is whatever show() will need."""
        data = self._read()
        data[str(key)] = undo
        self._write(data)

    def forget(self, key) -> None:
        """Once the window is back. Removing the last one removes the file,
        so a computer with no moved windows has nothing lying about."""
        data = self._read()
        if data.pop(str(key), None) is None:
            return
        if data:
            self._write(data)
        else:
            try:
                os.unlink(self.path)
            except OSError:
                pass

    def pending(self) -> dict:
        """What was still hidden when Nishro Link last stopped."""
        return self._read()

    def clear(self) -> None:
        try:
            os.unlink(self.path)
        except OSError:
            pass


class _Plain:
    """Sealing that does not seal, for a channel that needs none.

    Only ever used on a loopback connection between Nishro Link's own
    processes on one computer - the service, which holds the network
    connection and the password, and the part of it that sits in the
    signed-in session, where the screen is. The network side of a moved
    window is sealed as everything else is; adding a second layer between
    two processes of the same program, on the same machine, would only cost
    time. The loopback connection is protected the way the rest of that
    channel is: nothing but this computer can reach it, and the other end
    proves a token (agent.py).
    """

    def seal_bytes(self, plain: bytes) -> bytes:
        return bytes(plain)

    def open_bytes(self, raw: bytes) -> bytes:
        return bytes(raw)


def plain_channel(sock) -> "PlainChannel":
    """A window channel between two of this computer's own processes."""
    return PlainChannel(sock, _Plain(), _Plain())


def _patience(ch, seconds) -> None:
    """A session's own limit on its channel (QUIET_S), where it has one: a
    moved window's own process, to its service. A window channel to another
    computer has none to set - it waits as long as it takes."""
    set_it = getattr(ch, "patience", None)
    if set_it is not None:
        set_it(seconds)


# A frame from the part in the session that is a line for the log, not
# something to pass on. Recognised by its first bytes rather than by
# unpacking every frame: pictures go this way too, and their headers are the
# biggest thing on the channel. pack() writes "t" first, so this is exactly
# what one of these frames begins with.
LOG_FRAME = b'{"t":"host_log"'
# The other computer saying it cannot show the window at all, and WHY. The
# reason is worth crossing: without it the near end sees only a socket that
# closed, and reports "[WinError 10038] not a socket" to someone who would
# much rather be told "nobody is signed in on aio".
CANNOT_FRAME = b'{"t":"cannot"'


def cannot(why: str) -> bytes:
    """A frame saying this computer cannot show the window, and why."""
    return pack({"t": "cannot", "why": str(why)[:300]})


def refuse(ch, why: str, patience: float = 2.0) -> None:
    """Say why a window cannot be shown, and end its channel once the other
    end has heard it. It has sent the window's title and size by now, and a
    connection closed with something unread is reset - which on Windows
    throws away what is still on its way, the reason included. So what it
    sent is read, until it ends its own side, or for `patience` seconds.
    Waits, so never on the input path; never raises."""
    end = time.monotonic() + patience
    try:
        ch.send(cannot(why))
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            ch.sock.settimeout(left)
            ch.recv()
    except (ChannelError, OSError):
        pass                          # it has gone, or said nothing for that long
    finally:
        ch.close()


# A frame telling the service of its own computer that it has the keyboard,
# or has lost it - so the tray knows which frame is in front, and can offer
# to send THAT window back (docs/moving-windows.md 9.5). The service keeps
# it; it never goes to the other computer.
FOCUS_FRAME = b'{"t":"host_focus"'
# A window's size and title, on its way to the frame; the services it passes
# through read the title, so the trays can name the window.
META_FRAME = b'{"t":"meta"'


def host_focus(on: bool) -> bytes:
    return pack({"t": "host_focus", "on": bool(on)})


def host_log(message: str) -> bytes:
    """A line for the service's log, from the part of Nishro Link that has a
    screen. It runs in the person's session, where its own output goes to the
    system log at best and nowhere at all from a windowed build - which left
    two real failures findable only with journalctl."""
    return pack({"t": "host_log", "msg": str(message)[:400]})


def _second_or_first(closing, which: str, why: str, odd: bool = False) -> str:
    """What to say when one direction of a relay stops."""
    if closing.is_set():
        return (f"the window's frames stopped going {which} as well, the "
                f"channel having already been closed")
    if odd:
        return f"passing a window's frames {which} stopped: {why}"
    return f"the window's frames stopped going {which}: {why}"


def relay(a: "BinChannel", b: "BinChannel", log=None, trouble=None,
          notes=None) -> None:
    """Pass frames between two window channels until either ends.

    This is how a moved window reaches the screen on Windows, and will on
    Linux: the service owns the network connection, because it holds the
    password and the group, but it runs in a session with no desktop at all.
    The part in the signed-in session owns the window and the frame. So the
    service does the proving and the sealing and then simply passes frames
    along, which on loopback costs a copy and nothing else.
    """
    log = log or (lambda *_: None)
    said = {} if trouble is None else trouble

    def note(what) -> None:
        """What the service is told of the window as it passes - its title,
        and whether its frame has the keyboard. Never allowed to stop the
        frames."""
        if notes is None:
            return
        try:
            notes(what)
        except Exception:
            pass
    # Set by whichever direction finishes first, because its tidying closes
    # BOTH channels - so the other one is then bound to fail, and that
    # failure is not news.
    closing = threading.Event()

    def pump(src, dst, which):
        try:
            while True:
                frame = src.recv()
                if (which == "in" and frame[_HDR.size:_HDR.size
                                            + len(CANNOT_FRAME)]
                        == CANNOT_FRAME):
                    # The other computer cannot show it. Its reason is the
                    # only useful thing anyone will get, so it is kept and
                    # handed back rather than passed on to a session that
                    # would ignore it.
                    try:
                        said["why"] = str(unpack(frame)[0].get("why") or "")
                    except ChannelError:
                        pass
                    if said.get("why"):
                        log(f"the other computer cannot show the window: "
                            f"{said['why']}")
                    return
                if which == "out" and frame[_HDR.size:_HDR.size + len(LOG_FRAME)]                         == LOG_FRAME:
                    try:
                        log(f"the window's own part: "
                            f"{unpack(frame)[0].get('msg', '')}")
                    except ChannelError:
                        pass
                    continue
                if (which == "out" and frame[_HDR.size:_HDR.size + len(FOCUS_FRAME)]
                        == FOCUS_FRAME):
                    try:
                        note({"focus": bool(unpack(frame)[0].get("on"))})
                    except ChannelError:
                        pass
                    continue                      # for us, not the far side
                if frame[_HDR.size:_HDR.size + len(META_FRAME)] == META_FRAME:
                    try:
                        title = unpack(frame)[0].get("title")
                        if isinstance(title, str):
                            note({"title": title[:200]})
                    except ChannelError:
                        pass
                dst.send(frame)
        except ChannelError as e:
            # Said, not swallowed: which way stopped first, and why, is the
            # only thing that distinguishes "the other computer let go" from
            # "the part with the screen did", and both look the same from
            # the far end once both channels are closed.
            #
            # But only the FIRST one is news. Seen in the log after a window
            # came home perfectly: a tidy "the other end closed the window
            # channel" followed at once by "[WinError 10038] An operation was
            # attempted on something that is not a socket" - which is just
            # this direction tripping over the socket the other one closed,
            # dressed up as something going wrong.
            log(_second_or_first(closing, which, str(e)))
        except Exception as e:
            log(_second_or_first(closing, which, repr(e), odd=True))
        finally:
            closing.set()
            for ch in (a, b):
                ch.close()

    there = threading.Thread(target=pump, args=(a, b, "in"), daemon=True,
                             name="window-relay-in")
    there.start()
    pump(b, a, "out")
    there.join(2)


class HomeSession:
    """Home's end of one moved window: send what it looks like, play back what
    the person does to it away.

    The system-specific half comes in as `window`, which must offer:

        alive()                 is the program's window still there?
        title()                 its title now (it can change: a browser tab)
        size()                  (width, height) of what capture() returns
        capture()               the picture, BGRA, top row first - or None if
                                the window has gone
        resize(w, h)            the frame was resized; match it
        close()                 ask the program's window to close (the frame's
                                close button does this - the maintainer's
                                choice; the program may ask to save first)
        move(x, y)              play a pointer move, in window coordinates
        button(name, down)      play a button
        wheel(dx, dy)           play the wheel
        key(code, down)         play a key, as an evdev code

    and `encode(raw, w, h)` must return (codec, bytes) for one rectangle's
    worth of BGRA. Nothing here touches a screen or a socket directly, so the
    whole session can be driven by fakes.
    """

    def __init__(self, ch, window, encode, log=None, pacer=None, clock=time.monotonic,
                 typing=None, fps=None):
        self.ch = ch
        # Pictures a second, at most: this computer's limit (features.py), and
        # the other's once its "ready" has said it - whichever is lower.
        self.fps = _fps(fps)
        self.window = window
        self.encode = encode
        self.log = log or (lambda *_: None)
        # Bangla typed into the moved window from the other keyboard
        # (bangla.Composer), where Avro runs here. None: keys go straight in.
        self.typing = typing
        self.pacer = pacer or Pacer()
        self.clock = clock
        self.ended = None             # one of HOME/GONE/DROPPED/STOPPED/FAILED
        self._stop = False
        self._ready = threading.Event()
        # What the other end can draw, from its "ready". PNG until it says:
        # an older away says nothing and draws PNG, and must get PNG.
        self.codecs = ("png",)
        self._last = b""              # the picture last sent
        self._last_wh = None          # the size it was captured at
        self._keyed = 0.0             # when the whole picture last went
        self._title = None

    # ----------------------------------------------------------------- public
    def stop(self, why=STOPPED) -> None:
        """Bring the window home. Safe from any thread, and from a tray
        click; never waits for the network."""
        if self.ended is None:
            self.ended = why
        self._stop = True
        self._ready.set()

    def run(self) -> str:
        """Hold the window away until it comes home. Returns why it ended.

        The window is NOT hidden here: the caller hides it once this says the
        frame is up (`wait_ready`), and shows it again when this returns - so
        a session that never gets a frame cannot leave an invisible window.
        """
        # Nothing comes while the frame opens: READY_S decides that wait, not
        # QUIET_S - which takes over with "ready" (_on).
        _patience(self.ch, None)
        reader = threading.Thread(target=self._read, daemon=True,
                                  name="window-home-read")
        reader.start()
        try:
            self._send_meta()
            if not self._ready.wait(READY_S):
                self.stop(FAILED)
                self.log("the other computer never showed the window's frame")
            self._capture_loop()
        except BadMessage as e:
            self.stop(FAILED)
            self.log(f"the other computer sent something we cannot read: {e}")
        except ChannelError as e:
            self.stop(DROPPED)
            self.log(f"the window channel ended: {e}")
        except Exception as e:                       # never leave a window away
            self.stop(FAILED)
            self.log(f"moving the window failed: {e!r}")
        finally:
            self._farewell()
        return self.ended or HOME

    def wait_ready(self, timeout=READY_S) -> bool:
        """True once away has the frame up (or the session has ended)."""
        self._ready.wait(timeout)
        return self.ended is None and self._ready.is_set()

    # ---------------------------------------------------------------- sending
    def _send_meta(self) -> None:
        self._title = self.window.title()
        w, h = self.window.size()
        self.ch.send(pack({"t": "meta", "title": self._title, "w": int(w),
                           "h": int(h)}))

    def _farewell(self) -> None:
        """Tell away why, if the channel still lives. Best effort: the window
        is coming home either way."""
        try:
            self.ch.send(pack({"t": "gone", "why": self.ended or HOME}))
        except ChannelError:
            pass

    def _capture_loop(self) -> None:
        while not self._stop:
            if not self.window.alive():
                self.stop(GONE)
                break
            if not self.pacer.may_send():
                # Away has not caught up. Wait for an acknowledgement rather
                # than building a queue of pictures nobody will ever see.
                time.sleep(0.01)
                continue
            started = self.clock()
            if not self._send_picture():
                break
            self._retitle()
            spent = self.clock() - started
            time.sleep(max(1.0 / self.fps - spent, 0.0))

    def _send_picture(self) -> bool:
        """One picture, or False if the window has gone."""
        w, h = self.window.size()
        raw = self.window.capture()
        if raw is None:
            self.stop(GONE)
            return False
        now = self.clock()
        if now - self._keyed >= KEYFRAME_S:
            # The whole picture now and then, so a region lost to a bug
            # cannot leave a stale patch on the frame for ever.
            self._last, self._last_wh = b"", None
            self._keyed = now
        rects = changed(self._last, raw, w, h, was=self._last_wh)
        self._last, self._last_wh = raw, (w, h)
        if not rects:
            time.sleep(IDLE_S)        # nothing moved: look again soon, not at once
            return True
        stride = w * 4
        out = []
        for x, y, rw, rh in rects:
            cut = b"".join(raw[(y + row) * stride + x * 4:
                               (y + row) * stride + (x + rw) * 4]
                           for row in range(rh))
            codec, data = self.encode(cut, rw, rh, self.codecs)
            out.append((x, y, rw, rh, codec, data))
        self.ch.send(pic(self.pacer.next_number(), out))
        return True

    def _retitle(self) -> None:
        title = self.window.title()
        if title != self._title:
            self._title = title
            self.ch.send(pack({"t": "meta", "title": title}))

    # --------------------------------------------------------------- receiving
    def _read(self) -> None:
        try:
            while not self._stop:
                self._on(*unpack(self.ch.recv()))
        except BadMessage as e:
            self.stop(FAILED)
            self.log(f"the other computer sent something we cannot read: {e}")
        except ChannelError as e:
            if not self._stop:
                self.stop(DROPPED)
                self.log(f"the window channel dropped: {e}")
        except Exception as e:
            self.stop(FAILED)
            self.log(f"the window channel went wrong: {e!r}")
        finally:
            self._ready.set()         # never leave run() waiting on a dead channel

    def _on(self, header: dict, _payload: bytes) -> None:
        t = header.get("t")
        if t == "ready":
            self.codecs = _codecs(header.get("codecs"))
            self.fps = min(self.fps, _fps(header.get("fps")))
            _patience(self.ch, QUIET_S)    # set here, before the next read
            self._ready.set()
        elif t == "ack":
            self.pacer.acked(header.get("n"))
        elif t == "in":
            self._input(header)
        elif t == "size":
            w, h = _side(header.get("w")), _side(header.get("h"))
            if w and h:
                # The next capture is a different size from the one kept, and
                # changed() is told the size the kept one was taken at, so it
                # sends the whole window by itself - nothing to reset here.
                self.window.resize(w, h)
        elif t == "close":
            # The frame's close button closes the program's window, as the
            # same button at home would. The program may refuse, or ask to
            # save; if it does close, alive() goes false and we send "gone".
            self.window.close()
        elif t == "home":
            self.stop(HOME)
        elif t == "cannot":
            # The other computer cannot show it, and said why. Kept as the
            # reason this ended, so the log says something a person can act
            # on instead of a socket error.
            self.stop(str(header.get("why") or FAILED)[:300])
        # anything else: a newer peer talking about something we do not know

    def _input(self, header: dict) -> None:
        """One thing the person did in the frame, played into the window.

        Every number is checked: this comes from the other computer, and a
        coordinate far outside the window would otherwise be played at some
        unrelated place on this screen (P6 still applies - what we inject is
        never read back as the person's own input)."""
        how = header.get("how")
        if how == "move":
            w, h = self.window.size()
            x, y = _within(header.get("x"), w), _within(header.get("y"), h)
            if x is not None and y is not None:
                self.window.move(x, y)
        elif how == "btn":
            name, down = header.get("name"), bool(header.get("down"))
            if name in ("left", "right", "middle"):
                if down and self.typing is not None:
                    self.typing.interrupted()   # the caret is somewhere else
                self.window.button(name, down)
        elif how == "wheel":
            dx, dy = _step(header.get("dx")), _step(header.get("dy"))
            if dx or dy:
                self.window.wheel(dx, dy)
        elif how == "key":
            code = header.get("code")
            if isinstance(code, int) and 0 <= code < 1024:
                down = bool(header.get("down"))
                if self.typing is not None:
                    self.typing.key(code, 1 if down else 0)
                else:
                    self.window.key(code, down)


def _codecs(said) -> tuple:
    """The codecs a peer says it can draw, as far as we know them - and PNG
    always, which every version draws. Anything else in the list, or a list
    that is not one, is ignored: it comes from the other computer."""
    out = ["png"]
    if isinstance(said, (list, tuple)):
        for c in said:
            if isinstance(c, str) and c in CODECS and c not in out:
                out.append(c)
    return tuple(out)


def _is_move(event) -> bool:
    return (isinstance(event, dict) and event.get("t") == "in"
            and event.get("how") == "move")


def _side(v):
    """A window side from a peer: an int within reason, else None."""
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return v if 0 < v <= MAX_SIDE else None


def _within(v, limit):
    """A coordinate inside a window of this size, else None."""
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return v if 0 <= v < max(int(limit), 1) else None


def _step(v):
    """A wheel step, clamped - a peer cannot ask for a thousand notches."""
    try:
        v = int(v)
    except (TypeError, ValueError):
        return 0
    return max(-20, min(20, v))


class AwaySession:
    """Away's end of one moved window: show it, and send on what the person
    does to it.

    The system-specific half comes in as `frame`, which must offer:

        open(title, w, h)       put the frame on this screen
        draw(regions)           (x, y, w, h, codec, bytes) rectangles
        retitle(title)
        close(why)              take the frame away

    and `frame.events` is a queue the frame puts the person's doings on, as
    the same dicts that cross the channel ({"t": "in", "how": "move", ...},
    {"t": "size", ...}, {"t": "close"}, {"t": "home"}). The frame belongs to
    whatever draws windows on this system, so it is never touched from this
    thread beyond those calls.
    """

    def __init__(self, ch, frame, log=None, fps=None, clock=time.monotonic,
                 sleep=time.sleep):
        self.ch = ch
        self.frame = frame
        self.log = log or (lambda *_: None)
        # Pictures a second shown here, at most (features.py). Home is told,
        # with "ready"; an older one does not know, and is held to it by
        # when its pictures are acknowledged (_paced).
        self.fps = _fps(fps)
        self._clock = clock
        self._sleep = sleep
        self._acked = None            # when the last picture was acknowledged
        self.ended = None
        self.title = None
        self.size = None
        self._stop = False
        self._open = False

    def stop(self, why=STOPPED) -> None:
        if self.ended is None:
            self.ended = why
        self._stop = True

    def run(self) -> str:
        """Show the window until it goes home. Returns why it ended."""
        # The window's size and title are already waiting, and its pictures
        # come from then on: QUIET_S from the start.
        _patience(self.ch, QUIET_S)
        sender = threading.Thread(target=self._send_events, daemon=True,
                                  name="window-away-send")
        sender.start()
        try:
            while not self._stop:
                self._on(*unpack(self.ch.recv()))
        except BadMessage as e:
            self.stop(FAILED)
            self.log(f"the other computer sent something we cannot read: {e}")
        except ChannelError as e:
            self.stop(DROPPED)
            self.log(f"the window channel ended: {e}")
        except Exception as e:
            self.stop(FAILED)
            self.log(f"showing the window failed: {e!r}")
        finally:
            self._stop = True
            if self._open:
                self.frame.close(self.ended or HOME)
        return self.ended or HOME

    def _on(self, header: dict, payload: bytes) -> None:
        t = header.get("t")
        if t == "meta":
            self._meta(header)
        elif t == "pic":
            if not self._open:
                raise BadMessage("a picture before the window's size was known")
            self.frame.draw(regions(header, payload))
            # Acknowledged only once it is actually shown: that is what paces
            # home, so a slow frame gets a slower but current window.
            self._paced()
            self.ch.send(pack({"t": "ack", "n": int(header.get("n") or 0)}))
        elif t == "gone":
            self.stop(str(header.get("why") or GONE)[:32])

    def _paced(self) -> None:
        """Under a limit, acknowledgements are at least a picture apart: home
        sends no more until they come (Pacer). A home that was told the limit
        is already that slow, and nothing here waits. The wait is never more
        than a tenth of a second or so, and what the person does in the frame
        goes on from a thread of its own meanwhile."""
        if self.fps < MAX_FPS:
            if self._acked is not None:
                wait = self._acked + 1.0 / self.fps - self._clock()
                if wait > 0:
                    self._sleep(min(wait, 1.0))
            self._acked = self._clock()

    def _meta(self, header: dict) -> None:
        title = header.get("title")
        if isinstance(title, str):
            self.title = title[:256]
        w, h = _side(header.get("w")), _side(header.get("h"))
        if w and h:
            self.size = (w, h)
        if not self._open:
            if not self.size:
                raise BadMessage("the window's size never came")
            self.frame.open(self.title or "", *self.size)
            self._open = True
            # Which pictures this end can DRAW, so home never sends one it
            # cannot: PNG always, JPEG where this system has a decoder. An
            # older home ignores the list and sends PNG, which is drawn.
            self.ch.send(pack(dict(
                {"t": "ready", "codecs": list(getattr(self.frame, "codecs", ("png",)))},
                **({"fps": self.fps} if self.fps < MAX_FPS else {}))))
        else:
            self.frame.retitle(self.title or "")

    def _send_events(self) -> None:
        """What the person does in the frame, on to home.

        Pointer moves are collapsed as the link itself collapses them: a
        position is absolute, so when several are waiting only the newest can
        matter, and sending the older ones would just make home act on where
        the pointer used to be. Everything else goes in order, and a move is
        always kept if anything else follows it, because home plays a button
        wherever the pointer last was.
        """
        try:
            while not self._stop:
                try:
                    event = self.frame.events.get(timeout=0.2)
                except queue.Empty:
                    continue
                if event is None:
                    break
                if isinstance(event, dict) and event.get("t") == "focus":
                    # For this computer's own service, which keeps it for
                    # the tray (relay); home would only ignore it.
                    self.ch.send(host_focus(bool(event.get("on"))))
                    continue
                while _is_move(event):
                    try:
                        nxt = self.frame.events.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is None:
                        self.ch.send(pack(event))
                        return
                    if not _is_move(nxt):
                        self.ch.send(pack(event))   # the one the button needs
                    event = nxt
                self.ch.send(pack(event))
        except ChannelError:
            self.stop(DROPPED)
        except Exception as e:
            self.stop(FAILED)
            self.log(f"sending what you did to the window failed: {e!r}")


class BinChannel:
    """Sealed length-prefixed frames over a socket, one window channel's worth.

    node.py does the line-based handshake (hello/ok, proof both ways, key
    exchange) on the raw socket, then hands it here with the Sealer/Opener it
    derived and whatever bytes it had already read past the last line
    (protocol.LineChannel.detach). From then on every frame is
    `seal_bytes(payload)` with a 4-byte length in front - the Sealer's frame
    numbering carries straight on from the handshake, so the first binary
    frame is simply the next number.

    Any number of threads may send, and one receives. Each frame is
    numbered, sealed and written whole under one lock, because the sessions
    do send from several threads: away acknowledges pictures from its
    receiving loop and passes on what the person does from another, and in
    a moved window's own process a line for the log goes out from whichever
    thread logs. This used to say "one thread sends", and nothing held
    anyone to it. Seen in CI: a frame numbered first was written second, and
    the far end refused it as out of order. And a picture big enough to be
    written in pieces could have had another thread's frame land between
    them. So a send may wait while another thread's frame goes.
    """

    def __init__(self, sock: socket.socket, sealer, opener, rest: bytes = b""):
        self.sock = sock
        self._sealer = sealer
        self._opener = opener
        self._buf = bytearray(rest)         # bytes read during the handshake but past its last line
        self._sending = threading.Lock()    # from a frame's number to its last byte
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    def send(self, payload: bytes) -> None:
        """Seal and send one frame. Raises ChannelError if the socket is gone,
        so the caller brings the window home rather than sending blind."""
        with self._sending:
            sealed = self._sealer.seal_bytes(payload)
            try:
                self.sock.sendall(_LEN.pack(len(sealed)) + sealed)
            except socket.timeout:
                raise ChannelError(f"the window channel took nothing for "
                                   f"{_waited(self.sock)}") from None
            except OSError as e:
                raise ChannelError(f"the window channel could not send: {e}") from None

    def _fill(self, n: int) -> None:
        """Read until the buffer holds at least n bytes, or the peer hangs up."""
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                raise ChannelError(f"nothing came for {_waited(self.sock)}") from None
            except OSError as e:
                raise ChannelError(f"the window channel dropped: {e}") from None
            if not chunk:
                raise ChannelError("the other end closed the window channel")
            self._buf += chunk

    def recv(self) -> bytes:
        """The next frame's payload. Raises ChannelError on a bad length, a
        frame that fails to decrypt (altered, replayed or reordered - the seal
        catches it), or a hang-up."""
        self._fill(_LEN.size)
        (length,) = _LEN.unpack(self._buf[:_LEN.size])
        if length > MAX_FRAME:
            raise ChannelError(f"a window frame says it is {length}B, over the "
                               f"{MAX_FRAME}B cap - broken or hostile")
        self._fill(_LEN.size + length)
        sealed = bytes(self._buf[_LEN.size:_LEN.size + length])
        del self._buf[:_LEN.size + length]
        try:
            return self._opener.open_bytes(sealed)
        except Exception as e:
            # Looked up here, not at the top: a moved window's own process
            # talks only to the service beside it (_Plain), and would load
            # all of the encryption just for the name of this error.
            from .secure import SecureError
            if not isinstance(e, SecureError):
                raise
            raise ChannelError(str(e)) from None

    def close(self) -> None:
        for step in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                step()
            except OSError:
                pass


def _waited(sock) -> str:
    """How long a read or a send waited before it gave up, for the log."""
    t = sock.gettimeout()
    return f"{t:g} s" if t else "too long"


class PlainChannel(BinChannel):
    """A window channel between two of this computer's own processes: the
    one where a moved window's session decides how long it will hear
    nothing (QUIET_S)."""

    def patience(self, seconds) -> None:
        """How long one read, or sending one frame, may wait before the
        channel counts as dropped; None, as long as it takes."""
        self.sock.settimeout(seconds)
