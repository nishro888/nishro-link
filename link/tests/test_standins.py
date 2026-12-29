"""Files from another computer held as stand-ins until a paste opens them
(standins.py) - on Linux, where Files reads a promise's list at every look.

Asked for (2026-12-29): "Ubuntu or Windows or anyone shouldn't start copying
unless user [does] it". The kernel's side is played here by FakeFan: the
stand-ins are real files, and an "open" is put in its queue as fanotify would.
The last test is the real thing, as root on Linux only.
"""
import itertools
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from link import files, standins

OTHER = os.getpid() + 1                 # a program that is not the service: Files


class FakeFan:
    """fanotify, as the test says: marks written down, opens queued, answers
    kept. An event's descriptor here is a number standing for the open."""

    def __init__(self):
        self.marked, self.unmarked = [], []
        self.answers = {}               # descriptor -> allowed?
        self.q = queue.Queue()
        self.closed = False
        self._inodes = {}
        self._fds = itertools.count(1000)

    def mark(self, handle, folder):
        self.marked.append((handle, folder))

    def unmark(self, path, folder):
        self.unmarked.append(str(path))

    def events(self, timeout):
        try:
            return [self.q.get(timeout=min(timeout, 0.05))]
        except queue.Empty:
            return []

    def inode(self, fd):
        return self._inodes[fd]

    def answer(self, fd, allow):
        self.answers[fd] = allow

    def close(self):
        self.closed = True

    def open(self, path, pid=OTHER):
        """Something opens `path`: its descriptor, answered later."""
        fd = next(self._fds)
        st = os.lstat(path)
        self._inodes[fd] = (st.st_dev, st.st_ino)
        self.q.put((fd, pid))
        return fd


def wait_for(cond, what, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.02)
    pytest.fail(f"timed out waiting for {what}")


TOPS = [{"n": "letter.docx", "d": False, "s": 5000},
        {"n": "Album", "d": True, "s": 200009}]


@pytest.fixture
def held(tmp_path):
    fan, said, opened = FakeFan(), [], []
    s = standins.StandIns(fan, log=said.append)
    s.said, s.opened = said, opened
    paths = s.make("copy", tmp_path / "staging" / "1", TOPS,
                   on_open=lambda: opened.append(time.monotonic()))
    try:
        yield s, fan, [Path(p) for p in paths]
    finally:
        s.close()


def fetched(tmp_path, name, data=None, folder=None):
    """What the fetch brought, beside the stand-ins."""
    real = tmp_path / "fetching" / name
    real.parent.mkdir(parents=True, exist_ok=True)
    if folder:
        for rel, body in folder.items():
            (real / rel).parent.mkdir(parents=True, exist_ok=True)
            (real / rel).write_bytes(body)
    else:
        real.write_bytes(data)
    return real


# ======================================================== the stand-ins
def test_stand_ins_have_the_names_and_sizes_said_and_nothing_in_them(held):
    s, fan, (letter, album) = held
    assert letter.name == "letter.docx" and album.name == "Album"
    assert letter.stat().st_size == 5000, "Files shows the size, and its progress uses it"
    assert letter.read_bytes() == bytes(5000), "nothing fetched: nothing in it"
    assert album.is_dir() and list(album.iterdir()) == []
    assert [folder for _, folder in fan.marked] == [False, True], "each one watched"


def test_names_are_cleaned_as_the_fetch_cleans_them(tmp_path):
    """Named as a fresh fetch will name them (files.top_names), or the
    content could not find its stand-in."""
    s = standins.StandIns(FakeFan(), log=lambda m: None)
    try:
        paths = s.make("c", tmp_path / "s", [{"n": "a?b.txt", "d": False, "s": 1},
                                             {"n": "A_b.txt", "d": False, "s": 1}])
        assert [Path(p).name for p in paths] == ["a_b.txt", "A_b (2).txt"]
        assert paths and [Path(p).name for p in paths] == files.top_names(
            [{"n": "a?b.txt"}, {"n": "A_b.txt"}])
    finally:
        s.close()


