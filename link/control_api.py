"""A localhost web UI for configuring, starting and stopping the link.

Served by the link process itself, on 127.0.0.1 only. Chosen over a native tray
because it is the same code on Windows and on Wayland, needs no GUI toolkit and
no extra dependency, and survives being packed by PyInstaller.

WHY IT IS TOKEN-PROTECTED. This API can change the shared PIN, turn input
capture on, and hand this machine's keyboard to another computer. Binding to
loopback keeps the network out, but it does NOT keep out a web page you happen to
have open: any site can POST to http://127.0.0.1:8771 from your browser. So every
/api/ call needs a token minted at startup and baked into the page we serve.
A random token is not in a page nobody else can read.

"Stop" means stop LINKING, not stop the process. Killing the process would take
the UI down with it, and then there would be nothing left to start it from.
"""
from __future__ import annotations

import collections
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import access, autostart, config, features, files, pairing, runtime
# This computer's addresses, the default route's first - asked as discovery
# asks, not of the computer's name only, which on Debian and Ubuntu is
# 127.0.1.1. Its own name here, so the docs' screenshots can show a made-up one.
from .discovery import local_ipv4s as my_addresses

MAX_BODY = 64 * 1024     # every real command is a few hundred bytes


class ControlAPI:
    def __init__(self, node, cfg: dict, log, cfg_path=None, port: int = 8771):
        self.node = node                 # the Node, for status and enable/disable
        self.cfg = cfg
        self.log = log
        self.cfg_path = cfg_path
        self.port = int(port)
        self.token = secrets.token_urlsafe(16)
        self._srv = None
        # The hub's arrangement can change from either window now - the peer's
        # arrives over the wire - so saving it hangs off the node, not off the
        # one HTTP handler that used to be the only way in.
        node.on_placement = self._persist_placement
        node.on_paired = self._persist_peer
        node.on_devices = self._device_event
        node.on_event = self._on_event
        node.on_invited = self._on_invited
        node.on_removed = self._on_removed
        node.removed_ids = set(cfg.get("removed") or [])
        node.on_rename = self._on_renamed_by_hub
        node.on_manage = self._on_manage
        node.on_policy = self._on_policy
        node.core.find_on_shake = bool(cfg.get("find_on_shake", True))
        self._features_changed()
        # What the hub remembers of each device, for a rename or a return.
        for d in cfg.get("devices") or []:
            if d.get("id") and d.get("name"):
                node.names_by_id[d["id"]] = d["name"]
                if d.get("rename_to"):
                    node.pending_names[d["id"]] = d["rename_to"]
            if d.get("name") and d.get("version"):
                node.versions[d["name"]] = d["version"]
        node.core.devices = self._roster_view()
        # Things that happened, for the window to show as notices: who joined,
        # who was refused and why. Numbered, so each is shown once.
        self.events = collections.deque(maxlen=40)
        self._event_seq = 0
        self._inviting = False
        # Set by check_firewall(): [] clear, a list of rules if blocked, None if
        # it could not be checked (never shown as a problem).
        self.firewall_blocked = None
        # Set by check_network(): the networks Windows calls Public, where its
        # firewall keeps other devices out. None: not checked, or cannot be.
        self.network_public = None
        self._halt = threading.Event()
        # Linux device access, from access.check(); None or ok means nothing
        # to do. Set by the program at startup.
        self.setup = None
        self.service = False      # running as the system service (service.py)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> bool:
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            # Keep-alive is worse than useless here. The UI polls about once a
            # second over loopback, where a fresh connection costs nothing - but
            # a kept-alive one parks a thread in readline() with no timeout,
            # waiting for a request that never comes. Across a long session that
            # is an unbounded pile of stuck threads.
            timeout = 10

            def log_message(self, *a):
                pass                     # one line per poll would drown the real log

            def handle_one_request(self):
                super().handle_one_request()
                self.close_connection = True

            def _send(self, code, body: bytes, ctype="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                # This page must never be framed or cached by anything.
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def _authorised(self, q) -> bool:
                given = (q.get("t", [""])[0]
                         or self.headers.get("X-Nishro-Token", ""))
                return secrets.compare_digest(given, api.token)

            def do_GET(self):
                u = urlsplit(self.path)
                q = parse_qs(u.query)
                if u.path == "/":
                    if api.service and not self._authorised(q):
                        # The service runs as root and its controls include the
                        # group's password: the page hands its token only to
                        # someone who already has it (service.py).
                        return self._send(403, b'{"error":"bad token"}')
                    page = PAGE.replace("__TOKEN__", api.token)
                    return self._send(200, page.encode("utf-8"),
                                      "text/html; charset=utf-8")
                if not self._authorised(q):
                    return self._send(403, b'{"error":"bad token"}')
                if u.path == "/api/status":
                    return self._send(200, json.dumps(api.status()).encode())
                self._send(404, b'{"error":"no such thing"}')

            def do_POST(self):
                u = urlsplit(self.path)
                q = parse_qs(u.query)
                # Read the body BEFORE deciding anything. Answering and closing
                # with it still unread makes Windows reset the connection rather
                # than close it, and the reset can destroy the answer in flight:
                # a refused request then reached the client as WinError 10053
                # instead of a 403. Found as a test failing ~1 run in 25.
                try:
                    n = max(0, int(self.headers.get("Content-Length") or 0))
                except ValueError:
                    return self._send(400, b'{"error":"bad content-length"}')
                if n > MAX_BODY:
                    return self._send(413, b'{"error":"request too large"}')
                raw = self.rfile.read(n) if n else b""
                if not self._authorised(q):
                    return self._send(403, b'{"error":"bad token"}')
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._send(400, b'{"error":"bad json"}')
                try:
                    out = api.command(u.path, body)
                except Exception as e:
                    return self._send(500, json.dumps({"error": repr(e)}).encode())
                if out is None:
                    return self._send(404, b'{"error":"no such command"}')
                self._send(200, json.dumps(out).encode())

        class Server(ThreadingHTTPServer):
            # http.server turns SO_REUSEADDR on for everyone. On Windows that
            # lets a second copy bind 8771 on top of the first, and the window
            # then polled a DIFFERENT node than the one whose URL it showed.
            # Turning it off outright fixed Windows and broke Linux, where the
            # same flag is what allows a restart over TIME_WAIT. runtime.
            # exclusive() sets whichever one this platform needs.
            allow_reuse_address = False

            def server_bind(self):
                runtime.exclusive(self.socket)
                super().server_bind()

        wanted, last = self.port, None
        for port in range(wanted, wanted + 10):
            try:
                self._srv = Server(("127.0.0.1", port), Handler)
            except OSError as e:
                last = e
                continue
            self.port = port
            if port != wanted:
                self.log(f"control UI: port {wanted} is taken, using {port} "
                         f"(another Nishro Link is probably running)")
            break
        else:
            self.log(f"control UI not available on port {wanted}: {last}")
            return False
        self._srv.daemon_threads = True
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        return True

    def stop(self) -> None:
        self._halt.set()
        if not self._srv:
            return
        try:
            self._srv.shutdown()        # stops serve_forever
        except Exception:
            pass
        try:
            # ...but shutdown() does NOT close the listening socket, so without
            # this the port stays held until the process exits. That leaks a port
            # per restart and makes tests that bind fresh ports flaky.
            self._srv.server_close()
        except Exception:
            pass
        self._srv = None

    # ------------------------------------------------------------ the data
    def role(self) -> str:
        """alone: a group of one. hub: others connect to it. member: it
        connects to a hub."""
        n = self.node
        if not n.core.is_hub:
            return "member"
        return "hub" if n.members() else "alone"

    def group(self):
        n = self.node
        return n.core.node if n.core.is_hub else (n.trusted_peer or n.peer_name)

    def status(self) -> dict:
        n, core = self.node, self.node.core
        lay = core.layout
        return {
            "role": self.role(),
            "group": self.group(),
            "members": n.members(),
            "dial": dict(n.dial),
            "adding": dict(n.adding),
            "blocked": n.blocked,
            # Whether this device can rename, remove or set the rights of the
            # others: the hub itself, or a member while the hub is reachable.
            "can_manage": bool(n.core.is_hub or n.connected()),
            "events": list(self.events),
            "node": core.node,
            "device_id": n.device_id,
            "peer": n.peer_name,
            "peer_id": n.peer_id,
            "hub": bool(core.is_hub),
            "side": self.cfg.get("side"),
            "peer_addr": self.cfg.get("peer_addr"),
            "port": self.cfg.get("port"),
            "pin_set": bool(self.cfg.get("pin")),
            "paired": self.node.paired(),
            "addresses": my_addresses(),
            "trusted_peer": n.trusted_peer,
            "encrypted": True,       # every link: secure.py
            "find_on_shake": bool(self.node.core.find_on_shake),
            # Game mode (game.py): the group's switch, and whether a game
            # holds the pointer now - here, or where this computer drives it.
            "game": bool(core.game),
            "game_held": bool(core.held_here or core.game_held_there()),
            "notify": bool(self.cfg.get("notify", True)),
            "move_windows": bool(self.node.move_windows),
            # Full or Lite, and that mode's switches (features.py).
            "mode": features.mode(self.cfg),
            "features": features.switches(self.cfg),
            # Bangla for another computer's keyboard (bangla.py): whether it
            # is on offer here at all, and whether F12 has switched it on.
            "bangla_here": bool(self._bangla_here()),
            "bangla_phonetic": bool(self.cfg.get("bangla_phonetic", True)),
            "typing_bangla": bool(getattr(self.node, "typing_bangla", False)),
            # What this computer can actually do with windows, so the
            # settings page can say why the switch will not help here.
            "windows_here": sorted(self.node.window_sides),
            # Whether a window to move is chosen in the desktop's own dialog
            # (GNOME) rather than being the one in front: the tray then offers
            # "Show a window on" without naming a window.
            "windows_pick": bool(getattr(self.node, "window_pick", False)),
            # Why the last window could not be shown, if one could not, so
            # the tray can say that rather than claiming it went.
            "window_trouble": self.node.window_trouble,
            # Files over the clipboard: what is crossing now, how the last
            # copy ended (the tray says when files arrive or fail).
            "files": {"now": dict(self.node.files_now) if self.node.files_now else None,
                      "last": self.node.files_last},
            "windows_away": [
                {"which": key, "device": s.get("who"), "ours": bool(s.get("mine")),
                 "title": s.get("title") or ""}
                for key, s in sorted(self.node.windows_away.items())],
            # The frame here that has the keyboard, so the tray can offer to
            # send that window back (docs/moving-windows.md 9.5).
            "frame_in_front": self._frame_in_front(),
            "firewall_blocked": self.firewall_blocked or [],
            "network_public": self.network_public or [],
            "setup": self.setup if self.setup and not self.setup.get("ok") else None,
            "autostart": self._autostart_state(),
            "service": bool(self.service),
            "policy": dict(core.policy),
            "enabled": bool(n.enabled),
            "connected": n.ch is not None,
            "holder": core.baton.holder,
            "holds": core.holds(),
            "epoch": core.epoch,
            "cursor": {"screen": core.cursor.screen,
                       "x": core.cursor.x, "y": core.cursor.y,
                       "remote": core.cursor_is_remote()},
            "suppress": {"mouse": core.suppress_mouse(),
                         "keyboard": core.suppress_keyboard()},
            "rtt_ms": round(n.rtt_ms, 2) if n.rtt_ms else None,
            "dropped": n.link_stats()[0],
            "queue": n.link_stats()[1],
            "placement": core.placement,
            "devices": self.devices(),
            "peers": n.peers(),
            "problems": lay.problems(),
            "screens": [{"name": s, "w": lay.get(s).w, "h": lay.get(s).h,
                         "x": lay.get(s).x, "y": lay.get(s).y,
                         "parts": [list(p) for p in lay.get(s).parts],
                         "owner": lay.get(s).owner, "mine": lay.is_local(s)}
                        for s in lay.names()],
            "log": list(getattr(self.log, "tail", []))[-60:],
        }

    def command(self, path: str, body: dict):
        if path == "/api/enable":
            self.node.set_enabled(True)
            self.log("sharing turned on")
            return {"ok": True, "enabled": True}
        if path == "/api/disable":
            self.node.set_enabled(False)
            self.log("sharing turned off - local input only, the group is kept")
            return {"ok": True, "enabled": False}
        if path == "/api/release":
            # The failsafe, as a button. Someone whose mouse has just stopped
            # working should not have to remember a key combination.
            self.node._act(self.node.core.local_failsafe)
            return {"ok": True}
        if path == "/api/reconnect":
            # Every link made again, both ends' paste helpers fresh (Node.reconnect).
            return {"ok": True, "links": self.node.reconnect()}
        if path == "/api/pair":
            return self._pair(body)
        if path == "/api/join":
            return self._join(body)
        if path == "/api/invite":
            return self._invite(body)
        if path == "/api/leave":
            return self._leave()
        if path == "/api/remove":
            return self._remove(str(body.get("name") or ""))
        if path == "/api/rename":
            return self._rename(body)
        if path == "/api/rights":
            return self._rights(body)
        if path == "/api/forget":
            return self._forget()
        if path == "/api/device/forget":
            return self._remove(str(body.get("name") or ""))
        if path == "/api/setup":
            return self._setup()
        if path == "/api/autostart":
            return self._autostart(bool(body.get("on")))
        if path == "/api/firewall":
            return self._firewall()
        if path == "/api/network":
            self.check_network()                 # the window changed it: look again
            return {"network_public": self.network_public or []}
        if path == "/api/discover":
            return self._discover()
        if path == "/api/password":
            return self._password(bool(body.get("new")))
        if path == "/api/placement":
            return self._place(body.get("boxes") or [])
        if path == "/api/game":
            # Game mode, for the whole group: the window's switch, the tray's.
            self.node.set_game(bool(body.get("on")))
            return {"ok": True, "game": bool(self.node.core.game)}
        if path == "/api/find":
            # Show where the pointer is, on whichever machine it is on.
            self.node._act(self.node.core.find)
            return {"ok": True}
        if path == "/api/window/move":
            # Show one of this computer's windows on another's screen.
            which, device = body.get("which"), body.get("device")
            if which is None or not device:
                return {"error": "which window, and on which device?"}
            why = self.node.move_window_to(str(device), which)
            if why:
                return {"error": why}
            self.log(f"showing a window on {device}")
            return {"ok": True}
        if path == "/api/window/home" and body.get("which"):
            # One window back where it belongs - the rest stay (9.3).
            back = self.node.bring_window_home(str(body["which"]))
            if back:
                self.log(f"sent one window back where it belongs ({body['which']})")
            return {"ok": True, "brought_home": 1 if back else 0}
        if path == "/api/window/home":
            how_many = self.node.bring_windows_home(body.get("device"))
            if how_many:
                self.log(f"brought {how_many} window(s) back to this computer")
            return {"ok": True, "brought_home": how_many}
        if path == "/api/windows":
            # What could be moved from here, for the tray's menu.
            return {"windows": self._movable_windows()}
        if path == "/api/config":
            return self._configure(body)
        if path == "/api/quit":
            self.log("quit requested from the control UI")
            self.node.stop()
            return {"ok": True}
        return None

    def _pair(self, body: dict) -> dict:
        """Pair with another device, and connect straight away.

        Two modes, which is the whole of the decision a person has to make:

          wait  - this device shows its own details and waits to be dialled
          dial  - this device is given the other one's details and calls it

        Applied live. A pairing flow that ended in "now restart the program"
        would not be a pairing flow.
        """
        mode = str(body.get("mode") or "").lower()
        if mode not in ("wait", "dial"):
            return {"error": "mode must be 'wait' or 'dial'"}
        if mode == "dial" and self.node.members():
            # Joining another group would strand this one's devices.
            return {"error": ("this device has its own group - add the other "
                              "device from here instead")}
        if mode == "wait" and not body.get("pin"):
            # The waiting side does not choose: it uses the password it is
            # already showing, or makes one. See pairing.py for why.
            pin = self.cfg.get("pin") or pairing.new_password()
            if pairing.problem(pin):
                pin = pairing.new_password()      # an old short one: replace it
        else:
            # Kept as it reads - words with dashes - and normalised where the
            # key is made (Node, pairing.key), so the window can show it back.
            pin = pairing.display(body.get("pin"))
            bad = pairing.problem(pin)
            if bad:
                return {"error": bad}
        port = self.cfg.get("port") or 8770
        if body.get("port"):
            try:
                port = int(body["port"])
            except (TypeError, ValueError):
                return {"error": f"port must be a number, not {body['port']!r}"}
            if not 1 <= port <= 65535:
                return {"error": f"{port} is not a usable port number"}

        # A NAME, normally. An address is accepted too, for a network that
        # drops the search - but it is the fallback, not the question.
        name = str(body.get("peer") or "").strip()
        addr = str(body.get("peer_addr") or "").strip()
        if mode == "dial" and not (name or addr):
            return {"error": "enter the other device's name"}
        if mode == "dial" and name and name.casefold() == self.node.core.node.casefold():
            return {"error": f"'{name}' is this device - enter the other one's name"}

        hub = (mode == "wait")
        if hub:
            self.cfg.update(hub=True, pin=pin, port=port, peer_addr=None,
                            peer_id=None)
        else:
            # A new pairing starts clean: the ID and address of whatever was
            # paired before belong to a different device.
            self.cfg.update(hub=False, pin=pin, port=port, peer=name or None,
                            peer_id=None, peer_addr=addr or None)
        where = config.save(self.cfg, self.cfg_path)

        if hub:
            self.node.reconfigure(hub=True, peer_addr=None, peer_name=None,
                                  peer_id=None, port=port, pin=pin)
        else:
            self.node.reconfigure(hub=False, peer_addr=addr or None,
                                  peer_name=name or None, peer_id=None,
                                  port=port, pin=pin, joining=True)
            with self.node._lock:
                self.node.core.alone()     # the new group's desk arrives with it
        self.node.set_enabled(True)
        self.log("paired: this device will "
                 + ("wait for a connection" if hub
                    else f"connect to {name or addr}") + f" on port {port}")
        out = {"ok": True, "saved_to": str(where), "mode": mode,
               "waiting": hub, "port": port, "name": self.node.core.node}
        if hub:
            out["pin"] = pin          # shown, to be read out to the other device
        return out

    def _password(self, new: bool) -> dict:
        """The password this device shows, making one if there is none. `new`
        replaces it: the hub hands the new one to every device connected now,
        and one that is switched off will be asked for it when it comes back."""
        if new and not self.node.core.is_hub:
            return {"error": f"only {self.group() or 'the hub'} can change the "
                             f"group's password"}
        pin = self.cfg.get("pin")
        if new or not pin or pairing.problem(pin):
            pin = pairing.new_password()
            self.cfg["pin"] = pin
            config.save(self.cfg, self.cfg_path)
            told = self.node.rekey(pin)
            if new:
                self.log(f"new password made - given to {told} connected "
                         f"device{'s' if told != 1 else ''}")
        return {"pin": pairing.display(pin), "name": self.node.core.node}

    # ---------------------------------------------------- adding and leaving
    def _invite(self, body: dict) -> dict:
        """Add a device that is on its own, with the password it shows. Runs in
        the background; the window follows status()["invite"]."""
        name = str(body.get("name") or "").strip()
        pin = pairing.normalise(body.get("pin"))
        if not name:
            return {"error": "which device?"}
        if name.casefold() == self.node.core.node.casefold():
            return {"error": f"'{name}' is this device"}
        bad = pairing.problem(pin)
        if bad:
            return {"error": bad}
        if self._inviting:
            return {"error": "already adding a device - one at a time"}
        self._inviting = True
        self.node.set_enabled(True)          # it will be connecting to us

        def run():
            try:
                self.node.invite(name, pin, addr=body.get("addr") or None,
                                 port=body.get("port") or None)
            except Exception as e:
                self.node.adding = {"mode": "invite", "phase": "failed",
                                    "reason": "error", "detail": repr(e),
                                    "target": name}
            finally:
                self._inviting = False
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "started": True}

    def _join(self, body: dict) -> dict:
        """Join another device's group, with the password it shows. The password
        is checked with its hub FIRST: a wrong one changes nothing here. Runs in
        the background; the window follows status()["adding"]."""
        name = str(body.get("name") or "").strip()
        pin = pairing.display(body.get("pin"))
        addr = str(body.get("addr") or "").strip() or None
        if not name and not addr:
            return {"error": "which device?"}
        if name and name.casefold() == self.node.core.node.casefold():
            return {"error": f"'{name}' is this device"}
        bad = pairing.problem(pin)
        if bad:
            return {"error": bad}
        if self.node.members():
            return {"error": ("this device has its own group - add the other "
                              "device from here instead")}
        if self._inviting:
            return {"error": "already adding a device - one at a time"}
        self._inviting = True

        def run():
            n = self.node
            try:
                r = n.probe(name or addr, pin, addr=addr,
                            port=body.get("port") or None)
                if not r["ok"]:
                    return
                was = self.group() if not n.core.is_hub else None
                self.cfg.update(hub=False, pin=pin, peer=r["hub"],
                                peer_id=r["hub_id"], peer_addr=r["addr"],
                                port=r["port"], devices=[], placement=None,
                                removed=[])
                config.save(self.cfg, self.cfg_path)
                if was and was != r["hub"]:
                    n.leave()                 # tell the old group
                n.reconfigure(hub=False, peer_addr=r["addr"], peer_name=r["hub"],
                              peer_id=r["hub_id"], port=r["port"], pin=pin,
                              joining=True)
                with n._lock:
                    n.core.alone()
                n.set_enabled(True)
                self.log(f"joining {r['hub']}'s group")
                n.adding = dict(n.adding, phase="joining")
                end = time.monotonic() + 15
                while time.monotonic() < end:
                    if n.dial.get("phase") == "connected":
                        n.adding = dict(n.adding, phase="connected")
                        return
                    if n.dial.get("phase") == "failed":
                        break
                    time.sleep(0.1)
                n.adding = dict(n.adding, phase="failed",
                                reason=n.dial.get("reason") or "timeout",
                                detail=n.dial.get("detail"))
            except Exception as e:
                n.adding = {"mode": "join", "phase": "failed", "reason": "error",
                            "detail": repr(e), "target": name}
            finally:
                self._inviting = False
        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "started": True}

    def _leave(self) -> dict:
        if self.node.core.is_hub:
            return {"error": "this device is the hub - remove the other devices "
                             "instead"}
        group = self.group()
        self.node.leave()
        self._go_alone(f"left {group}'s group")
        return {"ok": True}

    def _remove(self, name: str) -> dict:
        if not name:
            return {"error": "which device?"}
        n = self.node
        if name == n.core.node:
            if n.core.is_hub:
                return {"error": "the hub keeps the group and can't be removed"}
            return self._leave()
        if not n.core.is_hub:
            if name == self.group():
                return {"error": "the hub keeps the group and can't be removed"}
            return n.request("remove", name=name)
        dev = next((d for d in self.cfg.get("devices") or []
                    if d.get("name") == name), {})
        err = self.node.remove(name)
        if err:
            return {"error": err}
        if dev.get("id"):
            removed = set(self.cfg.get("removed") or [])
            removed.add(dev["id"])
            self.cfg["removed"] = sorted(removed)
            self.node.removed_ids.add(dev["id"])
        self.cfg["devices"] = [d for d in self.cfg.get("devices") or []
                               if d.get("name") != name]
        config.save(self.cfg, self.cfg_path)
        self.node.core.devices = self._roster_view()
        self.log(f"{name} removed from the group")
        return {"ok": True}

    def _rename_check(self, target: str, new: str):
        """(the new name tidied, or None; why not, or None)."""
        n = self.node
        new = " ".join(str(new or "").split())
        bad = name_problem(new)
        if bad:
            return None, bad
        taken = {x.casefold() for x in n.core.layout.owners()} | \
            {str(d.get("name")).casefold() for d in self.cfg.get("devices") or []
             if d.get("name")}
        taken.discard(target.casefold())
        if new.casefold() in taken:
            return None, f"there is already a device called {new} in this group"
        return new, None

    def _rename(self, body: dict) -> dict:
        """Rename this device (live), or another one - from the hub directly,
        from a member by asking the hub."""
        n = self.node
        target = str(body.get("name") or n.core.node).strip()
        new, bad = self._rename_check(target, body.get("new"))
        if bad:
            return {"error": bad}
        if new == target:
            return {"ok": True}
        if target == n.core.node:
            self._rename_self(new)
            return {"ok": True}
        if not n.core.is_hub:
            return n.request("rename", name=target, new=new)
        err = n.rename_other(target, new)
        if err:
            return {"error": err}
        with n._links_lock:
            online = target in n.links
        if not online:
            # Renamed here now; it takes the name when it next connects.
            for d in self.cfg.get("devices") or []:
                if d.get("name") == target:
                    d["name"] = new
                    d["rename_to"] = new
            config.save(self.cfg, self.cfg_path)
            n.core.devices = self._roster_view()
        self.log(f"{target} renamed to {new}"
                 + ("" if online else " - it takes the name when it is back on"))
        return {"ok": True, "pending": not online}

    def _rename_self(self, new: str) -> None:
        old = self.node.core.node
        self.cfg["node"] = new
        config.save(self.cfg, self.cfg_path)
        self.node.rename(new)
        if self.node.core.is_hub:
            self.node.core.devices = self._roster_view()
        self.log(f"this device is called {new} now (was {old})")

    def _on_renamed_by_hub(self, new: str) -> None:
        self._rename_self(new)

    def _rights(self, body: dict) -> dict:
        n = self.node
        name = str(body.get("name") or n.core.node)
        if name != n.core.node and not n.core.is_hub:
            return n.request("rights", name=name,
                             **{k: bool(body[k]) for k in ("may_drive",
                                                           "may_be_driven")
                                if k in body})
        cur = (dict(n.core.policy) if name == n.core.node
               else n.core.rights.get(name, {}))
        drive = bool(body.get("may_drive", cur.get("may_drive", True)))
        driven = bool(body.get("may_be_driven", cur.get("may_be_driven", True)))
        err = n.set_rights(name, drive, driven)
        if err:
            return {"error": err}
        if name == n.core.node:
            self._on_policy(dict(n.core.policy))
        self.log(f"{name}: may take control {'yes' if drive else 'no'}, may be "
                 f"controlled {'yes' if driven else 'no'}")
        return {"ok": True}

    def _on_manage(self, op, args: dict, by: str) -> dict:
        """The hub: a member asked to rename, remove or set the rights of a
        device. Carried out exactly as if it had been done here."""
        n = self.node
        name = str(args.get("name") or "")
        if op == "rename":
            if name == n.core.node:
                # Renaming the hub reconnects everyone - including the one that
                # asked, whose answer would be lost. Answer first.
                new, bad = self._rename_check(name, args.get("new"))
                if bad:
                    return {"error": bad}
                threading.Timer(0.3, self._rename_self, args=(new,)).start()
                self.log(f"{by} renamed this device to {new}")
                return {"ok": True}
            r = self._rename({"name": name, "new": args.get("new")})
        elif op == "remove":
            if name == by:
                return {"error": "to take this device out, leave the group"}
            r = self._remove(name)
        elif op == "rights":
            r = self._rights(dict(args, name=name))
        else:
            return {"error": f"unknown request {op!r}"}
        if r.get("ok"):
            self.log(f"{by} asked: {op} {name}")
        return r

    def _on_policy(self, policy: dict) -> None:
        for k in ("may_drive", "may_be_driven"):
            if k in policy:
                self.cfg["policy"][k] = bool(policy[k])
        config.save(self.cfg, self.cfg_path)

    def _go_alone(self, why: str) -> None:
        """A group of one again, with a password of its own: the old group's
        password stays with the old group."""
        pin = pairing.new_password()
        self.cfg.update(hub=True, pin=pin, peer=None, peer_id=None,
                        peer_addr=None, devices=[], placement=None, removed=[])
        config.save(self.cfg, self.cfg_path)
        self.node.go_alone(pin)
        self.node.core.devices = self._roster_view()
        self.node.set_enabled(True)
        self.log(f"{why} - this device is on its own again, with a new password")

    def _on_removed(self, by: str) -> None:
        self._go_alone(f"{by} removed this device from its group")

    def _on_invited(self, hub, hub_id, addr, port, secret, by) -> bool:
        """Another device added this one to its group (Node._invited)."""
        self.cfg.update(hub=False, pin=pairing.display(secret), port=port,
                        peer=hub, peer_id=hub_id, peer_addr=addr, devices=[],
                        placement=None, removed=[])
        config.save(self.cfg, self.cfg_path)

        def go():
            time.sleep(0.3)                  # let the answer go out first
            self.node.reconfigure(hub=False, peer_addr=addr, peer_name=hub,
                                  peer_id=hub_id, port=port, pin=secret,
                                  joining=True)
            with self.node._lock:
                self.node.core.alone()
            self.node.set_enabled(True)
        threading.Thread(target=go, daemon=True).start()
        return True

    # ------------------------------------------------------------ notices
    def _on_event(self, kind: str, info: dict) -> None:
        name = info.get("name") or "a device"
        text, tone = None, "dim"
        if kind == "joined":
            text = f"{name} joined" if info.get("first") else f"{name} connected"
            tone = "ok"
        elif kind == "connected":
            text = (f"Joined {name}'s group" if info.get("first")
                    else f"Connected to {name}")
            tone = "ok"
        elif kind == "rejected":
            text, tone = f"{name}: wrong password", "warn"
        elif kind == "dial_failed":
            text = (f"{name} rejected the password"
                    if info.get("reason") == "wrong_password" else
                    f"Name already used in {name}'s group")
            tone = "bad"
        elif kind == "removed":
            text, tone = f"Removed from {name}'s group", "warn"
        elif kind == "left_group":
            text = f"{name} left the group"
        elif kind == "invited":
            text, tone = f"Added to {info.get('group')}'s group", "ok"
        elif kind == "disconnected":
            text, tone = f"Lost {name} - reconnecting", "warn"
        elif kind == "went_offline":
            text = f"{name} disconnected"
        elif kind == "files_in":
            n = info.get("items") or 0
            text = (f"Files from {name}: {n} item{'' if n == 1 else 's'}, "
                    f"{files._size(info.get('total') or 0)}")
            tone = "ok"
            if info.get("left_n"):
                text += f" - {info['left_n']} could not come (see the log on {name})"
                tone = "warn"
        elif kind == "files_failed":
            text, tone = f"Files from {name} did not arrive: {info.get('why')}", "warn"
        elif kind == "renamed":
            text = f"{info.get('old')} is now {name}"
        elif kind == "renamed_by_hub":
            text, tone = f"Renamed to {name}", "ok"
        elif kind == "rights_set":
            text = f"Control rights changed by {name}"
        elif kind == "rekeyed":
            self.cfg["pin"] = pairing.display(info.get("pin"))
            config.save(self.cfg, self.cfg_path)
            text, tone = f"Group password updated by {name}", "ok"
        if text:
            self._event_seq += 1
            self.events.append({"id": self._event_seq, "at": time.time(),
                                "kind": kind, "name": name, "text": text,
                                "tone": tone})

    def _discover(self) -> dict:
        """Devices on this network. Takes about a second."""
        found = self.node.find("*")
        return {"devices": [{"name": f.name, "id": f.id, "addr": f.addr,
                             "waiting": f.waiting, "group": f.group,
                             "alone": f.alone,
                             "paired": f.id == self.node.peer_id}
                            for f in found]}

    # ------------------------------------------------------------ devices
    def _device_event(self, event, name, info) -> None:
        """A device joined or left (on the hub), or the hub described the group
        (on a peer). Kept in the config, so the list survives a restart and
        shows machines that are switched off."""
        devs = {d["name"]: dict(d) for d in self.cfg.get("devices") or []
                if d.get("name")}
        now = int(time.time())
        if event == "forgotten":
            devs.pop(name, None)
        elif event == "joined":
            if info.get("id") in (self.cfg.get("removed") or []):
                self.cfg["removed"] = [i for i in self.cfg["removed"]
                                       if i != info.get("id")]
            d = devs.get(name) or {"name": name, "first_seen": now}
            screens = [{k: s[k] for k in ("w", "h", "parts") if k in s}
                       for s in info.get("screens") or []]
            d.update(id=info.get("id") or d.get("id"),
                     addr=info.get("addr") or d.get("addr"),
                     screens=screens or d.get("screens") or [], last_seen=now)
            if info.get("version"):
                d["version"] = info["version"]
            d.pop("rename_to", None)           # it came back under the new name
            devs[name] = d
        elif event == "renamed":
            old = info.get("old")
            d = devs.pop(old, None) or {"first_seen": now}
            d.update(name=name, id=info.get("id") or d.get("id"))
            d.pop("rename_to", None)
            devs[name] = d
        elif event == "left" and name in devs:
            devs[name]["last_seen"] = now
            self._on_event("went_offline", {"name": name})
        elif event == "roster":
            for d in info.get("devices") or []:
                if d.get("name") and d["name"] != self.node.core.node:
                    kept = devs.get(d["name"], {})
                    devs[d["name"]] = dict(kept, **{k: v for k, v in d.items()
                                                  if k != "online"})
        self.cfg["devices"] = list(devs.values())
        config.save(self.cfg, self.cfg_path)
        self.node.core.devices = self._roster_view()

    def _roster_view(self) -> list:
        """The group as the hub describes it to everyone: itself, then every
        device that has joined. Addresses stay with the hub."""
        core = self.node.core
        if not core.is_hub:
            return []
        out = [{"name": core.node, "id": self.node.device_id, "hub": True}]
        for d in self.cfg.get("devices") or []:
            out.append({k: d.get(k) for k in ("name", "id", "first_seen",
                                              "last_seen") if d.get(k) is not None})
        return out

    def devices(self) -> list:
        """Every machine in the group, for the window: from the arrangement
        (displays, what is here) and the device list (IDs, when last seen)."""
        n, core = self.node, self.node.core
        known = {d.get("name"): d for d in self.cfg.get("devices") or []}
        live = {p["name"]: p for p in n.peers()}
        hub_name = core.node if core.is_hub else (n.trusted_peer or n.peer_name)
        online = set(live) | {core.node}
        if not core.is_hub:
            online |= set(core.online)
        out = []
        for m in core.layout.machines():
            d = known.get(m.name, {})
            out.append({
                "name": m.name,
                "me": m.owner == core.node,
                "hub": m.name == hub_name,
                "online": m.owner in online,
                "displays": [[r.w, r.h] for r in m.displays()],
                "rects": [[r.x, r.y, r.w, r.h] for r in m.displays()],
                "id": (n.device_id if m.owner == core.node else d.get("id")
                       or (n.peer_id if m.name == n.peer_name else None)),
                "addr": (live.get(m.name) or {}).get("addr") or d.get("addr"),
                "rtt_ms": (live.get(m.name) or {}).get("rtt_ms"),
                "last_seen": d.get("last_seen"),
                "first_seen": d.get("first_seen"),
                "version": (n.version if m.owner == core.node else
                            n.versions.get(m.owner) or d.get("version")),
                **(dict(may_drive=core.may_drive(),
                        may_be_driven=core.may_be_driven())
                   if m.owner == core.node else
                   dict(may_drive=core.rights.get(m.owner, {}).get("may_drive", True),
                        may_be_driven=core.rights.get(m.owner, {}).get(
                            "may_be_driven", True))),
                "rename_to": d.get("rename_to"),
            })
        return out

    def _setup(self) -> dict:
        """Set up keyboard and mouse access on Linux, through the desktop's own
        password prompt. After it, a new login is still needed."""
        r = access.fix()
        if r.get("ok"):
            self.setup = access.check()
            self.log("keyboard and mouse access set up - log out and back in "
                     "once to finish")
        return dict(r, setup=self.setup)

    # ------------------------------------------------- start when I log in
    def _launch(self) -> list:
        """The command a login runs: this copy, with this run's config file."""
        return autostart.command(["--config", str(self.cfg_path)]
                                 if self.cfg_path else [])

    def _features_changed(self) -> None:
        """What the settings say is on, in force (Node.set_features)."""
        self.node.set_features(features.mode(self.cfg), features.switches(self.cfg))

    def _bangla_here(self) -> bool:
        ok = getattr(self.node, "bangla_ok", None)
        try:
            return bool(ok()) if ok else False
        except Exception:
            return False

    def _autostart_state(self) -> dict:
        if self.service:
            # It starts with the computer; a per-user login entry would only
            # start a second copy.
            return {"available": False, "on": True, "current": True}
        try:
            return autostart.state(self._launch())
        except Exception:                  # never let the status call fail on it
            return {"available": False, "on": False, "current": False}

    def _autostart(self, on: bool) -> dict:
        try:
            autostart.switch(on, self._launch())
        except Exception as e:
            self.log(f"could not {'set' if on else 'stop'} starting at login: {e}")
            return {"ok": False, "error": str(e),
                    "autostart": self._autostart_state()}
        self.log("starts at login, in the background" if on
                 else "no longer starts at login")
        return {"ok": True, "autostart": self._autostart_state()}

    def check_firewall(self) -> None:
        """Look for firewall rules blocking this program. Slow (PowerShell), so
        run from a background thread at startup."""
        self.firewall_blocked = runtime.firewall_blocks()
        if self.firewall_blocked:
            self.log("Windows Firewall is BLOCKING this program: "
                     + "; ".join(self.firewall_blocked)
                     + ". Other devices cannot find or reach it - most likely a "
                       "Windows Security prompt was dismissed. Press 'Allow "
                       "through the firewall' in the window to undo it.")

    def check_network(self) -> None:
        """Is this computer on a network Windows calls Public? Said in the log
        when that changes; the window and the tray show it from status()."""
        found = runtime.public_networks()
        if found is None:
            return
        was, self.network_public = self.network_public, found
        if found and found != was:
            self.log(f"this computer is on a network Windows calls Public "
                     f"({', '.join(found)}): Windows Firewall keeps other devices "
                     f"from connecting to it. If it is your own network, make it "
                     f"private - the window has a button for it.")
        elif was and not found:
            self.log("no public network any more - other devices can connect again")

    def watch_network(self, every: float = 60.0) -> None:
        """Look again every minute while a device is missing: a laptop can move
        to another network at any time - its Wi-Fi from one band to the other,
        for one. Nothing is spent on it while everyone is connected."""
        while not self._halt.is_set():
            try:
                devs = self.status().get("devices") or []
                if self.network_public or len(devs) < 2 or \
                        not all(d.get("online") for d in devs):
                    self.check_network()
            except Exception:
                pass
            self._halt.wait(every)

    def _firewall(self) -> dict:
        """Undo a block, through Windows' own elevation prompt."""
        ok = runtime.allow_through_firewall()
        self.firewall_blocked = runtime.firewall_blocks()
        if ok and not self.firewall_blocked:
            self.log("firewall: this program is allowed on private networks now")
        return {"ok": bool(ok) and not self.firewall_blocked,
                "declined": not ok, "blocked": self.firewall_blocked or []}

    def _persist_peer(self, name, dev_id, addr) -> None:
        """A dial worked: remember who it reached, by name, ID and address."""
        self.cfg.update(peer=name, peer_id=dev_id, peer_addr=addr)
        config.save(self.cfg, self.cfg_path)

    def _forget(self) -> dict:
        """Unpair: leave the group, or - on a hub - let every device go. Back to
        a group of one, which is where a fresh install starts."""
        if self.node.core.is_hub:
            for name in self.node.members():
                self._remove(name)
            self._go_alone("the group was taken apart")
            return {"ok": True}
        return self._leave()

    def _place(self, boxes) -> dict:
        """Take an arrangement from the editor and put it in force - on both
        machines, now. See NodeCore.arrange."""
        err = self.node.arrange(boxes)
        if err:
            return {"error": err}
        self.log("arrangement changed: " + ", ".join(
            (f"{b['name']}@" if "copy_of" not in b else
             f"copy {b.get('n')} of {b['copy_of']}@") + f"{b['x']},{b['y']}"
            + (f" {b['sw']}x{b['sh']}" if "sw" in b else "") for b in boxes))
        connected = self.node.ch is not None
        if self.node.core.is_hub:
            reach = "both" if connected else "here"
        else:
            reach = "sent"
        return {"ok": True, "applied": reach}

    def _persist_placement(self, boxes) -> None:
        self.cfg["placement"] = boxes
        config.save(self.cfg, self.cfg_path)

    def _frame_in_front(self):
        finder = getattr(self.node, "frame_in_front", None)
        key = finder() if finder else None
        s = self.node.windows_away.get(key) if key else None
        if not s:
            return None
        return {"which": key, "device": s.get("who"),
                "title": s.get("title") or ""}

    def _movable_windows(self) -> list:
        """The windows on this computer that could be shown on another, as
        [{"which", "title"}]. Empty where this system cannot move windows."""
        if not self.node.move_windows or "home" not in self.node.window_sides:
            return []
        lister = getattr(self.node, "list_windows", None)
        if lister is None:
            return []
        try:
            return [{"which": str(w), "title": t} for w, t in lister()]
        except Exception as e:
            self.log(f"could not list the windows that could move: {e!r}")
            return []

    def _configure(self, body: dict) -> dict:
        """Write settings through. Anything needing a restart says so rather than
        pretending to have taken effect."""
        live, restart = {}, []
        # Refuse a bad password BEFORE touching anything: checked in turn below,
        # it came after `side`, so a refused request had already moved the peer
        # to the other side of the desk in memory.
        if "pin" in body and pairing.problem(body["pin"]):
            return {"error": pairing.problem(body["pin"])}
        if "side" in body:
            side = str(body["side"])
            if side not in ("left", "right", "top", "bottom"):
                return {"error": f"side must be left/right/top/bottom, not {side!r}"}
            self.cfg["side"] = side
            self.node.core.side = side
            restart.append("side")
        rights = {k: bool(body[k]) for k in ("may_drive", "may_be_driven")
                  if k in body}
        if rights and any(self.cfg["policy"].get(k) != v for k, v in rights.items()):
            self.cfg["policy"].update(rights)
            # At once, and the others hear it: their pointer must not try to
            # enter a machine that may no longer be driven.
            self.node.set_rights(self.node.core.node,
                                 self.cfg["policy"].get("may_drive", True),
                                 self.cfg["policy"].get("may_be_driven", True))
        live.update(rights)
        if "notify" in body:
            self.cfg["notify"] = bool(body["notify"])
            live["notify"] = self.cfg["notify"]
        if "bangla_phonetic" in body:
            # Read live by the gate (bangla_gate.Gate is given this very
            # config), so it applies from the next key, with no restart.
            self.cfg["bangla_phonetic"] = bool(body["bangla_phonetic"])
            live["bangla_phonetic"] = self.cfg["bangla_phonetic"]
        wanted = dict(body.get("features") or {})
        if "move_windows" in body:              # its name before there were others
            wanted["move_windows"] = body["move_windows"]
        if "mode" in body or wanted:
            # Both checked before either is changed. The switches are the
            # new mode's, where one is given.
            mode = body.get("mode", features.mode(self.cfg))
            unknown = sorted(set(wanted) - set(features.KEYS))
            if mode not in features.MODES:
                return {"error": f"mode must be full or lite, not {mode!r}"}
            if unknown:
                return {"error": f"there is no feature called {unknown[0]!r}"}
            features.set_mode(self.cfg, mode)
            for key, on in wanted.items():
                features.set_switch(self.cfg, key, bool(on))
                live[key] = bool(on)
            if "mode" in body:
                live["mode"] = mode
            self._features_changed()
        if "find_on_shake" in body:
            on = bool(body["find_on_shake"])
            self.cfg["find_on_shake"] = on
            self.node.core.find_on_shake = on
            live["find_on_shake"] = on
        if "claim" in body:
            claim = str(body["claim"])
            if claim not in config.CLAIMS:
                return {"error": f"claim must be motion or click, not {claim!r}"}
            self.cfg["policy"]["claim"] = claim
            self.node.core.policy["claim"] = claim
            self.node.core.claims.policy = claim
            live["claim"] = claim
        if "pin" in body:
            if not self.node.core.is_hub:
                return {"error": f"only {self.group() or 'the hub'} can change "
                                 f"the group's password"}
            self.cfg["pin"] = pairing.display(body["pin"])
            told = self.node.rekey(self.cfg["pin"])      # and the devices here now
            live["pin"] = f"given to {told} connected device{'s' if told != 1 else ''}"
        if "peer_addr" in body:
            self.cfg["peer_addr"] = str(body["peer_addr"]) or None
            restart.append("the other device's address")
        if "node" in body:
            name = " ".join(str(body["node"]).split())
            if name != self.node.core.node:
                r = self._rename({"new": name})      # live: see Node.rename
                if r.get("error"):
                    return r
                live["node"] = name
        if "hub" in body:
            want = bool(body["hub"])
            if want != bool(self.cfg.get("hub")):
                self.cfg["hub"] = want
                restart.append("waits/connects (restart to apply)")
        if "port" in body:
            try:
                port = int(body["port"])
            except (TypeError, ValueError):
                return {"error": f"port must be a number, not {body['port']!r}"}
            if not 1 <= port <= 65535:
                return {"error": f"port {port} is not a usable port number"}
            if port != self.cfg.get("port"):
                self.cfg["port"] = port
                restart.append("port (restart to apply)")

        where = config.save(self.cfg, self.cfg_path)
        self.log(f"settings changed from the control UI: "
                 f"{', '.join(list(live) + restart) or 'nothing'}")
        return {"ok": True, "saved_to": str(where),
                "applied_now": live, "needs_reconnect": restart}


