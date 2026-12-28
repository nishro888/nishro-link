"""Linux device selection - specifically P6. See DESIGN.md section 4.

Only the pure parts. Opening real /dev/input nodes needs evdev and a Linux box;
deciding WHICH ones to open does not, and that is where the dangerous bug lives.
"""
import pytest

from link.capture_linux import (BTN_LEFT, KEY_A, REL_X, is_own_virtual_device,
                                should_capture)
from link.inject import VIRTUAL_DEVICE_NAME

KEYBOARD = ([KEY_A, 29, 42], [])
MOUSE = ([BTN_LEFT], [REL_X, 1])


# ---- P6: never read back our own injections ----
def test_our_own_virtual_device_is_refused():
    """The whole peer model turns on this. Both nodes capture AND inject at the
    same time, so reading our own uinput node back means: the peer injects here,
    we see it as local input, we claim the baton - forever, at wire speed."""
    assert should_capture(VIRTUAL_DEVICE_NAME, *MOUSE) is False
    assert should_capture(VIRTUAL_DEVICE_NAME, *KEYBOARD) is False


def test_a_stale_device_from_a_crashed_run_is_also_refused():
    """The kernel may suffix the name if the original node still exists."""
    assert is_own_virtual_device(VIRTUAL_DEVICE_NAME + " 1") is True
    assert should_capture(VIRTUAL_DEVICE_NAME + " 1", *MOUSE) is False


def test_another_vendors_device_is_not_mistaken_for_ours():
    assert is_own_virtual_device("Logitech USB Receiver") is False
    assert is_own_virtual_device("") is False
    assert is_own_virtual_device(None) is False


def test_game_modes_mouse_is_never_read_back():
    """P6 for game mode's relative mouse (inject.GAME_DEVICE_NAME): read
    back, a game's movement would look like this computer's own mouse and
    take the pointer."""
    from link.inject import GAME_DEVICE_NAME
    assert is_own_virtual_device(GAME_DEVICE_NAME) is True
    assert should_capture(GAME_DEVICE_NAME, [BTN_LEFT], [REL_X]) is False


def test_a_name_merely_containing_ours_is_still_refused_only_by_prefix():
    """Prefix, not substring: someone else's 'My Nishro Link Tester' is theirs."""
    assert is_own_virtual_device("My Nishro Link Virtual Input") is False


# ---- ordinary device selection ----
def test_real_keyboards_and_mice_are_captured():
    assert should_capture("AT Translated Set 2 keyboard", *KEYBOARD) is True
    assert should_capture("Logitech USB Optical Mouse", *MOUSE) is True


def test_a_mouse_is_recognised_by_its_button_alone():
    """Some pointing devices report buttons without REL_X."""
    assert should_capture("Some Touchpad", [BTN_LEFT], []) is True


@pytest.mark.parametrize("name,keys,rel", [
    ("Power Button", [116], []),
    ("Video Bus", [224, 225], []),
    ("HDA Intel HDMI", [], []),
    ("Lid Switch", [], []),
])
def test_things_that_are_not_input_devices_are_skipped(name, keys, rel):
    assert should_capture(name, keys, rel) is False


def test_the_device_name_is_the_single_source_of_truth():
    """capture_linux imports the name from inject, so the check can never drift
    away from the UInput() call it is guarding against."""
    import link.capture_linux as cl
    import link.inject as inj
    assert cl.VIRTUAL_DEVICE_NAME is inj.VIRTUAL_DEVICE_NAME


# ---- devices that appear later: hot-plug ----
class FakeDev:
    opened = []

    def __init__(self, path):
        spec = FakeEvdev.nodes[path]
        if spec is PermissionError:
            raise PermissionError(path)
        self.path, self.name, self._caps = path, spec[0], spec[1]
        self.grabbed = False
        FakeDev.opened.append(path)

    def capabilities(self):
        return self._caps

    def grab(self):
        self.grabbed = True

    def ungrab(self):
        self.grabbed = False

    def close(self):
        pass


class FakeEvdev:
    """Stands in for the evdev module: nodes are path -> (name, capabilities)."""
    nodes = {}
    inodes = {}
    InputDevice = FakeDev

    class ecodes:
        EV_SYN, EV_KEY, EV_REL = 0, 1, 2
        SYN_REPORT = 0
        REL_X, REL_Y, REL_HWHEEL, REL_WHEEL = 0, 1, 6, 8


class FakeSelector:
    def __init__(self):
        self.fds = []

    def register(self, d, _):
        self.fds.append(d)

    def unregister(self, d):
        self.fds.remove(d)


KBD = ("Wireless Keyboard", {1: [KEY_A, 29]})
MSE = ("USB Mouse", {1: [BTN_LEFT], 2: [REL_X]})
LID = ("Lid Switch", {5: [0]})


@pytest.fixture
def cap(monkeypatch):
    import sys
    from link import capture_linux
    FakeEvdev.nodes, FakeEvdev.inodes, FakeDev.opened = {}, {}, []
    FakeEvdev.props = {}
    monkeypatch.setitem(sys.modules, "evdev", FakeEvdev)
    monkeypatch.setattr(capture_linux.glob, "glob", lambda _: list(FakeEvdev.nodes))
    monkeypatch.setattr(capture_linux, "_inode", lambda p: FakeEvdev.inodes.get(p))
    # udev's word on each device (MOUSE_DPI and the like), never this
    # computer's own devices.
    monkeypatch.setattr(capture_linux, "_udev_props",
                        lambda p: FakeEvdev.props.get(p, {}), raising=False)
    c = capture_linux.LinuxCapture()
    c._sel = FakeSelector()
    # A grab or let-go a test makes without saying when comes before every
    # frame it sends (stamped from T0); the tests that say when set it.
    c._event_clock = lambda: 0.0
    return c


def plug(path, spec, inode):
    FakeEvdev.nodes[path], FakeEvdev.inodes[path] = spec, inode


def unplug(path):
    del FakeEvdev.nodes[path]
    FakeEvdev.inodes.pop(path, None)


