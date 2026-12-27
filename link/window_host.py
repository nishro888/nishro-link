"""The part of moving windows that lives where the screen is.

docs/moving-windows.md. Nishro Link's service runs outside any session - as
SYSTEM on Windows, as root on Linux - which is what lets another computer's
mouse work on the lock and sign-in screens. But a window, and a frame to show
one in, only exist inside the signed-in session. So the service keeps the
network connection, the password and the group, and passes the frames of a
moved window to this, over a loopback connection (winmove.relay):

    service (no desktop)                     this, in the person's session
      the window channel, sealed      <-->     the window itself, hidden and
      the group, the password                  captured (window_win), or the
      passes frames along, no more             frame showing one (window_frame)

One of these runs per moved window and exits when the window comes home, so
a window that goes wrong takes nothing else with it. The service starts it
the way it already starts things in the session - CreateProcessAsUser on
Windows, runuser on Linux - and tells it where to connect:

    python -m link.window_host --port 54321 --token <one use> \\
        --kind lend|show --which <window> --whose <computer>

`lend` means one of this computer's windows is to be shown over there;
`show` means a window from over there is to be shown here.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import socket
import sys
import threading
import time

from . import picture, winmove

# For connecting to the service, and the few words before a moved window's
# session; the session sets its own limits (winmove.QUIET_S and READY_S).
CONNECT_TIMEOUT = 15.0


def windows_module():
    """The module that can capture and drive a window on this system, or
    None where that cannot be done.

    Windows hides and captures any window (window_win). On Linux it is the
    desktop portal (window_gnome, docs/moving-windows.md stage 5) - where its
    libraries are there at all; whether the portal itself will is asked in
    the session, by why_not, which can say what is missing.
    """
    if sys.platform == "win32":
        from . import window_win
        return window_win
    if sys.platform.startswith("linux"):
        from . import window_gnome
        if window_gnome.possible():
            return window_gnome
    return None


def _ref(win, which):
    """`which` - always text on the way here - as the module takes it: a
    window handle (a number) on Windows; on GNOME what the tray asked for,
    since GNOME's own dialog chooses the window."""
    return getattr(win, "ref", int)(which)


def picks() -> bool:
    """Whether a window to move is chosen in a dialog of the desktop's own
    (GNOME) rather than being the one in front (Windows): the tray then
    offers "Show a window on" instead of naming one."""
    win = windows_module()
    return win is not None and getattr(win, "PICK", None) is not None


def can_lend() -> bool:
    """Can a window on this computer be shown on another?"""
    return windows_module() is not None


def movable():
    """[(which, title)] - the windows that could be moved from here."""
    win = windows_module()
    if win is None:
        return []
    return [(str(h), t) for h, t, _c in win.movable(own_pid=os.getpid())]


def rescue_path():
    """Where the undo for a hidden window is written (R6).

    This person's own folder, not the service's: the service's is locked to
    SYSTEM and Administrators, and this runs as the person whose windows
    these are - writing there failed silently and left a window unhidden
    with nothing in the log at all. Per-user is right anyway, since a
    window belongs to one session.
    """
    told = os.environ.get("NISHRO_LINK_MOVED_RECORD")
    if told:
        # So a test can use a folder of its own rather than the person's
        # real one, and so a diagnosis can watch a file of its own.
        return pathlib.Path(told)
    if sys.platform == "win32":
        base = pathlib.Path(os.environ.get("LOCALAPPDATA")
                            or pathlib.Path.home()) / "NishroLink"
    else:
        base = pathlib.Path(os.environ.get("XDG_STATE_HOME")
                            or pathlib.Path.home() / ".local" / "state") / "nishro-link"
    return base / "moved-windows.json"


def rescue_record(log=None):
    return winmove.Rescue(rescue_path(), log=log)


def log_path():
    """Where this helper writes what it did, as well as saying it over the
    channel.

    The channel is not enough by itself: when a moved window ends because
    the channel broke, the last and most interesting lines cannot be sent on
    it. A file survives that. On Windows it goes beside the service's handle
    in ProgramData, which this helper (SYSTEM, started by the service) can
    write and any local account can read; elsewhere, beside the record of
    hidden windows.
    """
    told = os.environ.get("NISHRO_LINK_WINDOW_LOG")
    if told:
        return pathlib.Path(told)
    if sys.platform == "win32":
        try:
            from . import service
            return service.BASE / "window-host.log"
        except Exception:
            pass
    return rescue_path().parent / "window-host.log"


