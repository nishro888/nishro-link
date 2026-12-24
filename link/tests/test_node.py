"""NodeCore: the peer state machine. See DESIGN.md sections 2 and 3."""
import pytest

from link import protocol
from link.desk import Desk
from link.node import DRIVEN, NodeCore


class FakeClock:
    def __init__(self, t=0.0):
        self.t = float(t)

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += float(ms)
        return self.t


def desk(node="laptop"):
    """1366x768 laptop (hub), 1920x1080 AIO to its left."""
    lay = Desk(node=node)
    lay.add("laptop", 1366, 768, owner="laptop")
    # the AIO against the laptop's left edge, centres lined up
    lay.add("aio", 1920, 1080, owner="aio", x=-1920, y=(768 - 1080) // 2)
    return lay


def hub(clock=None, **policy):
    """The hub with the AIO connected - the shell says so on every real
    connection; these tests drive the core without one."""
    c = NodeCore("laptop", desk("laptop"), policy, is_hub=True,
                 clock=clock or FakeClock())
    c.peer_online("aio")
    return c


def peer(clock=None, **policy):
    c = NodeCore("aio", desk("aio"), policy, is_hub=False,
                 clock=clock or FakeClock())
    c.peer_online("laptop")
    return c


def sent(a, t):
    return [m for m in a.send if m["t"] == t]


def grant_to(who, epoch, screen, x=0, y=0):
    return protocol.baton(who, epoch, screen, x, y)


# ============================================================= the basics
def test_the_hub_starts_holding_its_own_baton():
    n = hub()
    assert n.holds() is True
    assert n.epoch == 1
    assert n.cursor_is_remote() is False


def test_a_node_owning_no_screen_is_refused():
    lay = Desk(node="ghost")
    lay.add("laptop", 1366, 768, owner="laptop")
    with pytest.raises(ValueError):
        NodeCore("ghost", lay, {}, is_hub=False)


def test_a_fresh_peer_suppresses_nothing():
    """It has heard no grant, so P2 says local input wins."""
    n = peer()
    assert n.suppress_mouse() is False
    assert n.suppress_keyboard() is False


# ====================================================== driving locally
def test_moving_on_our_own_screen_sends_nothing():
    n = hub()
    a = n.local_pointer("laptop", 600, 300, 5, 5)
    assert a.send == [] and a.inject == []


def test_the_os_pointer_is_the_truth_while_we_are_not_suppressing():
    """It has already applied the user's acceleration curve; fighting it would
    make the virtual cursor disagree with what they can see."""
    n = hub()
    n.local_pointer("laptop", 900, 400, 3, 0)
    assert (n.cursor.x, n.cursor.y) == (900, 400)


def test_pushing_past_the_edge_crosses_and_starts_sending():
    n = hub()
    a = n.local_pointer("laptop", 0, 384, -4, 0)   # OS has clamped us at x=0
    p = sent(a, "p")
    assert len(p) == 1
    assert p[0]["s"] == "aio"
    assert n.cursor_is_remote() is True
    assert n.suppress_mouse() is True              # park the local pointer


def test_movement_the_os_did_not_discard_never_crosses():
    """Sitting at the edge but moving INWARD must not fall off it."""
    n = hub()
    a = n.local_pointer("laptop", 0, 384, +4, 0)
    assert a.send == []
    assert n.cursor_is_remote() is False


def test_the_overshoot_is_what_carries_us_across():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    assert n.cursor.screen == "aio"
    assert n.cursor.x == 1915                      # 5 past the edge, as a monitor


def test_positions_stream_while_the_cursor_is_away():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    a = n.local_motion(-30, 10)                    # now pinned, so raw deltas
    assert len(sent(a, "p")) == 1
    assert sent(a, "p")[0]["e"] == n.epoch


def test_coming_home_puts_the_real_pointer_back():
    """Otherwise it resumes from wherever we parked it."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    a = n.local_motion(+50, 0)
    assert n.cursor_is_remote() is False
    assert ("move_abs", n.cursor.x, n.cursor.y) in a.inject
    assert n.suppress_mouse() is False


def test_buttons_and_wheel_forward_only_while_away():
    n = hub()
    assert n.local_button("left", True).send == []
    assert n.local_wheel(0, -1).send == []
    n.local_pointer("laptop", 0, 384, -5, 0)
    assert len(sent(n.local_button("left", True), "b")) == 1
    assert len(sent(n.local_wheel(0, -1), "w")) == 1


def test_a_button_pressed_over_there_is_let_go_of_there_after_coming_home():
    """Pressed on the other computer - a drag of files there - and let go of
    once the pointer came home: the release still goes there. Without it
    the button stayed down over there, and the drag with it ("moving back
    to the pc it seems the laptop still holding the file")."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)        # over to the aio
    n.local_button("left", True)
    n.local_motion(+50, 0)                          # home, still held
    assert n.cursor_is_remote() is False
    ups = sent(n.local_button("left", False), "b")
    assert ups == [dict(protocol.button("left", False, epoch=n.epoch), to="aio")]
    assert sent(n.local_button("left", False), "b") == [], "once only"


CTRL, KEY_A = 29, 30


def test_a_key_pressed_here_is_let_go_of_here_after_the_pointer_left():
    """Reported (2026-11-21): Ctrl sometimes stayed pressed - scrolling
    zoomed the page - until it was pressed again. Held while the pointer
    crossed, its release went to the other computer, and this one never saw
    it come up. A key now belongs to the computer it was pressed on until
    it is let go (the maintainer's choice)."""
    n = hub()
    assert sent(n.local_key(CTRL, 1), "k") == []        # pressed here
    n.local_pointer("laptop", 0, 384, -5, 0)            # then over to the aio
    assert n.cursor_is_remote()
    assert sent(n.local_key(CTRL, 2), "k") == [], "its repeats stay here"
    assert sent(n.local_key(CTRL, 0), "k") == [], "and so does its release"
    assert len(sent(n.local_key(KEY_A, 1), "k")) == 1, "a key pressed now goes over"


def test_a_key_pressed_over_there_is_let_go_of_there_after_coming_home():
    """The other way round, the other computer kept the key down: nothing
    over there changed hands, so nothing let go of it."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)            # over to the aio
    assert len(sent(n.local_key(CTRL, 1), "k")) == 1
    n.local_motion(+50, 0)                              # home, still held
    assert not n.cursor_is_remote()
    reps = sent(n.local_key(CTRL, 2), "k")
    assert [(m["d"], m["to"]) for m in reps] == [(2, "aio")], "its repeats go there"
    ups = sent(n.local_key(CTRL, 0), "k")
    assert ups == [dict(protocol.key(CTRL, False, epoch=n.epoch), to="aio")]
    assert sent(n.local_key(CTRL, 0), "k") == [], "once only"


def test_a_lost_link_forgets_where_keys_went_down():
    """The other computer let go of everything when the link went (P3)."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    n.local_key(CTRL, 1)
    n.link_lost()
    n.peer_online("aio")
    assert sent(n.local_key(CTRL, 0), "k") == [], "the pointer is home: nothing to end"


def test_a_button_let_go_of_where_it_was_pressed_goes_there_once():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    n.local_button("left", True)
    ups = sent(n.local_button("left", False), "b")
    assert len(ups) == 1 and ups[0]["to"] == "aio" and ups[0]["d"] == 0


def test_a_button_pressed_at_home_sends_no_release_away():
    n = hub()
    n.local_button("left", True)                    # pressed here
    n.local_pointer("laptop", 0, 384, -5, 0)        # then over to the aio
    ups = sent(n.local_button("left", False), "b")
    assert len(ups) == 1 and ups[0]["to"] == "aio", "only where the pointer is, as before"


def test_a_handover_forgets_where_buttons_went_down():
    """A handover lets go of everything over there (P3); a later release
    has nothing left to end there."""
    n = peer()
    n.on_message(grant_to("aio", 2, "aio"))
    n.local_pointer("aio", 1919, 540, +5, 0)        # over to the laptop
    assert n.cursor_is_remote()
    n.local_button("left", True)
    n.on_message(grant_to("laptop", 3, "laptop"))   # the laptop takes control
    n.on_message(grant_to("aio", 4, "aio"))         # and the aio again, at home
    assert n.holds() and not n.cursor_is_remote()
    assert sent(n.local_button("left", False), "b") == []


def test_a_button_held_here_for_the_driver_is_known():
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))      # the laptop drives, cursor here
    n.on_message(protocol.button("left", True, epoch=2))
    assert n.pressed_here_for_another("left") is True
    n.on_message(protocol.button("left", False, epoch=2))
    assert n.pressed_here_for_another("left") is False


