"""Nishro Link - one mouse and keyboard across two machines.

Either machine's mouse drives both. "hub" only means the one that listens on
the socket and settles who is driving; it does NOT mean the one with the mouse.

Set up each machine once:

    nishro-link --setup

It asks three things. On the machine that listens: that it listens, which side
the other one is on, and a shared PIN. On the other: that it does not listen,
the listener's IP, and the same PIN.

Nothing else is asked, because nothing else has to be. Machine names and screen
sizes travel in the handshake, and the listener's layout is the shared truth the
other side adopts - so neither has to be told the other's name, its resolution,
or which side it sits on.

Then, on both:

    nishro-link

Press both Ctrl keys together on either machine to drop everything and get your
local input back.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import socket
import sys
import threading
import time

from . import (access, config, control_api, desk, desktop, discovery, features,
               pairing, session, start, userdirs)
from .inject import make_injector
from .node import Node, NodeCore
from .runtime import RunLog, SingleInstance, log_path


def build_desk(cfg, here, peer_label="peer"):
    """The arrangement to start with, from the config and this machine's
    monitors (`here`, a desktop.Desktop).

    A saved arrangement is kept, with this machine re-measured - monitors change
    between runs, and Desk.resize() moves the neighbours so a machine that grew
    does not slide underneath them. With nothing saved, the other machine goes
    on `side`.

    Its own function, not inline in main(), since inline it could not be
    tested: a local variable there once shadowed the desk module, and the
    program failed on startup with nothing in the suite to notice.
    """
    screen = parse_size(cfg.get("screen"), here.size)
    # Monitor outlines only describe the desktop that was measured. A size
    # forced in the config is a different screen, so it gets none.
    parts = here.parts if screen == here.size else ()
    placement = cfg.get("placement")
    try:
        lay = desk.place(cfg["node"], placement) if placement else None
    except ValueError:
        # A saved arrangement that no longer reads - hand-edited, or from a
        # build that is not this one - is no reason not to start. The hub's
        # arrangement arrives as soon as it connects.
        lay = None
    if lay is not None:
        if cfg["node"] in lay.names():
            lay.resize(cfg["node"], screen[0], screen[1], parts)
        else:
            desk.beside(lay, cfg["node"], screen[0], screen[1], cfg["node"],
                        "left", parts)
        return lay
    peer_screen = parse_size(cfg.get("peer_screen"), screen)
    return desk.simple(cfg["node"], screen, peer_label, peer_screen,
                       cfg.get("side") or "left", parts=parts)


def peer_name(cfg):
    """The name to look for, or None if none is known.

    Earlier builds saved the placeholder "peer" as the name when pairing by
    address. Read as a name, it sent the dialler searching for a device called
    "peer" - forever, because it refused the real one at the remembered address
    as the wrong machine. Found on the Ubuntu box on upgrade. It means no name.
    """
    name = (cfg.get("peer") or "").strip()
    if not name or name == "peer" or name == cfg.get("node"):
        return None
    return name


def load_window(log):
    """The Tk window module, or None and a log line saying why not.

    tkinter is a separate package on Debian and Ubuntu (python3-tk), and this
    import used to be unguarded: on the Ubuntu box a missing package ended the
    whole program with a traceback, taking the link down over a missing WINDOW.
    The link runs fine headless, so no window is never a reason to stop - only a
    reason to say how to get one.
    """
    try:
        from . import ui_tk
    except ImportError as e:
        fix = ("sudo apt install python3-tk" if sys.platform.startswith("linux")
               else "reinstall Python with its Tcl/Tk option ticked")
        log(f"no window: {e.name or 'tkinter'} is not installed ({fix}). "
            f"Running headless - use the control UI link above.")
        return None
    if not ui_tk.available():
        log("no display for the window - running headless; "
            "use the control UI link above")
        return None
    return ui_tk


def detect_screen():
    """This machine's screen size: its whole desktop, every monitor included."""
    return desktop.detect().size


def parse_size(text, fallback):
    if not text or "x" not in str(text).lower():
        return fallback
    w, h = str(text).lower().split("x")[:2]
    return int(w), int(h)


