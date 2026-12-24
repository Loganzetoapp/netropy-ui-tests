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


def _enter(page, field_name, text):
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=2)
    field = ed.network_row(1).get_by_role("textbox", name=field_name)
    field.fill(text)
    field.press("Tab")
    return ed, field


@pytest.mark.hardware_free
def test_t6_malformed_source_ip_is_flagged(dashboard: Page, clean_up):
    ed, ip = _enter(dashboard, "IP address", "not.an.ip")
    expect(ip).to_have_attribute("aria-invalid", "true")
    expect(ed.host_details(1).get_by_role("alert")).to_have_text("Enter an IPv4 address")


@pytest.mark.hardware_free
def test_t6_out_of_range_octet_is_flagged(dashboard: Page, clean_up):
    ed, ip = _enter(dashboard, "IP address", "10.0.0.999")
    expect(ip).to_have_attribute("aria-invalid", "true")
    expect(ed.host_details(1).get_by_role("alert")).to_have_text("Enter an IPv4 address")


@pytest.mark.hardware_free
def test_t6_bad_mac_format_is_flagged(dashboard: Page, clean_up):
    ed, mac = _enter(dashboard, "Source MAC", "zz:zz:zz:zz:zz:zz")
    expect(mac).to_have_attribute("aria-invalid", "true")
    expect(ed.host_details(1).get_by_role("alert")).to_have_text(
        "Enter a MAC like 02:00:00:00:00:01"
    )
