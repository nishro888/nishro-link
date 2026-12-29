"""The sign by the pointer - Copied, Cut, Pasted (signs.py, Node._sign_*).

Asked for (2026-12-23): "on copy/cut/paste, mouse arrow's tail should have
a signal ... as a sign of successfull copy/cut/paste". What matters most is
that it is never shown for something that did not happen; how it is drawn
is tested with each drawing (test_sign_win.py, test_dragpic_gtk.py).
"""
import queue
import sys
import time

import pytest

from link import features, signs
from link.clip import ClipboardSync
from link.desk import simple
from link.motion import Cursor
from link.node import Node, NodeCore

from test_clip import FakeBoard
from test_node_live import FakeCapture, FakeInjector

CTRL, SHIFT, ALT, ALTGR, WIN = 29, 42, 56, 100, 125
C, X, V, INSERT, DELETE = 46, 45, 47, 110, 111


# ----------------------------------------------------------- the shortcuts
def press(keys, *codes):
    """Codes pressed in turn and held; what the last one meant."""
    what = None
    for code in codes:
        what = keys.key(code, 1)
    return what


@pytest.mark.parametrize("codes, means", [
    ((CTRL, C), "copy"), ((CTRL, X), "cut"), ((CTRL, V), "paste"),
    ((97, C), "copy"),                                   # the right Ctrl
    ((CTRL, SHIFT, C), "copy"), ((CTRL, SHIFT, V), "paste"),   # terminals
    ((CTRL, INSERT), "copy"), ((SHIFT, INSERT), "paste"), ((SHIFT, DELETE), "cut"),
    ((133,), "copy"), ((137,), "cut"), ((135,), "paste"),     # keys of their own
    ((C,), None), ((V,), None), ((INSERT,), None), ((DELETE,), None),
    ((CTRL, SHIFT, INSERT), None), ((CTRL, DELETE), None),
    ((CTRL, ALT, C), None), ((ALTGR, CTRL, V), None), ((WIN, V), None),
    ((CTRL, WIN, C), None),
])
def test_what_each_shortcut_means(codes, means):
    assert press(signs.Shortcuts(), *codes) == means


def test_a_repeat_or_a_release_means_nothing_new():
    keys = signs.Shortcuts()
    assert press(keys, CTRL, C) == "copy"
    assert keys.key(C, 2) is None, "held down: still the one copy"
    assert keys.key(C, 0) is None


def test_a_modifier_let_go_of_is_not_held():
    keys = signs.Shortcuts()
    press(keys, CTRL)
    keys.key(CTRL, 0)
    assert keys.key(C, 1) is None
    press(keys, SHIFT, CTRL)
    keys.key(SHIFT, 0)
    assert keys.key(INSERT, 1) == "copy", "Ctrl alone is held now"


def test_ctrl_on_one_keyboard_and_c_on_the_other_is_a_copy_here_too():
    """Both reach this computer's programs, which see Ctrl+C - so does this."""
    keys = signs.Shortcuts()
    keys.key(CTRL, 1)                 # held here
    assert keys.key(C, 1) == "copy"   # pressed over there, played here


# ------------------------------------------------------- what it says, how
def test_what_it_says():
    assert signs.copied() == ("Copied", "copy")
    assert signs.copied(cut=True) == ("Cut", "cut")
    assert signs.pasted("aio") == ("Pasted from aio", "paste")
    assert len(signs.pasted("x" * 200)[0]) == 60
    assert signs.NOT_PASTED == ("Not pasted", "warn")
    from link import game
    assert {i for _t, i in (signs.copied(), signs.copied(True), signs.pasted("a"),
                            signs.NOT_PASTED, game.sign(True), game.sign(False),
                            signs.keyboard("a"))
            } == set(signs.ICONS)


def test_a_paste_waited_on_says_how_far_it_has_come():
    assert signs.pasting("laptop", 0.456) == ("Pasting from laptop\u2026 45%", "paste")
    assert signs.pasting("laptop", 0) == ("Pasting from laptop\u2026 0%", "paste")
    assert signs.pasting("laptop", 1.0)[0].endswith(" 99%"), "100% is \"Pasted from\""
    long = signs.pasting("x" * 200, 0.5)[0]
    assert len(long) <= 60 and long.endswith(" 50%"), "the name is cut, not the share"
    assert signs.PASTING_S < signs.HOLD_S, "said again before it fades: it stays up"


