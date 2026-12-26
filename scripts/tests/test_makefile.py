"""Every make target runs the repo's Python: the venv's when there is one
(scripts/setup.sh makes it, and its last step says `make run-dashboard`,
with the venv not activated), else python3 (stock macOS has no `python`)."""
import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED = ".venv/bin/python" if (REPO_ROOT / ".venv" / "bin" / "python").exists() else "python3"


def _first_command(target: str) -> str:
    # Without the caller's make variables: `make check PY=python` (CI) passes PY down.
    env = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PY")}
    out = subprocess.run(["make", "-n", "-s", target], cwd=REPO_ROOT, env=env,
                         capture_output=True, text=True, check=True, timeout=30).stdout
    return out.split()[0]


@pytest.mark.parametrize("target", ["report", "excel", "excel-email", "run-dashboard", "lint", "unit", "collect-guard",
                                    "selector-ratchet"])
def test_every_target_runs_the_repos_python(target):
    assert _first_command(target) == EXPECTED


def test_check_reports_every_selector_count_before_the_unit_suites():
    """They compare the same counts, and make stops at the first failure:
    the ratchet's message names each file and its new number."""
    env = {k: v for k, v in os.environ.items() if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PY")}
    out = subprocess.run(["make", "-n", "-s", "check"], cwd=REPO_ROOT, env=env,
                         capture_output=True, text=True, check=True, timeout=30).stdout
    assert 0 < out.index("scripts/selector_ratchet.py") < out.index("pytest scripts/tests")
