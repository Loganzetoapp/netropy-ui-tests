"""T6 — Invalid IP/MAC input is flagged.

5.0.9 had no client-side validation. 5.0.14 (probe 2026-10-26) flags
"not.an.ip", "10.0.0.999" and "zz:zz:zz:zz:zz:zz": the field is marked
aria-invalid and the host's panel shows an alert ("Enter an IPv4
address" / "Enter a MAC like 02:00:00:00:00:01"). The text stays as typed
(the MAC is upper-cased).
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T6-InvalidInput"


def _step_2(page):
    return DashboardPage(page).open_draft(NAME, ports=(1, 2), step=2)


def _enter(field, text):
    field.fill(text)
    field.press("Tab")
    return field


@pytest.mark.hardware_free
def test_t6_malformed_source_ip_is_flagged(dashboard: Page, clean_up):
    ed = _step_2(dashboard)
    ip = _enter(ed.ip_address_field(1), "not.an.ip")
    expect(ip).to_have_attribute("aria-invalid", "true")
    expect(ed.host_alert(1)).to_have_text("Enter an IPv4 address")


@pytest.mark.hardware_free
def test_t6_out_of_range_octet_is_flagged(dashboard: Page, clean_up):
    ed = _step_2(dashboard)
    ip = _enter(ed.ip_address_field(1), "10.0.0.999")
    expect(ip).to_have_attribute("aria-invalid", "true")
    expect(ed.host_alert(1)).to_have_text("Enter an IPv4 address")


@pytest.mark.hardware_free
def test_t6_bad_mac_format_is_flagged(dashboard: Page, clean_up):
    ed = _step_2(dashboard)
    mac = _enter(ed.source_mac_field(1), "zz:zz:zz:zz:zz:zz")
    expect(mac).to_have_attribute("aria-invalid", "true")
    expect(ed.host_alert(1)).to_have_text(
        "Enter a MAC like 02:00:00:00:00:01"
    )