def make_capture(screen, origin=(0, 0)):
    if sys.platform == "win32":
        from .capture_win import WinCapture
        return WinCapture(origin=origin)
    from .capture_linux import LinuxCapture
    return LinuxCapture(screen=screen)


def build_parser():
    ap = argparse.ArgumentParser(
        prog="nishro-link", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    # Everything defaults to None so an unspecified flag means "keep whatever is
    # saved" rather than silently overwriting it with a default.
    ap.add_argument("--node", help="this machine's name (default: hostname)")
    ap.add_argument("--peer", help="the other machine's name")
    ap.add_argument("--peer-addr", help="the hub's IP (required unless --hub)")
    ap.add_argument("--hub", action="store_true", default=None,
                    help="listen and arbitrate. Administrative only - it does NOT "
                         "mean this machine has the mouse.")
    ap.add_argument("--no-hub", dest="hub", action="store_false",
                    help="stop being the hub")
    ap.add_argument("--side", choices=["left", "right", "top", "bottom"],
                    help="where the PEER sits relative to this machine")
    ap.add_argument("--screen", help="this machine's size, e.g. 1366x768 (auto)")
    ap.add_argument("--peer-screen", help="the other machine's size, e.g. 1920x1080")
    ap.add_argument("--port", type=int)
    ap.add_argument("--pin")
    ap.add_argument("--claim", choices=["motion", "click"],
                    help="what hands control to this machine (default: motion)")
    ap.add_argument("--no-drive", dest="may_drive", action="store_false", default=None,
                    help="may be controlled, but never takes control")
    ap.add_argument("--drive", dest="may_drive", action="store_true",
                    help="may take control (the default)")
    ap.add_argument("--no-driven", dest="may_be_driven", action="store_false",
                    default=None, help="may take control, but never accepts any")
    ap.add_argument("--driven", dest="may_be_driven", action="store_true",
                    help="may be controlled (the default)")
    ap.add_argument("--config", help="config file (default: per-user location)")
    ap.add_argument("--save", action="store_true",
                    help="store these settings, then run with them")
    ap.add_argument("--show", action="store_true",
                    help="print the settings that would be used, and stop")
    ap.add_argument("--setup", action="store_true",
                    help="ask the questions, save the answers, and stop")
    ap.add_argument("--ui-port", type=int, default=8771,
                    help="port for the local control UI (0 turns it off)")
    ap.add_argument("--no-window", action="store_true",
                    help="run without the application window (headless/service)")
    # The tray and the parts started by the program itself: start.py, which
    # runs them without loading any of this.
    start.options(ap)
    # Run by the Windows setup wizard, elevated (wininstall.py).
    ap.add_argument("--install-service", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--uninstall-service", action="store_true",
                    help=argparse.SUPPRESS)
    ap.add_argument("--from-config", help=argparse.SUPPRESS)
    ap.add_argument("--purge", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--service", action="store_true",
                    help="run as the system service: from boot, without a window "
                         "(the window attaches to it)")
    ap.add_argument("--background", action="store_true",
                    help="start with the window hidden (how it starts at login); "
                         "launching it again shows the window")
    # Everyday controls without the window: the tray icon, and one-shot
    # commands (the Linux dock's right-click menu runs these).
    ap.add_argument("--sharing", choices=["on", "off", "toggle"],
                    help="turn sharing on or off, then exit")
    ap.add_argument("--find-pointer", action="store_true",
                    help="show where the pointer is, then exit")
    ap.add_argument("--release-input", action="store_true",
                    help="give every computer back its own mouse and keyboard, "
                         "then exit")
    ap.add_argument("--add", action="store_true",
                    help="open the window at 'Add a device'")
    return ap


def one_shot(args) -> int:
    """--sharing, --find-pointer, --release-input: ask the service, and exit."""
    from . import service
    try:
        found = _find_service(service)
    except PermissionError:
        print("this account can't reach Nishro Link's background service"
              + (" - it is for the account signed in at the screen"
                 if sys.platform == "win32" else " yet"), file=sys.stderr)
        return 3
    if found is None:
        print(f"Nishro Link is not running in the background"
              f"{': ' + service.problem if service.problem else ''}", file=sys.stderr)
        return 1
    api = service.RemoteAPI(*found)
    if args.sharing:
        on = {"on": True, "off": False}.get(args.sharing)
        if on is None:
            on = not api.status().get("enabled")
        api.command("/api/enable" if on else "/api/disable", {})
        print("sharing on" if on else "sharing off")
    if args.find_pointer:
        api.command("/api/find", {})
    if args.release_input:
        api.command("/api/release", {})
        print("released")
    return 0


def setup(cfg: dict, path_hint) -> dict:
    """Ask for what cannot be guessed. Everything else is detected or defaulted.

    Deliberately short. The only facts a machine cannot work out for itself are
    what the other one is called, where it is, and which side it sits on.
    """
    def ask(prompt, current):
        shown = f" [{current}]" if current not in (None, "") else ""
        got = input(f"{prompt}{shown}: ").strip()
        return got or current

    w, h = detect_screen()
    print()
    print("Nishro Link setup - press Enter to keep what is in brackets.")
    print(f"This machine is {socket.gethostname()}, screen {w}x{h}.")
    print()
    print("One machine listens and the other dials it. They must not both listen.")
    hub = ask("Does THIS machine listen? (y/n)", "y" if cfg["hub"] else "n")
    cfg["hub"] = str(hub).lower().startswith("y")

    # Only ever ask for what the two machines cannot tell each other. Names and
    # screen sizes travel in the handshake, and the listener's layout is the
    # shared truth the other side adopts - so the only facts left are the
    # address, which side, and the shared secret.
    if cfg["hub"]:
        cfg["side"] = ask("Which side is the OTHER machine on? "
                          "(left/right/top/bottom)", cfg["side"])
    else:
        cfg["peer_addr"] = ask("The listening machine's IP", cfg["peer_addr"])
    cfg["pin"] = ask("Shared PIN (must match on both machines)", cfg["pin"] or "")

    where = config.save(cfg, path_hint)
    print()
    print(f"Saved to {where}")
    print("From now on, just run:  nishro-link")
    print()
    if cfg["hub"]:
        addrs = discovery.local_ipv4s()     # the default route's first
        print("On the OTHER machine, run setup and answer:")
        print("  listen?  n")
        print(f"  IP       {addrs[0] if addrs else 'this machine%s IP' % chr(39)}"
              + (f"   (also: {', '.join(addrs[1:])})" if len(addrs) > 1 else ""))
        print(f"  PIN      {cfg['pin'] or '(the same one)'}")
        print()
        print("It does not need a side, a name, or a screen size - it learns all")
        print("three from this machine when it connects.")
    else:
        print(f"Make sure {cfg['peer_addr']} is running as the listener, with the")
        print("same PIN. It decides which side this screen is on.")
    print()
    return cfg


def settings(argv=None):
    """Saved config with this run's flags on top."""
    args = build_parser().parse_args(argv)
    if args.service:
        from . import service
        args.config = args.config or str(service.CONFIG)
        args.no_window = True
        # The log goes where system logs go, not into root's home.
        os.environ["XDG_STATE_HOME"] = str(service.STATE)
        if sys.platform == "win32":
            os.environ["LOCALAPPDATA"] = str(service.STATE.parent)
    over = {
        "node": args.node, "peer": args.peer, "peer_addr": args.peer_addr,
        "hub": args.hub, "side": args.side, "screen": args.screen,
        "peer_screen": args.peer_screen, "port": args.port, "pin": args.pin,
        "policy": {"may_drive": args.may_drive,
                   "may_be_driven": args.may_be_driven,
                   "claim": args.claim},
    }
    return args, config.merge(config.load(args.config), over)


def attach(args, cfg) -> int:
    """A window for the service that is already running, or None if there is
    none. The engine is the service's; this process is only the window."""
    from . import service
    if not args.background and not service.published() and service.installed():
        # Installed, and stopped - by Quit, most likely. Opening it starts it
        # again, instead of running a second engine here, with this person's
        # old settings from before it was installed. (Started at login it is
        # left alone: a Quit holds until it is opened, or the computer restarts.)
        r = service.control("start")
        if not r.get("ok"):
            return _not_started(r.get("error"))
        end = time.monotonic() + 20.0
        while not service.published() and time.monotonic() < end:
            time.sleep(0.3)
        if not service.published():
            return _not_started("it started, but was not ready in time")
    try:
        found = _find_service(service)
        # A handle but no answer: the service is busy or restarting. Wait a
        # little rather than conclude there is none - the engine this process
        # would otherwise start could only collide with it.
        end = time.monotonic() + 6.0
        while found is None and service.published() and time.monotonic() < end:
            time.sleep(0.5)
            found = service.find(timeout=3.0)
    except PermissionError:
        return _no_access()
    if found is None:
        if service.published() and not SingleInstance(
                int(cfg.get("port") or 8770) - 1).acquire_and_release():
            return _not_answering(service.problem)
        return None
    if args.background:
        return 0                      # the service is already running: nothing to do
    only = SingleInstance(found[0] - 3)       # one window, not one engine
    if not only.acquire():
        SingleInstance.signal(found[0] - 3)
        return 0
    ui_tk = load_window(RunLog(echo=True))
    if not ui_tk:
        print(f"the service is running; its page: "
              f"http://127.0.0.1:{found[0]}/?t={found[1]}")
        return 0
    window = ui_tk.App(service.RemoteAPI(*found), remote=True)
    only.watch(window.show)
    if getattr(args, "add", False):
        window.root.after(400, window._add_device)
    # This person's tray icon: back if it was hidden, there at once after an
    # install. A second one finds the first and leaves.
    from . import autostart, tray
    tray.start_in_background(autostart.launcher())
    window.run()
    return 0


def _not_answering(problem) -> int:
    """The service is running - it holds the engine's lock - and did not
    answer. Say so, instead of starting a second engine beside it: that one
    could only find the lock taken, and exit with nothing on screen. Reported
    as "the window does not open"."""
    fix = ("sudo systemctl restart nishro-link" if sys.platform != "win32" else
           "restart the Nishro Link service, or restart the computer")
    msg = ("Nishro Link is running in the background, but did not answer "
           f"this window: {problem or 'no reason given'}.\n\n"
           f"Try again in a moment. If it keeps happening: {fix}.")
    print(msg, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Nishro Link", msg)
        root.destroy()
    except Exception:
        pass
    return 4


def _not_started(error) -> int:
    """The service is installed and stopped, and could not be started."""
    msg = ("Nishro Link could not start its background service: "
           f"{error or 'no reason given'}.\n\nTry again, or restart the computer.")
    print(msg, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Nishro Link", msg)
        root.destroy()
    except Exception:
        pass
    return 5


def _find_service(service, patience: float = 3.0):
    """service.find(), allowing on Windows for the moment after signing in:
    the handle is opened to the new account within a second of it
    (service.follow_person), and a window opened at once must not be told
    it may not come in."""
    end = time.monotonic() + (patience if sys.platform == "win32" else 0)
    while True:
        try:
            return service.find()
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.5)


def _no_access() -> int:
    """The service runs, and this account may not reach it: say so in a window
    - someone who clicked the menu entry sees no terminal - and offer the fix."""
    if sys.platform == "win32":
        # Not something to grant: the controls are the signed-in person's.
        msg = ("Nishro Link is running on this computer. Its window opens for "
               "the account signed in at this computer's screen.")
        print(msg, file=sys.stderr)
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("Nishro Link", msg)
            root.destroy()
        except Exception:
            pass
        return 3
    msg = ("Nishro Link is running on this computer, but this account can't "
           "open its window yet.")
    print(msg, file=sys.stderr)
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        if messagebox.askyesno("Nishro Link", msg + "\n\nGrant access now? You "
                               "will be asked for your password."):
            r = access.fix()
            if r.get("ok"):
                messagebox.showinfo("Nishro Link",
                                    "Done. Log out and back in once, then open "
                                    "Nishro Link again.")
            elif not r.get("declined"):
                messagebox.showerror("Nishro Link", r.get("error") or "It failed.")
        root.destroy()
    except Exception:
        pass
    return 3


def files_copied_by_person():
    """The files the person at the screen copied, asked of this program run
    as them (--clipboard-files): Windows hides them from the service. A list
    ([] for none), or None when it could not tell."""
    import json
    from . import window_service, winsvc
    out = winsvc.run_as_person(window_service.self_command() + ["--clipboard-files"])
    try:
        files = json.loads((out or "").strip().splitlines()[-1])["files"]
    except (ValueError, IndexError, KeyError, TypeError):
        return None
    return [str(f) for f in files] if isinstance(files, list) else None


def main() -> int:
    args, cfg = settings()
    start.share_the_lock()

    if args.install_service or args.uninstall_service:
        from . import wininstall
        if args.install_service:
            return wininstall.install(sys.executable, args.from_config)
        return wininstall.uninstall(purge=args.purge)

    # A helper started this way (`python -m link.nishro_link --tray`) works
    # too, only heavier.
    code = start.helper(args)
    if code is not None:
        return code
    if args.sharing or args.find_pointer or args.release_input:
        return one_shot(args)

    # Moving windows: whether this process is the service decides where the
    # part that shows a window has to be started (window_service.py).
    from . import window_service
    window_service.in_service(bool(args.service))

    if not args.service and not args.no_window and not args.show and \
            not args.setup and not args.save:
        attached = attach(args, cfg)
        if attached is not None:
            return attached

    if args.service and sys.platform == "win32":
        from . import winsvc
        if winsvc.run_as_service(lambda stop: _engine(args, cfg, stop)):
            return 0
        # Started by hand rather than by Windows: run the same thing in the
        # foreground, which is how it is tried out.
        return _engine(args, cfg, None)
    return _engine(args, cfg, None)


def _windows_service_input(log):
    """The service's capture, injector and clipboard: all through the desk agent
    it keeps running on whichever desktop is showing (agent.py, winsvc.py)."""
    from . import agent, service, winsvc
    exe = sys.executable
    runner = f'"{exe}"' if getattr(sys, "frozen", False) else \
        f'"{exe}" -m link.start'

    def launch(port, token, desk):
        return winsvc.launch_in_console(f"{runner} --agent {port} {token}", desk)
    hub = agent.AgentHub(launch=launch, log=log)
    hub.start()
    # The screens are the agent's to measure: this session has none of its own.
    for _ in range(100):
        if hub.desktop() is not None:
            break
        time.sleep(0.2)
    here = hub.desktop() or desktop.Desktop(0, 0, 1920, 1080)
    _private(service.CONFIG.parent)
    return hub, here


def _private(folder) -> None:
    """The service's settings hold the group's password: SYSTEM and
    Administrators only. (The handle next door stays readable - see service.py.)"""
    import subprocess
    try:
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.run(["icacls", str(folder), "/inheritance:r", "/grant:r",
                        "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],
                       capture_output=True, timeout=10)
    except Exception:
        pass


def _engine(args, cfg, stop=None) -> int:
    """The link itself: a node, its devices, its control API, and - unless it
    is a service - its window. `stop` ends it (the Windows service)."""
    log = RunLog()
    win_service = args.service and sys.platform == "win32"

    if not cfg["node"]:
        cfg["node"] = socket.gethostname()
    if not cfg.get("device_id"):
        # Made once and kept: it is how a paired device is recognised after a
        # rename or a new address. Saved now, before anything can pair with it.
        import secrets
        cfg["device_id"] = secrets.token_hex(8)
        try:
            # The ID alone: cfg also holds this run's command-line flags, which
            # are saved only when someone asks for it with --save.
            stored = config.load(args.config)
            stored["device_id"] = cfg["device_id"]
            config.save(stored, args.config)
        except OSError:
            pass

    if args.setup:
        setup(cfg, args.config)
        return 0

    # Save before validating, so a setup can be built up over several runs, and
    # before showing, so `--save --show` does both rather than silently only one.
    if args.save:
        log(f"settings saved to {config.save(cfg, args.config)}")
    if args.show:
        shown = dict(cfg, pin=("set" if cfg["pin"] else "none"))
        print(json.dumps(shown, indent=2, sort_keys=True))
        print(f"\n# from {args.config or config.path()}")
        return 0

    # The peer's name and screen size arrive in the handshake, so these are
    # only placeholders until the two machines have actually spoken.
    # A placeholder for the other screen until the machines have spoken. Kept
    # out of cfg: that dict is saved from the window, and a saved "peer" is now
    # the NAME this device goes looking for.
    cfg["peer"] = peer_name(cfg)
    peer_label = cfg["peer"] or "peer"
    if not cfg["hub"] and not cfg["peer_addr"] and not cfg["peer"]:
        # Nothing paired: a group of one, listening, with a password of its own
        # - so another device can add this one straight away, and nobody has to
        # first choose to "let another device connect".
        cfg["hub"] = True
        log("not in a group yet - other devices can add this one by its name "
            "and password (Devices page)")
    if cfg["hub"] and pairing.problem(cfg.get("pin") or ""):
        cfg["pin"] = pairing.new_password()
        try:
            stored = config.load(args.config)
            stored.update(hub=True, pin=cfg["pin"])
            config.save(stored, args.config)
        except OSError:
            pass

    hub = None
    if win_service:
        hub, here = _windows_service_input(log)
    else:
        here = desktop.detect()
    screen = parse_size(cfg["screen"], here.size)
    policy = cfg["policy"]
    lay = build_desk(cfg, here, peer_label)
    core = NodeCore(cfg["node"], lay, policy, is_hub=bool(cfg["hub"]),
                    side=cfg["side"])

    # Checked before the keyboard and mouse are touched: a second launch - the
    # menu clicked while the login copy runs - used to create its own virtual
    # input device before finding out it had nothing to do.
    #
    # One instance per port. Two of these running is not a harmless mistake:
    # they fight over the same devices and interleave into the same log, which
    # is how an incident ends up described by the wrong process's output.
    only = SingleInstance(cfg["port"] - 1)
    if not only.acquire():
        # Already running. Treat a second launch as "show me", not as an error:
        # that is what clicking the shortcut again means once the window has been
        # put in the background.
        if SingleInstance.signal(cfg["port"] - 1):
            log("Nishro Link is already running - asked it to show its window")
            return 0
        log(f"another Nishro Link is already running on port {cfg['port']}. "
            f"Stop it first, or use a different --port.")
        return 2

    access_state = access.check()
    try:
        if not access_state["ok"]:
            raise PermissionError(" ".join(access_state["problems"]))
        if hub is not None:
            from .agent import AgentCapture, AgentInjector
            capture, injector = AgentCapture(hub), AgentInjector(hub)
        else:
            capture = make_capture(screen, origin=(here.x, here.y))
            injector = make_injector(screen=screen, origin=(here.x, here.y))
    except Exception as e:
        if not sys.platform.startswith("linux"):
            log(f"cannot start: {e}")
            return 1
        # Start anyway, with linking paused and nothing touching the devices.
        # Exiting here left someone who had just installed the package with a
        # program that did nothing when clicked; the window now says what is
        # missing and offers to set it up.
        log(f"keyboard and mouse not available yet: {e}")
        capture, injector = access.NoCapture(), access.NoInjector()
        access_state = access.check()
        if access_state["ok"]:                   # a failure check() cannot explain
            access_state = {"ok": False, "read": False, "write": False, "relogin": False,
                     "fixable": False, "problems": [str(e)]}

    n = Node(core, capture, injector, port=cfg["port"], pin=cfg["pin"],
             peer_addr=cfg["peer_addr"], on_log=log,
             device_id=cfg["device_id"],
             peer_name=None if cfg["hub"] else cfg["peer"],
             peer_id=None if cfg["hub"] else cfg.get("peer_id"))
    n.detect_desktop = desktop.detect          # notice monitors plugged in or out
    if sys.platform.startswith("linux"):
        n.monitor_signs = desktop.signs        # ...asked when a sign says so
    n.desktop_now = here
    # Caps Lock, one for the group (NodeCore.local_caps): read here, except
    # under the Windows service, whose desk agent reads it and says so.
    if hub is None:
        n.caps_read = getattr(injector, "capslock_now", None)
        n.lights_read = getattr(injector, "lights_now", None)   # Linux's lamps

    # Moving windows between computers (docs/moving-windows.md). The window
    # itself and the frame live in the signed-in session, so the node hands
    # each one to a helper started there and only passes frames along.
    from . import window_host, window_service
    # Bangla from another computer's keyboard, where Avro Keyboard runs here.
    from .bangla_gate import Gate
    n.bangla_gate = Gate(wanted=lambda: bool(cfg.get("bangla_phonetic", True)),
                         log=log, busy=lambda: n.driven_from() is not None)
    n.bangla_ok = n.bangla_gate
    n.on_driven = n.bangla_gate.wake
    n.serve_window = lambda ch, kind, which, whose, notes=None: \
        window_service.attach(ch, kind, which, whose, log=log, notes=notes,
                              fps=n.limits.fps)
    n.window_sides = (("home", "away") if window_host.can_lend() else ("away",))
    n.window_pick = window_host.picks()        # GNOME: its own dialog chooses
    n.list_windows = lambda: window_service.windows_in_session(log)
    window_service.put_windows_back(log)       # R6, before anything hides one
    # Files from another computer: onto the Desktop of the person at the
    # screen, not the service's own, and theirs (userdirs).
    n.files_dest = userdirs.files_folder
    n.on_files = lambda tops, who: userdirs.give_to_person(tops)
    # What is copied here is read with the rights of the person who copied
    # it - as the service on either system; run as them, it changes nothing.
    n.reading_as = userdirs.reading_as_person
    # What arrives is written as them as well (on Linux; on Windows their own
    # folders make it theirs).
    n.writing_as = userdirs.writing_as_person
    # Files copied over there go on this clipboard as a promise, fetched only
    # when something here pastes them (paste.py).
    from . import paste
    # On Linux, as stand-ins (standins.py): Files reads the list of a promise
    # at every look, and the files would come then. Root only - fanotify.
    held = None
    if sys.platform != "win32" and session.running_as_root():
        from . import standins
        fan = standins.available(log)
        held = standins.StandIns(fan, log) if fan is not None else None
    n.paste = paste.PasteBroker(n, paste.launcher(log), userdirs.paste_folder, log,
                                standins=held)
    # Files another computer is dragging, the pointer here: the same helper
    # shows them following the pointer. On Windows it asks where the pointer
    # is; under Wayland nothing may, so it is told.
    n.picture = n.paste.picture
    if sys.platform != "win32":
        n.picture_at = n.paste.picture_at
        # And a drag from here: its drop pad cannot find the pointer either,
        # so it is told where to stand and the pointer is put on it.
        n.pad_pins = True
    # The sign by the pointer (signs.py), drawn where the person looks: by the
    # desk agent on Windows - or this program, run as the person - and by the
    # paste helper's GTK process on Linux, which is then kept up.
    if sys.platform == "win32":
        n.sign = lambda text, icon, x, y: n.injector.sign(text, icon)
    else:
        n.sign = n.paste.sign
        n.sign_needs_helper = True
    if hub is not None:
        from .clip import ClipboardSync
        n.detect_desktop = hub.desktop
        n.clip = ClipboardSync(cfg["node"], read=hub.clip_read,
                               write=hub.clip_write, seq_fn=hub.clip_seq)
        n.clip.log = log
        hub.person_files = files_copied_by_person
    # What is on, now that everything it switches is there - and the paste
    # helper started, where dragging files needs it up (features.py).
    n.set_features(features.mode(cfg), features.switches(cfg))

    if cfg["hub"]:
        where = f"waiting for a device, on the {cfg['side']}"
    elif cfg["peer_addr"]:
        where = f"connecting to {cfg['peer_addr']}"
    else:
        where = "nothing paired"
    log(f"node '{cfg['node']}' {screen[0]}x{screen[1]}  |  {where}")
    if cfg["hub"] or cfg["peer_addr"]:
        log("the other machine's name and screen size are learned "
            "when it connects")
    log(f"drive: {'yes' if policy['may_drive'] else 'no'}   "
        f"be driven: {'yes' if policy['may_be_driven'] else 'no'}   "
        f"claim: {policy['claim']}")
    if cfg["hub"] or cfg["peer_addr"]:
        log("push the pointer off the shared edge to cross over; "
            "move this machine's own mouse to take control back")
    log("FAILSAFE: press both Ctrl keys together to release everything")
    log(f"log: {log_path()}")

    if not access_state["ok"]:
        n.enabled = False                 # nothing to link with yet
        for line in access_state["problems"]:
            log(f"setup needed: {line}")
        if access_state.get("fixable"):
            log("open Nishro Link's window and press 'Set up permissions'")

    ui = None
    if args.ui_port:
        ui = control_api.ControlAPI(n, cfg, log, cfg_path=args.config, port=args.ui_port)
        ui.setup = access_state
        ui.service = bool(args.service)
        if ui.start():
            if args.service:
                # Not the token: a log is read more widely than the handle.
                log(f"control UI on 127.0.0.1:{ui.port}")
            else:
                log(f"control UI: {ui.url}")
                log("  (that link carries a one-time token - it changes every run)")
            if args.service:
                from . import service
                where = service.publish(ui.port, ui.token)
                log(f"running as the system service - windows attach through {where}")
                if sys.platform == "win32":
                    # Its readers follow whoever is signed in at the screen.
                    from . import winsvc
                    threading.Thread(target=service.follow_person,
                                     args=(where, winsvc.console_user_sid, log),
                                     kwargs={"stop": stop.is_set if stop else lambda: False},
                                     daemon=True, name="handle-reader").start()
        if sys.platform == "win32":
            threading.Thread(target=ui.check_firewall, daemon=True).start()
            threading.Thread(target=ui.watch_network, daemon=True).start()

    # Input is captured on a thread where Windows blocks EVERY mouse on the
    # machine until the callback returns, so a garbage collection pause landing
    # there is a stutter the user can feel. Measured over 30s of sustained input:
    # worst case 2701us with the default collector, 583us with this. freeze()
    # moves everything allocated during startup into a permanent generation so
    # later passes have far less to walk; the raised gen1/gen2 thresholds make
    # the expensive full collections rare without making the cheap ones rarer.
    # Done here rather than in node.py: this is the application, and a library
    # has no business reconfiguring its host's collector.
    gc.collect()
    gc.freeze()
    gc.set_threshold(700, 50, 200)

    # The window, if there is a display for one. Tk must own the main thread, so
    # the link goes onto its own - the reverse of the headless case.
    window = None
    if not args.no_window and ui:
        ui_tk = load_window(log)
        if ui_tk:
            window = ui_tk.App(ui, on_quit=n.stop)
            only.watch(window.show)      # a second launch raises this window
            if args.background and access_state["ok"]:
                # Started at login. Hidden unless something needs a person:
                # setup that is not done would otherwise wait unseen forever.
                window.hide()

    if args.service and sys.platform != "win32":
        import signal
        # systemd stops a service with SIGTERM: stop cleanly - input released,
        # the handle withdrawn - rather than die mid-step.
        signal.signal(signal.SIGTERM, lambda *_: n.stop())
    try:
        if window:
            threading.Thread(target=n.run, daemon=True).start()
            window.run()
        elif stop is not None:
            threading.Thread(target=n.run, daemon=True).start()
            stop.wait()
            log("stopping - asked by Windows")
        else:
            n.run()
    except KeyboardInterrupt:
        log("stopping")
    finally:
        n.stop()
        if args.service:
            from . import service
            service.withdraw()
        if ui:
            ui.stop()
        only.release()
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
