"""The service's side of a moved window: start the helper, pass frames along.

docs/moving-windows.md. The service holds the window channel - it did the
proving and the sealing - but it has no desktop: on Windows it is SYSTEM in
session 0, on Linux it is root outside every session. The window and the
frame are in the signed-in session, so one `window_host` is started there per
moved window and the service passes frames between the two
(winmove.relay).

    for one window:  listen on loopback  ->  start the helper in the session
                     ->  it proves a one-use token  ->  pass frames along

The token is made here, used once, and never written down: it is what stops
anything else on the computer from pretending to be the helper and being
handed a window. On Linux it is not put on the helper's command line either,
which anyone on the computer can read: it goes on its standard input
(SECRET_ON_STDIN).
"""
from __future__ import annotations

import pathlib
import secrets
import socket
import subprocess
import sys
import threading
import time

from . import winmove

_NO_WINDOW = 0x08000000      # CREATE_NO_WINDOW: no console flash from a GUI app

ACCEPT_TIMEOUT = 25.0          # how long to wait for the helper to turn up
LIST_TIMEOUT = 15.0            # and for one that is only listing windows


def attach(net, kind: str, which: str, whose: str, log=None,
           launch=None, notes=None, fps=None) -> str:
    """See one moved window through, from the service's side, at `fps`
    pictures a second at most (features.py).

    `net` is the window channel to the other computer. `kind` is "lend" (one
    of our windows, shown over there) or "show" (one of theirs, shown here).
    Returns "" once the window has come home, or why it could not go.

    Whatever the reason, the NODE sends it to the other computer before the
    channel closes (node._window_run), so the far end is not left with a
    socket that went away - which it reported as "[WinError 10038] An
    operation was attempted on something that is not a socket", alongside a
    notification claiming the window was over there, when the truth was
    something as simple and sayable as nobody being signed in.
    """
    log = log or (lambda *_: None)
    return _attach(net, kind, which, whose, log, launch, notes, fps)


def _attach(net, kind: str, which: str, whose: str, log, launch,
            notes=None, fps=None) -> str:
    token = secrets.token_hex(16)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    srv.settimeout(ACCEPT_TIMEOUT)
    port = srv.getsockname()[1]
    try:
        proc = (launch or launch_in_session)(port, token, kind, which,
                                            whose, log)
    except Exception as e:
        srv.close()
        return f"could not start the part that shows windows: {e}"
    if proc is None:
        srv.close()
        return "nobody is signed in on this computer, so there is no screen"
    try:
        try:
            conn, _ = srv.accept()
        except (socket.timeout, OSError):
            return _never_came(proc, log)
        finally:
            srv.close()
        host = winmove.plain_channel(conn)
        try:
            hello, _ = winmove.unpack(host.recv())
            if not secrets.compare_digest(str(hello.get("token") or ""), token):
                host.send(winmove.pack({"t": "err", "msg": "wrong token"}))
                log("something tried to take a moved window and could not "
                    "prove it was ours")
                return "the part that shows windows could not prove itself"
            host.send(winmove.pack(dict({"t": "host_ok"},
                                        **({"fps": fps} if fps else {}))))
            # It looks at the window - which only it can do - and says
            # whether this is possible at all before anything else happens.
            # Lines for the log may come first and must not be mistaken for
            # the answer: they were, and every move then failed with "that
            # window cannot be moved" because a log frame has no "ok" in it.
            ready = {}
            for _ in range(20):
                ready, _payload = winmove.unpack(host.recv())
                if ready.get("t") != "host_log":
                    break
                log(f"the window's own part: {ready.get('msg', '')}")
            if ready.get("t") != "host_ready":
                return "the part that shows windows did not say whether it could"
            if not ready.get("ok"):
                why = str(ready.get("why") or "that window cannot be moved")
                net.send(winmove.pack({"t": "gone", "why": winmove.FAILED}))
                return why                # attach() sends the reason on
            trouble = {}
            winmove.relay(net, host, log=log, trouble=trouble, notes=notes)
            # If the other computer said it could not show the window, that
            # is the answer - not "it came home fine".
            return str(trouble.get("why") or "")
        finally:
            host.close()
    finally:
        _end(proc, log)
        _say_what_it_said(proc, log)


def self_command():
    """How to run this program again.

    The frozen Windows exe takes its own flags. Otherwise the launcher that
    lives beside the installed program (`launch.py`) is used by its full
    path, NOT `python3 -m link.nishro_link`: -m depends on the current
    directory and on PYTHONPATH, and neither survives the way the service
    starts something in a person's session. On the AIO that failed outright,
    every few seconds - "No module named 'link'" - which is the same trap
    that stopped the window opening from Ubuntu's app menu in 1.0.1, and why
    launch.py exists at all. From a source tree there is no such launcher
    beside the package, so -m is the fallback, with PYTHONPATH supplied.
    """
    exe = sys.executable
    if getattr(sys, "frozen", False):
        return [exe]
    launcher = _package_parent() / "launch.py"
    if launcher.is_file():
        return [exe, str(launcher)]
    return [exe, "-m", "link.start"]


