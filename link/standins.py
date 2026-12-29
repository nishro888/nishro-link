"""Files copied on another computer, held on Linux as stand-ins until a paste
opens them (paste.py; Linux only, in the service, which is root).

GNOME's Files reads the clipboard at every change, and for every folder it
shows, asking for the same list of files a paste asks for - so a promise of
files there was fetched the moment the pointer came, pasted or not. Asked
for (2026-12-29): "Ubuntu or Windows or anyone shouldn't start copying
unless user [does] it"; of the ways offered, the maintainer took this one.

The list Files reads names stand-ins: in the staging folder, each top-level
item of the copy as a file of its size with nothing in it (sparse), or an
empty folder - made from what the copy said of them (files.Offer.tops), with
nothing fetched. The service watches them with fanotify. Another program
opening one - Files, pasting - is held there; the copy is fetched, beside
them, and as each item comes whole it is put into its stand-in - a file's
bytes into the stand-in itself, a folder's contents moved into it - and the
open let go. Not renamed over it: the open held is already on the stand-in,
and would read the empty one. Each stand-in is kept open from when it is
made, and its content goes in through that: into the very file made, never
one put under its name since - a check by inode number cannot tell, as a
file made where one was just removed can be given the same number (seen on
CI's Linux).

A folder's stand-in gets its tree as soon as the copy's list has come, at its
first open (grow): each folder in it made, each file a stand-in of its own,
of its size and watched - and the folder's open goes on. Files sees what is
in it, copies it file by file, and each file's open is held only until that
file has come (ready_file) - and asked for first (on_want): its progress
moves file by file, not once at the end of the folder (asked for by the
maintainer, 2026-12-29: the receiving computer's own file manager shows a
paste's progress). A tree of more than TREE_MAX files - each stand-in is
kept open - is held whole, as before.

Files is never left waiting for nothing: an item that cannot come - gone over
there, the fetch failed, or nothing came for IDLE_S - has its opens refused
(EPERM; Files says it could not copy it). If the service stops, the kernel
lets go of whatever was held. Where fanotify cannot be had - not root, no
CAP_SYS_ADMIN, a kernel without permission events - there are no stand-ins,
and the copy is fetched at the first look, as before.

The thread reading the kernel's events never opens a file and never waits on
a fetch: a stand-in opened by this process itself (putting the content in, or
the staging folder being cleared) is let through at once. Were that thread to
stop, every open of a stand-in would wait for it - so whatever goes wrong
there closes the fanotify descriptor, which lets everything through.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import select
import shutil
import struct
import threading
import time
from pathlib import Path

from . import files

IDLE_S = 60.0                   # a held open is refused after this long with nothing coming
TREE_MAX = 4096                 # files in one folder's tree made as stand-ins (grow)
WATCH_S = 1.0                   # how often that is looked at, while an open is held
READ_S = 30.0                   # the reader's wait for the kernel, between looks at stopping

# <sys/fanotify.h>
FAN_CLOEXEC, FAN_NONBLOCK, FAN_CLASS_CONTENT = 0x01, 0x02, 0x04
FAN_MARK_ADD, FAN_MARK_REMOVE, FAN_MARK_DONT_FOLLOW = 0x01, 0x02, 0x04
FAN_OPEN_PERM = 0x00010000
FAN_ONDIR = 0x40000000
FAN_ALLOW, FAN_DENY = 0x01, 0x02
FAN_Q_OVERFLOW = 0x00004000
AT_FDCWD = -100
METADATA_VERSION = 3
# struct fanotify_event_metadata: event_len, vers, reserved, metadata_len,
# mask, fd, pid - 24 bytes; struct fanotify_response: fd, response.
_META = struct.Struct("=IBBHQii")
_ANSWER = struct.Struct("=iI")
# Never through a link: the staging folder is the person's, and the service
# is root - a stand-in swapped for a link must not lead it anywhere else.
_NOFOLLOW = (getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
             | getattr(os, "O_BINARY", 0))     # Windows, in tests: no line endings changed


class Fanotify:
    """The kernel's side: a mark on each stand-in, and its opens to answer."""

    def __init__(self):
        libc = ctypes.CDLL(None, use_errno=True)
        self._init = libc.fanotify_init
        self._init.argtypes = [ctypes.c_uint, ctypes.c_uint]
        self._init.restype = ctypes.c_int
        self._mark = libc.fanotify_mark
        self._mark.argtypes = [ctypes.c_int, ctypes.c_uint, ctypes.c_uint64,
                               ctypes.c_int, ctypes.c_char_p]
        self._mark.restype = ctypes.c_int
        flags = os.O_RDONLY | getattr(os, "O_LARGEFILE", 0) | os.O_CLOEXEC
        fd = self._init(FAN_CLASS_CONTENT | FAN_CLOEXEC | FAN_NONBLOCK, flags)
        if fd < 0:
            e = ctypes.get_errno()
            raise OSError(e, f"fanotify: {os.strerror(e)}")
        self.fd = fd

    def mark(self, handle: int, folder: bool) -> None:
        """Watch the stand-in open as `handle` - that very one, by its
        descriptor: a path could have been swapped for a link since."""
        mask = FAN_OPEN_PERM | (FAN_ONDIR if folder else 0)
        if self._mark(self.fd, FAN_MARK_ADD, mask, int(handle), None) < 0:
            e = ctypes.get_errno()
            raise OSError(e, f"fanotify could not watch a stand-in: {os.strerror(e)}")

    def unmark(self, path: str, folder: bool) -> None:
        mask = FAN_OPEN_PERM | (FAN_ONDIR if folder else 0)
        self._mark(self.fd, FAN_MARK_REMOVE | FAN_MARK_DONT_FOLLOW, mask, AT_FDCWD,
                   os.fsencode(str(path)))

    def events(self, timeout: float) -> list:
        """[(fd, pid)] - the opens waiting for an answer, each with a
        descriptor of what was opened - or [] after `timeout` seconds."""
        poll = select.poll()
        poll.register(self.fd, select.POLLIN)
        if not poll.poll(int(timeout * 1000)):
            return []
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return []
        out, at = [], 0
        while at + _META.size <= len(data):
            length, vers, _, _, mask, fd, pid = _META.unpack_from(data, at)
            if vers != METADATA_VERSION or length < _META.size:
                raise OSError(f"fanotify: an event of version {vers}")
            if fd >= 0 and mask & FAN_OPEN_PERM:
                out.append((fd, pid))
            elif fd >= 0:
                os.close(fd)
            at += length
        return out

    @staticmethod
    def inode(fd: int) -> tuple:
        """What an event's descriptor is of: (st_dev, st_ino)."""
        st = os.fstat(fd)
        return st.st_dev, st.st_ino

    def answer(self, fd: int, allow: bool) -> None:
        try:
            os.write(self.fd, _ANSWER.pack(fd, FAN_ALLOW if allow else FAN_DENY))
        finally:
            os.close(fd)

    def close(self) -> None:
        """Every open still held is let through, every mark goes. Once: the
        number may be another file's by a second time."""
        fd, self.fd = self.fd, -1
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)


