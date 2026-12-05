"""T2 dashboard smoke — dashboard loads with header and the Ports card.

If this passes, auth, fixtures, and connectivity all work.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage


@pytest.mark.smoke
@pytest.mark.hardware_free
def test_t2_dashboard_loads(dashboard: Page):
    expect(dashboard.get_by_text("Netropy Traffic Generator", exact=True)).to_be_visible()
    expect(DashboardPage.loaded_marker(dashboard)).to_be_visible()
