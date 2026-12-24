"""On Linux a helper's token never goes on its command line.

The helpers the service starts where the person is - the paste helper, a
moved window's part, the list of windows - prove themselves to it over
loopback with a token. On Linux a command line is no secret: any account on
the computer can read /proc/<pid>/cmdline for as long as the process runs,
and runuser, which stays as the helper's parent, shows the whole of it too.
Found in the review before 1.2.0: the paste helper's token was there, and
whoever read it could take the helper's place for as long as the service
ran. So on Linux the token goes on the helper's standard input, and "-"
stands in its place. (On Windows only the same account and Administrators
can read a command line, so there it stays as it was.)
"""
import io
import shutil
import subprocess
import sys
import threading

import pytest

from link import paste, session, start, window_host, window_service

LINUX = sys.platform.startswith("linux")
TOKEN = "f00dfeedcafe5eed0123456789abcdef"
REAL_POPEN = subprocess.Popen


class FakeProc:
    """What subprocess.Popen gives back - its standard input kept to be read."""

    def __init__(self, args, **kw):
        self.args, self.kw, self.closed = list(args), kw, False
        self.given = io.BytesIO()
        self.stdin = self if kw.get("stdin") == subprocess.PIPE else None
        self.stdout = None
        self.pid = 4242
        self.returncode = 0

    def write(self, data):
        self.given.write(data)
        return len(data)

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass

    terminate = kill


@pytest.fixture
def popen(monkeypatch):
    """subprocess.Popen stood in for - for this test's own thread. It is the
    whole process's, and another thread starting a program meanwhile, one an
    earlier test left running, got the stand-in too: seen once on the AIO,
    in a run with a display, when the list-of-windows helper below was
    handed such a program and raised in its thread. Another thread's
    program runs as it would without this test."""
    made = []
    mine = threading.current_thread()

    def fake(args, **kw):
        if threading.current_thread() is not mine:
            return REAL_POPEN(args, **kw)
        made.append(FakeProc(args, **kw))
        return made[-1]
    monkeypatch.setattr(subprocess, "Popen", fake)
    return made


@pytest.fixture
def list_helper(popen, monkeypatch):
    """The helper that lists the windows, stood in for by a thread that does
    what the real one does with what it was given - the port from its
    command line, the token from its standard input. Its threads, joined
    before the test ends, so what they raise is the test's."""
    monkeypatch.setattr(window_host, "movable", lambda: [("7", "Letter - Writer")])
    recording = subprocess.Popen                  # popen's
    mine = threading.current_thread()
    started = []

    def helper_too(args, **kw):
        proc = recording(args, **kw)
        if threading.current_thread() is not mine:
            return proc                           # another thread's: no helper

        def run():
            # As start.py and window_host.send_list do, once it has been given
            # the token: the port is on its command line, the token is not.
            for _ in range(200):
                if proc.closed:
                    break
                threading.Event().wait(0.01)
            port = int(args[args.index("--list-windows") + 1])
            window_host.send_list(port, proc.given.getvalue().decode().strip())
        started.append(threading.Thread(target=run, daemon=True))
        started[-1].start()
        return proc
    monkeypatch.setattr(subprocess, "Popen", helper_too)
    yield started
    for t in started:
        t.join(10)


