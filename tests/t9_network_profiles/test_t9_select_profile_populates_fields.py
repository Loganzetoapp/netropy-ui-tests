"""T9 — Selecting a saved network profile in a new testbed populates it.

5.0.14 (probe 2026-10-26): picking a saved profile from step 1's
"Network profile" dropdown on a different, fresh testbed turns on each
port the profile has (and brings its hosts), not just a label change.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

SOURCE_TESTBED = "T9-ProfSource"
TARGET_TESTBED = "T9-ProfTarget"
PROFILE_NAME = "T9-SelProf-net"
CLEANUP_NAMES = [SOURCE_TESTBED, TARGET_TESTBED]


@pytest.fixture
def profile_clean_up(dashboard: Page):
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)
    yield
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)


@pytest.mark.hardware_free
def test_t9_selecting_profile_populates_ports(dashboard: Page, clean_up, profile_clean_up):
    board = DashboardPage(dashboard)
    board.open_draft(SOURCE_TESTBED, ports=(1, 2)).save_network_profile(PROFILE_NAME)

    ed = board.open_draft(TARGET_TESTBED)
    assert ed.enabled_ports() == []
    ed.select_network_profile(PROFILE_NAME)

    expect(ed.port_row(1).get_by_role("checkbox")).to_be_checked()
    expect(ed.port_row(2).get_by_role("checkbox")).to_be_checked()
    assert ed.enabled_ports() == [1, 2]
