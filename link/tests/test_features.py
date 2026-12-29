"""Full and Lite, and each one's switches (features.py).

What each switch does where it is used is tested there: dragging in
test_paste.py, images in test_clip.py and test_agent.py, moved windows in
test_winmove.py and test_window_link.py, a group in test_multi_live.py.
"""
import ast
import sys
from pathlib import Path

import pytest

from link import config, control_api, features, start, winmove
from link.desk import simple
from link.node import Node, NodeCore

from test_node_live import FakeCapture, FakeInjector

LINK = Path(features.__file__).parent


@pytest.fixture
def api(tmp_path):
    cfg = config.merge(config.DEFAULTS, {"node": "laptop", "hub": True, "port": 8770})
    core = NodeCore("laptop", simple("laptop", (1366, 768), "aio", (1920, 1080), "right"),
                    cfg["policy"], is_hub=True, side="right")
    node = Node(core, FakeCapture(), FakeInjector(), port=8770)
    a = control_api.ControlAPI(node, cfg, lambda m: None, cfg_path=tmp_path / "c.json", port=0)
    yield a
    node.stop()


def node_is(node) -> dict:
    return {"move_windows": node.move_windows, "drag_files": node.drag_files,
            "copy_images": node.copy_images, "copy_signs": node.copy_signs,
            "keyboard_sign": node.keyboard_sign}


SIGNS_IN_LITE = sys.platform == "win32"   # drawn by the desk agent, there anyway


# ------------------------------------------------------------ the settings
def test_a_new_install_is_full_and_works_as_it_always_did():
    cfg = config.load(Path("there is no such file"))
    assert features.mode(cfg) == "full"
    assert features.switches(cfg) == {"move_windows": False, "drag_files": True,
                                      "copy_images": True, "copy_signs": True,
                                      "keyboard_sign": True}


def test_lite_starts_with_the_heavy_features_off():
    assert features.switches({"mode": "lite"}) == {
        "move_windows": False, "drag_files": False, "copy_images": True,
        "copy_signs": SIGNS_IN_LITE, "keyboard_sign": SIGNS_IN_LITE}


def test_each_mode_keeps_switches_of_its_own():
    cfg = config.load(Path("there is no such file"))
    features.set_switch(cfg, "move_windows", True)
    features.set_mode(cfg, "lite")
    assert features.switches(cfg)["move_windows"] is False
    features.set_switch(cfg, "drag_files", True)
    features.set_switch(cfg, "copy_images", False)
    features.set_mode(cfg, "full")
    assert features.switches(cfg) == {"move_windows": True, "drag_files": True,
                                      "copy_images": True, "copy_signs": True,
                                      "keyboard_sign": True}
    assert features.switches(cfg, "lite") == {"move_windows": False, "drag_files": True,
                                              "copy_images": False,
                                              "copy_signs": SIGNS_IN_LITE,
                                              "keyboard_sign": SIGNS_IN_LITE}
    assert config.DEFAULTS["lite"] == {}, "the defaults themselves were changed"


def test_they_are_kept_between_runs(tmp_path):
    cfg = config.load(tmp_path / "c.json")
    features.set_switch(cfg, "move_windows", True)
    features.set_mode(cfg, "lite")
    features.set_switch(cfg, "drag_files", True)
    config.save(cfg, tmp_path / "c.json")
    back = config.load(tmp_path / "c.json")
    assert features.mode(back) == "lite"
    assert features.switches(back)["drag_files"] is True
    assert features.switches(back, "full")["move_windows"] is True


def test_an_update_keeps_full_mode_and_the_old_switch(tmp_path):
    """Settings saved by a version that had never heard of modes."""
    (tmp_path / "c.json").write_text('{"node": "laptop", "move_windows": true}',
                                     encoding="utf-8")
    cfg = config.load(tmp_path / "c.json")
    assert features.mode(cfg) == "full"
    assert features.switches(cfg)["move_windows"] is True


@pytest.mark.parametrize("cfg", [
    {"mode": "turbo"}, {"mode": None}, {"mode": 7}, {"mode": ["lite"]},
    {"mode": "full", "drag_files": None},
])
def test_settings_that_make_no_sense_are_full_as_it_comes(cfg):
    assert features.mode(cfg) == "full"
    assert features.switches(cfg)["drag_files"] is True


