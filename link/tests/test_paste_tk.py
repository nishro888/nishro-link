"""The Linux paste helper's own rules (paste_tk.py), which run anywhere: what
GNOME's Files is handed, that a paste asks for the copy once, and when the
staged files can no longer be in use. Answering the real clipboard needs
GNOME's, and is for the AIO."""
import json
import sys
import threading
import time
import types

import pytest

from link import clip, paste_tk


def test_files_is_handed_a_copy_of_file_addresses_never_a_move():
    tops = ["/home/r/.cache/nishro-link/pasting/ab-3/My Album",
            "/home/r/.cache/nishro-link/pasting/ab-3/চিঠি.txt"]
    text = paste_tk.gnome_copied(tops)
    lines = text.split("\n")
    assert lines[0] == "copy"
    assert lines[1] == "file:///home/r/.cache/nishro-link/pasting/ab-3/My%20Album"
    assert lines[2].startswith("file:///home/r/.cache/nishro-link/pasting/ab-3/%E0%A6")
    assert paste_tk.uri_list(tops) == "".join(line + "\r\n" for line in lines[1:])


def test_a_paste_asks_once_and_gets_the_files_when_they_are_all_here():
    asked = []
    promise = paste_tk.Promise(4, asked.append)
    threading.Timer(0.1, promise.event, args=({"t": "done", "tops": ["/s/a"]},)).start()
    assert promise.wait(timeout=5) == ["/s/a"]
    assert promise.wait(timeout=5) == ["/s/a"]
    assert asked == [4], "asked for once"


def test_stand_ins_are_handed_over_at_once_and_nothing_is_asked():
    """Files reads the list at every look: with stand-ins (standins.py) that
    reading moves nothing - opening them is the paste."""
    asked = []
    promise = paste_tk.Promise(4, asked.append, standins=["/s/a", "/s/Album"])
    t0 = time.monotonic()
    assert promise.wait(timeout=5) == ["/s/a", "/s/Album"]
    assert time.monotonic() - t0 < 0.5 and asked == []
    promise.event({"t": "done", "tops": ["/s/.nishro-fetching/a"]})
    assert promise.wait(timeout=5) == ["/s/a", "/s/Album"], "still the stand-ins"


def test_stand_ins_handed_over_stay_while_a_paste_could_be_taking_them():
    """Nothing here learns of a paste of stand-ins: once Files was given
    them, they stay GRACE_S after the clipboard moves on."""
    promise = paste_tk.Promise(4, lambda seq: None, standins=["/s/a"])
    promise.released = 100.0
    assert promise.finished(100.0), "never handed over: nothing can be pasting them"
    promise.handed = 95.0
    assert not promise.finished(100.0 + paste_tk.GRACE_S - 1)
    assert promise.finished(100.0 + paste_tk.GRACE_S)


def test_a_copy_that_failed_gives_nothing_to_paste():
    promise = paste_tk.Promise(4, lambda seq: None)
    threading.Timer(0.1, promise.event, args=({"t": "failed", "why": "gone"},)).start()
    assert promise.wait(timeout=5) is None


def test_staged_files_stay_while_a_paste_could_still_be_reading_them():
    promise = paste_tk.Promise(4, lambda seq: None)
    assert not promise.finished(100.0), "on the clipboard: kept"
    promise.released = 100.0
    assert promise.finished(100.0), "never pasted: nothing reads them"
    promise.asked, promise.handed = True, 90.0
    assert not promise.finished(100.0 + paste_tk.GRACE_S - 1)
    assert promise.finished(100.0 + paste_tk.GRACE_S)
    promise.handed = 200.0                  # whichever came later counts
    assert not promise.finished(100.0 + paste_tk.GRACE_S)
    assert promise.finished(200.0 + paste_tk.GRACE_S)


class Child:
    """Stands in for the picture's process: what it was told, line by line."""

    def __init__(self, broken=False):
        self.lines, self.broken = [], broken
        self.stdin = self

    def write(self, data):
        if self.broken:
            raise BrokenPipeError("it has gone")
        self.lines.append(json.loads(data.decode("utf-8")))

    def flush(self):
        pass


