"""Files copied on Windows, read as the person who copied them.

The service is SYSTEM, and Windows hides a file list copied in Explorer
from SYSTEM even in the person's own session (TESTLOG 2026-10-24): so the
list is asked of this program run as the person (--clipboard-files,
winsvc.run_as_person), and the files are read with the person's rights
(userdirs.reading_as_person), never SYSTEM's. Run here - as the person
already - both simply work as themselves; as SYSTEM they were tried on the
laptop itself. Skipped off Windows.
"""
import json
import os
import subprocess
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from link import nishro_link, userdirs, winsvc            # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_run_as_the_person_gives_what_it_printed():
    out = winsvc.run_as_person([sys.executable, "-c", "print('as the person')"])
    assert out.strip() == "as the person"


def test_a_failure_or_a_hang_gives_nothing():
    assert winsvc.run_as_person([sys.executable, "-c", "raise SystemExit(3)"]) is None
    assert winsvc.run_as_person([sys.executable, "-c", "import time; time.sleep(5)"],
                                timeout=0.5) is None


def test_reading_as_the_person_is_ones_own_rights_here(tmp_path):
    f = tmp_path / "mine.txt"
    f.write_text("hello")
    with userdirs.reading_as_person():
        assert f.read_text() == "hello"


def test_the_helper_prints_the_file_list(monkeypatch):
    """--clipboard-files: the list, as JSON, straight to the output Windows
    gave it - a windowed build has no sys.stdout."""
    r = subprocess.run([sys.executable, "-c",
                        "import sys; sys.argv=['nishro-link', '--clipboard-files'];"
                        "from link import clip_win;"
                        "clip_win.get_files = lambda: [r'C:\\Users\\a\\notes.txt'];"
                        "from link import nishro_link; raise SystemExit(nishro_link.main())"],
                       cwd=REPO, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    assert json.loads(r.stdout.strip().splitlines()[-1]) == {"files": [r"C:\Users\a\notes.txt"]}


def test_the_service_reads_what_the_helper_said(monkeypatch):
    seen = []
    monkeypatch.setattr(winsvc, "run_as_person",
                        lambda args, timeout=10.0: seen.append(args) or
                        '{"files": ["C:\\\\Users\\\\a\\\\notes.txt"]}\n')
    assert nishro_link.files_copied_by_person() == [r"C:\Users\a\notes.txt"]
    assert seen[0][-1] == "--clipboard-files"
    monkeypatch.setattr(winsvc, "run_as_person", lambda args, timeout=10.0: None)
    assert nishro_link.files_copied_by_person() is None
    monkeypatch.setattr(winsvc, "run_as_person", lambda args, timeout=10.0: "garbage")
    assert nishro_link.files_copied_by_person() is None