def test_a_held_crossing_stops_at_the_edge_and_says_so():
    """While the shell holds crossing - a drag from Linux waiting for its
    drop pad - the pointer stops at the edge as at a wall, and the push is
    said, so that the pad can come up under it. Moving along the edge is no
    push; let go, it crosses as ever."""
    n = hub()
    n.crossing_held = True
    a = n.local_pointer("laptop", 0, 384, -5, 0)    # against the aio's edge
    assert n.cursor_is_remote() is False and a.held_at_edge
    assert sent(a, "p") == []
    a = n.local_pointer("laptop", 0, 390, 0, 6)     # along the edge
    assert not a.held_at_edge
    n.crossing_held = False
    a = n.local_pointer("laptop", 0, 390, -5, 0)
    assert n.cursor_is_remote() is True and not a.held_at_edge


def test_a_held_crossing_never_keeps_the_pointer_from_coming_home():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)        # over to the aio
    n.crossing_held = True
    a = n.local_motion(+50, 0)
    assert n.cursor_is_remote() is False and not a.held_at_edge, "only leaving waits"


def test_buttons_let_go_of_by_a_handover_are_said_to_be_forced():
    """Released by us, not by the person: what they were dragging is
    abandoned (Node._apply), never dropped."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    n.on_message(protocol.button("left", True, epoch=2))
    a = n.on_message(grant_to("aio", 3, "aio"))
    assert ("button", "left", False) in a.inject and a.forced_release
    assert not n.on_message(grant_to("laptop", 4, "aio")).forced_release, "nothing held"


# ================================================ keyboard follows cursor
def test_typing_goes_nowhere_while_the_cursor_is_at_home():
    n = hub()
    assert n.local_key(30, True).send == []


def test_typing_follows_the_cursor_away():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    k = sent(n.local_key(30, True), "k")
    assert k[0]["c"] == 30 and k[0]["e"] == n.epoch


def test_a_node_that_does_not_drive_still_forwards_its_keyboard():
    """The whole point of decoupling them: drive with one machine's mouse and
    type on the other machine's keyboard."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))   # the laptop drives, cursor there
    assert n.holds() is False
    assert n.cursor_is_remote() is True
    assert len(sent(n.local_key(30, True), "k")) == 1


