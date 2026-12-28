"""Game mode (game.py): a game holding the pointer gets the mouse's own
movement, and the pointer stays in the game until it lets go.

Asked for (2026-12-29): "start raw mouse for games, also for browser games,
and need a game mode so mouse and keyboard inputs gets prioritized
properly"; switched in the window, the tray menu and with a shortcut; and
while a game holds the pointer, "Edge paused". Reported before (2026-11-03):
a browser game on the laptop saw no movement from the AIO's mouse.

The laptop is the hub, the AIO to its left (test_node.desk). The case
reported: the AIO's mouse drives the laptop, where the game is.
"""
import sys
import time

import pytest

from link import game, protocol
from link import protocol as p

from test_node import FakeClock, grant_to, hub, peer, sent
from test_protocol import StuckSocket


def aio_driving_the_laptop(clock=None):
    """The AIO holds control, the pointer on the laptop's screen at its
    middle, game mode on: as the AIO sees it."""
    d = peer(clock=clock)
    d.on_message(grant_to("aio", 2, "laptop", 683, 384))
    d.on_message(protocol.game(True, "laptop"))
    assert d.holds() and d.cursor.screen == "laptop"
    return d


def laptop_driven_by_the_aio(clock=None):
    """The same, as the laptop sees it: the AIO claimed, then moved the
    pointer onto the laptop's screen."""
    h = hub(clock=clock)
    h.on_message({"t": "claim", "node": "aio", "reason": "motion"})
    assert h.baton.holder == "aio"
    h.on_message(protocol.pos("laptop", 0.5, 0.5, epoch=h.epoch))
    assert h.cursor.screen == "laptop"
    a = h.set_game(True)
    assert ("game", True) in a.inject
    return h


# ======================================================== the wire
def test_its_messages():
    assert p.game_now(True) == {"t": "gamenow", "on": True}
    assert p.game(False, "aio") == {"t": "game", "on": False, "by": "aio"}
    assert p.held(True, "laptop", 0.25, 0.5, epoch=3) == {
        "t": "held", "on": True, "s": "laptop", "x": 0.25, "y": 0.5, "e": 3}
    assert p.rel(-4, 7, epoch=3) == {"t": "r", "x": -4, "y": 7, "e": 3}
    # Only the hub says what the group's game mode is.
    assert "game" in p.HUB_ONLY and "gamenow" not in p.HUB_ONLY


def test_a_games_movement_is_added_together_never_superseded():
    """A position replaces the one before it; a game's movement is part of
    a turn, so frames of it next to each other are one frame of their sum -
    and only for the same computer, in the same epoch."""
    batch = [dict(p.rel(3, 1, epoch=2), to="laptop"), dict(p.rel(-1, 4, epoch=2), to="laptop"),
             dict(p.rel(5, 5, epoch=2), to="desk"), dict(p.rel(1, 1, epoch=3), to="desk"),
             p.key(30, True, epoch=3), dict(p.rel(2, 0, epoch=3), to="desk")]
    out = p.collapse(batch)
    assert out == [dict(p.rel(2, 5, epoch=2), to="laptop"), dict(p.rel(5, 5, epoch=2), to="desk"),
                   dict(p.rel(1, 1, epoch=3), to="desk"), p.key(30, True, epoch=3),
                   dict(p.rel(2, 0, epoch=3), to="desk")]


def test_a_full_queue_adds_a_games_movement_in_and_loses_none():
    """A stalled link fills the queue. A position may go - the next one
    replaces it - but a game's movement may not: it is added to the last
    queued, and the whole of it arrives."""
    s = StuckSocket()
    ca = p.LineChannel(s, queue_size=4)
    try:
        ca.send(p.ping(1))                               # taken; the sender then sticks
        end = time.monotonic() + 5
        while not ca._q.empty() and time.monotonic() < end:
            time.sleep(0.01)
        ca.send(p.key(29, True, epoch=1))
        for _ in range(500):
            ca.send(p.rel(1, -2, epoch=1))
        held = []
        while not ca._q.empty():
            held.append(ca._q.get_nowait())
        moves = [m for m in held if m.get("t") == "r"]
        assert sum(m["x"] for m in moves) == 500 and sum(m["y"] for m in moves) == -1000
        assert p.key(29, True, epoch=1) in held
    finally:
        s.go.set()
        ca.close()


