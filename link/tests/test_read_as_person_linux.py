"""Files copied on Linux, read with the rights of the person who copied them
(userdirs.reading_as_person): the service is root, and a path to a file
only root may read, copied by someone who may not, must not be sent to
another computer. As root it changes one thread's file identity - checked
on the real machine (TESTLOG); run as anyone else, it changes nothing,
which is what this checks. Skipped off Linux."""
import sys

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("Linux only", allow_module_level=True)

from link import session, userdirs                       # noqa: E402


def test_run_as_the_person_already_it_changes_nothing(tmp_path):
    if session.running_as_root():
        pytest.skip("run as root here")
    f = tmp_path / "mine.txt"
    f.write_text("mine")
    with userdirs.reading_as_person():
        assert f.read_text() == "mine"


def test_the_machines_it_knows_the_calls_for():
    assert set(userdirs._FS_CALLS) >= {"x86_64", "aarch64"}
