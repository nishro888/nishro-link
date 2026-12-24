"""Finding the pointer by shaking the mouse, and the latency work beside it.

Asked for: "sometimes the mouse is missing from sight - shaking the mouse
faster should focus it, like Windows PowerToys", and "still sometimes laggy".
The lag was measured on the two real machines: Wi-Fi power saving held one
packet in ten back 65 ms or more after a quiet moment (keep-awake, below), and
a thousand mouse reports a second were written to the network one by one
(batching, collapse).
"""
import contextlib
import socket
import subprocess
import sys
import threading
import time
import os

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from link import protocol                    # noqa: E402
from link.desk import simple                            # noqa: E402
from link.inject import locate_gnome                    # noqa: E402
from link.node import NodeCore                          # noqa: E402
from link.shake import Shake                            # noqa: E402


# ================================================================= shaking
def play(moves, rate=1000, start=0):
    """Feed (dx, dy) moves at `rate` a second; the times it fired, in ms."""
    s, fired = Shake(), []
    for i, (dx, dy) in enumerate(moves):
        t = start + i * 1000 // rate
        if s.feed(dx, dy, t):
            fired.append(t)
    return fired


def shake_x(seconds=0.7, speed=18, every_ms=70, rate=1000, first=1):
    """Back and forth along x: `speed` px per report, turning every_ms."""
    out, d = [], first
    for i in range(int(seconds * rate)):
        if i and i % every_ms == 0:
            d = -d
        out.append((d * speed, 0))
    return out


def test_a_shake_is_noticed_once():
    fired = play(shake_x())
    assert len(fired) == 1 and fired[0] < 700


def test_a_shake_up_and_down_counts_too():
    moves = [(y, x) for x, y in shake_x()]
    assert len(play(moves)) == 1


def test_a_long_fast_drag_is_not_a_shake():
    assert play([(25, 3)] * 800) == []


@pytest.mark.parametrize("turns_per_second", [1, 2.5, 4, 6])
def test_circles_are_not_a_shake_however_fast(turns_per_second):
    import math
    moves = []
    for i in range(1500):
        a = i / 1000 * 2 * math.pi * turns_per_second
        moves.append((round(20 * math.cos(a)), round(20 * math.sin(a))))
    assert play(moves) == []


def test_a_diagonal_shake_counts():
    moves = [(dx, dx) for dx, _ in shake_x(speed=14)]
    assert len(play(moves)) == 1


def test_a_zigzag_across_the_screen_is_not_a_shake():
    moves = [(14, dx) for dx, _ in shake_x(speed=14)]
    assert play(moves) == []


def test_a_slow_wiggle_is_not_a_shake():
    assert play(shake_x(speed=2, rate=125, every_ms=40)) == []


def test_one_shake_one_spotlight_then_again_after_a_while():
    moves = shake_x(seconds=1.2)
    assert len(play(moves)) == 1, "shaking on does not fire again at once"
    later = shake_x(seconds=3.5)
    assert len(play(later)) >= 2


def test_movement_before_a_rest_is_forgotten():
    s = Shake()
    for i, (dx, dy) in enumerate(shake_x(seconds=0.2)):
        s.feed(dx, dy, i)
    # a long rest, then a single ordinary move
    assert not s.feed(5, 0, 10_000) and not s.feed(5, 0, 10_030)


def test_a_mouse_at_1000_reports_a_second_costs_little():
    s = Shake()
    moves = shake_x(seconds=2)
    t0 = time.perf_counter()
    for i, (dx, dy) in enumerate(moves):
        s.feed(dx, dy, i)
    per = (time.perf_counter() - t0) / len(moves) * 1e6
    assert per < 25, f"{per:.1f} µs a report"


# ============================================================ finding it
def core_on_aio():
    lay = simple("laptop", (1366, 768), "aio", (1920, 1080), "left")
    core = NodeCore("laptop", lay, {}, is_hub=True, clock=lambda: core_on_aio.t)
    core_on_aio.t = 0
    core.online.add("aio")
    core.local_pointer("laptop", 5, 400, -10, 0)
    core.local_pointer("laptop", 0, 400, -10, 0)
    return core