# ============================================== one switch, for the group
def test_the_hubs_switch_is_the_groups_at_once():
    h = hub()
    a = h.set_game(True)
    assert sent(a, "game") == [p.game(True, "laptop")]
    assert h.game is True and ("game", True) in a.inject
    a = h.set_game(True)
    assert not a.inject                     # no change, nothing to do


def test_a_members_switch_goes_to_the_hub_and_is_taken_meanwhile():
    """So a hub too old to answer still leaves this computer in game mode."""
    d = peer()
    a = d.set_game(True)
    assert sent(a, "gamenow") == [p.game_now(True)]
    assert d.game is True and ("game", True) in a.inject


def test_the_hub_makes_a_members_switch_the_groups():
    h = hub()
    a = h.game_reported("aio", True)
    assert sent(a, "game") == [p.game(True, "aio")]
    assert h.game is True
    # A member never decides: the hub's word is what it takes.
    d = peer()
    assert not d.game_reported("laptop", True)
    d.on_message(p.game(True, "laptop"))
    assert d.game is True
    a = d.on_message(p.game(False, "aio"))
    assert d.game is False and ("game", False) in a.inject


def test_shaking_the_mouse_in_game_mode_finds_nothing():
    """In a game a mouse is shaken all the time: that is playing."""
    d = aio_driving_the_laptop()
    d.find_on_shake = True
    fed = []
    d.shake.feed = lambda *a: fed.append(a) or True
    a = d.local_motion(40, 0)
    assert not sent(a, "find") and not fed
    d.on_message(p.game(False, "laptop"))
    a = d.local_motion(40, 0)
    assert sent(a, "find") and fed


# ======================================================= the driving side
def test_a_held_pointer_gets_the_mouses_own_counts_and_stays_put():
    """The AIO's mouse, a game on the laptop holding the pointer: its own
    counts go - however far, never through the edge into the AIO - and the
    pointer does not move."""
    d = aio_driving_the_laptop()
    before = (d.cursor.screen, d.cursor.x, d.cursor.y)
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    a = d.local_motion(-5000, 3)
    assert sent(a, "r") == [dict(p.rel(-5000, 3, epoch=2), to="laptop")]
    assert not sent(a, "p")
    assert (d.cursor.screen, d.cursor.x, d.cursor.y) == before
    assert d.game_held_there() is True


def test_a_game_letting_go_gives_the_pointer_back_where_it_left_it():
    d = aio_driving_the_laptop()
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    d.on_message(p.held(False, "laptop", 0.25, 0.75, epoch=2))
    assert d.cursor.screen == "laptop"
    from link.motion import to_pixels
    assert (d.cursor.x, d.cursor.y) == to_pixels(0.25, 0.75, 1366, 768)
    assert d.game_held_there() is False
    # And the edge is there again: far enough left, it crosses into the AIO.
    a = d.local_motion(-400, 0)
    assert not sent(a, "r") and d.cursor.screen == "aio"


@pytest.mark.parametrize("why", ["game mode off", "stale", "not the holder", "another screen"])
def test_a_hold_that_cannot_be_ours_is_not_taken(why):
    d = aio_driving_the_laptop()
    msg = p.held(True, "laptop", 0.5, 0.5, epoch=2)
    if why == "game mode off":
        d.on_message(p.game(False, "laptop"))
    elif why == "stale":
        msg["e"] = 1
    elif why == "not the holder":
        d.on_message(grant_to("laptop", 3, "laptop", 0, 0))
        msg["e"] = 3
    else:
        d.cursor.warp("aio", 100, 100)
    d.on_message(msg)
    assert d.game_held_there() is False
    assert not d._held_there