def test_the_drag_picture_starts_at_the_first_drag_and_is_told_line_by_line():
    """Files another computer is dragging, the pointer here: their picture
    (dragpic_gtk) is a process of its own, started only when one is wanted."""
    started = []

    def start():
        started.append(Child())
        return started[-1]
    pic = paste_tk.PictureProcess(start)
    pic.send({"t": "picture_at", "x": 5, "y": 6})           # no picture yet: nothing
    pic.send({"t": "picture", "info": None})
    assert started == []
    pic.send({"t": "picture", "info": {"n": 2, "names": ["a.txt"]}})
    pic.send({"t": "picture_at", "x": 300, "y": 200})
    pic.send({"t": "picture", "info": None})
    assert len(started) == 1
    assert started[0].lines == [{"t": "picture", "info": {"n": 2, "names": ["a.txt"]}},
                                {"t": "at", "x": 300, "y": 200},
                                {"t": "picture", "info": None}]


def test_a_picture_process_that_went_is_started_again_by_the_next_drag():
    children = [Child(broken=True), Child()]
    pic = paste_tk.PictureProcess(lambda: children.pop(0))
    pic.send({"t": "picture", "info": {"n": 1}})            # it had gone
    assert pic.proc is None
    pic.send({"t": "picture", "info": {"n": 1}})
    assert pic.proc is not None and pic.proc.lines == [{"t": "picture", "info": {"n": 1}}]


class Talking(Child):
    """A drag helper that also says things back, as dragpic_gtk does."""

    def __init__(self, says=()):
        super().__init__()
        self.stdout = [(json.dumps(m) + "\n").encode("utf-8") for m in says] + [b"not json\n"]


def test_the_drop_pad_is_told_and_what_it_says_goes_on():
    """Files dragged from here: the drag helper holds the pad as well. It is
    told where to stand; that it is up, and what was dragged onto it and
    dropped, go on to the service - and nothing else it might print."""
    told = []
    child = Talking([{"t": "pad_up"},
                     {"t": "dragging", "paths": ["/home/p/a.txt"]},
                     {"t": "dropped", "paths": ["/home/p/a.txt"], "extra": 1},
                     {"t": "something else"}])
    pic = paste_tk.PictureProcess(lambda: child, tell=told.append)
    pic.send({"t": "pad", "on": False, "linger": True})      # nothing up: nothing started
    assert pic.proc is None
    pic.send({"t": "pad", "on": True, "at": "parked", "linger": True, "x": 960, "y": 540})
    assert child.lines == [{"t": "pad", "on": True, "at": "parked", "linger": True,
                            "x": 960, "y": 540}]
    deadline = time.monotonic() + 5
    while len(told) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    assert told == [{"t": "pad_up"},
                    {"t": "dragging", "paths": ["/home/p/a.txt"]},
                    {"t": "dropped", "paths": ["/home/p/a.txt"]}]


def test_the_drag_helper_is_started_before_any_drag_needs_it():
    """The pad must be up the moment a drag crosses: GTK takes a while to
    load, so the helper starts with the paste helper - once."""
    started = []
    pic = paste_tk.PictureProcess(lambda: started.append(Child()) or started[-1])
    pic.warm()
    pic.warm()
    assert len(started) == 1 and pic.proc is started[0]


def test_the_sign_by_the_pointer_goes_to_the_drag_helper_which_draws_it():
    """signs.py; drawn by dragpic_gtk.Sign. Started for one if it is not up."""
    started = []
    pic = paste_tk.PictureProcess(lambda: started.append(Child()) or started[-1])
    pic.send({"t": "sign", "text": "Copied", "icon": "copy", "x": 300, "y": 200,
              "extra": "ignored"})
    pic.send({"t": "sign", "text": "x" * 200, "icon": "warn", "x": "7", "y": None})
    assert len(started) == 1
    assert started[0].lines == [
        {"t": "sign", "text": "Copied", "icon": "copy", "x": 300, "y": 200},
        {"t": "sign", "text": "x" * 60, "icon": "warn", "x": 7, "y": 0}]