def test_a_keyboard_that_appears_later_is_read_from_the_next_look(cap):
    """Reported: typing on the AIO did nothing on the laptop. Its keyboard had
    appeared after the service started, and devices were opened only once."""
    plug("/dev/input/event3", MSE, 3)
    cap._open_devices()
    assert [d.name for d in cap._devs] == ["USB Mouse"]
    plug("/dev/input/event7", KBD, 7)            # the wireless keyboard wakes
    cap._open_devices()
    assert sorted(d.name for d in cap._devs) == ["USB Mouse", "Wireless Keyboard"]
    assert len(cap._sel.fds) == 2


def test_one_arriving_while_input_goes_elsewhere_is_taken_at_once(cap):
    """Grabbed now, not at the next change of control - or its first keys
    would type here while the pointer is on the other computer."""
    plug("/dev/input/event3", MSE, 3)
    cap._open_devices()
    cap.set_suppress(True, True)
    plug("/dev/input/event7", KBD, 7)
    cap._open_devices()
    assert all(d.grabbed for d in cap._devs)


def test_mice_left_with_the_desktop_while_the_keyboard_stays_taken(cap):
    """Files dragged from here over the edge: the mouse is left with the
    desktop until the button is let go, so the desktop sees the release and
    the drop lands on the pad. The keyboard still types over there."""
    plug("/dev/input/event3", MSE, 3)
    plug("/dev/input/event7", KBD, 7)
    cap._open_devices()
    by = {d.name: d for d in cap._devs}
    cap.set_suppress(True, True)
    assert by["USB Mouse"].grabbed and by["Wireless Keyboard"].grabbed
    cap.open_mice(True)
    assert not by["USB Mouse"].grabbed, "the mouse with the desktop"
    assert by["Wireless Keyboard"].grabbed, "the keyboard still taken"
    plug("/dev/input/event9", ("Second Mouse", {1: [BTN_LEFT], 2: [REL_X]}), 9)
    cap._open_devices()
    assert not {d.name: d for d in cap._devs}["Second Mouse"].grabbed, "one arriving, too"
    cap.open_mice(False)
    assert all(d.grabbed for d in cap._devs), "all taken again"
    cap.set_suppress(False, False)
    assert not any(d.grabbed for d in cap._devs)


def test_mice_left_open_are_not_taken_by_the_next_grab_and_given_back_after(cap):
    plug("/dev/input/event3", MSE, 3)
    plug("/dev/input/event7", KBD, 7)
    cap._open_devices()
    by = {d.name: d for d in cap._devs}
    cap.open_mice(True)                          # before input goes elsewhere
    cap.set_suppress(True, True)
    assert not by["USB Mouse"].grabbed and by["Wireless Keyboard"].grabbed
    cap.set_suppress(False, False)
    cap.open_mice(False)
    assert not any(d.grabbed for d in cap._devs), "nothing taken while input stays here"


def test_a_keyboards_lamps_are_known_from_when_it_is_opened(cap):
    """Caps Lock's and Num Lock's, for show_lights - and gone with it."""
    plug("/dev/input/event7", ("Wireless Keyboard", {1: [KEY_A, 29], 0x11: [0, 1, 2]}), 7)
    plug("/dev/input/event3", MSE, 3)
    cap._open_devices()
    assert cap._lamps == {"/dev/input/event7": {0, 1}}
    cap._drop(cap._paths["/dev/input/event7"])
    assert cap._lamps == {}


def test_a_device_that_is_not_ours_is_looked_at_once_not_every_time(cap):
    plug("/dev/input/event0", LID, 100)
    cap._open_devices()
    cap._open_devices()
    cap._open_devices()
    assert FakeDev.opened == ["/dev/input/event0"] and cap._devs == []


def test_a_new_device_at_an_old_path_is_looked_at_again(cap):
    """udev reuses eventN for a new device; the node itself is new."""
    plug("/dev/input/event4", LID, 100)
    cap._open_devices()
    unplug("/dev/input/event4")
    plug("/dev/input/event4", KBD, 101)
    cap._open_devices()
    assert [d.name for d in cap._devs] == ["Wireless Keyboard"]


def test_a_keyboard_unplugged_and_plugged_back_is_read_again(cap):
    plug("/dev/input/event7", KBD, 7)
    cap._open_devices()
    cap._drop(cap._devs[0])                       # read() failed: it went away
    assert cap._devs == [] and cap._sel.fds == [] and cap._paths == {}
    plug("/dev/input/event7", KBD, 8)
    cap._open_devices()
    assert [d.name for d in cap._devs] == ["Wireless Keyboard"]


def test_a_node_it_may_not_read_is_reported_not_skipped_for_good(cap):
    plug("/dev/input/event9", PermissionError, 9)
    cap._open_devices()
    assert cap._perm_denied and cap._devs == []
    plug("/dev/input/event9", KBD, 9)             # access fixed, same node
    cap._open_devices()
    assert [d.name for d in cap._devs] == ["Wireless Keyboard"]


def test_the_reading_loop_itself_looks_again(cap, monkeypatch):
    import threading
    import time
    from link import capture_linux
    monkeypatch.setattr(capture_linux, "RESCAN_S", 0.05)
    cap._sel.select = lambda timeout: time.sleep(0.01) or []
    plug("/dev/input/event3", MSE, 3)
    cap._open_devices()
    t = threading.Thread(target=cap._run, daemon=True)
    t.start()
    try:
        plug("/dev/input/event7", KBD, 7)
        end = time.monotonic() + 2
        while time.monotonic() < end and len(cap._devs) < 2:
            time.sleep(0.01)
        assert sorted(d.name for d in cap._devs) == ["USB Mouse", "Wireless Keyboard"]
    finally:
        cap.stop()
        t.join(1)


# ---- media keys follow the pointer ----
def test_a_keyboards_media_keys_are_read_too():
    """Reported: with the AIO's keyboard, volume up and down acted on the AIO
    even with the pointer on the laptop. Those keys come on a device of their
    own, with no letter keys, which was never read."""
    consumer = [113, 114, 115, 163, 164, 165, 224, 225]
    assert should_capture("SINO WEALTH Gaming KB Consumer Control", consumer, []) is True


