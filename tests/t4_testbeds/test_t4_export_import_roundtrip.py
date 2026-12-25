"""T4 — Export a testbed config, delete it, import it back, compare.

Selector notes from exploration:
- Export (the download icon, data-tip "Export config JSON") opens a
  confirm dialog first — "Export '<name>' — This configuration is
  incomplete and not active on the unit — the exported JSON is the saved
  draft as it stands." with Cancel / "Export anyway" — even for a
  perfectly valid empty draft. There is no way to skip this dialog.
- Import lives in the Testbeds section header as a hidden
  `<input type="file" accept=".json,application/json">`, exposed via a
  visible "Import" button with tooltip "Import testbed JSON". Uploading
  directly to the hidden input (`set_input_files`) works and avoids
  needing to interact with the OS file picker.
- Exported filename is `<testbed-name>.json`; the JSON body is
  `{"name", "feature", "port", "stream"}` — no UID, no run history, no
  license/module metadata. Re-importing gets a fresh UID from the
  server, which is expected (see test_t4_duplicate_testbed.py — the app
  always mints a new UID on creation, whether via Create, Clone, or
  Import).
"""
import json

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T4-ExportImport"


@pytest.mark.hardware_free
def test_t4_export_then_import_recreates_equivalent_testbed(dashboard: Page, clean_up, tmp_path):
    board = DashboardPage(dashboard)
    board.create_testbed(NAME)
    expect(board.testbed_entry(NAME)).to_have_count(1, timeout=10000)

    download = board.export_testbed(NAME)
    assert download.suggested_filename == f"{NAME}.json"

    export_path = tmp_path / download.suggested_filename
    download.save_as(str(export_path))
    exported = export_path.read_text()

    board.remove_testbed(NAME)

    board.import_testbed(export_path)
    expect(board.testbed_entry(NAME)).to_have_count(1, timeout=10000)

    # Round-trip: export the re-imported testbed and compare config bodies
    # (name/feature/port/stream) — not the UID, which is always freshly
    # minted server-side on creation.
    reexported = board.export_testbed(NAME).path()

    with open(reexported) as f:
        reexported_data = json.load(f)
    original_data = json.loads(exported)
    # NTG 5.0 started including the UID in the export body; drop it from
    # both sides, per the note above.
    for data in (reexported_data, original_data):
        data.pop("uid", None)
        data.pop("testbed-uid", None)
    assert reexported_data == original_data