core_on_aio.t = 0


def shake_core(core, remote=True):
    acts = []
    for i, (dx, dy) in enumerate(shake_x(speed=6, first=-1)):
        core_on_aio.t = 1000 + i
        if remote:
            acts.append(core.local_motion(dx, dy))
        else:
            acts.append(core.local_pointer("laptop", 600, 400, dx, dy))
    return acts


def test_shaking_while_the_pointer_is_on_another_machine_tells_that_machine():
    core = core_on_aio()
    assert core.cursor.screen == "aio"
    finds = [m for a in shake_core(core) for m in a.send if m.get("t") == "find"]
    assert len(finds) == 1
    assert finds[0]["to"] == "aio" and finds[0]["s"] == "aio"


def test_the_machine_told_shows_it_where_the_pointer_is():
    lay = simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    aio = NodeCore("aio", lay, {}, is_hub=False)
    a = aio.on_message(protocol.find("aio", 0.5, 0.25))
    assert ("spotlight", 960, 270) in a.inject


def test_a_find_for_another_machine_shows_nothing_here():
    lay = simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    aio = NodeCore("aio", lay, {}, is_hub=False)
    assert not aio.on_message(protocol.find("laptop", 0.5, 0.5)).inject


def test_shaking_on_this_machine_shows_it_here():
    core = core_on_aio()
    core.local_pointer("aio", 0, 0, 0, 0)            # ignored: not ours
    core.cursor.warp("laptop", 600, 400)
    core.local_pointer("laptop", 600, 400, 1, 0)     # the cursor is home
    spots = [i for a in shake_core(core, remote=False) for i in a.inject
             if i[0] == "spotlight"]
    assert len(spots) == 1


def test_movement_that_only_asks_for_control_does_not_count():
    lay = simple("aio", (1920, 1080), "laptop", (1366, 768), "right")
    aio = NodeCore("aio", lay, {}, is_hub=False, clock=lambda: core_on_aio.t)
    assert not aio.holds()
    finds = [m for a in shake_core(aio) for m in a.send if m.get("t") == "find"]
    assert finds == []


def test_it_can_be_turned_off():
    core = core_on_aio()
    core.find_on_shake = False
    assert not [m for a in shake_core(core) for m in a.send if m.get("t") == "find"]


def test_find_from_the_menu_needs_no_shake():
    core = core_on_aio()
    a = core.find()
    assert [m["to"] for m in a.send if m["t"] == "find"] == ["aio"]


# ================================================ the Linux ripple (GNOME)
class Keys:
    def __init__(self):
        self.pressed = []

    def key(self, code, down):
        self.pressed.append((code, down))


def fake_gsettings(value="false", code=0):
    calls = []

    def run(args, **kw):
        calls.append(args[1:])
        out = value if args[1] == "get" else ""
        return type("R", (), {"returncode": code, "stdout": out + "\n"})
    return run, calls


def test_gnome_locate_pointer_is_turned_on_for_the_moment_and_back_off():
    run, calls = fake_gsettings("false")
    keys = Keys()
    assert locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert [c[0] for c in calls] == ["get", "set", "set"]
    assert calls[1][-1] == "true" and calls[2][-1] == "false"
    assert keys.pressed == [(29, True), (29, False)], "a lone Ctrl, down and up"


def test_a_setting_that_was_on_is_left_alone():
    run, calls = fake_gsettings("true")
    assert locate_gnome(Keys(), settle=0, restore_after=0, run=run)
    assert [c[0] for c in calls] == ["get"]


def test_without_gnome_nothing_is_pressed():
    run, _ = fake_gsettings(code=1)
    keys = Keys()
    assert not locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert keys.pressed == []


class Logged(Keys):
    """Keys with the service's log, as the node gives it (`on_log`)."""

    def __init__(self):
        super().__init__()
        self.lines = []
        self.on_log = self.lines.append