def test_the_node_hosting_the_cursor_types_locally():
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))      # laptop drives, cursor is HERE
    assert n.holds() is False
    assert n.suppress_keyboard() is False           # so type straight into itself
    assert n.suppress_mouse() is True               # but the mouse can only claim


# =========================================================== claiming
def test_a_knock_does_not_claim():
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert n.local_pointer("aio", 500, 500, 3, 0).send == []


def test_reaching_for_the_mouse_claims():
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    a = n.local_pointer("aio", 500, 500, 9, 0)
    c = sent(a, "claim")
    assert c[0]["node"] == "aio" and c[0]["reason"] == "motion"


def test_a_click_claims():
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert sent(n.local_button("left", True), "claim")[0]["reason"] == "click"


def test_a_node_forbidden_to_drive_never_claims():
    """may_drive:false + may_be_driven:true is a kiosk."""
    n = peer(may_drive=False)
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert n.local_pointer("aio", 500, 500, 99, 0).send == []
    assert n.local_button("left", True).send == []


def test_the_hub_grants_a_claim_and_the_epoch_moves():
    n = hub()
    before = n.epoch
    a = n.on_message(protocol.claim("aio", "motion"))
    b = sent(a, "baton")
    assert b[0]["holder"] == "aio"
    assert b[0]["epoch"] == before + 1
    assert n.holds() is False


def test_the_cursor_jumps_to_the_machine_that_claimed():
    n = hub()
    a = n.on_message(protocol.claim("aio", "motion"))
    assert sent(a, "baton")[0]["screen"] == "aio"


def test_claiming_back_returns_the_cursor_to_our_remembered_home():
    """You left the laptop at a spot; taking it back should not dump you in a
    corner."""
    clk = FakeClock()
    n = hub(clock=clk)
    n.local_pointer("laptop", 800, 250, 1, 0)      # remember where we were
    clk.advance(1000)
    n.on_message(protocol.claim("aio", "motion"))
    clk.advance(1000)
    a = n.on_message(protocol.claim("laptop", "motion"))
    g = sent(a, "baton")[0]
    assert (g["screen"], g["x"], g["y"]) == ("laptop", 800, 250)


