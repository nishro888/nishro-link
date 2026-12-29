"""Files over the clipboard, between two real nodes on this machine: the
second connection that carries a copy, proved and sealed like the link,
alongside it and never instead of it."""
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from link import clip, files                               # noqa: E402
from link.files import FilesError, Offer                   # noqa: E402
from test_files import tree                                # noqa: E402
from test_node_live import Pair                            # noqa: E402

PASSWORD = "tiger-lemon-coral-radio"


@pytest.fixture
def pair(tmp_path):
    p = Pair(pin=PASSWORD)
    p.hub.files_dest = lambda: str(tmp_path / "laptop" / files.FOLDER)
    p.aio.files_dest = lambda: str(tmp_path / "aio" / files.FOLDER)
    p.start().connected()
    try:
        yield p
    finally:
        p.stop()


@pytest.fixture
def src(tmp_path):
    s = tmp_path / "src"
    (s / "Album" / "inner").mkdir(parents=True)
    (s / "Album" / "inner" / "photo.jpg").write_bytes(os.urandom(200000))
    (s / "Album" / "list.txt").write_text("one\ntwo")
    (s / "letter.docx").write_bytes(os.urandom(5000))
    return s


def test_a_member_takes_the_hubs_copy(pair, src, tmp_path):
    pair.hub.file_offers[1] = Offer([src / "Album", src / "letter.docx"])
    link = pair.hub.links["aio"].ch
    tops = pair.aio.files_pull(1)
    dest = tmp_path / "aio" / files.FOLDER
    assert tree(dest) == tree(src)
    assert tops == [dest / "Album", dest / "letter.docx"]
    import time
    time.sleep(0.3)                   # long enough for a wrongly kept connection to register
    assert list(pair.hub.links) == ["aio"]
    assert pair.hub.links["aio"].ch is link, "the files connection is never a link"


def test_a_member_sends_its_copy_to_the_hub(pair, src, tmp_path):
    got = []
    pair.hub.on_files = lambda tops, who: got.append((tops, who))
    pair.aio.file_offers[2] = Offer([src / "letter.docx"])
    pair.aio.files_push(2)
    pair.wait(lambda: got, what="the hub to have the copy")
    dest = tmp_path / "laptop" / files.FOLDER
    assert got == [([dest / "letter.docx"], "aio")]
    assert (dest / "letter.docx").read_bytes() == (src / "letter.docx").read_bytes()


class Reading:
    """records the threads reading files as the person."""

    def __init__(self):
        self.inside = set()
        self.entered = 0

    def __call__(self):
        import contextlib

        @contextlib.contextmanager
        def ctx():
            me = threading.get_ident()
            self.inside.add(me)
            self.entered += 1
            try:
                yield
            finally:
                self.inside.discard(me)
        return ctx()


def test_files_copied_here_are_read_as_the_person_who_copied_them(pair, src, tmp_path):
    """The service reads with the person's rights, never its own: building
    the list and sending the contents both happen as them (userdirs)."""
    reading = Reading()
    pair.hub.reading_as = reading
    real_offer = files.Offer
    opened_as = []

    class Watched(real_offer):
        def __init__(self, paths, **kw):
            opened_as.append(threading.get_ident() in reading.inside)
            super().__init__(paths, **kw)

        def pieces(self, **kw):
            for piece in super().pieces(**kw):
                opened_as.append(threading.get_ident() in reading.inside)
                yield piece
    files.Offer = Watched
    try:
        total = pair.hub._clip_offer_files(1, [str(src / "letter.docx")])
        assert total == 5000
        pair.aio.files_pull(1)
    finally:
        files.Offer = real_offer
    assert opened_as and all(opened_as), "every read as the person"
    assert (tmp_path / "aio" / files.FOLDER / "letter.docx").exists()


def test_a_member_sends_as_the_person_too(pair, src, tmp_path):
    reading = Reading()
    pair.aio.reading_as = reading
    got = []
    pair.hub.on_files = lambda tops, who: got.append(tops)
    pair.aio._clip_offer_files(2, [str(src / "letter.docx")])
    pair.aio.files_push(2)
    pair.wait(lambda: got, what="the hub to have the copy")
    assert reading.entered == 2, "the list and the sending"


