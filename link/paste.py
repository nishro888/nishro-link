"""Pasting files copied on another computer: nothing moves until a paste.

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

    service (here)  <-- loopback, a token -->  helper (the person)
      offer {seq, who, bytes}       -->  the promise goes on the clipboard
      <-- paste {seq}                    a paste wants the files
      listed {items}                -->  names, sizes, folders: first
      landed {i, path}              -->  each file, the moment it is whole
      skipped {i, why}              -->  or that it will not come (gone, in use)
      done {tops} | failed {why}    -->
      <-- released {seq}                 something else was copied
      <-- gone {seq}                     and no paste is taking from it
      <-- log {msg}                      a line for this log: the helper has no output

The token is made when the service starts and given to each helper it
starts: on Windows on its command line, which only the same account and
Administrators can read; on Linux on its standard input, because anyone on
the computer can read a command line there (window_service.SECRET_ON_STDIN).
"""
from __future__ import annotations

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


class _Copy:
    """One copy the helper has promised, and how its fetch is going."""

    def __init__(self, offer: dict):
        self.offer = dict(offer)
        self.seq = offer.get("seq")
        self.events = []                # what the helper has been told of the fetch
        self.fetching = False
        self.dest = None                # its staging folder, once fetched into
        self.gone = False               # nothing holds the promise any more

    def over(self) -> bool:
        return any(e["t"] in ("done", "failed") for e in self.events)


class _Target:
    """Where a copy fetched for a paste goes, and who is told (Node.files_fetch)."""

    def __init__(self, broker, copy, dest):
        self.broker, self.copy, self.dest = broker, copy, dest
        self.watch = self

    def _wanted(self):
        # The paste was stopped and something else copied since: the rest of
        # the copy is not wanted, and raising here stops it (files.receive_over).
        if self.copy.gone:
            raise files.FilesError("the paste was stopped")

    def listed(self, receive):
        self._wanted()
        root = Path(self.dest)
        items = [{"p": Path(i["path"]).relative_to(root).as_posix(), "s": i["size"],
                  "d": i["dir"]} for i in receive.items]
        self.broker._event(self.copy, {"t": "listed", "items": items})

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


class PasteBroker:
    """The service's side: one helper; one promise on the clipboard at a
    time, and any older one a paste is still taking from."""

    def __init__(self, node, launch, staging, log=print):
        self.node = node
        self.launch = launch            # (port, token) -> a process, or None
        self.staging = staging          # () -> the person's staging folder
        self.log = log
        self.token = secrets.token_hex(16)
        self._lock = threading.Lock()
        self._ch = None                 # the helper, once it has proved itself
        self._proc = None
        self._hello = threading.Event()
        self._launching = threading.Lock()  # one start at a time
        self._tried = None              # when the pad last asked for a start
        self._copies = {}               # seq -> _Copy, while the helper holds its promise
        self._current = None            # the seq whose promise is on the clipboard
        self._keep = True               # up all the time, for drags - or only when needed
        self._used = time.monotonic()   # when it was last needed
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

    def offer(self, msg: dict) -> bool:
        """Put the copy announced in `msg` on this clipboard as a promise.
        False if no helper can be had: the caller then does it the old way."""
        with self._lock:
            self._used = time.monotonic()       # before asking for it: see _rest
        ch = self._helper()
        if ch is None:
            return False
        seq = msg.get("seq")
        who = msg.get("origin") or msg.get("from") or "another device"
        with self._lock:
            if seq not in self._copies:
                self._copies[seq] = _Copy(msg)
            self._current = seq
        try:
            ch.send({"t": "offer", "seq": seq, "who": who,
                     "bytes": int(msg.get("bytes") or 0)})
        except (OSError, protocol.ProtocolError):
            with self._lock:
                if self._current == seq:
                    self._current = None
            return False
        self.log(f"clipboard: the files {who} copied are ready to paste here")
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
            old = self._forget_all()
            ch, self._ch = self._ch, None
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
                self.log(f"clipboard: the paste helper could not be started ({e!r})")
                return None
            if self._proc is None or not self._hello.wait(HELLO_S):
                self.log("clipboard: the paste helper did not start")
                return None
            return self._ch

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
        try:
            sock.settimeout(HELLO_S)
            hello = ch.recv()
            if not hello or not secrets.compare_digest(str(hello.get("token", "")),
                                                       self.token):
                return                          # not ours: say nothing
            sock.settimeout(None)
            with self._lock:
                old, self._ch = self._ch, ch
                self._used = time.monotonic()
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
            old = []
            with self._lock:
                if self._ch is ch:
                    self._ch = None
                    old = self._forget_all()    # its promises went with it
            self._remove(old)
            ch.close()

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
        with self._lock:
            if copy.gone:
                return
            if copy.fetching:
                told = list(copy.events)        # pasted again: all of it at once
            else:
                copy.fetching, told = True, None
        if told is not None:
            for event in told:
                self._send(event)
            return
        try:
            root = Path(self.staging())
            self._sweep(root)
            dest = root / f"{secrets.token_hex(4)}-{copy.seq}"
            # Made as the person, like everything fetched into it (Node.writing_as).
            writing_as = getattr(self.node, "writing_as", None) or contextlib.nullcontext
            with writing_as():
                dest.mkdir(parents=True, exist_ok=True)
            with self._lock:
                copy.dest = dest
            self.node.files_fetch(copy.offer, _Target(self, copy, dest))
        except (files.FilesError, OSError) as e:
            self._event(copy, {"t": "failed", "why": str(e)}, last=True)
            return
        threading.Thread(target=self._watchdog, args=(copy,), daemon=True).start()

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
        if copy.gone:
            return                              # the helper has let go of it
        self._send(event)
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
    sock = socket.create_connection(("127.0.0.1", int(port)), timeout=10)
    sock.settimeout(None)
    ch = protocol.LineChannel(sock)
    ch.send({"t": "hello", "token": token, "pid": os.getpid()})
    if sys.platform == "win32":
        from . import paste_win
        return paste_win.run(ch)
    from . import paste_tk
    return paste_tk.run(ch)