def test_the_hub_arbitrates_its_own_claim_instead_of_posting_it():
    """It used to send itself a claim over the wire, where only a peer that
    cannot answer would see it - so the hub could give the baton away but never
    take it back."""
    clk = FakeClock()
    n = hub(clock=clk)
    n.on_message(protocol.claim("aio", "motion"))      # hand it over
    assert n.holds() is False
    clk.advance(1000)                                  # past the anti-thrash guard

    a = n.local_pointer("laptop", 500, 300, 20, 0)     # reach for our own mouse
    assert sent(a, "claim") == []                      # not posted to anyone
    assert sent(a, "baton")[0]["holder"] == "laptop"   # granted on the spot
    assert n.holds() is True


def test_only_the_hub_arbitrates():
    n = peer()
    assert n.on_message(protocol.claim("aio", "motion")).send == []


# ============================================================ being driven
def test_a_position_for_our_screen_is_injected():
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    a = n.on_message(protocol.pos("aio", 0.5, 0.5, epoch=2))
    assert a.inject == [("move_abs", 960, 540, DRIVEN)]   # one of a stream


def test_a_position_for_somebody_elses_screen_is_ignored():
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    assert n.on_message(protocol.pos("laptop", 0.5, 0.5, epoch=2)).inject == []


def test_input_from_a_stale_epoch_is_discarded():
    """This is what makes a handover atomic - a burst still in flight when the
    baton moved must not land afterwards."""
    n = peer()
    n.on_message(grant_to("laptop", 5, "aio"))
    assert n.on_message(protocol.pos("aio", 0.9, 0.9, epoch=4)).inject == []
    assert n.on_message(protocol.key(30, True, epoch=4)).inject == []


def test_a_node_that_may_not_be_driven_injects_nothing():
    n = peer(may_be_driven=False)
    n.on_message(grant_to("laptop", 2, "aio"))
    assert n.on_message(protocol.pos("aio", 0.5, 0.5, epoch=2)).inject == []
    assert n.on_message(protocol.key(30, True, epoch=2)).inject == []


def test_keys_and_buttons_are_injected():
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    assert n.on_message(protocol.key(30, True, epoch=2)).inject == [("key", 30, True)]
    assert n.on_message(protocol.button("left", True, epoch=2)).inject == \
        [("button", "left", True)]
    assert n.on_message(protocol.wheel(0, -1, epoch=2)).inject == [("wheel", 0, -1)]


def test_a_ping_is_answered():
    n = peer()
    assert n.on_message(protocol.ping(7)).send == [protocol.pong(7)]


def test_being_driven_feeds_the_watchdog():
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "aio"))
    for _ in range(5):
        clk.advance(1400)                     # just inside the 1500ms TTL
        n.on_message(protocol.pos("aio", 0.5, 0.5, epoch=2))
        assert n.suppress_mouse() is True
    clk.advance(1501)
    assert n.suppress_mouse() is False


# ======================================================= P3: nothing sticks
def test_a_handover_releases_everything_we_are_holding_down():
    """A key latched on a uinput device outlives the process that set it."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    n.on_message(protocol.key(29, True, epoch=2))       # Ctrl down
    n.on_message(protocol.button("left", True, epoch=2))
    a = n.on_message(grant_to("aio", 3, "aio"))
    assert ("key", 29, False) in a.inject
    assert ("button", "left", False) in a.inject


def test_a_dead_link_releases_everything_and_un_suppresses():
    """P2 and P3 together, without asking anyone's permission."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))     # laptop drives, cursor is here
    n.on_message(protocol.key(29, True, epoch=2))  # so Ctrl really does go down
    assert n.suppress_mouse() is True
    a = n.link_lost()
    assert ("key", 29, False) in a.inject
    assert n.suppress_mouse() is False


