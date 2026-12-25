"""Caps Lock, one for the whole group (NodeCore.local_caps).

The maintainer's choice, 2026-12-25: "caps lock change should affect all
connected device, and states should be same everywhere". Each computer reads
its own Caps Lock; a change it did not make to match the group's becomes the
group's - decided by the hub, in the order the changes reach it - and every
other computer makes its own the same with one press, read first
(inject.CapsKeeper). The key itself still goes where the pointer is.
"""
import sys
import threading
import time
import types

import pytest

from link import agent, keymap, protocol
from link.desk import Desk
from link.inject import CapsKeeper, LinuxInjector
from link.node import NodeCore

from test_node import FakeClock
from test_node_live import FakeInjector as LiveInjector


# ================================================== a group, on paper
class Group:
    """The laptop (the hub) and its members, their messages carried as
    Node._send and Node._pump carry them - a member's "capsnow" to the hub's
    caps_reported, the hub's to everyone or to the one it names - and each
    computer's Caps Lock pressed by Nishro Link to match (as CapsKeeper does:
    only where it differs) and read again after everything that arrives, as
    the heartbeat reads it."""

    def __init__(self, *members, policies=None, stuck=(), laggy=(), clock=None):
        self.clock = clock or FakeClock()
        names = ("laptop",) + members
        lay = Desk(node="laptop")
        for i, name in enumerate(names):
            lay.add(name, 1920, 1080, owner=name, x=1920 * i, y=0)
        self.cores = {
            name: NodeCore(name, Desk.from_dict(lay.to_dict(), node=name),
                           dict((policies or {}).get(name, {})),
                           is_hub=name == "laptop", clock=self.clock)
            for name in names}
        self.hub = self.cores["laptop"]
        for name in members:
            self.link(name)
        self.lock = {name: False for name in names}    # each one's Caps Lock
        self.pressed = {name: 0 for name in names}     # presses made to match
        self.stuck = set(stuck)     # where the key does something else
        self.wire = []              # (sender, message), in the order sent
        self.said = []              # everything ever sent, in order
        # Where a press lands late, as on a real desktop: pressed by a real
        # CapsKeeper and read through it, as the heartbeat reads
        # (Injector.capslock_now), each press seen only once land() says so.
        self.boards = {name: Laggy() for name in laggy}
        self.keepers = {name: CapsKeeper(b.read, b.press, clock=lambda: self.clock() / 1000)
                        for name, b in self.boards.items()}

    def link(self, name):
        self.hub.peer_online(name)
        self.cores[name].peer_online("laptop")

    def unlink(self, name):
        """The member's link died: what was on the wire from it is lost."""
        self.wire = [(s, m) for s, m in self.wire if s != name
                     and m.get("to") not in (name,)]
        self.hub.peer_online(name, False)
        self.act(name, self.cores[name].link_lost())

    def join(self, name):
        """The member is back: the hub's accept tells it the group's."""
        self.link(name)
        self.cores[name].new_session()
        if self.hub.caps_group is not None:
            self.wire.append(("laptop", dict(protocol.caps(self.hub.caps_group),
                                             to=name)))

    def act(self, name, a):
        for m in a.send:
            self.wire.append((name, dict(m)))
            self.said.append((name, dict(m)))
        for what in a.inject:
            if what[0] == "caps":
                self.press(name, what[1])

    def press(self, name, on):
        if name in self.keepers:
            self.keepers[name](on)
            self.pressed[name] = self.boards[name].presses
        elif self.lock[name] != on and name not in self.stuck:
            self.lock[name] = on
            self.pressed[name] += 1

    def land(self, name):
        """The presses made on this one are through: its desktop has had them."""
        self.boards[name].land()
        self.lock[name] = self.boards[name].on

    def read(self, name):
        keep = self.keepers.get(name)
        on = keep.reading() if keep else self.lock[name]
        self.act(name, self.cores[name].local_caps(on))

    def read_all(self):
        for name in self.cores:
            self.read(name)

    def person_presses(self, name):
        """Caps Lock pressed on this computer, where the pointer is."""
        self.lock[name] = not self.lock[name]
        if name in self.boards:
            self.boards[name].on = self.lock[name]
        self.read(name)

    def carry(self):
        while self.wire:
            sender, msg = self.wire.pop(0)
            if sender == "laptop":
                to = msg.get("to")
                for name, core in self.cores.items():
                    if name != "laptop" and to in (None, name) \
                            and "laptop" in core.online:
                        self.act(name, core.on_message(msg))
            elif msg["t"] == "capsnow":
                self.act("laptop", self.hub.caps_reported(
                    sender, msg.get("on"), msg.get("n")))
            self.read_all()
        return self

    def told(self, t):
        return [m for _, m in self.said if m["t"] == t]


