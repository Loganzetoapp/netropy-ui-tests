"""T5 — Network profile dropdown default state and "Save as".

5.0.14 (probe 2026-10-26): the dropdown is the "Network profile" combobox,
defaulting to "None (set up by hand)", followed by any saved profiles
(the box is shared, so others' profiles may be listed). "Save as" is
always shown now, even with no port on. Actually saving or selecting a
profile is T9's job.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T5-NetProfile"


@pytest.mark.hardware_free
def test_t5_network_profile_dropdown_default_state(dashboard: Page, clean_up):
    page = dashboard
    DashboardPage(page).open_draft(NAME)

    profile_select = page.get_by_role("combobox", name="Network profile")
    expect(profile_select.locator("option:checked")).to_have_text("None (set up by hand)")
    assert profile_select.locator("option").first.inner_text() == "None (set up by hand)"
    expect(page.get_by_role("button", name="Save as", exact=True)).to_be_visible()