def test_lite_switches_that_make_no_sense_are_lite_as_it_comes():
    for kept in (None, [], "off", {"drag_files": None}, {"something else": True}):
        assert features.switches({"mode": "lite", "lite": kept}) == \
            features.switches({"mode": "lite"}), kept


def test_what_does_not_exist_cannot_be_set():
    cfg = {}
    with pytest.raises(ValueError):
        features.set_switch(cfg, "pin", True)
    with pytest.raises(ValueError):
        features.set_mode(cfg, "turbo")
    assert cfg == {}


def test_full_has_the_limits_there_always_were_and_lite_lower_ones():
    full, lite = features.LIMITS["full"], features.LIMITS["lite"]
    assert (full.windows, full.fps) == (winmove.MOST_AWAY, winmove.MAX_FPS)
    assert lite.windows < full.windows and lite.fps < full.fps
    assert lite.displays_s > full.displays_s
    assert set(features.LIMITS) == set(features.MODES)


# ------------------------------------------------------- from the window
def test_the_mode_applies_at_once_is_saved_and_is_in_the_status(api):
    assert api.status()["mode"] == "full"
    got = api.command("/api/config", {"mode": "lite"})
    assert got["ok"] and got["applied_now"] == {"mode": "lite"} and not got["needs_reconnect"]
    assert node_is(api.node) == features.switches({"mode": "lite"})
    assert api.node.limits == features.LIMITS["lite"]
    s = api.status()
    assert s["mode"] == "lite" and s["features"] == features.switches({"mode": "lite"})
    assert config.load(api.cfg_path)["mode"] == "lite"


def test_a_switch_is_the_mode_in_forces(api):
    api.command("/api/config", {"features": {"copy_images": False}})
    assert node_is(api.node)["copy_images"] is False
    api.command("/api/config", {"mode": "lite"})
    assert node_is(api.node)["copy_images"] is True
    api.command("/api/config", {"mode": "full"})
    assert node_is(api.node)["copy_images"] is False


def test_a_mode_and_its_switches_can_be_given_together(api):
    api.command("/api/config", {"mode": "lite", "features": {"drag_files": True}})
    assert node_is(api.node)["drag_files"] is True
    assert features.switches(api.cfg, "lite")["drag_files"] is True


def test_the_old_name_for_moving_windows_still_works_in_either_mode(api):
    api.command("/api/config", {"mode": "lite"})
    got = api.command("/api/config", {"move_windows": True})
    assert got["applied_now"] == {"move_windows": True}
    assert api.node.move_windows is True and api.status()["move_windows"] is True
    assert api.cfg["move_windows"] is False, "Full's was not touched"


@pytest.mark.parametrize("body, says", [
    ({"mode": "turbo"}, "full or lite"),
    ({"mode": ["lite"]}, "full or lite"),
    ({"mode": "lite", "features": {"pin": True}}, "no feature called 'pin'"),
])
def test_a_request_that_makes_no_sense_changes_nothing(api, body, says):
    assert says in api.command("/api/config", body)["error"]
    assert api.status()["mode"] == "full"
    assert node_is(api.node) == features.switches({"mode": "full"})


def test_what_was_saved_is_in_force_from_the_start(tmp_path):
    cfg = config.merge(config.DEFAULTS, {"node": "laptop", "hub": True, "mode": "lite",
                                         "lite": {"copy_images": False}})
    core = NodeCore("laptop", simple("laptop", (1366, 768), "aio", (1920, 1080), "right"),
                    cfg["policy"], is_hub=True)
    node = Node(core, FakeCapture(), FakeInjector())
    control_api.ControlAPI(node, cfg, lambda m: None, cfg_path=tmp_path / "c.json", port=0)
    try:
        assert node_is(node) == {"move_windows": False, "drag_files": False,
                                 "copy_images": False, "copy_signs": SIGNS_IN_LITE,
                                 "keyboard_sign": SIGNS_IN_LITE}
    finally:
        node.stop()


# ------------------------------------------------------------- on the node
def test_monitors_are_looked_at_less_often_in_lite_where_a_look_costs(api, monkeypatch):
    for platform, full, lite in (("linux", 3.0, 15.0), ("win32", 3.0, 3.0)):
        monkeypatch.setattr(sys, "platform", platform)
        api.node.limits = features.LIMITS["full"]
        assert api.node._displays_every() == full, platform
        api.node.limits = features.LIMITS["lite"]
        assert api.node._displays_every() == lite, platform


