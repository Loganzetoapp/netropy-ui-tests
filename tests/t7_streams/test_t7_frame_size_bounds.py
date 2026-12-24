"""T7 — Frame size bounds: below 64, above the jumbo max (9216), non-numeric.

5.0.9 accepted anything. 5.0.14 (probe 2026-10-26): the field is a text
box (maxlength 4) whose tooltip says "at least 64 bytes", and it flags
bad input with aria-invalid: 32 is flagged, "abc" becomes 0 and is
flagged; 64 and 9216 are fine.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T7-FrameBounds"


def _frame_size(page, value):
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=3)
    ed.add_stream("UDP")
    field = ed.stream_frame_size(0)
    field.fill(value)
    field.press("Tab")
    return field


@pytest.mark.hardware_free
def test_t7_frame_size_below_64_is_flagged(dashboard: Page, clean_up):
    field = _frame_size(dashboard, "32")
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t7_frame_size_above_9216_is_flagged(dashboard: Page, clean_up):
    field = _frame_size(dashboard, "9300")
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t7_frame_size_non_numeric_is_flagged(dashboard: Page, clean_up):
    field = _frame_size(dashboard, "abc")
    expect(field).to_have_value("0")
    expect(field).to_have_attribute("aria-invalid", "true")


@pytest.mark.hardware_free
def test_t7_frame_size_jumbo_max_is_accepted(dashboard: Page, clean_up):
    field = _frame_size(dashboard, "9216")
    expect(field).to_have_value("9216")
    expect(field).not_to_have_attribute("aria-invalid", "true")