def test_it_comes_in_stays_and_fades_then_is_gone():
    assert signs.opacity(-1) == 0 and signs.opacity(0) == 0
    rising = [signs.opacity(t / 1000) for t in range(0, int(signs.IN_S * 1000), 10)]
    assert rising == sorted(rising) and rising[-1] < signs.OPACITY
    assert signs.opacity(signs.IN_S + signs.HOLD_S / 2) == signs.OPACITY
    start = signs.IN_S + signs.HOLD_S
    falling = [signs.opacity(start + t / 1000) for t in range(0, int(signs.OUT_S * 1000), 10)]
    assert falling == sorted(falling, reverse=True) and falling[-1] < 10
    assert signs.opacity(start + signs.OUT_S + 0.001) is None
    assert start + signs.OUT_S < 1.5, "a second and a bit: a sign, not a message"


WORK = (0, 0, 1920, 1040)                  # a 1080 screen, its taskbar off


def test_it_stands_at_the_tail_of_the_arrow():
    assert signs.place((500, 400), (90, 28), WORK) == (500 + 14, 400 + 20)
    assert signs.place((500, 400), (90, 28), WORK, scale=2.0) == (500 + 28, 400 + 40)


def test_where_there_is_no_room_it_goes_left_or_above_and_stays_on_the_screen():
    x, y = signs.place((1900, 400), (90, 28), WORK)
    assert x + 90 <= 1900 and y == 420, "to the left of the pointer"
    x, y = signs.place((500, 1030), (90, 28), WORK)
    assert y + 28 <= 1030 and x == 514, "above it, clear of the taskbar"
    x, y = signs.place((1919, 1039), (90, 28), WORK)
    assert 0 <= x <= 1920 - 90 and 0 <= y <= 1040 - 28
    assert signs.place((-1900, 10), (90, 28), (-1920, 0, 0, 1080))[0] >= -1920


# ---------------------------------------------------------- the node's part
class Drawn(list):
    def __call__(self, text, icon, x, y):
        self.append((text, icon))


@pytest.fixture
def node():
    core = NodeCore("laptop", simple("laptop", (1920, 1080), "aio", (1920, 1080), "right"),
                    {"may_drive": True, "may_be_driven": True, "claim": "motion"},
                    is_hub=True, side="right")
    n = Node(core, FakeCapture(), FakeInjector(), port=0)
    n.sign = Drawn()
    n.board = FakeBoard()
    n.clip = ClipboardSync("laptop", read=n.board.read, write=n.board.write,
                           seq_fn=n.board.sequence)
    yield n
    n.stop()


def linux(n):
    """No change counter: a look runs a program."""
    n.clip = ClipboardSync("aio", read=n.board.read, write=n.board.write,
                           seq_fn=lambda: None)


def asked(n):
    """What the keys put on the clipboard's queue for a sign."""
    out = []
    while True:
        try:
            out.append(n._clip_q.get_nowait())
        except queue.Empty:
            return out


def typed(n, *codes):
    for code in codes:
        n.on_key(code, 1)
    for code in reversed(codes):
        n.on_key(code, 0)


def from_aio(n, text="from over there", who="aio"):
    """Text copied on another computer, arrived on this clipboard."""
    n.clip.poll()
    get = n.clip.on_message({"t": "clipmeta", "origin": who, "seq": 7,
                             "formats": ["text"], "bytes": len(text), "from": who})
    assert get and get[0]["t"] == "clipget"
    n.clip.on_message({"t": "clipdata", "seq": 7, "format": "text", "i": 0, "n": 1,
                       "v": text, "from": who})
    assert n.board.text == text


def run_copy(n, copy=True, looks=6):
    """The clipboard's thread, ticking, after the shortcut was put there."""
    for msg in asked(n):
        n._sign_asked(msg)
    if copy:
        n.board.copy("something new")
    for _ in range(looks):
        n._clip_look()
        n._sign_looks()


def test_a_copy_typed_here_is_signed_once_the_clipboard_changes(node):
    typed(node, CTRL, C)
    assert [m["t"] for m in asked(node)] == ["_copy"]
    typed(node, CTRL, C)
    run_copy(node)
    assert node.sign == [("Copied", "copy")]


def test_a_cut_is_signed_as_a_cut(node):
    typed(node, CTRL, X)
    run_copy(node)
    assert node.sign == [("Cut", "cut")]


