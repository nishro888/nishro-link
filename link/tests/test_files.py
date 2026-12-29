"""Files over the clipboard: the lists, the pieces, and the safe saving.

Asked for: copy files, folders, or several at once on one computer and paste
them on the other. These tests cover the part that needs no second computer;
every one works in temporary folders.
"""
import base64
import os
import sys
from pathlib import Path

import pytest

from link import files
from link.files import FilesError, Offer, Receive, safe_name, safe_rel


def tree(root: Path) -> dict:
    """{relative path: bytes, or None for a folder}, with "/" separators."""
    out = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        out[rel] = None if p.is_dir() else p.read_bytes()
    return out


def send(offer: Offer, receive: Receive) -> None:
    """As the connection carries it (files.send_over), in tiny pieces: many."""
    for kind, index, value in offer.pieces(chunk=7):
        if kind == "skip":
            receive.skip(index, value)
        else:
            (receive.data if kind == "data" else receive.end)(index, value)


@pytest.fixture
def src(tmp_path):
    s = tmp_path / "src"
    (s / "Photos" / "2026" / "empty").mkdir(parents=True)
    (s / "Photos" / "2026" / "beach.jpg").write_bytes(os.urandom(5000))
    (s / "Photos" / "notes.txt").write_text("trip notes")
    (s / "report.pdf").write_bytes(b"%PDF-1.7 " + os.urandom(300))
    (s / "empty.txt").write_bytes(b"")
    return s


@pytest.fixture
def dest(tmp_path):
    return tmp_path / "Desktop" / files.FOLDER


# --------------------------------------------------------------- the copy
def test_a_folder_and_files_arrive_whole_with_their_structure(src, dest):
    offer = Offer([src / "Photos", src / "report.pdf", src / "empty.txt"])
    receive = Receive(dest, offer.manifest())
    send(offer, receive)
    assert receive.complete()
    assert tree(dest) == {
        "Photos": None, "Photos/2026": None, "Photos/2026/beach.jpg":
            (src / "Photos/2026/beach.jpg").read_bytes(),
        "Photos/2026/empty": None, "Photos/notes.txt": b"trip notes",
        "empty.txt": b"", "report.pdf": (src / "report.pdf").read_bytes()}
    assert receive.top_paths == [dest / "Photos", dest / "report.pdf", dest / "empty.txt"]


def test_the_manifest_says_what_is_coming(src):
    m = Offer([src / "Photos", src / "report.pdf"]).manifest()
    assert m["files"] == 3
    assert m["total"] == 5000 + len(b"trip notes") + (src / "report.pdf").stat().st_size
    assert [i["p"] for i in m["items"]][:2] == ["Photos", "Photos/2026"], "folders first"


def test_a_copy_says_its_top_level_items_for_stand_ins(src):
    """For a computer that holds the paste as stand-ins (standins.py): each
    top-level item's name, whether it is a folder, and its bytes - all of a
    folder's."""
    offer = Offer([src / "Photos", src / "report.pdf", src / "empty.txt"])
    assert offer.tops() == [
        {"n": "Photos", "d": True, "s": 5000 + len(b"trip notes")},
        {"n": "report.pdf", "d": False, "s": (src / "report.pdf").stat().st_size},
        {"n": "empty.txt", "d": False, "s": 0}]


def test_a_copy_of_too_many_items_says_none(tmp_path, monkeypatch):
    monkeypatch.setattr(Offer, "TOPS_MAX", 2)
    for name in "abc":
        (tmp_path / name).write_text(name)
    assert Offer([tmp_path / n for n in "ab"]).tops() is not None
    assert Offer([tmp_path / n for n in "abc"]).tops() is None


def test_stand_ins_are_named_as_the_fetch_will_name_them(dest):
    """top_names gives what a fresh Receive gives, or the fetched content
    would not find its stand-in: two that differ only in case, one that
    cleans to another's name, and a folder."""
    tops = [{"n": "Notes.txt", "d": False, "s": 1}, {"n": "notes.txt", "d": False, "s": 1},
            {"n": "re?port.txt", "d": False, "s": 1}, {"n": "Album", "d": True, "s": 0}]
    receive = Receive(dest, {"items": [{"p": t["n"], "s": t["s"], "d": t["d"]} for t in tops],
                             "total": 3})
    assert files.top_names(tops) == [p.name for p in receive.top_paths]
    assert files.top_names(tops) == ["Notes.txt", "notes (2).txt", "re_port.txt", "Album"]


