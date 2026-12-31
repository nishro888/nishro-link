"""Pasting files copied on another computer (paste.py): nothing moves until
a paste. Two real nodes on this machine, linked, each able to hold a promise
- the helper that holds it on the real clipboard (paste_win, paste_tk) is
played by the test, over the same loopback channel and one-use token.

Asked for: "ctrl + c from a device and ctrl + v to other device should
work ... paste will work in explorer or related software" - and not every
copy fetched into a folder the moment the pointer arrived.
"""
import contextlib
import os
import socket
import sys
import threading
import time
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from link import clip, files, paste, protocol, standins       # noqa: E402
from link import node as node_mod                              # noqa: E402
from test_files import tree                                    # noqa: E402
from test_node_live import Pair                                # noqa: E402
from test_standins import FakeFan                              # noqa: E402

PASSWORD = "tiger-lemon-coral-radio"


class FakeHelper:
    """The helper's side of the channel: says hello with the token, writes
    down what the service tells it, pastes when the test says so. Closed as
    its test ends (helpers_closed)."""

    made = []
    # What it says it can hold (paste_win.KINDS, paste_tk.KINDS). None: it
    # says nothing, as a helper that holds only files.
    KINDS = None

    def __init__(self, port, token, hello=True, listed=None):
        """`listed` puts it where its test looks for it, before it says
        hello: the broker can hear the hello, and the test see
        broker.ready(), before launch() has returned with it. Seen on CI's
        Windows runner: a test found its list still empty (2026-12-25)."""
        self.got = []
        self.ended = False              # its process ended (paste._end)
        if listed is not None:
            listed(self)
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.settimeout(None)
        self.ch = protocol.LineChannel(self.sock)
        FakeHelper.made.append(self)
        hi = {"t": "hello", "token": token if hello else "wrong"}
        if self.KINDS is not None:
            hi["kinds"] = list(self.KINDS)
        self.ch.send(hi)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                msg = self.ch.recv()
            except OSError:
                return
            if msg is None:
                return
            self.got.append(msg)

    def terminate(self):
        """Its process ended: its end of the connection goes with it."""
        self.ended = True
        self.ch.close()

    def kinds(self):
        return [m["t"] for m in self.got]

    def offered(self):
        return [m for m in self.got if m["t"] == "offer"]

    def paste(self, seq):
        self.ch.send({"t": "paste", "seq": seq})

    def want(self, seq, index):
        """The file a paste waits on (paste_win: Explorer asks for it)."""
        self.ch.send({"t": "want", "seq": seq, "i": index})

    def released(self, seq):
        self.ch.send({"t": "released", "seq": seq})

    def gone(self, seq):
        self.ch.send({"t": "gone", "seq": seq})

    def value(self, seq):
        """Text or an image (base64) handed over for a paste of `seq`, once
        all of it has come - else None."""
        parts = [m for m in self.got if m["t"] == "value" and m["seq"] == seq]
        if not parts or len(parts) < parts[0]["n"]:
            return None
        return "".join(m["v"] for m in sorted(parts, key=lambda m: m["i"]))


@pytest.fixture(autouse=True)
def helpers_closed():
    """Every stand-in helper's channel closed as its test ends. The broker's
    end going stops its reading, but a channel's sender waits for close():
    never closed, 74 senders were left waiting after this file's tests."""
    yield
    while FakeHelper.made:
        FakeHelper.made.pop().ch.close()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """Helpers that hold only files, as FakeHelper says - from the start, as
    on Linux, on every system: on Windows a broker took its helper to hold
    text too until it said hello, and the node keeps one that does up while
    linked (Node._keep_helper) - started for that, not for what is tested."""
    monkeypatch.setattr(paste, "HELPER_KINDS", ("files",))
    yield from _pair(tmp_path)


@pytest.fixture
def ppair(tmp_path, monkeypatch):
    """The same, with helpers that hold text and images too, as the real
    ones say they do."""
    monkeypatch.setattr(FakeHelper, "KINDS", ["files", "text", "image"])
    monkeypatch.setattr(paste, "HELPER_KINDS", ("files", "text", "image"))
    yield from _pair(tmp_path)


@pytest.fixture
def spair(tmp_path, monkeypatch):
    """The member holds files from over there as stand-ins (standins.py), as
    on Linux - where the helper is not handed each file as it comes
    (STREAMS); the kernel's side is test_standins.FakeFan, as `spair.fan`."""
    monkeypatch.setattr(paste, "STREAMS", False)
    fan = FakeFan()
    for p in _pair(tmp_path, aio_standins=standins.StandIns(fan, log=lambda m: None)):
        p.fan = fan
        yield p


def _pair(tmp_path, aio_standins=None):
    p = Pair(pin=PASSWORD)
    p.hub.files_dest = lambda: str(tmp_path / "laptop" / files.FOLDER)
    p.aio.files_dest = lambda: str(tmp_path / "aio" / files.FOLDER)
    p.helpers = {}
    for node, name, who in ((p.hub, "laptop", "hub"), (p.aio, "aio", "aio")):
        staging = tmp_path / name / "staging"

        def launch(port, token, name=name):
            return FakeHelper(port, token, listed=lambda h: p.helpers.update({name: h}))
        # Its log in the node's, so a test that times out shows the broker's
        # part too (Pair.wait). One timed out on CI with nothing to show.
        node.paste = paste.PasteBroker(node, launch, lambda s=staging: str(s),
                                       log=lambda m, who=who: p.logs[who].append("paste: " + m),
                                       standins=aio_standins if who == "aio" else None)
    p.start().connected()
    try:
        yield p
    finally:
        for node in (p.hub, p.aio):
            node.paste.stop()
        p.stop()


@pytest.fixture
def src(tmp_path):
    s = tmp_path / "src"
    (s / "Album" / "inner").mkdir(parents=True)
    (s / "Album" / "inner" / "photo.jpg").write_bytes(os.urandom(200000))
    (s / "Album" / "list.txt").write_text("one\ntwo")
    (s / "letter.docx").write_bytes(os.urandom(5000))
    return s


def promised(pair, name):
    pair.wait(lambda: name in pair.helpers and pair.helpers[name].offered(),
              what=f"the promise on {name}'s clipboard")
    return pair.helpers[name]


def staged(tmp_path, name):
    top = tmp_path / name / "staging"
    return [p for p in top.iterdir()] if top.exists() else []


