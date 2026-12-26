"""scripts/history.py: the run-history schema and the one loader every
reader uses (the report, the dashboard, the spreadsheet). Spec invariant
6: the history format stays readable by every reader, including the 275
files written before schema_version existed (Review Focus 5)."""
import json
from pathlib import Path

from scripts import history

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMITTED = REPO_ROOT / "results" / "history"


def _run(run_id: str, **extra) -> dict:
    return dict({"run_id": run_id, "timestamp": f"{run_id}", "tests": []}, **extra)


def _write(directory: Path, name: str, text: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text)


def test_the_committed_history_loads_one_run_per_file():
    files = sorted(COMMITTED.glob("*.json"))
    runs = history.load_runs(COMMITTED)
    assert len(runs) == len(files) >= 275
    assert all("run_id" in r and "tests" in r for r in runs)
    older = [r for r in runs if "schema_version" not in r]
    assert older, "the files written before the field existed"
    assert all(history.schema_version(r) == 1 for r in older)


def test_schema_version_is_the_stored_value_else_1():
    assert history.schema_version({"schema_version": 2}) == 2
    assert history.schema_version({}) == 1
    assert history.SCHEMA_VERSION == 2


def test_a_bad_file_is_skipped_with_a_warning_and_the_rest_load(tmp_path, capsys):
    _write(tmp_path, "20260101T000000Z.json", json.dumps(_run("20260101T000000Z")))
    _write(tmp_path, "20260102T000000Z.json", '{"run_id": "20260102T00')  # truncated
    _write(tmp_path, "20260103T000000Z.json", "[1, 2]")  # JSON, not a run
    _write(tmp_path, "20260104T000000Z.json", json.dumps({"run_id": "x"}))  # no tests
    _write(tmp_path, "20260105T000000Z.json", json.dumps(_run("20260105T000000Z")))
    runs = history.load_runs(tmp_path)
    assert [r["run_id"] for r in runs] == ["20260101T000000Z", "20260105T000000Z"]
    err = capsys.readouterr().err
    assert err.count("WARNING skipping") == 3
    assert "20260102T000000Z.json" in err and "20260103T000000Z.json" in err


def test_a_missing_folder_is_no_runs(tmp_path):
    assert history.load_runs(tmp_path / "nowhere") == []


def test_a_new_summary_is_schema_version_2(tmp_path):
    from scripts.collect_run import build_summary

    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<?xml version="1.0"?><testsuites><testsuite time="1.5">'
        '<testcase classname="tests.t1_auth.test_t1_valid_login" name="test_t1_valid_login[chromium]" '
        'time="1.5" file="tests/t1_auth/test_t1_valid_login.py" /></testsuite></testsuites>'
    )
    summary = build_summary(junit, artifacts_dir=tmp_path / "artifacts", history_dir=tmp_path / "history")
    assert summary["schema_version"] == 2
    assert history.schema_version(summary) == 2


def test_the_dashboard_skips_a_file_that_is_not_a_run(tmp_path):
    from webapp import persistence

    _write(tmp_path, "20260101T000000Z.json", json.dumps(_run("20260101T000000Z", batch_id="b1",
                                                                tests=[{"nodeid": "t::a", "outcome": "passed"}])))
    _write(tmp_path, "20260102T000000Z.json", "[1, 2]")
    assert [b.batch_id for b in persistence.list_batches(tmp_path)] == ["b1"]


def test_the_spreadsheet_skips_a_truncated_file(tmp_path, monkeypatch):
    from scripts import excel_report

    traffic = {"nodeid": "t::a", "outcome": "passed", "metrics": {"runs": []}}
    _write(tmp_path, "20260101T000000Z.json", json.dumps(_run("20260101T000000Z", tests=[traffic])))
    _write(tmp_path, "20260102T000000Z.json", '{"run_id": "20260102T00')
    monkeypatch.setattr(excel_report, "HISTORY_DIR", tmp_path)
    assert [s["run_id"] for s in excel_report.sessions(None, every=True)] == ["20260101T000000Z"]
