"""The desk agent: the Windows service's hands on whichever screen is showing.

Windows keeps the lock screen and the login screen on a desktop ordinary
programs cannot touch, and a service lives in a session with no screen at all.
So the service keeps the link - the network, the group, the password - and
starts this small agent in the console session, as SYSTEM, on the desktop that
is showing right now: the normal one, the lock screen, the login screen, a UAC
prompt. The agent reads the keyboard and mouse there and plays remote input
there. When the showing desktop changes, the agent says where to and exits; the
service starts a new one there. The link itself never drops.

    service (session 0)                         agent (console session)
      Node ── AgentCapture / AgentInjector ──  WinCapture, WindowsInjector,
             AgentHub  <── loopback, token ──> clipboard, desktop detection

Everything crosses one loopback socket as JSON lines; the agent proves itself
with a token only the service gave it. Input from the agent goes straight into
the node's usual callbacks; the node's commands go straight back. Capture's
hook thread only ever queues (P1), exactly as before.
"""
from __future__ import annotations

import os
import secrets
import socket
import threading
import time

from . import protocol

HELLO_TIMEOUT = 5.0


def _spool(way: str):
    """Where an image crosses between the service and its agent: a file in
    the service's own folder, which only SYSTEM and Administrators can read.
    Both are SYSTEM; the channel between them takes 128 KB lines at most."""
    from . import service
    return service.BASE / "private" / f"clip-{way}.png"


