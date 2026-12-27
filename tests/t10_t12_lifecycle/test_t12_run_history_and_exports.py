"""T12 — the run history table, its exports, deleting a run, and the
dashboard's saved-run count, all on one run.

5.0.35: a Test Reports row is Run / Started / Duration / Result / Report. Its
"PDF" button downloads at once; "More formats" opens the "Export this run"
dialog (PDF, CSV, XLSX, JSON, ZIP, Report JSON, with a range and a
resolution). "Delete this run" deletes at once, with no confirm (a finding).

Stateful: generates real traffic.
"""
import json

import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, RunPage, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

NAME = "T12-RunHistory"
SPEC = TestbedSpec(ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
                   streams=[StreamSpec("ICMP")], ramp=(5, 10, 5))
SUFFIX = {"PDF": ".pdf", "CSV": ".csv", "XLSX": ".xlsx", "JSON": ".json", "ZIP": ".zip", "Report JSON": ".json"}


@pytest.mark.stateful
def test_t12_run_history_exports_delete_and_reports_badge(dashboard: Page, traffic_engine, tmp_path):
    board, runs = traffic_engine.dashboard, traffic_engine.runs
    traffic_engine.run(NAME, SPEC).assert_passed()

    # --- Run history row ---
    row = runs.run_row(1)
    assert runs.started(row)
    expect(runs.duration_cell(row, "0:00:20")).to_be_visible()

    # --- Exports: every format downloads a non-empty file ---
    downloads = {fmt: runs.export(row, fmt) for fmt in RunPage.EXPORT_FORMATS}
    downloads["PDF button"] = runs.download_pdf(row)
    for fmt, download in downloads.items():
        path = tmp_path / download.suggested_filename
        download.save_as(str(path))
        assert path.stat().st_size > 0, f"{fmt} export is empty"
        assert path.suffix == SUFFIX.get(fmt, ".pdf"), f"{fmt} export saved as {path.name}"
        if path.suffix == ".json":
            assert json.loads(path.read_text()), f"{fmt} export has no content"

    # --- Saved-run count on the dashboard ---
    board.open()
    board.wait_for_saved_runs(NAME, 1)

    # --- Delete the run ---
    board.open_stats(NAME)
    runs.delete_run(runs.run_row(1))
    expect(runs.rows()).to_have_count(0)
    board.open()
    board.wait_for_saved_runs(NAME, 0)
