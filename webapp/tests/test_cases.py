"""Run with: pytest --confcutdir=webapp webapp/tests/test_cases.py -v
A parametrized test's cases on the Tests tab: listing them (pytest
--collect-only, faked here), picking one to run, and the time limit and
result of running a whole parametrized test.
"""
import json
import subprocess

import pytest
from fastapi.testclient import TestClient

import webapp.app as app_module
from webapp import cases as cases_module
from webapp.cases import CollectError, case_label, list_cases
from webapp.runner import TestRunner, _find_test_result

MATRIX = "tests/t22_ntg_wan_testbeds/test_t22_clean_path_matrix.py::test_t22_clean_path_one_stream"
CASES = [f"{MATRIX}[chromium-UDP-1500B-1host]", f"{MATRIX}[chromium-HTTP-1500B-32host]"]


class _Out:
    def __init__(self, stdout, stderr=""):
        self.stdout, self.stderr = stdout, stderr


def _fake_collect(lines, calls):
    def run(cmd, cwd, capture_output, text, timeout):
        calls.append(cmd)
        return _Out("\n".join(lines) + "\n\n2 tests collected in 0.2s\n")
    return run


@pytest.fixture(autouse=True)
def _empty_cache():
    cases_module._cache.clear()
    yield
    cases_module._cache.clear()


def test_list_cases_keeps_only_that_tests_cases_and_caches_them(tmp_path):
    test_file = tmp_path / "tests" / "x.py"
    test_file.parent.mkdir()
    test_file.write_text("")
    calls = []
    lines = ["tests/x.py::test_a[chromium-1]", "tests/x.py::test_a[chromium-2]",
             "tests/x.py::test_ab[chromium-3]"]
    run = _fake_collect(lines, calls)
    got = list_cases("tests/x.py::test_a", "stateful", repo_root=tmp_path, subprocess_run=run)
    assert got == lines[:2]
    assert "--collect-only" in calls[0]
    assert calls[0][-3:] == ["-m", "stateful", "tests/x.py::test_a"]
    list_cases("tests/x.py::test_a", "stateful", repo_root=tmp_path, subprocess_run=run)
    assert len(calls) == 1  # cached while the file is unchanged


def test_list_cases_raises_when_pytest_lists_nothing(tmp_path):
    (tmp_path / "x.py").write_text("")

    def run(cmd, cwd, capture_output, text, timeout):
        return _Out("", "ERROR: file or directory not found")

    with pytest.raises(CollectError, match="not found"):
        list_cases("x.py::test_a", "stateful", repo_root=tmp_path, subprocess_run=run)


def test_list_cases_timeout_is_a_collect_error(tmp_path):
    (tmp_path / "x.py").write_text("")

    def run(cmd, cwd, capture_output, text, timeout):
        raise subprocess.TimeoutExpired(cmd, timeout)

    with pytest.raises(CollectError, match="took over"):
        list_cases("x.py::test_a", "stateful", repo_root=tmp_path, subprocess_run=run)


def test_case_label_drops_the_browser():
    assert case_label(CASES[0]) == "UDP-1500B-1host"
    assert case_label("x.py::test_a[chromium]") == "chromium"
    assert case_label("x.py::test_a[firefox-mixed-1host]") == "mixed-1host"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "list_cases", lambda nodeid, marker: list(CASES))
    monkeypatch.setattr(app_module, "_rows_by_nodeid", lambda: {
        CASES[0]: [{"run_id": "r1", "run_code": "ABC", "timestamp": "2026-11-02T00:00:00Z",
                    "outcome": "pass"}],
    })
    return TestClient(app_module.app)


def test_cases_endpoint_lists_each_case_with_its_own_last_result(client):
    body = client.get("/api/cases", params={"nodeid": MATRIX}).json()
    assert body["marker"] == "stateful"
    assert [c["label"] for c in body["cases"]] == ["UDP-1500B-1host", "HTTP-1500B-32host"]
    assert body["cases"][0]["last_result"]["outcome"] == "pass"
    assert body["cases"][1]["last_result"] is None


def test_cases_endpoint_404s_on_an_unknown_test(client):
    assert client.get("/api/cases", params={"nodeid": "tests/nope.py::test_x"}).status_code == 404


class _CapturingRunner:
    def __init__(self):
        self.calls = []

    def start(self, nodeid, marker, repeat_count, headed=False, target_url=None, timeout_s=600, extra_env=None):
        self.calls.append((nodeid, marker, timeout_s))
        return "batch-1"


def test_one_listed_case_can_be_run_alone(client, monkeypatch):
    runner = _CapturingRunner()
    monkeypatch.setattr(app_module, "runner", runner)
    resp = client.post("/api/runs", json={"nodeid": CASES[1]})
    assert resp.status_code == 200
    assert runner.calls == [(CASES[1], "stateful", 600)]


def test_a_case_pytest_doesnt_list_is_refused(client, monkeypatch):
    monkeypatch.setattr(app_module, "runner", _CapturingRunner())
    resp = client.post("/api/runs", json={"nodeid": f"{MATRIX}[chromium-made-up]"})
    assert resp.status_code == 404


def test_a_whole_parametrized_test_gets_the_time_limit_per_case(client, monkeypatch):
    runner = _CapturingRunner()
    monkeypatch.setattr(app_module, "runner", runner)
    assert client.post("/api/runs", json={"nodeid": MATRIX}).status_code == 200
    assert runner.calls[0][2] == 600 * len(CASES)


def _history(tmp_path, outcomes):
    path = tmp_path / "h.json"
    path.write_text(json.dumps({"tests": [
        {"nodeid": f"tests/x.py::test_a[chromium-{i}]", "outcome": o} for i, o in enumerate(outcomes)
    ]}))
    return path


@pytest.mark.parametrize("outcomes, worst", [
    (["pass", "fail", "pass"], "fail"),
    (["pass", "skip"], "pass"),
    (["fail", "error"], "error"),
    (["skip", "skip"], "skip"),
])
def test_a_whole_parametrized_run_reports_its_worst_case(tmp_path, outcomes, worst):
    assert _find_test_result(_history(tmp_path, outcomes), "tests/x.py::test_a")["outcome"] == worst


def test_runner_passes_the_batch_time_limit_to_pytest(tmp_path):
    seen = {}

    def run(cmd, cwd, env, capture_output, text, timeout):
        seen["timeout"] = timeout
        raise subprocess.TimeoutExpired(cmd, timeout)

    runner = TestRunner(repo_root=tmp_path, history_dir=tmp_path / "history", subprocess_run=run,
                        findings_path=tmp_path / "findings.md")
    batch_id = runner.start("tests/x.py::test_a", "stateful", 1, timeout_s=1800)
    events = list(runner.events(batch_id))
    assert seen["timeout"] == 1800
    assert events[1].detail == "Timed out after 30 minutes"