def started(*members, **kw):
    g = Group(*members, **kw)
    g.read_all()
    return g.carry()


# ------------------------------------------------------- the group's one
def test_a_change_on_the_hub_reaches_every_member():
    g = started("aio", "desktop-1")
    g.person_presses("laptop")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": True}
    assert g.pressed == {"laptop": 0, "aio": 1, "desktop-1": 1}


def test_a_change_on_a_member_reaches_the_hub_and_the_others():
    """The AIO's own keyboard - or the laptop's, with the pointer on the AIO:
    the key goes where the pointer is, and changes the AIO's first."""
    g = started("aio", "desktop-1")
    g.person_presses("aio")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": True}
    assert g.pressed == {"laptop": 1, "aio": 0, "desktop-1": 1}
    g.person_presses("desktop-1")
    g.carry()
    assert g.lock == {"laptop": False, "aio": False, "desktop-1": False}


def test_a_press_made_to_match_is_not_told_again():
    """Only changes are told, and a press made to match is none: each change
    is one report and one word from the hub, and then nothing more."""
    g = started("aio", "desktop-1")
    before = len(g.said)
    g.person_presses("aio")
    g.carry()
    assert [m["t"] for _, m in g.said[before:]] == ["capsnow", "caps"]
    g.read_all()
    g.carry()
    assert len(g.said) == before + 2


def test_where_caps_lock_does_something_else_nothing_goes_round():
    """Caps Lock made a Ctrl or an Escape there: the press changes nothing,
    and nothing is told about it - the others are not set off again."""
    g = started("aio", "desktop-1", stuck={"aio"})
    g.person_presses("laptop")
    g.carry()
    assert g.lock == {"laptop": True, "aio": False, "desktop-1": True}
    quiet = len(g.said)
    g.read_all()
    g.carry()
    assert len(g.said) == quiet
    g.person_presses("laptop")
    g.carry()
    assert g.lock == {"laptop": False, "aio": False, "desktop-1": False}


def test_the_hub_starts_the_group_with_its_own():
    g = Group("aio")
    g.lock["laptop"] = True
    g.read("laptop")
    assert g.hub.caps_group is True
    assert g.told("caps") == [protocol.caps(True, "laptop", 1)]


def test_a_computer_that_joins_takes_the_groups():
    g = Group("aio")
    g.unlink("aio")
    g.lock["laptop"] = True
    g.read_all()
    g.carry()
    assert g.lock["aio"] is False                  # not here: nothing reached it
    g.join("aio")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True}
    assert g.pressed["aio"] == 1


def test_one_that_joins_before_its_first_reading_takes_it_then():
    """Under the Windows service the desk agent can start after the link is
    up: the computer's first reading is where it learns its own."""
    g = Group("aio")
    g.lock = {"laptop": True, "aio": False}
    g.read("laptop")
    g.cores["aio"].on_message(protocol.caps(True))   # before any reading of its own
    g.read("aio")
    assert g.lock["aio"] is True


def test_nothing_is_pressed_on_a_guess():
    """No group's yet - the hub has not read its own: a member keeps its own,
    and the hub says nothing to one that joins."""
    g = Group("aio")
    g.lock["aio"] = True
    g.read("aio")
    g.carry()
    assert g.lock == {"laptop": False, "aio": True} and g.told("caps") == []


