"""Pasting what was copied on another computer: nothing moves until a paste.

Asked for: "ctrl + c from a device and ctrl + v to other device should
work ... paste will work in explorer or related software" - and not, as
before, every copy fetched into a folder the moment the pointer arrived.

Files copied over there are announced here (clip.py). When the pointer
comes to this computer they go on its clipboard as a PROMISE - files a paste
can take that are not here yet - held by a small program run as the person
at the screen (paste_win.py, paste_tk.py): a clipboard holding files has to
belong to a program in their session, and the service is not one. A paste
asks that program for the files; it asks here; the copy is fetched into a
staging folder (Node.files_fetch) and handed over file by file, and the
paste itself puts them where it was made. When something else is copied,
here or there, the promise leaves the clipboard - but a paste still taking
from it finishes, and only once nothing holds it does its staging folder go.

Text and images the same way (2026-12-29: "Ubuntu or Windows or anyone
shouldn't start copying unless user [does] it"): promised as soon as they
are copied over there, as that kind only, and asked for over the link the
clipboard always used (clip.py) when a program reads them. What comes is
handed to the helper - never put on the clipboard, which holds the promise.
A helper says which kinds it can hold; one it cannot is fetched as before.

    service (here)  <-- loopback, a token -->  helper (the person)
      <-- hello {token, kinds}           what it can hold: files, text, image
      offer {seq, who, bytes, kind} -->  the promise goes on the clipboard
      <-- paste {seq}                    a paste wants it
      listed {items}                -->  files: names, sizes, folders, first
      landed {i, path}              -->  each file, the moment it is whole
      skipped {i, why}              -->  or that it will not come (gone, in use)
      progress {n, of, name, who}   -->  how far a paste of stand-ins has come
      <-- cancel {seq}                   the person cancelled it (its window;
                                         Explorer's, on Windows)
      done {tops} | failed {why}    -->
      value {i, n, v}               -->  text, or an image in base64, in pieces
      <-- released {seq}                 something else was copied
      <-- gone {seq}                     and no paste is taking from it
      <-- log {msg}                      a line for this log: the helper has no output

The token is made when the service starts and given to each helper it
starts: on Windows on its command line, which only the same account and
Administrators can read; on Linux on its standard input, because anyone on
the computer can read a command line there (window_service.SECRET_ON_STDIN).
"""
from __future__ import annotations

import base64
import contextlib
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import files, protocol

HELLO_S = 15.0                  # how long a new helper is given to say hello
LISTED_S = 60.0                 # how long the other computer is given to start sending
RETRY_S = 30.0                  # how soon the pad tries again a helper that did not start
REST_S = 10.0                   # a helper nothing needs is let go of after this long:
                                # longer than a drop may take (node.DROP_WAIT_S)
REVIVE_S = 2.0                  # a helper kept up that went is started again after this
REVIVE_MAX_S = 300.0            # long - and, while none can start, less often, up to this
UP_S = 60.0                     # up this long, a helper had worked; one gone sooner had not
END_S = 2.0                     # a helper started over goes by itself within this, or is ended
# offer(): no helper is up yet. One is being started, in the background; the
# caller keeps the copy and offers it again (clip.py, each tick) - nothing is
# fetched meanwhile: "shouldn't start copying unless user [does] it" (the
# maintainer, 2026-12-29), and with a helper that cannot start, "wait".
LATER = "later"
# What this system's helper holds (paste_win.KINDS, paste_tk.KINDS - a test
# keeps them the same), known before one is up: a kind it cannot hold - text
# on Linux, where GNOME reads every copy at once - is asked for at once, as
# before, not after waiting for a helper to start and say so.
HELPER_KINDS = ("files", "text", "image") if sys.platform == "win32" else ("files",)
# Where the helper hands a paste each file as it comes, not once it is whole
# (paste_win: Explorer reads a stream of ours, its bar moving within the file)
# - told how far each file has come: when it begins, then every GROW_STEP
# bytes or GROW_S seconds, whichever is first.
STREAMS = sys.platform == "win32"
GROW_STEP = 256 * 1024
GROW_S = 0.25
# A paste of stand-ins (Linux): the helper is told how far it has come - at
# its start, then every PROGRESS_S - for its window (progress_tk): Files
# reads a whole file in one call, so its own bar cannot move within one.
PROGRESS_S = 0.25
# Why a paste the person cancelled stopped, as the computer sending is told.
CANCELLED = "the paste was cancelled"
# Text or an image asked for at a paste comes in one go over the link: the
# paste is given up on if it has not come in VALUE_S, plus its size at
# VALUE_RATE (bytes a second) - an image of 16 MB is paced (Node.CLIP_RATE).
VALUE_S = 15.0
VALUE_RATE = 1_000_000
# A piece of it on the helper's channel, in characters: a line there is at
# most protocol.MAX_LINE, and JSON writes an emoji as 12.
TEXT_PIECE, BASE64_PIECE = 8192, 65536


class _Copy:
    """One copy the helper has promised, and how its fetch is going."""

    def __init__(self, offer: dict, seq=None):
        self.offer = dict(offer)
        # What the helper knows it by: the copy's own number - unless another
        # computer's copy of that number is promised too (_name).
        self.seq = offer.get("seq") if seq is None else seq
        self.kind = kind_of(offer)
        self.events = []                # what the helper has been told of the fetch
        self.fetching = False
        self.dest = None                # its staging folder, once fetched into
        self.target = None              # its fetch's _Target, once fetching
        self.growing = {}               # file index -> how far it has come, as last told
        self.gone = False               # nothing holds the promise any more
        self.cancelled = False          # the person cancelled its paste (PasteBroker._cancel)
        self.standins = None            # its stand-ins' paths, where it has them (Linux)

    def over(self) -> bool:
        return any(e["t"] in ("done", "failed") for e in self.events)


