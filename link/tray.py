"""The tray icon: Nishro Link's everyday controls without opening the window.

A small process per person (`nishro-link --tray`), started at login, that
shows Nishro Link's state as an icon - in the notification area on Windows, in
the top bar on Linux - and offers what people reach for most: sharing on and
off, release input, the devices, and the window. Not "find the pointer": to
click a menu the pointer is already there - shaking the mouse finds it. Like the
window it is only a client of the background service, over the same local API.

What the tray shows is decided HERE, from /api/status, as plain data - state(),
menu(), changes() - so it is the same on both systems and testable anywhere.
tray_win.py and tray_linux.py only draw it and report clicks.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

POLL_S = 2.0
# How long a window is given to appear on the other computer before the tray
# says it did not. Long enough for a dial-in, a helper and a frame on a slow
# machine; short enough that nobody is left wondering.
WINDOW_WAIT_S = 12.0
WINDOW_POLL_S = 0.4
# Where the window is chosen in GNOME's own dialog, the person has as long as
# that dialog stays open (window_gnome.CHOOSE_S, three minutes) before the
# tray gives up on it.
PICK_WAIT_S = 200.0


# ------------------------------------------------------------------ what to show
def state(s) -> dict:
    """What the tray shows for one /api/status - or for none (not running)."""
    if not s:
        return {"icon": "alert", "header": "Nishro Link isn't running",
                "tooltip": "Nishro Link isn't running", "sharing": None,
                "devices": [], "notify": False, "reachable": False}
    devs = s.get("devices") or []
    online = sum(1 for d in devs if d.get("online"))
    role = s.get("role")
    if s.get("setup"):
        icon, header = "alert", "Setup needed - open Nishro Link"
    elif not s.get("enabled"):
        icon, header = "paused", "Sharing is off"
    elif s.get("network_public") and not s.get("connected"):
        icon, header = "alert", "Windows blocks other devices - open Nishro Link"
    elif role == "alone":
        icon, header = "ok", "Ready - add a device to start"
    elif s.get("connected"):
        icon, header = "ok", f"Connected · {online} of {len(devs)} online"
    elif role == "hub":
        icon, header = "alert", "Waiting for the other devices"
    else:
        icon, header = "alert", f"Not connected to {s.get('group') or 'the hub'}"
    devices = [{"name": d.get("name", "?"), "online": bool(d.get("online")),
                "me": bool(d.get("me")), "hub": bool(d.get("hub"))} for d in devs]
    # Typing Bangla for the other keyboard: said in the tooltip, quietly -
    # never as a notification (the maintainer: "i dont want the
    # notification"), since it comes at every F12. A copy of files under
    # way says that instead, for as long as it takes.
    copying = files_now((s.get("files") or {}).get("now"))
    tooltip = f"Nishro Link - {header}"
    if s.get("bangla_here") and s.get("typing_bangla"):
        tooltip += " - typing Bangla (F12 for English)"
    if copying:
        tooltip = f"Nishro Link - {copy_label(copying)} ({copying['step']}%)"
    return {"icon": icon, "header": header, "tooltip": tooltip,
            "sharing": bool(s.get("enabled")), "devices": devices,
            "notify": bool(s.get("notify", True)), "reachable": True,
            "lite": s.get("mode") == "lite",
            "game": bool(s.get("game")),
            # Moving windows between computers (docs/moving-windows.md).
            "move_windows": bool(s.get("move_windows")),
            "windows_here": list(s.get("windows_here") or []),
            "windows_pick": bool(s.get("windows_pick")),
            "windows_away": list(s.get("windows_away") or []),
            "frame_in_front": s.get("frame_in_front"),
            # Which window "Move the current window to" means, so nobody has
            # to guess - the maintainer could not always tell which was
            # chosen. Put in by poll_once, which can see this computer.
            "current_window": s.get("current_window"),
            # Bangla for another computer's keyboard (bangla.py).
            "bangla_here": bool(s.get("bangla_here")),
            "typing_bangla": bool(s.get("typing_bangla")),
            # Why the last window could not be shown, if one could not.
            "window_trouble": s.get("window_trouble"),
            # Files over the clipboard: the copy crossing now, how the last
            # one ended.
            "files_now": copying,
            "files_last": (s.get("files") or {}).get("last")}


# A copy this big is worth saying has started: on a 2.4 GHz Wi-Fi it takes
# long enough that someone pasting at once would wonder where it is.
BIG_COPY = 20 * 1024 * 1024


def files_now(now) -> dict:
    """The copy crossing now, as the tray shows it - its progress only in
    quarters. Every change to what the tray shows rebuilds its menu, and a
    menu rebuilt every couple of seconds closes under the person reading it
    (on Linux)."""
    if not now:
        return None
    total = int(now.get("total") or 0)
    done = int(now.get("done") or 0)
    step = (done * 4 // total) * 25 if total else 0
    return {"way": now.get("way"), "who": now.get("who") or "another device",
            "total": total, "step": min(step, 75), "since": now.get("since"),
            "paste": bool(now.get("paste"))}


def copy_label(c: dict) -> str:
    return (f"receiving files from {c['who']}" if c["way"] == "in"
            else f"sending files to {c['who']}")


def current_window():
    """The window the menu would move: the one in front that can be moved,
    and not one of Nishro Link's own.

    Asked of THIS computer, not of the service. The tray runs in the
    person's session, where the windows are; asking the service means
    starting a helper process over loopback, which is far too much to do
    every two seconds just to put a name in a menu.

    Windows only so far - on GNOME one program may not see another's
    windows, the same wall that stops a window being hidden there.
    """
    if sys.platform != "win32":
        return None
    try:
        from . import window_win
        # The window really in front - and if THAT cannot be moved (a frame
        # showing another computer's window, one of Nishro Link's own),
        # nothing: the first window down the stack that could be moved was
        # offered before, which was the one underneath.
        hwnd, title = window_win.in_front(os.getpid())
        if hwnd:
            return {"which": str(window_win.handle(hwnd)),
                    "title": (title or "a window")[:80]}
    except Exception:
        return None                   # never worth a tray's life (P4)
    return None


def device_label(d: dict) -> str:
    name = d["name"] + ("  (hub)" if d["hub"] else "")
    if d["me"]:
        return f"{name}  ·  this device"
    # No round trip here: it changes every few seconds, and a menu that is
    # rebuilt that often closes under the person reading it (on Linux).
    return f"● {name}  ·  online" if d["online"] else f"○ {name}  ·  offline"


def menu(st: dict) -> list:
    """The menu, as data both systems' trays draw.

    Each item: {"kind": header|check|item|sep|sub, "label", "action",
    "enabled", "checked", "default", "items" (for sub)}."""
    live = st["reachable"]
    devices = [{"kind": "item", "label": device_label(d), "action": None,
                "enabled": False} for d in st["devices"]]
    if devices:
        devices.append({"kind": "sep"})
    devices.append({"kind": "item", "label": "Add a device…", "action": "add",
                    "enabled": live})
    copying = st.get("files_now")
    return [
        {"kind": "header", "label": st["header"], "action": None, "enabled": False},
    ] + ([{"kind": "item", "label": copy_label(copying).capitalize() + "…",
           "action": None, "enabled": False}] if copying else []) + [
        {"kind": "sep"},
        {"kind": "check", "label": "Sharing", "action": "sharing",
         "checked": bool(st["sharing"]), "enabled": live},
        {"kind": "item", "label": "Release input", "action": "release", "enabled": live},
        {"kind": "item", "label": "Reconnect", "action": "reconnect", "enabled": live},
        {"kind": "check", "label": "Lite mode", "action": "lite",
         "checked": bool(st.get("lite")), "enabled": live},
        {"kind": "check", "label": "Game mode", "action": "game",
         "checked": bool(st.get("game")), "enabled": live},
        {"kind": "sep"},
        {"kind": "sub", "label": "Devices", "items": devices, "enabled": True},
    ] + window_items(st) + [
        {"kind": "sep"},
        {"kind": "item", "label": "Open Nishro Link", "action": "open", "enabled": True,
         "default": True},
        {"kind": "item", "label": "Hide this icon", "action": "hide", "enabled": True},
        {"kind": "item", "label": "Quit Nishro Link", "action": "quit", "enabled": True},
    ]


def window_items(st: dict) -> list:
    """The menu's part for moving windows between computers, or nothing at
    all where the switch is off or this computer cannot do it.

    Nothing is shown rather than something greyed out: a person who has not
    turned the feature on should not be asked to wonder about it. The
    settings page is where it is switched on.
    """
    if not st.get("move_windows") or not st.get("windows_here"):
        return []
    live = st["reachable"]
    others = [d for d in st["devices"] if not d["me"] and d["online"]]
    away = st.get("windows_away") or []
    out = [{"kind": "sep"}]
    here = st.get("current_window")
    front = st.get("frame_in_front")
    if front and front.get("which") and not here:
        # A frame - another computer's window - is in front: back it goes,
        # the way it came (docs/moving-windows.md 9.3). No list of devices:
        # back always means to the computer the window belongs to.
        dev = front.get("device") or "its own computer"
        out.append({"kind": "item", "label": f"In front: {_named(front)} - from {dev}",
                    "action": None, "enabled": False})
        out.append({"kind": "item", "label": f"Send back to {dev}",
                    "action": f"sendback:{front['which']}", "enabled": live})
    elif "home" in st["windows_here"] and others and here:
        # The window is NAMED, because the menu moves whichever is in front
        # and that is not always the one the person has in mind.
        out.append({"kind": "item", "label": f"In front: {here['title']}",
                    "action": None, "enabled": False})
        # Always a list, even for one other computer: there will be more
        # than two, and the shape should not change when the third appears.
        out.append({"kind": "sub", "label": "Move the current window to",
                    "enabled": live,
                    "items": [{"kind": "item", "label": d["name"],
                               "action": f"window:{d['name']}",
                               "enabled": live} for d in others]})
    elif "home" in st["windows_here"] and others and st.get("windows_pick"):
        # GNOME: no program may see which window is in front, so the person
        # chooses it in GNOME's own dialog once the computer is chosen here.
        # "Show", not "move": it stays on this screen as well.
        out.append({"kind": "sub", "label": "Show a window on",
                    "enabled": live,
                    "items": [{"kind": "item", "label": d["name"],
                               "action": f"window:{d['name']}",
                               "enabled": live} for d in others]})
    if away:
        what = ("1 window is on another screen" if len(away) == 1
                else f"{len(away)} windows are on another screen")
        out.append({"kind": "item", "label": what, "action": None,
                    "enabled": False})
        # One at a time, by name (9.3, step 2.2): ours, from wherever they
        # are shown; and the frames shown here, back to their own computers.
        out.append({"kind": "sub", "label": "Bring one back", "enabled": live,
                    "items": [{"kind": "item", "label": _away_label(a),
                               "action": f"sendback:{a.get('which')}",
                               "enabled": live} for a in away if a.get("which")]})
        out.append({"kind": "item", "label": "Bring windows home",
                    "action": "windows-home", "enabled": live})
    return out if len(out) > 1 else []


def _named(w: dict) -> str:
    return (w.get("title") or "a window")[:60]


def _away_label(a: dict) -> str:
    """One window away, as the menu lists it: ours by where it is shown,
    another computer's by where it is from."""
    dev = a.get("device") or "another computer"
    return f"{_named(a)} - {'on' if a.get('ours') else 'from'} {dev}"