def available(log=print):
    """A Fanotify, or None - said once why - where none can be had."""
    try:
        return Fanotify()
    except (OSError, AttributeError) as e:
        log(f"clipboard: files from another computer come at the first look here, "
            f"not at the paste: no stand-ins without fanotify ({e})")
        return None


def _room_for(most: int, log=print) -> int:
    """How many files of a tree can be held as stand-ins, each kept open:
    `most`, if the process may open that many beside what else it does -
    its soft limit raised to its hard one for it, where it is lower."""
    try:
        import resource
    except ImportError:                     # Windows, in tests
        return most
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = most + 1024
    if soft != resource.RLIM_INFINITY and soft < want:
        to = want if hard == resource.RLIM_INFINITY else min(want, hard)
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (to, hard))
            soft = to
        except (ValueError, OSError) as e:
            log(f"clipboard: could not open more files at once ({e})")
    if soft == resource.RLIM_INFINITY:
        return most
    return max(0, min(most, soft - 1024))


def _open_folder(path):
    """A descriptor of the folder, to watch it by; None where a folder
    cannot be opened (Windows, in tests: watched by its path there)."""
    if not hasattr(os, "O_DIRECTORY"):
        return None
    return os.open(path, os.O_RDONLY | os.O_DIRECTORY | _NOFOLLOW)