class _Target:
    """Where a copy fetched for a paste goes, and who is told (Node.files_fetch)."""

    def __init__(self, broker, copy, dest):
        self.broker, self.copy, self.dest = broker, copy, dest
        self.watch = self
        self._receive = None            # files.Receive, once the list has come
        self._first = None              # a file asked for before then
        self._grown = {}                # file index -> (bytes, when) last told (growing)

    def first(self, index: int) -> None:
        """The paste waits on file `index`: asked for next (files.Receive.first)."""
        receive = self._receive
        if receive is None:
            self._first = index
        else:
            receive.first(index)

    def _wanted(self):
        # The paste was stopped and something else copied since: the rest of
        # the copy is not wanted, and raising here stops it (files.receive_over).
        # So does a Cancel: the computer sending is told why.
        if self.copy.gone:
            raise files.FilesError("the paste was stopped")
        if self.copy.cancelled:
            raise files.FilesError(CANCELLED)

    def listed(self, receive):
        self._wanted()
        self._receive = receive
        if self._first is not None:
            receive.first(self._first)
        root = Path(self.dest)
        items = [{"p": Path(i["path"]).relative_to(root).as_posix(), "s": i["size"],
                  "d": i["dir"]} for i in receive.items]
        self.broker._event(self.copy, {"t": "listed", "items": items})

    def growing(self, index, part, got):
        """File `index` has come as far as `got` bytes, in `part` (files.PART):
        told to a helper that hands it over as it comes (STREAMS) - when it
        begins, then every GROW_STEP bytes or GROW_S seconds. Not kept with
        the fetch's events: only the last of them is any use to a paste."""
        if not STREAMS:
            return
        self._wanted()
        now = time.monotonic()
        last = self._grown.get(index)
        if last is not None and got - last[0] < GROW_STEP and now - last[1] < GROW_S:
            return
        self._grown[index] = (got, now)
        event = {"t": "growing", "i": index, "path": str(part), "n": int(got),
                 "seq": self.copy.seq}
        with self.broker._lock:
            if self.copy.gone or self.copy.over():
                return
            self.copy.growing[index] = event
        self.broker._send(event)

    def landed(self, index, path):
        self._wanted()
        self.broker._event(self.copy, {"t": "landed", "i": index, "path": str(path)})

    def skipped(self, index, why):
        # A file listed that will not come - gone over there since the copy,
        # say: a paste asking for it is told now, not left waiting for hours.
        self._wanted()
        self.broker._event(self.copy, {"t": "skipped", "i": index, "why": str(why)})

    def done(self, tops):
        self.broker._event(self.copy, {"t": "done", "tops": [str(t) for t in tops]},
                           last=True)

    def failed(self, why):
        self.broker._event(self.copy, {"t": "failed", "why": str(why)}, last=True)


# Where a paste of stand-ins is fetched to: beside them, in their folder.
FETCHING = ".nishro-fetching"