def test_never_a_device_that_carries_the_power_button():
    """Grabbed while the pointer is elsewhere, this computer's power and sleep
    keys would go with it."""
    assert should_capture("Gaming KB System Control", [116, 142, 143], []) is False
    assert should_capture("Intel HID events", [113, 114, 115, 116], []) is False



def test_a_keyboards_media_device_listing_power_and_sleep_is_read():
    """Asked for: the volume dial on the AIO's keyboard should act on the
    computer the pointer is on. Cheap keyboards declare the whole consumer
    range on their media device, power and sleep included, with no such keys
    on the keyboard; that device was skipped, so its keys always acted here.
    A keyboard's media device is read now; its power, sleep and wake keys
    stay on this computer (NodeCore.local_key)."""
    consumer = [113, 114, 115, 116, 142, 163, 164, 165]
    assert should_capture("SINO WEALTH Gaming KB Consumer Control", consumer, []) is True
    assert should_capture("SINO WEALTH Gaming KB  Consumer Control", consumer, []) is True


def test_the_power_button_devices_are_still_left_alone():
    """Not a keyboard's media collection: the machine's own buttons."""
    assert should_capture("Power Button", [116], []) is False
    assert should_capture("Sleep Button", [142], []) is False
    assert should_capture("Gaming KB System Control", [116, 142, 143, 113, 114, 115], []) is False
    assert should_capture("Intel HID events", [113, 114, 115, 116], []) is False


# --------------------------------------------- a key belongs where it was pressed
class Keys:
    def __init__(self):
        self.keys = []

    def on_key(self, code, value):
        self.keys.append((code, value))

    def on_failsafe(self):
        self.keys.append("failsafe")

    def on_button(self, name, down):
        pass


def press(cap, dev, code, value):
    import types
    cap._handle(types.SimpleNamespace(type=1, code=code, value=value),
                FakeEvdev.ecodes, dev)


CTRL = 29


def two_devices(cap):
    plug("/dev/input/event3", MSE, 3)
    plug("/dev/input/event7", KBD, 7)
    cap._open_devices()
    cap.sink = Keys()
    return {d.name: d for d in cap._devs}


def test_a_key_held_here_keeps_its_keyboard_here_until_let_go(cap):
    """Reported (2026-11-21): Ctrl sometimes stayed pressed - scrolling
    zoomed - until it was pressed again. Its keyboard was taken while Ctrl
    was held, and the desktop never saw it come up. A whole device is taken
    or none of it, so the keyboard now goes over once the keys held here are
    let go; the mouse goes at once."""
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], CTRL, 1)          # typing here
    cap.set_suppress(True, True)                          # the pointer left
    assert by["USB Mouse"].grabbed, "the pointer goes over at once"
    assert not by["Wireless Keyboard"].grabbed, "the keyboard waits for Ctrl"
    press(cap, by["Wireless Keyboard"], KEY_A, 1)         # typed meanwhile:
    press(cap, by["Wireless Keyboard"], KEY_A, 0)         # the desktop's
    press(cap, by["Wireless Keyboard"], CTRL, 0)          # let go - seen here
    assert by["Wireless Keyboard"].grabbed, "then the keyboard goes over"
    assert (KEY_A, 1) not in cap.sink.keys, "what was typed meanwhile stayed here"
    press(cap, by["Wireless Keyboard"], KEY_A, 1)
    assert cap.sink.keys[-1] == (KEY_A, 1), "and what is typed now goes over"


def test_with_nothing_held_the_keyboard_goes_over_at_once(cap):
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], CTRL, 1)
    press(cap, by["Wireless Keyboard"], CTRL, 0)
    cap.set_suppress(True, True)
    assert by["Wireless Keyboard"].grabbed and by["USB Mouse"].grabbed


def test_a_key_held_on_one_keyboard_keeps_only_that_one(cap):
    by = two_devices(cap)
    plug("/dev/input/event8", ("Second Keyboard", {1: [KEY_A, 29]}), 8)
    cap._open_devices()
    second = {d.name: d for d in cap._devs}["Second Keyboard"]
    press(cap, by["Wireless Keyboard"], CTRL, 1)
    cap.set_suppress(True, True)
    assert second.grabbed and not by["Wireless Keyboard"].grabbed
    cap._drop(by["Wireless Keyboard"])                    # unplugged, still held
    assert not cap._here, "an unplugged keyboard holds nothing back"


def test_a_release_that_never_came_does_not_keep_the_keyboard(cap):
    """The desktop's own look at what is held settles it: a release lost
    (the kernel's queue overflowing, say) would otherwise keep the keyboard
    here for good while the pointer is away."""
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], CTRL, 1)
    cap.set_suppress(True, True)
    assert not by["Wireless Keyboard"].grabbed
    by["Wireless Keyboard"].active_keys = lambda: []      # nothing held, says the kernel
    cap._prune_here()
    assert by["Wireless Keyboard"].grabbed


# ------------------------------------------ driven by another computer's mouse
def test_driven_by_another_computers_mouse_its_own_keyboard_still_types_here(cap):
    """Reported (2026-12-23): with the laptop's mouse on the AIO, the AIO's
    own keyboard typed nothing; with the AIO's mouse, or the laptop's
    keyboard, all was well. Driven from another computer, this one's mouse
    is taken - its moves only ask for control back - and Linux takes whole
    devices, so the keyboard used to go with it: its keys came to Nishro
    Link, which plays nothing here for the computer the pointer is on. So
    it had been since 0.9. A keyboard is taken only while its keys go to
    another computer."""
    by = two_devices(cap)
    cap.set_suppress(True, False)        # another computer drives; the pointer is here
    assert by["USB Mouse"].grabbed, "its moves only ask for control back"
    assert not by["Wireless Keyboard"].grabbed, "it types here, as it is"
    press(cap, by["Wireless Keyboard"], KEY_A, 1)
    press(cap, by["Wireless Keyboard"], KEY_A, 0)
    assert cap.sink.keys == [(KEY_A, 1), (KEY_A, 0)], \
        "still seen: Esc on a drag, both Ctrls"