def test_a_copy_that_changed_nothing_has_no_sign(node):
    """Ctrl+C in a terminal stops a program; Shift+Delete in a file manager
    deletes. Neither puts anything on the clipboard."""
    typed(node, CTRL, C)
    run_copy(node, copy=False)
    assert node.sign == [] and node._sign_due is not None
    node._sign_due["until"] = time.monotonic() - 0.01
    node._sign_looks()
    assert node._sign_due is None and node.sign == [], "forgotten, never shown late"


def test_a_change_seen_well_before_the_shortcut_is_not_its_copy(node):
    node.board.copy("copied a while ago")
    node._clip_look()
    node.clip.changed_at -= signs.EARLY_S + 0.5
    typed(node, CTRL, C)
    run_copy(node, copy=False)
    assert node.sign == []


def test_the_same_thing_copied_again_is_signed_where_there_is_a_counter(node):
    node.board.copy("the same")
    node._clip_look()
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    node.board.copy("the same")             # the counter moves; the text does not
    node._clip_look()
    node._sign_looks()
    assert node.sign == [("Copied", "copy")]


def test_keys_played_here_for_another_computer_are_typed_here_too(node):
    """The laptop's keyboard, the pointer on the AIO: the AIO's programs got
    the Ctrl+C, and the AIO shows the sign."""
    for code, value in ((CTRL, 1), (C, 1), (C, 0), (CTRL, 0)):
        node._inject(("key", code, value))
    assert [m["t"] for m in asked(node)] == ["_copy"]


def test_keys_that_went_to_another_computer_are_not_signed_here(node, monkeypatch):
    monkeypatch.setattr(node.core, "cursor_is_remote", lambda: True)
    typed(node, CTRL, C)
    assert asked(node) == [], "that computer's programs got it: it signs it"


def test_the_pointer_gone_before_the_change_is_seen_shows_nothing(node, monkeypatch):
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    node.board.copy("copied")
    monkeypatch.setattr(node.core, "cursor_is_remote", lambda: True)
    node._clip_look()
    node._sign_looks()
    assert node.sign == [], "it would be shown on a screen nobody is looking at"


def test_switched_off_nothing_is_even_asked(node):
    node.set_features("full", dict(features.switches({}), copy_signs=False))
    typed(node, CTRL, C)
    assert asked(node) == []
    node.pasted("aio", True)
    assert node.sign == []


def test_a_paste_of_what_came_from_another_computer_is_signed(node):
    from_aio(node, who="desktop-1")
    typed(node, CTRL, V)
    run_copy(node, copy=False)
    assert node.sign == [("Pasted from desktop-1", "paste")]


def test_a_paste_of_a_copy_made_here_is_this_computers_own_business(node):
    node.board.copy("mine")
    node._clip_look()
    typed(node, CTRL, V)
    typed(node, SHIFT, INSERT)
    run_copy(node, copy=False)
    assert node.sign == []


def test_a_copy_made_here_since_without_a_shortcut_is_seen_at_the_paste(node):
    """Copied from a menu after the text from over there arrived: the paste
    gives that, not what came."""
    from_aio(node)
    node.board.copy("from the right-click menu")
    typed(node, CTRL, V)
    run_copy(node, copy=False)
    assert node.sign == []


def test_files_promised_from_over_there_are_signed_when_they_have_come(node):
    from_aio(node)
    node.clip.ours = lambda: True         # the paste helper's promise is on it
    typed(node, CTRL, V)
    run_copy(node, copy=False)
    assert node.sign == [], "the promise says how it went (paste.py)"
    node.pasted("aio", True)
    node.pasted("aio", False)
    assert node.sign == [("Pasted from aio", "paste"), ("Not pasted", "warn")]


def test_where_a_look_runs_a_program_a_copy_is_looked_at_a_few_times_at_most(node):
    linux(node)
    node.clip.poll()
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    at, looks = node._sign_due["at"], len(signs.LOOKS_S)
    assert node._sign_due["looks"] == [at + s for s in signs.LOOKS_S]
    assert looks <= 3, "each look runs programs"
    reads = node.board.reads
    node._sign_due["looks"] = [time.monotonic() + 60.0] * looks
    for _ in range(20):                    # every tick before their times
        node._clip_look()
        node._sign_looks()
    assert node.board.reads == reads, "not before its time"
    node._sign_due["looks"] = [0.0] * looks     # all their times come
    for _ in range(20):
        node._clip_look()
        node._sign_looks()
    assert node.board.reads == reads + looks and node.sign == []
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    node.board.copy("copied on Linux")
    node._sign_due["looks"] = [0.0]
    node._sign_looks()
    assert node.sign == [("Copied", "copy")]