@pytest.mark.parametrize("bad", ["..", "a/b", "C:", ""])
def test_a_top_level_name_that_cannot_be_one_is_refused(bad):
    with pytest.raises(FilesError):
        files.top_names([{"n": bad, "d": False, "s": 1}])


def test_two_items_with_one_name_both_arrive(tmp_path, dest):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "notes.txt").write_text("from a")
    (b / "notes.txt").write_text("from b")
    offer = Offer([a / "notes.txt", b / "notes.txt"])
    receive = Receive(dest, offer.manifest())
    send(offer, receive)
    assert tree(dest) == {"notes (2).txt": b"from b", "notes.txt": b"from a"}


def test_what_is_already_there_is_kept(src, dest):
    dest.mkdir(parents=True)
    (dest / "report.pdf").write_bytes(b"older")
    (dest / "Photos").mkdir()
    offer = Offer([src / "report.pdf", src / "Photos"])
    receive = Receive(dest, offer.manifest())
    send(offer, receive)
    assert (dest / "report.pdf").read_bytes() == b"older"
    assert (dest / "report (2).pdf").read_bytes() == (src / "report.pdf").read_bytes()
    assert (dest / "Photos (2)" / "notes.txt").read_text() == "trip notes"
    assert receive.top_paths == [dest / "report (2).pdf", dest / "Photos (2)"]


@pytest.mark.skipif(sys.platform == "win32", reason="needs symlink rights on Windows")
def test_symbolic_links_are_not_followed(tmp_path, dest):
    (tmp_path / "secret").write_text("outside")
    d = tmp_path / "d"
    d.mkdir()
    (d / "real.txt").write_text("in")
    os.symlink(tmp_path / "secret", d / "link")
    offer = Offer([d])
    assert [i["p"] for i in offer.items] == ["d", "d/real.txt"]
    assert offer.skipped == 1


# ------------------------------------------------------------- the limits
def test_a_copy_over_the_limit_is_refused_before_anything_moves(src, dest):
    with pytest.raises(FilesError, match="more than one copy can carry"):
        Offer([src], max_total=1000)
    with pytest.raises(FilesError):
        Receive(dest, {"items": [{"p": "big.iso", "s": 3 * 1024 ** 3}], "total": 3 * 1024 ** 3})
    assert not dest.exists() or not any(dest.iterdir())


def test_too_many_entries_is_refused(src):
    with pytest.raises(FilesError, match="more than 3"):
        Offer([src], max_entries=3)


def test_no_room_is_said_before_anything_is_written(src, dest, monkeypatch):
    import shutil
    from collections import namedtuple
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: usage(10 ** 9, 10 ** 9 - 1000, 1000))
    offer = Offer([src / "Photos"])
    with pytest.raises(FilesError, match="not enough room"):
        Receive(dest, offer.manifest())


# ------------------------------------------------- nothing outside the folder
@pytest.mark.parametrize("bad", ["../escape.txt", "a/../../escape.txt", "..",
                                 "C:/Windows/evil.dll", "c:\\evil.dll", "x:/y.txt", "C:",
                                 "", "/"])
def test_names_that_would_leave_the_folder_are_refused(bad, dest):
    with pytest.raises(FilesError):
        Receive(dest, {"items": [{"p": bad, "s": 1}], "total": 1})


@pytest.mark.parametrize("raw, clean", [
    ("a:b.txt", "a_b.txt"), ("C:evil", "C_evil"), ("Q:notes/a.txt", "Q_notes/a.txt"),
])
def test_a_name_that_only_looks_like_a_drive_is_cleaned_not_refused(raw, clean, dest):
    """A Linux file may be named "a:b.txt": a letter and a colon began it,
    and the whole copy was refused as "an absolute path". Only a drive
    standing alone ("C:", then a folder) is one; ":" in a name is cleaned as
    everywhere else."""
    r = Receive(dest, {"items": [{"p": raw, "s": 1}], "total": 1})
    assert r.items[0]["path"] == dest / clean


def test_an_absolute_unix_path_stays_inside(dest):
    r = Receive(dest, {"items": [{"p": "/etc/passwd", "s": 2}], "total": 2})
    assert r.items[0]["path"] == dest / "etc" / "passwd"


