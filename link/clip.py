"""Clipboard sharing: lazy, chunked, and loop-free.

Copy on one machine, paste on the other. Works under Wayland, which Input Leap
still cannot do at all (their README says so outright).

LAZY, not eager. The old code pushed the whole clipboard across on every single
hand-over. Instead we announce that something changed (`clipmeta`) and send the
data only if the other side asks for it (`clipget` -> `clipdata`). Copying a
20 MB image must not stall a screen switch.

ASKED FOR ONLY AT A PASTE. "Ubuntu or Windows or anyone shouldn't start
copying unless user [does] it" (the maintainer, 2026-12-29). Where a paste
helper can hold it (paste.py), text or an image copied over there goes on
this clipboard as a promise of that kind only - nothing is fetched - and is
asked for when a program reads it, a paste: the helper says so, the node
asks here (`_clipask`), and what comes goes to that paste (`deliver`), never
onto the clipboard, which still holds the promise. Where none can, it is
fetched at the copy, as before - pasting must still work.

LOOP-FREE. Any machine may originate a change, and setting the clipboard from a
remote update would otherwise look exactly like a fresh local copy and bounce
straight back. `origin` stops the echo, and remembering what we just wrote stops
us re-announcing it.

NEVER ON THE HOOK THREAD. get() shells out on Linux, and P1 says a capture
thread may not block for a microsecond longer than arithmetic. Everything here
runs on Node's own clipboard worker. (Windows is read through user32 directly
- clip_win.py - since PowerShell flashed a console window on every Ctrl+C.)

NO WINDOWS ON GNOME. GNOME under Wayland gives background programs no way to
the clipboard, so wl-clipboard gets there by opening a tiny window for a moment
- which the dock shows, every time. Read every 400ms, that was reported as the
Ubuntu dock's Trash icon "jumping down and up repeatedly" while linked. So on
GNOME the X11 tools come first: they reach the same clipboard through XWayland
without a window. (Elsewhere wl-clipboard uses a proper protocol and is best.)
And on Linux the clipboard is read only when the pointer has just left this
machine, not on a timer - see Node._clipboard.

TEXT AND IMAGES. A clipboard value is either text (a str) or an image,
("image/png", bytes): PNG is what both systems' clipboards speak. Text wins
when both are offered - a range of cells copied is text, even if a picture
of it comes along. An image travels base64 in the same chunks, paced so that
the pointer and the keys never queue behind it (Node._clipboard). Files are
not shared yet.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.parse

from . import protocol

# offer_paste(): no paste helper up yet - the copy waits (paste.LATER).
LATER = "later"

# Capped: this rides the input channel, and a runaway paste buffer should be
# refused rather than chunked into ten thousand frames.
MAX_BYTES = 1024 * 1024               # text
MAX_IMAGE_BYTES = 16 * 1024 * 1024    # an image, as PNG
IMAGE = "image/png"


READ = {"wl": ["wl-paste", "-n", "--type", "text"],
        "xclip": ["xclip", "-selection", "clipboard", "-o"],
        "xsel": ["xsel", "-b", "-o"]}
WRITE = {"wl": ["wl-copy", "--type", "text/plain"],
         "xclip": ["xclip", "-selection", "clipboard", "-i"],
         "xsel": ["xsel", "-b", "-i"]}
_BINARY = {"wl": "wl-paste", "xclip": "xclip", "xsel": "xsel"}
# What each tool offers, and how to read and write an image. xsel cannot.
TYPES = {"wl": ["wl-paste", "--list-types"],
         "xclip": ["xclip", "-selection", "clipboard", "-t", "TARGETS", "-o"]}
READ_IMAGE = {"wl": ["wl-paste", "--type", IMAGE],
              "xclip": ["xclip", "-selection", "clipboard", "-t", IMAGE, "-o"]}
WRITE_IMAGE = {"wl": ["wl-copy", "--type", IMAGE],
               "xclip": ["xclip", "-selection", "clipboard", "-t", IMAGE, "-i"]}
TEXT_TYPES = frozenset({"text/plain", "text/plain;charset=utf-8", "UTF8_STRING",
                        "STRING", "TEXT"})
# FILES: what a file manager copied - full paths, from GNOME Files in its own
# type (a first line saying copy or cut, then one file:// URI a line), or as
# a plain URI list from others. Files win over the text that comes with them:
# Files offers the paths as text too, and pasting text is not what copying
# a file was for.
FILES = "files"
GNOME_FILES = "x-special/gnome-copied-files"
FILE_TYPES = (GNOME_FILES, "text/uri-list")
READ_TYPE = {"wl": lambda t: ["wl-paste", "--no-newline", "--type", t],
             "xclip": lambda t: ["xclip", "-selection", "clipboard", "-t", t, "-o"]}
WRITE_FILES = {"wl": ["wl-copy", "--type", GNOME_FILES],
               "xclip": ["xclip", "-selection", "clipboard", "-t", GNOME_FILES, "-i"]}
# Listed with every promise the Linux paste helper puts on the clipboard
# (paste_tk), and by nothing else: found among the clipboard's types
# (marked), it says the promise is still what the clipboard holds.
PROMISE_MARK = "application/x-nishro-link-promise"
NO_ANSWER = "no answer"               # marked(): the clipboard's owner said nothing
MARK_S = 5.0


def parse_file_list(text: str) -> list:
    """The paths in a GNOME Files copy or a text/uri-list. Only files of
    this computer: a URI naming another host is left out, as are comments."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line in ("copy", "cut"):
            continue
        if not line.startswith("file:"):
            continue
        parsed = urllib.parse.urlparse(line)
        if parsed.netloc not in ("", "localhost"):
            continue
        path = urllib.parse.unquote(parsed.path)
        if path:
            out.append(path)
    return out


