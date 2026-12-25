"""T4 — Delete a testbed, both from the card icon and from inside Edit.

Both paths funnel through the same confirm dialog ("Delete testbed —
Remove <name> from the unit?"). The Edit-view
action bar exposes its own Delete/Save/Apply buttons — confirmed by
exploration; see Edit-view action-bar notes in
test_t10_t12_lifecycle_icmp_5gbps_64b.py for how that bar changes once
a testbed is activated (not relevant here, this testbed never activates).
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, TestbedEditorPage

NAME = "T4-Delete"


@pytest.mark.hardware_free
def test_t4_delete_from_card_removes_tile(dashboard: Page, clean_up):
    page = dashboard
    DashboardPage(page).create_testbed(NAME, activatable=False)

    board = DashboardPage(page)
    tile = board.testbed_entry(NAME)
    board.tile_icon(NAME, "Delete").click()
    board.confirm_button("Delete").click()
    expect(tile).to_have_count(0, timeout=10000)


@pytest.mark.hardware_free
def test_t4_delete_from_inside_edit_removes_tile(dashboard: Page, clean_up):
    board = DashboardPage(dashboard)
    board.create_testbed(NAME, activatable=False)

    board.open_editor(NAME)
    TestbedEditorPage(dashboard).delete_testbed()

    # Deleting from inside Edit navigates back to the dashboard.
    expect(board.marker).to_be_visible(timeout=10000)
    expect(board.testbed_entry(NAME)).to_have_count(0, timeout=10000)