class _Top:
    """One stand-in: a top-level item of a copy, or a file in a folder's
    tree (inside)."""

    def __init__(self, key, name, path, folder, inode, fd):
        self.key, self.name, self.path, self.folder = key, name, Path(path), folder
        self.inode = inode              # (st_dev, st_ino), from the stand-in as made
        # It, open since it was made, until its content is in or it is let
        # go (None: a folder where none can be opened - Windows, in tests).
        self.fd = fd
        self.held = []                  # descriptors of opens waiting for it
        self.done = False               # its content is in: opens go through
        self.failed = None              # why it will not come: opens are refused
        self.index = None               # a file: its place in the copy's list, once listed
        self.inside = False             # a file in a folder's tree, not a top-level item
        self.grown = False              # a folder: its tree is in it (grow)


class _Held:
    """A copy's stand-ins, and whether a paste has asked for it."""

    def __init__(self, key, tops, on_open, on_want=None):
        self.key, self.tops, self.on_open, self.on_want = key, tops, on_open, on_want
        self.files = {}                 # list index -> its file's stand-in, once listed
        self.started = False
        self.moved = time.monotonic()   # when something last came for it

    def every(self) -> list:
        """Every stand-in of the copy: its top-level items, and the files in
        their trees."""
        return list(self.tops) + [t for t in self.files.values() if t.inside]