def test_where_a_look_runs_a_program_a_copy_is_signed_about_as_soon_as_it_is_made(node):
    """Seen on the AIO (2026-12-29): a file copied in Files with Ctrl+C and
    the pointer taken to the laptop straight away. The first look came 0.25 s
    after the key; it found the copy, and the pointer already gone - so no
    sign, for two copies of three. A look there is two runs of xclip, 8 to
    18 ms each (measured on the AIO): the first comes almost at once now,
    as where a look is a function call."""
    linux(node)
    node.clip.poll()
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    node.board.copy("copied in Files")      # done as the key went down
    end = node._sign_due["at"] + 0.1
    while not node.sign:
        late = time.monotonic() >= end      # one look more after it, however slow
        node._clip_look()
        node._sign_looks()
        if late:
            break
        time.sleep(0.005)
    assert node.sign == [("Copied", "copy")]


def test_how_far_a_paste_has_come_is_signed_and_never_logged_when_missed(node):
    node.pasting("aio", 0.25)
    assert node.sign == [("Pasting from aio\u2026 25%", "paste")]
    node.core.cursor = Cursor(node.core.layout, "aio", 100, 100)    # gone over there
    node.pasting("aio", 0.5)
    assert node.sign == [("Pasting from aio\u2026 25%", "paste")]
    assert not [line for line in _drain_log(node) if "sign" in line], \
        "said again in a moment: not a sign missed"
    node.core.cursor = Cursor(node.core.layout, "laptop", 100, 100)
    node.set_features("full", dict(features.switches({}), copy_signs=False))
    node.pasting("aio", 0.75)
    assert node.sign == [("Pasting from aio\u2026 25%", "paste")], "switched off"


def test_a_sign_due_once_the_pointer_has_gone_is_said_in_the_log(node):
    """Nothing said why a sign had not come, so one missed after a quick move
    looked like one broken (2026-12-29). The keyboard sign is not said: it is
    missed whenever the pointer only passes through."""
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    node.board.copy("copied")
    node.core.cursor = Cursor(node.core.layout, "aio", 100, 100)    # gone over there
    node._clip_look()
    node._sign_looks()
    node.pasted("aio", True)
    node._keyboard_said()
    assert node.sign == []
    lines = [line for line in _drain_log(node) if "sign" in line]
    assert lines == ['the sign "Copied" was not shown: the pointer had gone to aio',
                     'the sign "Pasted from aio" was not shown: the pointer had gone to aio']


def test_the_clipboards_thread_ticks_faster_only_while_a_sign_waits(node):
    assert node._clip_wait() == 0.4
    typed(node, CTRL, C)
    for msg in asked(node):
        node._sign_asked(msg)
    assert node._clip_wait() == 0.05
    linux(node)
    assert 0.01 <= node._clip_wait() <= 0.4


def test_a_full_queue_costs_no_key(node):
    while True:
        try:
            node._clip_q.put_nowait({"t": "clipmeta"})
        except queue.Full:
            break
    typed(node, CTRL, C)                   # no exception: the key went on
    assert node._clip_q.full()


def test_a_link_cannot_ask_for_a_sign():
    """The reader puts only what starts with "clip" on the queue."""
    assert all(not t.startswith("clip") for t in ("_copy", "_cut", "_paste"))
    from link import node as node_module
    assert node_module.SIGN_ASKS == ("_copy", "_cut", "_paste")


def test_a_drawing_that_fails_is_said_in_the_log_and_nothing_else(node):
    def broken(*a):
        raise OSError("no desktop")
    node.sign = broken
    node.pasted("aio", True)               # no exception
    assert any("sign" in line for line in _drain_log(node))


def _drain_log(n):
    out = []
    while True:
        try:
            out.append(n._log_q.get_nowait())
        except queue.Empty:
            return out


# ------------------------------------------------------------ switched how
def test_on_in_full_and_in_lite_where_it_costs_nothing():
    assert features.switches({})["copy_signs"] is True
    assert features.switches({"mode": "lite"})["copy_signs"] is (sys.platform == "win32")


def test_where_the_paste_helper_draws_it_the_helper_is_kept_up_for_it(node):
    kept = []

    class Broker:
        def keep(self, on):
            kept.append(on)

        def owned(self):
            return False
    node.paste = Broker()
    lite = features.switches({"mode": "lite"})
    node.sign_needs_helper = True
    lite["keyboard_sign"] = False       # its own: test_keyboard_sign.py
    node.set_features("lite", dict(lite, copy_signs=False))
    node.set_features("lite", dict(lite, copy_signs=True))
    node.sign_needs_helper = False
    node.set_features("lite", dict(lite, copy_signs=True))
    assert kept == [False, True, False]