def changes(before: dict, after: dict) -> list:
    """(title, text) for each device that connected or dropped out since the
    last look. Nothing on the first look, or across the service coming and
    going - only the devices' own comings and goings."""
    if not (before and after and before["reachable"] and after["reachable"]):
        return []
    was = {d["name"]: d["online"] for d in before["devices"] if not d["me"]}
    out = []
    for d in after["devices"]:
        if d["me"] or d["name"] not in was or was[d["name"]] == d["online"]:
            continue
        if d["online"]:
            out.append(("Device connected", f"{d['name']} is connected."))
        else:
            out.append(("Device disconnected", f"{d['name']} is no longer connected."))
    # F12 on another computer's keyboard is NOT said here: a notification at
    # every switch was too much (the maintainer, 2026-10-19). The tooltip
    # says it quietly, and what is typed shows which it is.
    return out


def file_changes(before: dict, after: dict) -> list:
    """(title, text) for files that started, arrived or failed to arrive
    here since the last look. Not behind the setting for devices coming and
    going: these answer something the person did - a copy - not something
    that happened to them. Never for files a paste brought: the paste shows
    them coming, and the sign by the pointer says "Pasted from ..." or "Not
    pasted" (the maintainer, of a notice that files arrived: "I don't want
    that") - except what could not come, which nothing else tells."""
    if not (before and after and before["reachable"] and after["reachable"]):
        return []
    out = []
    now, was = after.get("files_now"), before.get("files_now")
    if (now and now["way"] == "in" and not now.get("paste") and now["total"] >= BIG_COPY
            and not (was and was["since"] == now["since"] and was["total"] >= BIG_COPY)):
        out.append(("Copying files", f"{_size(now['total'])} from {now['who']} - "
                                     f"ready to paste when it is done."))
    last, seen = after.get("files_last"), before.get("files_last")
    if last and last.get("way") == "in" and (not seen or seen.get("id") != last.get("id")):
        who = last.get("who") or "another device"
        n, left_n = last.get("items") or 0, last.get("left_n") or 0
        left = ""
        if left_n:
            names = ", ".join((last.get("left") or [])[:3])
            left = (f"{left_n} could not come: {names}{', ...' if left_n > 3 else ''}. "
                    f"Links, and folders {who}'s Nishro Link may not read, are "
                    f"left out.")
        if last.get("paste"):
            if last.get("ok") and left_n:
                out.append(("Not all of the files came", f"From {who}, {left}"))
        elif last.get("ok"):
            if left_n:
                out.append(("Files are here, not all of them",
                            f"{n} item{'' if n == 1 else 's'} from {who} - but {left}"))
            else:
                out.append(("Files are here",
                            f"{n} item{'' if n == 1 else 's'} from {who}: paste them in any "
                            f"folder. They are also in Nishro Link Files, on the Desktop."))
        else:
            out.append(("Files did not arrive", f"From {who}: {last.get('why')}"))
    return out


