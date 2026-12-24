"""T9 — Save current port config as a network profile from the editor.

5.0.14 (probe 2026-10-26): step 1's "Save as" opens the dialog "Save as a
new network profile" (Name, prefilled "<testbed>-net", 16 chars max).
Saving adds it to the editor's "Network profile" dropdown (which stays on
"None (set up by hand)") and, since profiles are a dashboard-global list,
to the dashboard's Network Profiles table for everyone, as "2 ports
2 hosts 0 paths". Cleanup touches only this test's own named profile.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T9-SaveProfile"
PROFILE_NAME = "T9-SaveProf-net"
CLEANUP_NAMES = [NAME]


@pytest.fixture
def profile_clean_up(dashboard: Page):
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)
    yield
    DashboardPage(dashboard).remove_profile(PROFILE_NAME)


@pytest.mark.hardware_free
def test_t9_save_profile_from_wizard_appears_everywhere(dashboard: Page, clean_up, profile_clean_up):
    board = DashboardPage(dashboard)
    ed = board.open_draft(NAME, ports=(1, 2))
    ed.save_network_profile(PROFILE_NAME)

    board.open()
    row = board.profile_row(PROFILE_NAME)
    expect(row).to_have_count(1, timeout=10000)
    expect(row).to_contain_text("2 ports")
    expect(row).to_contain_text("2 hosts")
