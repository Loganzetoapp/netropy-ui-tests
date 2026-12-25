"""The suite's own pytest hooks (scripts/pytest_hooks.py), run for real in a throwaway project: the
safety markers, skips for busy ports, the Stop button, one run at a time,
and the history written at the end. Each run is a subprocess with a lock
file of its own and recorders in place of the history and the report, so
nothing touches a box, results/ or the real lock."""
import ast
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from libraries.lab_lock import BUSY_EXIT_CODE, BUSY_PREFIX, LabLock
from scripts.safety_markers import DEFAULT_HINT, DEFAULT_MARKEXPR

pytest_plugins = ("pytester",)

REPO_ROOT = Path(__file__).resolve().parents[2]

CONFTEST = '''
import inspect
import json
import os
from pathlib import Path

from libraries.lab_lock import LabLock, LabLockError
from scripts import build_report, collect_run
from scripts import pytest_hooks as hooks

HERE = Path(__file__).parent
hooks.LabLock = lambda: LabLock(HERE / "lab.lock")
globals().update({name: hook for name, hook in vars(hooks).items() if name.startswith("pytest_")})


def note(event, **facts):
    with open(HERE / "events.jsonl", "a") as f:
        f.write(json.dumps(dict(facts, event=event)) + "\\n")


def lock_is_free():
    probe = LabLock(HERE / "lab.lock")
    try:
        probe.acquire()
    except LabLockError:
        return False
    probe.release()
    return True


real_collect, real_build = inspect.signature(collect_run.collect), inspect.signature(build_report.build)


def collect(*args, **kwargs):
    call = real_collect.bind(*args, **kwargs).arguments  # refuses what the real one would
    note("collect", markers=call.get("markers"), version=call.get("version_lookup") is collect_run.ntg_version,
         junit=(HERE / "results" / "junit.xml").exists(), lock_free=lock_is_free())
    if os.environ.get("COLLECT_FAILS"):
        raise RuntimeError("disk full")
    return HERE / "run.json"


def build(*args, **kwargs):
    real_build.bind(*args, **kwargs)
    note("build")


collect_run.collect, build_report.build = collect, build


def pytest_unconfigure(config):
    note("end", lock_free=lock_is_free())
'''


class Project:
    """A folder with the suite's hooks and one test file."""

    def __init__(self, pytester):
        self.pytester = pytester
        self.path = pytester.path

    def run(self, tests: str, *args):
        self.pytester.makepyfile(test_it="import pytest\n" + tests)
        return self.pytester.runpytest_subprocess(
            "-p", "no:playwright", "-p", "scripts.no_network", "--junitxml=results/junit.xml", *args)

    def lines(self, name: str) -> list:
        path = self.path / name
        return path.read_text().splitlines() if path.exists() else []

    def events(self) -> dict:
        """What the recorders noted, by event."""
        return {note["event"]: note for note in map(json.loads, self.lines("events.jsonl"))}


@pytest.fixture
def project(pytester, monkeypatch) -> Project:
    for name, value in {"PYTHONPATH": str(REPO_ROOT), "NETROPY_URL": "http://127.0.0.1:9",
                        "NETROPY_USER": "nobody", "NETROPY_PASS": "nothing"}.items():
        monkeypatch.setenv(name, value)
    for name in ("NETROPY_STOP_FILE", "PYTEST_ADDOPTS", "COLLECT_FAILS"):
        monkeypatch.delenv(name, raising=False)
    pytester.makeini("[pytest]\nmarkers =\n    hardware_free\n    stateful\n    quarantine\n")
    pytester.makeconftest(CONFTEST)
    return Project(pytester)


HOOKS = {"pytest_collection_modifyitems", "pytest_deselected", "pytest_collection_finish", "pytest_terminal_summary",
         "pytest_runtest_setup", "pytest_runtest_makereport", "pytest_sessionstart", "pytest_sessionfinish"}


def hook_names(path: Path) -> set:
    """The pytest_* names a file defines, imports or sets (pytest_plugins) at
    its top level; an import of everything counts as one more."""
    names = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.FunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.ImportFrom):
            names.update(f"pytest_* from {node.module}" if alias.name == "*" else alias.asname or alias.name
                         for alias in node.names)
        elif isinstance(node, ast.Assign):
            names.update(target.id for target in node.targets if isinstance(target, ast.Name))
    return {name for name in names if name.startswith("pytest_")}


def test_each_hook_is_registered_exactly_once():
    """In both conftests a hook would run twice; in neither, not at all."""
    assert hook_names(REPO_ROOT / "conftest.py") == set()
    assert hook_names(REPO_ROOT / "tests" / "conftest.py") == HOOKS
    assert hook_names(REPO_ROOT / "scripts" / "pytest_hooks.py") == HOOKS