def file_uri(path) -> str:
    """A Linux path as a file:// URI, byte for byte what
    PurePosixPath.as_uri() gave. Python 3.14 deprecates that and 3.19 removes
    it (its warning was seen in the AIO's suite); written out here, the
    address is the same on every Python."""
    p = pathlib.PurePosixPath(path)
    if not p.is_absolute():
        raise ValueError(f"a relative path has no file:// address: {path!r}")
    return "file://" + urllib.parse.quote_from_bytes(os.fsencode(str(p)))


def file_list_text(paths) -> str:
    """Paths as GNOME Files puts them on the clipboard: "copy", then each as
    a file:// URI - so a paste in Files copies them, and never moves them."""
    return "copy" + "".join("\n" + file_uri(p) for p in paths)


def order(env=None) -> list:
    """The Linux clipboard tools to use, best first, for this session."""
    env = os.environ if env is None else env
    wayland = bool(env.get("WAYLAND_DISPLAY"))
    x11 = bool(env.get("DISPLAY"))
    gnome = "gnome" in env.get("XDG_CURRENT_DESKTOP", "").lower()
    x = ["xclip", "xsel"] if x11 else []
    wl = ["wl"] if wayland else []
    if wayland and gnome:
        return x + wl          # no window through XWayland; wl-clipboard flashes one
    if wayland:
        return wl + x
    return x


@functools.lru_cache(maxsize=1)
def _user_tools() -> tuple:
    return tuple(t for t in order() if shutil.which(_BINARY[t]))


def _tools() -> tuple:
    """The tools to try, and - as the system service - the session they run
    in. The service is root and outside every session; the clipboard belongs
    to whoever is logged in (session.py)."""
    from . import session
    if not session.running_as_root():
        return _user_tools()
    s = session.active()
    if s is None:
        return ()                     # the login screen: no clipboard to share
    env = dict(s["env"], XDG_CURRENT_DESKTOP="GNOME" if s["type"] == "wayland"
               else "")
    return tuple(t for t in order(env) if shutil.which(_BINARY[t]))


def _run(cmd, **kw):
    from . import session
    return session.run(cmd, **kw)


last_error = None      # why the last get() or set() failed, for the log

# What get() answers where there is an image and copying images is off: that
# there is one, so it counts as a newer copy - but never read, which is what
# an image costs.
IMAGE_LEFT = (IMAGE, b"")