@pytest.mark.parametrize("bad", ["..", "a/b", ""])
def test_a_name_that_cannot_be_one_gives_no_stand_ins(tmp_path, bad):
    """And the copy comes as before - never a stand-in outside the folder."""
    s = standins.StandIns(FakeFan(), log=lambda m: None)
    try:
        assert s.make("c", tmp_path / "s", [{"n": bad, "d": False, "s": 1}]) is None
    finally:
        s.close()


def test_a_stand_in_already_there_is_never_reused(tmp_path):
    """Made new, or not at all: one put there before - a link, say - is not
    taken for ours."""
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "letter.docx").write_bytes(b"not ours")
    s = standins.StandIns(FakeFan(), log=lambda m: None)
    try:
        assert s.make("c", tmp_path / "s", TOPS) is None
        assert (tmp_path / "s" / "letter.docx").read_bytes() == b"not ours"
    finally:
        s.close()


# ============================================================== the opens
def test_an_open_by_the_service_itself_goes_through_at_once(held):
    s, fan, (letter, _) = held
    fd = fan.open(letter, pid=os.getpid())
    wait_for(lambda: fd in fan.answers, "the answer")
    assert fan.answers[fd] is True and s.opened == []


def test_another_programs_open_is_held_and_starts_the_paste_once(held):
    s, fan, (letter, album) = held
    a, b = fan.open(letter), fan.open(album)
    wait_for(lambda: s.opened, "the paste to start")
    time.sleep(0.3)
    assert len(s.opened) == 1, "one paste, however many opens"
    assert a not in fan.answers and b not in fan.answers, "held till their content is in"


def test_a_file_put_in_place_is_read_through_the_open_that_waited(held, tmp_path):
    """The open Files is held on is of the stand-in itself: the bytes go into
    it. Renamed over it, the file would be another, and that open would read
    the empty stand-in."""
    s, fan, (letter, _) = held
    fd = fan.open(letter)
    wait_for(lambda: s.opened, "the paste")
    body = os.urandom(5000)
    with open(letter, "rb") as waiting:             # what Files has open
        real = fetched(tmp_path, "letter.docx", body)
        os.utime(real, (1_600_000_000, 1_600_000_000))
        assert s.ready("copy", "letter.docx", real)
        assert waiting.read() == body
    assert fan.answers[fd] is True
    assert not real.exists(), "moved, not kept twice"
    assert int(letter.stat().st_mtime) == 1_600_000_000, "dated as the original"
    assert str(letter) in fan.unmarked, "no longer watched"
    again = fan.open(letter)
    wait_for(lambda: again in fan.answers, "a later open")
    assert fan.answers[again] is True


def test_a_folder_gets_what_was_in_it_moved_in(held, tmp_path):
    s, fan, (_, album) = held
    fd = fan.open(album)
    wait_for(lambda: s.opened, "the paste")
    real = fetched(tmp_path, "Album", folder={"inner/photo.jpg": b"p" * 9, "list.txt": b"l"})
    assert s.ready("copy", "Album", real)
    assert (album / "inner" / "photo.jpg").read_bytes() == b"p" * 9
    assert (album / "list.txt").read_bytes() == b"l"
    assert not real.exists() and fan.answers[fd] is True


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows removes no file that is open; stand-ins are Linux's")
def test_a_file_put_where_a_stand_in_was_is_left_alone(held, tmp_path):
    """The content goes into the stand-in made, through its own descriptor -
    the file the open that waited is on - never into whatever has its name
    now. A check by inode number let it through on CI's Linux: the new file
    was given the removed one's number."""
    s, fan, (letter, _) = held
    fd = fan.open(letter)
    wait_for(lambda: s.opened, "the paste")
    letter.unlink()
    letter.write_bytes(b"someone else's")
    assert s.ready("copy", "letter.docx", fetched(tmp_path, "letter.docx", b"x" * 5000))
    assert letter.read_bytes() == b"someone else's"
    assert fan.answers[fd] is True, "its own content is in the stand-in it opened"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows removes no file that is open; stand-ins are Linux's")
