"""The desk agent and the service's stand-ins for capture and injection.

On Windows the service cannot reach any screen; the agent does, on whichever
desktop is showing - including the lock screen and the login screen. These
drive the whole relay in-process, with fake devices.
"""
import threading
import time

import pytest

from link import agent
from link.desktop import Desktop


class FakeCapture:
    def __init__(self):
        self.sink = None
        self.suppress = []
        self.noted = []
        self.stopped = False

    def start(self, sink):
        self.sink = sink

    def stop(self):
        self.stopped = True

    def set_suppress(self, m, k, here=False):
        self.suppress.append((m, k, here))

    def set_raw(self, on):
        self.raw = getattr(self, "raw", []) + [on]

    def note_injected(self, x, y):
        self.noted.append((x, y))


class FakeInjector:
    def __init__(self):
        self.calls = []
        self.caps_lock = None         # what capslock_now says: None, cannot tell

    def capslock_now(self):
        """Read by the agent a few times a second: an answer, not a call
        played, so it is not kept with them."""
        return self.caps_lock

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a: self.calls.append((name, *a))


class Sink:
    def __init__(self):
        self.got = []

    def __getattr__(self, name):
        return lambda *a: self.got.append((name, *a))


def wait(cond, what, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.01)
    pytest.fail(f"timed out waiting for {what}")


@pytest.fixture
def relay():
    hub = agent.AgentHub()
    sink = Sink()
    cap_proxy = agent.AgentCapture(hub)
    inj_proxy = agent.AgentInjector(hub)
    cap_proxy.start(sink)
    cap, inj = FakeCapture(), FakeInjector()
    board = {"text": "from the laptop", "seq": 7}
    showing = {"name": "Default"}
    stop = threading.Event()
    result = {}

    def go():
        result["code"] = agent.run(
            hub.port, hub.token, capture=cap, injector=inj,
            detect=lambda: Desktop(0, 0, 3286, 1080, ((0, 0, 1920, 1080),
                                                     (1920, 148, 1366, 768))),
            desk_name=lambda: "Default", showing=lambda: showing["name"],
            clip_get=lambda images=True: (board["text"] if images
                                          else board.get("without", board["text"])),
            clip_set=lambda v: board.update(text=v) or True,
            clip_seq=lambda: board["seq"], watch_every=0.05, stop=stop)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    wait(lambda: hub.connected.is_set(), "the agent to connect")
    yield {"hub": hub, "sink": sink, "cap": cap, "inj": inj, "cap_proxy": cap_proxy,
           "inj_proxy": inj_proxy, "board": board, "showing": showing,
           "result": result, "thread": t}
    stop.set()
    hub.stop()


def test_input_read_by_the_agent_reaches_the_node(relay):
    relay["cap"].sink.on_key(30, True)
    relay["cap"].sink.on_motion(5, -3)
    wait(lambda: len(relay["sink"].got) == 2, "both events")
    assert relay["sink"].got == [("on_key", 30, True), ("on_motion", 5, -3)]


def test_the_nodes_input_is_played_by_the_agent(relay):
    relay["inj_proxy"].move_abs(100, 200)
    relay["inj_proxy"].key(30, True)
    relay["inj_proxy"].button("left", False)
    wait(lambda: len(relay["inj"].calls) == 3, "three calls")
    assert relay["inj"].calls == [("move_abs", 100, 200), ("key", 30, 1),
                                  ("button", "left", False)]
    assert relay["cap"].noted == [(100, 200)], "the capture hears where it went"


def test_suppression_follows_the_node(relay):
    relay["cap_proxy"].set_suppress(True, True, False)
    wait(lambda: (True, True, False) in relay["cap"].suppress, "suppression")


def test_game_modes_raw_counts_are_asked_of_the_agent_once_a_change(relay):
    """A game holds the pointer the node drives: the agent's capture sends
    the mouse's own counts. Asked as often as suppression, sent at a change."""
    relay["cap_proxy"].set_raw(True)
    relay["cap_proxy"].set_raw(True)
    relay["cap_proxy"].set_raw(False)
    wait(lambda: getattr(relay["cap"], "raw", []) == [True, False], "raw on, then off")
    time.sleep(0.1)
    assert relay["cap"].raw == [True, False]