def test_the_failsafe_works_on_any_node_not_just_the_hub():
    """In the peer model every node can be the one that is stuck."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    a = n.local_failsafe()
    assert sent(a, "release")[0]["node"] == "aio"
    assert n.suppress_mouse() is False


def test_a_key_up_is_always_accepted():
    """Refusing one is how a modifier gets stuck down forever."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    n.on_message(protocol.key(29, True, epoch=2))
    n.on_message(grant_to("laptop", 2, "laptop"))       # cursor leaves us
    assert n.cursor_is_remote() is True
    assert n.on_message(protocol.key(29, False, epoch=2)).inject == [("key", 29, False)]


def test_a_key_down_for_a_screen_we_no_longer_host_is_refused():
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert n.on_message(protocol.key(30, True, epoch=2)).inject == []


def test_a_stale_grant_changes_nothing():
    n = peer()
    n.on_message(grant_to("laptop", 5, "aio"))
    n.on_message(grant_to("aio", 3, "laptop"))
    assert n.epoch == 5
    assert n.holds() is False


# ================================================== the round trip, end to end
def test_a_full_crossing_and_return():
    """The laptop drives onto the AIO, the AIO injects, and it comes back."""
    laptop, aio = hub(), peer()
    aio.on_message(grant_to("laptop", 1, "laptop"))

    a = laptop.local_pointer("laptop", 0, 384, -5, 0)      # cross over
    assert laptop.cursor.screen == "aio"
    for m in a.send:
        aio.on_message(m)
    assert aio.cursor.screen == "aio"
    assert (aio.cursor.x, aio.cursor.y) == (laptop.cursor.x, laptop.cursor.y)

    a = laptop.local_motion(-300, 100)                     # drive around over there
    for m in a.send:
        aio.on_message(m)
    assert (aio.cursor.x, aio.cursor.y) == (laptop.cursor.x, laptop.cursor.y)

    a = laptop.local_motion(+5000, 0)                      # and push back home
    assert laptop.cursor.screen == "laptop"
    assert laptop.suppress_mouse() is False
    # Exactly one position goes out on the way home - no stream while the cursor
    # is on our own screen, but the machine we left has to be told it has gone,
    # or it keeps believing it still hosts the cursor.
    assert [m["s"] for m in sent(a, "p")] == ["laptop"]


# ========================= never leave someone unable to type
def test_a_claim_that_goes_unanswered_is_chased():
    """A claim refused by the hub's anti-thrash guard is SILENT - the claimer is
    told nothing. A real mouse papers over that by streaming events, but a lost
    claim, a wedged hub or a half-dead link leaves a machine whose mouse and
    keyboard both go nowhere."""
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert sent(n.local_pointer("aio", 500, 500, 20, 0), "claim")   # asked once

    assert n.check_claim().send == []          # too soon to chase
    clk.advance(401)
    assert sent(n.check_claim(), "claim")[0]["reason"] == "retry"


def test_it_stops_waiting_and_takes_the_machine_back():
    """The whole point. Handing someone back their own keyboard is always right;
    the worst case is two machines briefly both live, which is recoverable -
    unlike a computer you cannot type on."""
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "laptop"))
    n.local_pointer("aio", 500, 500, 20, 0)
    assert n.suppress_mouse() is True

    a = None
    for _ in range(6):                          # nobody ever answers
        clk.advance(401)
        a = n.check_claim()
        if a.gave_up:
            break                               # and stops asking after that

    assert a.gave_up is True
    assert sent(a, "release")[0]["node"] == "aio"
    assert n.suppress_mouse() is False          # mouse is ours again
    assert n.suppress_keyboard() is False       # and so is the keyboard


def test_it_gives_up_within_a_couple_of_seconds():
    """Long enough not to fight a busy link, short enough that nobody concludes
    the machine has crashed."""
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "laptop"))
    n.local_pointer("aio", 500, 500, 20, 0)
    start = clk.t
    while True:
        clk.advance(401)
        if n.check_claim().gave_up:
            break
        assert clk.t - start < 5000, "took too long to rescue the user"
    assert clk.t - start <= 2500


def test_a_granted_claim_stops_the_chase():
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "laptop"))
    n.local_pointer("aio", 500, 500, 20, 0)
    n.on_message(grant_to("aio", 3, "aio"))     # the hub answers
    clk.advance(5000)
    a = n.check_claim()
    assert a.send == [] and a.gave_up is False


def test_nothing_is_chased_when_nothing_was_asked():
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "laptop"))
    clk.advance(10000)
    assert n.check_claim().send == []


