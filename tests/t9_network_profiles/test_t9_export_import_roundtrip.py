"""T9 — Export a network profile, delete it, import it back.

5.0.14 (probe 2026-10-26): the row's "Export profile JSON" downloads
"<name>.netprofile.json" at once (no confirm), body {"format":
"tgen-network-profile", "profiles": [...]}. The card's Import feeds a
hidden file input and toasts "Imported 1 profile.".

Not automated here (deliberately, see project memory): the empty-state
text and "Export all", because the Network Profiles list is
dashboard-global across all users on this shared box, and a profile
referencing a port reserved elsewhere (needs a real stateful reservation).
"""
import json

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T9-ExportImport"
PROFILE_NAME = "T9-ExpImp-net"


@pytest.fixture
def profile_clean_up(dashboard: Page):
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)
    yield
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)


@pytest.mark.hardware_free
def test_t9_export_then_import_recreates_profile(dashboard: Page, clean_up, profile_clean_up, tmp_path):
    board = DashboardPage(dashboard)
    board.open_draft(NAME, ports=(1, 2)).save_network_profile(PROFILE_NAME)
    board.open()

    download = board.export_profile(PROFILE_NAME)
    assert download.suggested_filename == f"{PROFILE_NAME}.netprofile.json"
    export_path = tmp_path / download.suggested_filename
    download.save_as(str(export_path))
    exported = json.loads(export_path.read_text())
    assert exported["format"] == "tgen-network-profile"
    assert [p["name"] for p in exported["profiles"]] == [PROFILE_NAME]

    board.remove_profile(PROFILE_NAME)
    row = board.profile_row(PROFILE_NAME)
    expect(row).to_have_count(0)

    board.import_profiles(export_path)
    expect(row).to_have_count(1, timeout=10000)
    expect(row).to_contain_text("2 ports")
