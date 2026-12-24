"""T7 — Step 3 (Streams): Add stream names each row automatically.

5.0.14 (probe 2026-10-26): the Add streams dialog proposes "udp-1" for
the first UDP stream, and a second Add stream gets "udp-2".
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T7-AddStream"


@pytest.mark.hardware_free
def test_t7_add_stream_names_auto_increment(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2), step=3)
    rows = ed.stream_rows()

    ed.add_stream("UDP")
    expect(rows).to_have_count(1)
    expect(ed.stream_name(0)).to_have_value("udp-1")

    ed.add_stream("UDP")
    expect(rows).to_have_count(2)
    expect(ed.stream_name(1)).to_have_value("udp-2")