# ============================================================ the promise
def test_files_copied_on_the_hub_are_only_promised_when_the_pointer_comes(pair, src, tmp_path):
    pair.hub_board.copy((clip.FILES, [str(src / "Album")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the member
    helper = promised(pair, "aio")
    assert helper.offered()[0]["who"] == "laptop"
    time.sleep(1.0)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "nothing in the folder"
    assert staged(tmp_path, "aio") == [], "and nothing fetched: nobody has pasted"
    assert pair.aio_board.text != (clip.FILES,), "the real clipboard is the helper's"


def test_a_paste_on_the_member_fetches_the_hubs_copy_file_by_file(pair, src, tmp_path):
    pair.hub_board.copy((clip.FILES, [str(src / "Album"), str(src / "letter.docx")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    helper = promised(pair, "aio")
    seq = helper.offered()[0]["seq"]
    helper.paste(seq)
    pair.wait(lambda: "done" in helper.kinds(), what="the copy fetched for the paste")
    kinds = helper.kinds()
    assert kinds.index("listed") < kinds.index("landed") < kinds.index("done"), \
        "the list first, then each file as it lands"
    listed = next(m for m in helper.got if m["t"] == "listed")["items"]
    assert sorted(i["p"] for i in listed if not i["d"]) == [
        "Album/inner/photo.jpg", "Album/list.txt", "letter.docx"]
    for landed in (m for m in helper.got if m["t"] == "landed"):
        assert os.path.isfile(landed["path"]), "whole, where it says"
    tops = next(m for m in helper.got if m["t"] == "done")["tops"]
    assert tree(Path(tops[0])) == tree(src / "Album")
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "never into the folder"
    assert pair.aio.files_last["paste"] is True, "the tray says nothing of it (tray.py)"


def test_a_paste_on_the_hub_asks_the_member_for_its_copy(pair, src, tmp_path):
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    helper = promised(pair, "laptop")                  # the hub's pointer is home
    helper.paste(helper.offered()[0]["seq"])
    pair.wait(lambda: "done" in helper.kinds(), what="the member's copy, pushed for the paste")
    tops = next(m for m in helper.got if m["t"] == "done")["tops"]
    assert open(tops[0], "rb").read() == (src / "letter.docx").read_bytes()
    assert not (tmp_path / "laptop" / files.FOLDER).exists()
    assert pair.hub.files_last["paste"] is True, "the tray says nothing of it (tray.py)"


@pytest.mark.parametrize("member_pastes", [True, False])
def test_the_file_a_paste_waits_on_comes_first(pair, tmp_path, monkeypatch, member_pastes):
    """Explorer and Files copy one file at a time, in an order of their own:
    the one waited on comes next from the other computer, pulled or pushed."""
    many = tmp_path / "many"
    many.mkdir()
    for i in range(4):
        (many / f"f{i}.bin").write_bytes(os.urandom(4 * 7000))
    monkeypatch.setattr(files, "CHUNK", 7000)
    real = files.Offer.pieces

    def slowly(self, *a, **k):                  # time for the ask to arrive
        for piece in real(self, *a, **k):
            time.sleep(0.02)
            yield piece
    monkeypatch.setattr(files.Offer, "pieces", slowly)
    if member_pastes:
        pair.hub_board.copy((clip.FILES, [str(many)]))
        pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
        pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
        helper = promised(pair, "aio")
    else:
        pair.aio_board.copy((clip.FILES, [str(many)]))
        helper = promised(pair, "laptop")
    seq = helper.offered()[0]["seq"]
    helper.paste(seq)
    helper.want(seq, 4)                         # many/f3.bin: before the list, even
    pair.wait(lambda: "done" in helper.kinds(), what="the copy fetched for the paste")
    landed = [m["i"] for m in helper.got if m["t"] == "landed"]
    assert landed == [4, 1, 2, 3], "the one waited on first, then the rest"
    tops = next(m for m in helper.got if m["t"] == "done")["tops"]
    assert tree(Path(tops[0])) == tree(many)


@pytest.mark.parametrize("streams", [True, False])
def test_a_helper_that_takes_a_file_as_it_comes_is_told_how_far_it_has_come(
        pair, tmp_path, monkeypatch, streams):
    """Windows' helper hands Explorer each file while it is still coming
    (paste_win.Stream): told where it is being written and how much is
    there - on disk by then - when it begins, then every GROW_STEP bytes or
    GROW_S seconds, and never after it has landed."""
    monkeypatch.setattr(paste, "STREAMS", streams)
    big = tmp_path / "big.bin"
    big.write_bytes(os.urandom(40 * files.CHUNK + 1000))   # a last piece kept in a buffer
    seen = []
    real = files.Receive.data

    def data(self, index, text):            # what is on disk once each piece is counted
        real(self, index, text)
        path, n = self.part(index)
        seen.append((n, os.path.getsize(path)))
    monkeypatch.setattr(files.Receive, "data", data)
    pair.hub_board.copy((clip.FILES, [str(big)]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    helper = promised(pair, "aio")
    helper.paste(helper.offered()[0]["seq"])
    pair.wait(lambda: "done" in helper.kinds(), what="the copy fetched for the paste")
    assert all(n == size for n, size in seen), "counted before it was on disk"
    grew = [m for m in helper.got if m["t"] == "growing"]
    kinds = helper.kinds()
    if not streams:
        assert grew == []
        return
    assert grew and all(m["i"] == 0 and m["path"].endswith(files.PART) for m in grew)
    ns = [m["n"] for m in grew]
    assert ns == sorted(ns) and ns[0] == files.CHUNK, "from its first piece, onwards"
    assert len(grew) < 40, "not one for every piece"
    assert "progress" not in kinds, "Explorer's own window says how far"
    assert max(i for i, k in enumerate(kinds) if k == "growing") < kinds.index("landed")


# ------------------------------------------------- stand-ins (Linux)
def stand_ins_offered(pair, src, what=("Album", "letter.docx")):
    pair.hub_board.copy((clip.FILES, [str(src / n) for n in what]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the member
    helper = promised(pair, "aio")
    return helper, helper.offered()[0]


def test_on_linux_files_from_over_there_are_stand_ins_and_looking_fetches_nothing(
        spair, src, tmp_path):
    """Files reads the promise's list at every look - every folder it opens:
    a promise of the files themselves was fetched at the first look. So the
    helper hands it stand-ins, made at once: nothing comes until one is
    opened."""
    helper, offer = stand_ins_offered(spair, src)
    album, letter = (Path(p) for p in offer["tops"])
    assert (album.name, letter.name) == ("Album", "letter.docx")
    assert album.is_dir() and list(album.iterdir()) == []
    assert letter.stat().st_size == 5000, "its size, for Files' progress"
    assert letter.read_bytes() == bytes(5000)
    time.sleep(1.0)
    assert not (album.parent / paste.FETCHING).exists(), "nothing fetched: nothing opened them"
    assert "listed" not in helper.kinds()
    assert not (tmp_path / "aio" / files.FOLDER).exists()


def test_opening_a_stand_in_is_the_paste_and_the_files_come_into_them(spair, src, tmp_path):
    helper, offer = stand_ins_offered(spair, src)
    album, letter = (Path(p) for p in offer["tops"])
    fd = spair.fan.open(str(letter))                       # Files, copying it
    spair.wait(lambda: fd in spair.fan.answers, what="Files' open let through")
    assert spair.fan.answers[fd] is True
    assert letter.read_bytes() == (src / "letter.docx").read_bytes(), \
        "whole before Files read a byte of it"
    spair.wait(lambda: "done" in helper.kinds(), what="the paste done")
    assert tree(album) == tree(src / "Album")
    done = next(m for m in helper.got if m["t"] == "done")
    assert done["tops"] == offer["tops"], "the helper keeps the stand-ins it handed over"
    later = spair.fan.open(str(album))
    spair.wait(lambda: later in spair.fan.answers, what="a later open")
    assert spair.fan.answers[later] is True
    assert not (tmp_path / "aio" / files.FOLDER).exists()


def test_a_folder_pasted_shows_its_files_at_once_and_each_waits_only_for_itself(
        spair, src, tmp_path, monkeypatch):
    """Files opens the folder to copy it: let through once the list has
    come, its files there to be seen - and each file Files opens is held
    until that one has come, and asked for first. So Files' progress moves
    file by file, not only once the whole folder is in."""
    monkeypatch.setattr(files, "CHUNK", 20000)
    real = files.Offer.pieces

    def slowly(self, *a, **k):
        for piece in real(self, *a, **k):
            time.sleep(0.03)
            yield piece
    monkeypatch.setattr(files.Offer, "pieces", slowly)
    helper, offer = stand_ins_offered(spair, src)
    album, letter = (Path(p) for p in offer["tops"])
    fd = spair.fan.open(str(album))                     # Files, copying the folder
    spair.wait(lambda: fd in spair.fan.answers, what="the folder let through")
    assert spair.fan.answers[fd] is True
    assert "landed" not in helper.kinds(), "let through before its files came"
    listed, photo = album / "list.txt", album / "inner" / "photo.jpg"
    assert photo.stat().st_size == 200000
    want = spair.fan.open(str(listed))                  # the one Files copies next
    spair.wait(lambda: want in spair.fan.answers, what="list.txt let through")
    assert listed.read_bytes() == (src / "Album" / "list.txt").read_bytes()
    landed = [m["i"] for m in helper.got if m["t"] == "landed"]
    assert landed[0] == 3, "asked for first: before the photo listed before it"
    spair.wait(lambda: "done" in helper.kinds(), what="the paste done")
    assert tree(album) == tree(src / "Album")
    assert not list((album.parent / paste.FETCHING).rglob("*")), "nothing left beside"


def _slow(monkeypatch, each_s):
    """Pieces of 20000 bytes, each sent `each_s` after the last: the
    list it returns has each one's kind as it goes."""
    monkeypatch.setattr(files, "CHUNK", 20000)
    real = files.Offer.pieces
    sent = []

    def slowly(self, *a, **k):
        for piece in real(self, *a, **k):
            time.sleep(each_s)
            sent.append(piece[0])
            yield piece
    monkeypatch.setattr(files.Offer, "pieces", slowly)
    return sent


def _signs(said):
    """The paste's signs: the keyboard's, as the pointer comes over, aside."""
    return [t for t, icon in said if icon in ("paste", "warn")]


def _progress(helper, seq):
    return [m for m in list(helper.got) if m["t"] == "progress" and m["seq"] == seq]


def test_while_a_paste_of_stand_ins_comes_the_helper_is_told_how_far_for_its_window(
        spair, src, monkeypatch):
    """Files reads a whole file in one call, so its own bar cannot move
    within one (design-decisions, "Not each read held"): the helper is told
    how far the paste has come - at once, then every PROGRESS_S - and shows
    it in a window of its own, with Cancel (progress_tk; the maintainer,
    2026-12-30)."""
    (src / "big.bin").write_bytes(os.urandom(800000))
    _slow(monkeypatch, 0.05)                    # 40 pieces: about 2 s
    helper, offer = stand_ins_offered(spair, src, what=("big.bin",))
    seq = offer["seq"]
    fd = spair.fan.open(offer["tops"][0])       # Files, pasting
    spair.wait(lambda: "done" in helper.kinds(), what="the paste done", timeout=20)
    assert spair.fan.answers[fd] is True
    told = _progress(helper, seq)
    assert told[0]["n"] == 0, "at once: its window can offer Cancel before a byte comes"
    assert {(m["name"], m["of"], m["who"]) for m in told} == {("big.bin", 800000, offer["who"])}
    ns = [m["n"] for m in told]
    assert ns == sorted(ns) and len({n for n in ns if n > 0}) >= 3, ns
    assert len(told) < 40, "every PROGRESS_S, not every piece"
    kinds = helper.kinds()
    assert kinds.index("progress") < kinds.index("listed"), "before the list has come"
    assert max(i for i, k in enumerate(kinds) if k == "progress") < kinds.index("done")


def test_the_pointer_says_only_how_a_paste_went_never_how_far(spair, src, monkeypatch):
    """The sign that said how far was taken out (the maintainer, 2026-12-30:
    "please remove the pasting n% feature in cursor tail"): a slow paste has
    its window, and the pointer says only how it went."""
    (src / "big.bin").write_bytes(os.urandom(400000))
    _slow(monkeypatch, 0.05)                    # 20 pieces: about 1 s
    said = []
    spair.aio.sign = lambda text, icon, x, y: said.append((text, icon))
    helper, offer = stand_ins_offered(spair, src, what=("big.bin",))
    fd = spair.fan.open(offer["tops"][0])
    spair.wait(lambda: fd in spair.fan.answers, what="the file let through", timeout=20)
    spair.wait(lambda: _signs(said), what="the paste's sign")
    time.sleep(0.2)
    assert _signs(said) == [f"Pasted from {offer['who']}"]


def test_cancel_stops_the_paste_tells_the_sender_and_promises_the_copy_again(
        spair, src, monkeypatch):
    """Cancel, in the paste's window (the maintainer, 2026-12-30: "there
    should be way to cancel the copy"): the fetch stops at its next piece,
    the computer sending is told why, what was half-written goes, and Files,
    waiting, is let go of - refused, never handed a file of nothing. No sign:
    it was the person's own doing. The copy is promised again as a new one,
    so a paste after a Cancel brings it whole, as one after Explorer's does."""
    (src / "big.bin").write_bytes(os.urandom(1_000_000))
    sent = _slow(monkeypatch, 0.03)             # 50 pieces: about 1.5 s
    said = []
    spair.aio.sign = lambda text, icon, x, y: said.append((text, icon))
    helper, offer = stand_ins_offered(spair, src, what=("big.bin",))
    seq, big = offer["seq"], Path(offer["tops"][0])
    fd = spair.fan.open(str(big))               # Files, pasting
    spair.wait(lambda: any(m["n"] > 0 for m in _progress(helper, seq)), what="the paste going")
    helper.ch.send({"t": "cancel", "seq": seq})
    spair.wait(lambda: "failed" in helper.kinds(), what="the paste over")
    failed = next(m for m in helper.got if m["t"] == "failed")
    assert failed["seq"] == seq and failed["why"] == paste.CANCELLED
    spair.wait(lambda: fd in spair.fan.answers, what="Files let go of")
    assert spair.fan.answers[fd] is False
    assert "done" not in helper.kinds()
    spair.wait(lambda: (spair.hub.files_last or {}).get("ok") is False, what="the sender told")
    assert spair.hub.files_last["way"] == "out"
    assert spair.hub.files_last["why"] == paste.CANCELLED
    assert sent.count("data") < 40, "stopped at the next piece, not at the end of the file"
    fetching = big.parent / paste.FETCHING
    spair.wait(lambda: not [p for p in fetching.rglob("*") if p.name.endswith(files.PART)],
               what="what was half-written gone")
    late = spair.fan.open(str(big))
    spair.wait(lambda: late in spair.fan.answers, what="a later open of the old one")
    assert spair.fan.answers[late] is False, "the old stand-ins are refused for good"

    spair.wait(lambda: len(helper.offered()) == 2, what="the copy promised again")
    again = helper.offered()[1]
    assert again["seq"] != seq and again["tops"] != offer["tops"]
    fresh = Path(again["tops"][0])
    assert fresh.name == "big.bin" and fresh.stat().st_size == 1_000_000
    fd2 = spair.fan.open(str(fresh))            # pasted again
    spair.wait(lambda: fd2 in spair.fan.answers, what="the second paste", timeout=20)
    assert spair.fan.answers[fd2] is True
    assert fresh.read_bytes() == (src / "big.bin").read_bytes()
    spair.wait(lambda: _signs(said), what="the second paste's sign")
    assert _signs(said) == [f"Pasted from {offer['who']}"], "none for the Cancel"


def test_explorers_cancel_said_by_the_windows_helper_stops_the_paste_too(
        pair, src, monkeypatch):
    """On Windows the helper sees Explorer's Cancel (paste_win.Promise.stopped)
    and says `cancel`: the fetch - into staging, each file told as it comes
    (STREAMS) - stops at its next piece, the computer sending is told why,
    and the copy is promised again for the next paste."""
    monkeypatch.setattr(paste, "STREAMS", True)
    (src / "big.bin").write_bytes(os.urandom(1_000_000))
    sent = _slow(monkeypatch, 0.03)             # 50 pieces: about 1.5 s
    pair.hub_board.copy((clip.FILES, [str(src / "big.bin")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    helper = promised(pair, "aio")
    seq = helper.offered()[0]["seq"]
    helper.paste(seq)
    pair.wait(lambda: any(m["t"] == "growing" and m["n"] > 0 for m in list(helper.got)),
              what="the paste going")
    helper.ch.send({"t": "cancel", "seq": seq})
    pair.wait(lambda: "failed" in helper.kinds(), what="the paste over")
    assert next(m for m in helper.got if m["t"] == "failed")["why"] == paste.CANCELLED
    pair.wait(lambda: (pair.hub.files_last or {}).get("ok") is False, what="the sender told")
    assert pair.hub.files_last["why"] == paste.CANCELLED
    assert sent.count("data") < 40, "stopped at the next piece"
    pair.wait(lambda: len(helper.offered()) == 2, what="the copy promised again")
    again = helper.offered()[1]["seq"]
    assert again != seq
    helper.paste(again)
    pair.wait(lambda: any(m["t"] == "done" and m["seq"] == again for m in list(helper.got)),
              what="the second paste done", timeout=20)
    tops = next(m for m in helper.got if m["t"] == "done" and m["seq"] == again)["tops"]
    assert open(tops[0], "rb").read() == (src / "big.bin").read_bytes()


def test_a_cancel_with_no_paste_under_way_changes_nothing(spair, src):
    helper, offer = stand_ins_offered(spair, src, what=("letter.docx",))
    seq = offer["seq"]
    helper.ch.send({"t": "cancel", "seq": seq})             # before a paste
    time.sleep(0.3)
    fd = spair.fan.open(offer["tops"][0])
    spair.wait(lambda: "done" in helper.kinds(), what="the paste done")
    assert spair.fan.answers[fd] is True
    helper.ch.send({"t": "cancel", "seq": seq})             # once it is over
    time.sleep(0.3)
    assert "failed" not in helper.kinds() and len(helper.offered()) == 1
    later = spair.fan.open(offer["tops"][0])
    spair.wait(lambda: later in spair.fan.answers, what="a later open")
    assert spair.fan.answers[later] is True


def test_a_cancelled_paste_of_a_copy_no_longer_on_the_clipboard_is_not_promised_again(
        spair, src, monkeypatch):
    """Something newer was copied meanwhile: that is what the clipboard
    holds, and stays."""
    (src / "big.bin").write_bytes(os.urandom(1_000_000))
    _slow(monkeypatch, 0.03)
    helper, offer = stand_ins_offered(spair, src, what=("big.bin",))
    seq = offer["seq"]
    fd = spair.fan.open(offer["tops"][0])
    spair.wait(lambda: any(m["n"] > 0 for m in _progress(helper, seq)), what="the paste going")
    spair.hub_board.copy((clip.FILES, [str(src / "letter.docx")]))     # newer, over there
    spair.wait(lambda: len(helper.offered()) == 2, what="the newer copy promised")
    helper.ch.send({"t": "cancel", "seq": seq})
    spair.wait(lambda: fd in spair.fan.answers, what="Files let go of")
    assert spair.fan.answers[fd] is False
    time.sleep(0.5)
    assert len(helper.offered()) == 2, "not promised again over the newer one"
    assert spair.aio.paste._current == helper.offered()[1]["seq"]


def test_files_from_a_computer_that_says_no_items_are_promised_as_before(
        spair, src, tmp_path):
    """An older 1.x says no top-level items: its copy is promised as files,
    fetched at the first look as before - never refused."""
    spair.hub.clip.files_tops = None
    helper, offer = stand_ins_offered(spair, src, what=("letter.docx",))
    assert "tops" not in offer
    helper.paste(offer["seq"])
    spair.wait(lambda: "done" in helper.kinds(), what="the copy fetched as before")
    tops = next(m for m in helper.got if m["t"] == "done")["tops"]
    assert open(tops[0], "rb").read() == (src / "letter.docx").read_bytes()


def test_a_copy_with_an_item_named_as_the_fetchs_folder_is_promised_as_before(spair, tmp_path):
    odd = tmp_path / "odd"
    odd.mkdir()
    (odd / paste.FETCHING).write_text("mine")
    helper, offer = stand_ins_offered(spair, odd, what=(paste.FETCHING,))
    assert "tops" not in offer


def test_stand_ins_being_made_are_not_swept_by_a_paste_starting_meanwhile(
        spair, src, tmp_path, monkeypatch):
    """A paste of another copy sweeps the staging folders no copy owns: the
    stand-ins' folder is the copy's before it is made."""
    broker = spair.aio.paste
    real_make = broker.standins.make

    def make(key, dest, *a, **kw):
        paths = real_make(key, dest, *a, **kw)
        broker._sweep(Path(dest).parent)                   # another paste, starting
        return paths
    monkeypatch.setattr(broker.standins, "make", make)
    helper, offer = stand_ins_offered(spair, src)
    assert all(os.path.exists(p) for p in offer["tops"]), "Files is handed what is there"


class Writing:
    """Stands in for Node.writing_as: which threads are inside it now."""

    def __init__(self):
        self.inside = set()

    def __call__(self):
        @contextlib.contextmanager
        def ctx():
            me = threading.get_ident()
            self.inside.add(me)
            try:
                yield
            finally:
                self.inside.discard(me)
        return ctx()


def test_what_a_paste_fetches_is_made_as_the_person(pair, src, tmp_path, monkeypatch):
    """The staging folder and everything fetched into it are made with the
    person's rights (userdirs.writing_as_person): on Linux the service is
    root, and the folder is in the person's own home - root's files there
    were the person's to look at but not to remove."""
    writing = Writing()
    pair.aio.writing_as = writing
    staging = str(tmp_path / "aio" / "staging")
    made = []
    real_mkdir = Path.mkdir

    def mkdir(self, *a, **kw):
        if str(self).startswith(staging):
            made.append(("folder", threading.get_ident() in writing.inside))
        return real_mkdir(self, *a, **kw)

    def opened(path, mode="r", *a, **kw):
        if "w" in mode and str(path).startswith(staging):
            made.append(("file", threading.get_ident() in writing.inside))
        return open(path, mode, *a, **kw)
    monkeypatch.setattr(Path, "mkdir", mkdir)
    monkeypatch.setattr(files, "open", opened, raising=False)
    pair.hub_board.copy((clip.FILES, [str(src / "Album"), str(src / "letter.docx")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    helper = promised(pair, "aio")
    helper.paste(helper.offered()[0]["seq"])
    pair.wait(lambda: "done" in helper.kinds(), what="the copy fetched for the paste")
    assert ("folder", True) in made and ("file", True) in made
    assert all(inside for _, inside in made), f"made as root: {made}"


def test_pasted_again_it_is_all_there_at_once(pair, src, tmp_path):
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    helper = promised(pair, "laptop")
    seq = helper.offered()[0]["seq"]
    helper.paste(seq)
    pair.wait(lambda: "done" in helper.kinds(), what="the first paste")
    first = len(helper.got)
    helper.paste(seq)
    pair.wait(lambda: helper.kinds()[first:].count("done") == 1, what="the second paste")
    assert helper.kinds()[first:] == ["listed", "landed", "done"], \
        "told again from what is staged - not fetched again"


def test_the_staged_copy_goes_only_once_nothing_holds_the_promise(pair, src, tmp_path):
    """Something else copied takes the clipboard, but a paste may still be
    taking files from the staging folder: it goes when the helper says
    nothing holds the promise any more."""
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    helper = promised(pair, "laptop")
    seq = helper.offered()[0]["seq"]
    helper.paste(seq)
    pair.wait(lambda: "done" in helper.kinds(), what="the paste")
    assert staged(tmp_path, "laptop")
    helper.released(seq)
    pair.wait(lambda: not pair.hub.paste.owned(), what="the clipboard no longer ours")
    time.sleep(0.3)
    assert staged(tmp_path, "laptop"), "a paste may still be taking from it"
    helper.gone(seq)
    pair.wait(lambda: staged(tmp_path, "laptop") == [], what="the staging folder gone")


def test_a_new_copy_leaves_a_paste_of_the_last_one_alone(pair, src, tmp_path):
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    helper = promised(pair, "laptop")
    first = helper.offered()[0]["seq"]
    helper.paste(first)
    pair.wait(lambda: "done" in helper.kinds(), what="the paste")
    pair.aio_board.copy((clip.FILES, [str(src / "Album")]))
    pair.wait(lambda: len(helper.offered()) == 2, what="the newer copy promised")
    assert helper.offered()[1]["seq"] != first
    assert len(staged(tmp_path, "laptop")) == 1, "the first copy's files are still there"
    told = len(helper.got)
    helper.paste(first)                     # the paste of the first, still running
    pair.wait(lambda: helper.kinds()[told:].count("done") == 1, what="the first copy, again")
    helper.gone(first)
    pair.wait(lambda: staged(tmp_path, "laptop") == [], what="its staging folder gone")
    assert pair.hub.paste.owned(), "the newer promise is still on the clipboard"


class FetchesNothing:
    """A node that only notes what a paste asked it to fetch."""

    def __init__(self):
        self.targets = []
        self.asked = []                 # text and images a paste asked for

    def files_fetch(self, msg, target):
        self.targets.append(target)

    def clip_ask(self, offer):
        self.asked.append(offer)


@pytest.fixture
def lone(tmp_path):
    """A broker, its helper and the node it asks, with nothing on the network."""
    node, helpers = FetchesNothing(), []

    def launch(port, token):
        return FakeHelper(port, token, listed=helpers.append)
    broker = paste.PasteBroker(node, launch, lambda: str(tmp_path / "staging"),
                               log=lambda m: None)
    try:
        assert offer_up(broker, {"seq": 5, "origin": "aio", "bytes": 1}) is True
        yield broker, node, helpers[0]
    finally:
        broker.stop()


def offer_up(broker, msg, timeout=5.0):
    """offer() until a helper is up to take it, as the clipboard does each
    tick: with none up it starts one, in the background, and says LATER."""
    end = time.monotonic() + timeout
    while True:
        got = broker.offer(msg)
        if got != paste.LATER or time.monotonic() > end:
            return got
        time.sleep(0.02)


def wait_for(cond, what, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.02)
    pytest.fail(f"timed out waiting for {what}")


def test_a_fetch_nothing_wants_any_more_is_stopped_and_its_folder_goes(lone):
    """The paste was stopped and something else copied: the rest of the copy
    is not fetched, and its staging folder goes when the fetch ends."""
    broker, node, helper = lone
    helper.paste(5)
    wait_for(lambda: node.targets, "the fetch to start")
    target = node.targets[0]
    item = {"path": str(Path(target.dest) / "big.iso"), "size": 9, "dir": False}
    target.listed(type("Receive", (), {"items": [item]})())
    wait_for(lambda: "listed" in helper.kinds(), "the helper told the list")
    helper.released(5)
    helper.gone(5)
    wait_for(lambda: not broker.owned(), "the promise let go of")
    time.sleep(0.2)
    assert Path(target.dest).exists(), "kept while the fetch is still writing into it"
    with pytest.raises(files.FilesError, match="stopped"):
        target.landed(0, item["path"])
    target.failed("the paste was stopped")
    assert not Path(target.dest).exists()


def test_staging_folders_left_behind_go_before_a_new_one_is_made(lone, tmp_path):
    broker, node, helper = lone
    dead = tmp_path / "staging" / "0bad-3"
    dead.mkdir(parents=True)
    (dead / "half.bin").write_bytes(b"x" * 10)
    helper.paste(5)
    wait_for(lambda: node.targets, "the fetch to start")
    assert not dead.exists()
    assert Path(node.targets[0].dest).is_dir()


def test_while_the_promise_is_held_the_clipboard_is_not_read(pair, src):
    """Reading our own promise would be reading ourselves - and on Linux it
    would start the fetch."""
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    promised(pair, "laptop")
    reads = []
    pair.hub.clip._read = lambda: reads.append(1) or ""
    assert pair.hub.clip.poll(force=True) == []
    assert reads == []


def test_with_a_helper_that_cannot_start_files_wait_for_it(tmp_path, src, monkeypatch):
    """No helper can start - nobody signed in yet, or it fails: the copy is
    not fetched into the folder, as it was until 1.2 ("shouldn't start
    copying unless user [does] it"; to a helper that cannot start, "wait" -
    the maintainer, 2026-12-29). Once one can, the copy is promised."""
    monkeypatch.setattr(paste, "REVIVE_S", 0.1)
    p = Pair(pin=PASSWORD)
    p.aio.files_dest = lambda: str(tmp_path / "aio" / files.FOLDER)
    can, made = [], []

    def launch(port, token):
        if not can:
            return None
        return FakeHelper(port, token, listed=made.append)
    p.aio.paste = paste.PasteBroker(p.aio, launch, lambda: str(tmp_path / "staging"),
                                    log=lambda m: p.logs["aio"].append("paste: " + m))
    p.start().connected()
    try:
        p.hub_board.copy((clip.FILES, [str(src / "letter.docx")]))
        p.wait(lambda: p.aio.clip._files_waiting, what="the copy announced")
        p.hub_cap.sink.on_pointer(0, 384, -5, 0)
        p.wait(lambda: any("wait for the paste helper" in m for m in p.logs["aio"]),
               what="the copy waiting")
        time.sleep(1.0)
        dest = tmp_path / "aio" / files.FOLDER
        assert not dest.exists(), "fetched with nobody pasting"
        assert sum("wait for the paste helper" in m for m in p.logs["aio"]) == 1, \
            "said once, not each tick"
        can.append(True)                        # somebody signs in
        p.aio.paste.revive()
        p.wait(lambda: made and made[0].offered(), what="the promise, once a helper is up")
        assert not dest.exists()
    finally:
        p.aio.paste.stop()
        p.stop()


def test_a_file_gone_before_its_turn_is_told_to_the_paste(pair, src, monkeypatch):
    """Not left to wait: Explorer would wait hours for a file that never
    lands. The helper hears that it will not come, and why."""
    real = files.Offer.fresh

    def fresh(self):
        now = real(self)
        (src / "Album" / "list.txt").unlink()              # listed, then gone
        return now
    monkeypatch.setattr(files.Offer, "fresh", fresh)
    pair.hub_board.copy((clip.FILES, [str(src / "Album")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    helper = promised(pair, "aio")
    helper.paste(helper.offered()[0]["seq"])
    pair.wait(lambda: "done" in helper.kinds(), what="the copy fetched for the paste")
    listed = next(m for m in helper.got if m["t"] == "listed")["items"]
    skipped = [m for m in helper.got if m["t"] == "skipped"]
    assert [(listed[m["i"]]["p"], m["why"]) for m in skipped] == [("Album/list.txt", "gone")]
    assert helper.kinds().index("skipped") < helper.kinds().index("done")


def test_a_copy_the_other_side_never_sends_fails_the_paste(pair, src, monkeypatch):
    monkeypatch.setattr(paste, "LISTED_S", 1.0)
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    helper = promised(pair, "laptop")
    seq = helper.offered()[0]["seq"]
    pair.aio.file_offers.clear()                         # the member forgets it
    helper.paste(seq)
    pair.wait(lambda: "failed" in helper.kinds(), what="the paste to fail", timeout=10)


def test_a_helper_without_the_token_is_not_listened_to(tmp_path, monkeypatch):
    """Given up after HELLO_S - shortened here: at its real 15 s this was
    the slowest test in every CI run (#57's report) - and never taken for a
    helper: the copy goes on waiting for one."""
    monkeypatch.setattr(paste, "HELLO_S", 0.5)
    said = []
    broker = paste.PasteBroker(None, lambda port, token: FakeHelper(port, token, hello=False),
                               lambda: str(tmp_path), log=said.append)
    try:
        assert broker.offer({"seq": 1, "origin": "aio"}) == paste.LATER
        wait_for(lambda: any("did not start" in m for m in said), "given up on")
        assert broker.offer({"seq": 1, "origin": "aio"}) == paste.LATER
        assert not broker.ready()
    finally:
        broker.stop()


def test_the_broker_knows_what_each_systems_helper_holds():
    """Before one is up: text on Linux is asked for at once, not after a
    helper has started only to say it holds files."""
    from link import paste_tk
    assert paste.HELPER_KINDS == (("files", "text", "image") if sys.platform == "win32"
                                  else paste_tk.KINDS)
    assert paste_tk.KINDS == ("files",)
    src_win = (Path(paste.__file__).parent / "paste_win.py").read_text(encoding="utf-8")
    assert 'KINDS = ("files", "text", "image")' in src_win


def test_the_broker_says_whether_its_helper_holds_text_too(tmp_path, monkeypatch):
    """Before one is up, as this system's does; once up, as it says."""
    monkeypatch.setattr(FakeHelper, "KINDS", None)                  # files only
    for kinds, holds in ((("files", "text", "image"), True), (("files",), False)):
        monkeypatch.setattr(paste, "HELPER_KINDS", kinds)
        broker = paste.PasteBroker(None, lambda port, token: FakeHelper(port, token),
                                   lambda: str(tmp_path), log=lambda m: None)
        try:
            assert broker.holds_values() is holds
            broker.keep(True)
            wait_for(broker.ready, "the helper")
            assert broker.holds_values() is False, "it said it holds files only"
        finally:
            broker.stop()


def test_a_kind_the_helper_cannot_hold_is_refused_before_any_start(tmp_path, monkeypatch):
    monkeypatch.setattr(paste, "HELPER_KINDS", ("files",))           # as on Linux
    starts = []
    broker = paste.PasteBroker(None, lambda port, token: starts.append(1),
                               lambda: str(tmp_path), log=lambda m: None)
    try:
        assert broker.offer({"seq": 1, "origin": "aio", "formats": ["text"]}) is False
        time.sleep(0.2)
        assert starts == [], "started a helper for a kind it cannot hold"
    finally:
        broker.stop()


def test_a_copy_never_waits_for_a_helper_to_start(tmp_path, monkeypatch):
    """The clipboard's thread asks: a start may take HELLO_S, and one that
    cannot start - the login screen, a helper that fails - held that thread
    15 s for each copy from over there, and every other copy and paste with
    it. Now the start is in the background, one at a time."""
    monkeypatch.setattr(paste, "HELLO_S", 1.0)
    starts = []

    def launch(port, token):
        starts.append(time.monotonic())
        return FakeHelper(port, token, hello=False)   # says nothing a helper would
    broker = paste.PasteBroker(None, launch, lambda: str(tmp_path), log=lambda m: None)
    try:
        for i in range(10):
            t0 = time.monotonic()
            assert broker.offer({"seq": 1, "origin": "aio"}) == paste.LATER
            assert time.monotonic() - t0 < 0.1, "waited for the helper"
            time.sleep(0.02)
        assert len(starts) == 1, "one start at a time, not one a tick"
    finally:
        broker.stop()


def test_after_a_start_that_failed_the_next_waits_longer(tmp_path, monkeypatch):
    """Offered each tick, a copy must not start a helper each tick: the
    tries wait twice as long each time (as for a helper kept up)."""
    monkeypatch.setattr(paste, "REVIVE_S", 0.2)
    starts = []

    def launch(port, token):
        starts.append(time.monotonic())
        return None                                   # nobody at the screen
    broker = paste.PasteBroker(None, launch, lambda: str(tmp_path), log=lambda m: None)
    broker.keep(False)                                # lite: no tries of its own
    try:
        end = time.monotonic() + 1.6
        while time.monotonic() < end:
            assert broker.offer({"seq": 1, "origin": "aio"}) == paste.LATER
            time.sleep(0.02)
        assert 3 <= len(starts) <= 4, starts          # at 0, 0.2, 0.6, 1.4 s
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        assert all(g2 > g1 * 1.5 for g1, g2 in zip(gaps, gaps[1:])), gaps
    finally:
        broker.stop()


def test_what_the_helper_has_to_say_goes_into_the_services_log(tmp_path):
    """On Windows the helper runs in the person's session with no output
    kept (winsvc.start_as_person): what it has to say - a copy it could not
    put on the clipboard, and why - comes over its channel. As one line, not
    too long: it cannot write lines of its own into the log."""
    said, helpers = [], []

    def launch(port, token):
        return FakeHelper(port, token, listed=helpers.append)
    broker = paste.PasteBroker(FetchesNothing(), launch, lambda: str(tmp_path / "staging"),
                               log=said.append)
    try:
        assert offer_up(broker, {"seq": 3, "origin": "aio", "bytes": 1}) is True
        helpers[0].ch.send({"t": "log", "msg": "the files aio copied could not be put on\n"
                                                "the clipboard" + " (and more)" * 100})
        wait_for(lambda: any("could not be put" in m for m in said), "the helper's word")
        line = next(m for m in said if "could not be put" in m)
        assert line.startswith("clipboard: the files aio copied could not be put on the "
                               "clipboard (and more)")
        assert "\n" not in line and len(line) <= len("clipboard: ") + 400
        assert broker.owned(), "and nothing else changes: the promise is still there"
    finally:
        broker.stop()


# ================================================ dragging over the edge
# One drag is one press of the left button; it ends when that button comes
# up, however it does, and nothing of it outlives the release (Node.
# _drag_follows). The pads here are the test's: they say "up", what is
# dragged and what was dropped when the test says so, numbered as the
# service numbered their showing.
def pads(helper):
    return [m["on"] for m in helper.got if m["t"] == "pad"]


def pads_said(helper):
    return [m for m in helper.got if m["t"] == "pad"]


def pad_spots(helper):
    return [m.get("at") for m in helper.got if m["t"] == "pad" and m["on"]]


def up(helper):
    """The pad says it is up - the latest showing asked for. Its number."""
    gen = [m for m in helper.got if m["t"] == "pad" and m["on"]][-1]["gen"]
    helper.ch.send({"t": "pad_up", "gen": gen})
    return gen


def say(helper, t, paths=(), gen=None):
    msg = {"t": t, "paths": [str(p) for p in paths]}
    if gen is not None:
        msg["gen"] = gen
    helper.ch.send(msg)


def pictures(helper):
    return [m.get("info") for m in helper.got if m["t"] == "picture"]


def told_where(helper):
    return [(m["x"], m["y"]) for m in helper.got if m["t"] == "picture_at"]


def linux_member(pair):
    """The aio as on Linux: its pad cannot find the pointer."""
    pair.aio.pad_pins = True
    pair.aio.paste._helper()
    pair.hub.paste._helper()
    return pair.helpers["aio"]


def aio_drives(pair):
    pair.aio_cap.sink.on_pointer(500, 500, 20, 0)
    pair.wait(lambda: pair.aio_core.holds(), what="the aio driving")


def linux_drag_over(pair, pad, paths=()):
    """The aio's own mouse drags in Files over the edge: it waits there for
    its pad, the pad says it is up (and what is dragged), and it goes over.
    The showing's number."""
    pair.aio_cap.sink.on_button("left", True)              # pressed in Files, here
    pair.aio_cap.sink.on_motion(5000, 0)                    # to the edge: kept there
    pair.wait(lambda: pads(pad) and pads(pad)[-1] is True, what="the aio's pad up")
    gen = up(pad)
    if paths:
        say(pad, "dragging", paths, gen)
    pair.wait(lambda: not pair.aio_core.crossing_held, what="the drag let go over")
    pair.aio_cap.sink.on_motion(30, 0)                      # over to the laptop
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="the drag over the edge")
    return gen


def test_the_pad_is_up_only_while_a_held_button_is_over_there(pair):
    """The drop pad (paste_win) must catch a drag that crosses - and never
    one that stays on this screen."""
    pair.hub.paste._helper()                       # started at once, as the program does
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)      # held here: nothing yet
    time.sleep(0.3)
    assert pads(helper) == []
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)    # over to the aio, still held
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    pair.hub_cap.sink.on_button("left", False)
    pair.wait(lambda: pads(helper) == [True, False], what="the pad down")


def test_the_pad_starts_a_helper_that_could_not_start_before(tmp_path, monkeypatch):
    """After a restart the service starts before anyone signs in, and the
    helper cannot; a drag later must still find a pad. The pad starts one -
    once, not at every movement of the pointer."""
    monkeypatch.setattr(paste, "RETRY_S", 0.3)
    launched, helpers = [], []

    def launch(port, token):
        launched.append(1)
        if len(launched) == 1:
            return None                         # nobody signed in yet
        return FakeHelper(port, token, listed=helpers.append)
    broker = paste.PasteBroker(None, launch, lambda: str(tmp_path), log=lambda m: None)
    try:
        broker.ensure()                         # with the service
        wait_for(lambda: len(launched) == 1, "the start with the service")
        time.sleep(0.1)
        assert broker._ch is None and not broker.ready()
        broker.pad(True)                        # a drag, later
        broker.pad(True)
        wait_for(lambda: broker._ch is not None, "a helper started by the pad")
        assert len(launched) == 2, "one start, not one a movement"
        assert broker.ready()
        broker.pad(True, gen=7)
        wait_for(lambda: pads(helpers[0]) == [True], "the pad up")
        assert pads_said(helpers[0])[0]["gen"] == 7, "the showing numbered"
    finally:
        broker.stop()


def test_files_dropped_over_there_go_to_its_folder(pair, src, tmp_path):
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    gen = up(helper)
    dragged = [str(src / "Album"), str(src / "letter.docx")]
    say(helper, "dragging", dragged, gen)
    pair.wait(lambda: pair.hub.dragging == dragged, what="the hub to know the drag")
    pair.wait(lambda: pair.hub._pad_ready_gen == gen, what="the pad's word heard")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)     # let go, over there
    assert ("button", "left", False) in pair.hub_inj.calls, \
        "the release played at home too, so the drag there ends on the pad"
    say(helper, "dropped", dragged, gen)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists() and (dest / "Album").exists(),
              what="the dropped files in the aio's folder")
    assert tree(dest / "Album") == tree(src / "Album")
    assert pair.aio_board.text != (clip.FILES,), "not onto its clipboard"


def test_a_release_before_the_pad_is_up_waits_for_it(pair):
    """Let go of the moment it crossed: played at home only once the pad
    is up - before, it would drop the files on whatever is under the
    pointer here, and Windows moves files dropped in a folder there."""
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    pair.wait(lambda: pads(helper) == [True], what="the pad asked up")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)     # at once
    pair.hub_cap.sink.on_motion(40, 0)             # and on, over there
    time.sleep(0.3)
    assert ("button", "left", False) not in pair.hub_inj.calls, "not before the pad is up"
    up(helper)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls,
              what="played onto the pad once it is up")


def test_a_button_held_here_never_stays_down_here(pair):
    """Held on the desktop here (a selection, a window's edge - no files) and
    let go of over there: the desktop here is let go of too, once the pad
    is up, or the button stayed down here until the next click."""
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    up(helper)
    pair.wait(lambda: pair.hub._pad_ready_gen > 0, what="the pad's word heard")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)     # no drag of files ever said
    assert ("button", "left", False) in pair.hub_inj.calls


def test_with_no_pad_a_drag_is_stopped_before_its_button_is_let_go(pair, monkeypatch):
    """No pad came: Esc first - the drag stopped, as Esc stops it - and only
    then the release, which drops nothing anywhere."""
    monkeypatch.setattr(node_mod, "PAD_WAIT_S", 0.3)
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    pair.wait(lambda: pads(helper) == [True], what="the pad asked up")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)     # and the pad never says it is up
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls, timeout=3,
              what="the release, after a while")
    calls = pair.hub_inj.calls
    first = calls.index(("button", "left", False))
    assert calls[:first][-2:] == [("key", node_mod.KEY_ESC, 1),
                                  ("key", node_mod.KEY_ESC, 0)], "Esc just before it"
    up(helper)                                     # late: nothing played twice
    time.sleep(0.3)
    assert calls.count(("button", "left", False)) == 1


def test_a_click_made_over_there_raises_no_pad_here(pair):
    """A press sent to the other computer is that computer's: no drag can
    begin here with it. Every click the aio's mouse made on the laptop used
    to raise the aio's pad and leave its mouse with its desktop."""
    pad = linux_member(pair)
    there = pair.helpers["laptop"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop, no button
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)              # a click in a window there
    pair.aio_cap.sink.on_motion(20, 0)
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls,
              what="the click played on the laptop")
    pair.hub_cap.sink.on_pointer(600, 300, 30, 0)          # and the laptop's own mouse
    pair.wait(lambda: pair.hub_core.holds(), what="the laptop driving")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the aio
    pair.wait(lambda: pair.hub_core.cursor_is_remote(), what="the pointer on the aio")
    pair.hub_cap.sink.on_button("left", True)              # a click there
    pair.hub_cap.sink.on_button("left", False)
    time.sleep(0.3)
    assert pads(pad) == [] and pads(there) == [], "no pad on either"
    assert not getattr(pair.aio_cap, "mice_open", []), "the aio's mouse never left with its desktop"


def test_a_drag_on_the_hub_made_by_the_members_mouse_is_dropped_on_the_member(
        pair, src, tmp_path):
    """The aio's mouse drives the laptop, drags files in Explorer there and
    brings them home over the edge. The laptop's pad catches them where its
    pointer was left (nothing parks it - its own mouse is still); the aio
    pictures them following its own pointer; letting go there sends the
    release to the laptop, where the button is held, and the drop puts them
    in the aio's folder. Reported: "after the cursor entered aio, nothing
    happens, releasing left button nothing happens"."""
    pair.hub.paste._helper()
    pair.aio.paste._helper()
    pad, there = pair.helpers["laptop"], pair.helpers["aio"]
    pair.aio.picture, pair.aio.picture_at = pair.aio.paste.picture, pair.aio.paste.picture_at
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)              # pressed in Explorer there
    pair.wait(lambda: pair.hub_core.pressed_here_for_another("left"),
              what="the button held on the laptop")
    time.sleep(0.2)
    assert pads(pad) == [], "a drag on the laptop's own screen is left alone"
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home to the aio, still held
    pair.wait(lambda: pads(pad) == [True], what="the laptop's pad up")
    assert pad_spots(pad) == ["pointer"], "where its pointer was left, not parked"
    gen = up(pad)
    dragged = [str(src / "letter.docx")]
    say(pad, "dragging", dragged, gen)
    pair.wait(lambda: pictures(there), what="the picture on the aio")
    pair.aio_cap.sink.on_pointer(300, 200, -3, 0)          # the aio's own mouse moves it
    pair.wait(lambda: (300, 200) in told_where(there), what="the picture following it")
    pair.hub_inj.calls.clear()
    pair.aio_cap.sink.on_button("left", False)             # let go, on the aio
    pair.wait(lambda: pictures(there)[-1] is None, what="the picture gone with the button")
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls,
              what="the release played on the laptop, over its pad")
    pair.wait(lambda: pads(pad)[-1] is False, what="the pad down after it")
    assert pads_said(pad)[-1]["linger"] is True
    say(pad, "dropped", dragged, gen)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the file in the aio's folder")
    assert (dest / "letter.docx").read_bytes() == (src / "letter.docx").read_bytes()


def test_the_drivers_release_waits_for_the_pad_and_lands_on_it(pair, src, tmp_path):
    """The laptop drives the aio, drags in Files there, brings it home and
    lets go at once - before the aio's pad is up. The release is played on
    the aio only once it is, and onto it: the pointer put on the pad first."""
    pad = linux_member(pair)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # the laptop's mouse, over to the aio
    pair.wait(lambda: not pair.aio_core.cursor_is_remote(), what="the pointer on the aio")
    pair.hub_cap.sink.on_button("left", True)              # pressed in Files there
    pair.wait(lambda: pair.aio_core.pressed_here_for_another("left"),
              what="the button held on the aio")
    pair.hub_cap.sink.on_motion(5000, 0)                    # home to the laptop, held
    pair.wait(lambda: pads(pad) == [True], what="the aio's pad up")
    assert pad_spots(pad) == ["pointer"]
    pair.aio_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)             # let go, at once
    pair.wait(lambda: not pair.aio_core.pressed_here_for_another("left"),
              what="the release on the aio")
    time.sleep(0.2)
    assert ("button", "left", False) not in pair.aio_inj.calls, "not before the pad is up"
    gen = up(pad)
    pair.wait(lambda: ("button", "left", False) in pair.aio_inj.calls,
              what="the release played once the pad is up")
    shown = pads_said(pad)[0]
    calls = pair.aio_inj.calls
    i = calls.index(("button", "left", False))
    assert calls[i - 2:i] == [("move_abs", shown["x"], shown["y"] + 1),
                              ("move_abs", shown["x"], shown["y"])], "onto the pad first"
    say(pad, "dropped", [src / "letter.docx"], gen)
    dest = tmp_path / "laptop" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the file in the laptop's folder")


def test_a_drag_abandoned_by_a_handover_lands_nowhere(pair, src, tmp_path):
    """The aio's mouse brings a drag from the laptop home; then the laptop's
    own touchpad takes control back. The button held for the aio is let go
    of on the laptop - onto its pad, which waits for it - and the drop that
    makes is not sent: nobody let go of anything."""
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)
    pair.wait(lambda: pair.hub_core.pressed_here_for_another("left"), what="held there")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home to the aio, held
    pair.wait(lambda: pads(pad) == [True], what="the laptop's pad up")
    gen = up(pad)
    say(pad, "dragging", [src / "letter.docx"], gen)
    pair.wait(lambda: pair.hub._pad_ready_gen == gen, what="the pad's word heard")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_pointer(600, 300, 30, 0)          # the laptop's own touchpad
    pair.wait(lambda: pair.hub_core.holds(), what="control back on the laptop")
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls, what="let go of")
    pair.wait(lambda: pads(pad)[-1] is False, what="the pad told to go")
    assert pads_said(pad)[-1]["linger"] is True, "after a moment: the release lands on it"
    say(pad, "dropped", [src / "letter.docx"], gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "abandoned, not sent"


def test_a_handover_before_the_pad_is_up_still_lets_go_onto_it(pair, src, tmp_path):
    """Control taken back before the pad had said it is up: the button is
    still let go of only onto the pad - the pointer has come home, but what
    is under it there may be a folder - and nothing is sent."""
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)
    pair.wait(lambda: pair.hub_core.pressed_here_for_another("left"), what="held there")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home to the aio, held
    pair.wait(lambda: pads(pad) == [True], what="the laptop's pad asked up")
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_pointer(600, 300, 30, 0)          # the laptop's own touchpad
    pair.wait(lambda: pair.hub_core.holds(), what="control back on the laptop")
    time.sleep(0.2)
    assert ("button", "left", False) not in pair.hub_inj.calls, "not before the pad is up"
    gen = up(pad)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls, what="let go onto it")
    say(pad, "dropped", [src / "letter.docx"], gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "abandoned, not sent"


def test_a_picture_is_told_only_after_the_pointer_has_arrived(pair, src):
    """What is dragged known before it goes over: the picture is told in the
    same breath as the crossing - and must not reach the laptop first, which
    would take it for a picture of a pointer that is not there."""
    pad = linux_member(pair)
    seen = []
    pair.hub.picture = lambda info: seen.append((bool(info), pair.hub_core.cursor_is_remote()))
    aio_drives(pair)
    linux_drag_over(pair, pad, [src / "letter.docx"])
    pair.wait(lambda: seen, what="the picture on the laptop")
    assert seen[0] == (True, False), "the pointer there first, then its picture"


def test_a_drag_from_the_linux_members_own_screen_is_dropped_on_the_hub(pair, src, tmp_path):
    """Files dragged in Files on the aio with its own mouse, over the edge,
    let go of on the laptop. Taken as it went over, the aio's mouse never
    let the desktop see the button come up, and the drag stayed stuck there
    ("dragging works from win to linux but not in reverse"). Now the drag
    waits at the edge until its pad is up there; over the edge the pointer
    is held on the pad with the mice left with the desktop - opened before
    the keyboard is taken, never between - the release drops the files on
    the pad, and they go to the laptop's folder."""
    pad = linux_member(pair)
    shown = []
    pair.hub.picture = shown.append
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)              # pressed in Files, here
    pair.aio_cap.sink.on_motion(5000, 0)                    # to the edge
    pair.wait(lambda: pads(pad) == [True], what="the aio's pad up")
    asked = pads_said(pad)[0]
    assert asked["at"] == "parked"
    assert 120 <= asked["x"] <= 1920 - 121 and 120 <= asked["y"] <= 1080 - 121, \
        "where the pointer left, off the edges"
    pair.aio_cap.sink.on_motion(30, 0)
    time.sleep(0.2)
    assert not pair.aio_core.cursor_is_remote(), "kept at the edge until its pad is up"
    assert not getattr(pair.aio_cap, "mice_open", [])
    gen = up(pad)
    dragged = [str(src / "letter.docx")]
    say(pad, "dragging", dragged, gen)
    pair.wait(lambda: not pair.aio_core.crossing_held, what="free to go over")
    pair.aio_cap.events.clear()
    pair.aio_inj.calls.clear()
    pair.aio_cap.sink.on_motion(30, 0)                      # over to the laptop
    pair.wait(lambda: getattr(pair.aio_cap, "mice_open", []) == [True],
              what="the mice left with the desktop")
    assert pair.aio_cap.events[:2] == [("open", True), ("suppress", True, True)], \
        "the mice opened before anything was taken"
    spot = (asked["x"], asked["y"])
    assert [c for c in pair.aio_inj.calls if c[0] == "move_abs"][:2] == \
        [("move_abs", spot[0], spot[1] + 1), ("move_abs", spot[0], spot[1])], "put on the pad"
    pair.wait(lambda: shown and shown[-1], what="the picture on the laptop")
    pair.aio_inj.calls.clear()
    pair.aio_cap.sink.on_motion(30, -10)                    # moving over there...
    pair.aio_cap.sink.on_motion(30, -10)
    held = [c for c in pair.aio_inj.calls if c[0] == "move_abs"]
    assert len(held) == 2 and held[0] != held[1] and \
        set(held) == {("move_abs", spot[0], spot[1] + 1), ("move_abs", spot[0], spot[1])}, \
        "...and the pointer here held on the pad, a pixel apart each time"
    pair.aio_inj.calls.clear()
    pair.aio_cap.sink.on_button("left", False)             # let go, over there
    pair.wait(lambda: pair.aio_cap.mice_open == [True, False], what="the mice taken again")
    pair.wait(lambda: pads(pad) == [True, False], what="the pad told to go")
    assert pads_said(pad)[-1]["linger"] is True, "down after a moment: the drop is still to come"
    assert ("button", "left", False) not in pair.aio_inj.calls, \
        "the desktop saw that release itself"
    pair.wait(lambda: shown[-1] is None, what="the picture gone with the button")
    say(pad, "dropped", dragged, gen)
    dest = tmp_path / "laptop" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the file in the laptop's folder")
    assert (dest / "letter.docx").read_bytes() == (src / "letter.docx").read_bytes()


def test_the_picture_goes_the_moment_the_button_comes_up(pair, src):
    """Reported: "i released mouse button still while hovering on laptop it
    showed the dragging scene!" The picture waited for the pad to say the
    drag was over - and a pad gone first never said it. Now it goes with the
    button, whatever the pad says or does not."""
    pad = linux_member(pair)
    shown = []
    pair.hub.picture = shown.append
    pair.hub._picture_gone = lambda who: None   # the laptop's own safety nets: tested apart
    aio_drives(pair)
    linux_drag_over(pair, pad, [src / "letter.docx"])
    pair.wait(lambda: shown and shown[-1], what="the picture on the laptop")
    pair.aio_cap.sink.on_button("left", False)             # and the pad says nothing at all
    pair.wait(lambda: shown[-1] is None, what="the picture gone with the button")


def test_over_home_and_over_again_is_one_drag_until_the_button_comes_up(
        pair, src, tmp_path):
    """The drag reported stuck: over to the laptop, back home without
    letting go, over again, let go there. The pad goes at once at home, a
    new showing comes the second time - the first one's late word is not
    news - the picture goes with the button, and the drop reaches the
    laptop."""
    pad = linux_member(pair)
    shown = []
    pair.hub.picture = shown.append
    letter = [src / "letter.docx"]
    aio_drives(pair)
    first = linux_drag_over(pair, pad, letter)
    pair.wait(lambda: shown and shown[-1], what="the picture on the laptop")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home, still held
    pair.wait(lambda: pads(pad) == [True, False] and shown[-1] is None,
              what="pad and picture gone at home")
    assert pads_said(pad)[-1]["linger"] is False, "at once: the drop may be meant for here"
    assert pair.aio_core.crossing_held, "kept here again until a pad is up"
    pair.aio_cap.sink.on_motion(5000, 0)                    # out again: waits at the edge
    pair.wait(lambda: pads(pad) == [True, False, True], what="a second showing")
    second = pads_said(pad)[-1]["gen"]
    assert second != first
    assert pair.aio.dragging == [str(letter[0])], "still the same drag: what it is is known"
    say(pad, "dragging", [src / "Album"], first)           # the first showing's, late
    time.sleep(0.2)
    assert pair.aio.dragging == [str(letter[0])], "an older showing's word is not news"
    assert up(pad) == second
    say(pad, "dragging", letter, second)
    pair.wait(lambda: not pair.aio_core.crossing_held, what="free to go over")
    pair.aio_cap.sink.on_motion(30, 0)                      # over again
    pair.wait(lambda: shown[-1] is not None, what="the picture back")
    pair.aio_cap.sink.on_button("left", False)             # let go there
    pair.wait(lambda: shown[-1] is None, what="the picture gone with the button")
    say(pad, "dropped", letter, second)
    dest = tmp_path / "laptop" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the file in the laptop's folder")


def test_a_drag_let_go_of_at_home_leaves_nothing_behind(pair, src):
    """Over, home again, let go of here - dropped on this screen as any
    drag. Going over afterwards with nothing held shows no picture of it,
    raises no pad and is not held at the edge."""
    pad = linux_member(pair)
    shown = []
    pair.hub.picture = shown.append
    aio_drives(pair)
    linux_drag_over(pair, pad, [src / "letter.docx"])
    pair.wait(lambda: shown and shown[-1], what="the picture on the laptop")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home, held
    pair.wait(lambda: shown[-1] is None, what="the picture gone at home")
    pair.aio_cap.sink.on_button("left", False)             # let go, here
    pair.aio_cap.sink.on_motion(5000, 0)                    # over, nothing held
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="over at once")
    time.sleep(0.3)
    assert shown[-1] is None, "no picture of a drag that is over"
    assert pads(pad) == [True, False], "and no pad"


def test_a_drag_that_turns_back_from_the_edge_takes_its_pad_down_at_once(pair):
    pad = linux_member(pair)
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)
    pair.aio_cap.sink.on_motion(5000, 0)                    # to the edge
    pair.wait(lambda: pads(pad) == [True], what="the pad up under it")
    pair.aio_cap.sink.on_motion(-200, 0)                    # back in
    pair.wait(lambda: pads(pad) == [True, False], what="the pad down")
    assert pads_said(pad)[-1]["linger"] is False, "at once: the drop is meant for here"
    pair.aio_cap.sink.on_motion(5000, 0)                    # and to the edge again
    pair.wait(lambda: pads(pad) == [True, False, True], what="a new showing")