def test_the_hub_asks_a_member_for_its_copy(pair, src, tmp_path):
    """The hub cannot dial a member: it asks over the link, and the member
    opens the files connection to send it."""
    got = []
    pair.hub.on_files = lambda tops, who: got.append(who)
    pair.aio.file_offers[3] = Offer([src / "Album"])
    pair.hub.files_request("aio", 3)
    pair.wait(lambda: got, timeout=10, what="the copy to arrive at the hub")
    assert tree(tmp_path / "laptop" / files.FOLDER / "Album") == tree(src / "Album")


def test_a_big_copy_arrives_whole_while_the_link_carries_on(pair, tmp_path, monkeypatch):
    """Small pieces, so there are thousands, and a receiver slower than the
    sender: the connection's queue, which drops its OLDEST frames when full,
    would overflow - the sender must wait instead (files.BACKLOG)."""
    import time
    monkeypatch.setattr(files, "CHUNK", 2048)
    real_data = files.Receive.data
    pieces = []

    # A pause every 16th piece, not a tiny one at every piece: before Python
    # 3.11 a sleep on Windows lasts at least a timer tick (up to 15.6 ms), and
    # 3,072 of those outlasted the test (CI, Python 3.8).
    def slow_data(self, index, text):
        pieces.append(index)
        if len(pieces) % 16 == 0:
            time.sleep(0.004)
        real_data(self, index, text)
    monkeypatch.setattr(files.Receive, "data", slow_data)
    # Six megabytes in 2 KB pieces: 3,072 of them. It looks like a lot for
    # BACKLOG = 32, and it is NOT - shrinking it to 1.5 MB was tried, and
    # with the backlog wait deleted the test still PASSED, because the
    # connection's queue never filled. The size is what makes the queue
    # overflow, which is the whole property. Measured both ways rather than
    # reasoned about.
    big = tmp_path / "video.mp4"
    big.write_bytes(os.urandom(6 * 1024 * 1024))
    pair.hub.file_offers[4] = Offer([big])
    link = pair.aio.ch
    done = []
    threading.Thread(target=lambda: done.append(pair.aio.files_pull(4)), daemon=True).start()
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)        # the pointer crosses meanwhile
    pair.wait(lambda: pair.aio_cap.suppress[0] is True, what="the crossing, mid-copy")
    # Ninety seconds, and it is not generosity. This takes 1.5 s on Python
    # 3.11 and about FIFTY on CI's Windows Python 3.8, which is what made it
    # fail at 30: send_over waits for the backlog in time.sleep(0.002)
    # steps, and before 3.11 a sleep on Windows lasts at least a timer tick
    # of up to 15.6 ms - 3,072 pieces of that is a minute of waiting, all of
    # it in the sleep floor rather than in any real work. (The "copy was
    # stopped" error in that CI log was the fixture tearing the pair down
    # afterwards, not the cause.)
    pair.wait(lambda: done, timeout=90, what="the big copy")
    assert (tmp_path / "aio" / files.FOLDER / "video.mp4").read_bytes() == big.read_bytes()
    assert pair.aio.ch is link, "the link was not touched"


def test_a_copy_no_longer_offered_is_said_so(pair):
    with pytest.raises(FilesError, match="no longer offered"):
        pair.aio.files_pull(99)


def test_the_hub_hangs_up_once_the_copy_is_dealt_with(pair):
    """A files connection is proved and sealed like a link, so it must never
    be read as one: once the copy is dealt with (here, refused), the hub hangs
    up - nothing sent on it after that is read, let alone taken as input."""
    ch, _ = pair.aio._files_channel("pull", 99)          # a copy not offered
    try:
        ch.sock.settimeout(5)
        assert ch.recv()["t"] == "ferr"
        assert ch.recv() is None, "the hub hung up"
    finally:
        ch.close()


