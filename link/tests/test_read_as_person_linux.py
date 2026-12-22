"""Files copied on Linux, read with the rights of the person who copied them
(userdirs.reading_as_person): the service is root, and a path to a file
only root may read, copied by someone who may not, must not be sent to
another computer - and files that arrive are written as them
(writing_as_person). As root it changes one thread's file identity - checked
on the real machine (TESTLOG); run as anyone else, it changes nothing,
which is what this checks. Skipped off Linux."""
import os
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


def test_written_as_the_person_run_as_them_already_it_changes_nothing(tmp_path):
    if session.running_as_root():
        pytest.skip("run as root here")
    with userdirs.writing_as_person():
        (tmp_path / "new.txt").write_text("mine")
    assert (tmp_path / "new.txt").stat().st_uid == os.getuid()


def test_as_root_what_is_written_is_the_persons_and_only_where_they_may(monkeypatch):
    """As root (CI's containers), with a stand-in person - nobody: a file
    made inside is theirs as it is made, a folder only root may write into
    refuses them, and the thread is root again after."""
    if not session.running_as_root():
        pytest.skip("needs root")
    import pwd
    import shutil
    import tempfile
    nobody = pwd.getpwnam("nobody")
    monkeypatch.setattr(userdirs, "_person_identity",
                        lambda: (nobody.pw_uid, nobody.pw_gid, [nobody.pw_gid]))
    base = tempfile.mkdtemp()
    try:
        os.chmod(base, 0o755)                   # theirs to pass through
        theirs, roots = os.path.join(base, "theirs"), os.path.join(base, "roots")
        os.mkdir(theirs)
        os.chown(theirs, nobody.pw_uid, nobody.pw_gid)
        os.mkdir(roots, 0o755)
        with userdirs.writing_as_person():
            with open(os.path.join(theirs, "new.txt"), "w") as f:
                f.write("theirs")
            with pytest.raises(PermissionError):
                open(os.path.join(roots, "no.txt"), "w").close()
        assert os.stat(os.path.join(theirs, "new.txt")).st_uid == nobody.pw_uid
        open(os.path.join(roots, "yes.txt"), "w").close()      # root again
    finally:
        shutil.rmtree(base)
