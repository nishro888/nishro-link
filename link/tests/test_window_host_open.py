"""The helper opens the window BEFORE it tells the service it is ready.

On GNOME, opening the window is where the person answers GNOME's dialog. A
"no" given there must come back as the reason - to the service, which
passes it to both computers' trays, as any refusal is. Once the service is
passing frames along, all anyone could learn is that the window "came home".

And a window lent and then never heard of again comes home (R6) - with
nothing closed, the other computer asleep or a part of Nishro Link hung.

Every system: the windows module is a stand-in, and so is the service - a
loopback socket that reads what the helper says.
"""
import socket
import threading

from link import window_host, winmove


class Refusing:
    """A windows module whose window the person declines to share."""
    PICK = "pick"

    @staticmethod
    def ref(which):
        return str(which)

    @staticmethod
    def why_not(which, own_pid=None):
        return ""

    class Window:
        def __init__(self, which, rescue=None, log=None):
            raise Exception("the window was not shared - GNOME's dialog was "
                            "cancelled")


class Numbered:
    """A windows module that takes handles as numbers, as Windows' does."""
    seen = []

    @staticmethod
    def why_not(which, own_pid=None):
        Numbered.seen.append(which)
        return "no, for the test"


class Lendable:
    """A windows module with a window that can be lent: always the same
    small picture, and a record of being hidden and shown."""
    made = []

    @staticmethod
    def ref(which):
        return str(which)

    @staticmethod
    def why_not(which, own_pid=None):
        return ""

    class Window:
        def __init__(self, which, rescue=None, log=None):
            self.hidden = self.shown = 0
            Lendable.made.append(self)

        def alive(self):
            return True

        def title(self):
            return "Notepad"

        def size(self):
            return (16, 8)

        def capture(self):
            return bytes(16 * 8 * 4)

        def hide(self):
            self.hidden += 1
            return True

        def show(self):
            self.shown += 1


def falls_silent():
    """(port, its thread, what it saw, its release): the service and the
    other computer in one. It lets the helper in, opens the frame,
    acknowledges the first picture, and then says nothing - its connection
    left open - until released."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    saw, release = [], threading.Event()

    def heard(ch):
        while True:
            header, _ = winmove.unpack(ch.recv())
            if header.get("t") != "host_log":
                saw.append(header.get("t"))
                return header

    def run():
        conn, _ = srv.accept()
        srv.close()
        ch = winmove.plain_channel(conn)
        try:
            heard(ch)                                   # the token
            ch.send(winmove.pack({"t": "host_ok"}))
            if heard(ch).get("t") == "host_ready" and heard(ch).get("t") == "meta":
                ch.send(winmove.pack({"t": "ready"}))
                pic = heard(ch)
                ch.send(winmove.pack({"t": "ack", "n": pic.get("n")}))
            release.wait(15)
        except winmove.ChannelError:
            pass
        finally:
            ch.close()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return srv.getsockname()[1], t, saw, release


def service_stand_in():
    """(port, what the helper said, the thread): accepts the helper once,
    lets it in, and keeps every frame up to its host_ready."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    said = []

    def run():
        conn, _ = srv.accept()
        srv.close()
        ch = winmove.plain_channel(conn)
        try:
            said.append(winmove.unpack(ch.recv())[0])
            ch.send(winmove.pack({"t": "host_ok"}))
            while True:
                header, _ = winmove.unpack(ch.recv())
                said.append(header)
                if header.get("t") == "host_ready":
                    break
        except winmove.ChannelError:
            pass
        finally:
            ch.close()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return srv.getsockname()[1], said, t


def isolated(monkeypatch, tmp_path, module):
    monkeypatch.setenv("NISHRO_LINK_MOVED_RECORD", str(tmp_path / "moved.json"))
    monkeypatch.setenv("NISHRO_LINK_WINDOW_LOG", str(tmp_path / "host.log"))
    monkeypatch.setattr(window_host, "windows_module", lambda: module)


def test_a_helper_whose_service_has_gone_gives_that_as_its_reason(monkeypatch,
                                                                   tmp_path):
    """Started again with a port nobody listens on any more - by Ubuntu's
    "Relaunch" on the box for an earlier crash. Seen on the AIO (2026-12-27)
    with the paste helper, which dials the same way: the refused
    connection's traceback was one more crash, and one more box saying
    Nishro Link had closed unexpectedly. A reason instead, as for any helper
    that cannot do its job."""
    from ports import free_port                 # nothing listens there
    isolated(monkeypatch, tmp_path, Lendable)
    assert "service" in window_host.send_list(free_port(), "token")
    assert "service" in window_host.one_window(free_port(), "token", "lend", "7",
                                               "aio", log=lambda m: None)


def test_a_no_in_gnomes_dialog_is_the_reason_the_service_is_given(monkeypatch,
                                                                    tmp_path):
    isolated(monkeypatch, tmp_path, Refusing)
    port, said, t = service_stand_in()
    why = window_host.one_window(port, "token", "lend", "pick-1a2b", "laptop",
                                 log=lambda m: None)
    t.join(10)
    ready = [h for h in said if h.get("t") == "host_ready"]
    assert ready and ready[0]["ok"] is False, said
    assert "cancelled" in ready[0]["why"]
    assert "cancelled" in why


def test_a_lent_window_comes_home_when_the_other_end_falls_silent(monkeypatch,
                                                                  tmp_path):
    """R6 when nothing closes: no word, no hang-up, only silence. The
    helper hears nothing for QUIET_S, brings the window home, and its log
    says why."""
    isolated(monkeypatch, tmp_path, Lendable)
    monkeypatch.setattr(winmove, "QUIET_S", 0.5)
    port, t, saw, release = falls_silent()
    Lendable.made.clear()
    ended = []
    helper = threading.Thread(target=lambda: ended.append(window_host.one_window(
        port, "token", "lend", "7", "aio", log=lambda m: None)), daemon=True)
    helper.start()
    try:
        helper.join(10)
        assert ended == [""], "the helper is still waiting on a silent channel"
    finally:
        release.set()
        t.join(5)
    assert saw[:4] == ["host", "host_ready", "meta", "pic"]
    window = Lendable.made[-1]
    assert window.hidden == 1 and window.shown >= 1, "hidden while away, then shown"
    log = (tmp_path / "host.log").read_text(encoding="utf-8")
    assert "nothing came for 0.5 s" in log
    assert "came back from aio (dropped)" in log


def test_a_window_handle_still_reaches_windows_as_a_number(monkeypatch, tmp_path):
    """Windows' module takes a handle as a number: what came as text from
    the service is turned into one, as before."""
    isolated(monkeypatch, tmp_path, Numbered)
    Numbered.seen.clear()
    assert window_host.can_lend_this("4242") == "no, for the test"
    assert Numbered.seen == [4242]


def test_text_that_is_no_handle_is_refused_in_words(monkeypatch, tmp_path):
    isolated(monkeypatch, tmp_path, Numbered)
    assert window_host.can_lend_this("pick-1a2b") == "that is not a window"
