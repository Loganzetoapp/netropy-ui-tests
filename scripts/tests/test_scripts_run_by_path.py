"""Every script documented as `python scripts/<name>.py` runs that way:
run by path, scripts/ (not the repo root) is on sys.path, so a script that
imports libraries/, scripts. or webapp. must put the root there itself."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("script", ["build_report", "collect_run", "excel_report", "backfill_run_codes",
                                    "report_text"])
def test_runs_by_path(script):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    proc = subprocess.run([sys.executable, f"scripts/{script}.py", "--help"], cwd=REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr[-600:]