def test_a_change_made_with_the_hub_away_is_kept():
    """Caps Lock pressed on the AIO while its link was down: when it is back,
    that is the newest change, and the group takes it rather than undo it."""
    g = started("aio", "desktop-1")
    g.unlink("aio")
    g.person_presses("aio")
    assert g.told("capsnow") == []               # nobody to tell
    g.join("aio")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": True}


def test_a_change_the_hub_may_never_have_had_is_told_again():
    """Told as the link went down - it may have arrived or not."""
    g = started("aio")
    g.person_presses("aio")                      # on the wire...
    g.unlink("aio")                              # ...and lost with the link
    g.join("aio")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True}


def test_a_change_that_reached_the_hub_is_not_told_twice():
    g = started("aio")
    g.person_presses("aio")
    g.carry()
    told = len(g.told("capsnow"))
    g.unlink("aio")
    g.join("aio")
    g.carry()
    assert len(g.told("capsnow")) == told
    assert g.lock == {"laptop": True, "aio": True}


def test_a_change_told_on_coming_back_does_not_overrule_a_newer_one():
    """Once said, it is said: a newer change from another computer is
    followed, not undone by the old one said again."""
    g = started("aio", "desktop-1")
    g.unlink("aio")
    g.person_presses("aio")                  # on, with the hub away
    g.link("aio")
    g.cores["aio"].new_session()
    g.person_presses("aio")                  # off, as the group's is
    g.person_presses("aio")                  # on again: told at once
    g.wire.append(("laptop", dict(protocol.caps(False), to="aio")))   # the hub's, as it joined
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": True}
    g.person_presses("desktop-1")
    g.carry()
    assert g.lock == {"laptop": False, "aio": False, "desktop-1": False}


def test_every_word_on_the_groups_is_passed_to_the_injector():
    """This computer's reading can be a moment old - two words can come
    before the next - and the injector's is not (CapsKeeper): so it is asked
    each time, and decides."""
    g = started("aio", "desktop-1")
    aio = g.cores["aio"]
    assert aio.on_message(protocol.caps(True, "laptop", 2)).inject == [("caps", True)]
    assert aio.on_message(protocol.caps(False, "laptop", 3)).inject == [("caps", False)]
    hub = g.hub
    assert hub.caps_reported("aio", True, 1).inject == [("caps", True)]
    assert hub.caps_reported("desktop-1", False, 1).inject == [("caps", False)]


def test_two_presses_before_the_answer_end_with_the_second():
    """What the hub decided before the newest report reached it is older:
    the AIO is never pressed back to its own first change."""
    g = started("aio", "desktop-1")
    g.person_presses("aio")
    g.person_presses("aio")
    g.carry()
    assert g.lock == {"laptop": False, "aio": False, "desktop-1": False}
    assert g.pressed["aio"] == 0


def test_changes_on_two_members_at_once_end_the_same_everywhere():
    """Decided in the order they reach the hub; each member takes no notice
    of what was decided before its own change got there."""
    g = started("aio", "desktop-1")
    g.person_presses("aio")
    g.person_presses("aio")
    g.person_presses("desktop-1")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": True}


def test_a_press_put_right_at_once_ends_the_same_everywhere():
    """Caps Lock pressed on the laptop by mistake, and at once again to put
    it right. Over Wi-Fi the hub's two words can reach the AIO together,
    before its first press has landed there: the AIO presses again, and
    nothing of its presses half done is told as its own change. (Found on
    paper, writing the design notes: the AIO pressed once, so ended on, and
    told everyone so - every computer ended on.)"""
    g = started("aio", laggy={"aio"})
    g.person_presses("laptop")
    g.person_presses("laptop")
    g.carry()                                    # both words, before a press lands
    g.land("aio")
    g.clock.advance(CapsKeeper.SETTLE_S * 1000)
    g.read_all()
    g.carry()
    assert g.lock == {"laptop": False, "aio": False}
    assert g.pressed["aio"] == 2
    assert g.told("capsnow") == []


