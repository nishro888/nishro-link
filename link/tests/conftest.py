"""Fixtures shared across test modules.

ONE Tcl interpreter for the whole run. Each UI test module used to start its own,
and on Windows starting Tk interpreters one after another fails every so often
with "couldn't read file init.tcl: No error". It showed up first inside
test_ui_tk, about one run in four; fixed there per module, it moved to
test_ui_pair. A flaky suite teaches people to rerun failures instead of reading
them, so there is exactly one interpreter now and each module gets a Toplevel.

Requested only by the UI modules, which skip themselves where there is no
display - so a headless run never creates it.
"""
import gc

import pytest


@pytest.fixture(scope="session")
def tk_session():
    import tkinter as tk
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture(autouse=True, scope="module")
def tk_garbage_collected_here():
    """What a module's tests left in reference cycles is collected as the
    module ends, on the main thread - never later, on whichever thread the
    collector happens to run in. The UI modules leave hundreds of Tk
    variables and images so; freed on any thread but the interpreter's, each
    costs tkinter a second waiting for a main loop that is not running
    (WaitForMainloop). Measured: after two UI modules, one collection on
    another thread took 117 s. In a live test that thread is the network's,
    and a window that should take a moment did not come in 60 (CI, twice)."""
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def no_window_outlives_its_test(request):
    """Every window a test opens is closed when it ends. All tests share one
    interpreter, so a window left open lives on through every test after it.
    Four Quit tests replaced the window's close() to see that Quit calls it,
    and the fixture then called theirs: their windows stayed open, each
    refreshing every 0.7 s, and the next window's first update() took 12 s
    with three of them, 48 with four (2026-12-23). A window left behind is
    closed here, and the test that left it fails - by name, not as a slow
    run hours later."""
    if "tk_session" not in request.fixturenames:
        yield                                   # no window, no interpreter
        return
    r = request.getfixturevalue("tk_session")

    def windows():                              # every toplevel, at any depth
        found, todo = set(), ["."]
        while todo:
            for w in map(str, r.tk.splitlist(r.tk.call("winfo", "children", todo.pop()))):
                todo.append(w)
                if str(r.tk.call("winfo", "toplevel", w)) == w:
                    found.add(w)
        return found
    before = windows()
    yield
    left = sorted(windows() - before)
    for w in left:
        try:
            r.tk.call("destroy", w)
        except Exception:                       # gone with the one around it
            pass
    assert not left, f"windows still open after the test: {left}"


@pytest.fixture(autouse=True)
def no_broadcasts(monkeypatch):
    """Nothing in the suite may search the real network. The laptop and the AIO
    are on it, and a test that finds them depends on what is switched on - and
    tells them things. Direct questions to loopback still work."""
    from link import discovery
    monkeypatch.setattr(discovery, "NETWORK", False)


@pytest.fixture(autouse=True)
def quick_keys(monkeypatch):
    """The password key is slow on purpose (pairing.ITERATIONS, half a
    second). Every live test pairs devices with fresh IDs, so at full strength
    the suite would spend most of its time deriving keys. The strength itself
    is pinned by test_pairing."""
    from link import pairing
    monkeypatch.setattr(pairing, "ITERATIONS", 1024)


@pytest.fixture(autouse=True)
def own_theme_choice(monkeypatch, tmp_path_factory):
    """The window keeps the theme someone picked in their own folder. Tests
    that switch it must not change the real person's choice - and must not
    inherit it either, so every test starts from Dark unless it says so."""
    from link import ui_theme
    pref = tmp_path_factory.mktemp("ui") / "ui.json"
    pref.write_text('{"mode": "dark"}', encoding="utf-8")
    monkeypatch.setattr(ui_theme, "PREF_PATH", str(pref))