class StandIns:
    """The stand-ins of every copy promised here, and the thread that answers
    their opens. `fan` is a Fanotify (a test's own stand-in for it, in tests)."""

    def __init__(self, fan, log=print, idle_s: float = None):
        self.fan, self.log = fan, log
        self.idle_s = IDLE_S if idle_s is None else idle_s
        self.tree_max = _room_for(TREE_MAX, log)
        self.me = os.getpid()
        self._lock = threading.Lock()
        self._copies = {}               # key -> _Held
        self._inodes = {}               # (st_dev, st_ino) -> _Top
        self._closed = False
        self._held = threading.Event()  # an open is held: the watch looks
        threading.Thread(target=self._read, daemon=True, name="standins").start()
        threading.Thread(target=self._watch, daemon=True, name="standins-watch").start()

    # ------------------------------------------------------------ the broker's
    def make(self, key, dest, tops, writing_as=None, on_open=None, on_want=None):
        """Stand-ins of a copy's top-level items (files.Offer.tops) in `dest`,
        made as the person: their paths, in order - or None, and the copy is
        fetched as before. `on_open()` is called once, on a thread of its
        own, when another program first opens one: the paste. And
        `on_want(index)` when an open is held on a file whose place in the
        copy's list is known (number, grow): the paste waits on it. It must
        never wait."""
        if self._closed or not tops:
            return None
        try:
            names = files.top_names(tops)
        except files.FilesError as e:
            self.log(f"clipboard: no stand-ins for these files ({e})")
            return None
        if len(set(names)) != len(names):
            return None
        writing_as = writing_as or contextlib.nullcontext
        made = []
        try:
            with writing_as():
                Path(dest).mkdir(parents=True, exist_ok=True)
                for top, name in zip(tops, names):
                    path, folder = Path(dest) / name, bool(top.get("d"))
                    made.append(self._stand_in(key, name, path, folder, top.get("s")))
        except OSError as e:
            self.log(f"clipboard: no stand-ins for these files ({e})")
            for top in made:
                self.fan.unmark(str(top.path), top.folder)
                self._shut(top)
            return None
        held = _Held(key, made, on_open, on_want)
        with self._lock:
            self._copies[key] = held
            for top in made:
                self._inodes[top.inode] = top
        return [str(top.path) for top in made]

    def _stand_in(self, key, name, path, folder, size) -> _Top:
        """One stand-in, new - never one already there - and watched: a file
        of `size` with nothing in it (sparse: no room taken), or a folder."""
        if folder:
            os.mkdir(path)
            fd = _open_folder(path)
        else:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o644)
        try:
            if not folder:
                os.ftruncate(fd, max(int(size or 0), 0))
            st = os.fstat(fd) if fd is not None else os.lstat(path)
            self.fan.mark(fd if fd is not None else str(path), folder)
        except BaseException:
            if fd is not None:
                os.close(fd)
            raise
        return _Top(key, name, path, folder, (st.st_dev, st.st_ino), fd)

    def number(self, key, name: str, index: int) -> None:
        """The top-level file `name` is file `index` of the copy's list: an
        open held on it from now on - and one held already - asks for it
        first."""
        top = self._top(key, name)
        if top is None or top.folder:
            return
        with self._lock:
            held = self._copies.get(key)
            if held is None:
                return
            top.index = index
            held.files[index] = top
            waiting = bool(top.held) and not top.done and not top.failed
        if waiting:
            self._want(held, index)

    def grow(self, key, name: str, entries) -> bool:
        """The copy's list has come: the folder stand-in `name` gets its tree.
        `entries` are what is in it, in the list's order - (path inside it,
        is a folder, bytes, its index in the list) - a folder before what is
        in it. Each folder is made, each file a stand-in of its own, watched
        - and the opens held on the folder go on: Files sees what is in it,
        and each file's open is held until that file has come (ready_file).
        Made as the person (the caller's writing_as). False, and nothing
        left of it, if it cannot be: then it is held whole until all of it
        has come, as before."""
        top = self._top(key, name)
        if top is None or not top.folder or top.grown:
            return False
        entries = list(entries)
        n = sum(1 for _, is_dir, _, _ in entries if not is_dir)
        if n > self.tree_max:
            self.log(f"clipboard: {n} files in one folder - Files shows its progress "
                     f"once all of it has come")
            return False
        made, dirs = [], []
        try:
            for rel, is_dir, size, index in entries:
                path = top.path / files.safe_rel(rel)
                if is_dir:
                    os.mkdir(path)
                    dirs.append(path)
                else:
                    t = self._stand_in(key, path.name, path, False, size)
                    t.index, t.inside = index, True
                    made.append(t)
        except (OSError, files.FilesError) as e:
            self.log(f"clipboard: the folder's files could not be shown before they "
                     f"come ({e})")
            self._unmake(made, dirs)
            return False
        with self._lock:
            held = self._copies.get(key)
            live = held is not None and not top.done and not top.failed
            if live:
                for t in made:
                    self._inodes[t.inode] = t
                    held.files[t.index] = t
                top.grown = True
        if not live:
            self._unmake(made, dirs)
            return False
        self._settle(top, done=True)            # its opens go on: the tree is in it
        return True

    def ready_file(self, key, index: int, real) -> bool:
        """A file of a folder's tree has come whole, at `real` (beside the
        stand-ins): into its stand-in, and its opens let go. False if it has
        none."""
        with self._lock:
            held = self._copies.get(key)
            t = held.files.get(index) if held is not None else None
            if t is None or not t.inside or t.done or t.failed:
                return False
            fd, t.fd = t.fd, None
        try:
            self._fill(fd, real, t.path)
        except OSError as e:
            self.fail_file(key, index, f"it could not be put in place ({e})")
            return False
        finally:
            if fd is not None:
                os.close(fd)
        self._settle(t, done=True)
        return True

    def fail_file(self, key, index: int, why: str) -> None:
        """A file of a folder's tree will not come: its opens are refused."""
        with self._lock:
            held = self._copies.get(key)
            t = held.files.get(index) if held is not None else None
            if t is None or not t.inside or t.done or t.failed:
                return
            t.failed = why
        self._settle(t, done=False)

    def has(self, key) -> bool:
        with self._lock:
            return key in self._copies

    def waiting(self, key) -> bool:
        """Whether an open of one of the copy's stand-ins is held: something
        - Files, pasting - waits for it now."""
        with self._lock:
            held = self._copies.get(key)
            return held is not None and any(t.held for t in held.every())

    def moved(self, key) -> None:
        """Something came for the copy: its held opens wait on."""
        with self._lock:
            held = self._copies.get(key)
            if held is not None:
                held.moved = time.monotonic()

    def ready(self, key, name: str, real) -> bool:
        """A top-level item of the copy has come whole, at `real` (beside the
        stand-ins): into its stand-in, and its opens let go. False if it has
        no stand-in (the copy changed since)."""
        top = self._top(key, name)
        if top is None:
            return False
        if top.grown:
            # Its files went into their own stand-ins as each came
            # (ready_file): what is left of it here are folders, empty.
            shutil.rmtree(real, ignore_errors=True)
            return True
        with self._lock:
            if top.done or top.failed:
                return False
            # Taken: closed here, by nobody else meanwhile - its number
            # could be another file's by then.
            fd, top.fd = top.fd, None
        real = Path(real)
        try:
            if top.folder:
                for child in sorted(real.iterdir()):
                    if fd is not None and os.rename in os.supports_dir_fd:
                        os.rename(child, child.name, dst_dir_fd=fd)   # into the one made
                    else:
                        os.rename(child, top.path / child.name)
                real.rmdir()
            else:
                self._fill(fd, real, top.path)
        except OSError as e:
            self.fail(key, name, f"it could not be put in place ({e})")
            return False
        finally:
            if fd is not None:
                os.close(fd)
        self._settle(top, done=True)
        return True

    @staticmethod
    def _fill(fd, real, path) -> None:
        """A file's own bytes, from `real`, into its stand-in's own inode -
        open as `fd`: an open held on it reads them. `real` goes."""
        if fd is None:
            raise OSError("the stand-in is not open")
        os.lseek(fd, 0, os.SEEK_SET)
        os.ftruncate(fd, 0)
        with open(real, "rb") as src:
            while True:
                piece = src.read(1024 * 1024)
                if not piece:
                    break
                view = memoryview(piece)
                while view:
                    view = view[os.write(fd, view):]
        st = os.stat(real)
        times = (st.st_atime_ns, st.st_mtime_ns)
        if os.utime in os.supports_fd:
            os.utime(fd, ns=times)
        else:
            os.utime(path, ns=times)
        Path(real).unlink()

    def _unmake(self, made, dirs) -> None:
        """A tree that could not be made whole: what of it was, goes."""
        for t in made:
            self.fan.unmark(str(t.path), False)
            self._shut(t)
            with contextlib.suppress(OSError):
                os.unlink(t.path)
        for d in reversed(dirs):
            with contextlib.suppress(OSError):
                os.rmdir(d)

    def _want(self, held, index) -> None:
        if held.on_want is None:
            return
        try:
            held.on_want(index)
        except Exception as e:
            self.log(f"clipboard: a file waited on could not be asked for first ({e!r})")

    def fail(self, key, name, why: str) -> None:
        """One item of the copy - or, `name` None, every one not in yet, and
        every file of a tree - will not come: their opens are refused, now
        and from now on."""
        with self._lock:
            held = self._copies.get(key)
            tops = [] if held is None else [
                t for t in (held.every() if name is None else held.tops)
                if (name is None or t.name == name) and not t.done and not t.failed]
            for top in tops:
                top.failed = why
        for top in tops:
            self._settle(top, done=False)

    def drop(self, key) -> None:
        """The copy is gone: its stand-ins are no longer watched (whatever
        still waits is refused), before its folder is cleared."""
        self.fail(key, None, "the copy is gone")
        with self._lock:
            held = self._copies.pop(key, None)
            if held is not None:
                for inode in [i for i, t in self._inodes.items() if t.key == key]:
                    del self._inodes[inode]
        for top in [] if held is None else held.every():
            self.fan.unmark(str(top.path), top.folder)
            self._shut(top)

    def close(self) -> None:
        """Stopping: every open held is let through."""
        self._let_go()

    def _let_go(self) -> None:
        """Closing the descriptor lets the kernel pass whatever is held, but
        each held open's own descriptor is this process's to close: allowed
        first, which closes it."""
        with self._lock:
            self._closed = True
            tops = list(self._inodes.values())
            waiting = [fd for top in tops for fd in top.held]
            for top in tops:
                top.held = []
        self._held.set()                        # the watch, to see it is over
        for fd in waiting:
            self._answer(fd, True)
        self.fan.close()
        for top in tops:
            self._shut(top)

    # ------------------------------------------------------------- its own
    def _top(self, key, name):
        with self._lock:
            held = self._copies.get(key)
            return next((t for t in held.tops if t.name == name), None) if held else None

    def _shut(self, top: _Top) -> None:
        """Its descriptor closed, if still open (not taken by `ready`)."""
        with self._lock:
            fd, top.fd = top.fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)

    def _settle(self, top: _Top, done: bool) -> None:
        self._shut(top)
        with self._lock:
            waiting, top.held = top.held, []
            top.done = top.done or done
        if done:
            self.fan.unmark(str(top.path), top.folder)
        for fd in waiting:
            self._answer(fd, done)

    def _answer(self, fd, allow: bool) -> None:
        try:
            self.fan.answer(fd, allow)
        except OSError as e:
            self.log(f"clipboard: an open of a stand-in could not be answered ({e})")

    def _read(self) -> None:
        try:
            while not self._closed:
                for fd, pid in self.fan.events(READ_S):
                    self._opened(fd, pid)
        except Exception as e:                  # never left holding: let all through
            if not self._closed:
                self.log(f"clipboard: stand-ins stopped ({e!r}) - what was held is let go")
                self._let_go()

    def _opened(self, fd, pid) -> None:
        try:
            inode = self.fan.inode(fd)
        except OSError:
            self._answer(fd, True)
            return
        start = want = held = None
        with self._lock:
            top = self._inodes.get(inode)
            if top is None or top.done or pid == self.me:
                verdict = True                  # not ours, come already, or ours
            elif top.failed:
                verdict = False
            else:
                verdict = None
                top.held.append(fd)
                self._held.set()
                held = self._copies.get(top.key)
                if held is not None and not held.started:
                    held.started, held.moved = True, time.monotonic()
                    start = held.on_open
                elif held is not None and top.index is not None:
                    want = top.index            # the paste waits on it: first
        if verdict is not None:
            self._answer(fd, verdict)
        if want is not None:
            self._want(held, want)              # never waits: a message queued
        if start is not None:
            threading.Thread(target=self._start, args=(start,), daemon=True,
                             name="standins-paste").start()

    def _start(self, on_open) -> None:
        try:
            on_open()
        except Exception as e:
            self.log(f"clipboard: the paste could not start ({e!r})")

    def _watch(self) -> None:
        """Only while an open is held: one waiting with nothing coming for
        idle_s is refused. Otherwise asleep."""
        while not self._closed:
            self._held.wait()
            time.sleep(WATCH_S)
            now = time.monotonic()
            with self._lock:
                stuck = [h.key for h in self._copies.values()
                         if any(t.held for t in h.every()) and now - h.moved > self.idle_s]
                if not any(t.held for h in self._copies.values() for t in h.every()):
                    self._held.clear()
            for key in stuck:
                self.log(f"clipboard: nothing came for {self.idle_s:.0f} s - the paste "
                         f"waiting for it is refused")
                self.fail(key, None, "nothing came")
                self.moved(key)
