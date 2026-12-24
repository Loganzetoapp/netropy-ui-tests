"""T5 — Bandwidth (5.0.9's Line Rate) validation: 0, negative, above the
link, non-numeric.

5.0.9 cleared 0 and negatives on blur, had no upper bound, and blocked
letters (a number input). 5.0.14's Bandwidth is a text field (inputmode
decimal), read-only until the Link speed switch unlocks it. Probe
2026-10-26: "0", "-5", "15" (over a 10 Gbps link) and "abc" all stay in
the field after blur, with no error, while the switch still reads
"bandwidth uses all of it": the value shown is not the one in use, and
nothing says so. Other 5.0.14 fields flag bad input (frame size, IP and
MAC set aria-invalid), so these tests expect the same here and fail on
5.0.14: reported as a finding, not bent to pass.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T5-LineRate"


def _enter(page, value):
    ed = DashboardPage(page).open_draft(NAME, ports=(1,))
    ed.link_speed_switch(1).click()
    field = ed.bandwidth_field(1)
    expect(field).to_be_editable()
    field.fill(value)
    field.press("Tab")
    return field


@pytest.mark.hardware_free
def test_t5_line_rate_zero_is_rejected(dashboard: Page, clean_up):
    field = _enter(dashboard, "0")
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t5_line_rate_negative_is_rejected(dashboard: Page, clean_up):
    field = _enter(dashboard, "-5")
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t5_line_rate_above_link_speed_is_rejected(dashboard: Page, clean_up):
    field = _enter(dashboard, "15")  # Gbps, on a 10 Gbps link
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t5_line_rate_non_numeric_is_rejected(dashboard: Page, clean_up):
    field = _enter(dashboard, "abc")
    expect(field).to_have_attribute("aria-invalid", "true")