def _log_paths():
    """Where to try writing, best first - the second is this person's own
    folder, which anything in their session can always write."""
    out = []
    for get in (log_path, lambda: rescue_path().parent / "window-host.log"):
        try:
            path = get()
        except Exception:
            continue
        if path not in out:
            out.append(path)
    return out


def write_log(message: str) -> None:
    """Best effort, always: a helper must never fail over its own log.

    Two places are tried. The window helper runs as SYSTEM and writes beside
    the service's own files; anything in the PERSON's session - the tray, and
    the drag watcher inside it - can only READ there. That silently swallowed
    every line the drag watcher tried to say, so when its hook did not
    install there was nothing anywhere to say why, and the gesture looked
    like it simply did nothing. A line nobody can write is a line nobody can
    read.
    """
    when = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"{when} [{os.getpid()}] {message}\n"
    for path in _log_paths():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
            return
        except Exception:
            continue


def put_windows_back(log=None) -> int:
    """Put back anything left hidden when Nishro Link last stopped (R6).
    Called at start-up, before any window may be hidden again."""
    win = windows_module()
    if win is None:
        return 0
    return win.restore_everything(rescue_record(log), log=log)


# ----------------------------------------------------------------- one window
def can_lend_this(which: str) -> str:
    """Why this particular window cannot be moved, or "" if it can (R9).

    Asked in the session, because only here can a window be looked at - the
    service has no desktop. Its answer is what the person is shown.
    """
    win = windows_module()
    if win is None:
        return "this computer cannot move its own windows yet"
    try:
        return win.why_not(_ref(win, which), own_pid=os.getpid())
    except (TypeError, ValueError):
        return "that is not a window"


def open_window(which: str, log):
    """(the window, "") - or (None, why not), for the person.

    Done BEFORE the helper tells the service it is ready, because on GNOME
    this is where the person answers GNOME's dialog - and a "no" given here
    goes back as the reason, to the tray on both computers, the way any
    refusal does. Once the service is passing frames along, all it could
    say is that the window came home.
    """
    win = windows_module()
    try:
        return win.Window(_ref(win, which), rescue=rescue_record(log), log=log), ""
    except Exception as e:
        return None, (str(e) or f"the window could not be opened ({e!r})")


def lend(which: str, to_whom: str, ch, log, window=None, fps=None) -> str:
    """Hide one of our windows and send what it looks like over `ch`.
    `window` is the one open_window() opened; without it, it is opened here.
    `fps`: pictures a second at most, as the service says (features.py)."""
    if window is None:
        window, why = open_window(which, log)
        if window is None:
            return why
    session = winmove.HomeSession(ch, window, _encoder(), log=log,
                                  typing=_bangla_for(window, log), fps=fps)

    # The window is hidden only once the frame is really up over there, so a
    # frame that never appears cannot leave a window invisible here; and it
    # is put back whatever happens, including a crash (R6, Rescue).
    def hide_once_shown():
        # Nothing in here may raise unseen: this is the thread that hides
        # someone else's window, and a silent death here left a window
        # visible at home with no word in the log (seen when the undo could
        # not be written).
        try:
            if session.wait_ready() and not window.hide():
                log("that window cannot be hidden here, so it stays on this "
                    "screen as well as showing over there")
        except Exception as e:
            log(f"that window could not be hidden ({e!r}), so it stays on "
                f"this screen as well as showing over there")
    threading.Thread(target=hide_once_shown, daemon=True,
                     name="window-hide").start()
    try:
        why = session.run()
        log(f"our window came back from {to_whom} ({why})")
    finally:
        window.show()
    return ""


def _encoder():
    """How this computer turns a piece of a window into bytes: JPEG where the
    picture is busy and the other end can draw it, PNG otherwise
    (picture.choose). Where this system has no JPEG encoder, PNG only."""
    from . import jpeg
    made = jpeg.encoder()

    def encode(raw, w, h, codecs=("png",)):
        return picture.choose(raw, w, h, codecs, made)
    return encode


def _bangla_for(window, log):
    """Bangla typed into a moved window from the other keyboard, where Avro
    Keyboard runs here - the same as on the desktop (bangla.py). None where
    the window cannot be typed into with characters, which leaves its keys
    exactly as they always were.

    The setting is read from the config file, since this is a process of its
    own: the service's when started by the service (SYSTEM can read it), the
    person's own when run from source. Its F12 switches this window's
    typing; it starts in English, as the desktop's does.
    """
    if not hasattr(window, "text"):
        return None
    try:
        from . import bangla, bangla_gate, config, service
        gate = bangla_gate.Gate(
            wanted=bangla_gate.Setting([service.CONFIG, config.path()]),
            log=log)
        return bangla.Composer(
            press=lambda code, value: window.key(code, bool(value)),
            type_text=window.text, active=gate, log=log)
    except Exception as e:
        log(f"Bangla typing is not available in this window: {e!r}")
        return None