def name_problem(name: str):
    """Why this will not do as a device name, or None."""
    if not name:
        return "a device name cannot be empty"
    if len(name) > 32:
        return "keep a device name to 32 characters"
    if any(not (ch.isalnum() or ch in " -_.'") for ch in name):
        return "use letters, numbers, spaces and - _ . ' in a device name"
    return None


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nishro Link</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#14171a;--dim:#6b7280;--line:#e5e7eb;
      --ok:#0f9d58;--warn:#e8a400;--bad:#d93025;--accent:#2563eb;--mono:ui-monospace,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){
  --bg:#0f1115;--card:#171a20;--ink:#e6e8ea;--dim:#9aa3ad;--line:#262b33}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:20px;margin:0 0 2px;display:flex;align-items:center;gap:10px}
.sub{color:var(--dim);font-size:13px;margin:0 0 20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:0 0 14px}
.card h2{font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);margin:0 0 12px}
.dot{width:10px;height:10px;border-radius:50%;flex:0 0 auto;background:var(--dim)}
.dot.on{background:var(--ok)}.dot.off{background:var(--bad)}.dot.idle{background:var(--warn)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.m{background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:10px 12px}
.m b{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--dim);font-weight:600}
.m span{font-size:16px;font-variant-numeric:tabular-nums}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
button{font:inherit;padding:9px 16px;border-radius:9px;border:1px solid var(--line);
       background:var(--card);color:var(--ink);cursor:pointer}