def test_a_press_landing_between_two_words_is_not_told_as_a_change():
    """The first word's press lands, then the second comes before the
    heartbeat has read it: what it reads then is the first press done, the
    group's already other - its own press, not the person's."""
    g = started("aio", laggy={"aio"})
    g.person_presses("laptop")
    g.carry()
    g.land("aio")                                # on, not read yet
    g.person_presses("laptop")
    g.carry()
    g.land("aio")
    g.read_all()
    g.carry()
    assert g.lock == {"laptop": False, "aio": False}
    assert g.told("capsnow") == []


def test_a_change_nobody_answers_is_given_up():
    """An older hub never answers: after CAPS_ANSWER_MS the member goes by
    what the hub says again."""
    g = started("aio", "desktop-1")
    aio = g.cores["aio"]
    g.person_presses("aio")
    g.wire.clear()                               # the hub never answers it
    aio.on_message(protocol.caps(False, "desktop-1", 1))
    g.carry()
    assert g.lock["aio"] is True                 # older than its own: not taken
    g.clock.advance(NodeCore.CAPS_ANSWER_MS + 1)
    g.act("aio", aio.on_message(protocol.caps(False, "desktop-1", 2)))
    assert g.lock["aio"] is False


def test_cannot_tell_is_no_change():
    g = started("aio")
    assert g.cores["aio"].local_caps(None).send == []
    assert g.cores["aio"].caps_here is False


def test_the_hub_ignores_a_report_with_no_number():
    g = started("aio")
    a = g.hub.caps_reported("aio", True, "x")
    assert a.send == [] and a.inject == []
    assert g.hub.caps_group is False


def test_only_the_hub_decides():
    """protocol.HUB_ONLY: a member's "caps" is not believed or passed on;
    a member's "capsnow" is the hub's to answer, never passed on as it came."""
    assert "caps" in protocol.HUB_ONLY and "capsnow" not in protocol.HUB_ONLY
    member = Group("aio").cores["aio"]
    assert member.caps_reported("laptop", True, 1).send == []
    hub = Group("aio").hub
    hub.on_message(protocol.caps(True, "aio", 1))
    assert hub.caps_group is None


# --------------------------------------------------------------- rights
def test_one_that_may_not_drive_keeps_its_change_to_itself():
    g = started("aio", "desktop-1", policies={"aio": {"may_drive": False}})
    g.person_presses("aio")
    g.carry()
    assert g.lock == {"laptop": False, "aio": True, "desktop-1": False}
    assert g.told("capsnow") == []


def test_the_hub_answers_one_it_knows_may_not_drive_with_the_groups():
    """Its own word is behind the hub's (an older member, or one whose
    rights just changed): the hub does not spread it, and says so to it
    alone - it keeps its own."""
    g = started("aio", "desktop-1")
    g.hub.rights["aio"] = {"may_drive": False, "may_be_driven": True}
    g.person_presses("aio")
    g.carry()
    assert g.lock == {"laptop": False, "aio": True, "desktop-1": False}
    answers = g.told("caps")[-1:]
    assert answers == [dict(protocol.caps(False, "aio", 1), to="aio")]


def test_one_that_may_not_be_driven_is_not_pressed():
    g = started("aio", "desktop-1", policies={"desktop-1": {"may_be_driven": False}})
    g.person_presses("aio")
    g.carry()
    assert g.lock == {"laptop": True, "aio": True, "desktop-1": False}
    assert g.pressed["desktop-1"] == 0


def test_a_hub_that_may_not_drive_starts_nothing():
    g = Group("aio", policies={"laptop": {"may_drive": False}})
    g.lock["laptop"] = True
    g.read("laptop")
    assert g.hub.caps_group is None and g.told("caps") == []