@pytest.fixture
def on_linux(monkeypatch):
    """The Linux way of starting helpers, on any system: its system calls are
    stood in for (Popen above), so only the choice of the way is changed."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(session, "running_as_root", lambda: False)


def nothing_secret_in(proc, token=TOKEN):
    assert all(token not in str(a) for a in proc.args), proc.args
    assert proc.kw.get("stdin") == subprocess.PIPE
    assert proc.given.getvalue() == (token + "\n").encode()
    assert proc.closed, "standard input is closed once the token is given"
    # and the process left as one without it: communicate() before Python
    # 3.14 flushes a closed one, and raises
    assert proc.stdin is None


# ------------------------------------------------------------- the helper's
def test_a_token_given_as_a_dash_is_read_from_standard_input(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(TOKEN + "\n"))
    assert start.helper_token("-") == TOKEN


def test_a_token_on_the_command_line_is_taken_as_it_is(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("not this\n"))
    assert start.helper_token(TOKEN) == TOKEN


def test_with_no_standard_input_the_token_is_empty_and_proves_nothing(monkeypatch):
    monkeypatch.setattr(sys, "stdin", None)
    assert start.helper_token("-") == ""


@pytest.mark.parametrize("argv, stand_in", [
    (["--paste-helper", "1", "-"], ("paste", "helper_main")),
    (["--window-host", "1", "-", "home", "3", "aio"], ("window_host", "one_window")),
    (["--list-windows", "1", "-"], ("window_host", "send_list")),
])
def test_every_helper_reads_a_dashed_token_from_standard_input(monkeypatch, argv,
                                                               stand_in):
    got = []
    module = {"paste": paste, "window_host": window_host}[stand_in[0]]
    monkeypatch.setattr(module, stand_in[1], lambda port, tok, *a, **k: got.append(tok))
    monkeypatch.setattr(window_service, "in_service", lambda yes: None)
    monkeypatch.setattr(sys, "setswitchinterval", lambda s: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO(TOKEN + "\n"))
    monkeypatch.setattr(sys, "argv", ["nishro-link", *argv])
    start.main()
    assert got == [TOKEN]


# ----------------------------------------------------------- the service's
def test_the_paste_helper_is_given_its_token_on_standard_input(on_linux, popen):
    proc = paste.launcher(log=lambda m: None)(51234, TOKEN)
    assert proc is popen[0]
    assert popen[0].args[-3:] == ["--paste-helper", "51234", "-"]
    nothing_secret_in(popen[0])


def test_a_moved_windows_part_is_given_its_token_on_standard_input(on_linux, popen):
    window_service.launch_in_session(51234, TOKEN, "home", "3", "aio", log=lambda m: None)
    assert popen[0].args[-6:] == ["--window-host", "51234", "-", "home", "3", "aio"]
    nothing_secret_in(popen[0])


def test_a_token_given_twice_is_given_once(on_linux, popen):
    """The second time there is no standard input left to give it on: it is
    passed over, not an AttributeError from inside the start of a helper."""
    proc = paste.launcher(log=lambda m: None)(51234, TOKEN)
    window_service.give_secret(proc, "another")
    nothing_secret_in(proc)                 # the first alone, and closed


def test_as_root_the_token_stays_off_runusers_command_line_too(on_linux, popen,
                                                               monkeypatch):
    monkeypatch.setattr(session, "running_as_root", lambda: True)
    monkeypatch.setattr(session, "active", lambda: {"user": "someone",
                                                    "env": {"DISPLAY": ":0"}})
    paste.launcher(log=lambda m: None)(51234, TOKEN)
    assert popen[0].args[:3] == ["runuser", "-u", "someone"]
    nothing_secret_in(popen[0])


def test_the_list_of_windows_is_asked_with_the_token_on_standard_input(on_linux,
                                                                       popen,
                                                                       list_helper):
    """The whole exchange, with the helper stood in for (list_helper)."""
    got = window_service._ask_session_for_windows(log=lambda m: None)
    assert got == [("7", "Letter - Writer")]
    assert popen[0].args[-1] == "-"
    given = popen[0].given.getvalue().decode().strip()
    assert len(given) == 32                 # its own, made for this one asking
    nothing_secret_in(popen[0], given)


def test_another_threads_program_is_not_stood_in_for(popen, list_helper, monkeypatch):
    """Only the test's own: a program another thread starts meanwhile runs
    for real, is not counted as the test's, and no stand-in helper takes
    it for the list of windows."""
    raised = []
    monkeypatch.setattr(threading, "excepthook", lambda a: raised.append(a.exc_value))
    got = []
    other = threading.Thread(
        target=lambda: got.append(subprocess.Popen([sys.executable, "-c", "pass"])))
    other.start()
    other.join(30)
    for t in list_helper:
        t.join(10)
    assert isinstance(got[0], REAL_POPEN) and got[0].wait(timeout=30) == 0
    assert popen == [] and list_helper == [] and raised == []


def test_windows_keeps_the_token_on_the_command_line(monkeypatch, popen):
    """Only the same account and Administrators can read a command line
    there - and the service's way in (winsvc) takes no standard input."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(window_service, "_is_service", lambda: False)
    paste.launcher(log=lambda m: None)(51234, TOKEN)
    assert popen[0].args[-3:] == ["--paste-helper", "51234", TOKEN]