def test_a_wrong_password_opens_no_files_connection(pair, src, tmp_path):
    pair.hub.file_offers[5] = Offer([src / "letter.docx"])
    pair.aio.pin = "wrong-words-for-this-group"
    with pytest.raises(FilesError, match="wrong password"):
        pair.aio.files_pull(5)
    assert not (tmp_path / "aio" / files.FOLDER / "letter.docx").exists()
    assert list(pair.hub.links) == ["aio"], "the link itself is untouched"


def test_a_hub_that_cannot_prove_the_password_gets_nothing(pair, src, monkeypatch):
    """Something at the hub's address that answers like a hub but cannot
    prove it knows the password must get neither a copy nor a file."""
    import socket as socket_mod
    from link import protocol, secure
    srv = socket_mod.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    seen = []

    def impostor():
        conn, _ = srv.accept()
        ch = protocol.LineChannel(conn)
        _, dh_pub = secure.keypair()
        ch.send(protocol.auth("laptop", protocol.nonce(), None, dh=dh_pub))
        seen.append(ch.recv())
        ch.send({"t": "files_ok", "v": protocol.VERSION, "node": "laptop",
                 "proof": "0" * 64})
        seen.append(ch.recv())        # anything the member sends after that
        ch.close()
    t = threading.Thread(target=impostor, daemon=True)
    t.start()
    link = pair.aio.links["laptop"]
    monkeypatch.setattr(link, "addr", ("127.0.0.1", srv.getsockname()[1]))
    pair.aio.file_offers[6] = Offer([src / "letter.docx"])
    with pytest.raises(FilesError, match="could not prove"):
        pair.aio.files_push(6)
    t.join(5)                         # it has seen the member hang up
    srv.close()
    assert seen and seen[0].get("t") == "hello"
    assert seen[1:] == [None], "nothing was sent to it after its bad proof"


# ------------------------------------- the clipboard, end to end (4.4)
# The pair's clipboards are stand-ins (test_node_live), so a copy here is a
# copy on one node's board and a paste is what lands on the other's.
def test_a_file_copied_on_the_member_is_on_the_hubs_clipboard(pair, src, tmp_path):
    dest = tmp_path / "laptop" / files.FOLDER
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    pair.wait(lambda: pair.hub_board.text == (clip.FILES, [str(dest / "letter.docx")]),
              what="the file on the hub's clipboard")
    assert (dest / "letter.docx").read_bytes() == (src / "letter.docx").read_bytes()


def test_a_folder_copied_on_the_hub_comes_to_the_member_with_the_pointer(pair, src, tmp_path):
    dest = tmp_path / "aio" / files.FOLDER
    pair.hub_board.copy((clip.FILES, [str(src / "Album")]))
    pair.wait(lambda: pair.aio.clip._files_waiting, what="the copy announced")
    import time
    time.sleep(1.0)                   # the pointer is still on the hub
    assert not dest.exists(), "fetched before the pointer came"
    pair.hub_cap.sink.on_pointer(0, 384, -5, 0)         # over to the member
    pair.wait(lambda: pair.aio_board.text == (clip.FILES, [str(dest / "Album")]),
              what="the folder on the member's clipboard")
    assert tree(dest / "Album") == tree(src / "Album")


def test_files_copied_on_another_member_are_not_taken_from_the_hub(pair, src, tmp_path):
    """The hub passes a third computer's announcement on, but not its files
    (yet): the member must not ask the hub for that copy's number, which
    may well be one of the hub's own copies."""
    pair.hub.file_offers[3] = Offer([src / "letter.docx"])
    pair.aio.clip.on_message({"t": "clipmeta", "origin": "desk", "seq": 3,
                              "formats": [clip.FILES], "bytes": 5000, "from": "laptop"})
    pair.aio.clip.pointer_here()
    import time
    time.sleep(1.0)
    assert not (tmp_path / "aio").exists(), "took the hub's own copy for another's"
    assert any("would have to come through laptop" in line for line in pair.logs["aio"]), \
        pair.logs["aio"][-6:]