def test_the_content_is_read_through_an_open_made_before_the_name_changed(held, tmp_path):
    """What Files holds is the stand-in itself: renamed away meanwhile, it
    still reads the content."""
    s, fan, (letter, _) = held
    with open(letter, "rb") as files_open:
        letter.rename(letter.with_name("moved.docx"))
        assert s.ready("copy", "letter.docx", fetched(tmp_path, "letter.docx", b"y" * 5000))
        assert files_open.read() == b"y" * 5000


def test_every_stand_in_is_closed_once_settled_dropped_or_stopped(tmp_path):
    """Each is open from when it is made; none is left open after."""
    fan = FakeFan()
    s = standins.StandIns(fan, log=lambda m: None)
    s.make("a", tmp_path / "a", TOPS)
    s.make("b", tmp_path / "b", TOPS)
    s.make("c", tmp_path / "c", TOPS)
    tops = lambda key: s._copies[key].tops
    a, b, c = tops("a"), tops("b"), tops("c")
    assert all(t.fd is not None for t in a if not t.folder)
    s.ready("a", "letter.docx", fetched(tmp_path, "letter.docx", b"z" * 5000))
    s.fail("a", None, "gone")
    s.drop("b")
    s.close()
    assert all(t.fd is None for t in a + b + c)


def test_an_item_that_will_not_come_has_its_opens_refused_now_and_later(held):
    s, fan, (letter, album) = held
    a = fan.open(letter)
    wait_for(lambda: s.opened, "the paste")
    s.fail("copy", "letter.docx", "gone over there")
    assert fan.answers[a] is False, "Files is told it cannot have it - not left waiting"
    b = fan.open(letter)
    wait_for(lambda: b in fan.answers, "a later open")
    assert fan.answers[b] is False
    c = fan.open(album)
    time.sleep(0.2)
    assert c not in fan.answers, "the others still come"


def test_nothing_coming_refuses_the_open(tmp_path, monkeypatch):
    monkeypatch.setattr(standins, "WATCH_S", 0.05)
    fan = FakeFan()
    s = standins.StandIns(fan, log=lambda m: None, idle_s=0.3)
    try:
        letter = Path(s.make("c", tmp_path / "s", TOPS, on_open=lambda: None)[0])
        fd = fan.open(letter)
        wait_for(lambda: fd in fan.answers, "the refusal", timeout=3)
        assert fan.answers[fd] is False
    finally:
        s.close()


def test_while_something_comes_the_open_waits_on(tmp_path, monkeypatch):
    """A big file arrives for minutes with no file finished: its pieces say
    it is still coming (moved), and the open waits."""
    monkeypatch.setattr(standins, "WATCH_S", 0.05)
    fan = FakeFan()
    s = standins.StandIns(fan, log=lambda m: None, idle_s=0.3)
    try:
        letter = Path(s.make("c", tmp_path / "s", TOPS, on_open=lambda: None)[0])
        fd = fan.open(letter)
        end = time.monotonic() + 1.0
        while time.monotonic() < end:
            s.moved("c")
            time.sleep(0.05)
        assert fd not in fan.answers
        assert s.ready("c", "letter.docx", fetched(tmp_path, "letter.docx", b"y" * 5000))
        assert fan.answers[fd] is True
    finally:
        s.close()


def test_the_watch_sleeps_while_nothing_is_held(held):
    """It looks each second only while a paste waits (features.LOOPS)."""
    s, fan, (letter, _) = held
    assert not s._held.is_set()
    fan.open(letter)
    wait_for(s._held.is_set, "the watch woken")
    s.fail("copy", None, "stopped")
    wait_for(lambda: not s._held.is_set(), "asleep again", timeout=3)


def test_a_copy_dropped_refuses_what_waits_and_is_no_longer_watched(held):
    s, fan, (letter, album) = held
    fd = fan.open(letter)
    wait_for(lambda: s.opened, "the paste")
    s.drop("copy")
    assert fan.answers[fd] is False
    assert {str(letter), str(album)} <= set(fan.unmarked)
    assert not s.has("copy")
    later = fan.open(letter)
    wait_for(lambda: later in fan.answers, "an open of what is not ours any more")
    assert fan.answers[later] is True


def test_stopping_lets_every_held_open_go(held):
    """Allowed, and so its descriptor closed: fanotify closing lets the
    kernel pass it, but the descriptor is this process's."""
    s, fan, (letter, album) = held
    fd = fan.open(letter)
    wait_for(lambda: s.opened, "the paste started")
    s.close()
    assert fan.answers.get(fd) is True and fan.closed


