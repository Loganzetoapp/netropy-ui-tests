"""T7 — Duplicate a stream: distinct copy, name increments.

5.0.14 (probe 2026-10-26): a row's "Duplicate stream N" button adds an
immediate copy, no confirm. The copy takes the next default name
("udp-2"), where 5.0.9 named it "<original>-copy".
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T7-DupStream"


@pytest.mark.hardware_free
def test_t7_clone_stream_creates_distinct_named_copy(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2), step=3)
    rows = ed.stream_rows()
    ed.add_stream("UDP")
    expect(rows).to_have_count(1)

    ed.stream_button(0, "Duplicate").click()
    expect(rows).to_have_count(2)
    expect(ed.stream_name(0)).to_have_value("udp-1")
    expect(ed.stream_name(1)).to_have_value("udp-2")