ONE_PASS = '''
@pytest.mark.hardware_free
def test_ok():
    open("ran", "w").close()
'''


def test_a_test_without_a_safety_marker_stops_the_run(project):
    # Under the default -m, which would leave the test out: the check has to come first.
    result = project.run("def test_unmarked():\n    open('ran', 'w').close()\n", "-m", DEFAULT_MARKEXPR)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "needs exactly one of hardware_free / stateful (has: none)" in result.stderr.str()
    assert not (project.path / "ran").exists()


def test_a_traffic_test_under_the_default_markers_says_how_to_run_it(project):
    result = project.run("@pytest.mark.stateful\ndef test_traffic():\n    pass\n", "-m", DEFAULT_MARKEXPR)
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED
    assert DEFAULT_HINT in result.stdout.str()


def test_busy_or_missing_ports_skip(project):
    result = project.run('''
from libraries.errors import PortsBusyError, PortsMissingError

@pytest.mark.stateful
@pytest.mark.parametrize("error", [PortsBusyError, PortsMissingError])
def test_ports(error):
    raise error("Port 1 is held by testbed 'TE-02'")
''', "-rs")
    assert result.ret == pytest.ExitCode.OK
    result.assert_outcomes(skipped=2)
    assert "Port 1 is held by testbed 'TE-02'" in result.stdout.str()


def test_a_system_failure_is_tagged_in_the_junit_file(project):
    result = project.run('''
from libraries.errors import SystemBadStateError

@pytest.mark.stateful
def test_crash():
    raise SystemBadStateError("the Controller stopped answering")
''')
    result.assert_outcomes(failed=1)
    case = ET.parse(project.path / "results" / "junit.xml").getroot().find(".//testcase")
    assert {p.get("name"): p.get("value") for p in case.iter("property")} == {"failure_kind": "system"}


def test_fixtures_can_see_whether_the_test_failed(project):
    project.run('''
@pytest.fixture
def watch(request):
    yield
    with open("seen", "a") as f:
        f.write(f"{request.node.name} {request.node.rep_call.failed}\\n")

@pytest.mark.hardware_free
def test_passes(watch):
    pass

@pytest.mark.hardware_free
def test_fails(watch):
    assert False
''')
    assert project.lines("seen") == ["test_passes False", "test_fails True"]


def test_a_stop_request_starts_no_test_but_tears_down(project, monkeypatch):
    monkeypatch.setenv("NETROPY_STOP_FILE", str(project.path / "stop"))
    result = project.run('''
@pytest.fixture(scope="session", autouse=True)
def engine():
    yield
    open("torn_down", "w").close()

@pytest.mark.hardware_free
def test_first():
    open("stop", "w").close()

@pytest.mark.hardware_free
def test_second():
    open("second_ran", "w").close()
''')
    assert result.ret == 2
    assert "Stopped from the dashboard" in result.stdout.str()
    assert (project.path / "torn_down").exists()
    assert not (project.path / "second_ran").exists()


def test_a_second_run_is_refused(project):
    lock = LabLock(project.path / "lab.lock")
    lock.acquire()
    try:
        result = project.run(ONE_PASS)
    finally:
        lock.release()
    assert result.ret == BUSY_EXIT_CODE
    output = result.stdout.str() + result.stderr.str()
    assert BUSY_PREFIX in output and str(os.getpid()) in output
    assert not (project.path / "ran").exists()
    assert "collect" not in project.events()


def test_listing_tests_needs_no_lock_and_writes_no_history(project):
    lock = LabLock(project.path / "lab.lock")
    lock.acquire()
    try:
        result = project.run(ONE_PASS, "--collect-only")
    finally:
        lock.release()
    assert result.ret == pytest.ExitCode.OK
    assert "test_ok" in result.stdout.str()
    assert set(project.events()) == {"end"}


def test_history_is_written_after_the_junit_file_and_before_the_lock_is_given_back(project):
    result = project.run(ONE_PASS, "-m", "hardware_free")
    assert result.ret == pytest.ExitCode.OK
    events = project.events()
    assert list(events) == ["collect", "build", "end"]
    assert events["collect"] == {"event": "collect", "markers": "hardware_free", "version": True, "junit": True,
                                 "lock_free": False}
    assert events["end"]["lock_free"]


def test_a_reporting_failure_never_changes_the_result(project, monkeypatch):
    monkeypatch.setenv("COLLECT_FAILS", "1")
    result = project.run(ONE_PASS)
    assert result.ret == pytest.ExitCode.OK
    assert "[results dashboard] WARNING: history/report step failed: disk full" in result.stdout.str()
    assert list(project.events()) == ["collect", "end"]
    assert project.events()["end"]["lock_free"]