# ============================================== the press, made here
class Lock:
    """A computer's Caps Lock as CapsKeeper sees it: read, pressed."""

    def __init__(self, on=False, works=True):
        self.on, self.works = on, works
        self.presses = 0
        self.t = 0.0

    def read(self):
        return self.on

    def press(self):
        self.presses += 1
        if self.works:
            self.on = not self.on

    def keeper(self):
        return CapsKeeper(self.read, self.press, clock=lambda: self.t)


class Laggy(Lock):
    """A Caps Lock whose presses are seen only once they have landed - as
    Linux's light is set by the desktop once it has had the key."""

    def __init__(self, on=False, works=True):
        super().__init__(on, works)
        self.flying = 0

    def press(self):
        self.presses += 1
        self.flying += 1

    def land(self, n=None):
        n = self.flying if n is None else n
        self.flying -= n
        if self.works and n % 2:
            self.on = not self.on


def test_it_presses_only_where_it_differs():
    lock = Lock()
    keep = lock.keeper()
    assert keep(False) is False and lock.presses == 0
    assert keep(True) is True and lock.on is True
    lock.t += 1
    assert keep(True) is False and lock.presses == 1


def test_it_presses_nothing_where_it_cannot_tell():
    keep = CapsKeeper(lambda: None, lambda: pytest.fail("pressed blind"))
    assert keep(True) is False


def test_two_asks_for_the_same_close_together_are_one_press():
    """The reading lags the press - Linux's light is set by the desktop once
    it has had the key: the press on its way is believed, not made again."""
    lock = Laggy()
    keep = lock.keeper()
    assert keep(True) is True
    lock.t += 0.1
    assert keep(True) is False
    lock.land()
    assert lock.on is True and lock.presses == 1


def test_an_ask_undone_before_its_press_lands_is_pressed_back():
    """Caps Lock pressed by mistake on another computer and at once again:
    the two words can come together, before the first press has landed.
    Only a second press leaves this one as the second word said."""
    lock = Laggy()
    keep = lock.keeper()
    assert keep(True) is True
    lock.t += 0.01
    assert keep(False) is True
    assert keep(False) is False                  # and no third
    lock.land()
    assert lock.on is False and lock.presses == 2


def test_what_the_group_is_told_waits_while_a_press_made_to_match_lands():
    """A moment of those presses half done would look like the person's own
    change, and be told to every computer (NodeCore.local_caps)."""
    lock = Laggy()
    keep = lock.keeper()
    assert keep.reading() is False
    keep(True)
    assert keep.reading() is None                # on its way
    lock.land()
    assert keep.reading() is True                # seen: read at once
    keep(False)
    keep(True)                                   # pressed, and pressed back
    lock.land(1)
    assert keep.reading() is None                # half done
    lock.land()
    assert keep.reading() is None                # two presses look like none: waited out
    lock.t += CapsKeeper.SETTLE_S
    assert keep.reading() is True
    assert lock.presses == 3


def test_a_press_seen_to_work_lets_the_next_be_made_at_once():
    lock = Lock()
    keep = lock.keeper()
    keep(True)
    lock.t += 0.05
    assert keep(False) is True and lock.on is False and lock.presses == 2


def test_where_the_key_does_something_else_it_is_pressed_once_only():
    """Caps Lock made a Ctrl or an Escape: each press would be a stray Ctrl
    or Escape in the person's program. One shows it; then none, until this
    computer's Caps Lock changes by other means - the key works again."""
    lock = Lock(works=False)
    keep = lock.keeper()
    assert keep(True) is True
    lock.t += CapsKeeper.SETTLE_S + 0.1
    assert keep(True) is False and keep(False) is False and keep(True) is False
    assert lock.presses == 1
    lock.on, lock.works = True, True    # the person's own key: it works now
    assert keep(False) is True and lock.on is False