def get(images: bool = True):
    """The clipboard: its text, ("image/png", bytes) for an image, or "" -
    or None when another program held it just then: look again. Without
    `images`, an image is not read: IMAGE_LEFT."""
    global last_error
    last_error = None
    try:
        if sys.platform == "win32":
            from . import clip_win
            paths = clip_win.get_files()
            if paths is None:
                return None
            if paths:
                return (FILES, paths)
            text = clip_win.get_text()
            if text is None or text:
                return text
            if not images:
                return IMAGE_LEFT if clip_win.has_image() else ""
            png = clip_win.get_image()
            return (IMAGE, png) if png else ""
        for tool in _tools():
            if tool in TYPES:
                t = _run(TYPES[tool], capture_output=True, text=True, timeout=5)
                offered = frozenset(t.stdout.split()) if t.returncode == 0 else frozenset()
                for kind in FILE_TYPES:
                    if kind in offered and tool in READ_TYPE:
                        r = _run(READ_TYPE[tool](kind), capture_output=True,
                                 text=True, timeout=5)
                        paths = parse_file_list(r.stdout) if r.returncode == 0 else []
                        if paths:
                            return (FILES, paths)
                if IMAGE in offered and not offered & TEXT_TYPES:
                    if not images:
                        return IMAGE_LEFT
                    r = _run(READ_IMAGE[tool], capture_output=True, timeout=10)
                    if r.returncode == 0 and r.stdout.startswith(b"\x89PNG"):
                        return (IMAGE, r.stdout)
            r = _run(READ[tool], capture_output=True, text=True, timeout=5)
            if r.returncode == 0:
                return r.stdout
    except Exception as e:
        last_error = repr(e)
    return ""