# ================================================================ service side
class AgentHub:
    """Accepts the agent, relaunches it, and relays between it and the node."""

    def __init__(self, launch=None, log=None):
        self.launch = launch              # (port, token, desktop name) -> proc
        self.log = log or (lambda *_: None)
        self.token = secrets.token_hex(16)
        self.sink = None
        self.suppress = (False, False, False)
        self.raw = False                  # game mode: the mouse's own counts
        self._ch = None
        self._lock = threading.Lock()
        self._desk = None                 # the agent's desktop geometry
        self._desk_name = "Default"       # where the next agent should start
        self._proc = None
        self._stop = False
        self._calls = {}                  # rid -> [Event, value]
        # () -> the files the person at the screen copied, asked as them
        # (nishro_link.files_copied_by_person); None where not needed.
        self.person_files = None
        self._person_seq, self._person_got = None, []
        self._read_failing = False        # said once a run of failed reads, not each
        self._srv = socket.socket()
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(2)
        self.port = self._srv.getsockname()[1]
        self.connected = threading.Event()

    # ---------------------------------------------------------- lifecycle
    def start(self) -> None:
        if getattr(self, "_started", False):
            return                        # started early by the service, again by
        self._started = True              # the node: once is enough
        threading.Thread(target=self._accept, daemon=True).start()
        if self.launch:
            threading.Thread(target=self._supervise, daemon=True).start()

    def stop(self) -> None:
        self._stop = True
        self.send({"t": "bye"})
        try:
            self._srv.close()
        except OSError:
            pass
        self._kill()

    def _kill(self) -> None:
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.kill()
            except Exception:
                pass

    def _supervise(self) -> None:
        """Keep one agent running, on the desktop that is showing."""
        while not self._stop:
            p = self._proc
            if p is None or not p.alive():
                self.connected.clear()
                try:
                    self._proc = self.launch(self.port, self.token, self._desk_name)
                    self.log(f"agent started on the {self._desk_name} desktop")
                except Exception as e:
                    self._proc = None
                    self.log(f"agent not started ({e}) - trying again")
                    time.sleep(2.0)
                    continue
                self.connected.wait(HELLO_TIMEOUT)
            time.sleep(0.25)

    def _accept(self) -> None:
        while not self._stop:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn) -> None:
        ch = protocol.LineChannel(conn)
        try:
            conn.settimeout(HELLO_TIMEOUT)
            hello = ch.recv()
            if not hello or not secrets.compare_digest(str(hello.get("token", "")),
                                                       self.token):
                return                          # not ours: say nothing
            conn.settimeout(None)
            with self._lock:
                old, self._ch = self._ch, ch     # the newest agent wins
            if old is not None:
                old.close()
            self._desk_name = hello.get("desk") or self._desk_name
            ch.send({"t": "sup", "a": list(self.suppress)})
            if self.raw:
                ch.send({"t": "raw", "a": [True]})
            self.connected.set()
            while not self._stop:
                msg = ch.recv()
                if msg is None:
                    break
                self._on(msg)
        except (OSError, protocol.ProtocolError):
            pass
        finally:
            with self._lock:
                if self._ch is ch:
                    self._ch = None
            ch.close()

    # ------------------------------------------------------------ from it
    def _on(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "ev":
            sink, a = self.sink, msg.get("a") or []
            if sink is not None:
                getattr(sink, "on_" + msg.get("k", ""), lambda *_: None)(*a)
        elif t == "desk":
            from .desktop import Desktop
            self._desk = Desktop(int(msg["x"]), int(msg["y"]), int(msg["w"]),
                                 int(msg["h"]),
                                 tuple(tuple(p) for p in msg.get("parts") or ()))
        elif t == "moving":
            self._desk_name = msg.get("to") or "Default"
            self.log(f"the {self._desk_name} desktop is showing - moving there")
        elif t == "ret":
            box = self._calls.get(msg.get("rid"))
            if box is not None:
                box[1] = msg.get("v")
                box[0].set()

    # -------------------------------------------------------------- to it
    def send(self, msg: dict) -> bool:
        with self._lock:
            ch = self._ch
        if ch is None:
            return False                  # between agents: dropped, like a gap
        ch.send(msg)
        return True

    def call(self, what: str, timeout: float, **args):
        rid = secrets.token_hex(4)
        box = [threading.Event(), None]
        self._calls[rid] = box
        try:
            if not self.send(dict(args, t=what, rid=rid)):
                return None
            box[0].wait(timeout)
            return box[1]
        finally:
            self._calls.pop(rid, None)

    def desktop(self):
        return self._desk

    # the clipboard lives in the console session too
    def clip_seq(self):
        v = self.call("clip_seq", 1.0)
        if v == 0 and not getattr(self, "_said_seq", False):
            self._said_seq = True         # once: it is a fact about this desktop
            self.log("clipboard: the desk agent sees no change counter here - "
                     "the clipboard is read when the pointer leaves instead")
        return 0 if v is None else v      # a number: see ClipboardSync.cheap()

    def clip_read(self, images: bool = True):
        """The clipboard as the agent reads it in the person's session (an
        image only if `images`: clip.IMAGE_LEFT) - or
        None: look again. Another program held it (a browser does, a moment
        after Ctrl+C), or no agent answered (it is changing desktops). Never
        "" for either: an empty clipboard is a fact, and the copy is then
        taken as seen and never goes over (ClipboardSync.poll) - reported
        2026-11-21 as a copied text that sometimes did not arrive."""
        from . import clip
        v = self.call("clip_get", 10.0, **({} if images else {"images": False}))
        if v is None or (isinstance(v, dict) and v.get("busy")):
            if not self._read_failing:
                self._read_failing = True
                self.log("clipboard: the desk agent did not answer a read - looking again"
                         if v is None else
                         "clipboard: another program is holding it - looking again")
            return None
        self._read_failing = False
        if isinstance(v, dict) and v.get("error"):
            self.log(f"clipboard: could not be read here ({v['error']})")
            return ""
        value = clip.from_wire(v) or ""
        if v == "" and self.person_files is not None:
            # The agent is SYSTEM, and Windows hides a file list copied in
            # Explorer from SYSTEM even in the person's own session (TESTLOG
            # 2026-10-24): nothing to read may mean files, so the person is
            # asked - once for each change of the clipboard. Only when the
            # agent did read nothing: one that did not answer is changing
            # desktops (the lock screen), and nobody there has copied.
            paths = self._files_as_person()
            if paths:
                return (clip.FILES, paths)
        return value

    def _files_as_person(self):
        seq = self.call("clip_seq", 1.0)
        if seq and seq == self._person_seq:
            return self._person_got
        got = self.person_files()
        if got is None:
            self.log("clipboard: could not ask for the files copied here")
            return []
        self._person_seq, self._person_got = seq, got
        return got

    def clip_write(self, value) -> bool:
        from . import clip
        ok = self.call("clip_set", 10.0, v=clip.to_wire(value, lambda: _spool("in")))
        if ok is None:
            self.log("clipboard: the desk agent did not answer a write")
        elif isinstance(ok, dict):
            self.log(f"clipboard: could not be written here ({ok.get('error')})")
            return False
        return bool(ok)


class AgentCapture:
    """What the node sees as its capture: events come from the agent."""

    def __init__(self, hub: AgentHub):
        self.hub = hub

    def start(self, sink) -> None:
        self.hub.sink = sink
        self.hub.start()

    def stop(self) -> None:
        self.hub.stop()

    def set_suppress(self, mouse, keyboard, cursor_here=False) -> None:
        s = (bool(mouse), bool(keyboard), bool(cursor_here))
        if s != self.hub.suppress:
            self.hub.suppress = s
            self.hub.send({"t": "sup", "a": list(s)})

    def set_raw(self, on) -> None:
        on = bool(on)
        if on != self.hub.raw:
            self.hub.raw = on
            self.hub.send({"t": "raw", "a": [on]})

    def set_origin(self, x, y) -> None:
        pass                              # the agent measures its own desktop


class AgentInjector:
    """What the node sees as its injector: input is played by the agent."""

    def __init__(self, hub: AgentHub):
        self.hub = hub

    def _do(self, kind, *a):
        self.hub.send({"t": "inj", "k": kind, "a": list(a)})

    def move_abs(self, x, y):
        self._do("move_abs", x, y)

    def move(self, dx, dy):
        self._do("move", dx, dy)

    def button(self, name, down):
        self._do("button", name, bool(down))

    def wheel(self, dx, dy):
        self._do("wheel", dx, dy)

    def key(self, code, down):
        self._do("key", code, int(down))

    def text(self, s):
        """Characters, typed as characters (WindowsInjector.text) - how Bangla
        from another computer's keyboard reaches the screen (bangla.py)."""
        self._do("text", str(s))

    def spotlight(self, x, y):
        self._do("spotlight", int(x), int(y))

    def caps(self, on):
        """The group's Caps Lock, made the person's session's
        (WindowsInjector.caps)."""
        self._do("caps", bool(on))

    def move_rel(self, dx, dy):
        """A game's movement, played by the agent as a mouse's own."""
        self._do("move_rel", int(dx), int(dy))

    def game(self, on):
        """Game mode on or off where the agent plays the input: it watches
        for a game holding the pointer, and says so (on_held)."""
        self._do("game", bool(on))

    def capslock_now(self):
        return None             # the agent reads it there and says so (run)

    def sign(self, text, icon="copy"):
        """The sign by the pointer (sign_win), drawn in the person's session."""
        self._do("sign", str(text)[:60], str(icon))

    def set_origin(self, x, y):
        pass

    def close(self):
        pass


# ================================================================== agent side
class _Relay:
    """The capture's sink, in the agent: every callback becomes a message."""

    def __init__(self, ch):
        self.ch = ch

    def __getattr__(self, name):
        if not name.startswith("on_"):
            raise AttributeError(name)
        kind = name[3:]
        return lambda *a: self.ch.send({"t": "ev", "k": kind, "a": list(a)})


def run(port: int, token: str, capture=None, injector=None, detect=None,
        desk_name=None, showing=None, clip_get=None, clip_set=None, clip_seq=None,
        watch_every: float = 0.25, stop: threading.Event = None) -> int:
    """The agent's life: connect, relay, and leave when the desktop changes.
    Everything it touches is injectable, so the relay is testable anywhere.
    Returns 2 when it left because another desktop is showing."""
    from . import clip as _clip
    from .desktop import detect as _detect
    detect = detect or _detect
    desk_name = desk_name or (lambda: "Default")
    showing = showing or desk_name
    clip_get = clip_get or _clip.get
    clip_set = clip_set or _clip.set
    clip_seq = clip_seq or _clip.sequence
    stop = stop or threading.Event()

    sock = socket.create_connection(("127.0.0.1", int(port)), timeout=5)
    sock.settimeout(None)
    ch = protocol.LineChannel(sock)
    mine = desk_name()
    ch.send({"t": "hello", "token": token, "desk": mine, "pid": os.getpid()})
    d = detect()
    ch.send({"t": "desk", "x": d.x, "y": d.y, "w": d.w, "h": d.h,
             "parts": [list(p) for p in d.parts]})
    if injector is None:
        from .inject import make_injector
        injector = make_injector(screen=d.size, origin=(d.x, d.y))
    if capture is None:
        from .capture_win import WinCapture
        capture = WinCapture(origin=(d.x, d.y))
    capture.start(_Relay(ch))
    note = getattr(capture, "note_injected", None)
    # A game holding the pointer here, or letting it go: the service is told,
    # and tells the computer driving (NodeCore.local_held).
    if hasattr(injector, "on_held"):
        injector.on_held = lambda on, x=None, y=None: ch.send(
            {"t": "ev", "k": "held", "a": [bool(on), x, y]})
    result = {"code": 0}

    def reader():
        try:
            while not stop.is_set():
                msg = ch.recv()
                if msg is None:
                    break
                t = msg.get("t")
                if t == "inj":
                    k, a = msg.get("k"), msg.get("a") or []
                    try:
                        getattr(injector, k)(*a)
                    except Exception:
                        # One that fails - a sign that cannot be drawn, say -
                        # must not end this reader: every key after it would
                        # be lost, with the desk agent still connected.
                        continue
                    if k in ("move_abs", "move_rel") and note:
                        # Where the pointer rests while this computer's own
                        # mouse is held off. While a game holds it, that is
                        # where the game has it, not where it was asked to be.
                        # Asked of the injector's class: only one that
                        # can tell (WindowsInjector) is asked at all.
                        kind = type(injector)
                        held = getattr(kind, "holding", None)
                        where = getattr(kind, "where", None)
                        try:
                            if where is not None and (
                                    k == "move_rel" or (held is not None and held(injector))):
                                note(*where(injector))
                            elif k == "move_abs":
                                note(*a)
                        except Exception:
                            pass          # a resting place is not worth the reader
                elif t == "sup":
                    capture.set_suppress(*msg.get("a", [False, False, False]))
                elif t == "raw":
                    raw = getattr(capture, "set_raw", None)
                    if raw is not None:
                        raw(bool((msg.get("a") or [False])[0]))
                elif t in ("clip_seq", "clip_get", "clip_set"):
                    rid = msg.get("rid")

                    def answer(t=t, rid=rid, v=msg.get("v"),
                               images=msg.get("images") is not False):
                        # A failure says why, in the service's log - not "".
                        try:
                            if t == "clip_seq":
                                value = clip_seq()
                            elif t == "clip_get":
                                got = clip_get() if images else clip_get(images=False)
                                # None is "another program holds it - look
                                # again", and must not arrive as no answer.
                                value = ({"busy": True} if got is None else
                                         {"error": _clip.last_error}
                                         if got == "" and _clip.last_error else
                                         _clip.to_wire(got, lambda: _spool("out")))
                            else:
                                value = clip_set(_clip.from_wire(v))
                                if not value and _clip.last_error:
                                    value = {"error": _clip.last_error}
                        except Exception as e:
                            value = {"error": repr(e)}
                        ch.send({"t": "ret", "rid": rid, "v": value})
                    threading.Thread(target=answer, daemon=True).start()
                elif t == "bye":
                    break
        except (OSError, protocol.ProtocolError):
            pass
        stop.set()

    threading.Thread(target=reader, daemon=True).start()
    last = d
    ticks = 0
    # Caps Lock, read here in the person's session: the service's own
    # session is not where anyone types (NodeCore.local_caps).
    caps_now = getattr(injector, "capslock_now", None)
    caps_said = None
    try:
        while not stop.wait(watch_every):
            now = showing()
            if now and now != mine:
                # The lock screen, the login screen or a UAC prompt came up (or
                # went): say where, and make way for an agent there.
                ch.send({"t": "moving", "to": now})
                result["code"] = 2
                break
            if caps_now is not None:
                try:
                    caps = caps_now()
                except Exception:
                    caps = None
                if caps is not None and caps != caps_said:
                    caps_said = caps
                    ch.send({"t": "ev", "k": "caps", "a": [bool(caps)]})
            ticks += 1
            if ticks % max(1, int(3.0 / watch_every)) == 0:
                try:
                    d = detect()
                except Exception:
                    continue
                if d != last:
                    last = d
                    ch.send({"t": "desk", "x": d.x, "y": d.y, "w": d.w, "h": d.h,
                             "parts": [list(p) for p in d.parts]})
                    for part in (capture, injector):
                        f = getattr(part, "set_origin", None)
                        if f:
                            f(d.x, d.y)
    finally:
        stop.set()
        try:
            capture.set_suppress(False, False)   # never leave input dead
            capture.stop()
        except Exception:
            pass
        ch.close(flush=0.5)
    return result["code"]