def _size(n: int) -> str:
    from .files import _size as size
    return size(n)


# --------------------------------------------------------------------- the tray
class Tray:
    """Keeps a tray `ui` in step with the service, and does what it is asked.

    `ui` draws: show(state, menu), notify(title, text), quit() - all safe from
    any thread - and calls back on_action(name) for a click."""

    def __init__(self, find_api, ui, open_command):
        self.find_api = find_api          # () -> an API, or None: found afresh
        self.api = None                   # after a restart of the service
        self.ui = ui
        self.open_command = list(open_command)
        self.st = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.born = time.time()          # a Quit after this closes this tray
        # Which window the menu would move. Looked for HERE, not asked of
        # the service: the tray runs where the windows are. An attribute so
        # a test can answer for it without a real window on a real screen.
        self.look_for_window = current_window

    def poll_once(self) -> None:
        from . import service
        if service.quit_asked_since(self.born):     # Quit, from a window
            self._stop.set()
            self.ui.quit()
            return
        with self._lock:
            s = None
            for _ in range(2):            # the service may have restarted
                if self.api is None:
                    self.api = self.find_api()
                if self.api is None:
                    break
                try:
                    s = self.api.status()
                    break
                except Exception:
                    self.api = None
            if s is not None:
                s = dict(s, current_window=self.look_for_window())
            st = state(s)
            if self.st is not None and st["notify"]:
                for title, text in changes(self.st, st):
                    self.ui.notify(title, text)
            if self.st is not None:
                for title, text in file_changes(self.st, st):
                    self.ui.notify(title, text)
            if st != self.st:
                self.st = st
                self.ui.show(st, menu(st))

    def loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception:
                pass                       # a tray must never die of a hiccup
            self._stop.wait(POLL_S)

    def act(self, action) -> None:
        try:
            api = self.api
            if action in ("sharing", "release", "reconnect", "lite", "game") and api is None:
                return
            if action == "sharing":
                on = not (self.st or {}).get("sharing")
                api.command("/api/enable" if on else "/api/disable", {})
            elif action == "release":
                api.command("/api/release", {})
            elif action == "reconnect":
                api.command("/api/reconnect", {})
            elif action == "game":
                api.command("/api/game", {"on": not (self.st or {}).get("game")})
            elif action == "lite":
                lite = (self.st or {}).get("lite")
                got = api.command("/api/config",
                                  {"mode": "full" if lite else "lite"}) or {}
                if got.get("error"):
                    self.ui.notify("Nishro Link", got["error"])
            elif action == "open":
                spawn(self.open_command)
            elif action == "add":
                spawn(self.open_command + ["--add"])
            elif action == "hide":
                self._stop.set()
                self.ui.quit()
                return
            elif action == "quit":
                threading.Thread(target=self._quit, daemon=True).start()
                return
            elif action == "windows-home":
                if api is None:
                    return
                got = api.command("/api/window/home", {}) or {}
                how_many = got.get("brought_home") or 0
                if how_many:
                    self.ui.notify("Nishro Link",
                                   f"{how_many} window(s) are back on this "
                                   f"computer.")
            elif str(action).startswith("sendback:"):
                if api is None:
                    return
                got = api.command("/api/window/home",
                                  {"which": str(action)[len("sendback:"):]}) or {}
                if not got.get("brought_home"):
                    self.ui.notify("Nishro Link",
                                   "That window is no longer on another screen.")
            elif str(action).startswith("window:"):
                if api is None:
                    return
                threading.Thread(target=self._move_a_window,
                                 args=(str(action)[len("window:"):],),
                                 daemon=True).start()
                return
        except Exception as e:
            self.ui.notify("Nishro Link", f"That didn't work: {e}")
        threading.Thread(target=self.poll_once, daemon=True).start()

    def _move_a_window(self, device: str) -> None:
        """Send the window in front to `device`, and say what REALLY happened.

        The one in front, not one picked from a list: a tray menu cannot ask
        - on Linux it is rebuilt as things change and would close under the
        person reading it - and "the window I am looking at" is what anyone
        means by this.

        Asking is not arriving. /api/window/move answers as soon as the
        request is on its way, and on a hub it has only asked the other
        computer to dial in - so this used to announce "Notepad is now on
        aio" the instant it was clicked. The maintainer saw exactly that
        while the window never appeared: the other computer had refused and
        closed the channel a second later. Nothing is claimed now until the
        service says the window really is over there.
        """
        which, name = self._what_to_move()
        if which is None:
            return                        # already said why
        picking = which.startswith("pick")
        try:
            got = self.api.command("/api/window/move",
                                   {"which": which, "device": device}) or {}
        except Exception as e:
            self.ui.notify("Nishro Link", f"Could not send that window: {e}")
            return
        if got.get("error"):
            self.ui.notify("Nishro Link", got["error"])
            return
        if picking:
            self.ui.notify("Nishro Link",
                           f"Choose the window to show on {device}, in the "
                           f"dialog that opens.")
        if self._arrived(which, device, PICK_WAIT_S if picking else None):
            self.ui.notify("Nishro Link",
                           f"The window is now on {device}, and still here "
                           f"too." if picking else f"{name} is now on {device}.")
            return
        self.ui.notify("Nishro Link", self._why_not(device, name, which))

    def _what_to_move(self):
        """(which, name), or (None, None) having said why not."""
        if (self.st or {}).get("windows_pick"):
            # GNOME's dialog will choose. A name of its own for each request,
            # so two windows shown at once are not taken for one.
            import secrets
            return f"pick-{secrets.token_hex(4)}", "The window"
        here = (self.st or {}).get("current_window")
        if here and here.get("which"):
            return str(here["which"]), (here.get("title") or "The window")[:60]
        # No window seen from here - on Linux the tray cannot look - so ask
        # the part of Nishro Link that can.
        try:
            windows = (self.api.command("/api/windows", {})
                       or {}).get("windows") or []
        except Exception as e:
            self.ui.notify("Nishro Link", f"Could not look for windows: {e}")
            return None, None
        if not windows:
            self.ui.notify("Nishro Link",
                           "No window on this computer can be moved just now.")
            return None, None
        first = windows[0]
        return (str(first.get("which")),
                (first.get("title") or "The window")[:60])

    def _arrived(self, which: str, device: str, wait: float = None) -> bool:
        """Wait, briefly, for the service to say the window is over there."""
        end = time.monotonic() + (WINDOW_WAIT_S if wait is None else wait)
        while time.monotonic() < end:
            for away in (self._fresh() or {}).get("windows_away") or []:
                key = str(away.get("which") or "")
                if key.endswith(f":{which}") and away.get("device") == device:
                    return True
            time.sleep(WINDOW_POLL_S)
        return False

    def _fresh(self):
        try:
            return self.api.status() if self.api else None
        except Exception:
            return None

    def _why_not(self, device: str, name: str, which: str) -> str:
        """What to tell the person when the window did not go.

        The other computer's own reason if it gave one - "nobody is signed in
        on aio" is worth far more than "it did not work".
        """
        trouble = (self._fresh() or {}).get("window_trouble") or {}
        why = trouble.get("why")
        if why and (not trouble.get("device") or trouble["device"] == device):
            return f"{name} could not be shown on {device}: {why}"
        return (f"{name} could not be shown on {device}. "
                f"Activity on both computers says why.")

    def _quit(self) -> None:
        """Quit Nishro Link: the service stops, then this tray goes - and this
        person's windows, which see the same note (service.quit_everything)."""
        from . import service
        r = service.quit_everything()
        if not r.get("ok"):
            self.ui.notify("Nishro Link", f"Could not quit: {r.get('error')}")
            return
        self._stop.set()
        self.ui.quit()

    def stop(self) -> None:
        self._stop.set()


