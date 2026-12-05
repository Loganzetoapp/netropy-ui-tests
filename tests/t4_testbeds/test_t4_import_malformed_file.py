"""T4 — Importing a malformed/truncated file: clear error, no broken testbed.

Uploading invalid JSON to the Testbeds "Import" file input surfaces a
dismissible toast reading "<filename>: not valid JSON" (top-right,
auto-expiring) and leaves the dashboard's testbed list untouched: no
partial or broken testbed is created.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage


@pytest.mark.hardware_free
def test_t4_import_malformed_json_shows_error_no_broken_card(dashboard: Page, tmp_path):
    board = DashboardPage(dashboard)
    before = board.saved_count()

    bad_file = tmp_path / "bad_import.json"
    bad_file.write_text("{ this is not valid json ][")

    board.import_testbed(bad_file)

    expect(dashboard.get_by_text(f"{bad_file.name}: not valid JSON")).to_be_visible(timeout=10000)
    assert board.saved_count() == before