def test_the_keyboard_goes_over_once_the_pointer_leaves_still_driven(cap):
    """The mouse stays taken throughout, so the keyboard must not wait for a
    change in the mouse's state to follow the pointer."""
    by = two_devices(cap)
    cap.set_suppress(True, False)
    cap.set_suppress(True, True)         # the pointer goes to the other computer
    assert by["Wireless Keyboard"].grabbed and by["USB Mouse"].grabbed
    cap.set_suppress(True, False)        # and comes back, still driven from there
    assert by["USB Mouse"].grabbed and not by["Wireless Keyboard"].grabbed
    cap.set_suppress(False, False)       # this computer's own mouse again
    assert not any(d.grabbed for d in cap._devs)


def test_a_device_that_types_and_points_is_taken_as_a_keyboard(cap):
    """A keyboard with a touchpad, on one device: taken with the mouse, its
    keys were lost while another computer drove this one. Left with the
    desktop instead, a touch on its pad still asks for control back."""
    plug("/dev/input/event5", ("Keyboard with Touchpad",
                               {1: [KEY_A, 29, BTN_LEFT], 2: [REL_X]}), 5)
    cap._open_devices()
    combo = cap._devs[0]
    cap.set_suppress(True, False)
    assert not combo.grabbed
    cap.set_suppress(True, True)
    assert combo.grabbed


def test_a_keyboards_media_keys_go_with_the_keyboard_not_the_mouse(cap):
    """The volume dial on the AIO's keyboard is a device of its own, with
    no letters and no pointer: it acts where the keys go."""
    plug("/dev/input/event6", ("SINO WEALTH Gaming KB Consumer Control",
                               {1: [113, 114, 115]}), 6)
    cap._open_devices()
    media = cap._devs[0]
    cap.set_suppress(True, False)
    assert not media.grabbed
    cap.set_suppress(True, True)
    assert media.grabbed


def test_the_computer_driven_from_another_types_with_its_own_keyboard():
    """The whole of it, as the AIO saw it: the laptop holds control, the
    pointer is on the AIO. What NodeCore asks of the capture lets the AIO's
    keyboard type there, and NodeCore plays nothing of it anywhere - the
    desktop has it already."""
    from link.desk import simple
    from link.node import NodeCore
    core = NodeCore("aio", simple("aio", (1920, 1080), "laptop", (1366, 768), "right"), {})
    core.on_message({"t": "baton", "epoch": 5, "holder": "laptop", "screen": "aio",
                     "x": 900, "y": 500})
    assert core.suppress_mouse() and not core.suppress_keyboard()
    a = core.local_key(KEY_A, 1)
    assert a.send == [] and a.inject == [], "typed by the desktop itself"


def test_a_keyboard_at_a_mouses_old_place_is_a_keyboard(cap):
    """udev gives a new device the path an old one had: what the old one
    was must not stay with the path."""
    plug("/dev/input/event3", MSE, 3)
    cap._open_devices()
    cap._drop(cap._devs[0])                       # the mouse unplugged
    unplug("/dev/input/event3")
    plug("/dev/input/event3", KBD, 4)             # a keyboard, at its path
    cap._open_devices()
    cap.set_suppress(True, False)
    assert not cap._devs[0].grabbed, "taken as the mouse it replaced"


def test_stopping_gives_every_device_back(cap, monkeypatch):
    """Whatever stops the reading, nothing stays taken: a keyboard or mouse
    left grabbed by a program that is no longer reading it is dead to the
    person at it (P2)."""
    import threading
    import time
    cap._sel.select = lambda timeout: time.sleep(0.01) or []
    by = two_devices(cap)
    cap.set_suppress(True, True)
    assert all(d.grabbed for d in by.values())
    t = threading.Thread(target=cap._run, daemon=True)
    t.start()
    cap.stop()
    t.join(2)
    assert not t.is_alive()
    assert not any(d.grabbed for d in by.values()), "left taken"



# ---------------------------------------------------- the number pad (2026-12-23)
KP7, KP5, KPPLUS, KEY_HOME = 71, 76, 78, 102


@pytest.mark.parametrize("numlock, meant", [(True, KP7), (False, KEY_HOME),
                                            (None, KP7)])
def test_a_number_pad_key_is_sent_as_this_keyboards_num_lock_means_it(
        cap, monkeypatch, numlock, meant):
    """The keyboard it is typed on decides (the maintainer's choice): the
    other computer's own Num Lock does not. Not known: a number pad is used
    for numbers."""
    from link import keymap
    monkeypatch.setattr(keymap, "numlock_now", lambda: numlock)
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], KP7, 1)
    press(cap, by["Wireless Keyboard"], KP7, 0)
    press(cap, by["Wireless Keyboard"], KPPLUS, 1)
    assert cap.sink.keys == [(meant, 1), (meant, 0), (KPPLUS, 1)]


def test_a_number_pad_5_with_num_lock_off_is_nothing_to_send(cap, monkeypatch):
    from link import keymap
    monkeypatch.setattr(keymap, "numlock_now", lambda: False)
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], KP5, 1)
    press(cap, by["Wireless Keyboard"], KP5, 0)
    assert cap.sink.keys == []


def test_a_number_pad_key_is_let_go_as_it_was_meant(cap, monkeypatch):
    """Num Lock changing while a number-pad key is held must not change what
    its release says, or the key that went down stays down over there."""
    from link import keymap
    state = {"on": False}
    monkeypatch.setattr(keymap, "numlock_now", lambda: state["on"])
    by = two_devices(cap)
    press(cap, by["Wireless Keyboard"], KP7, 1)
    state["on"] = True
    press(cap, by["Wireless Keyboard"], KP7, 2)
    press(cap, by["Wireless Keyboard"], KP7, 0)
    assert cap.sink.keys == [(KEY_HOME, 1), (KEY_HOME, 2), (KEY_HOME, 0)]