def test_a_reader_that_fails_lets_everything_through(tmp_path):
    """Were it to stop, every open of a stand-in would wait for it: what goes
    wrong there closes fanotify, which lets everything go."""
    fan, said = FakeFan(), []

    def broken(timeout):
        raise OSError("gone wrong")
    fan.events = broken
    s = standins.StandIns(fan, log=said.append)
    wait_for(lambda: fan.closed, "fanotify closed")
    assert any("let go" in m for m in said)
    assert s.make("c", tmp_path / "s", TOPS) is None, "and no more stand-ins"


# ============================================ a folder's tree (grow)
# Files copies a folder file by file: with its tree in its stand-in, each
# file held only until it has come, its progress moves file by file - asked
# for by the maintainer (2026-12-29): the receiving computer's own file
# manager shows a paste's progress.
ALBUM = [("inner", True, 0, 1), ("inner/photo.jpg", False, 200000, 2),
         ("list.txt", False, 9, 3)]


@pytest.fixture
def tree_held(tmp_path):
    fan, wanted = FakeFan(), []
    s = standins.StandIns(fan, log=lambda m: None)
    paths = s.make("copy", tmp_path / "staging" / "1", TOPS, on_open=lambda: None,
                   on_want=wanted.append)
    s.wanted = wanted
    try:
        yield s, fan, [Path(p) for p in paths]
    finally:
        s.close()


def held_open(s, fd):
    """Until the open `fd` is held: the reader takes it on a thread of its
    own (seen on CI's Linux: a copy dropped before then let it through - as
    it should, being no longer watched)."""
    wait_for(lambda: any(fd in t.held for h in list(s._copies.values()) for t in h.every()),
             "the open held")


def test_a_folder_gets_its_tree_once_listed_and_its_open_goes_on(tree_held):
    s, fan, (letter, album) = tree_held
    first = fan.open(str(album))                        # Files: the paste starts
    time.sleep(0.2)
    assert first not in fan.answers, "held until the list has come"
    assert s.grow("copy", "Album", ALBUM)
    wait_for(lambda: first in fan.answers, "the folder's open let through")
    assert fan.answers[first] is True
    photo = album / "inner" / "photo.jpg"
    assert photo.stat().st_size == 200000 and photo.read_bytes() == bytes(200000), \
        "each file a stand-in of its size, with nothing in it yet"
    assert (album / "list.txt").stat().st_size == 9
    assert [f for _, f in fan.marked].count(False) == 3, "each file watched"


def test_each_file_of_the_tree_is_held_until_it_has_come_and_asked_for_first(
        tree_held, tmp_path):
    s, fan, (letter, album) = tree_held
    fan.open(str(letter))                               # the paste, started
    s.grow("copy", "Album", ALBUM)
    listed = album / "list.txt"
    fd = fan.open(str(listed))
    wait_for(lambda: s.wanted == [3], "asked for first")
    time.sleep(0.2)
    assert fd not in fan.answers, "held until it has come"
    assert s.ready_file("copy", 3, fetched(tmp_path, "list.txt", b"one\ntwo\n."))
    wait_for(lambda: fd in fan.answers, "let through")
    assert fan.answers[fd] is True and listed.read_bytes() == b"one\ntwo\n."
    again = fan.open(str(listed))
    wait_for(lambda: again in fan.answers, "a later open")
    assert fan.answers[again] is True and s.wanted == [3], "come: not asked for again"


def test_a_top_level_file_opened_before_the_list_came_is_asked_for_once_it_has(tree_held):
    s, fan, (letter, album) = tree_held
    fan.open(str(album))                                # the paste
    fd = fan.open(str(letter))
    held_open(s, fd)
    assert s.wanted == [], "its place in the list is not known yet"
    s.number("copy", "letter.docx", 4)
    assert s.wanted == [4]
    assert fd not in fan.answers