# ==================================== what each computer reads, and presses
def test_the_linux_device_has_lights_and_reads_its_own(monkeypatch):
    """The desktop keeps the lights of every keyboard it has in step - this
    device's too - so a computer with no keyboard plugged in can tell; and
    its own light is read first, which no program holding a keyboard can
    keep from the desktop's word."""
    from test_inject import LED_CAPSL, LED_NUML, _fake_evdev
    made = _fake_evdev(monkeypatch)
    for screen in ((1920, 1080), None):
        inj = LinuxInjector(screen=screen)
        assert made["cap"][0x11] == [LED_NUML, LED_CAPSL], screen
    monkeypatch.setattr(keymap, "capslock_now", lambda: "the keyboards'")
    inj.ui.device = types.SimpleNamespace(leds=lambda: [LED_NUML, LED_CAPSL])
    assert inj.capslock_now() is True
    inj.ui.device = types.SimpleNamespace(leds=lambda: [LED_NUML])
    assert inj.capslock_now() is False

    def gone():
        raise OSError(19, "No such device")
    inj.ui.device = types.SimpleNamespace(leds=gone)
    assert inj.capslock_now() == "the keyboards'"
    inj.ui.device = None
    assert inj.capslock_now() == "the keyboards'"


def test_the_linux_device_presses_caps_lock(monkeypatch):
    from test_inject import EV_KEY, LED_CAPSL, FakeUInput, _fake_evdev
    _fake_evdev(monkeypatch)
    inj = LinuxInjector(screen=(1920, 1080))
    inj.ui = FakeUInput()
    lit = []
    inj.ui.device = types.SimpleNamespace(leds=lambda: list(lit))
    inj.caps(False)
    assert inj.ui.writes == []
    inj.caps(True)
    assert inj.ui.writes == [(EV_KEY, 58, 1), ("syn",), (EV_KEY, 58, 0), ("syn",)]
    assert inj.capslock_now() is None            # the desktop has not had it yet
    lit.append(LED_CAPSL)
    assert inj.capslock_now() is True


@pytest.mark.skipif(sys.platform == "win32", reason="a colon in a file name")
def test_linux_reads_the_keyboards_lights_and_no_other(monkeypatch, tmp_path):
    """input<N>::capslock is a keyboard's, which the desktop sets; a light
    named otherwise is not, and can follow the text console instead."""
    for name, lit in (("input3::capslock", "0"), ("input9::capslock", "1"),
                      ("platform::capslock", "1")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "brightness").write_text(lit + "\n")
    monkeypatch.setattr(keymap, "LEDS", str(tmp_path))
    assert keymap.capslock_now() is True
    (tmp_path / "input9::capslock" / "brightness").write_text("0\n")
    assert keymap.capslock_now() is False


def test_linux_with_no_lights_cannot_tell(monkeypatch, tmp_path):
    monkeypatch.setattr(keymap, "LEDS", str(tmp_path))
    assert keymap._lit(keymap._capslock_lights()) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own word")
def test_windows_reads_its_own_word(monkeypatch):
    import ctypes
    asked = []

    def get_key_state(vk):
        asked.append(vk)
        return state["v"]
    state = {"v": 0x0001}
    monkeypatch.setattr(ctypes.windll.user32, "GetKeyState", get_key_state)
    assert keymap.capslock_now() is True
    state["v"] = -128                      # held down, not on
    assert keymap.capslock_now() is False
    assert asked == [0x14, 0x14]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_windows_presses_caps_lock_with_its_scan_code(monkeypatch):
    from test_inject import windows_injector_on_paper
    sent = []
    inj = windows_injector_on_paper(sent, scan=0x3A)
    state = {"on": True}
    monkeypatch.setattr(keymap, "capslock_now", lambda: state["on"])
    inj._caps = CapsKeeper(inj._caps_state, inj._caps_press)   # as __init__ makes it
    assert inj.capslock_now() is True
    inj.caps(True)
    assert sent == []
    inj.caps(False)
    assert sent == [(0x14, 0x3A, 0), (0x14, 0x3A, inj.KEYEVENTF_KEYUP)]
    assert inj.capslock_now() is None            # Windows has not had it yet
    state["on"] = False
    assert inj.capslock_now() is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows injector")