# ---------------------------------------- a mouse's side buttons (2026-12-23)
@pytest.mark.parametrize("code, name", [(275, "back"), (276, "forward"),
                                        (277, "forward"), (278, "back")])
def test_a_mouses_side_buttons_are_read(cap, code, name):
    """BTN_SIDE and BTN_EXTRA on most mice, BTN_BACK and BTN_FORWARD on some:
    back and forward either way. They used to be read and dropped."""
    import types
    got = []
    cap.sink = types.SimpleNamespace(on_button=lambda n, d: got.append((n, d)))
    for value in (1, 2, 0):                    # pressed, a repeat, let go
        cap._handle(types.SimpleNamespace(type=1, code=code, value=value),
                    FakeEvdev.ecodes, None)
    assert got == [(name, True), (name, False)]



# ------------------------------- the pointer, as the desktop moves it (2026-12-24)
T0 = 10 ** 12                      # microseconds: a clock that has been running a while


class Moves:
    def __init__(self):
        self.at, self.motions = [], []

    def on_pointer(self, x, y, dx, dy):
        self.at.append((x, y, dx, dy))

    def on_motion(self, dx, dy):
        self.motions.append((dx, dy))


def frame(cap, dev, dx=0, dy=0, t_us=T0):
    """One frame of a mouse's counts, as the kernel sends it: REL_X, REL_Y,
    then the SYN_REPORT that ends it - each stamped with its time."""
    import types

    def ev(type_, code, value):
        return types.SimpleNamespace(type=type_, code=code, value=value,
                                     sec=t_us // 10 ** 6, usec=t_us % 10 ** 6)
    if dx:
        cap._handle(ev(2, 0, dx), FakeEvdev.ecodes, dev)
    if dy:
        cap._handle(ev(2, 1, dy), FakeEvdev.ecodes, dev)
    cap._handle(ev(0, 0, 0), FakeEvdev.ecodes, dev)


def a_mouse(cap, props=None):
    plug("/dev/input/event3", MSE, 3)
    FakeEvdev.props["/dev/input/event3"] = props or {}
    cap._open_devices()
    cap.sink = Moves()
    cap.note_injected(500, 500)                  # a known place to start from
    return cap._devs[0]


def test_a_quick_flick_takes_the_pointer_as_far_as_the_desktop_does(cap):
    """Reported (2026-12-24, the AIO): the "Copied" sign showed far from
    the pointer. The desktop moves the pointer by libinput's acceleration -
    twice the counts on a quick move, at GNOME's default settings - and the
    position here was the counts added up: 200 pixels for this flick, where
    the pointer went 380.

    Twenty counts of 10, a millisecond apart. The first comes after a pause
    (libinput takes it over a second): 0.35 of it, 3.5 pixels. The second,
    by Simpson's rule between its speed and the pause: 1.733, 17.33 pixels.
    The rest at the ceiling, 2.0: 18 x 20. In all 380.83."""
    mouse = a_mouse(cap)
    for i in range(20):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    x, y, _, _ = cap.sink.at[-1]
    assert (x, y) == (500 + 380, 500), "the counts alone would say 700"


def test_a_slow_crawl_takes_it_less_far_than_the_counts(cap):
    """Below 0.07 counts a millisecond libinput slows the pointer, down to
    0.3 of the hand. One count every 20 ms: 0.8 of each, after the first
    two (0.30 and 0.55) - 23.25 pixels for 30 counts."""
    mouse = a_mouse(cap)
    for i in range(30):
        frame(cap, mouse, dx=1, t_us=T0 + 20000 * i)
    assert cap.sink.at[-1][:2] == (500 + 23, 500)


def test_a_frame_is_one_move_with_both_of_its_counts(cap):
    """libinput adds a frame's counts up and moves the pointer once, at its
    SYN_REPORT; the next computer is reached by the counts themselves."""
    mouse = a_mouse(cap)
    frame(cap, mouse, dx=3, dy=-4)
    assert len(cap.sink.at) == 1
    assert cap.sink.at[0][2:] == (3, -4)


def test_the_pointer_stops_at_the_edge_as_the_desktop_stops_it(cap):
    """Anywhere on the screen, to a fraction of a pixel; past its edge, on
    the last pixel - and the counts the edge ate carry on to the next
    computer."""
    mouse = a_mouse(cap)
    cap.note_injected(1915, 0)
    for i in range(5):
        frame(cap, mouse, dx=10, dy=-10, t_us=T0 + 1000 * i)
    assert cap.sink.at[-1] == (1919, 0, 10, -10)


def test_gnomes_settings_decide_how_far(cap):
    """Flat moves the pointer by the counts times (1 + speed); a faster
    speed raises the adaptive ceiling."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    for i in range(10):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    assert cap.sink.at[-1][0] == 500 + 100
    cap._mouse_settings = ("flat", 0.5)
    frame(cap, mouse, dx=10, t_us=T0 + 20000)
    assert cap.sink.at[-1][0] == 500 + 100 + 15
    cap._mouse_settings = ("adaptive", 1.0)           # a ceiling of 3.5
    cap.note_injected(500, 500)
    for i in range(20):
        frame(cap, mouse, dx=10, t_us=T0 + 10 ** 7 + 1000 * i)
    assert cap.sink.at[-1][0] > 500 + 600


def test_a_mouse_of_known_dpi_is_measured_in_it(cap):
    """udev's MOUSE_DPI (from its hwdb): libinput counts a 1600-dpi mouse's
    counts as 1000/1600 of a pixel each before accelerating them."""
    mouse = a_mouse(cap, {"ID_INPUT_MOUSE": "1", "MOUSE_DPI": "800@125 *1600@125"})
    cap._mouse_settings = ("adaptive", 0.0)
    for i in range(20):
        frame(cap, mouse, dx=16, t_us=T0 + 1000 * i)
    # 10 units a frame - the flick above, exactly.
    assert cap.sink.at[-1][0] == 500 + 380


def test_a_trackpoint_keeps_its_counts(cap):
    """libinput gives a trackpoint a curve of its own, not ported: its
    counts are used as they are, as before."""
    mouse = a_mouse(cap, {"ID_INPUT_POINTINGSTICK": "1"})
    for i in range(20):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    assert cap.sink.at[-1][0] == 500 + 200


def test_a_taken_mouse_is_not_seen_by_the_desktop_so_teaches_it_nothing(cap):
    """While another computer is driven the mouse is grabbed and libinput
    sees none of it: to libinput, its next move here comes after a pause,
    so it must to the position kept here too. That move: the pause's speed
    (0.4) and the quick one libinput saw last (2.0), by Simpson's rule -
    1.733 of its 10 counts. Seen a millisecond after the frame before, as
    the frames over there were, it would have been 2.0."""
    mouse = a_mouse(cap)
    for i in range(5):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    here = cap._fx
    cap.set_suppress(True, True)
    for i in range(5, 2000):                             # two seconds over there
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    assert cap._fx == here and len(cap.sink.motions) == 1995
    cap.set_suppress(False, False)
    frame(cap, mouse, dx=10, t_us=T0 + 1000 * 2000)
    assert cap._fx - here == pytest.approx(17.333, abs=0.001)


def test_a_mouse_left_with_the_desktop_moves_nothing_here_but_is_measured(cap):
    """Files dragged over the edge: the mouse is left with the desktop
    (open_mice), which moves the pointer, and NodeCore puts it back on the
    drop pad. Its counts go over there; libinput saw every frame, so the
    acceleration must have seen them too - the next frame here, a
    millisecond on, is at the ceiling."""
    mouse = a_mouse(cap)
    cap.open_mice(True)
    cap.set_suppress(True, True)
    assert not mouse.grabbed
    for i in range(5):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    assert cap.sink.at == [] and cap.sink.motions == [(10, 0)] * 5
    cap.set_suppress(False, False)
    cap.open_mice(False)
    here = cap._fx
    frame(cap, mouse, dx=10, t_us=T0 + 5000)
    assert cap._fx - here == pytest.approx(20.0)


def test_a_mouse_plugged_in_where_another_was_is_measured_afresh(cap):
    """udev gives a new mouse the old one's path; its dpi is its own."""
    mouse = a_mouse(cap, {"MOUSE_DPI": "*1600@125"})
    frame(cap, mouse, dx=16)
    cap._drop(mouse)
    unplug("/dev/input/event3")
    plug("/dev/input/event3", MSE, 4)
    FakeEvdev.props["/dev/input/event3"] = {}
    cap._open_devices()
    cap.note_injected(500, 500)
    for i in range(20):
        frame(cap, cap._devs[0], dx=10, t_us=T0 + 10 ** 7 + 1000 * i)
    assert cap.sink.at[-1][0] == 500 + 380        # the flick, at 1000 dpi


class ComesHome(Moves):
    """The counts of a mouse driving another computer, until one of them
    brings the pointer home - and then what Node does there, at once and
    on the reading thread (Node._act): the pointer put where it came in,
    and the mouse let go."""

    def __init__(self, cap, at, let_go_us):
        super().__init__()
        self.cap, self.at_home, self.let_go_us = cap, at, let_go_us

    def on_motion(self, dx, dy):
        super().on_motion(dx, dy)
        if self.at_home is not None:
            x, y = self.at_home
            self.at_home = None
            self.cap.note_injected(x, y)
            self.cap._event_clock = lambda: self.let_go_us / 10 ** 6
            self.cap.set_suppress(False, False)


def test_the_count_that_brings_the_pointer_home_does_not_move_it_again(cap):
    """Measured on the AIO (2026-12-26): every sign 103 px right of the
    pointer, five times in a row, the height right to the pixel. The count
    that brings the pointer home is read while the mouse is taken; its frame
    puts the pointer where it came in and lets the mouse go - and then the
    frame's end, seen with the mouse let go, moved the position on by the
    whole frame, which the desktop never saw."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap._event_clock = lambda: T0 / 10 ** 6
    cap.set_suppress(True, True)                       # gone to another computer
    cap.sink = ComesHome(cap, at=(0, 400), let_go_us=T0 + 30500)
    frame(cap, mouse, dx=40, t_us=T0 + 30000)          # back over the edge
    assert cap.sink.motions == [(40, 0)] and not mouse.grabbed
    assert (cap._fx, cap._fy) == (0, 400), "where it was put, not 40 past it"
    frame(cap, mouse, dx=1, t_us=T0 + 31000)           # the desktop's own from here
    assert cap.sink.at[-1][:2] == (1, 400)


def test_counts_made_before_the_mouse_was_let_go_move_nothing(cap):
    """The frames queued behind it, made while the mouse was taken - so
    only for this program - but read after it was let go."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap._event_clock = lambda: T0 / 10 ** 6
    cap.set_suppress(True, True)
    cap.note_injected(0, 400)
    cap._event_clock = lambda: (T0 + 30000) / 10 ** 6
    cap.set_suppress(False, False)                     # let go at T0 + 30 ms
    for i in range(10):                                # made 10 ms to 1 ms before
        frame(cap, mouse, dx=20, t_us=T0 + 20000 + 1000 * i)
    assert (cap._fx, cap._fy) == (0, 400) and cap.sink.at == []
    frame(cap, mouse, dx=1, t_us=T0 + 30001)
    assert cap.sink.at[-1][:2] == (1, 400)


def test_counts_made_while_the_mouse_is_being_let_go_are_the_desktops(cap):
    """Letting go takes the kernel a while: EVIOCGRAB's release hands the
    device back first, then waits out two RCU grace periods - milliseconds
    each - before it returns. Measured on the AIO (2026-12-26): after each
    return the pointer counted further right than it was, by 24 px once and
    125 px another time - the frames made during the wait were taken for
    this program's, when the desktop had moved the pointer by them."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap._event_clock = lambda: T0 / 10 ** 6
    cap.set_suppress(True, True)
    cap.note_injected(1900, 400)
    handed_back = mouse.ungrab

    def slow_let_go():
        handed_back()
        cap._event_clock = lambda: (T0 + 50000) / 10 ** 6
    mouse.ungrab = slow_let_go
    cap._event_clock = lambda: (T0 + 30000) / 10 ** 6
    cap.set_suppress(False, False)                     # from T0 + 30 ms to 50
    frame(cap, mouse, dx=-20, t_us=T0 + 25000)         # before: this program's
    frame(cap, mouse, dx=-20, t_us=T0 + 35000)         # during: the desktop's
    frame(cap, mouse, dx=-20, t_us=T0 + 45000)
    assert (cap._fx, cap._fy) == (1860, 400)


def test_devices_are_let_go_at_once_none_waits_for_another(cap):
    """Each let-go waits out the kernel's grace periods after handing its
    device back. One after another, the AIO's mouse came back to the
    desktop last of five, 52 and 55 ms after the pointer was put
    (2026-12-26): the pointer stood still that long, and a key pressed
    meanwhile was lost. Each let-go here waits until all have begun: one
    after another, none would finish."""
    import threading
    plug("/dev/input/event1", KBD, 11)
    plug("/dev/input/event3", MSE, 13)
    plug("/dev/input/event4", KBD, 14)
    cap._open_devices()
    cap.set_suppress(True, True)
    devs = list(cap._paths.values())
    assert len(devs) == 3 and all(d.grabbed for d in devs)
    together = threading.Barrier(len(devs), timeout=1.0)
    back = []

    def all_at_once(d):
        together.wait()
        d.grabbed = False
        back.append(d.path)
    for d in devs:
        d.ungrab = lambda d=d: all_at_once(d)
    cap.set_suppress(False, False)
    assert sorted(back) == sorted(cap._paths) and not cap._taken


def test_a_let_go_that_never_returns_holds_the_reading_thread_a_moment_only(
        cap, monkeypatch):
    """Nothing may hold the thread that reads the mice and keyboards (P1):
    a let-go stuck in the kernel is waited for a moment, and the device
    counts as given back - as one that failed always has."""
    import threading
    import time
    from link import capture_linux
    monkeypatch.setattr(capture_linux, "LET_GO_WAIT_S", 0.05, raising=False)
    mouse = a_mouse(cap)
    cap.set_suppress(True, True)
    stuck = threading.Event()
    mouse.ungrab = lambda: stuck.wait(2)
    began = time.monotonic()
    cap.set_suppress(False, False)
    took = time.monotonic() - began
    stuck.set()
    assert took < 1.0 and not cap._taken


def test_a_device_is_given_back_by_the_standard_librarys_call(monkeypatch):
    """python-evdev's own let-go keeps Python's lock while the kernel waits,
    so the threads would still go one after another: the call is made
    through fcntl, which lets go of it - EVIOCGRAB with 0, as python-evdev
    makes it. Where that fails, python-evdev's."""
    import sys
    import types
    from link import capture_linux
    calls = []
    fake = types.SimpleNamespace(ioctl=lambda *a: calls.append(a))
    monkeypatch.setitem(sys.modules, "fcntl", fake)

    class Dev:
        fd, ungrabbed = 7, False

        def ungrab(self):
            self.ungrabbed = True
    d = Dev()
    capture_linux._hand_back(d)
    assert calls == [(7, 0x40044590, 0)] and not d.ungrabbed

    def refused(*a):
        raise OSError(22, "Invalid argument")
    fake.ioctl = refused
    capture_linux._hand_back(d)
    assert d.ungrabbed


def test_after_a_bounce_a_count_goes_by_the_moment_it_was_made(cap):
    """Over the edge and back within a second, twice: let go, taken, let
    go again. A frame made while it was the desktop's the first time, and
    read only after the last change, is still the desktop's - not judged
    by the last change alone (seen in the AIO's review of the fix)."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    for when, taken in ((T0, True), (T0 + 10000, False),
                        (T0 + 20000, True), (T0 + 30000, False)):
        cap._event_clock = lambda when=when: when / 10 ** 6
        cap.set_suppress(taken, taken)
    frame(cap, mouse, dx=5, t_us=T0 + 15000)            # the desktop's then
    assert (cap._fx, cap._fy) == (505, 500)
    frame(cap, mouse, dx=5, t_us=T0 + 25000)            # this program's then
    frame(cap, mouse, dx=5, t_us=T0 + 5000)             # and before the first
    assert (cap._fx, cap._fy) == (505, 500)
    frame(cap, mouse, dx=5, t_us=T0 + 31000)            # and now
    assert (cap._fx, cap._fy) == (510, 500)


def test_counts_stamped_on_another_clock_go_by_the_device_as_it_is(cap):
    """The kernel stamps a reader's events on the wall clock unless the
    reader asks for another; should they ever come on another one - days
    away - a frame is the desktop's or not as the device is now, as it was
    before frames were timed: never every frame taken for good."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap._event_clock = lambda: T0 / 10 ** 6 + 5 * 86400
    cap.set_suppress(True, True)
    cap.set_suppress(False, False)
    frame(cap, mouse, dx=3, t_us=T0)
    assert cap.sink.at[-1][:2] == (503, 500)


def test_counts_the_desktop_saw_before_the_mouse_was_taken_teach_its_acceleration(cap):
    """And the other way: frames made before the mouse was taken went to
    the desktop - libinput's acceleration saw them, so it must here too.
    The frame after, here again, is at the ceiling (2.0), not the 1.733 of
    a mouse that rested two seconds (test_a_taken_mouse_...)."""
    mouse = a_mouse(cap)
    for i in range(5):
        frame(cap, mouse, dx=10, t_us=T0 + 1000 * i)
    later = T0 + 2 * 10 ** 6                           # two seconds on
    cap._event_clock = lambda: (later + 10000) / 10 ** 6
    cap.set_suppress(True, True)                       # taken 10 ms after these
    for i in range(5):                                 # made before, read after
        frame(cap, mouse, dx=10, t_us=later + 1000 * i)
    cap._event_clock = lambda: (later + 10500) / 10 ** 6
    cap.set_suppress(False, False)
    here = cap._fx
    frame(cap, mouse, dx=10, t_us=later + 11000)
    assert cap._fx - here == pytest.approx(20.0)


def test_the_place_the_pointer_was_put_is_kept_to_the_pixel(cap):
    """Driven from another computer the pointer is put in place exactly
    (an absolute move); its own mouse goes on from there."""
    mouse = a_mouse(cap)
    cap._mouse_settings = ("flat", 0.0)
    cap.note_injected(1200, 300)
    frame(cap, mouse, dx=1, dy=1)
    assert cap.sink.at[-1][:2] == (1201, 301)


# ------------------------------------------------------------ GNOME's mouse settings
MOUSE_GS = ("org.gnome.desktop.peripherals.mouse accel-profile 'flat'\n"
            "org.gnome.desktop.peripherals.mouse speed 0.25\n")
DCONF = "/home/person/.config/dconf/user"


class World:
    """Who is logged in, their dconf file's time, the clock - and every
    gsettings started."""

    def __init__(self):
        import types
        self.types = types
        self.user, self.files, self.now = "person", {DCONF: 1}, 100.0
        self.out, self.code, self.runs = MOUSE_GS, 0, []

    def settings(self):
        from link.capture_linux import MouseSettings
        return MouseSettings(run=self.run, active=self.active, stat=self.stat,
                             home=lambda u: "/home/" + u, clock=lambda: self.now)

    def active(self):
        return {"user": self.user} if self.user else None

    def stat(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.types.SimpleNamespace(st_mtime_ns=self.files[path])

    def run(self, cmd, **kw):
        self.runs.append(cmd)
        return self.types.SimpleNamespace(returncode=self.code, stdout=self.out)


def test_the_settings_are_read_once_and_again_only_when_they_change():
    """gsettings, from the service, is a login session in the journal each
    time: it runs when the person's settings file changes, not at every
    look."""
    w = World()
    s = w.settings()
    assert s.poll() == ("flat", 0.25)
    assert w.runs == [["gsettings", "list-recursively",
                       "org.gnome.desktop.peripherals.mouse"]]
    for _ in range(5):
        assert s.poll() is None
    assert len(w.runs) == 1
    w.files[DCONF] = 2                               # a setting changed
    w.out = MOUSE_GS.replace("0.25", "-0.5")
    assert s.poll() == ("flat", -0.5)
    assert len(w.runs) == 2


def test_with_nobody_logged_in_nothing_is_started():
    w = World()
    w.user = None
    assert w.settings().poll() is None and w.runs == []


def test_someone_who_never_changed_a_setting_is_read_once():
    """No dconf file yet: everything at its default - read, once, in case
    the system's defaults differ."""
    w = World()
    w.files = {}
    s = w.settings()
    assert s.poll() == ("flat", 0.25)
    assert s.poll() is None and len(w.runs) == 1


def test_another_person_logging_in_is_read_afresh():
    w = World()
    s = w.settings()
    s.poll()
    w.user = "someone"
    w.files["/home/someone/.config/dconf/user"] = 1
    assert s.poll() == ("flat", 0.25) and len(w.runs) == 2


def test_settings_that_cannot_be_read_are_tried_again_later_not_at_every_look():
    """Not GNOME, or its session not up yet: libinput's defaults meanwhile."""
    from link import capture_linux
    w = World()
    w.code, w.out = 1, ""
    s = w.settings()
    assert s.poll() is None
    w.now += capture_linux.SETTINGS_RETRY_S - 1
    assert s.poll() is None and len(w.runs) == 1
    w.now += 2
    w.code, w.out = 0, MOUSE_GS
    assert s.poll() == ("flat", 0.25) and len(w.runs) == 2


def test_the_settings_reach_the_reading_thread(cap, monkeypatch):
    """Read on a thread of their own (they may start a program, P1), and
    used from the next frame on."""
    import threading
    import time
    from link import capture_linux
    monkeypatch.setattr(capture_linux, "SETTINGS_S", 0.01)
    w = World()
    cap._settings = w.settings()
    t = threading.Thread(target=cap._watch_settings, daemon=True)
    t.start()
    try:
        end = time.monotonic() + 2
        while time.monotonic() < end and cap._mouse_settings != ("flat", 0.25):
            time.sleep(0.01)
        assert cap._mouse_settings == ("flat", 0.25)
        mouse = a_mouse(cap)
        frame(cap, mouse, dx=8)
        assert cap.sink.at[-1][0] == 500 + 10        # flat, 1.25 of the counts
    finally:
        cap.stop()
        t.join(1)


# ------------------------------------------------- game mode's shortcut
class KeysAndHotkeys(Keys):
    def __init__(self):
        super().__init__()
        self.hot = []

    def on_hotkey(self, name):
        self.hot.append(name)


@pytest.mark.parametrize("ctrl", [29, 97])
def test_ctrl_left_alt_g_switches_game_mode_and_never_goes_across(cap, ctrl):
    """Game mode's shortcut (game.py), on the AIO's keyboard: switched, and
    the G - its repeats and its release too - never sent to the computer
    the keys go to."""
    dev = two_devices(cap)["Wireless Keyboard"]
    cap.sink = KeysAndHotkeys()
    for code, value in ((ctrl, 1), (56, 1), (34, 1), (34, 2), (34, 0), (56, 0), (ctrl, 0)):
        press(cap, dev, code, value)
    assert cap.sink.hot == ["game"]
    assert not [k for k in cap.sink.keys if k[0] == 34]


def test_altgr_g_or_ctrl_g_is_a_g(cap):
    """The right Alt is AltGr on many layouts; Ctrl+G is a program's own."""
    dev = two_devices(cap)["Wireless Keyboard"]
    cap.sink = KeysAndHotkeys()
    for code, value in ((29, 1), (100, 1), (34, 1), (34, 0), (100, 0),
                        (34, 1), (34, 0), (29, 0)):
        press(cap, dev, code, value)
    assert cap.sink.hot == []
    assert [k for k in cap.sink.keys if k[0] == 34] == [(34, 1), (34, 0), (34, 1), (34, 0)]