class _StandInTarget(_Target):
    """A paste of stand-ins (standins.py) - opened by Files, so fetched now:
    beside them, and each top-level item put into its stand-in the moment it
    is whole, so Files' open of it, held till then, goes on. A folder gets
    its tree once the list has come, and each file in it is put into its own
    stand-in as it comes: Files' progress moves file by file. The helper is
    told of the stand-ins as what was pasted: what it handed Files - and how
    far the paste has come, for its window (progress)."""

    def __init__(self, broker, copy, dest):
        super().__init__(broker, copy, dest)
        self._left = {}                 # a top-level name -> its files still to come
        self._real = {}                 # -> where it is fetched to
        self._file = {}                 # -> its index, for one that is a file itself
        self._put = set()               # those put in place, or refused
        self._trees = set()             # folders whose tree is in their stand-in
        self._top_of = {}               # a file's index -> its top-level name
        self._told = None               # when how far it has come was last told
        self._total = int(copy.offer.get("bytes") or 0)     # the files' bytes, once listed
        tops = [str(t.get("n") or "") for t in copy.offer.get("tops") or []]
        self._what = tops[0] if len(tops) == 1 else f"{len(tops)} items"
        self._who = copy.offer.get("origin") or copy.offer.get("from") or "another device"
        self._progress(0, at_once=True)  # its window can offer Cancel before a byte comes

    def listed(self, receive):
        super().listed(receive)
        root = Path(self.dest)
        self._total = sum(int(i["size"]) for i in receive.items if not i["dir"])
        inside = {}                     # a folder -> what is in it, for its tree
        for n, item in enumerate(receive.items):
            rel = Path(item["path"]).relative_to(root)
            top = rel.parts[0]
            self._real.setdefault(top, root / top)
            left = self._left.setdefault(top, set())
            if not item["dir"]:
                left.add(n)
                self._top_of[n] = top
                if len(rel.parts) == 1:
                    self._file[top] = n
            if len(rel.parts) > 1:
                inside.setdefault(top, []).append(
                    (Path(*rel.parts[1:]).as_posix(), item["dir"], item["size"], n))
        standins = self.broker.standins
        standins.moved(self.copy)
        for top, n in self._file.items():
            standins.number(self.copy, top, n)
        for top in self._left:
            if top not in self._file and standins.grow(self.copy, top, inside.get(top, [])):
                self._trees.add(top)
        for top in list(self._left):
            self._check(top)            # an empty folder is whole already
        self._progress(receive.received, at_once=True)

    def moving(self, received):
        self._wanted()                  # cancelled: stopped at the next piece
        self.broker.standins.moved(self.copy)
        self._progress(received)

    def _progress(self, received, at_once=False):
        """How far the paste has come, told to the helper for its window
        (progress_tk): at the start and once listed, and between, every
        PROGRESS_S. Not kept with the fetch's events: only the last is any
        use. On the fetch's thread, at each piece: a clock read, mostly."""
        now = time.monotonic()
        if not at_once and self._told is not None and now - self._told < PROGRESS_S:
            return
        self._told = now
        with self.broker._lock:
            if self.copy.gone or self.copy.over():
                return
        self.broker._send({"t": "progress", "seq": self.copy.seq, "n": int(received),
                           "of": int(self._total), "name": self._what, "who": self._who})

    def landed(self, index, path):
        super().landed(index, path)
        self.broker.standins.moved(self.copy)
        if self._top_of.get(index) in self._trees:
            self.broker.standins.ready_file(self.copy, index, path)
        self._came(index)

    def skipped(self, index, why):
        super().skipped(index, why)
        top = next((t for t, n in self._file.items() if n == index), None)
        if top is not None:             # a file copied as itself, gone over there
            self._put.add(top)
            self.broker.standins.fail(self.copy, top, str(why))
        elif self._top_of.get(index) in self._trees:
            self.broker.standins.fail_file(self.copy, index, str(why))
        self._came(index)

    def done(self, tops):
        # What was not there any more by the paste is refused; the helper
        # keeps the stand-ins it handed over.
        self.broker.standins.fail(self.copy, None, "it was not there any more")
        super().done(self.copy.standins or tops)

    def _came(self, index):
        for top, left in self._left.items():
            if index in left:
                left.discard(index)
                self._check(top)
                return

    def _check(self, top):
        if self._left.get(top) or top in self._put:
            return
        self._put.add(top)
        self.broker.standins.ready(self.copy, top, self._real[top])


def kind_of(offer: dict) -> str:
    """What a copy announced is, for its promise: files, text or an image
    (clip.py offers the one kind it chose)."""
    from . import clip
    formats = offer.get("formats")
    if not formats or clip.FILES in formats:
        return "files"                          # what an offer always was
    return "text" if "text" in formats else "image"