class Watched(Logged):
    """Keys that tell when a Ctrl has come back up, and at what time."""

    def __init__(self):
        super().__init__()
        self.up = threading.Event()
        self.ups = []

    def key(self, code, down):
        super().key(code, down)
        if not down:
            self.ups.append(time.perf_counter())
            self.up.set()


def timed_gsettings(value="false", before_set_true=lambda: None,
                    before_set_false=lambda: None):
    """gsettings as it was asked: (verb, value set or None, when)."""
    calls = []

    def run(args, **kw):
        if args[1] == "set":
            (before_set_true if args[-1] == "true" else before_set_false)()
        calls.append((args[1], args[-1] if args[1] == "set" else None,
                      time.perf_counter()))
        out = value if args[1] == "get" else ""
        return type("R", (), {"returncode": 0, "stdout": out + "\n"})
    return run, calls


@contextlib.contextmanager
def alongside(keys, release=None, **kw):
    """A find in a thread of its own, joined at the end even when a check
    fails - one left showing would hold the next test's finds - and what it
    waits on (`release`) let go first."""
    t = threading.Thread(target=locate_gnome, args=(keys,), kwargs=kw)
    t.start()
    try:
        yield t
    finally:
        if release is not None:
            release.set()
        t.join(10)


def test_a_second_find_while_one_shows_is_shown_too():
    """Seen on the AIO (2026-12-24): a second shake 1.5 s after the first -
    as soon as the shake's cooldown lets it - showed nothing while the first
    kept GNOME's setting on, and the log blamed GNOME. Now it is a Ctrl
    again, and the setting stays on until that ripple is done too: turned
    on once, and off once, a whole ripple's time after the second."""
    run, calls = timed_gsettings("false")
    keys = Watched()
    with alongside(keys, settle=0, restore_after=1.0, run=run):
        assert keys.up.wait(5)
        time.sleep(0.2)
        assert locate_gnome(keys, settle=0, restore_after=1.0, run=run)    # not dropped
    assert keys.pressed == [(29, True), (29, False)] * 2
    sets = [(value, at) for verb, value, at in calls if verb == "set"]
    assert [value for value, _ in sets] == ["true", "false"]
    assert sets[1][1] - keys.ups[1] >= 0.9       # not the first's 1.0 s, about 0.8 after
    assert keys.lines == []                      # and nothing blamed on GNOME


def test_a_second_find_that_fails_is_told_and_the_first_goes_on():
    """Its own thread: raised there, a failure would be a traceback, not a
    line in the log."""
    run, calls = timed_gsettings("false")
    keys = Watched()

    class Gone(Logged):
        def key(self, code, down):
            raise OSError(19, "No such device")

    gone = Gone()
    with alongside(keys, settle=0, restore_after=0.5, run=run):
        assert keys.up.wait(5)
        assert not locate_gnome(gone, settle=0, restore_after=0.5, run=run)
    assert gone.lines == ["find the pointer: GNOME's Locate Pointer could not be "
                          "used here ([Errno 19] No such device)"]
    assert [value for verb, value, _ in calls if verb == "set"] == ["true", "false"]


def test_one_asked_for_as_the_setting_goes_on_is_the_first_ones_ripple():
    """Before the first's Ctrl the setting may not be on yet, and a Ctrl then
    could show nothing: the ripple about to come shows it."""
    inside, go = threading.Event(), threading.Event()

    def held():
        inside.set()
        go.wait(5)

    run, calls = timed_gsettings("false", before_set_true=held)
    keys = Watched()
    with alongside(keys, release=go, settle=0, restore_after=0.1, run=run):
        assert inside.wait(5)
        assert locate_gnome(keys, settle=0, restore_after=0.1, run=run)
    assert keys.pressed == [(29, True), (29, False)]                   # one ripple
    assert [value for verb, value, _ in calls if verb == "set"] == ["true", "false"]