def _package_parent():
    """The folder holding the `link` package - what must be on Python's path
    for `import link` to work."""
    import link
    return pathlib.Path(link.__file__).resolve().parent.parent


def launch_in_session(port: int, token: str, kind: str, which: str,
                      whose: str, log):
    """Start the helper where the screen is, however this system does that."""
    if sys.platform == "win32":
        return _launch_windows(self_command() + ["--window-host", str(port), token,
                                                 kind, str(which), str(whose)], log)
    return _launch_linux(self_command() + ["--window-host", str(port), SECRET_ON_STDIN,
                                           kind, str(which), str(whose)],
                         log, secret=token)


def _launch_windows(args, log):
    """In the console session, on whichever desktop is showing - the same way
    the desk agent gets there."""
    try:
        from . import winsvc
        if _is_service():
            return winsvc.launch_in_console(subprocess.list2cmdline(args))
    except Exception as e:
        log(f"could not start the window helper in the session ({e}); "
            f"starting it here instead")
    # Not the service - run from source, or in the window: this process is
    # already in the session, so just start it.
    return subprocess.Popen(args, creationflags=_NO_WINDOW,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


# On Linux a helper's token goes on its standard input, and this in its place
# on the command line. A command line is no secret there: any account on the
# computer can read /proc/<pid>/cmdline for as long as the process runs, and
# runuser, which stays as the helper's parent, shows the whole of it too. Found
# in the review before 1.2.0: whoever read the paste helper's token could take
# its place for as long as the service ran. On Windows only the same account
# and Administrators can read a command line, and the service's way into the
# session (winsvc) takes no standard input, so there the token stays on it.
SECRET_ON_STDIN = "-"


def _launch_linux(args, log, secret=None):
    """As the person whose session is in front of the screen; `secret`, if
    any, given on its standard input (SECRET_ON_STDIN).

    Its standard error is kept, so that when it does not turn up the reason
    can be passed on instead of a guess: the first failure here was a module
    it could not import, and nothing but the system log knew.
    """
    from . import session
    if session.running_as_root():
        who = session.active()
        if who is None:
            return None
        args = session.command(args, who,
                               extra_env={"PYTHONPATH": str(_package_parent())})
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=None if secret is None else subprocess.PIPE)
    if secret is not None:
        give_secret(proc, secret)
    return proc


def give_secret(proc, secret: str) -> None:
    """One line on the helper's standard input, which is then closed. A helper
    already gone cannot take it, and then never says hello - noticed as any
    helper that does not start is.

    The process is then left as one with no standard input at all, which is
    the truth from here on: before Python 3.14, communicate() on a process
    whose input pipe was closed raises "flush of closed file". Seen on CI on
    every Linux Python older than that, from a test that finished its helper
    that way; nothing here does, but nothing should be able to trip on it.

    Given once only: called again, there is no standard input left to give
    it on, and nothing happens."""
    if proc.stdin is None:
        return
    try:
        proc.stdin.write((secret + "\n").encode("ascii"))
        proc.stdin.flush()
    except (OSError, ValueError):
        pass
    finally:
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        proc.stdin = None


# How long the helper is given to put the window back by itself before it is
# made to stop. It has a hidden window of someone else's, and killing it
# while it holds one leaves that window invisible until Nishro Link next
# starts - which is exactly what happened before this wait existed.
GOODBYE_S = 8.0


def _say_what_it_said(proc, log) -> None:
    """Put whatever the helper printed into Nishro Link's own log.

    It runs in the person's session, so its output goes to the system log at
    best and nowhere at all from a windowed build - which meant the first two
    real failures could only be found with journalctl. Read once it has
    finished, so nothing blocks on a pipe.
    """
    stream = getattr(proc, "stdout", None) or getattr(proc, "stderr", None)
    if stream is None:
        return
    try:
        said = (stream.read() or b"").decode("utf-8", "replace")
    except Exception:
        return
    for line in said.splitlines():
        if line.strip():
            log(f"the window's own part: {line.strip()[:300]}")


def _never_came(proc, log) -> str:
    """Why the helper did not turn up - its own words where we have them.

    Guessing "is anyone signed in?" was all this used to say, and the first
    real failure was something else entirely (a module it could not import),
    which only the system log knew about.
    """
    said = ""
    try:
        stream = getattr(proc, "stdout", None) or getattr(proc, "stderr", None)
        if stream is not None:
            if not _gone(proc):
                for step in ("terminate", "kill"):
                    try:
                        getattr(proc, step)()
                        break
                    except Exception:
                        continue
            said = (stream.read() or b"").decode("utf-8", "replace").strip()
    except Exception:
        said = ""
    if said:
        last = [ln for ln in said.splitlines() if ln.strip()][-1][:200]
        log(f"the part that shows windows failed to start: {said[:600]}")
        return f"the part that shows windows did not start: {last}"
    return "the part that shows windows did not start - is anyone signed in?"