def test_game_mode_off_mid_game_drives_on_until_told_where_the_game_left_it():
    """Switched off while a game holds the pointer there: the game's
    movement goes on until that computer says where the pointer is (it does
    at once, WindowsInjector.game), and the driving computer carries on from
    there. Found reading the code (2026-12-29): the hold was forgotten here
    at once, so the moves in between were positions from where the hold
    began - the pointer went back there, then forward again."""
    clock = FakeClock()
    d = aio_driving_the_laptop(clock)
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    d.on_message(p.game(False, "laptop"))
    assert d.game is False
    a = d.local_motion(7, 0)
    assert sent(a, "r") == [dict(p.rel(7, 0, epoch=2), to="laptop")]
    assert not sent(a, "p")
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))   # said again: no hold now
    clock.advance(d.HELD_TTL_MS - 100)
    d.game_tick()
    assert d.game_held_there()                   # as it was, not renewed
    d.on_message(p.held(False, "laptop", 0.25, 0.75, epoch=2))
    from link.motion import to_pixels
    assert (d.cursor.x, d.cursor.y) == to_pixels(0.25, 0.75, 1366, 768)
    assert not d.game_held_there()
    a = d.local_motion(1, 0)
    assert sent(a, "p") and not sent(a, "r")


def test_game_mode_off_and_never_told_is_let_go_of_after_a_while():
    clock = FakeClock()
    d = aio_driving_the_laptop(clock)
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    d.on_message(p.game(False, "laptop"))
    clock.advance(d.HELD_TTL_MS + 10)
    d.game_tick()
    assert not d._held_there


def test_a_handover_or_a_lost_peer_forgets_every_hold():
    for end in ("grant", "offline", "link"):
        d = aio_driving_the_laptop()
        d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
        assert d._held_there
        if end == "grant":
            d.on_message(grant_to("aio", 3, "laptop", 683, 384))
        elif end == "offline":
            d.peer_online("laptop", False)
        else:
            d.link_lost()
        assert not d._held_there, end


def test_a_hold_not_said_again_is_forgotten():
    """A computer that went quiet in the middle of a game must not keep the
    pointer for good."""
    clock = FakeClock()
    d = aio_driving_the_laptop(clock)
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    clock.advance(d.HELD_TTL_MS - 100)
    d.game_tick()
    assert d.game_held_there()
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))      # said again
    clock.advance(d.HELD_TTL_MS - 100)
    d.game_tick()
    assert d.game_held_there()
    clock.advance(200)
    d.game_tick()
    assert not d.game_held_there()


# ===================================================== the side the game is on
def test_a_hold_here_is_told_to_the_computer_driving():
    h = laptop_driven_by_the_aio()
    a = h.local_held(True)
    nx, ny = h.cursor.norm()
    assert sent(a, "held") == [dict(p.held(True, "laptop", nx, ny, epoch=h.epoch), to="aio")]
    assert h.held_here is True
    a = h.local_held(True)
    assert not sent(a, "held")              # no change, nothing to say
    a = h.local_held(False, 100, 200)
    held = sent(a, "held")
    assert len(held) == 1 and held[0]["on"] is False and held[0]["to"] == "aio"
    assert (h.cursor.x, h.cursor.y) == (100, 200)
    assert (held[0]["x"], held[0]["y"]) == tuple(round(v, 5) for v in h.cursor.norm())


def test_a_hold_with_our_own_mouse_driving_tells_nobody():
    h = hub()
    h.set_game(True)
    a = h.local_held(True)
    assert not sent(a, "held") and h.held_here is True


def test_a_hold_when_game_mode_is_off_is_no_hold():
    h = laptop_driven_by_the_aio()
    h.set_game(False)
    a = h.local_held(True)
    assert not sent(a, "held") and h.held_here is False


def test_a_games_movement_is_played_as_a_mouses():
    h = laptop_driven_by_the_aio()
    a = h.on_message(p.rel(3, -2, epoch=h.epoch))
    assert a.inject == [("move_rel", 3, -2)]
    assert not h.on_message(p.rel(3, -2, epoch=h.epoch - 1)).inject      # stale


def test_a_games_movement_is_refused_where_nothing_may_be_driven():
    h = laptop_driven_by_the_aio()
    h.policy["may_be_driven"] = False
    assert not h.on_message(p.rel(3, -2, epoch=h.epoch)).inject


def test_a_hold_is_said_again_while_it_lasts_and_at_once_to_a_new_holder():
    clock = FakeClock()
    h = laptop_driven_by_the_aio(clock)
    h.local_held(True)
    clock.advance(h.HELD_SAY_MS - 1)
    assert not sent(h.game_tick(), "held")
    clock.advance(2)
    again = sent(h.game_tick(), "held")
    assert len(again) == 1 and again[0]["on"] is True and again[0]["to"] == "aio"
    # A handover: the one holding control now hears of it at the next tick.
    h.on_message(grant_to("aio", h.epoch + 1, "laptop", 683, 384))
    told = sent(h.game_tick(), "held")
    assert len(told) == 1 and told[0]["e"] == h.epoch