def test_the_helper_is_kept_for_drags_only(api):
    kept = []

    class Broker:
        def keep(self, on):
            kept.append(on)

        def owned(self):
            return False
    api.node.paste = Broker()
    api.command("/api/config", {"mode": "lite"})
    api.command("/api/config", {"features": {"drag_files": True}})
    assert kept[0] is False and kept[-1] is True


def test_the_moved_windows_helper_is_told_the_limit():
    """It cannot always read the settings itself: on Linux it runs as the
    person, and they are the service's."""
    import socket
    import threading

    from link import window_host, window_service
    for fps in (None, 10.0):
        told = {}

        def launch(port, token, kind, which, whose, log):
            def host():
                def show(which, whose, ch, log, fps=None):
                    told["fps"] = fps
                    return ""
                real, window_host.show = window_host.show, show
                try:
                    window_host.one_window(port, token, kind, which, whose)
                finally:
                    window_host.show = real
            t = threading.Thread(target=host, daemon=True)
            t.start()
            return t
        near, far = socket.socketpair()
        try:
            t = threading.Thread(target=lambda: window_service._attach(
                winmove.plain_channel(near), "show", "3", "aio", lambda m: None,
                lambda *a: launch(*a), fps=fps), daemon=True)
            t.start()
            for _ in range(500):
                if "fps" in told:
                    break
                threading.Event().wait(0.01)
            assert told.get("fps", "never told") == fps
        finally:
            near.close()
            far.close()


# ------------------------------------------------- nothing runs undecided
def test_every_helper_is_listed_with_when_it_runs():
    assert set(features.PROCESSES) == set(start.HELPERS)


def _inside(node):
    """Everything in `node` but what is in functions of its own."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            yield child
            yield from _inside(child)


def _pauses(node) -> bool:
    """Is it a pause for a time: sleep(), or a wait() or get() with a limit?"""
    if not isinstance(node, ast.Call):
        return False
    name = node.func.attr if isinstance(node.func, ast.Attribute) else \
        getattr(node.func, "id", "")
    limited = any(k.arg == "timeout" for k in node.keywords)
    return (name == "sleep" or (name == "wait" and (limited or bool(node.args)))
            or (name == "get" and limited))


def loops_in(source: str, module: str) -> set:
    """Functions with a `while` that pauses and goes round again."""
    found = set()

    def walk(node, names):
        for child in ast.iter_child_nodes(node):
            mine = names
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                mine = [*names, child.name]
                if not isinstance(child, ast.ClassDef) and any(
                        isinstance(w, ast.While) and any(map(_pauses, _inside(w)))
                        for w in _inside(child)):
                    found.add(".".join([module, *mine]))
            walk(child, mine)
    walk(ast.parse(source), [])
    return found


def test_every_loop_that_keeps_looking_is_listed_with_when_it_runs():
    """A new one must say which feature it is for - or that Lite needs it
    too. The window's own code (ui_*) runs only while the window is open."""
    there = set()
    for path in LINK.glob("*.py"):
        if not path.stem.startswith("ui_"):
            there |= loops_in(path.read_text(encoding="utf-8"), path.stem)
    listed = set(features.LOOPS)
    assert there - listed == set(), "not listed in features.LOOPS: say when it runs"
    assert listed - there == set(), "listed, but not there any more"


def test_each_is_always_briefly_or_a_features():
    for what, when in {**features.PROCESSES, **features.LOOPS}.items():
        whens = when if isinstance(when, tuple) else (when,)
        assert whens and all(w in features.KEYS for w in whens) or \
            when in (features.ALWAYS, features.BRIEFLY), what


def test_the_scan_itself_finds_what_it_should():
    source = """
class C:
    def polls(self):
        while not self.stop:
            time.sleep(3)
    def waits(self):
        while not self.stop.wait(3.0):
            self.look()
    def takes(self):
        while True:
            self.q.get(timeout=0.3)
    def reads(self):
        while True:
            self.ch.recv()
    def once(self):
        time.sleep(3)
    def blocks(self):
        while True:
            self.event.wait()
def outer():
    def inner():
        while True:
            sleep(1)
"""
    assert loops_in(source, "m") == {"m.C.polls", "m.C.waits", "m.C.takes", "m.outer.inner"}