button:hover{border-color:var(--accent)}
button.p{background:var(--accent);border-color:var(--accent);color:#fff}
button.d{background:var(--bad);border-color:var(--bad);color:#fff}
label{display:block;font-size:12px;color:var(--dim);margin:0 0 4px}
input,select{font:inherit;width:100%;padding:8px 10px;border-radius:8px;
             border:1px solid var(--line);background:var(--bg);color:var(--ink)}
.f{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:0 0 14px}
.chk{display:flex;gap:9px;align-items:flex-start;margin:0 0 10px}
.chk input{width:auto;margin-top:3px}
.chk small{display:block;color:var(--dim)}
pre{background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:10px;
    font:12px/1.55 var(--mono);max-height:260px;overflow:auto;margin:0;white-space:pre-wrap}
.note{font-size:12.5px;color:var(--dim);margin:10px 0 0}
.warn{color:var(--warn)}.bad{color:var(--bad)}
#msg{min-height:18px;font-size:13px;margin:8px 0 0}
</style></head><body><div class="wrap">

<h1><span class="dot" id="d"></span> Nishro Link</h1>
<p class="sub" id="who">connecting…</p>

<div class="card"><h2>Now</h2>
  <div class="grid" id="metrics"></div>
  <p class="note" id="explain"></p>
</div>

<div class="card"><h2>Control</h2>
  <div class="row">
    <button class="p" id="toggle">…</button>
    <button id="release">Give me my mouse back</button>
    <button class="d" id="quit">Quit</button>
  </div>
  <p class="note">“Give me my mouse back” is the same as pressing both Ctrl keys:
     it drops control and un-suppresses this machine immediately.</p>
</div>

<div class="card"><h2>Settings</h2>
  <div class="f">
    <div><label>Other machine is on my</label><select id="side">
      <option value="left">left</option><option value="right">right</option>
      <option value="top">top</option><option value="bottom">bottom</option></select></div>
    <div><label>What takes control</label><select id="claim">
      <option value="motion">deliberate movement</option>
      <option value="click">a click only</option></select></div>
    <div><label>Listening machine's IP</label><input id="peer_addr" placeholder="192.168.1.10"></div>
    <div><label>Shared PIN</label><input id="pin" placeholder="unchanged" autocomplete="off"></div>
  </div>
  <div class="chk"><input type="checkbox" id="may_drive">
    <div><b>This machine may take control</b><small>Off makes it a screen you can
    drive but that never drives you.</small></div></div>
  <div class="chk"><input type="checkbox" id="may_be_driven">
    <div><b>This machine may be controlled</b><small>Off means nothing is ever
    injected here.</small></div></div>
  <div class="row"><button class="p" id="save">Save</button></div>
  <div id="msg"></div>
</div>

<div class="card"><h2>Log</h2><pre id="log">…</pre></div>

<script>
const T = "__TOKEN__";
const $ = i => document.getElementById(i);
let touched = new Set(), last = null;
["side","claim","peer_addr","pin","may_drive","may_be_driven"].forEach(k =>
  $(k).addEventListener("input", () => touched.add(k)));

async function api(path, body) {
  const r = await fetch(path + "?t=" + encodeURIComponent(T), {
    method: body ? "POST" : "GET",
    headers: {"Content-Type": "application/json"},
    body: body ? JSON.stringify(body) : undefined});
  return r.json();
}
const esc = s => String(s).replace(/[&<>]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));

function metric(name, value, cls) {
  return `<div class="m"><b>${name}</b><span class="${cls||''}">${esc(value)}</span></div>`;
}

function render(s) {
  last = s;
  $("who").textContent =
    `${s.node} · ${s.hub ? "listening on port " + s.port : "connecting to " + (s.peer_addr||"?")}`
    + ` · other machine on the ${s.side}`;
  $("d").className = "dot " + (!s.enabled ? "off" : s.connected ? "on" : "idle");

  const drv = s.holds ? "this machine" : (s.holder || "nobody");
  $("metrics").innerHTML =
      metric("Sharing", s.enabled ? "on" : "OFF", s.enabled ? "" : "bad")
    + metric("Peer", s.connected ? "connected" : "not connected",
             s.connected ? "" : "warn")
    + metric("Driving", drv)
    + metric("Cursor is on", s.cursor.screen + (s.cursor.remote ? " (theirs)" : " (here)"))
    + metric("My mouse", s.suppress.mouse ? "forwarded" : "local")
    + metric("My keyboard", s.suppress.keyboard ? "forwarded" : "local")
    + metric("Round trip", s.rtt_ms == null ? "—" : s.rtt_ms + " ms")
    + metric("Dropped", s.dropped, s.dropped ? "warn" : "");

  let why = "";
  if (!s.enabled) why = "Sharing is off. Nothing is captured and nothing is forwarded.";
  else if (!s.connected) why = s.hub
      ? "Waiting for the other machine to connect. If it says “timed out”, a firewall is blocking this port."
      : "Trying to reach " + (s.peer_addr||"?") + ". Retries back off automatically.";
  else if (s.suppress.mouse && s.suppress.keyboard)
      why = "The other machine is driving and the cursor is over there, so this mouse and keyboard are being forwarded to it. Move this mouse to take control back.";
  else if (s.suppress.mouse)
      why = "The other machine is driving, but the cursor is on this screen — so typing here stays here, and this mouse only serves to take control back.";
  else why = "This machine is driving. Push the pointer off the "
      + s.side + " edge to cross over.";
  $("explain").textContent = why;

  $("toggle").textContent = s.enabled ? "Turn sharing off" : "Turn sharing on";
  $("toggle").className = s.enabled ? "" : "p";

  if (!touched.has("side")) $("side").value = s.side || "left";
  if (!touched.has("claim")) $("claim").value = s.policy.claim || "motion";
  if (!touched.has("peer_addr")) $("peer_addr").value = s.peer_addr || "";
  if (!touched.has("may_drive")) $("may_drive").checked = s.policy.may_drive !== false;
  if (!touched.has("may_be_driven")) $("may_be_driven").checked = s.policy.may_be_driven !== false;
  if (!touched.has("pin")) $("pin").placeholder = s.pin_set ? "set — type to change" : "not set";

  const log = $("log");
  const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 24;
  log.textContent = (s.log || []).join("\n");
  if (atEnd) log.scrollTop = log.scrollHeight;
}

async function poll() {
  try { render(await api("/api/status")); }
  catch (e) { $("who").textContent = "the link is not running"; $("d").className = "dot off"; }
}

function say(t, cls) { $("msg").innerHTML = `<span class="${cls||''}">${esc(t)}</span>`; }

$("toggle").onclick = async () => {
  await api(last && last.enabled ? "/api/disable" : "/api/enable", {});
  poll();
};
$("release").onclick = async () => { await api("/api/release", {}); say("Released."); poll(); };
$("quit").onclick = async () => {
  if (confirm("Quit Nishro Link? Both machines go back to their own mouse.")) {
    await api("/api/quit", {}); say("Stopping…");
  }
};
$("save").onclick = async () => {
  const body = {side: $("side").value, claim: $("claim").value,
                peer_addr: $("peer_addr").value,
                may_drive: $("may_drive").checked,
                may_be_driven: $("may_be_driven").checked};
  if ($("pin").value) body.pin = $("pin").value;
  const r = await api("/api/config", body);
  if (r.error) return say(r.error, "bad");
  touched.clear(); $("pin").value = "";
  say(r.needs_reconnect && r.needs_reconnect.length
      ? "Saved. Takes effect on the next connection: " + r.needs_reconnect.join(", ")
        + " — turn sharing off and on again to apply now."
      : "Saved and applied.", r.needs_reconnect && r.needs_reconnect.length ? "warn" : "");
  poll();
};

poll(); setInterval(poll, 1000);
</script></div></body></html>
"""
