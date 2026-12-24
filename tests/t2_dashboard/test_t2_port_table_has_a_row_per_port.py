"""T2 dashboard smoke — the Ports table has one row per port the unit has.

The count comes from the Controller (read-only), so it holds on any model:
NTG10G4 had 8 rows, NTG10G2 (5.0.15) has 4. If this passes, auth,
fixtures, and connectivity all work.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings
from ntg_api import NtgApi


@pytest.mark.smoke
@pytest.mark.hardware_free
def test_t2_port_table_has_a_row_per_port(dashboard: Page):
    ports = [p["port-id"] for p in NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS).ports()]
    assert ports, "the Controller reports no ports"
    page = DashboardPage(dashboard)
    for n in ports:
        expect(page.port_row(n)).to_be_visible()
    expect(page.port_row(max(ports) + 1)).to_have_count(0)