def test_let_go_of_while_waiting_at_the_edge_it_stays_here(pair, src, tmp_path):
    pad = linux_member(pair)
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)
    pair.aio_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pads(pad) == [True], what="the pad up")
    gen = up(pad)
    pair.aio_cap.sink.on_button("left", False)             # let go at the edge, still here
    say(pad, "dropped", [src / "letter.docx"], gen)        # dropped on the pad here
    time.sleep(0.5)
    assert not (tmp_path / "laptop" / files.FOLDER).exists(), "nothing goes anywhere"


def test_a_pad_that_never_comes_lets_the_drag_go_after_a_while(pair, monkeypatch):
    monkeypatch.setattr(node_mod, "GATE_MOST_S", 0.4)
    pad = linux_member(pair)
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)
    pair.aio_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pads(pad) == [True], what="the pad asked up")
    pair.wait(lambda: not pair.aio_core.crossing_held, timeout=3, what="no longer kept")
    pair.aio_cap.sink.on_motion(50, 0)
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="over, without a pad")
    assert not getattr(pair.aio_cap, "mice_open", []), "the mice stay taken without a pad"


def test_a_late_pad_changes_nothing_once_the_button_is_let_go(pair):
    """Let go before the pad was up: the mice stay taken - a release seen
    with nothing to take it would drop the files wherever the pointer is."""
    pad = linux_member(pair)
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)
    pair.aio_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pads(pad) == [True], what="the pad asked up")
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: pads(pad) == [True, False], what="the pad down")
    up(pad)                                                # late
    time.sleep(0.3)
    assert not getattr(pair.aio_cap, "mice_open", [])
    assert not pair.aio_core.cursor_is_remote() and not pair.aio_core.crossing_held