def test_one_asked_for_as_the_setting_goes_back_off_starts_afresh():
    """The setting put back and the showing over are one step: one asked for
    meanwhile waits, then turns the setting on again for its own ripple. A
    Ctrl into the setting already off would show nothing."""
    inside, go = threading.Event(), threading.Event()

    def held():
        if not inside.is_set():
            inside.set()
            go.wait(5)

    run, calls = timed_gsettings("false", before_set_false=held)
    keys = Watched()
    kw = dict(settle=0, restore_after=0.1, run=run)
    with alongside(keys, release=go, **kw):
        assert inside.wait(5)                      # the first puts it back off
        with alongside(keys, release=go, **kw):    # the second, waiting
            time.sleep(0.1)
    sets = [(value, at) for verb, value, at in calls if verb == "set"]
    assert [value for value, _ in sets] == ["true", "false", "true", "false"]
    assert keys.ups[1] > sets[2][1]                # its Ctrl after its own "on"


def test_after_the_setting_is_back_off_the_next_find_starts_afresh():
    run, calls = fake_gsettings("false")
    keys = Keys()
    assert locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert [c[0] for c in calls] == ["get", "set", "set"] * 2
    assert len(keys.pressed) == 4


def test_the_persons_setting_stands_when_the_key_fails():
    """The virtual keyboard gone mid-way (the service stopping): GNOME's
    setting is put back off all the same, and the next find is not held."""
    run, calls = fake_gsettings("false")

    class Gone:
        def key(self, code, down):
            raise OSError("the virtual keyboard is gone")

    assert not locate_gnome(Gone(), settle=0, restore_after=0, run=run)
    assert calls[-1] == ["set", "org.gnome.desktop.interface", "locate-pointer", "false"]
    assert locate_gnome(Keys(), settle=0, restore_after=0, run=run)


def test_the_linux_spotlight_asks_gnome_off_the_callers_thread(monkeypatch):
    """gsettings takes a moment, and the caller can be the input's path (P1)."""
    from link import inject
    seen, done = [], threading.Event()

    def fake(injector):
        seen.append((injector, threading.current_thread() is threading.main_thread()))
        done.set()

    monkeypatch.setattr(inject, "locate_gnome", fake)
    inj = inject.LinuxInjector.__new__(inject.LinuxInjector)
    inj.spotlight(10, 20)
    assert done.wait(5)
    assert seen == [(inj, False)]


def test_the_log_tells_why_nothing_was_shown():
    """Seen on the AIO: a find dropped while another showed was logged as
    "not GNOME, or no one logged in". Each reason is told as it is - and a
    timed-out command not whole: its line holds the session's environment."""
    def failing(e=None, code=0, err=""):
        def run(args, **kw):
            if e is not None:
                raise e
            return type("R", (), {"returncode": code, "stdout": "", "stderr": err})
        return run

    timed_out = subprocess.TimeoutExpired(
        ["runuser", "-u", "someone", "--", "env", "XDG_RUNTIME_DIR=/run/user/1000",
         "gsettings", "get", "org.gnome.desktop.interface", "locate-pointer"], 3)
    for run, why in (
            (failing(code=1, err="No such key \u201clocate-pointer\u201d\n"),
             "No such key \u201clocate-pointer\u201d"),
            (failing(code=127), "gsettings ended with 127"),
            (failing(LookupError("nobody is logged in")), "nobody is logged in"),
            (failing(timed_out), "gsettings gave no answer in 3 s")):
        keys = Logged()
        assert not locate_gnome(keys, settle=0, restore_after=0, run=run)
        assert keys.lines == ["find the pointer: GNOME's Locate Pointer could not be "
                              f"used here ({why})"]
        assert keys.pressed == []

    class Gone(Logged):
        def key(self, code, down):
            raise OSError(19, "No such device")

    keys = Gone()
    run, _ = fake_gsettings("false")
    assert not locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert keys.lines == ["find the pointer: GNOME's Locate Pointer could not be "
                          "used here ([Errno 19] No such device)"]


