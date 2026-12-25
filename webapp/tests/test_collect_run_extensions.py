"""Unit tests for the webapp-related additions to scripts/collect_run.py
(batch_id tagging, trace-file lookup). Run with:
    pytest --confcutdir=webapp webapp/tests/test_collect_run_extensions.py -v
"""
from pathlib import Path

from scripts.collect_run import _next_run_code, _trace_for, build_summary


def _write_junit(path: Path) -> None:
    path.write_text(
        '<?xml version="1.0"?>'
        '<testsuites><testsuite time="1.5">'
        '<testcase classname="tests.t1_auth.test_t1_valid_login" '
        'name="test_t1_valid_login[chromium]" time="1.5" '
        'file="tests/t1_auth/test_t1_valid_login.py" /></testsuite></testsuites>'
    )


def test_build_summary_omits_batch_id_when_not_set(tmp_path, monkeypatch):
    monkeypatch.delenv("NETROPY_WEBAPP_BATCH_ID", raising=False)
    junit = tmp_path / "junit.xml"
    _write_junit(junit)
    summary = build_summary(
        junit, artifacts_dir=tmp_path / "artifacts", history_dir=tmp_path / "history"
    )
    assert "batch_id" not in summary


def test_build_summary_includes_batch_id_when_passed(tmp_path):
    junit = tmp_path / "junit.xml"
    _write_junit(junit)
    summary = build_summary(
        junit,
        artifacts_dir=tmp_path / "artifacts",
        batch_id="abc-123",
        history_dir=tmp_path / "history",
    )
    assert summary["batch_id"] == "abc-123"


def test_trace_for_finds_existing_trace(tmp_path):
    from scripts.artifact_paths import slugify

    nodeid = "tests/t1_auth/test_t1_valid_login.py::test_t1_valid_login"
    artifacts_dir = tmp_path / "artifacts"
    trace_dir = artifacts_dir / slugify(nodeid)
    trace_dir.mkdir(parents=True)
    (trace_dir / "trace.zip").write_bytes(b"fake")

    result = _trace_for(nodeid, artifacts_dir)
    assert result == f"artifacts/{slugify(nodeid)}/trace.zip"


def test_trace_for_returns_none_when_absent(tmp_path):
    assert _trace_for("tests/x.py::test_x", tmp_path / "artifacts") is None


# --- run_code minting ---
#
# scripts/collect_run.py mints a short, sequential, human-facing run code
# (RUN-<n>) per pytest session from results/history/.run_seq, guarded
# with fcntl.flock for safe read-increment-write.


def test_build_summary_includes_sequential_run_code(tmp_path):
    history_dir = tmp_path / "history"
    junit = tmp_path / "junit.xml"
    _write_junit(junit)

    codes = [
        build_summary(junit, artifacts_dir=tmp_path / "artifacts", history_dir=history_dir)[
            "run_code"
        ]
        for _ in range(3)
    ]
    assert codes == ["RUN-1", "RUN-2", "RUN-3"]


def test_run_code_continues_from_existing_counter_file(tmp_path):
    history_dir = tmp_path / "history"
    history_dir.mkdir(parents=True)
    (history_dir / ".run_seq").write_text("41")
    junit = tmp_path / "junit.xml"
    _write_junit(junit)

    summary = build_summary(junit, artifacts_dir=tmp_path / "artifacts", history_dir=history_dir)
    assert summary["run_code"] == "RUN-42"


def test_next_run_code_mints_unique_sequential_codes_across_repeated_calls(tmp_path):
    history_dir = tmp_path / "history"
    codes = [_next_run_code(history_dir) for _ in range(5)]
    assert codes == [f"RUN-{n}" for n in range(1, 6)]
    assert len(set(codes)) == 5  # collision-free


def test_next_run_code_recovers_from_corrupt_counter_file(tmp_path):
    """A hand-edited or corrupt .run_seq must not crash collection — it
    should just restart the sequence rather than propagate the error."""
    history_dir = tmp_path / "history"
    history_dir.mkdir(parents=True)
    (history_dir / ".run_seq").write_text("not-a-number")
    assert _next_run_code(history_dir) == "RUN-1"


def test_system_failure_kind_is_recorded_from_junit_property(tmp_path):
    """scripts/pytest_hooks.py tags SystemBadStateError failures with a junit
    property; the history entry must carry it as failure_kind."""
    import xml.etree.ElementTree as ET

    from scripts.collect_run import _parse_testcase

    tc = ET.fromstring(
        '<testcase classname="tests.t14.test_x" name="test_a" time="1.0">'
        '<properties><property name="failure_kind" value="system"/></properties>'
        '<failure message="Unit unhealthy: top bar shows \'offline\'">x</failure>'
        "</testcase>"
    )
    assert _parse_testcase(tc, tmp_path)["failure_kind"] == "system"

    plain = ET.fromstring(
        '<testcase classname="tests.t14.test_x" name="test_b" time="1.0">'
        '<failure message="assert 1 == 2">x</failure></testcase>'
    )
    assert "failure_kind" not in _parse_testcase(plain, tmp_path)


# --- run_metrics (measured numbers) ---
#
# Tests using the run_metrics fixture attach their metrics file's path as
# a junit property; history keeps the record minus per-second series.


def _write_junit_with_metrics(path: Path, metrics_path: str) -> None:
    path.write_text(
        '<?xml version="1.0"?>'
        '<testsuites><testsuite time="1.5">'
        '<testcase classname="tests.t15.test_x" name="test_x" time="1.5" file="tests/t15/test_x.py">'
        f'<properties><property name="metrics" value="{metrics_path}" /></properties>'
        "</testcase></testsuite></testsuites>"
    )