def test_the_pointer_gone_from_here_ends_the_hold_and_watching_starts_again():
    """Watched afresh - not switched: a switch is said in the log and shown
    by the pointer, and nothing was switched."""
    h = laptop_driven_by_the_aio()
    h.local_held(True)
    h.on_message(p.pos("aio", 0.5, 0.5, epoch=h.epoch))
    a = h.game_tick()
    assert h.held_here is False and ("game_watch", True) in a.inject
    assert not [w for w in a.inject if w[0] == "game"]
    assert not sent(a, "held")


def test_game_mode_off_mid_game_waits_for_where_the_game_left_the_pointer():
    """Switched off while a game holds the pointer: the injector lets go and
    says where the pointer is (WindowsInjector.game), and the computer
    driving carries on from there. Found reading the code (2026-12-29): the
    heartbeat dropped the hold first, so that was never said, and the
    pointer jumped back to where the game had taken it - and the heartbeat's
    own "game off" put a second sign by the pointer."""
    clock = FakeClock()
    h = laptop_driven_by_the_aio(clock)
    h.local_held(True)
    off = h.set_game(False)
    assert ("game", False) in off.inject           # the injector lets go, and says
    clock.advance(h.HELD_SAY_MS + 10)
    a = h.game_tick()                              # before it has said
    assert not [w for w in a.inject if w[0] in ("game", "game_watch")]
    assert not sent(a, "held")
    told = sent(h.local_held(False, 100, 200), "held")
    assert len(told) == 1 and told[0]["on"] is False and told[0]["to"] == "aio"
    assert (told[0]["x"], told[0]["y"]) == h.cursor.norm()
    assert (h.cursor.x, h.cursor.y) == (100, 200)


def test_an_injector_that_never_says_is_let_go_of_after_a_while():
    clock = FakeClock()
    h = laptop_driven_by_the_aio(clock)
    h.local_held(True)
    h.set_game(False)
    clock.advance(h.HELD_TTL_MS + 10)
    h.game_tick()
    assert h.held_here is False


# ================================================================ game.py
SCREEN = (0, 0, 1920, 1080)


@pytest.mark.parametrize("clip,showing,cursor,covers,held", [
    (SCREEN, True, 1, True, False),              # a desktop
    ((0, 0, 1366, 768), True, 1, False, False),  # kept to the desktop: no hold
    ((800, 400, 1120, 680), True, 1, False, True),   # kept in a window: a hold
    ((960, 540, 961, 541), False, 0, True, True),    # pointer lock, hidden
    (SCREEN, False, 1, True, True),              # hidden in a full-screen game
    (SCREEN, True, 0, True, True),               # no arrow at all, full screen
    (SCREEN, False, 1, False, False),            # hidden while typing in a window
    (None, True, 1, True, False),                # the rectangle could not be read
])
def test_what_a_hold_is(clip, showing, cursor, covers, held):
    screen = (0, 0, 1366, 768) if clip == (0, 0, 1366, 768) else SCREEN
    assert game.is_held(clip, screen, showing, cursor, covers) is held


def test_its_sign_says_the_state():
    assert game.sign(True) == ("Game mode on", "game")
    assert game.sign(False) == ("Game mode off", "game")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own calls")
def test_a_hold_is_read_from_windows_without_failing():
    assert game.held_now() in (True, False)


@pytest.mark.skipif(sys.platform == "win32", reason="Linux nice values")
def test_priority_on_and_back_never_fails(monkeypatch):
    set_to = {}
    monkeypatch.setattr(game.os, "listdir", lambda _p: ["11", "12"])
    monkeypatch.setattr(game.os, "getpriority", lambda _w, tid: 0)
    monkeypatch.setattr(game.os, "setpriority", lambda _w, tid, n: set_to.__setitem__(tid, n))
    game.priority(True)
    assert set_to == {11: game.NICE_GAME, 12: game.NICE_GAME}
    game.priority(False)
    assert set_to == {11: 0, 12: 0}