def test_the_agent_reports_the_screens_it_sees(relay):
    wait(lambda: relay["hub"].desktop() is not None, "the desktop")
    d = relay["hub"].desktop()
    assert (d.w, d.h, len(d.parts)) == (3286, 1080, 2)


def test_the_clipboard_is_read_and_written_in_the_console_session(relay):
    hub = relay["hub"]
    assert hub.clip_seq() == 7
    assert hub.clip_read() == "from the laptop"
    assert hub.clip_write("from the aio") is True
    assert relay["board"]["text"] == "from the aio"


def test_files_hidden_from_the_agent_are_asked_of_the_person(relay):
    """The agent is SYSTEM, and Windows hides a file list copied in Explorer
    from SYSTEM even in the person's own session (TESTLOG 2026-10-24): it
    reads nothing. So the person is asked - once for each change."""
    from link import clip
    hub, board = relay["hub"], relay["board"]
    asked = []
    hub.person_files = lambda: asked.append(1) or [r"C:\Users\a\notes.txt"]
    board["text"] = ""
    assert hub.clip_read() == (clip.FILES, [r"C:\Users\a\notes.txt"])
    assert hub.clip_read() == (clip.FILES, [r"C:\Users\a\notes.txt"])
    assert asked == [1], "the same clipboard is not asked about twice"
    board["seq"] += 1
    hub.clip_read()
    assert asked == [1, 1], "a new copy is"


def test_the_agent_is_told_not_to_read_an_image_and_nobody_is_asked_for_files(relay):
    """With copying images off. There being an image is an answer: taken for
    an empty clipboard, it started a program to ask the person for files at
    every image they copied."""
    from link import clip
    hub, board = relay["hub"], relay["board"]
    hub.person_files = lambda: pytest.fail("asked although there is an image")
    board["text"] = (clip.IMAGE, b"\x89PNG")
    board["without"] = clip.IMAGE_LEFT
    assert hub.clip_read(images=False) == clip.IMAGE_LEFT
    board["without"] = "text as ever"
    assert hub.clip_read(images=False) == "text as ever"


def test_text_is_never_taken_for_files(relay):
    hub = relay["hub"]
    hub.person_files = lambda: pytest.fail("asked although the agent read text")
    assert hub.clip_read() == "from the laptop"


def test_an_agent_that_did_not_answer_is_no_reason_to_ask_the_person():
    """It is moving to another desktop - the lock screen - and the person is
    not asked: every lock and unlock filled the log with failed questions.
    Nor is the clipboard taken for empty: it is looked at again (None)."""
    hub = agent.AgentHub()                         # no agent: nothing answers
    hub.person_files = lambda: pytest.fail("asked although the agent never answered")
    assert hub.clip_read() is None


def test_a_clipboard_another_program_holds_is_looked_at_again_through_the_agent(relay):
    """Reported (2026-11-21): a text copied on the laptop sometimes never
    went over. A browser holds the clipboard a moment after Ctrl+C; the
    agent's read said "busy - look again" (None), the relay turned that
    into "" - an empty clipboard - and the copy was marked as seen."""
    from link.clip import ClipboardSync
    hub, board = relay["hub"], relay["board"]
    board["text"] = None                           # held by another program
    assert hub.clip_read() is None
    sync = ClipboardSync("laptop", read=hub.clip_read, write=hub.clip_write,
                         seq_fn=hub.clip_seq)
    assert sync.poll() == []                       # busy: nothing to say yet
    board["text"] = "copied in the browser"        # let go - same change counter
    sent = sync.poll()
    assert sent and sent[0]["t"] == "clipmeta", "the copy goes over once it can be read"