def test_a_setting_that_fails_to_go_on_is_put_back_all_the_same():
    """gsettings can run out of time: the setting may have gone on even so."""
    calls = []

    def run(args, **kw):
        calls.append(args[1:])
        if args[1] == "set" and args[-1] == "true":
            raise TimeoutError("gsettings took too long")
        return type("R", (), {"returncode": 0, "stdout": "false\n"})

    keys = Keys()
    assert not locate_gnome(keys, settle=0, restore_after=0, run=run)
    assert [c[-1] for c in calls if c[0] == "set"] == ["true", "false"]
    assert keys.pressed == []


# ============================================ the Windows spotlight's curve
@pytest.mark.skipif(sys.platform != "win32", reason="spotlight_win needs Windows")
def test_the_spotlight_shrinks_holds_and_fades():
    from link import spotlight_win as W
    first = W.frame(0.0, 2000, 90)
    mid = W.frame(W.SHRINK_S + 0.1, 2000, 90)
    fading = W.frame(W.SHRINK_S + W.HOLD_S + W.FADE_S / 2, 2000, 90)
    assert first[0] == 2000 and first[1] == 0
    assert mid == (90, W.ALPHA)
    assert fading[0] == 90 and 0 < fading[1] < W.ALPHA
    assert W.frame(W.SHRINK_S + W.HOLD_S + W.FADE_S + 0.01, 2000, 90) is None
    radii = [W.frame(t / 100, 2000, 90)[0] for t in range(int(W.SHRINK_S * 100))]
    assert radii == sorted(radii, reverse=True), "it only ever closes in"


def test_the_service_passes_a_spotlight_to_the_agent():
    from link.agent import AgentInjector
    sent = []
    hub = type("Hub", (), {"send": lambda self, m: sent.append(m)})()
    AgentInjector(hub).spotlight(10, 20)
    assert sent == [{"t": "inj", "k": "spotlight", "a": [10, 20]}]


# =================================================== positions, collapsed
def pos(x, s="aio", e=3, to="aio"):
    m = protocol.pos(s, x, 0.5, epoch=e)
    m["to"] = to
    return m


def test_a_position_replaced_before_it_went_is_not_sent():
    out = protocol.collapse([pos(0.1), pos(0.2), pos(0.3)])
    assert [m["x"] for m in out] == [0.3]


def test_nothing_but_a_stale_position_is_ever_removed_or_moved():
    b = protocol.button("left", True, epoch=3)
    batch = [pos(0.1), pos(0.2), b, pos(0.3), pos(0.4, s="laptop"),
             pos(0.5, e=4), protocol.keep_awake(), pos(0.6), pos(0.7)]
    out = protocol.collapse(batch)
    assert out == [pos(0.2), b, pos(0.3), pos(0.4, s="laptop"), pos(0.5, e=4),
                   protocol.keep_awake(), pos(0.7)]


def test_a_burst_arrives_in_order_and_ends_where_it_should():
    a, b = socket.socketpair()
    tx, rx = protocol.LineChannel(a), protocol.LineChannel(b)
    try:
        for i in range(2000):
            tx.send(pos(i / 2000))
        tx.send(protocol.button("left", True, epoch=3))
        got = []
        while True:
            m = rx.recv()
            got.append(m)
            if m["t"] == "b":
                break
        xs = [m["x"] for m in got if m["t"] == "p"]
        assert xs == sorted(xs), "never out of order"
        assert xs[-1] == round(1999 / 2000, 5), "the newest position always goes"
        # Faster than any mouse: the queue sheds its OLDEST positions when
        # full - stale anyway - and the rest are collapsed. None is lost that
        # was not superseded.
        assert tx.coalesced + tx.dropped + len(xs) == 2000
    finally:
        tx.close()
        rx.close()


# ========================================================== taken over
def test_a_computer_hears_at_once_that_another_took_it_over():
    """What looks for Avro only while another computer may type here
    (bangla_gate) must hear of it as it happens - and not from the computer
    whose own mouse is in use."""
    from test_node_live import Pair
    p = Pair().start().connected()
    try:
        told = []
        p.aio.on_driven = lambda: told.append("aio")
        p.hub.on_driven = lambda: told.append("hub")
        p.hub.on_pointer(5, 400, -10, 0)
        time.sleep(0.2)
        assert told == [], "nobody has been taken over yet"
        p.hub.on_pointer(0, 400, -10, 0)            # onto the AIO
        p.wait(lambda: p.aio.driven_from() == "laptop", what="aio driven")
        p.wait(lambda: "aio" in told, what="the AIO told")
        assert "hub" not in told
    finally:
        p.stop()