class PasteBroker:
    """The service's side: one helper; one promise on the clipboard at a
    time, and any older one a paste is still taking from."""

    def __init__(self, node, launch, staging, log=print, standins=None):
        self.node = node
        # Linux: files from over there promised as stand-ins (standins.py) -
        # None where fanotify cannot be had, and everywhere else.
        self.standins = standins
        self.launch = launch            # (port, token) -> a process, or None
        self.staging = staging          # () -> the person's staging folder
        self.log = log
        self.token = secrets.token_hex(16)
        self._lock = threading.Lock()
        self._ch = None                 # the helper, once it has proved itself
        self._kinds = frozenset(HELPER_KINDS)  # what it holds - as it says, once up
        self._proc = None
        self._hello = threading.Event()
        self._launching = threading.Lock()  # one start at a time
        self._tried = None              # when the pad last asked for a start
        self._copies = {}               # seq -> _Copy, while the helper holds its promise
        self._names = {}                # (who, its number, kind) -> that seq
        self._current = None            # the seq whose promise is on the clipboard
        self._keep = True               # up all the time, for drags - or only when needed
        self._used = time.monotonic()   # when it was last needed
        self._stopped = False
        self._wait = REVIVE_S           # how long the next try waits (_come_back)
        self._back_gen = 0              # the try waiting; a newer one replaces it
        self._back_due = False          # one is waiting
        self._said = False              # a start that failed, said - until one says hello
        self._starting = False          # a start for a copy under way (_start_for_copy)
        self._next_start = 0.0          # and, after one that failed, the next not before
        self._start_wait = REVIVE_S
        self._srv = socket.socket()
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(2)
        self.port = self._srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True, name="paste-accept").start()

    # ------------------------------------------------------------- the node's
    def owned(self) -> bool:
        """Is our promise what this clipboard holds? Then reading it here
        would be reading our own - and on Linux would start the fetch."""
        return self._current is not None

    def left_unsaid(self) -> bool:
        """The promise this clipboard was taken to hold is not on it any
        more (clip.marked), and the helper never said so (`released`):
        taken as said, so the clipboard is read again. True if there was
        one. From the clipboard's thread."""
        with self._lock:
            seq, self._current = self._current, None
        if seq is None:
            return False
        self.log("clipboard: something else was copied here and the paste helper"
                 " did not say so - read now")
        return True

    def fresh(self, why: str, unless_busy: bool = False) -> bool:
        """The helper started over, as a restart of the service would: every
        promise forgotten, the helper up ended - its connection closed, and
        its process a moment later if it has not gone (_end) - and another
        started if one is kept up (keep). True if it was done.

        `unless_busy`: not while a paste takes from the promise on the
        clipboard - one waiting for a big copy that has no stand-ins answers
        nothing else until it has it, and is not stuck."""
        with self._lock:
            if self._stopped:
                return False
            if unless_busy and self._busy():
                return False
            old = self._forget_all()
            ch, self._ch = self._ch, None
            proc, self._proc = self._proc, None
            keep = self._keep
        self._remove(old)
        if ch is not None:
            ch.close()
        if proc is not None:
            threading.Thread(target=_end, args=(proc,), daemon=True, name="paste-end").start()
        self.log("clipboard: the paste helper was started over - " + why)
        if keep:
            self.ensure()
        return True

    def _busy(self) -> bool:
        """Is a paste taking from the promise on the clipboard? Lock held."""
        copy = self._copies.get(self._current) if self._current is not None else None
        return copy is not None and copy.fetching and not copy.over()

    def holds_values(self) -> bool:
        """Does the helper hold text and images from over there as promises,
        not only files (HELPER_KINDS)? Then the node keeps it up while
        another computer is linked (Node._keep_helper). Read without the
        lock: one reference, and the node asks with its own held."""
        return "text" in self._kinds

    def offer(self, msg: dict):
        """Put the copy announced in `msg` on this clipboard as a promise:
        True. False if the helper cannot hold that kind: the caller then
        does it the old way. LATER if no helper is up: one is started in the
        background, and the caller offers the copy again.

        Never waits for a helper. It is asked on the clipboard's thread, and
        a start may take HELLO_S: with none able to start - the login screen,
        or a helper that fails - every copy from over there held that thread
        up to 15 s, and with it every other copy and paste."""
        with self._lock:
            self._used = time.monotonic()       # before asking for it: see _rest
            ch, kinds = self._ch, self._kinds
        kind = kind_of(msg)
        if kind not in kinds:
            return False
        if ch is None:
            self._start_for_copy()
            return LATER
        who = msg.get("origin") or msg.get("from") or "another device"
        with self._lock:
            seq = self._name(who, msg.get("seq"), kind)
            if seq not in self._copies:
                self._copies[seq] = _Copy(msg, seq)
            self._current = seq
            # The computer that copied gives only its newest copy (clip.py):
            # a paste still waiting for one it made before waits for nothing.
            stale = [c for c in self._copies.values()
                     if c.seq != seq and c.kind != "files" and c.fetching and not c.over()
                     and (c.offer.get("origin") or c.offer.get("from")) == who]
        for old in stale:
            self._event(old, {"t": "failed", "why": f"{who} has copied something newer"},
                        last=True)
        offer = {"t": "offer", "seq": seq, "who": who,
                 "bytes": int(msg.get("bytes") or 0), "kind": kind}
        if kind == "files" and self.standins is not None and msg.get("tops"):
            tops = self._stand_ins(self._copies.get(seq))
            if tops:
                offer["tops"] = tops            # handed to Files as they are, at once
        try:
            ch.send(offer)
        except (OSError, protocol.ProtocolError):
            with self._lock:
                if self._current == seq:
                    self._current = None
            return False
        if kind == "files":
            self.log(f"clipboard: the files {who} copied are ready to paste here")
        return True

    def _stand_ins(self, copy):
        """Stand-ins of the copy's files (standins.py), made once: their
        paths, or None - then it is fetched at the first look, as before."""
        if copy is None:
            return None
        if copy.standins:
            return copy.standins                # offered again
        tops = copy.offer.get("tops")
        if any(str(t.get("n") or "").lower() == FETCHING for t in tops):
            return None                         # its name is the fetch's folder
        try:
            root = Path(self.staging())
        except (files.FilesError, OSError):
            return None
        self._sweep(root)
        dest = root / f"{secrets.token_hex(4)}-{copy.seq}"
        with self._lock:
            # Its own before it is made: a paste starting meanwhile sweeps
            # what no copy owns, and Files would be handed stand-ins gone.
            copy.dest = dest
        writing_as = getattr(self.node, "writing_as", None) or contextlib.nullcontext
        paths = self.standins.make(copy, dest, tops, writing_as,
                                   on_open=lambda: self._paste(copy),
                                   on_want=lambda index: self._want(copy, index))
        if not paths:
            with self._lock:
                copy.dest = None
            self._remove([dest])
            return None
        with self._lock:
            copy.standins = paths
        return paths

    def _name(self, who, number, kind):
        """What the helper knows a copy by. Every computer numbers its own
        copies from 1, so in a group of three the AIO's first and
        desktop-1's share a number: the copy's own, unless that is taken by
        another's, then one of ours. Lock held."""
        key = (who, number, kind)
        seq = self._names.get(key)
        if seq is not None and seq in self._copies:
            return seq                          # offered again
        if number in self._copies or not isinstance(number, int):
            seq = max([0] + [s for s in self._copies if isinstance(s, int)]) + 1
            while seq in self._copies:
                seq += 1
        else:
            seq = number
        self._names[key] = seq
        return seq

    def value(self, who, number, fmt: str, value) -> bool:
        """Text or an image a paste here asked for has come (clip.py's
        deliver), copied on `who` as its copy `number`: to the helper, in
        pieces. False if nothing waits for it any more."""
        kind = "text" if fmt == "text" else "image"
        with self._lock:
            seq = self._names.get((who, number, kind))
            copy = self._copies.get(seq) if seq is not None else None
            if copy is None or copy.gone or copy.over():
                return False
            copy.events.append({"t": "done", "seq": copy.seq})   # over: the watchdog stops
        if fmt == "text":
            body, piece = str(value), TEXT_PIECE
        else:
            body, piece = base64.b64encode(value[1]).decode("ascii"), BASE64_PIECE
        parts = [body[i:i + piece] for i in range(0, len(body), piece)] or [""]
        for i, part in enumerate(parts):
            self._send({"t": "value", "seq": copy.seq, "i": i, "n": len(parts), "v": part})
        return True

    def ready(self) -> bool:
        """Is a helper there to show a pad now?"""
        return self._ch is not None

    def pad(self, on: bool, at: str = "parked", spot=None, linger: bool = True,
            gen: int = 0) -> None:
        """Up or down with the drop pad (Node._drag_follows) - `at` where this
        computer parks its pointer, or where the pointer is ("pointer"), or
        at `spot` where the pad cannot find the pointer (Linux); down after
        a moment, for a drop still to come, or at once (`linger` False).
        `gen` numbers the showing: whatever the pad says about it carries
        that number back. On the input path: a message if the helper is
        there, never a wait for it. If it is not - it could not start with
        the service, before anyone signed in, or it has gone - one is started
        for the next drag, at most every RETRY_S."""
        ch = self._ch
        self._used = time.monotonic()           # a drop may still come: see _rest
        if ch is None:
            now = time.monotonic()
            if on and (self._tried is None or now - self._tried >= RETRY_S):
                self._tried = now
                self.ensure()
            return
        msg = {"t": "pad", "on": bool(on), "at": str(at), "linger": bool(linger),
               "gen": int(gen)}
        if spot is not None:
            msg["x"], msg["y"] = int(spot[0]), int(spot[1])
        self._tell(msg)

    def picture(self, info) -> None:
        """Files another computer is dragging, the pointer here: the helper
        shows them following it (dragpic_win, paste_tk) - or, None, no more."""
        self._tell({"t": "picture", "info": info or None})

    def picture_at(self, x: int, y: int) -> None:
        """Where the pointer is, for a helper that cannot ask (Wayland)."""
        self._tell({"t": "picture_at", "x": int(x), "y": int(y)})

    def sign(self, text: str, icon: str, x: int, y: int) -> None:
        """The sign by the pointer (signs.py), drawn by the helper at (x, y)
        - on Linux, where nothing else in the person's session can. Only if
        the helper is there: it is kept up while signs are on (keep), and a
        sign is no reason to wait for one."""
        self._tell({"t": "sign", "text": str(text)[:60], "icon": str(icon),
                    "x": int(x), "y": int(y)})

    def _tell(self, msg: dict) -> None:
        ch = self._ch
        if ch is None:
            return
        try:
            ch.send(msg)
        except (OSError, protocol.ProtocolError):
            pass

    def ensure(self) -> None:
        """Have the helper running before anything needs it - the drop pad
        must be there the moment a drag crosses. Off the input path."""
        threading.Thread(target=self._helper, daemon=True, name="paste-start").start()

    def _start_for_copy(self) -> None:
        """A copy waits for a helper (offer): one is started, in the
        background. One start at a time; after one that failed, the next
        waits twice as long as the last, up to REVIVE_MAX_S, as for a helper
        kept up (_come_back, which tries on its own then) - the copy is
        offered each tick, and must not start one each tick."""
        now = time.monotonic()
        with self._lock:
            if (self._stopped or self._starting or self._back_due
                    or now < self._next_start):
                return
            self._starting = True
        threading.Thread(target=self._start_bg, daemon=True, name="paste-start").start()

    def _start_bg(self) -> None:
        up = False
        try:
            up = self._helper() is not None
        finally:
            with self._lock:
                self._starting = False
                if up:
                    self._next_start, self._start_wait = 0.0, REVIVE_S
                else:
                    self._next_start = time.monotonic() + self._start_wait
                    self._start_wait = min(REVIVE_MAX_S, self._start_wait * 2)

    def revive(self) -> None:
        """A person's desktop has just started (Node._desktop_started): a
        helper kept up and not there is started in it now, not at the next
        try (_come_back), which may be minutes away. Never waits.

        Seen on the AIO (2026-12-27): after a logout and a login no sign came
        by the pointer. The helper that draws it had gone with the old
        session, and nothing started another - only a drag's pad, files
        pasted from over there, or a restart of Nishro Link did. The same
        after a boot, when the service starts before anyone has logged in."""
        with self._lock:
            # A copy waiting for a helper (offer) gets one at its next try.
            self._next_start, self._start_wait = 0.0, REVIVE_S
            if self._stopped or not self._keep or self._ch is not None:
                return
            self._back_gen += 1                 # the try waiting gives way to this one
            self._back_due = False
            self._wait = REVIVE_S
        self.ensure()

    def _come_back(self) -> None:
        """A helper kept up has gone - its session ended, or it did - or one
        could not be started: try again later. A crash or a quick login is
        over in a moment (REVIVE_S); at the login screen none can start, and
        a helper that fails as it starts would be started over and over, so
        each try waits twice as long as the last, up to REVIVE_MAX_S - a
        desktop starting tries at once (revive). One try waits at a time.
        A helper that said hello and went within UP_S counts as one that
        failed (_serve): its tries go on growing."""
        with self._lock:
            if self._stopped or not self._keep or self._back_due:
                return
            self._back_gen += 1
            gen, after = self._back_gen, self._wait
            self._wait = min(REVIVE_MAX_S, max(RETRY_S, after * 2))
            self._back_due = True
        t = threading.Timer(after, self._back, args=(gen,))
        t.daemon = True
        t.start()

    def _back(self, gen: int) -> None:
        with self._lock:
            if gen != self._back_gen:
                return                          # a newer try took its place
            self._back_due = False
            if self._stopped or not self._keep or self._ch is not None:
                return
        self._helper()                          # failing, it asks for the next try

    def keep(self, on: bool) -> None:
        """Whether the helper stays up all the time - for drags, which must
        find their pad the moment they cross - or only while files copied
        over there may be pasted here (features.py: drag_files). It is
        started for those by offer() as it is, and let go of once nothing
        holds them. Never waits."""
        self._keep = bool(on)
        if not self._keep:
            self._rest_later()
        elif self._ch is None:
            self.ensure()

    def _rest_later(self, after: float = None) -> None:
        """Look, a little later, whether the helper can go. Asked each time
        something stops needing it, so nothing has to keep asking."""
        if self._keep:
            return
        t = threading.Timer(REST_S if after is None else after, self._rest)
        t.daemon = True
        t.start()

    def _rest(self) -> None:
        """Let go of a helper that nothing needs. Whether it does is settled
        under the lock, and offer() says it needs one, under the same lock,
        before it asks for one - so it either keeps this one or starts
        another, and never puts a promise on one that is going."""
        with self._lock:
            if self._keep or self._ch is None or self._copies:
                return                  # the last promise to go asks again
            left = self._used + REST_S - time.monotonic()
            if left <= 0:
                ch, self._ch = self._ch, None
        if left > 0:
            self._rest_later(left + 0.05)
            return
        ch.close(flush=0.5)
        self.log("clipboard: the paste helper is not needed now - stopped")

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            old = self._forget_all()
            ch, self._ch = self._ch, None
        if self.standins is not None:
            self.standins.close()               # what Files waits for is let go
        self._remove(old)
        if ch is not None:
            ch.close()
        try:
            self._srv.close()
        except OSError:
            pass

    # --------------------------------------------------------- the helper's
    def _helper(self):
        with self._launching:                 # a second caller waits, and shares it
            with self._lock:
                if self._ch is not None:      # cleared when its connection ends
                    return self._ch
                self._hello.clear()
            try:
                self._proc = self.launch(self.port, self.token)
            except Exception as e:
                self._failed(f"clipboard: the paste helper could not be started ({e!r})")
                return None
            if self._proc is None or not self._hello.wait(HELLO_S):
                self._failed("clipboard: the paste helper did not start")
                return None
            return self._ch

    def _failed(self, why: str) -> None:
        """Said once until a helper has been up a while again (UP_S): at the
        login screen every try fails, and the journal would have one line
        per try. Kept up, it is tried again (_come_back)."""
        if not self._said:
            self._said = True
            self.log(why)
        self._come_back()

    def _accept(self) -> None:
        while True:
            try:
                sock, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True,
                             name="paste-helper").start()

    def _serve(self, sock) -> None:
        ch = protocol.LineChannel(sock)
        up_at = None                            # when it said hello
        try:
            sock.settimeout(HELLO_S)
            hello = ch.recv()
            if not hello or not secrets.compare_digest(str(hello.get("token", "")),
                                                       self.token):
                return                          # not ours: say nothing
            sock.settimeout(None)
            kinds = hello.get("kinds")
            with self._lock:
                self._kinds = frozenset(str(k) for k in kinds) if isinstance(
                    kinds, list) else frozenset(["files"])
                old, self._ch = self._ch, ch
                self._used = up_at = time.monotonic()
            if old is not None:
                old.close()
            self._hello.set()
            self._rest_later()
            while True:
                msg = ch.recv()
                if msg is None:
                    break
                self._on(msg)
        except (OSError, protocol.ProtocolError):
            pass
        finally:
            old, went = [], False
            with self._lock:
                if self._ch is ch:              # not let go of (_rest, stop): it went
                    self._ch, went = None, True
                    old = self._forget_all()    # its promises went with it
                    if up_at is not None and time.monotonic() - up_at >= UP_S:
                        # It had worked: the next try soon, and said if it fails.
                        # Not at its hello - seen on the AIO (2026-12-27): one
                        # started as a session ended said hello, then found no
                        # display to open. Taken as working there, one that can
                        # never open its window would be started over and over.
                        self._wait, self._said = REVIVE_S, False
            self._remove(old)
            ch.close()
            if went:
                self._come_back()               # if it is kept up

    def _on(self, msg: dict) -> None:
        t, seq = msg.get("t"), msg.get("seq")
        gen = msg.get("gen")
        gen = int(gen) if isinstance(gen, int) else None
        if t in ("dragging", "drag_left", "dropped"):
            self._drag(t, [str(p) for p in msg.get("paths") or []], gen)
            return
        if t == "pad_up":
            ready = getattr(self.node, "pad_ready", None)
            if ready is not None:
                ready(gen)
            return
        if t == "log":
            # The helper's word, for this log: on Windows nothing keeps its
            # output (winsvc.start_as_person). One line, and not a long one.
            self.log("clipboard: " + " ".join(str(msg.get("msg") or "").split())[:400])
            return
        old = []
        with self._lock:
            copy = self._copies.get(seq)
            if copy is None:
                return                          # about a promise long gone
            if t in ("released", "gone") and self._current == seq:
                self._current = None            # off the clipboard: not ours to read
            if t == "gone":
                old = self._drop(copy)
                self._used = time.monotonic()
        self._remove(old)
        if t == "gone":
            self._rest_later()
        if t == "paste":
            self._paste(copy)
        if t == "want" and isinstance(msg.get("i"), int):
            self._want(copy, msg["i"])          # the file a paste waits on, next
        if t == "cancel":
            self._cancel(copy)

    def _cancel(self, copy: _Copy) -> None:
        """The person cancelled the paste, in its window (progress_tk) - or
        in Explorer's, on Windows (paste_win.Promise.stopped). Its fetch
        stops at its next piece, which tells the computer sending and
        removes what was half-written (files.receive_over); what finished
        stays - the maintainer's choice (2026-12-30). Files, waiting on a
        stand-in, is let go of now: refused. Then, if it is still what this
        clipboard holds, the copy is promised again as a new one, so a
        paste after a Cancel brings it again, as one after Explorer's does."""
        with self._lock:
            if copy.gone or copy.cancelled or not copy.fetching or copy.over():
                return                          # nothing under way to stop
            copy.cancelled = True
            again = self._current == copy.seq
        self.log("clipboard: the paste was cancelled here")
        self._event(copy, {"t": "failed", "why": CANCELLED, "cancelled": True}, last=True)
        if again:
            self._again(copy)

    def _again(self, copy: _Copy) -> None:
        """`copy` promised again as a new one: its own number for the
        helper, its own stand-ins - the old ones are refused for good - and
        the helper lets go of the old promise as it takes the new."""
        with self._lock:
            for key in [k for k, s in self._names.items() if s == copy.seq]:
                del self._names[key]
        try:
            self.offer(copy.offer)
        except Exception as e:
            self.log(f"clipboard: the copy could not be promised again ({e!r})")

    @staticmethod
    def _want(copy: _Copy, index) -> None:
        """A paste waits on file `index` of `copy`: asked for first, if its
        fetch is under way (files.Receive.first). Never waits."""
        target = copy.target
        if target is not None:
            target.first(index)

    def _drag(self, t: str, paths, gen=None) -> None:
        """The drop pad's news (paste_win, dragpic_gtk), for showing `gen`:
        files are being dragged onto it, have left it, or were dropped - and
        then the node sends them where the pointer was let go of."""
        if t == "dragging":
            self.node.drag_news(paths or None, gen)
            return
        if t == "dropped" and paths:
            try:
                self.node.drop_news(paths, gen)
            except (files.FilesError, OSError) as e:
                self.log(f"files: what was dropped could not be sent: {e}")
            return
        self.node.drag_news(None, gen)

    def _paste(self, copy: _Copy) -> None:
        if copy.kind != "files":
            self._paste_value(copy)
            return
        with self._lock:
            if copy.gone:
                return
            if copy.fetching:
                told = list(copy.events)        # pasted again: all of it at once
                landed = {e.get("i") for e in told if e["t"] in ("landed", "skipped")}
                told += [e for i, e in copy.growing.items() if i not in landed]
            else:
                copy.fetching, told = True, None
        if told is not None:
            for event in told:
                self._send(event)
            return
        try:
            # Made as the person, like everything fetched into it (Node.writing_as).
            writing_as = getattr(self.node, "writing_as", None) or contextlib.nullcontext
            if copy.standins:
                dest, target = copy.dest / FETCHING, _StandInTarget
            else:
                root = Path(self.staging())
                self._sweep(root)
                dest, target = root / f"{secrets.token_hex(4)}-{copy.seq}", _Target
            with writing_as():
                dest.mkdir(parents=True, exist_ok=True)
            fetch = target(self, copy, dest)
            with self._lock:
                if copy.dest is None:
                    copy.dest = dest
                copy.target = fetch
            self.node.files_fetch(copy.offer, fetch)
        except (files.FilesError, OSError) as e:
            self._event(copy, {"t": "failed", "why": str(e)}, last=True)
            return
        threading.Thread(target=self._watchdog, args=(copy,), daemon=True).start()

    def _paste_value(self, copy: _Copy) -> None:
        """A paste of text or an image: asked for on the clipboard's own
        link (Node.clip_ask), and handed over when it comes (value). Asked
        once; a paste given up on is told, never left waiting."""
        with self._lock:
            if copy.gone or copy.fetching:
                return
            copy.fetching = True
        ask = getattr(self.node, "clip_ask", None)
        if ask is None:
            self._event(copy, {"t": "failed", "why": "nothing here can ask for it"}, last=True)
            return
        ask(copy.offer)
        limit = VALUE_S + int(copy.offer.get("bytes") or 0) / VALUE_RATE
        threading.Thread(target=self._value_watchdog, args=(copy, limit), daemon=True,
                         name="paste-value").start()

    def _value_watchdog(self, copy: _Copy, limit: float) -> None:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            with self._lock:
                if copy.gone or copy.over():
                    return
            time.sleep(0.1)
        who = copy.offer.get("origin") or copy.offer.get("from") or "the other computer"
        self._event(copy, {"t": "failed", "why": f"{who} did not send it"}, last=True)

    def _sweep(self, root: Path) -> None:
        """Staging folders no promise owns - left by a fetch that was cut
        short, or by a service that stopped - go before a new one is made."""
        with self._lock:
            mine = {c.dest.name for c in self._copies.values() if c.dest is not None}
        try:
            stale = [p for p in root.iterdir() if p.name not in mine]
        except OSError:
            return
        self._remove(stale)

    def _watchdog(self, copy: _Copy) -> None:
        """A copy the other computer never starts sending - gone, or too old
        to be asked - must not leave a paste waiting for ever."""
        end = time.monotonic() + LISTED_S
        while time.monotonic() < end:
            with self._lock:
                if copy.gone or copy.over() or any(e["t"] == "listed" for e in copy.events):
                    return
            time.sleep(0.5)
        self._event(copy, {"t": "failed", "why": "the other computer did not send the files"},
                    last=True)

    def _event(self, copy: _Copy, event: dict, last: bool = False) -> None:
        event = dict(event, seq=copy.seq)
        with self._lock:
            if copy.over():
                return                          # already over
            copy.events.append(event)
            old = [copy.dest] if last and copy.gone and copy.dest is not None else []
        self._remove(old)                       # the fetch of a promise let go of has ended
        if event["t"] == "failed" and copy.standins and self.standins is not None:
            self.standins.fail(copy, None, event["why"])    # Files is not left waiting
        if copy.gone:
            return                              # the helper has let go of it
        self._send(event)
        if event.get("cancelled"):
            return                              # the person's own doing: no sign
        if event["t"] == "failed":
            self.log(f"clipboard: the paste could not be done: {event['why']}")
        if event["t"] in ("done", "failed"):
            pasted = getattr(self.node, "pasted", None)     # the sign by the pointer
            if pasted is not None:
                who = copy.offer.get("origin") or copy.offer.get("from") or "another device"
                try:
                    pasted(who, event["t"] == "done")
                except Exception:
                    pass

    def _send(self, event: dict) -> None:
        ch = self._ch
        if ch is None:
            return
        try:
            ch.send(event)
        except (OSError, protocol.ProtocolError):
            pass

    def _drop(self, copy: _Copy) -> list:
        """Nothing holds this promise any more. Its staging folder, to be
        removed once the lock is let go - now, or when its fetch ends, which
        is stopped if still going (_Target). Lock held."""
        copy.gone = True
        self._copies.pop(copy.seq, None)
        if copy.standins and self.standins is not None:
            self.standins.drop(copy)            # no longer watched, before its folder goes
        for key in [k for k, s in self._names.items() if s == copy.seq]:
            del self._names[key]
        if copy.dest is not None and (not copy.fetching or copy.over()):
            return [copy.dest]
        return []

    def _forget_all(self) -> list:
        """The helper has gone, and every promise with it. Lock held."""
        old = []
        for copy in list(self._copies.values()):
            old += self._drop(copy)
        self._current = None
        return old

    @staticmethod
    def _remove(folders) -> None:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


