"""The Linux half of pasting what was copied on another computer (paste.py).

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

Text could be promised the same way - the clipboard answering the text
types only (handlers), asked of the service and handed over as it comes
(`value`) - but is not offered (KINDS): GNOME reads every copy the moment
it is made, to keep it should its program quit (mutter's clipboard manager:
text/plain and image/* at each change of the clipboard's owner, and no way
to be left out but to offer neither), and KDE's Klipper does as well. A
promise of text would be brought at the copy all the same, and cost a
helper kept up for it. So text comes at the copy, as before; an image too,
which Tk could not hand over anyway. A promise of files lists the file
types only, which no clipboard manager reads.

But Files itself reads that list at every change of the clipboard and every
folder it shows, as a paste does, so a promise answered by fetching was
fetched at the first look. Where the service holds the copy as stand-ins
(standins.py), the offer names them: they are the answer, at once, and the
copy comes only when Files opens them - the paste. How far that has come is
shown in a window of its own, with Cancel (progress_tk), told here by the
service as it goes.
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

from .clip import PROMISE_MARK

POLL_MS = 100
KINDS = ("files",)              # what this helper offers to hold (paste.py's hello):
HOLDS = ("files", "text")       # what it can - text kept for a desktop that reads no copy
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


def handlers(kind: str) -> dict:
    """What a promise of `kind` answers on the clipboard: type -> the
    format Tk sends it in. Only that kind's: a promise of text lists no
    file types, so a folder offers no paste of it."""
    if kind == "text":
        return {"UTF8_STRING": "UTF8_STRING", "text/plain;charset=utf-8": "UTF8_STRING",
                "STRING": "STRING", "TEXT": "STRING", "text/plain": "STRING"}
    return {"x-special/gnome-copied-files": "STRING", "text/uri-list": "STRING"}


EVERY_TYPE = frozenset(handlers("files")) | frozenset(handlers("text"))


def serve(root, kind: str, answers: dict, text_answer: str) -> None:
    """The clipboard's answers for a promise of `kind`: its own types, each
    to its Tcl command (`answers` for the file types, `text_answer` for the
    text ones) - and the other kind's taken away (an empty command)."""
    want = handlers(kind)
    for kind_type in EVERY_TYPE - set(want):
        root.tk.call("selection", "handle", "-selection", "CLIPBOARD",
                     "-type", kind_type, root._w, "")
    for kind_type, fmt in want.items():
        root.tk.call("selection", "handle", "-selection", "CLIPBOARD", "-type", kind_type,
                     "-format", fmt, root._w, answers.get(kind_type, text_answer))
    if PROMISE_MARK in answers:
        # With every promise: the service finds it in the clipboard's list of
        # types while the promise is there (clip.marked), whatever this
        # program has or has not said. The list Tk answers itself.
        root.tk.call("selection", "handle", "-selection", "CLIPBOARD", "-type", PROMISE_MARK,
                     "-format", "STRING", root._w, answers[PROMISE_MARK])


class Promise:
    """One copy from another computer, promised on this clipboard."""

    def __init__(self, seq, ask, kind="files", standins=None):
        self.seq, self.ask = seq, ask
        self.kind = kind if kind in HOLDS else "files"
        self.cond = threading.Condition()
        # The service's stand-ins of the copy (standins.py): handed over as
        # they are, with nothing asked - opening them is what fetches it.
        self.standins = [str(p) for p in standins] if standins else None
        self.tops = self.standins
        self.value = None               # the text, once it has come
        self._pieces = {}
        self.error = None
        self.asked = False
        self.handed = None              # when a paste was last given the addresses
        self.released = None            # when it left the clipboard

    def finished(self, now: float) -> bool:
        """Can nothing still be reading what was staged for it? Off the
        clipboard, and never pasted - or not for GRACE_S."""
        if self.released is None:
            return False
        if self.kind != "files":
            return True                 # text: handed over whole, and read then
        if not (self.standins and self.handed) and not self.asked:
            return True
        # Stand-ins handed over may be being pasted: nothing here says when.
        return now - max(self.released, self.handed or 0.0) >= GRACE_S

    def event(self, msg: dict) -> None:
        with self.cond:
            if msg.get("t") == "done":
                self.tops = self.standins or [str(t) for t in msg.get("tops") or []]
            elif msg.get("t") == "failed":
                self.error = str(msg.get("why") or "failed")
            elif msg.get("t") == "value" and self.value is None:
                self._pieces[int(msg.get("i") or 0)] = str(msg.get("v") or "")
                if len(self._pieces) >= int(msg.get("n") or 1):
                    self.value = "".join(self._pieces[i] for i in sorted(self._pieces))
                    self._pieces = {}
            self.cond.notify_all()

    def wait(self, timeout: float = FETCH_S):
        """The copy's top-level files once they are all here - fetching them
        first if nobody has yet - or None if that failed."""
        with self.cond:
            if self.standins:
                return self.standins
            if not self.asked:
                self.asked = True
                self.ask(self.seq)
            self.cond.wait_for(lambda: self.tops is not None or self.error is not None,
                               timeout=timeout)
            return self.tops

    def wait_value(self, timeout: float = FETCH_S):
        """The text, asked for first if nobody has yet - or None if that
        failed. The service gives up first, and says so (paste.VALUE_S)."""
        with self.cond:
            if not self.asked:
                self.asked = True
                self.ask(self.seq)
            self.cond.wait_for(lambda: self.value is not None or self.error is not None,
                               timeout=timeout)
            return self.value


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