def test_files_that_arrive_are_not_sent_back(pair, src, tmp_path):
    dest = tmp_path / "laptop" / files.FOLDER
    pair.aio_board.copy((clip.FILES, [str(src / "letter.docx")]))
    pair.wait(lambda: pair.hub_board.text == (clip.FILES, [str(dest / "letter.docx")]),
              what="the file on the hub's clipboard")
    import time
    time.sleep(1.5)                   # several clipboard ticks on both
    assert pair.aio_board.text == (clip.FILES, [str(src / "letter.docx")]), \
        "the hub sent the file it had just received back to the member"
    assert not (tmp_path / "aio").exists()


# ------------------------------------------------------- progress, and the end
def test_a_copy_being_received_shows_its_progress_and_then_how_it_ended(pair, src):
    pair.hub.file_offers[1] = Offer([src / "Album", src / "letter.docx"])
    seen, said = [], []
    pair.aio.on_event = lambda kind, info: said.append((kind, info))
    pair.aio.files_pull(1, progress=lambda done, total: seen.append(dict(pair.aio.files_now)))
    assert seen and all(s["way"] == "in" and s["who"] == "laptop" for s in seen)
    assert seen[-1]["done"] == seen[-1]["total"] > 0
    assert pair.aio.files_now is None
    last = pair.aio.files_last
    assert (last["ok"], last["way"], last["who"], last["items"]) == (True, "in", "laptop", 2)
    assert last["paste"] is False and seen[-1]["paste"] is False, "into the folder"
    assert [k for k, _ in said] == ["files_in"] and said[0][1]["items"] == 2
    pair.wait(lambda: pair.hub.files_last, what="the hub to note the copy it sent")
    assert (pair.hub.files_last["ok"], pair.hub.files_last["way"]) == (True, "out")


def test_a_copy_that_fails_is_kept_with_the_reason(pair):
    with pytest.raises(FilesError, match="no longer offered"):
        pair.aio.files_pull(99)
    last = pair.aio.files_last
    assert last["ok"] is False and "no longer offered" in last["why"]
    assert pair.aio.files_now is None


def test_a_copy_that_left_something_out_says_so_where_it_arrives(pair, src, monkeypatch):
    real = Path.iterdir

    def iterdir(self):
        if self == src / "Album" / "inner":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)
    monkeypatch.setattr(Path, "iterdir", iterdir)
    said = []
    pair.aio.on_event = lambda kind, info: said.append((kind, info))
    pair.hub.file_offers[1] = Offer([src / "Album"])
    pair.aio.files_pull(1)
    last = pair.aio.files_last
    assert last["ok"] and last["left_n"] == 1 and last["left"] == ["Album/inner/"]
    assert said[-1][0] == "files_in" and said[-1][1]["left_n"] == 1
    assert any("could not come" in line for line in pair.logs["aio"]), pair.logs["aio"][-5:]


# ---------------------------- changed between the copy and the paste
def test_a_paste_gets_the_files_as_they_are_at_the_paste(pair, src, tmp_path):
    pair.hub.file_offers[1] = Offer([src / "Album"])       # copied ...
    (src / "Album" / "list.txt").unlink()                  # ... changed ...
    (src / "Album" / "later.txt").write_text("added after the copy")
    pair.aio.files_pull(1)                                 # ... and pasted
    dest = tmp_path / "aio" / files.FOLDER
    assert tree(dest / "Album") == tree(src / "Album")
    assert pair.aio.files_last["ok"] and pair.aio.files_last["left_n"] == 0