def test_the_windows_injector_reads_windows_word(monkeypatch):
    """Made as the desk agent makes it (nothing is sent in the making)."""
    from link.inject import WindowsInjector
    inj = WindowsInjector()
    monkeypatch.setattr(keymap, "capslock_now", lambda: "Windows' word")
    assert inj.capslock_now() == "Windows' word"


# ========================================================== the desk agent
def test_the_agent_says_when_caps_lock_changes_and_plays_the_press():
    """Under the Windows service the person's Caps Lock is read where they
    type - the agent's session - and the group's is pressed there."""
    from test_agent import FakeCapture, FakeInjector, Sink, wait
    from link.desktop import Desktop
    hub, sink = agent.AgentHub(), Sink()
    proxy = agent.AgentCapture(hub)
    proxy.start(sink)
    inj = FakeInjector()
    stop = threading.Event()
    t = threading.Thread(target=agent.run, args=(hub.port, hub.token), kwargs=dict(
        capture=FakeCapture(), injector=inj, detect=lambda: Desktop(0, 0, 1920, 1080),
        desk_name=lambda: "Default", watch_every=0.02, stop=stop), daemon=True)
    t.start()
    try:
        wait(lambda: hub.connected.is_set(), "the agent to connect")
        time.sleep(0.1)
        assert ("on_caps", True) not in sink.got and ("on_caps", False) not in sink.got
        inj.caps_lock = False
        wait(lambda: ("on_caps", False) in sink.got, "the first reading")
        inj.caps_lock = True
        wait(lambda: ("on_caps", True) in sink.got, "the change")
        time.sleep(0.1)
        assert [g for g in sink.got if g[0] == "on_caps"] == [
            ("on_caps", False), ("on_caps", True)]       # each once, not each look
        agent.AgentInjector(hub).caps(False)
        wait(lambda: ("caps", False) in inj.calls, "the press to be played")
        assert agent.AgentInjector(hub).capslock_now() is None
    finally:
        stop.set()
        hub.stop()


# ======================================================= over real links
class CapsBoard(LiveInjector):
    """A computer's Caps Lock for a live Node: the heartbeat reads it
    (capslock_now), Nishro Link presses it to match (caps), the person
    presses it (toggle)."""

    def __init__(self):
        super().__init__()
        self.on = False
        self.pressed = 0

    def capslock_now(self):
        return self.on

    def caps(self, on):
        if self.on != on:
            self.on = on
            self.pressed += 1

    def toggle(self):
        self.on = not self.on


def test_three_computers_keep_one_caps_lock_over_real_links():
    from test_multi_live import Trio
    trio = Trio()
    boards = {}
    for name, n in trio.nodes.items():
        boards[name] = n.injector = CapsBoard()
        n.caps_read = boards[name].capslock_now
    try:
        trio.start().all_connected()
        def same(on):
            """Every computer's Caps Lock `on`, and read so: a person's next
            press comes later than a reading, a fifth of a second."""
            return all(b.on is on and trio.core(k).caps_here is on
                       for k, b in boards.items())
        # Each has read its own and knows the group's: a change before its
        # first reading is no change (the one that joins takes the group's).
        trio.wait(lambda: all(trio.core(k).caps_here is False
                              and trio.core(k).caps_group is False for k in boards),
                  "everyone to know their own and the group's")
        boards["aio1"].toggle()
        trio.wait(lambda: same(True), "aio1's change to reach everyone")
        # Bangla typing is told too: here Caps Lock changed with no key
        # passing through it (bangla.Composer.caps_is).
        trio.wait(lambda: all(trio[k].typing._caps is True for k in boards),
                  "Bangla typing to take the new Caps Lock")
        boards["laptop"].toggle()
        trio.wait(lambda: same(False), "the laptop's change to reach everyone")
        time.sleep(0.6)                              # three looks more: all quiet
        assert same(False)
        assert {k: b.pressed for k, b in boards.items()} == {
            "laptop": 1, "aio1": 1, "aio2": 2}
    finally:
        trio.stop()