@pytest.mark.parametrize("raw, clean", [
    ("a:b?.txt", "a_b_.txt"), ('quote"d|pipe*.txt', "quote_d_pipe_.txt"),
    ("CON.txt", "CON_.txt"), ("nul", "nul_"), ("com1.log", "com1_.log"),
    ("trailing. . ", "trailing"), ("tab\there", "tab_here"), ("ok name é.txt", "ok name é.txt"),
    ("...", "_"),
    ("half\ud800pair.txt", "half_pair.txt"),   # a lone UTF-16 half: no system can write it
])
def test_names_windows_cannot_hold_are_made_safe(raw, clean):
    assert safe_name(raw) == clean


def test_a_very_long_name_keeps_its_extension():
    long = "x" * 300 + ".jpeg"
    assert safe_name(long) == "x" * 250 + ".jpeg"


def test_a_long_bangla_name_fits_linux_which_counts_bytes(monkeypatch):
    """Linux holds 255 BYTES in a name, and a Bangla letter is three: a name
    of 100 letters, whole on Windows, could not be written there."""
    monkeypatch.setattr(files, "_UTF16", False)
    name = "ক" * 100 + ".txt"
    cut = safe_name(name)
    assert len(cut.encode("utf-8")) <= 255 and cut.endswith(".txt")
    assert name.startswith(cut[:-len(".txt")])


def test_windows_counts_utf16_units_and_keeps_a_bangla_name_whole(monkeypatch):
    monkeypatch.setattr(files, "_UTF16", True)
    assert safe_name("ক" * 100 + ".txt") == "ক" * 100 + ".txt"
    cut = safe_name("😀" * 200 + ".txt")       # two units each: 404 in all
    assert len(cut.encode("utf-16-le")) // 2 <= 255 and cut.endswith(".txt")


def test_names_that_clean_to_one_both_survive(dest):
    """From Linux: "a:b" and "a_b" are two files; so are "A.txt" and "a.txt"."""
    items = [{"p": "d", "s": 0, "d": True}, {"p": "d/a:b", "s": 1}, {"p": "d/a_b", "s": 1},
             {"p": "d/A.txt", "s": 1}, {"p": "d/a.txt", "s": 1}]
    r = Receive(dest, {"items": items, "total": 4})
    names = [i["path"].name for i in r.items[1:]]
    assert len({n.lower() for n in names}) == 4, names


def test_safe_rel_joins_with_slashes():
    assert safe_rel("a\\b/c") == "a/b/c"
    assert safe_rel("./a//b") == "a/b"


# ----------------------------------------------------- damage and leftovers
def test_a_damaged_file_is_not_kept(src, dest):
    offer = Offer([src / "report.pdf"])
    receive = Receive(dest, offer.manifest())
    for kind, index, value in offer.pieces():
        if kind == "data":
            data = bytearray(base64.b64decode(value))
            data[0] ^= 0xFF
            receive.data(index, base64.b64encode(bytes(data)).decode())
        else:
            with pytest.raises(FilesError, match="damaged"):
                receive.end(index, value)
    assert tree(dest) == {}


def test_a_half_received_file_never_has_its_real_name(src, dest):
    offer = Offer([src / "report.pdf"])
    receive = Receive(dest, offer.manifest())
    kind, index, value = next(offer.pieces(chunk=10))
    receive.data(index, value)
    assert not (dest / "report.pdf").exists()
    receive.abort()
    assert tree(dest) == {}, "an abandoned copy leaves nothing half-written"


def test_more_data_than_announced_is_refused(dest):
    r = Receive(dest, {"items": [{"p": "a.txt", "s": 2}], "total": 2})
    with pytest.raises(FilesError, match="more data than its size"):
        r.data(0, base64.b64encode(b"too long").decode())
    assert tree(dest) == {}


def test_a_piece_for_no_file_is_refused(dest):
    r = Receive(dest, {"items": [{"p": "d", "s": 0, "d": True}], "total": 0})
    for index in (0, 5, -1):
        with pytest.raises(FilesError, match="unknown file"):
            r.data(index, "")


def test_the_pieces_fit_on_the_link():
    """Each piece is sealed and base64'd again on the way: it must stay under
    protocol.MAX_LINE, or the other side drops the connection."""
    from link import protocol
    piece = len(base64.b64encode(b"x" * files.CHUNK))
    sealed = (piece + 200) * 4 // 3 + 100
    assert sealed < protocol.MAX_LINE


