"""The keyboard sign: where the typing goes now, said by the pointer
(signs.keyboard, Node._keyboard_moved).

Asked for (October): a sign when the keyboard moves to another computer.
The maintainer's choice (2026-12-29): "By the pointer, always" - the sign
by the arrow that Copied and Game mode use, every time the typing moves,
and a switch in Settings to turn it off. Two real nodes over a real link;
the drawing is played by the test (Drawn).
"""
import sys
import threading
import time

import pytest

from link import features, signs
from link.node import Node, NodeCore
from link.desk import simple

from test_node_live import FakeCapture, FakeInjector, Pair

KEYBOARD = "keyboard"


class Drawn(list):
    def __call__(self, text, icon, x, y):
        self.append((text, icon))

    def keyboard(self):
        return [t for t, i in self if i == KEYBOARD]


@pytest.fixture
def pair():
    p = Pair()
    p.hub.sign, p.aio.sign = Drawn(), Drawn()
    try:
        yield p
    finally:
        p.stop()


def to_the_aio(p):
    p.hub_cap.sink.on_pointer(0, 384, -5, 0)               # over the laptop's left edge
    p.wait(lambda: p.hub_core.cursor_is_remote(), what="the pointer on the AIO")


def test_what_it_says():
    assert signs.keyboard("aio") == ("Keyboard \u2192 aio", KEYBOARD)
    assert len(signs.keyboard("x" * 200)[0]) == 60
    assert KEYBOARD in signs.ICONS


def test_the_computer_the_pointer_comes_to_says_the_typing_goes_there(pair):
    pair.start().connected()
    time.sleep(0.3)
    assert pair.hub.sign.keyboard() == [] and pair.aio.sign.keyboard() == [], \
        "connecting moves no keyboard"
    to_the_aio(pair)
    pair.wait(lambda: pair.aio.sign.keyboard() == ["Keyboard \u2192 aio"],
              what="the sign on the AIO")
    assert pair.hub.sign.keyboard() == [], "the laptop's screen has no pointer to show it by"
    pair.hub_cap.sink.on_pointer(0, 384, 2500, 0)          # across the AIO and back
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), what="the pointer home")
    pair.wait(lambda: pair.hub.sign.keyboard() == ["Keyboard \u2192 laptop"],
              what="the sign at home")
    time.sleep(0.3)
    assert pair.aio.sign.keyboard() == ["Keyboard \u2192 aio"], "said once each time"


def test_moving_on_the_same_computer_says_nothing(pair):
    pair.start().connected()
    to_the_aio(pair)
    pair.wait(lambda: pair.aio.sign.keyboard(), what="the sign on the AIO")
    for _ in range(5):
        pair.hub_cap.sink.on_pointer(0, 384, 40, 10)        # about the AIO's screen
        pair.hub_cap.sink.on_pointer(0, 384, -40, -10)
    time.sleep(0.4)
    assert pair.aio.sign.keyboard() == ["Keyboard \u2192 aio"]


def test_a_link_that_drops_brings_the_keyboard_home_and_says_so(pair):
    pair.start().connected()
    to_the_aio(pair)
    pair.aio.stop()
    pair.wait(lambda: not pair.hub_core.cursor_is_remote(), timeout=8,
              what="the pointer brought home")
    pair.wait(lambda: pair.hub.sign.keyboard() == ["Keyboard \u2192 laptop"],
              what="the sign at home")


def test_switched_off_it_says_nothing(pair):
    pair.aio.set_features("full", dict(features.switches({}), keyboard_sign=False))
    pair.start().connected()
    to_the_aio(pair)
    time.sleep(0.5)
    assert pair.aio.sign == []


def test_other_signs_are_not_switched_off_with_it(pair):
    """Two switches: the keyboard sign off leaves Copied and Pasted, and
    the other way round."""
    pair.aio.set_features("full", dict(features.switches({}), copy_signs=False))
    pair.start().connected()
    to_the_aio(pair)
    pair.wait(lambda: pair.aio.sign.keyboard(), what="the keyboard sign, still on")


# ------------------------------------------------------- off the input path
@pytest.fixture
def node():
    core = NodeCore("laptop", simple("laptop", (1920, 1080), "aio", (1920, 1080), "right"),
                    {"may_drive": True, "may_be_driven": True, "claim": "motion"},
                    is_hub=True, side="right")
    n = Node(core, FakeCapture(), FakeInjector(), port=0)
    yield n
    n.stop()


def test_a_slow_drawing_never_holds_up_the_pointer(node, monkeypatch):
    """Looked at on every movement (Node._apply): one comparison there, and
    the drawing - a message to the desk agent or the paste helper - on a
    thread of its own (P1: nothing blocks the input's way)."""
    let_go, drawn = threading.Event(), []

    def slow(text, icon, x, y):
        let_go.wait(5)
        drawn.append(text)
    node.sign = slow
    remote = [True]
    monkeypatch.setattr(node.core, "cursor_is_remote", lambda: remote[0])
    node._keyboard_moved()                  # over there
    remote[0] = False
    t0 = time.monotonic()
    node._keyboard_moved()                  # it comes here
    assert time.monotonic() - t0 < 0.1
    let_go.set()
    deadline = time.monotonic() + 5
    while not drawn and time.monotonic() < deadline:
        time.sleep(0.01)
    assert drawn == ["Keyboard \u2192 laptop"]


def test_nothing_is_said_before_the_first_look(node, monkeypatch):
    """At the start the pointer is somewhere already: it has moved nowhere."""
    drawn = Drawn()
    node.sign = drawn
    monkeypatch.setattr(node.core, "cursor_is_remote", lambda: False)
    node._keyboard_moved()
    time.sleep(0.2)
    assert drawn == []


# ------------------------------------------------------------ switched how
def test_on_in_full_and_in_lite_where_it_costs_nothing():
    assert features.switches({})["keyboard_sign"] is True
    assert features.switches({"mode": "lite"})["keyboard_sign"] is (sys.platform == "win32")


def test_where_the_paste_helper_draws_it_the_helper_is_kept_up_for_it(node):
    kept = []

    class Broker:
        def keep(self, on):
            kept.append(on)

        def owned(self):
            return False
    node.paste = Broker()
    node.sign_needs_helper = True
    off = dict(features.switches({"mode": "lite"}), copy_signs=False, drag_files=False)
    node.set_features("lite", dict(off, keyboard_sign=False))
    node.set_features("lite", dict(off, keyboard_sign=True))
    assert kept == [False, True]


def test_a_setting_saved_by_an_older_version_is_on():
    """An older version saved no such switch."""
    assert features.switches({"copy_signs": True, "drag_files": False})["keyboard_sign"] is True