def test_metrics_are_recorded_without_series(tmp_path):
    import json

    record = {
        "test": "tests/t15/test_x.py::test_x",
        "impairment": {"a-to-b": {"delay": "constant 50 ms"}},
        "runs": [{"label": "delayed", "ntg": {"summary": {"avg-latency": 50223}}, "series": {"ntg": [1, 2, 3]}}],
        "checks": [{"name": "latency", "expected": 50, "measured": 50.0, "ok": True, "enforced": True}],
    }
    metrics_file = tmp_path / "metrics.json"
    metrics_file.write_text(json.dumps(record))
    junit = tmp_path / "junit.xml"
    _write_junit_with_metrics(junit, str(metrics_file))

    entry = build_summary(
        junit, artifacts_dir=tmp_path / "artifacts", history_dir=tmp_path / "history"
    )["tests"][0]

    assert entry["metrics_file"] == str(metrics_file)
    assert entry["metrics"]["checks"] == record["checks"]
    assert entry["metrics"]["runs"] == [{"label": "delayed", "ntg": {"summary": {"avg-latency": 50223}}}]


def test_unreadable_metrics_file_is_ignored(tmp_path):
    junit = tmp_path / "junit.xml"
    _write_junit_with_metrics(junit, str(tmp_path / "missing.json"))

    entry = build_summary(
        junit, artifacts_dir=tmp_path / "artifacts", history_dir=tmp_path / "history"
    )["tests"][0]

    assert entry["outcome"] == "pass"
    assert "metrics" not in entry


# --- the NTG version is passed in; building a summary never signs in ---

def _fake_ntg_client(monkeypatch):
    """Put a fake `libraries.ntg_api` where collect_run imports it from, and return
    the list of sign-ins it saw. Dummy NETROPY_* values let the version
    lookup get as far as signing in, if anything asks it to."""
    import sys
    import types

    sign_ins = []

    class FakeNtgApi:
        def __init__(self, url, user, password, timeout=None):
            sign_ins.append(url)

        def system(self):
            return {"version": "SIGNED-IN"}

    monkeypatch.setitem(sys.modules, "libraries.ntg_api", types.SimpleNamespace(NtgApi=FakeNtgApi))
    for key in ("NETROPY_URL", "NETROPY_USER", "NETROPY_PASS"):
        monkeypatch.setenv(key, f"dummy-{key.lower()}")
    return sign_ins


def test_build_summary_stores_the_version_it_is_given(tmp_path, monkeypatch):
    sign_ins = _fake_ntg_client(monkeypatch)
    junit = tmp_path / "junit.xml"
    _write_junit(junit)

    summary = build_summary(junit, artifacts_dir=tmp_path / "artifacts",
                            history_dir=tmp_path / "history", target_version="5.0.35")

    assert summary["target_version"] == "5.0.35"
    assert sign_ins == []


def test_collect_without_a_version_never_signs_in(tmp_path, monkeypatch):
    import json as _json

    from scripts.collect_run import collect

    sign_ins = _fake_ntg_client(monkeypatch)
    junit = tmp_path / "junit.xml"
    _write_junit(junit)

    written = collect(junit_path=junit, history_dir=tmp_path / "history",
                      artifacts_dir=tmp_path / "artifacts")

    assert _json.loads(written.read_text())["target_version"] is None
    assert sign_ins == []


def test_ntg_version_is_what_asks_the_box(monkeypatch):
    from scripts import collect_run

    sign_ins = _fake_ntg_client(monkeypatch)

    assert collect_run.ntg_version() == "SIGNED-IN"
    assert sign_ins == ["dummy-netropy_url"]


def test_collect_asks_for_the_version_only_when_it_writes_a_summary(tmp_path):
    """A session that ran nothing (0 selected, a usage error, --fixtures)
    has no summary to write, so it must not sign in to the box either."""
    import json

    from scripts.collect_run import collect

    asked = []

    def lookup():
        asked.append(True)
        return "5.0.35"

    dirs = dict(history_dir=tmp_path / "history", artifacts_dir=tmp_path / "artifacts")
    assert collect(junit_path=tmp_path / "missing.xml", version_lookup=lookup, **dirs) is None
    empty = tmp_path / "empty.xml"
    empty.write_text('<?xml version="1.0"?><testsuites><testsuite time="0"/></testsuites>')
    assert collect(junit_path=empty, version_lookup=lookup, **dirs) is None
    assert asked == []

    junit = tmp_path / "junit.xml"
    _write_junit(junit)
    written = collect(junit_path=junit, version_lookup=lookup, **dirs)

    assert json.loads(written.read_text())["target_version"] == "5.0.35"
    assert asked == [True]


def test_failure_messages_lose_typed_values_before_history(tmp_path):
    from xml.sax.saxutils import quoteattr

    message = ('TimeoutError: Locator.fill: Timeout 30000ms exceeded.\nCall log:\n'
               '  - Fill "hunter2" with timeout 30000ms\n    - fill("hunter2")\n')
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<?xml version="1.0"?><testsuites><testsuite time="1">'
        '<testcase classname="tests.t1_auth.test_t1_valid_login" name="test_t1_valid_login" time="1" '
        'file="tests/t1_auth/test_t1_valid_login.py">'
        f'<failure message={quoteattr(message)}>traceback</failure></testcase></testsuite></testsuites>'
    )

    entry = build_summary(junit, artifacts_dir=tmp_path / "artifacts",
                          history_dir=tmp_path / "history")["tests"][0]

    assert entry["outcome"] == "fail"
    assert "hunter2" not in entry["failure_message"]
    assert 'fill("<redacted>")' in entry["failure_message"]
