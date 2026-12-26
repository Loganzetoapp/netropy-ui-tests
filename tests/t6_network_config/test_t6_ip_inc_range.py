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
    """Port 1's More panel, its Hosts field and its IP step field, with 5
    hosts set. Found before the edit, so a panel that closes on one fails."""
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=2)
    ed.prefix_select(1).select_option("24")
    panel, hosts, step = ed.host_details(1), ed.host_count_field(1), ed.ip_step_field(1)
    hosts.fill("5")
    hosts.press("Tab")
    return panel, hosts, step


@pytest.mark.hardware_free
def test_t6_ip_step_defaults_to_one(dashboard: Page, clean_up):
    panel, _, step = _five_hosts(dashboard)
    expect(step).to_have_value("1")
    expect(panel).to_contain_text("5 IPs · 10.0.1.10 – 10.0.1.14")


@pytest.mark.hardware_free
def test_t6_ip_step_changes_range_end_not_host_count(dashboard: Page, clean_up):
    panel, hosts, step = _five_hosts(dashboard)
    step.fill("5")
    step.press("Tab")
    expect(panel).to_contain_text("5 IPs · 10.0.1.10 – 10.0.1.30")
    expect(hosts).to_have_value("5")