# ------------------------------------------------ two computers, linked
def test_copied_on_one_computer_and_pasted_on_the_other_both_are_signed():
    """The real clipboard thread on each side, over a real link. Copied on
    the laptop: signed there. The pointer taken to the AIO and Ctrl+V typed
    on the laptop's keyboard: the AIO's programs get it, and the AIO signs
    it."""
    from test_node_live import Pair
    p = Pair()
    p.hub.sign, p.aio.sign = Drawn(), Drawn()
    p.hub.keyboard_sign = p.aio.keyboard_sign = False   # test_keyboard_sign.py's
    try:
        p.start().connected()
        typed(p.hub, CTRL, C)
        p.hub_board.copy("copied on the laptop")
        p.wait(lambda: p.hub.sign == [("Copied", "copy")], what="the copy's sign")
        p.wait(lambda: p.aio_board.text == "copied on the laptop", what="the copy, there")
        typed(p.aio, CTRL, V)
        time.sleep(0.5)
        assert p.aio.sign == [], "the pointer is on the laptop: the AIO's keys went there"
        p.hub_cap.sink.on_pointer(0, 384, -5, 0)              # over the edge, to the AIO
        p.wait(lambda: p.hub_core.cursor_is_remote(), what="the pointer on the AIO")
        typed(p.hub, CTRL, V)
        p.wait(lambda: p.aio.sign == [("Pasted from laptop", "paste")],
               what="the paste's sign")
        typed(p.hub, CTRL, C)                   # nothing selected: nothing copied
        time.sleep(signs.WAIT_S + 0.3)
        assert p.hub.sign == [("Copied", "copy")], "the keys went to the AIO"
        assert p.aio.sign == [("Pasted from laptop", "paste")], \
            "no sign for a copy that did not happen"
    finally:
        p.stop()


def test_files_pasted_on_the_hub_while_the_members_mouse_drives_it_are_signed_there():
    """Checked on both computers (2026-12-29): files copied on the AIO, the
    pointer taken to the laptop with the AIO's own mouse, pasted there - no
    "Pasted from aio" was seen. The laptop signs where the pointer is,
    whoever's mouse put it there."""
    from test_node_live import Pair
    p = Pair()
    p.hub.sign, p.aio.sign = Drawn(), Drawn()
    p.hub.keyboard_sign = p.aio.keyboard_sign = False   # test_keyboard_sign.py's
    try:
        p.start().connected()
        p.aio_cap.sink.on_pointer(500, 500, 20, 0)        # the AIO's mouse takes it
        p.wait(lambda: p.aio_core.holds() and not p.aio_core.cursor_is_remote(),
               what="the pointer on the AIO, its mouse driving")
        p.aio_cap.sink.on_motion(5000, 0)                 # to its right edge
        p.aio_cap.sink.on_motion(30, 0)                   # and over, to the laptop
        p.wait(lambda: p.hub_core.cursor.screen == "laptop"
               and p.hub_core.baton.holder == "aio",
               what="the pointer on the laptop, driven by the AIO's mouse")
        p.hub.pasted("aio", True)                         # paste.py: the files are in
        assert p.hub.sign == [("Pasted from aio", "paste")]
        assert p.aio.sign == []
    finally:
        p.stop()


def test_text_promised_from_over_there_is_signed_at_each_paste_once_it_has_come(node):
    """The first paste brings it, and is signed as it comes (_clip_deliver);
    one after that is signed at its key - the clipboard still holds the
    promise, which is never read here."""
    from link import protocol
    node.clip.ours = lambda: True
    node.clip.offer_paste = lambda msg: True
    node.clip.deliver = lambda *a: None
    node.clip.on_message(protocol.clipmeta("aio", 4, ["text"], 2))
    typed(node, CTRL, V)
    run_copy(node, copy=False)
    assert node.sign == [], "not come yet: its arrival is signed"
    node.clip.on_message({"t": "_clipask", "seq": 4, "origin": "aio"})
    node.clip.on_message(protocol.clipdata(4, "text", 0, 1, "hi"))
    typed(node, CTRL, V)
    run_copy(node, copy=False)
    assert node.sign == [("Pasted from aio", "paste")]