def test_coming_home_with_the_button_held_takes_the_pad_down_at_once(pair):
    """Back on its own screen, still holding: the drag goes on here, and a
    lingering pad would catch the drop meant for this screen. The mice are
    given back with everything else, and only then counted as closed."""
    pad = linux_member(pair)
    aio_drives(pair)
    linux_drag_over(pair, pad)
    pair.wait(lambda: getattr(pair.aio_cap, "mice_open", []) == [True], what="mice open")
    pair.aio_cap.events.clear()
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home, still held
    pair.wait(lambda: pads(pad) == [True, False], what="the pad down")
    assert pads_said(pad)[-1]["linger"] is False
    pair.wait(lambda: pair.aio_cap.mice_open == [True, False], what="the mice closed")
    assert pair.aio_cap.events[:2] == [("suppress", False, False), ("open", False)], \
        "given back first: never taken between"
    pair.aio_inj.calls.clear()
    pair.aio_cap.sink.on_motion(-20, 0)                     # moving here now
    assert not [c for c in pair.aio_inj.calls if c[0] == "move_abs"], "no longer held"


def test_esc_over_there_stops_the_drag_and_nothing_is_sent(pair, src, tmp_path):
    """Esc stops a drag, as anywhere: the picture goes at once, the drag here
    ends as Esc ends it, the key is not typed over there, and nothing is
    sent when the button comes up."""
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    shown = []
    pair.aio.picture = shown.append
    letter = [src / "letter.docx"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the aio
    pair.wait(lambda: pads(pad) == [True], what="the pad up")
    gen = up(pad)
    say(pad, "dragging", letter, gen)
    pair.wait(lambda: shown and shown[-1], what="the picture on the aio")
    pair.aio_inj.calls.clear()
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_key(node_mod.KEY_ESC, 1)
    pair.hub_cap.sink.on_key(node_mod.KEY_ESC, 0)
    pair.wait(lambda: shown[-1] is None, what="the picture gone at Esc")
    assert pair.hub_inj.calls[:2] == [("key", node_mod.KEY_ESC, 1),
                                      ("key", node_mod.KEY_ESC, 0)], "ended here as Esc ends it"
    time.sleep(0.2)
    assert not [c for c in pair.aio_inj.calls if c[0] == "key"], "not typed over there"
    pair.hub_cap.sink.on_button("left", False)
    say(pad, "dropped", letter, gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "stopped: nothing sent"


def test_esc_where_a_drag_is_pictured_stops_it_on_the_computer_dragging(pair, src, tmp_path):
    pair.hub.paste._helper()
    pair.aio.paste._helper()
    pad = pair.helpers["laptop"]
    shown = []
    pair.aio.picture = shown.append
    letter = [src / "letter.docx"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)              # pressed in Explorer
    pair.wait(lambda: pair.hub_core.pressed_here_for_another("left"), what="held there")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home to the aio
    pair.wait(lambda: pads(pad) == [True], what="the laptop's pad up")
    gen = up(pad)
    say(pad, "dragging", letter, gen)
    pair.wait(lambda: shown and shown[-1], what="the picture on the aio")
    pair.hub_inj.calls.clear()
    pair.aio_cap.sink.on_key(node_mod.KEY_ESC, 1)          # Esc on the aio
    pair.aio_cap.sink.on_key(node_mod.KEY_ESC, 0)
    pair.wait(lambda: shown[-1] is None, what="the picture gone at Esc")
    pair.wait(lambda: ("key", node_mod.KEY_ESC, 1) in pair.hub_inj.calls,
              what="the drag on the laptop ended as Esc ends it")
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls, what="let go of there")
    say(pad, "dropped", letter, gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "stopped: nothing sent"


def test_esc_on_the_keyboard_of_the_computer_dragging_stops_it_too(pair, src, tmp_path):
    """The aio's mouse drags in Explorer on the laptop and brings it home;
    Esc on the laptop's own keyboard - which follows the pointer to the
    aio - is that drag's: it stops it, and is not typed on the aio."""
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)
    pair.wait(lambda: pair.hub_core.pressed_here_for_another("left"), what="held there")
    pair.aio_cap.sink.on_motion(-5000, 0)                   # home to the aio
    pair.wait(lambda: pads(pad) == [True], what="the laptop's pad up")
    gen = up(pad)
    pair.aio_inj.calls.clear()
    pair.hub_cap.sink.on_key(node_mod.KEY_ESC, 1)          # the laptop's keyboard
    pair.hub_cap.sink.on_key(node_mod.KEY_ESC, 0)
    pair.wait(lambda: pair.hub._cancelled, what="the drag stopped")
    time.sleep(0.2)
    assert not [c for c in pair.aio_inj.calls if c[0] == "key"], "not typed on the aio"
    pair.aio_cap.sink.on_button("left", False)
    say(pad, "dropped", [src / "letter.docx"], gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists(), "stopped: nothing sent"


def test_a_picture_never_outlives_the_button_or_the_pointer(pair):
    """Shown here for a drag over there, and that computer never says it is
    over: the mouse driving lets go - gone; shown again, and the pointer
    leaves - gone."""
    shown = []
    pair.hub.picture = shown.append
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.hub._picture_news({"on": True, "n": 1, "names": ["a.txt"]}, "aio")
    assert shown[-1]
    pair.aio_cap.sink.on_button("left", True)
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: shown[-1] is None, what="gone with the button")
    pair.hub._picture_news({"on": True, "n": 1, "names": ["a.txt"]}, "aio")
    assert shown[-1]
    pair.aio_cap.sink.on_motion(-5000, 0)                   # the pointer goes home
    pair.wait(lambda: shown[-1] is None, what="gone with the pointer")


def test_the_drop_goes_where_the_button_was_let_go_of(pair, src, tmp_path):
    """The pointer moved on before the pad told of the drop: the files still
    go where it was let go of, not where the pointer is now."""
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the aio
    pair.wait(lambda: pads(pad) == [True], what="the pad up")
    gen = up(pad)
    pair.wait(lambda: pair.hub._pad_ready_gen == gen, what="the pad's word heard")
    pair.hub_cap.sink.on_button("left", False)             # let go on the aio
    pair.hub_cap.sink.on_motion(5000, 0)                   # and home at once
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer home")
    say(pad, "dropped", [src / "letter.docx"], gen)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the file in the aio's folder")


def test_a_drop_from_another_showing_or_too_late_is_not_sent(pair, src, tmp_path, monkeypatch):
    monkeypatch.setattr(node_mod, "DROP_WAIT_S", 0.3)
    pair.hub.paste._helper()
    pad = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)
    pair.wait(lambda: pads(pad) == [True], what="the pad up")
    gen = up(pad)
    pair.wait(lambda: pair.hub._pad_ready_gen == gen, what="the pad's word heard")
    pair.hub_cap.sink.on_button("left", False)
    say(pad, "dropped", [src / "letter.docx"], gen + 5)    # some other showing's
    time.sleep(0.5)                                        # and this one's, too late
    say(pad, "dropped", [src / "letter.docx"], gen)
    time.sleep(0.5)
    assert not (tmp_path / "aio" / files.FOLDER).exists()