def test_a_read_that_keeps_failing_is_said_once_not_at_every_look():
    hub = agent.AgentHub()                         # no agent: every read fails
    said = []
    hub.log = said.append
    for _ in range(5):
        assert hub.clip_read() is None
    assert len([m for m in said if "did not answer a read" in m]) == 1, said


def test_when_the_person_cannot_be_asked_there_are_no_files(relay):
    hub, board = relay["hub"], relay["board"]
    hub.person_files = lambda: None
    board["text"] = ""
    assert hub.clip_read() == ""


def test_the_lock_screen_showing_moves_the_agent(relay):
    """The agent says where to, and leaves; the service starts one there."""
    relay["showing"]["name"] = "Winlogon"
    relay["thread"].join(3)
    assert relay["result"]["code"] == 2
    # The hub hears "moving to Winlogon" on its own thread, a moment after
    # the agent has left - not by the time join() returns.
    wait(lambda: relay["hub"]._desk_name == "Winlogon", "the hub to hear where")
    assert relay["cap"].suppress[-1] == (False, False, False), "input left alive"


def test_a_stranger_on_the_port_gets_nothing():
    hub = agent.AgentHub()
    hub.sink = Sink()
    hub.start()
    import socket
    from link import protocol
    s = socket.create_connection(("127.0.0.1", hub.port))
    ch = protocol.LineChannel(s)
    ch.send({"t": "hello", "token": "guess"})
    ch.send({"t": "ev", "k": "key", "a": [30, True]})
    time.sleep(0.3)
    assert hub.sink.got == [] and not hub.connected.is_set()
    ch.close()
    hub.stop()


def test_between_agents_nothing_is_played_and_nothing_fails():
    hub = agent.AgentHub()
    inj = agent.AgentInjector(hub)
    inj.move_abs(1, 2)                           # no agent: dropped quietly
    assert hub.clip_seq() == 0 and hub.clip_read() is None   # look again later
    hub.stop()


def test_the_service_keeps_an_agent_running():
    launched = []

    class Proc:
        def __init__(self):
            self.dead = False

        def alive(self):
            return not self.dead

        def kill(self):
            self.dead = True

    def launch(port, token, desk):
        p = Proc()
        launched.append((desk, p))
        return p
    hub = agent.AgentHub(launch=launch)
    agent.HELLO_TIMEOUT, old = 0.2, agent.HELLO_TIMEOUT
    try:
        hub.start()
        wait(lambda: launched, "a first agent")
        launched[0][1].dead = True               # it died
        hub._desk_name = "Winlogon"
        wait(lambda: len(launched) >= 2, "a second agent")
        assert launched[1][0] == "Winlogon", "started where the screen is"
    finally:
        agent.HELLO_TIMEOUT = old
        hub.stop()


def test_characters_are_sent_to_the_agent_to_type():
    """How Bangla from another computer's keyboard reaches the screen: the
    service has no desktop, so the agent types it (bangla.py)."""
    from link.agent import AgentInjector
    sent = []

    class Hub:
        def send(self, msg):
            sent.append(msg)
    AgentInjector(Hub()).text("আম")
    assert sent == [{"t": "inj", "k": "text", "a": ["আম"]}]


def test_the_sign_by_the_pointer_is_drawn_by_the_agent(relay):
    relay["inj_proxy"].sign("Copied", "copy")
    wait(lambda: relay["inj"].calls, "the sign")
    assert relay["inj"].calls == [("sign", "Copied", "copy")]


def test_a_call_that_fails_in_the_agent_does_not_end_its_reader(relay):
    """Seen in the code, not yet on a desk: anything the injector raised
    ended the reader, and every key after it was lost while the agent stayed
    connected. A sign that cannot be drawn must cost nothing but the sign."""
    def broken(*a):
        raise OSError("cannot draw")
    relay["inj"].sign = broken
    relay["inj_proxy"].sign("Copied", "copy")
    relay["inj_proxy"].key(30, True)
    wait(lambda: relay["inj"].calls, "the key after it")
    assert relay["inj"].calls == [("key", 30, 1)]