# ------------------------------------------------------------------ helpers
def spawn(cmd) -> None:
    """Start a program and let it go: it outlives the tray - and the tray, the
    window that started it.

    As its own instance. A one-file Windows build (PyInstaller) unpacks itself
    to a temporary folder, and a copy it starts reuses that folder instead of
    unpacking its own - a folder deleted when the first copy exits. Seen when
    the build was one file: closing the window gutted the tray it had started
    (1,002 files down to 19, Tk's among them), so the tray's Open Nishro Link
    could no longer open one. The build is a folder now; this stays, as it
    costs nothing: PYINSTALLER_RESET_ENVIRONMENT makes such a copy unpack for
    itself, and anywhere else it means nothing."""
    kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
          "stderr": subprocess.DEVNULL, "close_fds": True,
          "env": dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")}
    if sys.platform == "win32":
        kw["creationflags"] = 0x00000008 | 0x00000200   # DETACHED, NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(list(cmd), **kw)


def start_in_background(open_command) -> None:
    """Make sure this person's tray is running - the window calls this, so a
    tray hidden or never started (a fresh install) comes back. A second tray
    finds the first and exits at once."""
    try:
        spawn(list(open_command) + ["--tray"])
    except OSError:
        pass


class _Only:
    """One tray per person, per session."""

    def __init__(self):
        self._h = None

    def acquire(self) -> bool:
        if sys.platform == "win32":
            import ctypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateMutexW.restype = ctypes.c_void_p
            self._h = k.CreateMutexW(None, False, "Local\\NishroLinkTray")
            return ctypes.get_last_error() != 183          # ALREADY_EXISTS
        import fcntl
        base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/nishro-link-{os.getuid()}"
        os.makedirs(base, exist_ok=True)
        self._h = open(os.path.join(base, "nishro-link-tray.lock"), "w")
        try:
            fcntl.flock(self._h, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


def run(log=print) -> int:
    """`nishro-link --tray`: show the tray icon until logout or 'Hide'."""
    from . import autostart, service
    only = _Only()
    if not only.acquire():
        return 0                            # already showing

    def find_api():
        try:
            found = service.find()
        except PermissionError:
            return None
        return service.RemoteAPI(*found, timeout=5.0) if found else None

    if sys.platform == "win32":
        from . import tray_win
        ui = tray_win.make(log)
    else:
        from . import tray_linux
        ui = tray_linux.make(log)
    if ui is None:
        return 0                            # no tray on this desktop: said why
    tray = Tray(find_api, ui, autostart.launcher())
    ui.on_action = tray.act
    tray.poll_once()
    threading.Thread(target=tray.loop, daemon=True).start()
    try:
        ui.run()
    finally:
        tray.stop()
    time.sleep(0.1)
    return 0
