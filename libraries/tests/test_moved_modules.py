"""ntg_api, wan_api and run_metrics live in libraries/. The root modules
are re-export shims, so the tests' `from ntg_api import NtgApi` still
works; the library itself, conftest and scripts import the real ones."""
import importlib
import re
from pathlib import Path

import pytest

from libraries import paths

REPO_ROOT = Path(__file__).resolve().parents[2]
# What each shim keeps offering: every name imported anywhere today, plus the public API.
SHIMMED = {
    "ntg_api": ("NtgApi", "StatsNotSafeError", "RUNNING"),
    "wan_api": ("WanApi", "STATS_RPC", "METRICS"),
    "run_metrics": ("RunMetrics", "SEQUENCE_KEY", "METRICS_DIR", "capture_ntg_run", "ntg_run_digest",
                    "session_strike_checks", "standard_checks"),
}
ROOT_IMPORT = re.compile(r"^\s*(from|import) (ntg_api|wan_api|run_metrics)( |$)", re.M)


def test_run_metrics_still_writes_under_results_metrics():
    from libraries import run_metrics

    assert run_metrics.METRICS_DIR == paths.ROOT / "results" / "metrics"
    assert run_metrics.METRICS_DIR is paths.METRICS_DIR


@pytest.mark.parametrize("module", sorted(SHIMMED))
def test_the_root_module_re_exports_the_library_one(module):
    root = importlib.import_module(module)
    lib = importlib.import_module(f"libraries.{module}")
    assert Path(root.__file__).parent == REPO_ROOT
    for name in SHIMMED[module]:
        assert getattr(root, name) is getattr(lib, name), f"{module}.{name}"


def test_the_library_conftest_and_scripts_import_the_real_modules():
    files = sorted((REPO_ROOT / "libraries").glob("*.py")) + [REPO_ROOT / "conftest.py", REPO_ROOT / "scripts" / "pytest_hooks.py",
                                                               REPO_ROOT / "scripts" / "collect_run.py"]
    offenders = [f"{f.relative_to(REPO_ROOT)}: {m.group(0).strip()}"
                 for f in files for m in ROOT_IMPORT.finditer(f.read_text())]
    assert offenders == []
