"""Files over the clipboard: what was copied, sent in pieces, saved safely.

Asked for: copy files, folders, or several at once on one computer (Ctrl+C) and
paste them on the other (Ctrl+V). This module is the part that needs no second
computer: it lists what was copied, cuts it into pieces, and on the other side
writes them under one folder - "Nishro Link Files" on the Desktop - checking
each file before it is given its name. The connection that carries the pieces,
and the clipboards that hold the lists, are elsewhere.

SAFE BY CONSTRUCTION on the receiving side: every name that arrives is cleaned
before it touches the disk - no absolute paths, no "..", no names Windows
cannot hold - so nothing can be written outside the folder, whatever the other
side sends. A file is written under a temporary name and only renamed once its
SHA-256 matches; a half-sent file never looks like a whole one. Nothing that
arrives is opened or run. Symbolic links and special files are not sent.

READ AT THE PASTE: Ctrl+C only lists what was copied; the paste may come
hours later. As in Explorer and Files, the paste gets the files as they are
then - listed again when it starts - and one that has gone, or that another
program holds, by the time its turn comes is left out and named, while the
rest arrive (the maintainer's choice, 2026-11-03, after a folder whose one
deleted file failed the whole copy). Whatever stops a copy is said to the
other side, never left to look like a dropped connection.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import select
import shutil
import sys
import time
from pathlib import Path

FOLDER = "Nishro Link Files"
LEFT_SHOWN = 20                      # names of what was left out, carried and shown        # under the Desktop, on every computer
MAX_TOTAL = 2 * 1024 ** 3           # bytes in one copy
MAX_ENTRIES = 20000                 # files and folders in one copy
CHUNK = 48 * 1024                   # one piece; sealed and base64'd twice it stays
                                    # well under protocol.MAX_LINE
PART = ".nishro-part"               # a file being received
SPARE = 64 * 1024 * 1024            # disk space kept free beyond the copy itself

NAME_MAX = 255                      # one name: UTF-16 units on Windows, bytes on Linux

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_LONE = re.compile("[\ud800-\udfff]")   # half of a UTF-16 pair, alone: no system writes it
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} \
    | {f"LPT{i}" for i in range(1, 10)}
_UTF16 = sys.platform == "win32"    # how this file system counts a name's length


class FilesError(Exception):
    """Something the person is told about: too big, no room, a bad piece."""


# ------------------------------------------------------------------ names
def safe_name(name: str) -> str:
    """One path component, made safe on both systems.

    Characters Windows cannot hold become "_", and so does half of a UTF-16
    pair standing alone; trailing dots and spaces go (Windows drops them
    silently, so two names would collide), reserved device names (CON, NUL,
    COM1...) get a "_", and it is cut, keeping its extension, to what one
    name may be here: 255 UTF-16 units on Windows, 255 BYTES on Linux - where
    a Bangla letter takes three, so a name Windows holds whole may not fit."""
    name = _LONE.sub("_", _BAD.sub("_", name or "")).rstrip(". ")
    if not name or name in (".", ".."):
        name = "_"
    stem = name.split(".", 1)[0].upper()
    if stem in _RESERVED:
        name = name.replace(name.split(".", 1)[0], name.split(".", 1)[0] + "_", 1)
    if not _fits(name):
        root, ext = os.path.splitext(name)
        if not _fits("_" + ext):
            root, ext = name, ""          # an "extension" too long to keep
        while root and not _fits(root + ext):
            root = root[:-1]
        name = (root + ext).rstrip(". ") or "_"
    return name


def _fits(name: str) -> bool:
    if _UTF16:
        return len(name.encode("utf-16-le")) <= 2 * NAME_MAX
    return len(name.encode("utf-8")) <= NAME_MAX


def safe_rel(rel: str) -> str:
    """A relative path from the other side, as "a/b/c", made safe: each part
    cleaned, and nothing that could climb out - "..", absolute, or a drive.
    Only a drive standing alone ("C:", "C:/...") is refused: a Linux name
    may begin with a letter and a colon ("a:b.txt"), and refusing it failed
    the whole copy. In a name, ":" is cleaned as everywhere (safe_name), so
    "C:evil" cannot reach a drive either."""
    parts = [p for p in re.split(r"[\\/]+", rel or "") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise FilesError(f"refused a path that leaves the folder: {rel!r}")
    if re.match(r"^[A-Za-z]:$", parts[0]):
        raise FilesError(f"refused an absolute path: {rel!r}")
    return "/".join(safe_name(p) for p in parts)


def unique(path: Path) -> Path:
    """`path`, or "name (2).ext", "name (3).ext" ... if it is taken."""
    if not path.exists():
        return path
    root, ext = (path.name, "") if path.is_dir() else (path.stem, path.suffix)
    n = 2
    while True:
        candidate = path.with_name(f"{root} ({n}){ext}")
        if not candidate.exists():
            return candidate
        n += 1


# --------------------------------------------------------------- sending
class Offer:
    """What was copied: the files and folders named, with everything inside.

    `items` is the manifest the other side receives - relative paths with "/",
    sizes, and which are folders - in an order where a folder comes before
    what is in it. Symbolic links and special files are left out, and so is
    a folder that cannot be read - each one named in `left_out`, with why,
    so it is said rather than silently missing. What a paste is sent is
    fresh(): the same paths, listed again then."""

    def __init__(self, paths, max_total: int = MAX_TOTAL, max_entries: int = MAX_ENTRIES):
        self.paths = [str(p) for p in paths]    # what was copied, read again at the paste
        self._limits = (max_total, max_entries)
        self.items = []               # {"p": rel, "s": size, "d": is_dir}
        self._src = []                # the real path of each item
        self.left_out = []            # (relative path, why), in the order met
        tops = set()
        for raw in self.paths:
            src = Path(raw)
            if src.is_symlink():
                self.left_out.append((src.name, "a link"))
                continue
            if not src.exists():
                self.left_out.append((src.name, "gone"))
                continue
            top = src.name or src.anchor.strip("\\/:") or "_"
            name, n = top, 2
            while name.lower() in tops:   # two "notes.txt" from different folders
                root, ext = os.path.splitext(top)
                name, n = f"{root} ({n}){ext}", n + 1
            tops.add(name.lower())
            self._add(src, name, max_entries)
        self.total = sum(i["s"] for i in self.items)
        self.files = sum(1 for i in self.items if not i["d"])
        if self.total > max_total:
            raise FilesError(f"{_size(self.total)} is more than one copy can carry "
                             f"({_size(max_total)})")

    def fresh(self) -> "Offer":
        """The same copy, as its files are now: what a paste is sent.
        FilesError if it has grown past what one copy carries."""
        max_total, max_entries = self._limits
        return type(self)(self.paths, max_total=max_total, max_entries=max_entries)

    def left_since(self, earlier: "Offer") -> list:
        """What this listing left out that `earlier` did not: what changed
        between the copy and the paste, or during it."""
        return [x for x in self.left_out if x not in earlier.left_out]

    def _add(self, src: Path, rel: str, max_entries: int) -> None:
        if len(self.items) >= max_entries:
            raise FilesError(f"more than {max_entries} files and folders in one copy")
        try:
            link = src.is_symlink()
            folder = not link and src.is_dir()
            size = src.stat().st_size if not (link or folder) and src.is_file() else None
        except OSError as e:          # barred, or gone, since its folder was listed
            self.left_out.append((rel, _why(e)))
            return
        if link:
            self.left_out.append((rel, "a link"))
        elif folder:
            self.items.append({"p": rel, "s": 0, "d": True})
            self._src.append(src)
            try:
                children = sorted(src.iterdir(), key=lambda c: c.name.lower())
            except OSError:
                # The folder is sent, empty - and said: a folder mounted from
                # elsewhere, say, which the service (root) may not read.
                children = []
                self.left_out.append((rel + "/", "could not be read"))
            for child in children:
                self._add(child, rel + "/" + child.name, max_entries)
        elif size is not None:
            self.items.append({"p": rel, "s": size, "d": False})
            self._src.append(src)
        elif not os.path.lexists(src):
            self.left_out.append((rel, "gone"))     # between its folder's listing and now
        else:
            self.left_out.append((rel, "not a file or a folder"))   # a device, a pipe

    @property
    def skipped(self) -> int:
        return len(self.left_out)

    # A copy says what its top-level items are, for a computer that holds a
    # paste as stand-ins of them (standins.py) - so many at most, else none.
    TOPS_MAX = 64

    def tops(self):
        """[{"n": name, "d": is it a folder, "s": its bytes, all inside}] - in
        the manifest's order, as a fresh Receive names them - or None for a
        copy of more than TOPS_MAX."""
        out, at = [], {}
        for item in self.items:
            top, _, rest = item["p"].partition("/")
            if top not in at:
                if len(out) >= self.TOPS_MAX:
                    return None
                at[top] = len(out)
                out.append({"n": top, "d": bool(item["d"] or rest), "s": 0})
            out[at[top]]["s"] += int(item["s"])
        return out

    def manifest(self) -> dict:
        # What was left out travels too, so the computer that receives says
        # it. An older 1.x ignores the two keys. "first": this side sends a
        # file asked for first (send_over, "fwant") - said, because an older
        # one takes anything said during a copy for a stop.
        return {"items": self.items, "total": self.total, "files": self.files,
                "left_n": len(self.left_out),
                "left": [{"p": p, "why": w} for p, w in self.left_out[:LEFT_SHOWN]],
                "first": True}

    def pieces(self, chunk: int = None, first=None):
        """Everything to send after the manifest:
        ("data", index, base64 text) for each piece of each file, then
        ("end", index, sha256 hex) once a file is complete - or
        ("skip", index, why) for one that cannot be sent after all:
        gone, held by another program, failing to read, or shorter than
        listed (rewritten meanwhile). A file that grew is sent as long as it
        was listed: what was there when the copy began - a log still being
        written to, say.

        In the list's order - unless `first()`, asked before each piece,
        names a file still to come: a paste over there is waiting on it
        (Explorer or Files, copying one file at a time, in an order of their
        own). That one comes next, and the rest on from it, as the paste
        goes on; a file begun is put aside, closed, and goes on from where it
        was when its turn comes again."""
        chunk = chunk or CHUNK
        todo = [n for n, item in enumerate(self.items) if not item["d"]]
        begun = {}                      # index -> (bytes sent, its sha256): put aside
        while todo:
            want = first() if first is not None else None
            if want in todo:
                todo = _on_from(todo, want)
            index = todo.pop(0)
            item, src = self.items[index], self._src[index]
            done, h = begun.pop(index, (0, None))
            h = h or hashlib.sha256()
            try:
                f = open(_long(src), "rb")
                if done:
                    f.seek(done)
            except OSError as e:
                yield ("skip", index, _why(e))
                continue
            aside, left = None, item["s"] - done
            with f:
                try:
                    while left > 0:
                        want = first() if first is not None else None
                        if want is not None and want != index and want in todo:
                            aside = want
                            break
                        data = f.read(min(chunk, left))
                        if not data:
                            break
                        left -= len(data)
                        done += len(data)
                        h.update(data)
                        yield ("data", index, base64.b64encode(data).decode("ascii"))
                except OSError as e:
                    yield ("skip", index, _why(e))
                    continue
            if aside is not None:
                begun[index] = (done, h)
                todo = _on_from(todo + [index], aside)
                continue
            if left:
                yield ("skip", index, "changed while it was being copied")
                continue
            yield ("end", index, h.hexdigest())


def _on_from(todo: list, want: int) -> list:
    """The files still to send, `want` first and the rest in the list's
    order on from it, then those before it: a paste goes on to the next."""
    rest = sorted(n for n in todo if n != want)
    return [want] + [n for n in rest if n > want] + [n for n in rest if n < want]


def _why(e: OSError) -> str:
    """Why a file cannot be sent, as the person is told it."""
    if isinstance(e, FileNotFoundError):
        return "gone"
    if getattr(e, "winerror", None) in (32, 33):     # a sharing or a lock violation
        return "in use by another program"
    return "could not be read"


# ------------------------------------------------------------- receiving
class Receive:
    """One incoming copy, written under `dest` (the Nishro Link Files folder).

    Its top-level items get names free in `dest` ("report (2).pdf" if
    "report.pdf" is there already); everything inside keeps its own. When it
    is done, `top_paths` are what goes on the clipboard."""

    def __init__(self, dest, manifest: dict, max_total: int = MAX_TOTAL,
                 max_entries: int = MAX_ENTRIES, spare: int = SPARE):
        self.dest = Path(dest)
        items = manifest.get("items") or []
        total = int(manifest.get("total") or 0)
        # What the other side could not send - only to be said, never used
        # as a name here.
        self.left_n = max(int(manifest.get("left_n") or 0), 0)
        self.left_out = [(str(x.get("p") or "")[:200], str(x.get("why") or "")[:80])
                         for x in (manifest.get("left") or [])[:LEFT_SHOWN]
                         if isinstance(x, dict)]
        if total > max_total or sum(int(i.get("s") or 0) for i in items) > max_total:
            raise FilesError(f"{_size(total)} is more than one copy can carry")
        if len(items) > max_entries:
            raise FilesError(f"more than {max_entries} files and folders in one copy")
        self.dest.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(str(self.dest)).free
        if free < total + spare:
            raise FilesError(f"not enough room on this computer: {_size(total)} to "
                             f"receive, {_size(free)} free")
        self.items = []
        self.top_paths = []
        renamed = {}                  # a top-level name -> the free name it got
        seen = set()                  # every target, lower-cased: Windows ignores case
        for item in items:
            rel = safe_rel(str(item.get("p") or ""))
            top, _, rest = rel.partition("/")
            first = top not in renamed
            if first:
                renamed[top] = unique(self.dest / top).name
            path = self.dest / renamed[top] / rest if rest else self.dest / renamed[top]
            path = _unseen(path, seen, bool(item.get("d")))
            if first:
                # The name it is saved under: "A.txt" and "a.txt" from Linux
                # are one name on Windows, so the second is "a (2).txt".
                self.top_paths.append(self.dest / renamed[top] if rest else path)
            self.items.append({"path": path, "size": int(item.get("s") or 0),
                               "dir": bool(item.get("d")), "rel": rel})
        for item in self.items:       # folders first, so empty ones arrive too
            if item["dir"]:
                Path(_long(item["path"])).mkdir(parents=True, exist_ok=True)
        # index -> [file, sha256, bytes so far]. The file is None for one put
        # aside: the sender sent another first (first), and goes on with it
        # later - so only the one being written is open, however many wait.
        self._open = {}
        self._writing = None          # the index whose file is open
        self._ask = None              # (index) -> asks the sender for it next
        self.received = 0
        self.done = set()
        self.skipped = set()          # files the other side could not send after all

    def first(self, index: int) -> None:
        """Ask the other side for file `index` next: a paste here is waiting
        on it. Only of a sender that said it can ("first" in its list): an
        older one takes anything said during a copy for a stop. Only for a
        file still to come. From any thread."""
        ask = self._ask
        if (ask is None or not isinstance(index, int) or not 0 <= index < len(self.items)
                or self.items[index]["dir"] or index in self.done or index in self.skipped):
            return
        ask(index)

    def data(self, index: int, text: str) -> None:
        item = self._item(index)
        if self._writing is not None and self._writing != index:
            aside = self._open.get(self._writing)
            if aside is not None and aside[0] is not None:
                aside[0].close()      # put aside for this one: closed till its turn
                aside[0] = None
        self._writing = index
        part = _long(str(item["path"]) + PART)
        if index not in self._open:
            item["path"].parent.mkdir(parents=True, exist_ok=True)
            self._open[index] = [open(part, "wb"), hashlib.sha256(), 0]
        elif self._open[index][0] is None:
            self._open[index][0] = open(part, "ab")     # its turn again
        f, h, n = self._open[index]
        data = base64.b64decode(text)
        if n + len(data) > item["size"]:
            self.abort()
            raise FilesError(f"{item['path'].name}: more data than its size")
        f.write(data)
        f.flush()                     # on disk as it is counted: a paste reads it (growing)
        h.update(data)
        self._open[index][2] = n + len(data)
        self.received += len(data)

    def part(self, index: int) -> tuple:
        """(the file being written for `index`, its bytes so far) - what a
        paste taking it as it comes reads (watch.growing)."""
        item = self.items[index]
        n = self._open[index][2] if index in self._open else 0
        return _long(str(item["path"]) + PART), n

    def end(self, index: int, sha: str) -> None:
        item = self._item(index)
        if index not in self._open:               # an empty file
            self.data(index, "")
        f, h, n = self._open.pop(index)
        if f is not None:
            f.close()
        if self._writing == index:
            self._writing = None
        part = Path(_long(str(item["path"]) + PART))
        if n != item["size"] or h.hexdigest() != sha:
            part.unlink()
            self.abort()
            raise FilesError(f"{item['path'].name} arrived damaged - not kept")
        os.replace(str(part), _long(item["path"]))
        self.done.add(index)

    def skip(self, index: int, why: str) -> None:
        """A file the other side could not send after all - gone, held by
        another program, or changed since the list was made: whatever came of
        it is removed, and it is named with what was left out at the copy."""
        item = self._item(index)
        if index in self.done:
            raise FilesError(f"{item['path'].name}: left out after it came")
        begun = index in self._open
        f, _, got = self._open.pop(index, (None, None, 0))
        if f is not None:
            f.close()
        if self._writing == index:
            self._writing = None
        if begun:
            try:
                os.unlink(_long(str(item["path"]) + PART))
            except OSError:
                pass
        self.skipped.add(index)
        self.received += item["size"] - got      # it will not come: the progress moves on
        self.left_n += 1
        if len(self.left_out) < LEFT_SHOWN:
            self.left_out.append((item["rel"], str(why)[:80]))

    def complete(self) -> bool:
        return all(i["dir"] or n in self.done or n in self.skipped
                   for n, i in enumerate(self.items))

    def tops(self) -> list:
        """The top-level paths to hand over: every one but a file left out."""
        out = {self.items[n]["path"] for n in self.skipped}
        return [p for p in self.top_paths if p not in out]

    def abort(self) -> None:
        """Remove whatever is half-written; finished files stay."""
        for index, (f, _, _) in list(self._open.items()):
            if f is not None:
                f.close()
            try:
                os.unlink(_long(str(self.items[index]["path"]) + PART))
            except OSError:
                pass
        self._open.clear()

    def _item(self, index: int) -> dict:
        if not 0 <= index < len(self.items) or self.items[index]["dir"]:
            raise FilesError(f"a piece for an unknown file ({index})")
        if index in self.skipped:
            raise FilesError(f"a piece for a file left out ({index})")
        return self.items[index]


# ------------------------------------------------------ over a connection
# The connection's own queue drops its OLDEST frames when full - right for
# pointer positions, fatal for a file. So the sender waits while more than
# BACKLOG pieces are queued, and nothing is ever dropped.
BACKLOG = 32


def send_over(ch, offer: Offer, seq: int, progress=None, stopped=lambda: False) -> Offer:
    """Send the copy `offer` down `ch` as its files are NOW (Offer.fresh): the
    list, the pieces - a file that cannot go after all left out and named
    ("fskip") - then wait for the other side to say it has all of it.
    Returns what was sent, its `left_out` naming what could not go.
    `progress(sent_bytes, total)` is told as it goes.

    Whatever stops it here is said to the other side ("ferr"), never left to
    look like a dropped connection; and the other side stopping - its disk
    full, its paste given up - is heard at once, not after the last piece."""
    try:
        now = offer.fresh()
        if not now.items:
            raise FilesError("what was copied is no longer there")
    except (FilesError, OSError) as e:
        ch.send({"t": "ferr", "msg": str(e)})
        raise
    ch.send(dict({"t": "fman", "seq": seq}, **now.manifest()))
    sent, of = 0, {}                  # bytes sent: all, and of each file begun
    asked = []                        # files the other side asked for first (_heard)

    def first():
        want = asked[-1] if asked else None     # the newest ask is the one waited on
        asked.clear()
        return want
    try:
        for kind, index, value in now.pieces(first=first):
            _heard(ch, asked)
            while ch.backlog() > BACKLOG:
                if stopped():
                    raise FilesError("the copy was stopped")
                _heard(ch, asked)     # a receiver that stopped also stops taking
                time.sleep(0.002)
            if kind == "data":
                ch.send({"t": "fdata", "f": index, "d": value})
                n = len(value) * 3 // 4
                sent += n
                of[index] = of.get(index, 0) + n
            elif kind == "skip":
                ch.send({"t": "fskip", "f": index, "why": value})
                now.left_out.append((now.items[index]["p"], value))
                sent += now.items[index]["s"] - of.pop(index, 0)
            else:
                ch.send({"t": "fend", "f": index, "h": value})
                of.pop(index, None)
            if progress:
                progress(sent, now.total)
    except FilesError as e:
        ch.send({"t": "ferr", "msg": str(e)})
        raise
    ch.send({"t": "fdone", "seq": seq})
    reply = ch.recv()
    while reply and reply.get("t") == "fwant":
        reply = ch.recv()             # asked for as the last piece went: all there
    if not reply or reply.get("t") != "fok":
        raise FilesError((reply or {}).get("msg") or "the other side did not confirm the copy")
    return now


def _heard(ch, asked=None) -> None:
    """The other side spoke, or hung up, in the middle of a copy it only
    receives. A file asked for first goes into `asked`; anything else is it
    stopping the copy - FilesError, with its reason."""
    ready = getattr(ch, "ready", None)
    while ready is not None and ready():
        try:
            msg = ch.recv()
        except Exception:
            msg = None
        want = (msg or {}).get("f")
        if (asked is not None and msg and msg.get("t") == "fwant"
                and isinstance(want, int) and not isinstance(want, bool)):
            asked.append(want)
            continue
        raise FilesError((msg or {}).get("msg")
                         or "the connection dropped in the middle of the copy")


def receive_over(ch, dest, progress=None, told=None, watch=None) -> list:
    """Receive one copy from `ch` into `dest`; the paths of its top-level items.
    Anything wrong - a bad name, a damaged file, a dropped connection, a disk
    that fills - leaves nothing half-written and is said back to the sender.
    `told`, a dict if given, learns what the other side left out ("left_n",
    "left_out"), at the copy or during it. `watch`, if given, is told as it
    goes - for a paste, which hands each file over the moment it is whole:
    watch.listed(receive) once the list has come, watch.landed(index, path)
    as each file lands, watch.skipped(index, why) for one that will not."""
    first = ch.recv()
    if not first or first.get("t") != "fman":
        raise FilesError((first or {}).get("msg") or "the other side sent no list of files")
    receive = None
    # And watch.moving(bytes so far), if it has one, as each piece comes: a
    # paste held for one big file waits on while it is still coming. And
    # watch.growing(index, file, its bytes so far), for one that takes each
    # file as it comes.
    moving = getattr(watch, "moving", None)
    growing = getattr(watch, "growing", None)
    try:
        receive = Receive(dest, first)
        if first.get("first") is True:          # it sends a file asked for first
            receive._ask = lambda index: ch.send({"t": "fwant", "f": int(index)})
        if told is not None:
            told["left_n"], told["left_out"] = receive.left_n, receive.left_out
        if watch is not None:
            watch.listed(receive)
        while True:
            try:
                msg = ch.recv()
            except Exception:         # reset, silent too long, garbled: as good as gone
                msg = None            # - and not an error of this disk's (below)
            if msg is None:
                raise FilesError("the connection dropped in the middle of the copy")
            t = msg.get("t")
            if t == "fdata":
                index = int(msg["f"])
                receive.data(index, msg.get("d") or "")
                if progress:
                    progress(receive.received, int(first.get("total") or 0))
                if moving is not None:
                    moving(receive.received)
                if growing is not None:
                    growing(index, *receive.part(index))
            elif t == "fend":
                index = int(msg["f"])
                receive.end(index, str(msg.get("h") or ""))
                if watch is not None:
                    watch.landed(index, receive.items[index]["path"])
            elif t == "fskip":
                index, why = int(msg["f"]), str(msg.get("why") or "could not be sent")
                receive.skip(index, why)
                if watch is not None:
                    watch.skipped(index, why)
            elif t == "fdone":
                if not receive.complete():
                    raise FilesError("the copy ended with files missing")
                if told is not None:
                    told["left_n"], told["left_out"] = receive.left_n, receive.left_out
                ch.send({"t": "fok"})
                return receive.tops()
            elif t == "ferr":
                raise FilesError(msg.get("msg") or "the other side stopped the copy")
    except (FilesError, OSError) as e:
        if receive is not None:
            receive.abort()
        # Said from the sender's side, where it is shown.
        why = str(e) if isinstance(e, FilesError) else f"could not save it: {e.strerror or e}"
        ch.send({"t": "ferr", "msg": why})
        _drain(ch)
        raise


def _drain(ch, most: float = 2.0) -> None:
    """After telling the sender why the copy stopped: read, and drop, what it
    still sends until it hangs up - `most` seconds at the outside. Closing
    with its pieces unread would reset the connection, and a reset can take
    the reason with it before the sender has read it."""
    sock = getattr(ch, "sock", None)
    if sock is None:
        return
    end = time.monotonic() + most
    try:
        while True:
            left = end - time.monotonic()
            if left <= 0 or not select.select([sock], [], [], left)[0]:
                return
            if not sock.recv(65536):
                return                # it hung up: the reason was heard
    except (OSError, ValueError):
        return


# ----------------------------------------------------------------- helpers
def top_names(tops) -> list:
    """The names a fresh Receive gives a copy's top-level items (Offer.tops
    from the other side): cleaned as every name from there is, and the
    second of two that clean to one, or differ in case, made "name (2)".
    FilesError for a name that cannot be one."""
    seen, out = set(), []
    for top in tops:
        name = safe_rel(str(top.get("n") or ""))
        if "/" in name:
            raise FilesError(f"refused a top-level name with a folder in it: {name!r}")
        out.append(_unseen(Path(name), seen, bool(top.get("d"))).name)
    return out


def _unseen(path: Path, seen: set, is_dir: bool) -> Path:
    """Two names the other side kept apart may clean to one ("a:b" and "a_b"),
    or differ only in case, which Windows does not tell apart: the second
    gets " (2)" rather than overwriting the first. A folder already listed is
    the same folder, not a clash."""
    key = str(path).lower()
    if is_dir and key in seen:
        return path
    root, ext = (path.name, "") if is_dir else (path.stem, path.suffix)
    n = 2
    while key in seen:
        path = path.with_name(f"{root} ({n}){ext}")
        key, n = str(path).lower(), n + 1
    seen.add(key)
    return path


def _long(path) -> str:
    """Windows refuses paths over 260 characters unless they say "\\\\?\\";
    a deep folder copied whole easily goes past that."""
    path = str(path)
    if sys.platform == "win32" and len(path) > 240 and not path.startswith("\\\\?\\"):
        path = "\\\\?\\" + os.path.abspath(path)
    return path


def _size(n: int) -> str:
    for unit in ("bytes", "KB", "MB"):
        if n < 1024:
            return f"{n} {unit}" if unit == "bytes" else f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