# ============================================================ keep-awake
def test_a_driven_machine_keeps_its_radio_awake_and_stops_after():
    from test_node_live import Pair
    p = Pair().start().connected()
    try:
        seen = []
        orig = p.aio.ch.send
        p.aio.ch.send = lambda m: (seen.append(m.get("t")), orig(m))
        assert p.aio.driven_from() is None
        p.hub.on_pointer(5, 400, -10, 0)
        time.sleep(0.2)
        p.hub.on_pointer(0, 400, -10, 0)            # onto the AIO
        p.wait(lambda: p.aio.driven_from() == "laptop", what="aio driven")
        time.sleep(0.4)
        n = seen.count("ka")
        assert n >= 5, f"only {n} in 0.4 s"
        p.hub.on_motion(3000, 0)                    # back home
        p.wait(lambda: p.aio.driven_from() is None, what="cursor home")
        time.sleep(0.1)
        before = seen.count("ka")
        time.sleep(0.4)
        assert seen.count("ka") == before, "an idle link is left alone"
    finally:
        p.stop()


def test_the_driving_machine_keeps_its_radio_awake_while_its_mouse_rests():
    """Reported: with the AIO's mouse on the laptop's screen, the pointer was
    slow to start moving after a rest. Only the machine being driven kept its
    radio awake; the driver's dozed while its mouse was still, and the first
    movements after a rest waited for it to wake."""
    from test_node_live import Pair
    p = Pair().start().connected()
    try:
        seen = []
        link = p.hub.links["aio"]
        orig = link.ch.send
        link.ch.send = lambda m: (seen.append(m.get("t")), orig(m))
        assert not p.hub.driving_elsewhere()
        p.hub.on_pointer(5, 400, -10, 0)
        time.sleep(0.2)
        p.hub.on_pointer(0, 400, -10, 0)            # onto the AIO, then still
        p.wait(lambda: p.hub.driving_elsewhere(), what="the laptop driving the aio")
        time.sleep(0.1)
        before = seen.count("ka")
        time.sleep(0.4)                             # its mouse at rest
        n = seen.count("ka") - before
        assert n >= 5, f"only {n} in 0.4 s"
        p.hub.on_motion(3000, 0)                    # back home
        p.wait(lambda: not p.hub.driving_elsewhere(), what="cursor home")
        time.sleep(0.1)
        before = seen.count("ka")
        time.sleep(0.4)
        assert seen.count("ka") == before, "an idle link is left alone"
    finally:
        p.stop()


@pytest.mark.parametrize("px_per_s, turn_ms", [(1250, 72), (2000, 72), (3000, 48)])
def test_an_ordinary_mouse_shaken_by_hand_is_noticed(px_per_s, turn_ms):
    """A 125 Hz office mouse, shaken moderately to hard."""
    moves = shake_x(seconds=1.0, speed=px_per_s // 125, every_ms=turn_ms // 8,
                    rate=125)
    assert len(play(moves, rate=125)) == 1


def test_showing_the_pointer_is_written_in_the_log():
    from test_node_live import Pair
    p = Pair().start().connected()
    try:
        p.aio_inj.spotlight = lambda x, y: None
        p.hub.on_pointer(5, 400, -10, 0)
        time.sleep(0.2)
        p.hub.on_pointer(0, 400, -10, 0)
        p.wait(lambda: p.hub_core.cursor.screen == "aio", what="crossing")
        p.hub._act(p.hub_core.find)
        p.wait(lambda: any("asked it to show" in l for l in p.logs["hub"]),
               what="the hub's line")
        p.wait(lambda: any("showing it here" in l for l in p.logs["aio"]),
               what="the aio's line")
    finally:
        p.stop()