def show(which: str, whose: str, ch, log, fps=None) -> str:
    """Show a window that lives on `whose` computer, here."""
    from . import window_frame
    frame = window_frame.Frame(where=whose or "the other computer", log=log)
    session = winmove.AwaySession(ch, frame, log=log, fps=fps)
    try:
        why = session.run()
        log(f"the window from {whose} has gone back ({why})")
    finally:
        frame.close(session.ended or winmove.HOME)
    return ""


def _dial(port: int):
    """The service that started this, over loopback - or None, and why not.

    It may be long gone: Ubuntu's box for a helper's crash offers to
    relaunch it, and does so with the port it was first given. Seen on the
    AIO (2026-12-27) with the paste helper, which dials the same way: the
    refused connection's traceback was one more crash to Ubuntu, and one
    more box saying Nishro Link had closed unexpectedly."""
    try:
        return socket.create_connection(("127.0.0.1", int(port)),
                                        timeout=CONNECT_TIMEOUT), ""
    except OSError as e:
        return None, f"the service that started this is not there any more ({e})"


def send_list(port: int, token: str) -> str:
    """Send the windows that could move to the service, over loopback.

    Not printed: the service runs outside the session, so it cannot simply
    start this and read what it wrote - on Windows it has to be started on
    the person's desktop, where its output goes nowhere the service can see.
    The same loopback-and-token way a moved window is handed over works for
    a list too.
    """
    sock, why = _dial(port)
    if sock is None:
        return why
    ch = winmove.plain_channel(sock)
    try:
        ch.send(winmove.pack({"t": "host", "token": token, "kind": "list"}))
        answer, _ = winmove.unpack(ch.recv())
        if answer.get("t") != "host_ok":
            return answer.get("msg") or "the service would not have us"
        ch.send(winmove.pack({"t": "windows", "windows": movable()}))
        return ""
    finally:
        ch.close()


def one_window(port: int, token: str, kind: str, which: str, whose: str,
               log=print) -> str:
    """Connect to the service and see one moved window through."""
    sock, why = _dial(port)
    if sock is None:
        return why
    ch = winmove.plain_channel(sock)
    try:
        ch.send(winmove.pack({"t": "host", "token": token, "kind": kind}))
        answer, _ = winmove.unpack(ch.recv())
        if answer.get("t") != "host_ok":
            return answer.get("msg") or "the service would not have us"
        # Whether this can be done at all is decided here, where the windows
        # are, and sent back so the person is told why rather than left with
        # a window that never appears.
        # From here its log goes to the service, which can see it - this
        # process cannot: in the session its output reaches the system log at
        # best, and nothing at all from a windowed build.
        # From here the log goes over the channel, where the service can see
        # it, and to a file, which survives the channel breaking. NOT to
        # stdout as well: the service reads that too, as a last resort for
        # anything printed before this point, and every line was arriving in
        # its log twice.
        def log(message):
            write_log(message)
            try:
                ch.send(winmove.host_log(message))
            except Exception:
                pass
        log(f"starting: {kind} window {which} with {whose}")
        why, window = "", None
        if kind == "lend":
            why = can_lend_this(which)
            if not why:
                window, why = open_window(which, log)
        ch.send(winmove.pack({"t": "host_ready", "ok": not why, "why": why}))
        if why:
            return why
        # The service's limit for this computer, told rather than read: on
        # Linux this process runs as the person, who cannot read its settings.
        fps = answer.get("fps")
        if kind == "lend":
            return lend(which, whose, ch, log, window=window, fps=fps)
        return show(which, whose, ch, log, fps=fps)
    finally:
        ch.close()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="window_host",
        description="show one moved window, where the screen is")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--token", required=True)
    p.add_argument("--kind", choices=("lend", "show"), required=True)
    p.add_argument("--which", default="")
    p.add_argument("--whose", default="")
    args = p.parse_args(argv)

    def log(message):
        print(message, flush=True)

    try:
        why = one_window(args.port, args.token, args.kind, args.which,
                         args.whose, log=log)
    except Exception as e:
        log(f"the moved window went wrong: {e!r}")
        return 1
    if why:
        log(why)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
