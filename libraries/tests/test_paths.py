"""libraries/paths.py: every results/ path in one place, importable
without Playwright or .env (scripts/ and webapp/ use it)."""
import subprocess
import sys
from pathlib import Path

import pytest

import libraries
from libraries import paths

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS = REPO_ROOT / "results"

# What `from libraries import ...` offered before the package became lazy.
EXPORTS = sorted([
    "BasePage", "CreateSessionStrikeTestbedPage", "CreateTestbedPage", "DashboardPage", "LoginPage",
    "PortsBusyError", "PortSpec", "RunPage", "RunResult", "SessionStrikeEditorPage", "StreamSpec",
    "SystemBadStateError", "TestbedEditorPage", "TestbedSpec", "TrafficEngine", "UnitHealth",
])


def test_each_path_is_the_one_its_consumers_used():
    assert paths.ROOT == REPO_ROOT
    assert paths.RESULTS_DIR == RESULTS
    assert paths.HISTORY_DIR == RESULTS / "history"
    assert paths.ARTIFACTS_DIR == RESULTS / "artifacts"
    assert paths.METRICS_DIR == RESULTS / "metrics"
    assert paths.EXCEL_DIR == RESULTS / "excel"
    assert paths.JUNIT_PATH == RESULTS / "junit.xml"
    assert paths.REPORT_HTML == RESULTS / "index.html"
    assert paths.LEASE_FILE == RESULTS / "wan-engine-borrowed.json"  # spec invariant 4
    assert paths.LAB_LOCK == RESULTS / ".lab.lock"


def test_consumers_take_their_paths_from_the_module():
    from libraries import settings, wan_preflight
    from scripts import build_report, collect_run, excel_report
    from webapp import persistence

    assert settings.ROOT is paths.ROOT
    assert wan_preflight.LEASE_FILE is paths.LEASE_FILE
    assert collect_run.DEFAULT_JUNIT is paths.JUNIT_PATH
    assert collect_run.DEFAULT_HISTORY_DIR is paths.HISTORY_DIR
    assert collect_run.DEFAULT_ARTIFACTS_DIR is paths.ARTIFACTS_DIR
    assert build_report.DEFAULT_HISTORY_DIR is paths.HISTORY_DIR
    assert build_report.DEFAULT_OUT is paths.REPORT_HTML
    assert excel_report.HISTORY_DIR is paths.HISTORY_DIR
    assert excel_report.OUT_DIR is paths.EXCEL_DIR
    assert persistence.HISTORY_DIR is paths.HISTORY_DIR


def test_importing_paths_loads_neither_playwright_nor_env():
    code = ("import libraries.paths, sys; "
            "print('playwright' in sys.modules, 'libraries.settings' in sys.modules, 'dotenv' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True,
                         check=True, timeout=60).stdout.split()
    assert out == ["False", "False", "False"]


def test_the_package_still_exports_the_same_names():
    assert libraries.__all__ == EXPORTS
    for name in EXPORTS:
        assert getattr(libraries, name).__name__ == name


def test_an_unknown_name_is_an_attribute_error():
    with pytest.raises(AttributeError):
        libraries.NoSuchPage  # noqa: B018
