"""T6 — Step 2 (Network Configuration): host-count math.

5.0.14 (probe 2026-10-26): a host's "More" panel holds the count. Hosts
is a number you set (default 1) out of a maximum the prefix allows, shown
as "/ N", and the panel's header shows the mask and, for several hosts,
"N IPs · first – last". /32 locks Hosts at 1.

5.0.9 computed usable hosts (/25 -> 126). 5.0.14 offers the raw block
size as the maximum (/25 -> "/ 128"), which counts the network and
broadcast addresses. test_t6_host_count_25_allows_126_hosts keeps the
plan's expectation, so it fails on 5.0.14: reported, pending a decision
on whether that's a product bug.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T6-HostCount"


def _host_panel(page, cidr):
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=2)
    ed.network_row(1).get_by_role("combobox", name="Prefix").select_option(str(cidr))
    return ed.host_details(1)


@pytest.mark.hardware_free
def test_t6_host_count_default_32_is_one_host(dashboard: Page, clean_up):
    panel = _host_panel(dashboard, 32)
    hosts = panel.get_by_role("textbox", name="Hosts", exact=True)
    expect(hosts).to_have_value("1")
    expect(hosts).to_be_disabled()
    expect(panel).to_contain_text("/ 1")
    expect(panel).to_contain_text("Mask 255.255.255.255")


@pytest.mark.hardware_free
def test_t6_host_count_31_is_two_hosts(dashboard: Page, clean_up):
    panel = _host_panel(dashboard, 31)
    hosts = panel.get_by_role("textbox", name="Hosts", exact=True)
    expect(hosts).to_be_enabled()
    expect(panel).to_contain_text("/ 2")
    hosts.fill("2")
    hosts.press("Tab")
    expect(panel).to_contain_text("2 IPs · 10.0.1.10 – 10.0.1.11")


@pytest.mark.hardware_free
def test_t6_host_count_25_allows_126_hosts(dashboard: Page, clean_up):
    panel = _host_panel(dashboard, 25)
    expect(panel).to_contain_text("Mask 255.255.255.128")
    # A /25 has 126 usable host addresses (128 minus network and broadcast).
    expect(panel).to_contain_text("/ 126")