def test_a_drop_with_no_drag_known_is_not_sent(pair, src, tmp_path):
    """The pad is up only for a drag; a drop nobody let go of goes nowhere."""
    pair.aio.paste._helper()
    helper = pair.helpers["aio"]
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop, no button
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="the crossing")
    say(helper, "dropped", [src / "letter.docx"])
    time.sleep(0.5)
    assert not (tmp_path / "laptop" / files.FOLDER).exists()


def test_files_dragged_across_are_pictured_following_the_pointer_there(pair, src, tmp_path):
    """Asked for: "the source pc shows it but the destination pc should also
    show that". The computer the pointer is on shows the drag - told where
    the pointer is, where its picture cannot ask (Wayland). Going home takes
    the picture away; so does letting go, and the files go to the folder."""
    pair.hub.paste._helper()
    pair.aio.paste._helper()
    pad, there = pair.helpers["laptop"], pair.helpers["aio"]
    pair.aio.picture, pair.aio.picture_at = pair.aio.paste.picture, pair.aio.paste.picture_at
    pair.hub_cap.sink.on_button("left", True)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the aio, held
    pair.wait(lambda: pads(pad) == [True], what="the pad up")
    gen = up(pad)
    dragged = [str(src / "Album"), str(src / "letter.docx")]
    say(pad, "dragging", dragged, gen)
    pair.wait(lambda: pictures(there), what="the picture on the aio")
    assert pictures(there) == [{"n": 2, "who": "laptop", "names": ["Album", "letter.docx"],
                                "dirs": [True, False]}], "names only, never where they are"
    pair.wait(lambda: told_where(there), what="where the pointer is, at once")
    first = len(told_where(there))
    pair.hub_cap.sink.on_motion(-40, 25)                   # moving over there
    pair.wait(lambda: len(told_where(there)) > first, what="the picture told it moved")
    pair.hub_cap.sink.on_motion(5000, 0)                   # home again, still held
    pair.wait(lambda: pictures(there)[-1] is None, what="the picture gone with the pointer")
    say(pad, "drag_left", [], gen)                         # the pad went down
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # and over again
    pair.wait(lambda: pads(pad) == [True, False, True], what="a new showing")
    again = up(pad)
    say(pad, "dragging", dragged, again)
    pair.wait(lambda: pictures(there)[-1] is not None, what="the picture back")
    pair.wait(lambda: pair.hub._pad_ready_gen == again, what="the pad's word heard")
    pair.hub_cap.sink.on_button("left", False)             # let go, over there
    pair.wait(lambda: pictures(there)[-1] is None, what="the picture gone with the button")
    say(pad, "dropped", dragged, again)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the files in the aio's folder")