def test_giving_up_also_releases_anything_held():
    """P3 still applies on this path - it is a transition like any other."""
    clk = FakeClock()
    n = peer(clock=clk)
    n.on_message(grant_to("laptop", 2, "aio"))        # laptop drives, cursor HERE
    n.on_message(protocol.key(29, True, epoch=2))     # so Ctrl really goes down
    n.local_pointer("aio", 500, 500, 20, 0)           # we reach for our own mouse
    for _ in range(6):
        clk.advance(401)
        a = n.check_claim()
        if a.gave_up:
            break
    assert ("key", 29, False) in a.inject


# ---------------------------- auto-repeat must reach the injector intact
def test_a_repeat_reaches_the_injector_as_a_repeat():
    """Flattening it into another press is the bug: on Linux that reads as a
    duplicate press, which libinput filters while restarting the compositor's
    repeat timer - so a held key typed exactly one character."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    got = []
    for value in (protocol.KEY_DOWN, protocol.KEY_REPEAT, protocol.KEY_REPEAT,
                  protocol.KEY_UP):
        got += n.on_message(protocol.key(32, value, epoch=2)).inject
    assert got == [("key", 32, 1), ("key", 32, 2), ("key", 32, 2), ("key", 32, 0)]


def test_a_repeat_keeps_the_key_held_for_P3():
    """A repeat must not look like a release, or the key would be dropped from
    the held set and never released on a handover."""
    n = peer()
    n.on_message(grant_to("laptop", 2, "aio"))
    n.on_message(protocol.key(29, protocol.KEY_DOWN, epoch=2))
    n.on_message(protocol.key(29, protocol.KEY_REPEAT, epoch=2))
    a = n.on_message(grant_to("aio", 3, "aio"))       # handover
    assert ("key", 29, False) in a.inject             # still released


def test_a_repeat_is_refused_for_a_screen_we_do_not_host():
    n = peer()
    n.on_message(grant_to("laptop", 2, "laptop"))
    assert n.on_message(protocol.key(32, protocol.KEY_REPEAT, epoch=2)).inject == []


def test_typing_forwards_the_repeat_value_it_was_given():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)          # cursor is away
    k = sent(n.local_key(32, protocol.KEY_REPEAT), "k")
    assert k[0]["d"] == protocol.KEY_REPEAT


# ------------------------------------------------ machines that are not there
def test_a_machine_that_is_not_connected_is_a_wall():
    """Seen on the laptop with linking off: pushing past the edge towards the
    AIO - arranged, but not connected - flipped the cursor between the two
    machines dozens of times a second. With linking on, the laptop's own pointer
    would have frozen while it steered a screen that was not there."""
    c = NodeCore("laptop", desk("laptop"), {}, is_hub=True, clock=FakeClock())
    a = c.local_pointer("laptop", 0, 384, -5, 0)
    assert c.cursor.screen == "laptop"
    assert not c.cursor_is_remote() and c.suppress_mouse() is False
    assert not sent(a, "p"), "nothing sent towards a machine that is not there"


def test_losing_the_link_makes_the_peer_a_wall_again():
    c = hub()
    c.local_pointer("laptop", 0, 384, -5, 0)
    assert c.cursor.screen == "aio"
    a = c.link_lost()
    # home at once, to where it left - and the real pointer put there too
    assert (c.cursor.screen, c.cursor.x, c.cursor.y) == ("laptop", 0, 384)
    assert ("move_abs", 0, 384) in a.inject
    c.baton.apply(c.arbiter.grant)                # holding control again
    c.local_pointer("laptop", 0, 384, -5, 0)
    assert c.cursor.screen == "laptop", "and cannot go back while it is gone"


def test_a_message_from_a_newer_1x_is_ignored_not_an_error():
    """The 1.x promise: a later 1.x may add message types and fields, and an
    older one ignores what it does not know. If this ever raised or acted,
    a 1.1 could not talk to a 1.0."""
    from link.desk import simple
    lay = simple("laptop", (1366, 768), "aio", (1920, 1080), "right")
    for hub in (True, False):
        c = NodeCore("laptop", lay, {}, is_hub=hub)
        for msg in ({"t": "a_feature_from_the_future", "x": 1},
                    {"t": "baton", "holder": "laptop", "epoch": 1,
                     "screen": "laptop", "x": 1, "y": 1, "held": [],
                     "a_new_optional_field": {"nested": True}}):
            a = c.on_message(dict(msg))
            if msg["t"] != "baton":
                assert (a.send, a.inject) == ([], []), msg


# ============================== this computer's power keys stay on it
def test_power_sleep_and_wake_stay_on_this_computer():
    """The keyboard is held for the other computer while the cursor is there,
    so these went with it - or, when a keyboard's media device listed them,
    that device was never read at all. They are about THIS computer: pressed
    here again instead, never sent."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)        # the cursor is on the aio
    for code in (116, 142, 143):                     # KEY_POWER, KEY_SLEEP, KEY_WAKEUP
        a = n.local_key(code, 1)
        assert sent(a, "k") == [], code
        assert ("key", code, 1) in a.inject
        a = n.local_key(code, 0)
        assert sent(a, "k") == [], code
        assert ("key", code, 0) in a.inject