def test_a_computer_that_joins_later_is_told_the_groups():
    """Only the hub's word at the join can tell it: the change was made
    before it was there."""
    from test_multi_live import Trio
    trio = Trio()
    boards = {}
    for name, n in trio.nodes.items():
        boards[name] = n.injector = CapsBoard()
        n.caps_read = boards[name].capslock_now
    try:
        trio.start("laptop", "aio1")
        trio.wait(lambda: trio.core("aio1").caps_group is False
                  and trio.core("aio1").caps_here is False, "aio1 to know the group's")
        boards["laptop"].toggle()
        trio.wait(lambda: boards["aio1"].on and trio.core("laptop").caps_group,
                  "the laptop's change to reach aio1")
        assert boards["aio2"].on is False
        trio.start("aio2")
        trio.wait(lambda: boards["aio2"].on, "aio2 to take the group's as it joins")
        assert boards["aio2"].pressed == 1
    finally:
        trio.stop()


# ============================================= the lamps of a held keyboard
class Lamps:
    """A keyboard's device as show_lights sees it: its lamps lit, and what
    is written to it."""

    def __init__(self, on=()):
        self.on = set(on)
        self.writes = []

    def leds(self):
        return sorted(self.on)

    def write(self, etype, code, value):
        self.writes.append((etype, code, value))
        if etype == 0x11:
            (self.on.add if value else self.on.discard)(code)


def test_a_held_keyboards_lamps_show_the_desktops():
    """Held for another computer, a keyboard hears nothing from the desktop
    (the kernel's input_inject_event) - while its Caps Lock follows the
    group's and its Num Lock is pressed here. So its lamps are set to the
    desktop's; one not held is the desktop's to set, and a mouse has none."""
    from link.capture_linux import EV_LED, LED_CAPSL, LED_NUML, LinuxCapture
    c = LinuxCapture()
    held, free, mouse = Lamps(on={LED_NUML}), Lamps(), Lamps()
    c._paths = {"/dev/input/event3": held, "/dev/input/event4": free,
                "/dev/input/event5": mouse}
    c._lamps = {"/dev/input/event3": {LED_NUML, LED_CAPSL},
                "/dev/input/event4": {LED_NUML, LED_CAPSL}}
    c._taken = {"/dev/input/event3", "/dev/input/event5"}
    c.show_lights(frozenset({LED_NUML, LED_CAPSL}))
    assert held.writes == [(EV_LED, LED_CAPSL, 1), (0, 0, 0)]
    assert free.writes == [] and mouse.writes == []
    c.show_lights(frozenset({LED_NUML, LED_CAPSL}))
    assert len(held.writes) == 2                  # right already: nothing more
    c.show_lights(frozenset())
    assert held.writes[2:] == [(EV_LED, LED_NUML, 0), (EV_LED, LED_CAPSL, 0), (0, 0, 0)]
    c.show_lights(frozenset({LED_CAPSL}))
    assert held.on == {LED_CAPSL} and len(held.writes) == 7
    c.show_lights(None)                           # cannot tell: left as they are
    assert held.on == {LED_CAPSL} and len(held.writes) == 7


def test_a_keyboard_gone_while_its_lamps_are_set_is_no_trouble():
    from link.capture_linux import LED_CAPSL, LinuxCapture

    class Gone(Lamps):
        def leds(self):
            raise OSError(19, "No such device")
    c = LinuxCapture()
    c._paths, c._lamps = {"/dev/input/event3": Gone()}, {"/dev/input/event3": {LED_CAPSL}}
    c._taken = {"/dev/input/event3"}
    c.show_lights(frozenset({LED_CAPSL}))


def test_the_heartbeat_shows_the_desktops_lamps():
    from test_multi_live import Trio
    trio = Trio()
    shown = []
    trio.caps["laptop"].show_lights = shown.append
    trio["laptop"].lights_read = lambda: frozenset({1})
    try:
        trio.start("laptop")
        trio.wait(lambda: frozenset({1}) in shown, "the lamps to be shown")
    finally:
        trio.stop()