def test_with_no_display_to_open_it_says_so_in_one_line(monkeypatch, capsys):
    """Seen on the AIO (2026-12-27): a helper started as the person logged
    out found the display gone, and its traceback put twenty lines in the
    journal at every logout. One line, and it ends."""
    tk = pytest.importorskip("tkinter")

    def no_display():
        raise tk.TclError('couldn\'t connect to display ":0"')
    monkeypatch.setattr(tk, "Tk", no_display)
    ch = types.SimpleNamespace(send=lambda m: None, recv=lambda: None, close=lambda: None)
    assert paste_tk.run(ch) == 1
    said = capsys.readouterr()
    lines = (said.out + said.err).strip().splitlines()
    assert len(lines) == 1 and '":0"' in lines[0], lines


# =========================================== text, at a paste (2026-12-29)
def test_text_is_asked_for_once_and_comes_in_pieces():
    asked = []
    promise = paste_tk.Promise(5, asked.append, "text")
    for i, part in ((1, "ঠি and more"), (0, "চি")):
        threading.Timer(0.1, promise.event,
                        args=({"t": "value", "i": i, "n": 2, "v": part},)).start()
    assert promise.wait_value(timeout=5) == "চিঠি and more"
    assert promise.wait_value(timeout=5) == "চিঠি and more"
    assert asked == [5]


def test_a_text_paste_that_failed_gives_nothing():
    promise = paste_tk.Promise(5, lambda seq: None, "text")
    threading.Timer(0.1, promise.event, args=({"t": "failed", "why": "gone"},)).start()
    assert promise.wait_value(timeout=5) is None


def test_each_kind_is_answered_as_its_own_types_only():
    """Text copied over there is no file to paste in a folder: the
    clipboard lists text, and no file types - as when it is copied here."""
    files, text = paste_tk.handlers("files"), paste_tk.handlers("text")
    assert set(files) == {"x-special/gnome-copied-files", "text/uri-list"}
    assert {"UTF8_STRING", "STRING", "text/plain;charset=utf-8"} <= set(text)
    assert not set(files) & set(text)
    assert text["UTF8_STRING"] == "UTF8_STRING" and text["STRING"] == "STRING"
    assert "text" in paste_tk.HOLDS and "image" not in paste_tk.HOLDS


def test_the_linux_helper_offers_to_hold_files_only():
    """GNOME reads every copy the moment it is made (mutter's clipboard
    manager: text/plain and image/*, at each change of owner), and KDE's
    Klipper too: a promise of text would be brought at the copy anyway, and
    cost a helper kept up. Files' types no clipboard manager reads."""
    assert paste_tk.KINDS == ("files",)


def test_a_text_promise_is_done_with_as_soon_as_it_leaves_the_clipboard():
    """Nothing reads text after Tk has handed it over - unlike staged
    files, which Files copies on afterwards."""
    promise = paste_tk.Promise(5, lambda seq: None, "text")
    promise.asked, promise.handed, promise.released = True, 100.0, 100.0
    assert promise.finished(100.0)


class Recorded:
    """Tk as serve() uses it: each `selection handle` written down, type ->
    the command that answers it."""

    _w = "."

    def __init__(self):
        self.handled = {}
        self.tk = self

    def call(self, *args):
        args = list(args)
        self.handled[args[args.index("-type") + 1]] = args[-1]


def test_every_promise_carries_the_mark_the_service_looks_for():
    """The service asks the clipboard's list of types for it (clip.marked):
    it says the promise is still there, whatever this program has said."""
    root = Recorded()
    answers = {"x-special/gnome-copied-files": "f", "text/uri-list": "u",
               clip.PROMISE_MARK: "m"}
    for kind in ("files", "text"):
        paste_tk.serve(root, kind, answers, "t")
        assert root.handled[clip.PROMISE_MARK] == "m"


@pytest.mark.skipif(sys.platform == "win32", reason=(
    "On Windows, Tk taking the CLIPBOARD selection empties the real "
    "clipboard (devnotes/LESSONS.md); this helper is Linux's"))
