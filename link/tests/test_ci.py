"""The CI workflow, checked where it is written down (.github/workflows/ci.yml):
what it must keep doing, which shows nowhere else if dropped."""
import pathlib
import re

CI = (pathlib.Path(__file__).resolve().parents[2]
      / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_every_test_run_names_its_slowest_tests():
    """A test waited 75 s for helpers that never came - a fifth of the
    suite's run - and nothing said so until a run was timed by hand
    (TESTLOG 2026-12-25). Each run's log now ends with its ten slowest."""
    runs = re.findall(r"^\s*- run: (.*-m pytest.*)$", CI, re.M)
    assert len(runs) == 3, runs                 # Windows, Linux, the old systems
    for run in runs:
        assert "--durations=10" in run.split(), run