def test_a_thread_started_in_game_mode_is_put_back_too(monkeypatch):
    """Linux keeps a nice value per thread, and a new thread takes its
    maker's: one started while game mode was on (a link that came back, say)
    must not stay ahead of others after it goes off."""
    nice = {100: 0, 101: 0}
    monkeypatch.setattr(game, "_was", {})
    monkeypatch.setattr(game.os, "getpid", lambda: 100)
    monkeypatch.setattr(game.os, "PRIO_PROCESS", 0, raising=False)
    monkeypatch.setattr(game.os, "listdir", lambda _p: [str(t) for t in sorted(nice)])
    monkeypatch.setattr(game.os, "getpriority", lambda _w, tid: nice[tid], raising=False)
    monkeypatch.setattr(game.os, "setpriority",
                        lambda _w, tid, n: nice.__setitem__(tid, n), raising=False)
    game._priority_linux(True)
    nice[102] = game.NICE_GAME                    # started since, from one of ours
    game._priority_linux(False)
    assert nice == {100: 0, 101: 0, 102: 0}
    assert game._was == {}


def test_watching_afresh_is_played_but_not_announced():
    """The node shell: game_watch reaches the injector, and is no switch -
    nothing said in the log, no sign."""
    from link.node import Node
    from test_node_live import FakeCapture, FakeInjector

    class Injector(FakeInjector):
        def game(self, on):
            self.games = getattr(self, "games", []) + [on]

    n = Node(laptop_driven_by_the_aio(), FakeCapture(), Injector())
    said = []
    n._game_changed = said.append
    n._inject(("game_watch", True))
    assert n.injector.games == [True] and said == []
    n._inject(("game", False))
    assert n.injector.games == [True, False] and said == [False]


# ================================================= over real links (three)
def test_game_mode_reaches_every_computer_and_one_that_joins_later():
    from test_multi_live import Trio
    trio = Trio()
    try:
        trio.start("laptop", "aio1")
        # Joined at both ends, the member's link up: a switch before that
        # never reaches the hub, and the hub's word then turns it off.
        # Waiting on the hub's side alone, under load, the switch came first
        # - 15 failed of 32 run eight at once; waiting for the member to
        # have the hub online, 12 of 32 (it is, a moment before its link is).
        trio.wait(lambda: "aio1" in trio.core("laptop").online
                  and trio["aio1"].connected(), "aio1 to join")
        trio["aio1"].set_game(True)                    # a member's switch
        trio.wait(lambda: trio.core("laptop").game and trio.core("aio1").game,
                  "the group's game mode on")
        trio.start("aio2")
        trio.wait(lambda: trio.core("aio2").game, "aio2 to be told as it joins")
    finally:
        trio.stop()


def test_one_still_in_game_mode_takes_the_hubs_word_as_it_joins():
    """The hub decides, as for Caps Lock: one that kept game mode on through
    a restart of the hub (which starts with it off) is told off - not left
    sending holds no one takes, its window saying on and the others off."""
    from test_multi_live import Trio
    trio = Trio()
    trio.core("aio1").game = True
    try:
        trio.start("laptop", "aio1")
        trio.wait(lambda: "aio1" in trio.core("laptop").online, "aio1 to join")
        trio.wait(lambda: trio.core("aio1").game is False, "aio1 to take the hub's word")
        assert trio.core("laptop").game is False
    finally:
        trio.stop()


# ============================================ the driving computer's capture
def test_the_capture_sends_the_mouses_own_counts_while_a_game_holds_the_pointer():
    """The node tells its capture whenever it looks at suppression: raw counts
    while a game holds the pointer it drives (capture_win reads them as raw
    input), and not once the game lets go."""
    from link.node import Node
    from test_node_live import FakeCapture, FakeInjector

    class Capture(FakeCapture):
        def set_raw(self, on):
            self.raw = getattr(self, "raw", []) + [bool(on)]

    d = aio_driving_the_laptop()
    n = Node(d, Capture(), FakeInjector())
    n._sync_suppression()
    d.on_message(p.held(True, "laptop", 0.5, 0.5, epoch=2))
    n._sync_suppression()
    d.on_message(p.held(False, "laptop", 0.5, 0.5, epoch=2))
    n._sync_suppression()
    assert n.capture.raw == [False, True, False]