def test_files_dragged_from_the_member_are_pictured_on_the_hub(pair, src, tmp_path):
    """Where the picture asks for itself where the pointer is (Windows), it
    is never told."""
    pair.aio.paste._helper()
    pair.hub.paste._helper()
    pad, there = pair.helpers["aio"], pair.helpers["laptop"]
    pair.hub.picture = pair.hub.paste.picture
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)              # a member that can find its pointer
    pair.aio_cap.sink.on_motion(5000, 0)                    # over to the laptop
    pair.wait(lambda: pads(pad) == [True], what="the aio's pad up")
    say(pad, "dragging", [src / "letter.docx"], up(pad))
    pair.wait(lambda: pictures(there), what="the picture on the laptop")
    assert pictures(there)[0]["names"] == ["letter.docx"]
    assert pictures(there)[0]["who"] == "aio"
    say(pad, "drag_left", [], pads_said(pad)[-1]["gen"])
    pair.wait(lambda: pictures(there)[-1] is None, what="the picture gone")
    assert told_where(there) == []


def test_an_older_drags_end_leaves_a_newer_picture_alone(pair):
    shown = []
    pair.aio.picture = shown.append
    pair.aio._picture_news({"on": True, "n": 1, "names": ["a.txt"]}, "laptop")
    pair.aio._picture_news({"on": False}, "desk")          # some other computer's, late
    assert shown[-1] is not None
    pair.aio._picture_news({"on": False}, "laptop")
    assert shown[-1] is None


def test_a_drop_made_here_sends_nothing(pair, src, tmp_path):
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    helper.ch.send({"t": "dropped", "paths": [str(src / "letter.docx")]})
    time.sleep(1.0)
    assert not (tmp_path / "aio" / files.FOLDER).exists()


# ============================================ dragging switched off (Lite)
def switch(node, mode="full", **on):
    """What Settings does: the mode, and its switches as given."""
    from link import features
    node.set_features(mode, dict(features.switches({"mode": mode}), **on))


def escapes(inj):
    return [c for c in inj.calls if c[:2] == ("key", node_mod.KEY_ESC)]


def push(cap, times=8):
    """Against the laptop's left edge, with the aio beyond it."""
    for _ in range(times):
        cap.sink.on_pointer(0, 384, -5, 0)


def test_with_dragging_off_the_pointer_stays_here_until_the_button_is_up(pair, monkeypatch):
    """Nothing here could catch a drag that left, so none leaves - files, a
    selection or a window alike. Let go of, the pointer crosses as ever."""
    monkeypatch.setattr(node_mod, "GATE_MOST_S", 0.2)
    switch(pair.hub, "lite")
    pair.hub_cap.sink.on_button("left", True)
    push(pair.hub_cap)
    time.sleep(0.6)                                # no limit to it, as there is for a pad
    push(pair.hub_cap)
    assert not pair.hub_core.cursor_is_remote(), "the drag left"
    assert "laptop" not in pair.helpers, "a helper was started for a pad"
    pair.hub_cap.sink.on_button("left", False)
    assert pair.hub_inj.calls == [] or not escapes(pair.hub_inj), "Esc was pressed"
    assert ("button", "left", False) not in pair.hub_inj.calls, \
        "this desktop saw the release itself"
    push(pair.hub_cap, 1)
    pair.wait(lambda: pair.hub_core.cursor_is_remote(), what="crossing as ever")


def test_with_dragging_off_on_linux_the_pointer_stays_here_too(pair):
    pair.aio.pad_pins = True
    switch(pair.aio, "lite")
    aio_drives(pair)
    pair.aio_cap.sink.on_button("left", True)
    for _ in range(4):
        pair.aio_cap.sink.on_motion(5000, 0)
    time.sleep(0.5)
    assert not pair.aio_core.cursor_is_remote()
    assert "aio" not in pair.helpers and not getattr(pair.aio_cap, "mice_open", [])
    pair.aio_cap.sink.on_button("left", False)
    pair.aio_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="crossing as ever")


def test_a_right_button_or_none_never_keeps_the_pointer(pair):
    switch(pair.hub, "lite")
    pair.hub_cap.sink.on_button("right", True)
    push(pair.hub_cap, 1)
    pair.wait(lambda: pair.hub_core.cursor_is_remote(), what="over, the right button held")


def aio_presses_on_the_laptop(pair):
    aio_drives(pair)
    pair.aio_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="the pointer on the laptop")
    pair.aio_cap.sink.on_button("left", True)
    pair.wait(lambda: ("button", "left", True) in pair.hub_inj.calls,
              what="the press played on the laptop")
    pair.hub_inj.calls.clear()


def test_the_driving_mouse_stays_too_where_dragging_is_off(pair):
    """The other computer's mouse presses on this one. It is kept there by
    the computer whose mouse it is - so what was being done there ends as it
    does with a mouse of its own, with no Esc, which could close a box or
    leave a full screen."""
    switch(pair.hub, "lite")
    pair.wait(lambda: "laptop" in pair.aio_core.no_dragging, what="the aio told")
    aio_presses_on_the_laptop(pair)
    for _ in range(4):
        pair.aio_cap.sink.on_motion(-5000, 0)               # for home
    time.sleep(0.3)
    assert pair.aio_core.cursor_is_remote(), "the drag left the laptop"
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls,
              what="the release played where the press was")
    assert not escapes(pair.hub_inj)
    assert pair.hub_inj.calls.count(("button", "left", False)) == 1
    pair.aio_cap.sink.on_motion(-5000, 0)
    pair.wait(lambda: not pair.aio_core.cursor_is_remote(), what="home as ever")


def test_an_older_driver_that_lets_a_drag_leave_has_it_stopped(pair):
    """It never heard of this, so it does not keep the pointer: the drag is
    stopped where it began, as one with no pad always was, and the button
    does not stay down."""
    switch(pair.hub, "lite")
    pair.wait(lambda: "laptop" in pair.aio_core.no_dragging, what="the aio told")
    pair.aio_core.no_dragging = set()                       # as an older one is
    aio_presses_on_the_laptop(pair)
    pair.aio_cap.sink.on_motion(-5000, 0)
    pair.wait(lambda: not pair.aio_core.cursor_is_remote(), what="the pointer home")
    pair.wait(lambda: pair.hub_core.cursor_is_remote(), what="the laptop to know")
    pair.aio_cap.sink.on_button("left", False)
    pair.wait(lambda: ("button", "left", False) in pair.hub_inj.calls, what="let go of")
    calls = pair.hub_inj.calls
    first = calls.index(("button", "left", False))
    assert calls[:first][-2:] == [("key", node_mod.KEY_ESC, 1), ("key", node_mod.KEY_ESC, 0)]
    assert calls.count(("button", "left", False)) == 1
    assert "laptop" not in pair.helpers


def test_files_dragged_to_a_lite_computer_still_arrive_without_the_picture(
        pair, src, tmp_path):
    shown = []
    pair.aio.picture = shown.append
    switch(pair.aio, "lite")
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    push(pair.hub_cap, 1)
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    gen, dragged = up(helper), [str(src / "letter.docx")]
    say(helper, "dragging", dragged, gen)
    pair.wait(lambda: pair.aio._picture_from == "laptop", what="the aio to hear of the drag")
    pair.hub_cap.sink.on_button("left", False)
    say(helper, "dropped", dragged, gen)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="the dropped file")
    assert not [info for info in shown if info], "pictured all the same"


def test_esc_on_a_lite_computer_still_stops_a_drag_coming_to_it(pair, src):
    """Not pictured there, but it is over there: Esc stops it all the same."""
    pair.aio.picture = lambda info: None
    switch(pair.aio, "lite")
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    push(pair.hub_cap, 1)
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    say(helper, "dragging", [str(src / "letter.docx")], up(helper))
    pair.wait(lambda: pair.aio._picture_from == "laptop", what="the aio to hear of the drag")
    pair.aio_cap.sink.on_key(node_mod.KEY_ESC, 1)
    pair.wait(lambda: pair.hub._cancelled, what="the laptop's drag stopped")


def test_switched_off_during_a_drag_it_ends_as_it_began(pair, src, tmp_path):
    """One that began with a pad ends on it: switched off under it, its
    release had nothing to land on. Only then is dragging off."""
    pair.hub.paste._helper()
    helper = pair.helpers["laptop"]
    pair.hub_cap.sink.on_button("left", True)
    push(pair.hub_cap, 1)
    pair.wait(lambda: pads(helper) == [True], what="the pad up")
    gen, dragged = up(helper), [str(src / "letter.docx")]
    say(helper, "dragging", dragged, gen)
    pair.wait(lambda: pair.aio._picture_from == "laptop", what="the drag pictured")
    pair.wait(lambda: pair.hub._pad_ready_gen == gen, what="the pad's word heard")
    switch(pair.hub, "lite")
    assert pair.hub.drag_files is True and pads(helper) == [True], "changed under the drag"
    pair.hub_inj.calls.clear()
    pair.hub_cap.sink.on_button("left", False)
    assert ("button", "left", False) in pair.hub_inj.calls and not escapes(pair.hub_inj)
    assert pair.hub.drag_files is False, "off once it was over"
    pair.wait(lambda: pads(helper) == [True, False], what="the pad taken down")
    pair.wait(lambda: pair.aio._picture_from is None, what="its picture gone")
    say(helper, "dropped", dragged, gen)
    dest = tmp_path / "aio" / files.FOLDER
    pair.wait(lambda: (dest / "letter.docx").exists(), what="what was dropped, sent")


