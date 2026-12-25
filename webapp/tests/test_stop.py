"""Run with: pytest --confcutdir=webapp webapp/tests/test_stop.py -v
The dashboard's Stop: a real pytest subprocess (dummy tests in a temporary
folder) stops at its next check of the stop file, as the library's run wait
does, with its finally block run; a force stop kills it without; nothing
queued after it starts.
"""
import time

import pytest
from fastapi.testclient import TestClient

import webapp.app as app_module
from webapp.runner import STOP_FORCE, STOP_GRACEFUL, BatchCompleteEvent, TestRunner

# The hook in scripts/pytest_hooks.py and libraries.stop_request.check_stop, in miniature.
CONFTEST = '''
import os, pathlib
import pytest

def pytest_runtest_setup(item):
    if pathlib.Path(os.environ["NETROPY_STOP_FILE"]).exists():
        pytest.exit("Stopped from the dashboard", returncode=2)
'''
SLOW_TEST = '''
import os, pathlib, time
import pytest

@pytest.mark.hardware_free
def test_slow():
    pathlib.Path("started").write_text("yes")
    try:
        for _ in range(600):  # 60 s, like waiting for a run to be saved
            if pathlib.Path(os.environ["NETROPY_STOP_FILE"]).exists():
                raise RuntimeError("Stopped from the dashboard")
            time.sleep(0.1)
    finally:
        pathlib.Path("cleaned").write_text("yes")  # the test's cleanup

@pytest.mark.hardware_free
def test_next():
    pathlib.Path("next-ran").write_text("yes")
'''


@pytest.fixture
def bench(tmp_path):
    (tmp_path / "conftest.py").write_text(CONFTEST)
    (tmp_path / "test_slow.py").write_text(SLOW_TEST)
    runner = TestRunner(repo_root=tmp_path, history_dir=tmp_path / "history",
                        findings_path=tmp_path / "findings.md")
    return runner, tmp_path


def _wait_for(cond, timeout_s=20):
    deadline = time.monotonic() + timeout_s
    while not cond():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)  # poll interval


def _start(runner, repo, repeat=1, nodeid="test_slow.py::test_slow"):
    batch_id = runner.start(nodeid, "hardware_free", repeat)
    _wait_for(lambda: (repo / "started").exists())
    return batch_id


def test_graceful_stop_lets_cleanup_run_and_starts_nothing_more(bench):
    runner, repo = bench
    batch_id = _start(runner, repo, nodeid="test_slow.py")  # both tests, like a whole file
    assert runner.active()["stopping"] is None
    t0 = time.monotonic()
    assert runner.stop() == STOP_GRACEFUL
    events = list(runner.events(batch_id))
    assert time.monotonic() - t0 < 15  # not the test's 60 s
    assert (repo / "cleaned").exists()
    assert not (repo / "next-ran").exists()
    assert events[-2].status == "stopped" and "cleanup ran" in events[-2].detail
    assert isinstance(events[-1], BatchCompleteEvent) and events[-1].stopped == STOP_GRACEFUL
    assert runner.active() is None
    assert not list((repo / "results" / ".stop").glob("*"))  # stop file tidied away


def test_force_stop_kills_without_cleanup(bench):
    runner, repo = bench
    batch_id = _start(runner, repo)
    assert runner.stop(force=True) == STOP_FORCE
    events = list(runner.events(batch_id))
    assert not (repo / "cleaned").exists()
    assert events[-2].status == "stopped" and "cleanup was skipped" in events[-2].detail
    assert events[-1].stopped == STOP_FORCE


def test_stop_skips_the_remaining_repeats(bench):
    runner, repo = bench
    batch_id = _start(runner, repo, repeat=3)
    runner.stop()
    events = list(runner.events(batch_id))
    ran = [e for e in events if not isinstance(e, BatchCompleteEvent) and e.status != "running"]
    assert [e.iteration for e in ran] == [1]
    assert events[-1].total == 3 and events[-1].passed == 0


def test_force_after_graceful_upgrades_the_stop(bench):
    runner, repo = bench
    batch_id = _start(runner, repo)
    assert runner.stop() == STOP_GRACEFUL
    assert runner.stop(force=True) in (STOP_FORCE, None)  # None: it already finished
    list(runner.events(batch_id))
    assert runner.active() is None


def test_stop_with_nothing_running_is_none(tmp_path):
    assert TestRunner(repo_root=tmp_path).stop() is None


class _FakeRunner:
    def __init__(self, active=None, level=STOP_GRACEFUL):
        self._active, self._level, self.forced = active, level, None

    def active(self):
        return self._active

    def stop(self, force=False):
        self.forced = force
        return self._level if self._active else None


def test_active_and_stop_endpoints(monkeypatch):
    fake = _FakeRunner(active={"batch_id": "b", "nodeid": "x.py::t", "iteration": 1, "total": 1,
                               "stopping": None})
    monkeypatch.setattr(app_module, "runner", fake)
    client = TestClient(app_module.app)
    assert client.get("/api/runs/active").json()["active"]["nodeid"] == "x.py::t"
    assert client.post("/api/runs/stop", json={}).json() == {"stopping": STOP_GRACEFUL}
    assert fake.forced is False
    client.post("/api/runs/stop", json={"force": True})
    assert fake.forced is True


def test_stop_endpoint_404s_when_idle(monkeypatch):
    monkeypatch.setattr(app_module, "runner", _FakeRunner())
    client = TestClient(app_module.app)
    assert client.get("/api/runs/active").json() == {"active": None}
    assert client.post("/api/runs/stop", json={}).status_code == 404