def test_tk_lists_only_the_kind_on_offer_and_asks_for_it_only_when_read():
    """Tk's own selection, read from the same program - which Tk answers
    itself: the real `selection handle`, its removal with an empty command,
    and the answer asked for only by a read."""
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    try:
        root.withdraw()
        read = []
        answers = {t: root.register(lambda o, n, t=t: read.append(t) or "file:///x"[int(o):])
                   for t in ("x-special/gnome-copied-files", "text/uri-list")}
        text = root.register(lambda o, n: read.append("text") or "সালাম"[int(o):int(o) + int(n)])
        answers[clip.PROMISE_MARK] = root.register(lambda o, n: read.append("mark") or "7")
        paste_tk.serve(root, "text", answers, text)
        root.selection_own(selection="CLIPBOARD")
        targets = set(str(root.selection_get(selection="CLIPBOARD", type="TARGETS")).split())
        assert {"UTF8_STRING", "STRING", clip.PROMISE_MARK} <= targets
        assert not targets & {"x-special/gnome-copied-files", "text/uri-list"}
        assert read == [], "listing what is there asks for none of it"
        assert root.selection_get(selection="CLIPBOARD", type="UTF8_STRING") == "সালাম"
        assert read == ["text"]
        paste_tk.serve(root, "files", answers, text)
        targets = set(str(root.selection_get(selection="CLIPBOARD", type="TARGETS")).split())
        assert "x-special/gnome-copied-files" in targets and "UTF8_STRING" not in targets
        assert clip.PROMISE_MARK in targets
        assert "mark" not in read, "the list asks for none of it, the mark either"
    finally:
        root.destroy()


# ================================ a paste's window (progress_tk, 2026-12-30)
class FakeWindows:
    """progress_tk.Windows as the helper uses it: what it is told, and how
    often it is looked at - and, if `breaks`, all of it raises."""

    def __init__(self, breaks=False):
        self.told_, self.ticks, self.breaks = [], 0, breaks

    def told(self, msg):
        self.told_.append(msg)
        if self.breaks:
            raise RuntimeError("drawn wrong")

    def tick(self):
        self.ticks += 1
        if self.breaks:
            raise RuntimeError("drawn wrong again")


def _read(*msgs, promises):
    """paste_tk.read, given the service's `msgs` and then its going: what it
    left for the Tk thread, for the paste's window and for the pictures.
    No Tk: every test shares one interpreter (conftest), and a helper's own
    Tk() run here aborted Python on CI's Linux."""
    import queue as q
    feed = q.Queue()
    for msg in msgs + (None,):
        feed.put(msg)
    offers, shown, pictures = q.Queue(), [], []
    paste_tk.read(types.SimpleNamespace(recv=feed.get), offers,
                  types.SimpleNamespace(put=shown.append),
                  types.SimpleNamespace(send=pictures.append), promises)
    return offers, shown, pictures


def test_how_far_a_paste_has_come_goes_to_its_window_and_its_end_takes_it_away():
    progress = {"t": "progress", "seq": 9, "n": 10, "of": 100, "name": "a.iso", "who": "laptop"}
    done = {"t": "done", "seq": 9, "tops": []}
    failed = {"t": "failed", "seq": 10, "why": "the copy has gone"}
    events = []
    offers, shown, pictures = _read(progress, done, failed,
                                    promises={9: types.SimpleNamespace(event=events.append)})
    assert shown == [progress, done, failed]
    assert events[0] == done and progress not in events, "the promise: only how it ended"
    assert pictures == [] and offers.get_nowait() is None

    windows = FakeWindows()
    to = paste_tk.ToTheWindow(windows, say=lambda msg: None)
    for msg in shown:
        to.put(msg)
    to.tick()
    to.tick()
    assert windows.told_ == shown and windows.ticks == 2, "looked at every tick"


def test_a_window_that_goes_wrong_never_stops_the_clipboards_tick():
    """The helper's one tick is the clipboard's too: whatever goes wrong in
    a paste's window is said once in the log, and the tick goes on."""
    said, windows = [], FakeWindows(breaks=True)
    to = paste_tk.ToTheWindow(windows, said.append)
    for n in (1, 2, 3):
        to.put({"t": "progress", "seq": 9, "n": n, "of": 100})
    to.tick()                                   # raises nothing
    to.tick()
    assert len(windows.told_) == 3 and windows.ticks == 2
    logged = [m for m in said if m.get("t") == "log"]
    assert len(logged) == 1 and "drawn wrong" in logged[0]["msg"]