def test_a_file_of_the_tree_that_will_not_come_is_refused_and_the_rest_wait_on(tree_held):
    s, fan, (letter, album) = tree_held
    fan.open(str(letter))
    s.grow("copy", "Album", ALBUM)
    gone = fan.open(str(album / "list.txt"))
    other = fan.open(str(album / "inner" / "photo.jpg"))
    s.fail_file("copy", 3, "gone")
    wait_for(lambda: gone in fan.answers, "refused")
    assert fan.answers[gone] is False
    time.sleep(0.2)
    assert other not in fan.answers, "the rest wait on"
    s.fail("copy", None, "the copy failed")
    wait_for(lambda: other in fan.answers, "refused with the copy")
    assert fan.answers[other] is False


def test_a_tree_of_too_many_files_is_held_whole_as_before(tree_held):
    s, fan, (letter, album) = tree_held
    s.tree_max = 1
    first = fan.open(str(album))
    assert not s.grow("copy", "Album", ALBUM)
    time.sleep(0.2)
    assert first not in fan.answers and list(album.iterdir()) == []


def test_a_tree_that_cannot_be_made_leaves_nothing_of_it(tree_held):
    s, fan, (letter, album) = tree_held
    (album / "list.txt").write_bytes(b"in the way")         # a stand-in is never reused
    assert not s.grow("copy", "Album", ALBUM)
    assert sorted(p.name for p in album.iterdir()) == ["list.txt"], "what it made, gone"


def test_it_says_whether_something_waits_for_the_copy(tree_held):
    """While an open is held, Files waits: the paste's progress is said by
    the pointer then, and only then (paste.py)."""
    s, fan, (letter, album) = tree_held
    assert not s.waiting("copy") and not s.waiting("another")
    fd = fan.open(str(letter))
    held_open(s, fd)
    assert s.waiting("copy")
    s.fail("copy", None, "the copy failed")
    assert not s.waiting("copy")


def test_a_copy_dropped_lets_go_of_its_trees_stand_ins(tree_held):
    s, fan, (letter, album) = tree_held
    fan.open(str(letter))
    s.grow("copy", "Album", ALBUM)
    waiting = fan.open(str(album / "list.txt"))
    held_open(s, waiting)
    s.drop("copy")
    wait_for(lambda: waiting in fan.answers, "refused")
    assert fan.answers[waiting] is False
    assert str(album / "list.txt") in fan.unmarked
    with s._lock:
        assert not s._inodes and not s._copies


def test_once_its_files_have_come_the_folders_fetch_goes(tree_held, tmp_path):
    s, fan, (letter, album) = tree_held
    fan.open(str(letter))
    s.grow("copy", "Album", ALBUM)
    real = fetched(tmp_path, "Album", folder={"inner/photo.jpg": b"p", "list.txt": b"l"})
    assert s.ready_file("copy", 2, real / "inner" / "photo.jpg")
    assert s.ready_file("copy", 3, real / "list.txt")
    assert s.ready("copy", "Album", real)
    assert not real.exists(), "its folders, left empty, gone"
    assert (album / "inner" / "photo.jpg").read_bytes() == b"p"


# ================================================ the real one, as root
def _real_fanotify():
    if sys.platform != "linux" or os.geteuid() != 0:
        return None
    return standins.available(log=lambda m: None)


@pytest.mark.skipif(_real_fanotify() is None,
                    reason="fanotify's permission events: Linux, as root (the AIO)")