# ----------------------------------------------------------------- for real
@pytest.mark.skipif(not LINUX, reason="/proc is Linux's")
def test_a_real_helper_gets_its_token_and_no_one_can_read_it_from_proc(monkeypatch):
    """A real process, started the way a helper is: what it reads on its
    standard input, and what anyone on the computer sees of it in /proc."""
    monkeypatch.setattr(session, "running_as_root", lambda: False)
    code = ("import os, sys; tok = sys.stdin.readline().strip(); "
            "print(tok, flush=True); sys.stdin.read(); "
            "print(open('/proc/self/cmdline', 'rb').read().replace(b'\\0', b' ').decode())")
    proc = window_service._launch_linux([sys.executable, "-c", code, "-"],
                                        log=lambda m: None, secret=TOKEN)
    out, _ = proc.communicate(timeout=30)
    first, cmdline = out.decode().splitlines()[:2]
    assert first == TOKEN
    assert TOKEN not in cmdline


def _nobody():
    try:
        import pwd
        return pwd.getpwnam("nobody").pw_uid
    except (ImportError, KeyError):
        return None


@pytest.mark.skipif(not (LINUX and session.running_as_root() and shutil.which("runuser")
                         and _nobody() is not None),
                    reason="as the service does it: root, runuser, an account to be")
def test_as_root_a_real_helper_gets_its_token_through_runuser(monkeypatch):
    """The installed service's own way: as root, through runuser, as the
    person (here the account "nobody"). The token has to get through runuser
    on standard input - and runuser stays as the helper's parent, so its
    command line, which that other account reads from /proc, must not carry
    it either. Runs where the tests run as root: CI's containers."""
    monkeypatch.setattr(session, "active", lambda: {"user": "nobody", "env": {}})
    monkeypatch.chdir("/")                      # somewhere "nobody" may be
    code = ("import os, sys; tok = sys.stdin.readline().strip(); sys.stdin.read(); "
            "line = lambda p: open(p, 'rb').read().replace(b'\\0', b' ').decode(); "
            "print(tok); print(line('/proc/self/cmdline')); "
            "print(line('/proc/%d/cmdline' % os.getppid())); print(os.getuid())")
    proc = window_service._launch_linux([sys.executable, "-c", code, "-"],
                                        log=lambda m: None, secret=TOKEN)
    assert proc is not None
    out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 0, out
    got, mine, parents, uid = out.decode().splitlines()[:4]
    assert got == TOKEN
    assert int(uid) == _nobody(), "it runs as the person, not as root"
    assert parents.startswith("runuser "), parents
    assert TOKEN not in mine and TOKEN not in parents


def test_a_helper_already_gone_does_not_stop_the_service(monkeypatch, popen):
    """Its standard input broken: the token cannot be given, and nothing
    else happens - a helper that never says hello is noticed as before."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(session, "running_as_root", lambda: False)

    def broken(data):
        raise BrokenPipeError(32, "Broken pipe")
    real_fake = subprocess.Popen

    def gone(args, **kw):
        proc = real_fake(args, **kw)
        proc.write = broken
        return proc
    monkeypatch.setattr(subprocess, "Popen", gone)
    assert paste.launcher(log=lambda m: None)(51234, TOKEN) is popen[0]
    assert popen[0].closed


def test_no_helper_is_started_with_a_token_on_its_command_line_on_linux():
    """Every place that starts a helper with a token, found in the source:
    each must go through the Linux way that keeps it off the command line."""
    import inspect
    for fn in (paste.launcher, window_service.launch_in_session,
               window_service._ask_session_for_windows):
        src = inspect.getsource(fn)
        assert "SECRET_ON_STDIN" in src, fn.__name__