def _end(proc) -> None:
    """A helper's process ended if it is still there END_S after its
    connection closed. One that works goes by itself then, closing its
    windows; one that is stuck cannot read that it has closed (LESSONS:
    never kill a helper first). Popen on Linux (runuser, which passes the
    signal on to the helper), winsvc's process on Windows, or a test's."""
    time.sleep(END_S)
    poll, alive = getattr(proc, "poll", None), getattr(proc, "alive", None)
    try:
        if (poll is not None and poll() is not None) or (alive is not None and not alive()):
            return                      # it went
    except Exception:
        return
    for name in ("terminate", "kill"):
        end = getattr(proc, name, None)
        if end is not None:
            try:
                end()
            except Exception:
                pass                    # gone already
            return


# ------------------------------------------------------------------- start
def launcher(log):
    """How to start the helper as the person at the screen - from the service,
    or as this program run by them."""
    def launch(port, token):
        from . import window_service
        if sys.platform == "win32":
            args = window_service.self_command() + ["--paste-helper", str(port), token]
            if window_service._is_service():
                from . import winsvc
                return winsvc.start_as_person(args)
            return subprocess.Popen(args, creationflags=0x08000000)
        # Its token on its standard input, never its command line, which
        # anyone on a Linux computer can read (window_service.SECRET_ON_STDIN).
        args = window_service.self_command() + [
            "--paste-helper", str(port), window_service.SECRET_ON_STDIN]
        proc = window_service._launch_linux(args, log, secret=token)
        if proc is not None:
            threading.Thread(target=window_service._say_what_it_said, args=(proc, log),
                             daemon=True).start()
        return proc
    return launch


# ------------------------------------------------------------- the helper's
def helper_main(port: int, token: str) -> int:
    """`--paste-helper PORT TOKEN`: in the person's session, until the
    service goes."""
    try:
        sock = socket.create_connection(("127.0.0.1", int(port)), timeout=10)
    except OSError as e:
        # Seen on the AIO (2026-12-27): Ubuntu's box for an earlier crash of
        # this helper offers "Relaunch this application", ticked, and that
        # ran it again - hours later, with the port of a service long gone.
        # Its traceback was one more crash to Ubuntu, and one more box saying
        # Nishro Link had closed unexpectedly. Nothing is lost: the service
        # it was for is gone, and the one running starts its own helper.
        print(f"the service that started this is not there any more ({e})",
              file=sys.stderr)
        return 1
    sock.settimeout(None)
    ch = protocol.LineChannel(sock)
    if sys.platform == "win32":
        from . import paste_win as half
    else:
        from . import paste_tk as half
    # What it can hold: a kind it cannot is fetched by the service as before.
    ch.send({"t": "hello", "token": token, "pid": os.getpid(), "kinds": list(half.KINDS)})
    return half.run(ch)
