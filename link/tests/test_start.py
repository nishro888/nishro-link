"""Each helper process loads only what it needs (start.py).

Measured (2026-12-01): the tray, the desk agent and the paste helper took
about 20 MB each, because the program's one entry point loaded all of it -
the network, the encryption, the control API - before asking which of them
it was. Each test here starts a helper in a process of its own, its work
stood in for, and looks at what got loaded.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from link import autostart, start, window_service

REPO = Path(start.__file__).resolve().parents[1]
WIN = sys.platform == "win32"

# The whole program, and what only it needs.
HEAVY = {"link.nishro_link", "link.node", "link.control_api", "link.secure",
         "cryptography", "http.server"}
# What fetches pages: the tray asks the service with it, nothing else does.
WEB = {"urllib.request", "http.client"}

# (its arguments, its work stood in for, what it also loads as it works,
#  what it must not have)
HELPERS = {
    "tray": (["--tray"],
             "from link import tray; tray.run = lambda log: 7",
             ["link.service", "link.autostart"] + (["link.tray_win"] if WIN else []),
             HEAVY),
    "paste helper": (["--paste-helper", "1", "t"],
                     "from link import paste; paste.helper_main = lambda p, t: 7",
                     ["link.paste_win"] if WIN else ["link.paste_tk"],
                     HEAVY | WEB),
    "moved window": (["--window-host", "1", "t", "home", "3", "aio"],
                     "from link import window_host; "
                     "window_host.one_window = lambda *a, **k: 'why'",
                     ["link.bangla", "link.bangla_gate", "link.config", "link.service"]
                     + (["link.window_win", "link.jpeg"] if WIN else []),
                     HEAVY | WEB),
    "window list": (["--list-windows"],
                    "from link import window_host; window_host.movable = lambda: []",
                    [], HEAVY | WEB),
    "windows back": (["--windows-back"],
                     "from link import window_host; "
                     "window_host.put_windows_back = lambda log: 0",
                     [], HEAVY | WEB),
}
if WIN:
    HELPERS["desk agent"] = (
        ["--agent", "1", "t"],
        "from link import agent; agent.run = lambda *a, **k: 7",
        ["link.clip", "link.clip_win", "link.desktop", "link.inject",
         "link.capture_win", "link.spotlight_win", "link.service"],
        HEAVY | WEB)
    HELPERS["copied files"] = (
        ["--clipboard-files"],
        "from link import clip_win; clip_win.get_files = lambda: []",
        [], HEAVY | WEB)


def started(args, stand_in, also) -> list:
    """Start a helper as its process does, and what it had loaded."""
    code = (f"import sys; sys.argv = ['nishro-link'] + {args!r}\n"
            f"{stand_in}\n"
            f"from link import start\n"
            f"start.main()\n"
            f"import importlib, json\n"
            f"for name in {also!r}: importlib.import_module(name)\n"
            f"print(); print(json.dumps(sorted(sys.modules)))\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, timeout=60,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("name", HELPERS)
def test_a_helper_loads_only_what_it_needs(name):
    args, stand_in, also, unwanted = HELPERS[name]
    loaded = unwanted & set(started(args, stand_in, also))
    assert not loaded, f"the {name} loaded {sorted(loaded)}"


def test_a_helper_is_run_and_its_answer_is_the_exit_code(monkeypatch):
    from link import nishro_link, tray
    monkeypatch.setattr(sys, "setswitchinterval", lambda s: None)
    monkeypatch.setattr(nishro_link, "main", lambda: pytest.fail("the whole program"))
    monkeypatch.setattr(tray, "run", lambda log: 7)
    # As the installed program or a login entry may start it, with more.
    monkeypatch.setattr(sys, "argv", ["nishro-link", "--config", "c.json", "--tray"])
    assert start.main() == 7


def test_anything_else_is_the_whole_programs(monkeypatch):
    from link import nishro_link
    monkeypatch.setattr(nishro_link, "main", lambda: 9)
    for argv in ([], ["--show"], ["--service"], ["--sharing", "off"], ["--setup"],
                 ["--install-service"]):
        monkeypatch.setattr(sys, "argv", ["nishro-link", *argv])
        assert start.main() == 9, argv


def test_every_helper_there_is_has_a_light_start():
    """A helper added later, its option hidden like the others', must start
    the light way too - and be in the list above."""
    import argparse

    from link import nishro_link
    hidden = {a.option_strings[0] for a in nishro_link.build_parser()._actions
              if a.help == argparse.SUPPRESS}
    setup_only = {"--install-service", "--uninstall-service", "--from-config", "--purge"}
    assert hidden - setup_only | {"--tray"} == set(start.HELPERS)
    covered = {args[0] for args, *_ in HELPERS.values()}
    if WIN:
        # The picture of a drag is Linux's (GTK), and imports nothing of ours
        # but the names in a drag (files.py).
        covered.add("--drag-picture")
        assert covered == set(start.HELPERS)


def test_every_way_the_program_starts_goes_through_the_light_one():
    for rel in ("link/packaging/entry.py", "link/packaging/launch.py"):
        assert "from link.start import main" in (REPO / rel).read_text(encoding="utf-8"), rel
    assert 'nishro-link = "link.start:main"' in (REPO / "pyproject.toml").read_text(
        encoding="utf-8")
    for cmd in (window_service.self_command(), autostart.launcher()):
        text = " ".join(cmd)
        assert "link.nishro_link" not in text and "link.start" in text, cmd
    source = (REPO / "link" / "nishro_link.py").read_text(encoding="utf-8")
    assert "-m link.nishro_link'" not in source, "the desk agent's command"