def test_num_lock_stays_with_its_own_keyboard():
    """A number-pad key is sent as its own keyboard's Num Lock means it
    (2026-12-23), so Num Lock must change that keyboard's computer - pressed
    with the pointer elsewhere, it used to change the other computer's, and
    the number pad in the person's hand did not change at all."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)        # the cursor is on the aio
    a = n.local_key(69, 1)                           # KEY_NUMLOCK
    assert sent(a, "k") == [] and ("key", 69, 1) in a.inject
    n.local_motion(+50, 0)                           # home before letting go
    assert ("key", 69, 0) in n.local_key(69, 0).inject
    assert n.local_key(69, 1).inject == [], "at home, the system has it itself"


def test_the_volume_still_follows_the_cursor():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    for code in (113, 114, 115):                     # mute, volume down, up
        a = n.local_key(code, 1)
        assert len(sent(a, "k")) == 1 and a.inject == [], code


def test_at_home_power_keys_are_left_to_the_system():
    n = hub()
    a = n.local_key(116, 1)
    assert a.send == [] and a.inject == []


def test_a_power_key_let_go_after_the_cursor_came_home_is_let_go_here():
    """Pressed with the cursor away, released after it came back: the press
    was made here by Nishro Link, so its release must be too, or the key
    stays down."""
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    assert ("key", 142, 1) in n.local_key(142, 1).inject
    n.local_motion(+50, 0)
    assert n.cursor_is_remote() is False
    assert ("key", 142, 0) in n.local_key(142, 0).inject
    assert n.local_key(142, 1).inject == [], "at home again, the system has it"


# ======================================== a volume dial, rolled
# Measured on the AIO's keyboard: rolled, its volume dial sends one press per
# click, 7-57 ms apart (16 in 0.29 s up, 19 in 0.39 s down). An earlier
# change took such runs for one click's bounce and grouped them - a roll then
# moved the volume by one or two steps ("some clicks are not registering").
ROLL_UP_MS = (0, 13, 43, 7, 19, 8, 32, 13, 25, 9, 16, 13, 22, 13, 31, 14)


def test_every_click_of_a_rolled_dial_reaches_the_other_computer():
    clock = FakeClock()
    n = hub(clock)
    n.local_pointer("laptop", 0, 384, -5, 0)
    presses = releases = 0
    for gap in ROLL_UP_MS:
        clock.advance(gap)
        presses += len(sent(n.local_key(115, 1), "k"))
        releases += len(sent(n.local_key(115, 0), "k"))
    assert presses == releases == len(ROLL_UP_MS) == 16


def test_one_click_of_the_dial_is_one_press_over_there():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)
    assert [(k["c"], k["d"]) for k in sent(n.local_key(114, 1), "k")] == [(114, 1)]
    assert [(k["c"], k["d"]) for k in sent(n.local_key(114, 0), "k")] == [(114, 0)]



# ============================================ a mouse's side buttons (2026-12-23)
def test_back_and_forward_follow_the_pointer_and_are_let_go_where_pressed():
    n = hub()
    n.local_pointer("laptop", 0, 384, -5, 0)        # the cursor is on the aio
    a = n.local_button("back", True)
    assert [m["k"] for m in sent(a, "b")] == ["back"]
    n.local_motion(+50, 0)                           # home, still held
    a = n.local_button("back", False)
    assert [(m["k"], m["d"], m.get("to")) for m in sent(a, "b")] == [("back", 0, "aio")]
