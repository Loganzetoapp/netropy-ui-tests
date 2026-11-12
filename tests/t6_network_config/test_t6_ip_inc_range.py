"""T6 — IP step interacts with the host range correctly.

5.0.14 (probe 2026-10-26): the host panel's "IP step per host" spaces the
hosts' addresses. Changing it moves the range's end address, not the
host count: 5 hosts from 10.0.1.10 at step 1 end at .14, at step 5 at .30.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T6-IPInc"


def _five_hosts(page):
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=2)
    ed.network_row(1).get_by_role("combobox", name="Prefix").select_option("24")
    panel = ed.host_details(1)
    hosts = panel.get_by_role("textbox", name="Hosts", exact=True)
    hosts.fill("5")
    hosts.press("Tab")
    return panel


@pytest.mark.hardware_free
def test_t6_ip_step_defaults_to_one(dashboard: Page, clean_up):
    panel = _five_hosts(dashboard)
    expect(panel.get_by_role("textbox", name="IP step per host")).to_have_value("1")
    expect(panel).to_contain_text("5 IPs · 10.0.1.10 – 10.0.1.14")


@pytest.mark.hardware_free
def test_t6_ip_step_changes_range_end_not_host_count(dashboard: Page, clean_up):
    panel = _five_hosts(dashboard)
    step = panel.get_by_role("textbox", name="IP step per host")
    step.fill("5")
    step.press("Tab")
    expect(panel).to_contain_text("5 IPs · 10.0.1.10 – 10.0.1.30")
    expect(panel.get_by_role("textbox", name="Hosts", exact=True)).to_have_value("5")