def test_a_file_gone_during_the_copy_is_named_and_the_rest_arrive(pair, src, tmp_path,
                                                                 monkeypatch):
    """The copy that failed whole on the maintainer's laptop (2026-11-02): one
    file of a folder deleted before its turn came."""
    real = Offer.fresh

    def fresh(self):
        now = real(self)
        (src / "Album" / "list.txt").unlink()          # listed, then gone
        return now
    monkeypatch.setattr(Offer, "fresh", fresh)
    pair.hub.file_offers[1] = Offer([src / "Album", src / "letter.docx"])
    pair.aio.files_pull(1)
    dest = tmp_path / "aio" / files.FOLDER
    assert (dest / "letter.docx").read_bytes() == (src / "letter.docx").read_bytes()
    assert (dest / "Album" / "inner" / "photo.jpg").read_bytes() == \
        (src / "Album" / "inner" / "photo.jpg").read_bytes()
    assert not (dest / "Album" / "list.txt").exists()
    last = pair.aio.files_last
    assert last["ok"] and last["left_n"] == 1 and last["left"] == ["Album/list.txt"]
    assert any("could not come" in m and "Album/list.txt (gone)" in m
               for m in pair.logs["aio"]), pair.logs["aio"][-5:]
    pair.wait(lambda: any("could not go" in m and "Album/list.txt (gone)" in m
                          for m in pair.logs["hub"]), what="the sender to say it too")


def test_a_copy_gone_altogether_says_so_at_the_other_end(pair, src):
    """Not "the connection dropped": the reason, from the side that knows it."""
    pair.hub.file_offers[1] = Offer([src / "letter.docx"])
    (src / "letter.docx").unlink()
    with pytest.raises(FilesError, match="no longer there"):
        pair.aio.files_pull(1)
    assert "no longer there" in pair.aio.files_last["why"]


def test_a_receiver_that_stops_stops_the_sender_with_its_reason(pair, tmp_path, monkeypatch):
    """The disk fills a few pieces in, say: nothing half-written is left,
    the sender is told why - and stops reading then, not after the last
    piece of what may be a gigabyte."""
    monkeypatch.setattr(files, "CHUNK", 2048)
    big = tmp_path / "video.mp4"
    big.write_bytes(os.urandom(6 * 1024 * 1024))           # 3,072 pieces
    real_data = files.Receive.data

    def data(self, index, text):
        if self.received > 10 * 2048:
            raise OSError(28, "No space left on device")
        real_data(self, index, text)
    monkeypatch.setattr(files.Receive, "data", data)
    read = []
    real_pieces = Offer.pieces

    def pieces(self, chunk=None, **kw):
        for piece in real_pieces(self, chunk, **kw):
            read.append(1)
            yield piece
    monkeypatch.setattr(Offer, "pieces", pieces)
    pair.hub.file_offers[4] = Offer([big])
    with pytest.raises(OSError):
        pair.aio.files_pull(4)
    assert not list((tmp_path / "aio").rglob("*" + files.PART)), "nothing half-written"
    pair.wait(lambda: any("aio: could not save it: No space left on device" in m
                          for m in pair.logs["hub"]), what="the sender to hear why")
    assert len(read) < 1500, f"the sender read {len(read)} of 3,072 pieces for nothing"


def test_what_arrives_is_written_as_the_person(pair, src, tmp_path, monkeypatch):
    """Both ways a copy arrives - a member taking the hub's, the hub taking
    a member's - it is written with the person's rights
    (userdirs.writing_as_person), never the service's own."""
    writing = Reading()
    pair.hub.writing_as = pair.aio.writing_as = writing
    real = files.receive_over
    calls = []

    def receive_over(*a, **kw):
        calls.append(threading.get_ident() in writing.inside)
        return real(*a, **kw)
    monkeypatch.setattr(files, "receive_over", receive_over)
    got = []
    pair.hub.on_files = lambda tops, who: got.append(tops)
    pair.hub.file_offers[1] = Offer([src / "letter.docx"])
    pair.aio.files_pull(1)
    pair.aio.file_offers[2] = Offer([src / "letter.docx"])
    pair.aio.files_push(2)
    pair.wait(lambda: got, what="the hub to have the copy")
    assert calls == [True, True]
    assert (tmp_path / "aio" / files.FOLDER / "letter.docx").exists()
    assert (tmp_path / "laptop" / files.FOLDER / "letter.docx").exists()