def test_the_kernel_holds_another_programs_open_until_the_file_is_in(tmp_path):
    s = standins.StandIns(standins.available(log=print), log=print)
    try:
        letter = Path(s.make("c", tmp_path / "s", [{"n": "letter.txt", "d": False, "s": 11}],
                             on_open=lambda: None)[0])
        cat = subprocess.Popen(["cat", str(letter)], stdout=subprocess.PIPE)
        time.sleep(0.5)
        assert cat.poll() is None, "held"
        assert s.ready("c", "letter.txt", fetched(tmp_path, "letter.txt", b"hello there"))
        out, _ = cat.communicate(timeout=5)
        assert out == b"hello there"
        refused = Path(s.make("d", tmp_path / "t", [{"n": "gone.txt", "d": False, "s": 3}],
                              on_open=lambda: None)[0])
        cat = subprocess.Popen(["cat", str(refused)], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
        time.sleep(0.3)
        s.fail("d", None, "gone")
        assert cat.wait(timeout=5) != 0
    finally:
        s.close()


REAL = pytest.mark.skipif(_real_fanotify() is None,
                          reason="fanotify's permission events: Linux, as root (the AIO)")


@REAL
def test_the_kernel_holds_a_folders_open_until_its_content_is_in(tmp_path):
    """Files opens a folder to copy it: held as a file is (FAN_ONDIR), and
    its content moved into the very folder made (by its descriptor)."""
    s = standins.StandIns(standins.available(log=print), log=print)
    try:
        album = Path(s.make("c", tmp_path / "s", [{"n": "Album", "d": True, "s": 2}],
                            on_open=lambda: None)[0])
        ls = subprocess.Popen(["ls", str(album)], stdout=subprocess.PIPE)
        time.sleep(0.5)
        assert ls.poll() is None, "held"
        real = fetched(tmp_path, "Album", folder={"a.txt": b"a", "inner/b.txt": b"b"})
        assert s.ready("c", "Album", real)
        out, _ = ls.communicate(timeout=5)
        assert out.split() == [b"a.txt", b"inner"]
    finally:
        s.close()


@REAL
def test_the_kernel_lets_a_grown_folder_be_listed_and_holds_each_file(tmp_path):
    """The tree in the folder's stand-in: listed at once once grown, each
    file's open held until that file is in."""
    s = standins.StandIns(standins.available(log=print), log=print)
    try:
        album = Path(s.make("c", tmp_path / "s", [{"n": "Album", "d": True, "s": 3}],
                            on_open=lambda: None)[0])
        ls = subprocess.Popen(["ls", str(album)], stdout=subprocess.PIPE)
        time.sleep(0.5)
        assert ls.poll() is None, "held until the list has come"
        assert s.grow("c", "Album", [("a.txt", False, 1, 1), ("inner", True, 0, 2),
                                     ("inner/b.txt", False, 2, 3)])
        out, _ = ls.communicate(timeout=5)
        assert out.split() == [b"a.txt", b"inner"]
        cat = subprocess.Popen(["cat", str(album / "inner" / "b.txt")], stdout=subprocess.PIPE)
        time.sleep(0.5)
        assert cat.poll() is None, "the file held"
        assert s.ready_file("c", 3, fetched(tmp_path, "b.txt", b"bb"))
        out, _ = cat.communicate(timeout=5)
        assert out == b"bb"
    finally:
        s.close()


@REAL
def test_a_real_open_starts_the_paste_and_waits_for_it(tmp_path):
    """The whole way, as in use: another program's open is held, starts the
    paste on a thread of its own, and goes on once that has put the file in."""
    s = standins.StandIns(standins.available(log=print), log=print)
    real = fetched(tmp_path, "letter.txt", b"from the other computer")
    try:
        letter = Path(s.make("c", tmp_path / "s", [{"n": "letter.txt", "d": False, "s": 23}],
                             on_open=lambda: s.ready("c", "letter.txt", real))[0])
        out = subprocess.run(["cat", str(letter)], stdout=subprocess.PIPE, timeout=10).stdout
        assert out == b"from the other computer"
    finally:
        s.close()


@REAL
def test_this_processs_own_opens_go_through_and_stopping_lets_the_rest_go(tmp_path):
    """The service's own open of a stand-in - clearing the staging folder -
    is never held; and stopping lets another program's held open go."""
    s = standins.StandIns(standins.available(log=print), log=print)
    letter = Path(s.make("c", tmp_path / "s", [{"n": "letter.txt", "d": False, "s": 3}],
                         on_open=lambda: None)[0])
    got = []
    t = threading.Thread(target=lambda: got.append(letter.read_bytes()), daemon=True)
    t.start()
    t.join(5)
    assert got == [bytes(3)], "our own open was held"
    cat = subprocess.Popen(["cat", str(letter)], stdout=subprocess.PIPE)
    time.sleep(0.5)
    assert cat.poll() is None, "held"
    s.close()
    out, _ = cat.communicate(timeout=5)
    assert cat.returncode == 0 and out == bytes(3)