def set(value) -> bool:
    """Put text (a str), an image (("image/png", bytes)) or files
    ((FILES, [paths])) on the clipboard."""
    if isinstance(value, tuple) and value[0] == FILES:
        return _set_files(value[1])
    if isinstance(value, tuple):
        return _set_image(value[1])
    text = value
    try:
        if sys.platform == "win32":
            from . import clip_win
            return clip_win.set_text(text)
        for tool in _tools():
            # Not captured: wl-copy and xclip stay behind to hold the clipboard,
            # and a pipe held open by that child made run() wait out the whole
            # timeout on every paste that arrived.
            r = _run(WRITE[tool], input=text, text=True, timeout=5,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                return True
    except Exception:
        pass
    return False


def _set_files(paths) -> bool:
    global last_error
    last_error = None
    try:
        if sys.platform == "win32":
            from . import clip_win
            return clip_win.set_files(paths)
        for tool in _tools():
            if tool not in WRITE_FILES:
                continue
            r = _run(WRITE_FILES[tool], input=file_list_text(paths), text=True,
                     timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                return True
    except Exception as e:
        last_error = repr(e)
    return False


def _set_image(png: bytes) -> bool:
    global last_error
    last_error = None
    try:
        if sys.platform == "win32":
            from . import clip_win
            return clip_win.set_image(png)
        for tool in _tools():
            if tool not in WRITE_IMAGE:
                continue
            r = _run(WRITE_IMAGE[tool], input=png, timeout=10,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                return True
    except Exception as e:
        last_error = repr(e)
    return False


def to_wire(value, spool):
    """A clipboard value for a JSON message: text as itself, an image as the
    path of a file holding it - the agent's channel takes lines of 128 KB at
    most, and the service and its agent share the disk (agent.py). `spool` is
    a function giving that path: asked only when there is an image."""
    if isinstance(value, tuple) and value[0] == FILES:
        return {"fmt": FILES, "paths": [str(p) for p in value[1]]}
    if value == IMAGE_LEFT:
        return {"fmt": IMAGE, "left": True}
    if isinstance(value, tuple):
        path = pathlib.Path(spool())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value[1])
        return {"fmt": value[0], "file": str(path)}
    return value


def from_wire(value):
    """The other half of to_wire. The file goes once read: a copied image can
    be anything, and nothing needs it on disk."""
    if isinstance(value, dict) and value.get("fmt") == FILES:
        return (FILES, [str(p) for p in value.get("paths") or []])
    if isinstance(value, dict) and value.get("left"):
        return IMAGE_LEFT
    if isinstance(value, dict) and value.get("file"):
        path = pathlib.Path(value["file"])
        try:
            return (value.get("fmt") or IMAGE, path.read_bytes())
        except OSError:
            return ""
        finally:
            try:
                path.unlink()
            except OSError:
                pass
    return value


def marked():
    """Is a promise of the paste helper what this clipboard holds - its
    PROMISE_MARK among the clipboard's types? True or False; NO_ANSWER if
    whoever holds the clipboard did not answer in time; None where this
    cannot be asked.

    Seen on the AIO (2026-12-31): files copied on the laptop were promised
    there, and from then on nothing copied on the AIO reached the laptop -
    for 14 minutes, until its service was restarted. The service reads
    nothing of a clipboard that holds its own promise, until the helper says
    something else was copied there; that word never came, and nothing said
    why. Asked of the clipboard, the answer does not depend on it.

    Through X11 only (xclip), the clipboard the helper holds: GNOME's
    Wayland one is joined to it, and the helper answers the list of types
    itself - a look that asks it for no file, so nothing is fetched. Any
    doubt is None: the promise is taken to be there, as before, because
    reading it would fetch the copy, and send it back to where it came from."""
    if sys.platform == "win32":
        return None
    try:
        if "xclip" not in _tools():
            return None
        r = _run(TYPES["xclip"], capture_output=True, text=True, timeout=MARK_S)
    except subprocess.TimeoutExpired:
        return NO_ANSWER
    except Exception:
        return None
    if r.returncode != 0:
        return None                   # nothing listed: no display, or nobody holds it
    return PROMISE_MARK in r.stdout.split()


def sequence():
    """A cheap "has the clipboard changed?" counter, or None if unavailable.

    Windows gives us one for the cost of a function call, which means we can
    check several times a second and read the clipboard only when something
    actually changed.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            return int(ctypes.windll.user32.GetClipboardSequenceNumber())
        except Exception:
            return None
    return None                       # Linux: no equivalent, so poll get()


class ClipboardSync:
    """The lazy-clipboard state machine. I/O is injected, so it is testable."""

    def __init__(self, node: str, read=get, write=set, seq_fn=sequence,
                 max_bytes: int = MAX_BYTES, max_image_bytes: int = MAX_IMAGE_BYTES,
                 marked=None):
        self.node = node
        self._read = read
        # Whether the paste helper's promise is still on the clipboard,
        # asked of the clipboard itself (the module's marked) - for this
        # computer's own clipboard only: one read through another program,
        # or a test's, is never asked about the real one.
        self._marked = marked if marked is not None else (
            globals()["marked"] if read is get else (lambda: None))
        self._write = write
        self._seq_fn = seq_fn
        self.max_bytes = max_bytes
        self.max_image_bytes = max_image_bytes
        self._seq = 0
        self._native = None           # last OS clipboard sequence number
        self._last = None             # what we last knew of, either direction
        self._offer = None            # (seq, format, data) we have announced
        self._incoming = {}           # (from, seq) -> {index: chunk}
        # Files do not ride the input channel: the node carries them on a
        # files connection of their own (files.py). It offers what was
        # copied here - offer_files(seq, paths) gives the bytes, or raises -
        # and fetches what was copied there - fetch_files(the announcement).
        # Unset, files are neither offered nor fetched.
        self.offer_files = None
        self.fetch_files = None
        # files_tops(seq) -> that copy's top-level items (files.Offer.tops),
        # said with it for a computer that holds stand-ins of them; or None.
        self.files_tops = None
        # Files copied over there go on this clipboard as a promise, fetched
        # at a paste (paste.py): offer_paste(announcement) -> True if done,
        # LATER while no helper is up to hold it (the copy waits, offered
        # again each tick - nothing is fetched meanwhile), False if it cannot
        # hold that kind - then they are fetched as before. ours() -> True
        # while that promise is what the clipboard holds: not read here.
        # unsaid(marked's answer) -> True if the promise was found gone
        # with no word from the helper, and has been let go of: read on.
        self.offer_paste = None
        self.ours = None
        self.unsaid = None
        # Text and images go the same way: offer_paste(the announcement, of
        # the one kind offered) -> True if a helper holds it; then a paste
        # asks (`_clipask`), and what comes is handed to it:
        # deliver(seq, format, value, who copied it).
        self.deliver = None
        # Known by who copied it and its number: every computer numbers its
        # own copies from 1, so in a group of three two can share one.
        self._promised = {}           # (who, seq) -> format: promised here, not come yet
        self._waiting = {}            # (who, seq) -> True: asked for, its data to come
        self._promise_key = None      # the newest, while nothing newer was copied
        self._promise_came = None     # who copied it, once a paste has brought it
        # () -> are images copied here and over there brought across? Off
        # (features.py), one copied here is not even read, and one copied
        # over there is not asked for. Unset: they are.
        self.images = None
        # Files copied over there wait for the pointer: fetched when it comes
        # here (pointer_here), so a copy pasted on the computer it was made
        # on - most of them - is not carried across as well.
        self._files_waiting = None    # that copy's announcement
        # Text or an image copied over there, its promise waiting for the
        # paste helper to be up (offer_paste said LATER): (msg, fmt, who, size).
        self._later = None
        self._later_said = None       # the copy whose wait was said in the log
        self._copies = 0              # copies seen, here or over there
        self._fetched_at = None       # _copies when the waiting files were fetched
        # Said in the log: what was asked for, sent, and whether it landed -
        # never what it was. An image that did not cross left no trace at all.
        self.log = lambda line: None
        # For the sign by the pointer (signs.py): when a change made here was
        # last seen - a new copy, or the change counter moving, which is the
        # same thing copied again - and who copied what this clipboard holds,
        # while it is what Nishro Link brought from another computer.
        self.changed_at = None
        self._theirs = None
        self._moved = False
        self._asked = {}              # seq -> who copied it, for what was asked for

    def cheap(self) -> bool:
        """Is looking at the clipboard nearly free here? True where the OS keeps
        a change counter (Windows); False where a look runs a program (Linux)."""
        if not hasattr(self, "_cheap"):
            self._cheap = self._seq_fn() is not None
        return self._cheap

    def _images(self) -> bool:
        return self.images is None or bool(self.images())

    def forget_image(self) -> None:
        """Images have been switched off: the one offered last - up to 16 MB
        of it - is let go of, and no longer given."""
        if self._offer and self._offer[1] == IMAGE:
            self._offer = None

    def theirs(self):
        """Who copied what this clipboard holds, if Nishro Link brought it
        from another computer and nothing has been seen copied here since -
        else None. As up to date as the last poll()."""
        return self._theirs

    # ---- our side changed ----
    def poll(self, force: bool = False) -> list:
        """Check the local clipboard. Returns messages to send (usually none).

        Called on a worker thread a few times a second. `force` reads it even
        when the change counter says nothing changed: the pointer has just
        left - the moment a copy can next be pasted elsewhere - and a counter
        that is missing or wrong must not keep a copy back.
        """
        copies, self._moved = self._copies, False
        out = self._poll(force)
        if self._moved or self._copies != copies:
            self.changed_at = time.monotonic()      # something was copied here
            self._theirs = None
            self._promise_came = None
        return out

    def _gone_unsaid(self, force: bool) -> bool:
        """At a look that matters - the pointer leaving, a copy key; never
        at every tick - the clipboard itself is asked whether our promise is
        still there (marked). Gone, and never said: the node lets go of it
        (unsaid) and the clipboard is read, so what was copied goes over."""
        if not force or self.unsaid is None:
            return False
        on = self._marked()
        if on is None or on is True:
            return False
        return bool(self.unsaid(on))

    def promise_came(self):
        """Who copied the text or image promised on this clipboard, once a
        paste here has brought it - else None. A paste after that is one
        more of the same (Node._sign_asked)."""
        return self._promise_came

    def _poll(self, force: bool) -> list:
        if self.ours is not None and self.ours() and not self._gone_unsaid(force):
            # Our own promise of files from over there. Reading it would be
            # reading ourselves - and on Linux would start fetching them. The
            # change counter is left alone: what is copied after it, once it
            # has gone, is still new.
            return []
        native = self._seq_fn()
        if native is not None:
            if native == self._native and not force:
                return []             # provably unchanged, and we paid almost nothing
            # Moved from a count we knew: something was put on it here, even
            # if it is what was there. Not known after our own write, which
            # moves it too.
            self._moved = self._native is not None and native != self._native
            self._native = native
        value = self._read() if self._images() else self._read(images=False)
        if value is None:             # held by another program: look again
            self._native = None
            return []
        if value == IMAGE_LEFT:
            # Still the newest copy made anywhere, so files waiting to come
            # here must not take its place. Without its bytes, one image is
            # told from the next by the change counter, where there is one.
            key = (IMAGE, native)
            if key != self._last:
                self._last = key
                self._copied()
            return []
        if isinstance(value, tuple) and value[0] == FILES:
            return self._offer_files([str(p) for p in value[1] or []])
        if isinstance(value, tuple):
            fmt, data = value
            size = len(data or b"")
        else:
            fmt, data = "text", value
            size = len((data or "").encode("utf-8"))
        if not data or _key(fmt, data) == self._last:
            return []
        self._last = _key(fmt, data)
        self._copied()
        if size > (self.max_image_bytes if fmt == IMAGE else self.max_bytes):
            return []                 # too big to offer: nothing announced
        self._seq += 1
        self._offer = (self._seq, fmt, data)
        return [protocol.clipmeta(self.node, self._seq, [fmt], size)]

    def _offer_files(self, paths) -> list:
        key = _key(FILES, paths)
        if not paths or key == self._last:
            return []
        self._last = key
        self._copied()
        if self.offer_files is None:
            return []                 # nothing here to carry files
        self._seq += 1
        try:
            total = int(self.offer_files(self._seq, paths))
        except Exception as e:
            self.log(f"clipboard: the files copied here cannot be offered: {e}")
            return []
        # Said: a copy that never left was invisible in the log, on the side
        # that should have sent it.
        self.log(f"clipboard: {len(paths)} item(s) of files copied here "
                 f"({_size(total)}) - they go over with the pointer")
        self._offer = (self._seq, FILES, paths)
        tops = None
        if self.files_tops is not None:
            try:
                tops = self.files_tops(self._seq)
            except Exception:
                tops = None           # said without them: the other side fetches as before
        return [protocol.clipmeta(self.node, self._seq, [FILES], total, tops=tops)]

    def _copied(self) -> None:
        """Something newer was copied, here or over there: files still
        waiting for the pointer are no longer what a paste should give - nor,
        once it comes, what this clipboard held."""
        self._copies += 1
        self._files_waiting = None
        self._later = None
        self._theirs = None
        self._promise_key = None
        self._promise_came = None

    def pointer_here(self) -> None:
        """The pointer is on this computer: files copied over there and
        still waiting are fetched now, in the background. Cheap when nothing
        waits - it is called on every tick the pointer is here."""
        msg, self._files_waiting = self._files_waiting, None
        if msg is None:
            return
        who = msg.get("origin") or msg.get("from") or "another device"
        if self.offer_paste is not None:
            try:
                done = self.offer_paste(msg)
            except Exception as e:
                self.log(f"clipboard: the files could not be offered for pasting: {e!r}")
                done = False
            if done == LATER:
                self._files_waiting = msg     # the helper is on its way: next tick
                self._wait_said(msg, f"the files {who} copied wait for the paste helper")
                return
            if done:
                return                # on the clipboard as a promise: a paste fetches them
        if self.fetch_files is None:
            return
        self._fetched_at = self._copies
        self.log(f"clipboard: fetching the files {who} copied ({_size(msg.get('bytes', 0))})")
        try:
            self.fetch_files(msg)
        except Exception as e:
            self.log(f"clipboard: the files from {who} could not be fetched: {e}")

    def files_arrived(self, tops, who="another device") -> bool:
        """Files copied on another computer are here: onto this computer's
        clipboard, so a paste in any folder copies them there. Known first,
        so our own poll does not take them for a new copy and send them
        straight back. Unless something was copied while they were on their
        way: then that is what a paste should give, and they stay in the
        folder."""
        paths = [str(t) for t in tops]
        if not paths:
            return False
        fetched_at, self._fetched_at = self._fetched_at, None
        if fetched_at is not None and fetched_at != self._copies:
            self.log(f"clipboard: the files from {who} are in the folder; the "
                     f"clipboard keeps what was copied after them")
            return False
        self._last = _key(FILES, paths)
        self._native = None
        ok = self._write((FILES, paths))
        self._theirs = who if ok is not False else None
        self.log(f"clipboard: {len(paths)} item(s) of files from {who} "
                 + ("are on this computer's clipboard" if ok is not False else
                    "could NOT be put on this computer's clipboard"))
        return ok is not False

    # ---- the other side's ----
    def on_message(self, msg: dict) -> list:
        t = msg.get("t")
        if t == "clipmeta":
            return self._on_meta(msg)
        if t == "clipget":
            return self._on_get(msg)
        if t == "clipdata":
            return self._on_data(msg)
        if t == "_clipask":
            return self._ask(msg)
        return []

    def _on_meta(self, msg) -> list:
        if msg.get("origin") == self.node:
            return []                 # our own announcement, come back to us
        self._copied()
        formats = msg.get("formats") or ["text"]
        if FILES in formats:
            if self.fetch_files is not None:
                who = msg.get("origin") or msg.get("from") or "another device"
                self.log(f"clipboard: {who} copied files ({_size(msg.get('bytes', 0))})"
                         f" - they come over with the pointer")
                self._files_waiting = msg
            return []                 # they come on a files connection, not here
        fmt = "text" if "text" in formats else IMAGE if IMAGE in formats else None
        if fmt is None:
            return []                 # nothing we can take
        who, size = msg.get("origin") or msg.get("from") or "another device", msg.get("bytes", 0)
        if fmt == IMAGE and not self._images():
            self.log(f"clipboard: {who} copied an image - copying images is off here")
            return []
        if size > (self.max_image_bytes if fmt == IMAGE else self.max_bytes):
            self.log(f"clipboard: {who} copied {_what(fmt)} of {_size(size)} - "
                     f"too big to bring across")
            return []                 # too big to be worth the input channel
        if self._promise(msg, fmt, who, size):
            return []
        self.log(f"clipboard: {who} copied {_what(fmt)} ({_size(size)}) - asking for it")
        self._asked = {msg["seq"]: who}   # only the newest is wanted
        return [protocol.clipget(msg["seq"], fmt)]

    # A paste under way may still be waiting for an older copy's data.
    PROMISES_KEPT = 4

    def _promise(self, msg, fmt, who, size) -> bool:
        """Onto this clipboard as a promise of `fmt` only - True - where a
        paste helper can hold one; else False, and it is fetched now. True
        too while the helper is on its way: the promise waits (waiting)."""
        if self.offer_paste is None or self.deliver is None:
            return False
        try:
            ok = self.offer_paste(dict(msg, formats=[fmt]))
        except Exception as e:
            self.log(f"clipboard: {_what(fmt)} {who} copied could not be offered "
                     f"for pasting ({e!r}) - asking for it now")
            return False
        if ok == LATER:
            self._later = (msg, fmt, who, size)
            self._wait_said(msg, f"{_what(fmt)} {who} copied waits for the paste helper")
            return True
        if not ok:
            return False
        seq = msg["seq"]
        key = (who, seq)
        self._promised.pop(key, None)
        self._promised[key] = fmt     # the newest last
        for old in list(self._promised)[:-self.PROMISES_KEPT]:
            self._promised.pop(old, None)
        self._promise_key = key
        # What this clipboard holds now: that promise - so whatever is read
        # here next, once something has taken its place, is a new copy.
        self._last = ("promised", who, seq)
        self.log(f"clipboard: {who} copied {_what(fmt)} ({_size(size)}) - "
                 f"ready to paste here, brought at the paste")
        return True

    def waiting(self) -> list:
        """Each tick: text or an image whose promise waits for the paste
        helper is offered again - cheap, nothing to do when none waits. Once
        the helper is up and cannot hold that kind (Linux: files only), it is
        asked for now, as before; the request names who copied it, since a
        tick has no message to answer (Node._clip_loop)."""
        if self._later is None:
            return []
        msg, fmt, who, size = self._later
        self._later = None
        if self._promise(msg, fmt, who, size):
            return []
        self.log(f"clipboard: {who} copied {_what(fmt)} ({_size(size)}) - asking for it")
        self._asked = {msg["seq"]: who}
        get = protocol.clipget(msg["seq"], fmt)
        get["to"] = msg.get("origin") or msg.get("from")
        return [get] if get["to"] else []

    def _wait_said(self, msg, line) -> None:
        """Said once a copy, not each tick it waits."""
        key = (msg.get("origin") or msg.get("from"), msg.get("seq"))
        if self._later_said != key:
            self._later_said = key
            self.log(f"clipboard: {line}")

    def _ask(self, msg) -> list:
        """A paste here wants a copy promised from over there (Node.clip_ask)."""
        seq = msg.get("seq")
        who = msg.get("origin") or msg.get("from") or "another device"
        fmt = self._promised.get((who, seq))
        if fmt is None:
            return []                 # not ours, or long gone: the paste is told (paste.py)
        self._waiting = {k: True for k in self._waiting if k in self._promised}
        self._waiting[(who, seq)] = True
        self.log(f"clipboard: a paste here asks {who} for {_what(fmt)}")
        return [protocol.clipget(seq, fmt)]

    def _on_get(self, msg) -> list:
        if not self._offer or self._offer[0] != msg.get("seq"):
            return []                 # they want something we no longer hold
        seq, fmt, data = self._offer
        if msg.get("format", "text") != fmt:
            return []                 # an older 1.x asks for text, whatever is offered
        body = data if fmt == "text" else base64.b64encode(data).decode("ascii")
        parts = [body[i:i + protocol.CLIP_CHUNK]
                 for i in range(0, len(body), protocol.CLIP_CHUNK)] or [""]
        self.log(f"clipboard: sending {_what(fmt)} ({_size(_bytes(fmt, data))}) "
                 f"to {msg.get('from') or 'another device'}")
        return [protocol.clipdata(seq, fmt, i, len(parts), part)
                for i, part in enumerate(parts)]

    def _on_data(self, msg) -> list:
        seq, i, n = msg["seq"], msg["i"], msg["n"]
        # Two computers' answers can share a number: each says who sent it.
        frm = msg.get("from")
        buf = self._incoming.setdefault((frm, seq), {})
        buf[i] = msg.get("v", "")
        if len(buf) < n:
            return []
        body = "".join(buf[k] for k in sorted(buf))
        self._incoming.pop((frm, seq), None)
        fmt = msg.get("format") or "text"
        if fmt == IMAGE:
            try:
                value = (IMAGE, base64.b64decode(body))
            except ValueError:
                return []
            key = _key(IMAGE, value[1])
        elif fmt == "text":
            value = key = body
        else:
            return []
        # By its sender: another computer's copy of the same number, come the
        # old way, is not this paste's. By its number alone only when it does
        # not say who sent it, and only one waits.
        mine = [k for k in self._waiting if k[1] == seq]
        promise = next((k for k in mine if k[0] == frm), None)
        if promise is None and frm is None and len(mine) == 1:
            promise = mine[0]
        self._waiting.pop(promise, None)
        if promise is not None and promise in self._promised:
            # For a paste: to it, never onto the clipboard - which holds the
            # promise still, or something copied since.
            self._promised.pop(promise)
            who = promise[0]
            if promise == self._promise_key:
                self._theirs = self._promise_came = who
            self.log(f"clipboard: {_what(fmt)} from {who} "
                     f"({_size(_bytes(fmt, value[1] if fmt == IMAGE else value))}) "
                     f"- given to the paste")
            self.deliver(seq, fmt, value, who)
            return []
        # Remember it BEFORE writing: the write is what our own poll() would
        # otherwise see as a brand new local copy and announce straight back.
        self._last = key
        self._native = None           # force one real read to resync the counter
        ok = self._write(value)
        # Who copied it, as its announcement said - what it came through may
        # be the hub, passing it on.
        who = self._asked.pop(seq, None) or msg.get("from") or "another device"
        self._theirs = who if ok is not False else None
        self.log(f"clipboard: {_what(fmt)} from {msg.get('from') or 'another device'} "
                 f"({_size(_bytes(fmt, value[1] if fmt == IMAGE else value))}) "
                 + ("is on this computer's clipboard" if ok is not False else
                    "could NOT be put on this computer's clipboard"))
        return []


def _what(fmt) -> str:
    return "an image" if fmt == IMAGE else "files" if fmt == FILES else "text"


def _bytes(fmt, data) -> int:
    return len(data) if fmt == IMAGE else len((data or "").encode("utf-8"))


def _size(n: int) -> str:
    n = int(n or 0)
    if n < 1024:
        return f"{n} bytes"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n / 1024 / 1024:.1f} MB"


def _key(fmt, data):
    """What a clipboard value is known by, to tell a new copy from one we have
    already seen: text by itself, an image by its digest."""
    if fmt == FILES:
        return (FILES, tuple(str(p) for p in data))
    return data if fmt == "text" else (fmt, hashlib.sha256(data).hexdigest())