# ------------------------------------------- what is left out is said
def _unreadable(monkeypatch, folder):
    """A folder this process may not list - as a folder mounted from
    elsewhere is to a service running as root."""
    real = Path.iterdir

    def iterdir(self):
        if self == folder:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)
    monkeypatch.setattr(Path, "iterdir", iterdir)


def test_a_folder_that_cannot_be_read_is_sent_empty_and_named(src, monkeypatch):
    _unreadable(monkeypatch, src / "Photos" / "2026")
    offer = Offer([src / "Photos"])
    assert [i["p"] for i in offer.items] == ["Photos", "Photos/2026", "Photos/notes.txt"]
    assert offer.left_out == [("Photos/2026/", "could not be read")]
    assert offer.skipped == 1


def test_a_file_that_cannot_even_be_looked_at_is_left_out_not_the_copy(src, monkeypatch):
    barred = src / "Photos" / "notes.txt"
    real = Path.is_file

    def is_file(self):
        if self == barred:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)
    monkeypatch.setattr(Path, "is_file", is_file)
    offer = Offer([src / "Photos"])
    assert offer.left_out == [("Photos/notes.txt", "could not be read")]
    assert "Photos/2026/beach.jpg" in [i["p"] for i in offer.items]


def test_the_link_left_out_is_named_too(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    (d / "real.txt").write_text("in")
    try:
        os.symlink(tmp_path / "d" / "real.txt", d / "link")
    except OSError:
        pytest.skip("making a link needs a privilege this account lacks")
    assert Offer([d]).left_out == [("d/link", "a link")]


def test_what_was_left_out_travels_with_the_list_and_is_heard(src, dest, monkeypatch):
    _unreadable(monkeypatch, src / "Photos" / "2026")
    m = Offer([src / "Photos"]).manifest()
    assert m["left_n"] == 1 and m["left"] == [{"p": "Photos/2026/", "why": "could not be read"}]
    r = Receive(dest, m)
    assert (r.left_n, r.left_out) == (1, [("Photos/2026/", "could not be read")])


def test_a_list_from_an_older_1x_says_nothing_was_left_out(src, dest):
    m = Offer([src / "report.pdf"]).manifest()
    del m["left_n"], m["left"]
    assert (Receive(dest, m).left_n, Receive(dest, m).left_out) == (0, [])


# ---------------------------- changed between the copy and the paste
# Ctrl+C lists what was copied; the paste may come hours later. Asked for
# (the maintainer's choice, 2026-11-03): "copy what's there" - as Explorer
# and Files do, the files as they are at the paste; one gone, or held by
# another program, is left out and named, and the rest arrive.
def test_a_paste_reads_the_files_as_they_are_then_not_at_the_copy(src, dest):
    offer = Offer([src / "Photos"])                        # copied ...
    (src / "Photos" / "notes.txt").write_text("trip notes, and more written later")
    (src / "Photos" / "2026" / "beach.jpg").unlink()
    (src / "Photos" / "new.txt").write_text("added after the copy")
    now = offer.fresh()                                    # ... and pasted
    receive = Receive(dest, now.manifest())
    send(now, receive)
    assert receive.complete() and receive.left_n == 0
    assert tree(dest / "Photos") == tree(src / "Photos")


def test_a_file_gone_before_its_turn_is_left_out_and_the_rest_arrive(src, dest):
    offer = Offer([src / "Photos", src / "report.pdf"])
    receive = Receive(dest, offer.manifest())
    (src / "Photos" / "notes.txt").unlink()               # listed, gone before its turn
    send(offer, receive)
    assert receive.complete()
    assert (receive.left_n, receive.left_out) == (1, [("Photos/notes.txt", "gone")])
    got = tree(dest)
    assert "Photos/notes.txt" not in got
    assert got["Photos/2026/beach.jpg"] == (src / "Photos/2026/beach.jpg").read_bytes()
    assert got["report.pdf"] == (src / "report.pdf").read_bytes()


def test_a_file_another_program_holds_is_left_out_and_named(src, dest, monkeypatch):
    real = open

    def held_open(path, *a, **kw):
        if str(path).endswith("notes.txt"):
            e = PermissionError(13, "The process cannot access the file")
            e.winerror = 32                                 # a sharing violation
            raise e
        return real(path, *a, **kw)
    monkeypatch.setattr(files, "open", held_open, raising=False)
    offer = Offer([src / "Photos"])
    receive = Receive(dest, offer.manifest())
    send(offer, receive)
    assert receive.complete()
    assert receive.left_out == [("Photos/notes.txt", "in use by another program")]
    assert "Photos/2026/beach.jpg" in tree(dest)


class _FailsPartWay:
    """A file whose reading fails after two pieces - a USB stick pulled out."""

    def __init__(self, path):
        self.f, self.reads = open(path, "rb"), 0

    def read(self, n):
        self.reads += 1
        if self.reads > 2:
            raise OSError(5, "Input/output error")
        return self.f.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.f.close()


def test_a_file_whose_reading_fails_part_way_leaves_nothing_half(src, dest, monkeypatch):
    real = open
    monkeypatch.setattr(files, "open", lambda path, *a, **kw: (
        _FailsPartWay(path) if str(path).endswith("beach.jpg") else real(path, *a, **kw)),
        raising=False)
    offer = Offer([src / "Photos"])
    receive = Receive(dest, offer.manifest())
    send(offer, receive)
    assert receive.complete()
    assert receive.left_out == [("Photos/2026/beach.jpg", "could not be read")]
    assert not list(dest.rglob("*" + files.PART)), "the half that came is gone"
    assert "Photos/2026/beach.jpg" not in tree(dest)
    assert tree(dest)["Photos/notes.txt"] == b"trip notes"


def test_a_file_that_shrank_is_left_out_not_called_damaged(src, dest):
    offer = Offer([src / "report.pdf"])
    receive = Receive(dest, offer.manifest())
    (src / "report.pdf").write_bytes(b"%PDF short")         # rewritten meanwhile
    send(offer, receive)
    assert receive.complete()
    assert receive.left_out == [("report.pdf", "changed while it was being copied")]
    assert tree(dest) == {} and receive.tops() == []


def test_a_file_that_grew_comes_as_long_as_it_was_listed(src, dest):
    """A log still being written to: what was there when the copy began."""
    offer = Offer([src / "Photos"])
    receive = Receive(dest, offer.manifest())
    with open(src / "Photos" / "notes.txt", "ab") as f:
        f.write(b" - and a line written during the copy")
    send(offer, receive)
    assert receive.complete() and receive.left_n == 0
    assert tree(dest)["Photos/notes.txt"] == b"trip notes"


def test_a_top_level_file_left_out_is_not_handed_to_the_paste(src, dest):
    offer = Offer([src / "Photos", src / "report.pdf"])
    receive = Receive(dest, offer.manifest())
    (src / "report.pdf").unlink()
    send(offer, receive)
    assert receive.tops() == [dest / "Photos"]


def test_a_piece_for_a_file_left_out_is_refused(dest):
    r = Receive(dest, {"items": [{"p": "a.txt", "s": 2}], "total": 2})
    r.skip(0, "gone")
    with pytest.raises(FilesError):
        r.data(0, base64.b64encode(b"ab").decode())
    with pytest.raises(FilesError):
        r.skip(0, "gone")
    assert r.complete() and r.left_n == 1


def test_two_top_level_names_only_case_apart_are_both_handed_over(dest):
    """From Linux, "A.txt" and "a.txt" side by side: the second is saved as
    "a (2).txt" - and that is the name the paste must be given, not "a.txt",
    which on Windows is the first file again."""
    r = Receive(dest, {"items": [{"p": "A.txt", "s": 1}, {"p": "a.txt", "s": 1}], "total": 2})
    assert r.top_paths == [i["path"] for i in r.items]
    assert len({p.name.lower() for p in r.top_paths}) == 2


# ------------------------------------------ a file asked for first (fwant)
# Explorer and Files copy a paste one file at a time, in an order of their
# own (Files: as its folder lists them). Sent in the list's order, the file
# a paste waits on could come last: its progress stood still, then jumped.
def _many(tmp_path, n=5, size=20):
    s = tmp_path / "many"
    s.mkdir()
    for i in range(n):
        (s / f"f{i}.bin").write_bytes(os.urandom(size))
    offer = Offer([str(s)])
    return s, offer, {Path(i["p"]).name: n for n, i in enumerate(offer.items)}


def test_a_file_asked_for_first_comes_next_and_the_rest_on_from_it(tmp_path, dest):
    s, offer, at = _many(tmp_path)
    receive = Receive(dest, offer.manifest())
    seen, ended, most_open = [], [], 0
    asks = {1: at["f3.bin"]}            # asked for after the first piece

    def first():
        return asks.pop(len(seen), None)
    for kind, index, value in offer.pieces(chunk=7, first=first):
        seen.append(index)
        (receive.data if kind == "data" else receive.end)(index, value)
        if kind == "end":
            ended.append(Path(offer.items[index]["p"]).name)
        most_open = max(most_open, sum(e[0] is not None for e in receive._open.values()))
    assert ended == ["f3.bin", "f4.bin", "f0.bin", "f1.bin", "f2.bin"]
    assert receive.complete()
    assert tree(dest / "many") == tree(s), "the one put aside went on from where it was"
    assert most_open == 1, "one file open at a time on the receiving side"


def test_a_file_asked_for_that_is_done_or_no_file_changes_nothing(tmp_path):
    s, offer, at = _many(tmp_path, n=3)
    for bad in (0, 99, -1, at["f0.bin"]):           # a folder, none, none, the one sent
        asks = [bad]
        ended = [i for kind, i, _ in offer.pieces(chunk=7, first=lambda: asks.pop() if asks
                                                  else None) if kind == "end"]
        assert ended == [at["f0.bin"], at["f1.bin"], at["f2.bin"]], bad


class _Ch:
    """A connection's two ends as send_over and receive_over use them: what
    comes in is given out in order, each once the far side has sent
    `after` messages - and everything sent is kept."""

    def __init__(self, incoming):
        self.incoming, self.sent = list(incoming), []

    def send(self, msg):
        self.sent.append(msg)

    def backlog(self):
        return 0

    def _due(self):
        return bool(self.incoming) and len(self.sent) >= self.incoming[0][0]

    def ready(self):
        return self._due()

    def recv(self):
        assert self._due(), "would wait for ever"
        return self.incoming.pop(0)[1]


def test_the_sender_takes_an_ask_for_a_file_first_and_one_after_the_end(
        tmp_path, monkeypatch):
    monkeypatch.setattr(files, "CHUNK", 7)          # three pieces a file
    s, offer, at = _many(tmp_path, n=4)
    # The ask comes once two messages are out (the list, a piece of f0).
    # After the end (the 18th: the list, 4 x 3 pieces, 4 ends, 1 more), a
    # late ask, then the receiver's word.
    ch = _Ch([(2, {"t": "fwant", "f": at["f2.bin"]}),
              (18, {"t": "fwant", "f": at["f0.bin"]}), (18, {"t": "fok"})])
    files.send_over(ch, offer, 7)
    ends = [Path(offer.items[m["f"]]["p"]).name for m in ch.sent if m["t"] == "fend"]
    assert ends == ["f2.bin", "f3.bin", "f0.bin", "f1.bin"]
    assert ch.sent[0]["first"] is True, "the list says it takes asks"


def test_anything_else_the_receiver_says_still_stops_the_sender(tmp_path):
    s, offer, at = _many(tmp_path, n=2)
    ch = _Ch([(2, {"t": "ferr", "msg": "the paste was stopped"})])
    with pytest.raises(FilesError, match="the paste was stopped"):
        files.send_over(ch, offer, 7)


@pytest.mark.parametrize("takes", [True, False])
def test_a_receiver_asks_only_a_sender_that_said_it_takes_asks(tmp_path, dest, takes):
    """An older sender takes anything said during a copy for a stop: it is
    never asked."""
    s, offer, at = _many(tmp_path, n=2)
    manifest = dict({"t": "fman", "seq": 7}, **offer.manifest())
    if not takes:
        del manifest["first"]
    pieces = [({"data": "fdata", "end": "fend"}[k], i, v) for k, i, v in offer.pieces()]
    msgs = [manifest] + [{"t": t, "f": i, ("d" if t == "fdata" else "h"): v}
                         for t, i, v in pieces] + [{"t": "fdone", "seq": 7}]

    class Watch:
        def listed(self, receive):
            receive.first(at["f1.bin"])
            receive.first(at["many"])       # a folder: never asked for
        landed = skipped = staticmethod(lambda *a: None)
    ch = _Ch([(0, m) for m in msgs])
    files.receive_over(ch, dest, watch=Watch())
    asked = [m for m in ch.sent if m["t"] == "fwant"]
    assert asked == ([{"t": "fwant", "f": at["f1.bin"]}] if takes else [])
    assert ch.sent[-1] == {"t": "fok"}
