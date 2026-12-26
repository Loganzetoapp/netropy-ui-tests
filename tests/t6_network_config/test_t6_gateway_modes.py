"""T6 — a host's gateway: None, Static (IP and MAC) or ARP (IP, the MAC is
asked for on the wire).

5.0.35: switching between Static and ARP keeps the gateway IP, and Static
without a MAC marks the step ✗ with "Enter the gateway MAC, or clear it to use
ARP". (Replaces the test of the 5.0.13 Gateway / Dest MAC toggle.)
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T6-GatewayMode"
A, B = settings.DRAFT_PORTS


@pytest.mark.hardware_free
def test_t6_gateway_ip_is_kept_between_arp_and_static(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B), step=2)
    ed.set_gateway_mode(A, "ARP")
    ip = ed.gateway_field(A, "IP")
    ip.fill("10.0.1.7")
    ip.press("Tab")
    expect(ed.gateway_field(A, "MAC")).to_have_count(0)
    expect(ed.step_tab(2)).to_contain_text("✓")

    ed.set_gateway_mode(A, "Static")
    expect(ip).to_have_value("10.0.1.7")
    expect(ed.step_tab(2)).to_contain_text(re.compile("Enter the gateway MAC"))
    mac = ed.gateway_field(A, "MAC")
    mac.fill("02:00:00:00:00:77")
    mac.press("Tab")
    expect(ed.step_tab(2)).to_contain_text("✓")

    ed.set_gateway_mode(A, "ARP")
    expect(ip).to_have_value("10.0.1.7")


@pytest.mark.hardware_free
def test_t6_no_gateway_has_no_gateway_fields(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B), step=2)
    ed.set_gateway_mode(A, "Static")
    expect(ed.gateway_field(A, "IP")).to_be_visible()
    ed.set_gateway_mode(A, "None")
    expect(ed.gateway_field(A, "IP")).to_have_count(0)
    expect(ed.gateway_field(A, "MAC")).to_have_count(0)
    expect(ed.step_tab(2)).to_contain_text("✓")
