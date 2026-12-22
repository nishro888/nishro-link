"""Where every Nishro Link process starts.

Nishro Link is several processes: the service, and small helpers where the
person's session is - the tray, the desk agent, the paste helper, a moved
window. All of them are the same program, started with one option or
another. It used to load all of itself before looking at which: each helper
held the network, the encryption and the control API, about 20 MB for
something that needs about 12 (measured 2026-12-01) - on a computer with
little memory, four times over.

So a helper's option is looked for first, and that helper alone is loaded.
Anything else is the whole program's (nishro_link.main). Only the standard
library is imported here, and only by what is used; test_start.py starts
every helper and looks at what it loaded.
"""
from __future__ import annotations

import sys

HELPERS = ("--tray", "--agent", "--window-host", "--list-windows", "--windows-back",
           "--clipboard-files", "--paste-helper", "--drag-picture")


def options(ap) -> None:
    """The helpers' options - the same for a helper started the light way
    and for the whole program's own list (nishro_link.build_parser)."""
    import argparse
    # Started by the Windows service: its hands on the desktop (agent.py).
    ap.add_argument("--agent", nargs=2, metavar=("PORT", "TOKEN"),
                    help=argparse.SUPPRESS)
    # One moved window, in the signed-in session: started by the service for
    # each window, because a window and a frame only exist in a session
    # (docs/moving-windows.md, window_host.py).
    ap.add_argument("--window-host", nargs=5,
                    metavar=("PORT", "TOKEN", "KIND", "WHICH", "WHOSE"),
                    help=argparse.SUPPRESS)
    ap.add_argument("--list-windows", nargs="*", default=None,
                    metavar=("PORT", "TOKEN"), help=argparse.SUPPRESS)
    ap.add_argument("--windows-back", action="store_true", help=argparse.SUPPRESS)
    # Run by the Windows service as the person at the screen: the file list
    # they copied, which Windows hides from the service (agent.py).
    ap.add_argument("--clipboard-files", action="store_true", help=argparse.SUPPRESS)
    # Started by Nishro Link as the person at the screen: holds files copied
    # on another computer on this clipboard until a paste wants them (paste.py).
    ap.add_argument("--paste-helper", nargs=2, metavar=("PORT", "TOKEN"),
                    help=argparse.SUPPRESS)
    # Started by that helper on Linux: the picture of files another computer
    # is dragging, following the pointer here (dragpic_gtk).
    ap.add_argument("--drag-picture", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--tray", action="store_true",
                    help="show the tray icon (started at login)")


def main() -> int:
    if not any(a in HELPERS for a in sys.argv[1:]):
        from .nishro_link import main as whole_program
        return whole_program()
    import argparse
    ap = argparse.ArgumentParser(prog="nishro-link", add_help=False, allow_abbrev=False)
    options(ap)
    args, _others = ap.parse_known_args()
    share_the_lock()
    return helper(args)


def helper_token(given: str) -> str:
    """A helper's token: as given on its command line, or - given as "-" -
    the first line of its standard input, where the service puts it on Linux
    (window_service.SECRET_ON_STDIN). Nothing to read: an empty token, which
    proves nothing."""
    if given != "-":
        return given
    line = sys.stdin.readline() if sys.stdin is not None else ""
    return line.strip()


def share_the_lock() -> None:
    """Mouse events wait for Python's lock between threads. By default a busy
    thread keeps it 5 ms before others get a turn - a whole frame behind at
    a thousand reports a second. 1 ms bounds that wait; what it costs is a
    little switching on a program that is mostly asleep."""
    sys.setswitchinterval(0.001)


def helper(args):
    """Run the helper `args` ask for, and answer its exit code - or None
    where they ask for none."""
    if args.tray:
        from . import tray
        return tray.run(lambda m: print(m, file=sys.stderr))
    if args.paste_helper:
        from . import paste
        return paste.helper_main(int(args.paste_helper[0]),
                                 helper_token(args.paste_helper[1]))
    if args.drag_picture:
        from . import dragpic_gtk
        return dragpic_gtk.main()
    if args.clipboard_files:
        import json

        from . import clip_win
        to_stdout(json.dumps({"files": clip_win.get_files()}) + "\n")
        return 0
    if args.agent:
        # The Windows service's hands on the desktop that is showing (agent.py).
        from . import agent, winsvc
        port, token = args.agent
        return agent.run(int(port), token, desk_name=winsvc.own_desktop,
                         showing=winsvc.showing_desktop)
    if args.window_host or args.list_windows is not None or args.windows_back:
        return _windows(args)
    return None


def _windows(args) -> int:
    # Moving windows: whether this process is the service decides where the
    # part that shows a window has to be started (window_service.py). A
    # helper never is.
    from . import window_host, window_service
    window_service.in_service(False)

    if args.window_host:
        port, given, kind, which, whose = args.window_host
        why = window_host.one_window(int(port), helper_token(given), kind, which, whose,
                                     log=lambda m: print(m, flush=True))
        if why:
            print(why, flush=True)
            return 2
        return 0

    if args.list_windows is not None:
        # Asked of the session by the service, for the tray's menu. With a
        # port and a token it answers down a loopback channel, because the
        # service cannot read what a program on someone's desktop prints.
        if len(args.list_windows) >= 2:
            why = window_host.send_list(int(args.list_windows[0]),
                                        helper_token(args.list_windows[1]))
            return 2 if why else 0
        import json
        print(json.dumps(window_host.movable()))
        return 0

    # R6: put back anything left hidden when we last stopped.
    print(window_host.put_windows_back(lambda m: print(m, flush=True)))
    return 0


def to_stdout(text: str) -> None:
    """Straight to the standard output Windows gave this process: a windowed
    build has no sys.stdout, and the service reads this down a pipe."""
    if sys.platform != "win32":
        sys.stdout.write(text)
        sys.stdout.flush()
        return
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32")
    k32.GetStdHandle.restype = wintypes.HANDLE
    k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                              ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    data = text.encode("utf-8")
    k32.WriteFile(k32.GetStdHandle(-11), data, len(data),                # STD_OUTPUT_HANDLE
                  ctypes.byref(wintypes.DWORD()), None)


if __name__ == "__main__":
    sys.exit(main())