# ============================================ Linux: game mode held by hand
# On Wayland only the desktop knows a window has taken the pointer, so a
# Linux computer cannot tell a game holding it. The maintainer's choice
# (2026-12-29): "only switchable mode" - in game mode a Linux screen holds
# the pointer from when it comes until game mode goes off.
def aio_driven_by_the_laptop(clock=None, epoch=2):
    """The laptop holds control, the pointer on the AIO's screen; the AIO's
    injector cannot tell a game (LinuxInjector.GAME_BY_HAND): as the AIO
    sees it."""
    d = peer(clock=clock)
    d.game_by_hand = True
    d.on_message(grant_to("laptop", epoch, "aio", 960, 540))
    assert d.baton.holder == "laptop" and d.cursor.screen == "aio"
    return d


def test_in_game_mode_a_linux_screen_holds_the_pointer_at_once():
    d = aio_driven_by_the_laptop()
    a = d.on_message(p.game(True, "laptop"))
    assert sent(a, "held") == [dict(p.held(True, "aio", *d.cursor.norm(), epoch=2),
                                    to="laptop")]
    assert d.held_here


def test_game_mode_off_lets_the_pointer_go_where_it_was():
    """Where a game left it nobody can read under Wayland: the driving
    computer carries on from where the hold began."""
    d = aio_driven_by_the_laptop()
    d.on_message(p.game(True, "laptop"))
    a = d.on_message(p.game(False, "laptop"))
    assert sent(a, "held") == [dict(p.held(False, "aio", *d.cursor.norm(), epoch=2),
                                    to="laptop")]
    assert not d.held_here


def test_the_pointer_coming_in_game_mode_is_held_at_the_next_tick():
    clock = FakeClock()
    d = peer(clock=clock)
    d.game_by_hand = True
    d.on_message(grant_to("laptop", 2, "laptop", 683, 384))
    a = d.on_message(p.game(True, "laptop"))
    assert not sent(a, "held"), "the pointer is not here: nothing to hold"
    d.on_message(p.pos("aio", 0.25, 0.5, epoch=2))
    assert d.cursor.screen == "aio"
    a = d.game_tick()
    assert sent(a, "held") == [dict(p.held(True, "aio", *d.cursor.norm(), epoch=2),
                                    to="laptop")]
    # said again while it lasts, so the laptop does not forget it
    clock.advance(d.HELD_SAY_MS)
    assert sent(d.game_tick(), "held")


def test_a_computer_that_can_tell_a_game_holds_nothing_by_itself():
    d = aio_driven_by_the_laptop()
    d.game_by_hand = False                       # Windows: it watches instead
    a = d.on_message(p.game(True, "laptop"))
    assert not sent(a, "held") and not d.held_here
    assert not sent(d.game_tick(), "held")


def test_the_laptop_driving_a_linux_screen_in_game_mode_sends_counts_and_stays():
    """Both ends: the AIO's hold reaches the laptop, whose mouse then sends
    its own counts - however far, never across the edge - until game mode
    goes off, and the edge is there again."""
    h = hub()
    d = aio_driven_by_the_laptop(epoch=h.epoch)
    h.cursor.warp("aio", 960, 540)
    h.set_game(True)
    for m in sent(d.on_message(p.game(True, "laptop")), "held"):
        h.on_message({k: v for k, v in m.items() if k != "to"})
    assert h.game_held_there()
    a = h.local_motion(5000, 0)
    assert sent(a, "r") == [dict(p.rel(5000, 0, epoch=h.epoch), to="aio")]
    assert h.cursor.screen == "aio"
    for m in sent(d.on_message(p.game(False, "laptop")), "held"):
        h.on_message({k: v for k, v in m.items() if k != "to"})
    assert not h.game_held_there()
    a = h.local_motion(5000, 0)
    assert not sent(a, "r") and h.cursor.screen == "laptop"


def test_the_node_holds_by_hand_where_its_injector_cannot_tell():
    from link import inject
    from link.node import Node
    from test_node_live import FakeCapture, FakeInjector

    class Linux(FakeInjector):
        GAME_BY_HAND = True
    assert Node(peer(), FakeCapture(), Linux()).core.game_by_hand is True
    assert Node(peer(), FakeCapture(), FakeInjector()).core.game_by_hand is False
    assert inject.LinuxInjector.GAME_BY_HAND is True
    assert inject.WindowsInjector.GAME_BY_HAND is False
