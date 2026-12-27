"""The Linux half of pasting files copied on another computer (paste.py).

GNOME's Files pastes files that are on this computer: the clipboard holds
their addresses (x-special/gnome-copied-files, text/uri-list), and Files
copies from there. So here the promise is the clipboard itself, owned by
this program and filled only at the moment something asks for it: the copy
is fetched into a staging folder first, and the addresses handed over are
those - Files then copies them on to where the paste was made, with its own
progress. Until a paste, nothing moves.

X11's clipboard, through XWayland - the one a program not in front may own,
which GNOME joins with Wayland's - answered by Tk's `selection handle`,
which asks for the data only when someone wants it. One Tk, on the helper's
main thread; the service's messages arrive on another, and wake it.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.parse

POLL_MS = 100
FETCH_S = 6 * 3600.0            # how long a paste may wait for a big copy
# Files copies from the staging folder after it has the addresses, and says
# nothing when it has finished: staged files stay this long after the last
# paste handed them over, even once something else has been copied.
GRACE_S = 600.0


def uri(path: str) -> str:
    return "file://" + urllib.parse.quote(str(path))


def gnome_copied(tops) -> str:
    """x-special/gnome-copied-files, as GNOME's Files writes it: "copy",
    then one address a line - a paste copies, never moves."""
    return "\n".join(["copy"] + [uri(t) for t in tops])


def uri_list(tops) -> str:
    return "".join(uri(t) + "\r\n" for t in tops)


class Promise:
    """One copy from another computer, promised on this clipboard."""

    def __init__(self, seq, ask):
        self.seq, self.ask = seq, ask
        self.cond = threading.Condition()
        self.tops = None
        self.error = None
        self.asked = False
        self.handed = None              # when a paste was last given the addresses
        self.released = None            # when it left the clipboard

    def finished(self, now: float) -> bool:
        """Can nothing still be reading what was staged for it? Off the
        clipboard, and never pasted - or not for GRACE_S."""
        if self.released is None:
            return False
        if not self.asked:
            return True
        return now - max(self.released, self.handed or 0.0) >= GRACE_S

    def event(self, msg: dict) -> None:
        with self.cond:
            if msg.get("t") == "done":
                self.tops = [str(t) for t in msg.get("tops") or []]
            elif msg.get("t") == "failed":
                self.error = str(msg.get("why") or "failed")
            self.cond.notify_all()

    def wait(self, timeout: float = FETCH_S):
        """The copy's top-level files once they are all here - fetching them
        first if nobody has yet - or None if that failed."""
        with self.cond:
            if not self.asked:
                self.asked = True
                self.ask(self.seq)
            self.cond.wait_for(lambda: self.tops is not None or self.error is not None,
                               timeout=timeout)
            return self.tops


class PictureProcess:
    """The drag helper (dragpic_gtk), in a process of its own - two toolkits
    do not share one: the picture of files another computer is dragging, and
    the drop pad for files dragged from here. Started with this helper
    (warm), so the pad is up at once when a drag crosses, and again when
    wanted if it has gone. Told one JSON line at a time; what it says back -
    the pad is up, what is dragged onto it - goes on to `tell`."""

    SAYS = ("pad_up", "dragging", "drag_left", "dropped")

    def __init__(self, start=None, tell=None):
        self.proc = None
        self._start = start or self._launch
        self.tell = tell or (lambda msg: None)

    def warm(self) -> None:
        """Started now, before anything needs it: a pad wanted the moment a
        drag crosses must not wait for GTK to load."""
        if self.proc is None:
            self._begin()

    def send(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "picture_at":
            line, wanted = {"t": "at", "x": msg.get("x"), "y": msg.get("y")}, False
        elif t == "pad":
            line = {k: msg[k] for k in ("on", "at", "linger", "x", "y", "gen") if k in msg}
            line["t"] = "pad"
            wanted = bool(msg.get("on"))
        elif t == "sign":
            line = {"t": "sign", "text": str(msg.get("text") or "")[:60],
                    "icon": str(msg.get("icon") or "copy"),
                    "x": int(msg.get("x") or 0), "y": int(msg.get("y") or 0)}
            wanted = True
        else:
            line = {"t": "picture", "info": msg.get("info")}
            wanted = bool(line["info"])
        if self.proc is None and wanted:
            self._begin()
        if self.proc is None:
            return
        try:
            self.proc.stdin.write((json.dumps(line) + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.proc = None

    def _begin(self) -> None:
        self.proc = self._start()
        out = getattr(self.proc, "stdout", None)
        if out is not None:
            threading.Thread(target=self._listen, args=(out,), daemon=True,
                             name="drag-helper-out").start()

    def _listen(self, out) -> None:
        for line in out:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict) or msg.get("t") not in self.SAYS:
                continue
            said = {"t": msg["t"]}
            if "paths" in msg:
                said["paths"] = [str(p) for p in msg.get("paths") or []]
            if isinstance(msg.get("gen"), int):
                said["gen"] = msg["gen"]          # which showing it is about
            try:
                self.tell(said)
            except Exception:
                pass

    @staticmethod
    def _launch():
        from . import window_service
        try:
            return subprocess.Popen(window_service.self_command() + ["--drag-picture"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    env=dict(os.environ, GDK_BACKEND="x11"))
        except OSError:
            return None

    def close(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()          # it ends when its input does
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def run(ch) -> int:
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError as e:
        # Seen on the AIO (2026-12-27): one started as the person logged out
        # found the display gone, and its traceback put twenty lines in the
        # journal at every logout. The service keeps what it says (one line,
        # window_service._say_what_it_said) and tries again later.
        print(f"no display to open ({e})", file=sys.stderr)
        return 1
    root.withdraw()
    inbox = queue.Queue()
    now = {"promise": None}             # the one on offer
    promises = {}                       # seq -> Promise, until nothing can need it

    def say(msg):
        try:
            ch.send(msg)
        except Exception:
            pass                        # the service has gone: the reader says so

    def ask(seq):
        say({"t": "paste", "seq": seq})

    def let_go(promise):
        promise.released = time.monotonic()
        say({"t": "released", "seq": promise.seq})

    def handler(render):
        def answer(offset, length):
            promise = now["promise"]
            tops = promise.wait() if promise is not None else None
            if not tops:
                return ""
            promise.handed = time.monotonic()
            text = render(tops)
            offset, length = int(offset), int(length)
            return text[offset:offset + length]
        return answer

    root.selection_handle(handler(gnome_copied), selection="CLIPBOARD",
                          type="x-special/gnome-copied-files")
    root.selection_handle(handler(uri_list), selection="CLIPBOARD", type="text/uri-list")

    def lost(promise):
        # Another program took the clipboard from this promise. Bound to the
        # promise it was set for, so a late call can never let go of a newer one.
        if now["promise"] is promise:
            now["promise"] = None
            let_go(promise)

    def ours() -> bool:
        return str(root.tk.call("selection", "own", "-selection", "CLIPBOARD")) != ""

    def pump():
        while True:
            try:
                offer = inbox.get_nowait()
            except queue.Empty:
                break
            if offer is None:
                root.destroy()          # the service has gone
                return
            seq = offer.get("seq")
            promise = promises.get(seq)
            if promise is None:
                promise = promises[seq] = Promise(seq, ask)
            promise.released = None
            old, now["promise"] = now["promise"], promise
            if old is promise and ours():
                continue                # offered again, and still on the clipboard
            if old is not None and old is not promise:
                let_go(old)             # Tk tells only of another program taking it
            root.selection_own(selection="CLIPBOARD",
                               command=lambda p=promise: lost(p))
        moment = time.monotonic()
        for seq, promise in list(promises.items()):
            if promise is not now["promise"] and promise.finished(moment):
                del promises[seq]
                say({"t": "gone", "seq": seq})
        root.after(POLL_MS, pump)

    def reader():
        while True:
            msg = ch.recv()
            if msg is None:
                break
            if msg.get("t") == "offer":
                inbox.put(msg)
                continue
            if msg.get("t") in ("picture", "picture_at", "pad", "sign"):
                picture.send(msg)       # its own process: never this Tk
                continue
            promise = promises.get(msg.get("seq"))
            if promise is not None:
                promise.event(msg)
        inbox.put(None)

    picture = PictureProcess(tell=say)
    picture.warm()
    threading.Thread(target=reader, daemon=True, name="paste-reader").start()
    root.after(POLL_MS, pump)
    root.mainloop()
    picture.close()
    return 0