def _gone(proc) -> bool:
    """Has this helper finished? Either shape of process answers.

    subprocess.Popen has poll(); the one the Windows service starts in the
    person's session (winsvc.Proc) has alive() and kill() and nothing else -
    which is why this is not simply proc.wait(): on that path the wait raised
    AttributeError, was swallowed, and the helper was killed at once. A
    helper killed while it holds a hidden window leaves that window
    invisible, which is the one thing that must never happen.
    """
    poll = getattr(proc, "poll", None)
    if poll is not None:
        try:
            return poll() is not None
        except Exception:
            return True
    alive = getattr(proc, "alive", None)
    if alive is not None:
        try:
            return not alive()
        except Exception:
            return True
    return True


def _end(proc, log=None) -> None:
    """Let the helper finish, then insist.

    Its channel has been closed by now, so its session has ended and it is on
    its way out, putting the window back as it goes.
    """
    log = log or (lambda *_: None)
    if proc is None:
        return
    deadline = time.monotonic() + GOODBYE_S
    while time.monotonic() < deadline:
        if _gone(proc):
            return
        time.sleep(0.05)
    log("the part that shows windows has not finished - stopping it")
    for step in ("terminate", "kill"):
        fn = getattr(proc, step, None)
        if fn is None:
            continue
        try:
            fn()
            return
        except Exception:
            continue


def windows_in_session(log=None, ask=None):
    """[(which, title)] - the windows that could be moved from this computer.

    Asked of the signed-in session, because the service has no desktop to
    look at. The answer comes back over a loopback connection, not on
    standard output: on Windows the helper has to be started on the person's
    desktop, and what it prints there goes nowhere the service can read.

    Returns nothing rather than raising - this is for a tray menu.
    """
    log = log or (lambda *_: None)
    try:
        if not _is_service():
            from . import window_host
            return window_host.movable()
        return (ask or _ask_session_for_windows)(log)
    except Exception as e:
        # Guarded here as well as inside: this answer builds a tray menu, and
        # nothing about listing windows is worth taking the tray down for.
        log(f"could not list the windows that could move: {e}")
        return []


def _ask_session_for_windows(log):
    token = secrets.token_hex(16)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    srv.settimeout(LIST_TIMEOUT)
    port = srv.getsockname()[1]
    proc = None
    try:
        if sys.platform == "win32":
            from . import winsvc
            args = self_command() + ["--list-windows", str(port), token]
            proc = winsvc.launch_in_console(subprocess.list2cmdline(args))
        else:
            from . import session
            cmd = self_command() + ["--list-windows", str(port), SECRET_ON_STDIN]
            if session.running_as_root():
                who = session.active()
                if who is None:
                    return []
                cmd = session.command(cmd, who)
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            give_secret(proc, token)
        conn, _ = srv.accept()
        ch = winmove.plain_channel(conn)
        try:
            hello, _ = winmove.unpack(ch.recv())
            if not secrets.compare_digest(str(hello.get("token") or ""), token):
                log("something answered the window list and could not prove "
                    "it was ours")
                return []
            ch.send(winmove.pack({"t": "host_ok"}))
            answer, _ = winmove.unpack(ch.recv())
            got = answer.get("windows") or []
            return [(str(w), str(t)) for w, t in got]
        finally:
            ch.close()
    except Exception as e:
        log(f"could not list the windows that could move: {e}")
        return []
    finally:
        try:
            srv.close()
        except OSError:
            pass
        if proc is not None:
            _end(proc, log)


# Whether this process is the service - outside every session, with no
# desktop - and so must ask the session rather than look for itself. Set by
# nishro_link when it starts; guessed on Linux, where running as root means
# it, so that a stray caller still does the right thing.
IN_SERVICE = None


def in_service(yes: bool) -> None:
    global IN_SERVICE
    IN_SERVICE = bool(yes)


def _is_service() -> bool:
    if IN_SERVICE is not None:
        return IN_SERVICE
    if sys.platform != "win32":
        try:
            from . import session
            return bool(session.running_as_root())
        except Exception:
            return False
    return False


def put_windows_back(log=None) -> int:
    """Put back whatever was left hidden when Nishro Link last stopped (R6).

    Runs in the session, because that is where the windows are.
    """
    log = log or (lambda *_: None)
    if not _is_service():
        from . import window_host
        return window_host.put_windows_back(log)
    try:
        threading.Thread(target=_put_back_in_session, args=(log,), daemon=True,
                         name="windows-back").start()
    except Exception as e:
        log(f"could not put hidden windows back: {e}")
    return 0


def _put_back_in_session(log) -> None:
    cmd = self_command() + ["--windows-back"]
    try:
        if sys.platform != "win32":
            from . import session
            if session.running_as_root():
                who = session.active()
                if who is None:
                    return
                cmd = session.command(cmd, who)
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if (out.stdout or "").strip() not in ("", "0"):
            log(f"put back {out.stdout.strip()} window(s) left hidden")
    except Exception as e:
        log(f"could not put hidden windows back: {e}")