def test_switched_on_with_the_button_held_it_waits_for_the_button(pair):
    """Begun with the pointer kept here, it stays here to its end."""
    switch(pair.hub, "lite")
    pair.hub_cap.sink.on_button("left", True)
    push(pair.hub_cap, 2)
    switch(pair.hub, "full")
    push(pair.hub_cap, 2)
    assert not pair.hub_core.cursor_is_remote()
    pair.hub_cap.sink.on_button("left", False)
    assert pair.hub.drag_files is True
    pair.wait(lambda: "laptop" in pair.helpers, what="the helper started for drags")
    push(pair.hub_cap, 1)
    pair.wait(lambda: pair.hub_core.cursor_is_remote(), what="over")


# ------------------------------------------------ the helper, when not kept
@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.setattr(paste, "REST_S", 0.3)
    helpers, logs = [], []

    def launch(port, token):
        return FakeHelper(port, token, listed=helpers.append)
    b = paste.PasteBroker(FetchesNothing(), launch, lambda: str(tmp_path), log=logs.append)
    b.helpers, b.logs = helpers, logs
    try:
        yield b
    finally:
        b.stop()


def test_a_helper_kept_up_stays_and_one_not_kept_goes(broker):
    broker.keep(True)
    wait_for(broker.ready, "started at once, for drags")
    time.sleep(0.8)
    assert broker.ready(), "stopped although drags need it"
    broker.keep(False)
    wait_for(lambda: not broker.ready(), "let go of")
    broker.keep(True)
    wait_for(broker.ready, "started again")
    assert len(broker.helpers) == 2


def test_not_kept_it_comes_for_a_copy_and_goes_after_it(broker):
    broker.keep(False)
    time.sleep(0.2)
    assert broker.helpers == [], "started with nothing to do"
    assert offer_up(broker, {"seq": 5, "from": "aio", "bytes": 10}) is True
    helper = broker.helpers[0]
    wait_for(lambda: helper.offered(), "the promise")
    time.sleep(1.0)
    assert broker.ready(), "stopped while its promise was on the clipboard"
    helper.released(5)                      # something else was copied here
    time.sleep(0.6)
    assert broker.ready(), "stopped while a paste was still taking from it"
    helper.gone(5)
    wait_for(lambda: not broker.ready(), "let go of after the copy")
    assert offer_up(broker, {"seq": 6, "from": "aio", "bytes": 10}) is True
    wait_for(lambda: len(broker.helpers) == 2 and broker.helpers[1].offered(),
             "a new one for the next copy")


def test_wanted_again_before_it_had_gone_the_helper_stays(broker):
    """Off and on again: the look set for later, when it was off, must see
    that it is wanted now."""
    broker.keep(True)
    wait_for(broker.ready, "the helper")
    broker.keep(False)
    broker._used -= 60                      # nothing has needed it for a while
    broker.keep(True)
    time.sleep(0.8)
    assert broker.ready() and len(broker.helpers) == 1


def test_the_helper_cannot_go_between_being_asked_for_and_the_promise(broker, monkeypatch):
    """The look comes in the narrowest place: a copy has been given the
    helper, and its promise is not on it yet."""
    broker.keep(False)
    assert offer_up(broker, {"seq": 1, "from": "aio", "bytes": 1}) is True
    wait_for(lambda: broker.helpers[0].offered(), "the first promise")
    broker.helpers[0].gone(1)
    wait_for(lambda: not broker._copies, "the first promise gone")
    broker._used -= 60                      # unused for a while: about to go
    real, once = paste.kind_of, []

    def given(msg):                         # the channel taken, the promise not sent
        if not once:                        # (later calls are under the broker's lock)
            once.append(1)
            broker._rest()
        return real(msg)
    monkeypatch.setattr(paste, "kind_of", given)
    assert broker.offer({"seq": 2, "from": "aio", "bytes": 1}) is True
    assert broker.ready(), "gone with a promise on its way to it"
    wait_for(lambda: any(m["seq"] == 2 for h in broker.helpers for m in h.offered()),
             "the second promise")


def test_a_copy_that_comes_as_the_helper_goes_is_never_lost(broker):
    """Whichever is first - the helper let go of, or a new copy asking for
    one - its promise is on a helper that is there."""
    broker.keep(False)
    for seq in range(1, 9):
        assert offer_up(broker, {"seq": seq, "from": "aio", "bytes": 1}) is True
        wait_for(lambda: any(m["seq"] == seq for h in broker.helpers for m in h.offered()),
                 "the promise")
        assert broker.ready()
        for h in broker.helpers:
            if any(m["seq"] == seq for m in h.offered()):
                h.gone(seq)
        time.sleep(0.28 + 0.01 * seq)       # on either side of REST_S
    assert not [x for x in broker.logs if "did not start" in x]


def test_a_drop_still_to_come_is_waited_for():
    """Let go of, a drag's drop may still be on its way (DROP_WAIT_S): a
    helper stopped before then would take it with it."""
    assert paste.REST_S > node_mod.DROP_WAIT_S


# ------------------------------------ kept while another computer is there
# Windows' helper holds every copy from over there as a promise - text and
# images as well as files (paste_win.KINDS). Where nothing kept it up for
# drags (Lite), it went 10 s after its last promise, and the next copy from
# over there waited for one to start. "Keep it while connected", in Full and
# Lite (the maintainer, 2026-12-29). Where it holds only files (Linux), it
# still comes only for a copy.
class Keeps:
    """A broker that writes down whether it is told to keep its helper up."""

    def __init__(self, values):
        self.values, self.told = values, []

    def keep(self, on):
        self.told.append(on)

    def holds_values(self):
        return self.values

    def owned(self):
        return False


def _lite_pair(values):
    p = Pair()
    for n in (p.hub, p.aio):
        n.paste = Keeps(values)
        switch(n, "lite", drag_files=False, copy_signs=False, keyboard_sign=False)
    return p


def test_where_the_helper_holds_text_it_is_kept_up_while_another_computer_is_there():
    p = _lite_pair(values=True)
    try:
        assert p.hub.paste.told == [False] and p.aio.paste.told == [False]
        p.start().connected()
        p.wait(lambda: p.hub.paste.told[-1] is True and p.aio.paste.told[-1] is True,
               what="kept up on both, once linked")
        p.aio.set_enabled(False)                # the AIO goes
        p.wait(lambda: p.hub.paste.told[-1] is False and p.aio.paste.told[-1] is False,
               what="let go of on both, with nobody there")
    finally:
        p.stop()


def test_where_the_helper_holds_only_files_linking_keeps_nothing_up():
    p = _lite_pair(values=False)
    try:
        p.start().connected()
        time.sleep(0.3)
        assert True not in p.hub.paste.told + p.aio.paste.told
    finally:
        p.stop()


# ------------------------------------- the helper kept up, when it goes
# Seen on the AIO (2026-12-27): after a logout and a login, no sign came by
# the pointer - not after a copy made with its own mouse, nor after coming
# over from the laptop. The helper that draws it had gone with the old
# session, and nothing started another: only a drag's pad, files pasted from
# over there, or a restart of Nishro Link did. The same after a boot: the
# service starts before anyone has logged in, when no helper can start.
class Desk:
    """Who is at the screen, for the stand-in launcher: with nobody (the
    login screen) it gives no helper, as the real one gives none then."""

    def __init__(self):
        self.someone = True
        self.starts = 0
        self.at = []            # when each start was asked for
        self.refuse = 0         # starts that fail with someone there (a desktop not ready)
        self.dies = 0           # helpers that say hello and go at once (no display to open)


@pytest.fixture
def kept(tmp_path, monkeypatch):
    """A broker keeping its helper up (signs on, on Linux; or drags)."""
    monkeypatch.setattr(paste, "REVIVE_S", 0.1, raising=False)
    monkeypatch.setattr(paste, "RETRY_S", 0.3)
    desk, helpers, logs = Desk(), [], []

    def launch(port, token):
        desk.starts += 1
        desk.at.append(time.monotonic())
        if not desk.someone:
            return None
        if desk.refuse:
            desk.refuse -= 1
            return None
        helper = FakeHelper(port, token, listed=helpers.append)
        if desk.dies:
            desk.dies -= 1
            threading.Timer(0.02, helper.ch.close).start()
        return helper
    b = paste.PasteBroker(FetchesNothing(), launch, lambda: str(tmp_path), log=logs.append)
    b.desk, b.helpers, b.logs = desk, helpers, logs
    try:
        b.keep(True)
        wait_for(b.ready, "the helper, kept up")
        yield b
    finally:
        b.stop()


def logout(b):
    """The session ends, and the helper with it."""
    b.desk.someone = False
    b.helpers[-1].ch.close()
    wait_for(lambda: not b.ready(), "the helper gone")


def test_a_kept_helper_that_goes_is_started_again(kept):
    """Gone with nobody asking for anything - a crash, or a login already
    back: another, within a moment, and the next sign is drawn by it."""
    kept.helpers[0].ch.close()
    wait_for(lambda: len(kept.helpers) == 2 and kept.ready(), "another helper", timeout=3)
    kept.sign("Copied", "copy", 10, 20)
    wait_for(lambda: "sign" in kept.helpers[1].kinds(), "the sign, on the new one")


def test_with_nobody_at_the_screen_it_is_tried_again_until_someone_is(kept):
    """A logout: at the login screen no helper can start. Tried again, less
    often each time, and said once, not at every try."""
    logout(kept)
    wait_for(lambda: kept.desk.starts >= 4, "tries while nobody is there", timeout=5)
    kept.desk.someone = True
    wait_for(lambda: kept.ready() and len(kept.helpers) == 2,
             "a helper once someone is", timeout=5)
    said = [m for m in kept.logs if "did not start" in m]
    assert len(said) <= 1, said


def test_a_desktop_starting_brings_it_back_at_once(kept, monkeypatch):
    """A login: the node sees the desktop start (Node._desktop_started) and
    says so - the helper is in it before the first copy, not at the next
    try, which may be minutes away."""
    monkeypatch.setattr(paste, "RETRY_S", 30.0)
    logout(kept)
    wait_for(lambda: kept.desk.starts >= 2, "the try just after it went")
    time.sleep(0.2)
    kept.desk.someone = True
    kept.revive()
    wait_for(lambda: kept.ready() and len(kept.helpers) == 2,
             "a helper in the new desktop", timeout=2)


def test_the_tries_come_less_often_up_to_a_limit(kept, monkeypatch):
    """At the login screen for an hour, or a helper that fails as it starts:
    not a start every few seconds. Each wait twice the last, up to
    REVIVE_MAX_S."""
    monkeypatch.setattr(paste, "RETRY_S", 0.2)
    monkeypatch.setattr(paste, "REVIVE_MAX_S", 0.4, raising=False)
    logout(kept)
    wait_for(lambda: kept.desk.starts >= 7, "six tries", timeout=5)
    at = kept.desk.at[1:7]
    gaps = [b - a for a, b in zip(at, at[1:])]       # 0.2, 0.4, 0.4, 0.4, 0.4
    assert gaps[0] > 0.15 and gaps[1] > 0.3, gaps
    assert all(g < 0.6 for g in gaps), gaps


def test_a_desktop_not_ready_at_its_start_is_tried_again_soon(kept, monkeypatch):
    """The desktop's start is seen, the helper started in it fails (its
    display not up yet): tried again in a moment - not at the try that was
    waiting, minutes away."""
    monkeypatch.setattr(paste, "RETRY_S", 30.0)
    logout(kept)
    wait_for(lambda: kept.desk.starts >= 2, "the try just after it went")
    time.sleep(0.2)                         # the next one waits 30 s
    kept.desk.someone, kept.desk.refuse = True, 1
    kept.revive()
    wait_for(lambda: kept.ready() and len(kept.helpers) == 2,
             "a helper soon after the desktop's start", timeout=2)


def test_a_helper_that_goes_as_soon_as_it_is_up_is_not_started_over_and_over(kept, monkeypatch):
    """It said hello, and went at once: no better than one that never
    started, and tried again less often too. Seen on the AIO (2026-12-27):
    one started as the person logged out said hello, then found no display
    to open, and put twenty lines in the journal. Taking its hello for a
    helper that works, every try would wait the shortest time again - one
    that cannot open its window (no X server to reach) would be started
    over and over."""
    monkeypatch.setattr(paste, "RETRY_S", 0.2)
    monkeypatch.setattr(paste, "REVIVE_MAX_S", 0.4, raising=False)
    kept.desk.dies = 99
    kept.helpers[0].ch.close()
    wait_for(lambda: kept.desk.starts >= 6, "five tries", timeout=5)
    kept.desk.dies = 0
    at = kept.desk.at[1:6]
    gaps = [b - a for a, b in zip(at, at[1:])]       # 0.2, 0.4, 0.4 - not 0.1 each
    assert gaps[0] > 0.15 and gaps[1] > 0.3, gaps


def test_a_helper_that_was_up_a_while_is_tried_again_soon_when_it_goes(kept, monkeypatch):
    """Up long enough to have worked (UP_S), and then gone - a logout, a
    crash: the next try comes soon again, whatever the tries before it
    waited."""
    monkeypatch.setattr(paste, "RETRY_S", 30.0)
    monkeypatch.setattr(paste, "UP_S", 0.3, raising=False)
    kept.helpers[0].ch.close()          # up a moment only: the try after the next waits 30 s
    wait_for(lambda: len(kept.helpers) == 2 and kept.ready(), "the next helper", timeout=2)
    time.sleep(0.5)                     # up a while: it worked
    kept.helpers[1].ch.close()
    wait_for(lambda: len(kept.helpers) == 3 and kept.ready(), "another, soon", timeout=2)