class ToTheWindow:
    """What a paste's window (progress_tk) is told: carried from the reader
    thread to the Tk one, and handed over at the helper's tick. Whatever goes
    wrong in a window is said once in the log and goes no further - the tick
    is the clipboard's too, and one that raised would never come again."""

    def __init__(self, windows, say):
        self.windows, self.say = windows, say
        self.waiting = queue.Queue()
        self.failed = False

    def put(self, msg) -> None:
        """Any thread."""
        self.waiting.put(msg)

    def tick(self) -> None:
        """The Tk thread: what came, told; then the windows looked at."""
        while True:
            try:
                msg = self.waiting.get_nowait()
            except queue.Empty:
                break
            self._safely(self.windows.told, msg)
        self._safely(self.windows.tick)

    def _safely(self, do, *args) -> None:
        try:
            do(*args)
        except Exception as e:
            if not self.failed:
                self.failed = True
                self.say({"t": "log", "msg": f"the paste's window: {e!r}"})


def read(ch, offers, shown, picture, promises) -> None:
    """The service's messages, on a thread of their own until it goes: an
    offer for the Tk thread, a picture for its own process, how far a paste
    has come for its window, and the rest for the promise it is about."""
    while True:
        msg = ch.recv()
        if msg is None:
            break
        t = msg.get("t")
        if t == "offer":
            offers.put(msg)
            continue
        if t in ("picture", "picture_at", "pad", "sign"):
            picture.send(msg)           # its own process: never this Tk
            continue
        if t == "progress":
            shown.put(msg)              # its window, on the Tk thread
            continue
        if t in ("done", "failed"):
            shown.put(msg)              # and the window goes
        promise = promises.get(msg.get("seq"))
        if promise is not None:
            promise.event(msg)
    # The service has gone: a paste waiting for it would wait for nothing.
    for promise in list(promises.values()):
        promise.event({"t": "failed", "why": "Nishro Link has stopped"})
    offers.put(None)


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

    from . import progress_tk
    shown = ToTheWindow(progress_tk.Windows(root, say, log=lambda text: say({"t": "log", "msg": text})),
                        say)

    def ask(seq):
        say({"t": "paste", "seq": seq})

    def let_go(promise):
        promise.released = time.monotonic()
        say({"t": "released", "seq": promise.seq})

    def handler(render):
        def answer(offset, length):
            promise = now["promise"]
            if promise is None:
                return ""
            if promise.kind == "text":
                text = promise.wait_value()
            else:
                tops = promise.wait()
                text = render(tops) if tops else None
            if not text:
                return ""
            promise.handed = time.monotonic()
            offset, length = int(offset), int(length)
            return text[offset:offset + length]
        return answer

    def mark(offset, length):
        promise = now["promise"]            # its number: what the mark holds
        text = "" if promise is None else str(promise.seq)
        offset, length = int(offset), int(length)
        return text[offset:offset + length]

    # Each answer made a Tcl command once; a promise only chooses which of
    # them the clipboard has (serve) - not one more command for every copy.
    answers = {"x-special/gnome-copied-files": root.register(handler(gnome_copied)),
               "text/uri-list": root.register(handler(uri_list)),
               PROMISE_MARK: root.register(mark)}
    text_answer = root.register(handler(None))
    serve(root, "files", answers, text_answer)

    def lost(promise):
        # Another program took the clipboard from this promise. Bound to the
        # promise it was set for, so a late call can never let go of a newer one.
        if now["promise"] is promise:
            now["promise"] = None
            let_go(promise)

    def ours() -> bool:
        return str(root.tk.call("selection", "own", "-selection", "CLIPBOARD")) != ""

    def pump():
        shown.tick()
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
                promise = promises[seq] = Promise(seq, ask, str(offer.get("kind") or "files"),
                                                  standins=offer.get("tops"))
            promise.released = None
            old, now["promise"] = now["promise"], promise
            if old is promise and ours():
                continue                # offered again, and still on the clipboard
            if old is not None and old is not promise:
                let_go(old)             # Tk tells only of another program taking it
            serve(root, promise.kind, answers, text_answer)
            root.selection_own(selection="CLIPBOARD",
                               command=lambda p=promise: lost(p))
        moment = time.monotonic()
        for seq, promise in list(promises.items()):
            if promise is not now["promise"] and promise.finished(moment):
                del promises[seq]
                say({"t": "gone", "seq": seq})
        root.after(POLL_MS, pump)

    picture = PictureProcess(tell=say)
    picture.warm()
    threading.Thread(target=read, args=(ch, inbox, shown, picture, promises),
                     daemon=True, name="paste-reader").start()
    root.after(POLL_MS, pump)
    root.mainloop()
    picture.close()
    return 0