def test_a_helper_whose_service_has_gone_says_so_in_one_line(capsys):
    """Seen on the AIO (2026-12-27): Ubuntu's box for an earlier crash of the
    helper offered "Relaunch this application", ticked, and ran it again
    hours later with the port of a service long gone. Nothing listened; its
    traceback was one more crash, and one more box saying Nishro Link had
    closed unexpectedly. The service it was for is gone, and with it any
    use for the helper: one line, and it ends."""
    from ports import free_port                 # nothing listens there
    assert paste.helper_main(free_port(), "0" * 32) == 1
    said = capsys.readouterr()
    lines = (said.out + said.err).strip().splitlines()
    assert len(lines) == 1 and "service" in lines[0], lines


def test_a_helper_nothing_keeps_is_not_started_again(broker, monkeypatch):
    """Let go of because nothing needs it (REST_S), it stays gone - a
    desktop starting too: no helper for nothing."""
    monkeypatch.setattr(paste, "REVIVE_S", 0.1, raising=False)
    broker.keep(True)
    wait_for(broker.ready, "the helper")
    broker.keep(False)
    wait_for(lambda: not broker.ready(), "let go of")
    time.sleep(0.6)
    assert len(broker.helpers) == 1
    broker.revive()
    time.sleep(0.3)
    assert len(broker.helpers) == 1 and not broker.ready()


def test_a_stopped_broker_starts_no_helper_again(kept):
    kept.stop()
    time.sleep(0.6)
    kept.revive()
    time.sleep(0.3)
    assert len(kept.helpers) == 1 and kept.desk.starts == 1


# -------------------------------------- the sign by the pointer (signs.py)
class SaysPasted(FetchesNothing):
    def __init__(self):
        super().__init__()
        self.pasted_said = []

    def pasted(self, who, ok):
        self.pasted_said.append((who, ok))


def test_the_sign_goes_to_the_helper_when_it_is_up_and_never_waits_for_one(tmp_path):
    helpers = []

    def launch(port, token):
        return FakeHelper(port, token, listed=helpers.append)
    broker = paste.PasteBroker(SaysPasted(), launch, lambda: str(tmp_path), log=lambda m: None)
    try:
        broker.sign("Copied", "copy", 10, 20)          # no helper: nothing, at once
        assert helpers == []
        broker.keep(True)
        wait_for(broker.ready, "the helper")
        broker.sign("Pasted from aio", "paste", 300, 200)
        wait_for(lambda: "sign" in helpers[0].kinds(), "the sign")
        assert [m for m in helpers[0].got if m["t"] == "sign"] == [
            {"t": "sign", "text": "Pasted from aio", "icon": "paste", "x": 300, "y": 200}]
    finally:
        broker.stop()


def test_files_pasted_or_not_are_told_to_the_node_for_its_sign(tmp_path):
    node = SaysPasted()
    broker = paste.PasteBroker(node, lambda port, token: None, lambda: str(tmp_path),
                               log=lambda m: None)
    try:
        broker._ch = types.SimpleNamespace(send=lambda m: None, close=lambda: None)  # one there
        done = paste._Copy({"seq": 1, "origin": "desktop-1", "from": "laptop"})
        failed = paste._Copy({"seq": 2, "from": "aio"})
        let_go = paste._Copy({"seq": 3, "from": "aio"})
        let_go.gone = True
        broker._event(done, {"t": "listed", "items": []})
        broker._event(done, {"t": "done", "tops": []}, last=True)
        broker._event(failed, {"t": "failed", "why": "gone"}, last=True)
        broker._event(let_go, {"t": "done", "tops": []}, last=True)
        broker._event(done, {"t": "failed", "why": "late"}, last=True)   # already over
        assert node.pasted_said == [("desktop-1", True), ("aio", False)]
    finally:
        broker.stop()


# =========================================== text and images, at a paste
# "Ubuntu or Windows or anyone shouldn't start copying unless user [does]
# it" (2026-12-29): text and images too are only promised, and brought for
# the paste - never onto the clipboard, which holds the promise.
PNG = b"\x89PNG\r\n\x1a\n" + os.urandom(40_000)


def text_promised(pair, name, kind="text"):
    pair.wait(lambda: name in pair.helpers and any(
        m.get("kind") == kind for m in pair.helpers[name].offered()),
        what=f"a promise of {kind} on {name}'s clipboard")
    helper = pair.helpers[name]
    return helper, [m for m in helper.offered() if m.get("kind") == kind][-1]


def test_text_copied_over_there_is_brought_only_at_a_paste(ppair):
    signs = []
    ppair.aio.sign = lambda *a: signs.append(a[:2])
    ppair.hub_cap.sink.on_pointer(0, 384, -5, 0)             # the pointer on the AIO
    ppair.wait(lambda: ppair.aio.core.cursor.screen == "aio", what="the pointer there")
    ppair.hub_board.copy("copied on the laptop")
    helper, offer = text_promised(ppair, "aio")
    assert offer["who"] == "laptop"
    time.sleep(0.3)
    assert not any("sending text" in m for m in ppair.logs["hub"]), "fetched at the copy"
    assert ppair.aio_board.text == ""
    helper.paste(offer["seq"])
    ppair.wait(lambda: helper.value(offer["seq"]) is not None, what="the text for the paste")
    assert helper.value(offer["seq"]) == "copied on the laptop"
    assert ppair.aio_board.text == "", "the clipboard keeps the promise"
    ppair.wait(lambda: ("Pasted from laptop", "paste") in signs, what="the sign")


def test_an_image_copied_over_there_is_brought_whole_at_a_paste(ppair):
    import base64
    ppair.aio_board.copy(("image/png", PNG))
    helper, offer = text_promised(ppair, "laptop", kind="image")
    helper.paste(offer["seq"])
    ppair.wait(lambda: helper.value(offer["seq"]) is not None, timeout=10,
               what="the image for the paste")
    assert base64.b64decode(helper.value(offer["seq"])) == PNG
    assert ppair.hub_board.text == ""


def test_a_helper_that_holds_only_files_gets_text_as_before(pair):
    pair.hub_board.copy("copied on the laptop")
    pair.wait(lambda: pair.aio_board.text == "copied on the laptop", what="the text, at once")
    assert "aio" not in pair.helpers or not pair.helpers["aio"].offered()


def test_a_paste_the_other_computer_never_answers_fails_and_says_so(ppair, monkeypatch):
    monkeypatch.setattr(paste, "VALUE_S", 0.5)
    monkeypatch.setattr(paste, "VALUE_RATE", 10 ** 12)
    ppair.hub.clip._on_get = lambda msg: []                  # asked, and silent
    ppair.hub_board.copy("never sent")
    helper, offer = text_promised(ppair, "aio")
    helper.paste(offer["seq"])
    ppair.wait(lambda: any(m["t"] == "failed" and m["seq"] == offer["seq"]
                           for m in helper.got), what="the paste told it failed")


def test_a_newer_copy_there_fails_a_paste_still_waiting_for_the_last(ppair):
    """The computer that copied gives only its newest copy: a paste of the
    one before, still waiting, would wait for nothing."""
    ppair.hub.clip._on_get = lambda msg: []
    ppair.hub_board.copy("first")
    helper, first = text_promised(ppair, "aio")
    helper.paste(first["seq"])
    ppair.wait(lambda: any("asks laptop" in m for m in ppair.logs["aio"]), what="the ask")
    ppair.hub_board.copy("second")
    ppair.wait(lambda: any(m["t"] == "failed" and m["seq"] == first["seq"]
                           for m in helper.got), what="the waiting paste let go of")



def test_two_computers_copies_of_the_same_number_are_two_promises(broker, monkeypatch):
    """Each computer numbers its own copies from 1, so two in a group can
    share one: the helper is told of two, and each gets its own."""
    monkeypatch.setattr(FakeHelper, "KINDS", ["files", "text", "image"])
    broker.keep(True)
    wait_for(broker.ready, "the helper")
    helper = broker.helpers[0]
    assert broker.offer({"seq": 1, "origin": "aio", "bytes": 1, "formats": ["text"]})
    assert broker.offer({"seq": 1, "origin": "desktop-1", "bytes": 1, "formats": ["text"]})
    wait_for(lambda: len(helper.offered()) == 2, "both offered")
    first, second = helper.offered()
    assert first["seq"] != second["seq"]
    helper.paste(first["seq"])
    wait_for(lambda: broker.node.asked, "the paste asked for")
    assert broker.node.asked[-1]["origin"] == "aio"
    assert broker.value("aio", 1, "text", "from the aio")
    wait_for(lambda: helper.value(first["seq"]) is not None, "the AIO's text to its paste")
    assert helper.value(first["seq"]) == "from the aio"
    assert helper.value(second["seq"]) is None


# =============================== a promise gone without a word (2026-12-31)
# Seen on the AIO: files copied on the laptop were promised on its clipboard,
# and from then on nothing copied on the AIO reached the laptop - for 14
# minutes, until its service was restarted. The service reads nothing of a
# clipboard that holds its own promise until the helper says something else
# was copied, and that word never came. Now, at a look that matters, the
# clipboard itself is asked (clip.marked).
def test_a_promise_found_gone_unsaid_is_let_go_of(broker):
    assert offer_up(broker, {"seq": 5, "from": "aio", "bytes": 10}) is True
    assert broker.owned()
    assert broker.left_unsaid() is True
    assert not broker.owned(), "the clipboard is this computer's to read again"
    assert broker.left_unsaid() is False, "and there is nothing more to let go of"
    assert any("did not say so" in m for m in broker.logs)


def test_started_over_the_helper_forgets_its_promises_and_another_comes(broker):
    broker.keep(True)
    wait_for(broker.ready, "the helper")
    assert offer_up(broker, {"seq": 5, "from": "aio", "bytes": 10}) is True
    first = broker.helpers[0]
    assert broker.fresh("a test") is True
    assert not broker.owned(), "its promises went with it"
    wait_for(lambda: first.ended, "its process ended: one that is stuck reads nothing")
    wait_for(lambda: len(broker.helpers) == 2 and broker.ready(), "another, kept up")
    assert any("started over - a test" in m for m in broker.logs)


def test_a_helper_busy_with_a_paste_is_not_started_over(lone):
    """A paste waiting for a big copy that has no stand-ins answers
    nothing else until it has it: busy, not stuck."""
    broker, node, helper = lone
    helper.paste(5)
    wait_for(lambda: node.targets, "the fetch to start")
    assert broker.fresh("a test", unless_busy=True) is False
    assert broker.owned() and not helper.ended


def _member_holds_the_hubs_files(pair, src):
    pair.hub_board.copy((clip.FILES, [str(src / "letter.docx")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the member
    helper = promised(pair, "aio")
    assert pair.aio.paste.owned()
    return helper


def test_a_copy_on_the_member_goes_over_though_its_helper_never_said_its_promise_left(
        pair, src):
    """The AIO, 2026-12-31: its helper holds the laptop's files; text is
    copied on the AIO, and the helper says nothing of it."""
    _member_holds_the_hubs_files(pair, src)
    pair.aio.clip._marked = lambda: True                    # the promise is still there
    pair.aio_board.copy("written on the aio")
    pair.hub_cap.sink.on_motion(5000, 0)                    # home to the laptop
    pair.wait(lambda: pair.aio_core.cursor_is_remote(), what="the pointer home")
    time.sleep(1.0)                     # the clipboard's ticks (0.4 s) see it leave
    assert pair.hub_board.text != "written on the aio", \
        "while the clipboard holds the promise, it is not read"
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over again
    pair.wait(lambda: not pair.aio_core.cursor_is_remote(), what="the pointer on the aio")
    time.sleep(1.0)                     # and see it here, so that it leaves again
    pair.aio.clip._marked = lambda: False                   # gone, and nothing said
    pair.hub_cap.sink.on_motion(5000, 0)                    # home, where it is pasted
    pair.wait(lambda: pair.hub_board.text == "written on the aio",
              what="the member's copy on the hub")
    assert not pair.aio.paste.owned()


def test_a_member_whose_helper_does_not_answer_starts_it_over_and_its_copy_goes(pair, src):
    helper = _member_holds_the_hubs_files(pair, src)
    pair.aio.clip._marked = lambda: clip.NO_ANSWER          # stuck, holding the clipboard
    pair.aio_board.copy("written on the aio")
    pair.hub_cap.sink.on_motion(5000, 0)
    pair.wait(lambda: pair.hub_board.text == "written on the aio",
              what="the member's copy on the hub")
    pair.wait(lambda: helper.ended, what="the stuck helper's process ended")
    assert any("started over" in m for m in pair.logs["aio"])


# ======================================================= Reconnect (2027-01-01)
# Asked for: "a feature to reset connection with connected devices for both
# devices" - after the AIO's clipboard had stuck until its service was
# restarted, which a link dropped alone would not have cleared.
def _linked_again(pair, old_hub, old_aio):
    pair.wait(lambda: pair.hub.ch is not None and pair.aio.ch is not None
              and pair.hub.ch is not old_hub and pair.aio.ch is not old_aio,
              timeout=10, what="both linked again")


@pytest.mark.parametrize("on", ["hub", "aio"])
def test_reconnect_on_either_computer_links_both_again_with_fresh_helpers(pair, src, on):
    _member_holds_the_hubs_files(pair, src)
    old_hub, old_aio = pair.hub.ch, pair.aio.ch
    assert getattr(pair, on).reconnect() == 1
    _linked_again(pair, old_hub, old_aio)
    assert not pair.aio.paste.owned(), "the member's helper started fresh, its promise gone"
    for who in ("hub", "aio"):
        assert any("started over" in m for m in pair.logs[who]), who


def test_an_older_computer_only_sees_its_link_drop_and_links_again(pair, monkeypatch):
    monkeypatch.setattr(pair.aio, "_reconnect_asked", lambda name, ch: None)
    old_hub, old_aio = pair.hub.ch, pair.aio.ch
    assert pair.hub.reconnect() == 1
    _linked_again(pair, old_hub, old_aio)
    assert not any("started over" in m for m in pair.logs["aio"])


def test_a_copy_goes_over_after_a_reconnect(pair, src):
    _member_holds_the_hubs_files(pair, src)
    old_hub, old_aio = pair.hub.ch, pair.aio.ch
    pair.aio.reconnect()
    _linked_again(pair, old_hub, old_aio)
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)            # over to the member
    pair.wait(lambda: not pair.aio_core.cursor_is_remote(), what="the pointer on the aio")
    time.sleep(1.0)                     # the clipboard's ticks see it here
    pair.aio_board.copy("written on the aio")
    pair.hub_cap.sink.on_motion(5000, 0)                    # home, where it is pasted
    pair.wait(lambda: pair.hub_board.text == "written on the aio",
              what="the member's copy on the hub")
