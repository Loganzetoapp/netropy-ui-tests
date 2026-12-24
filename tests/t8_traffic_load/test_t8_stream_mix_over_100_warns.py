"""T8 — Setting a stream's share over 100% of its port.

The plan asks to document block vs warn vs rebalance. 5.0.9 warned and
let shares exceed 100%. 5.0.14 (probe 2026-10-26) clamps: with 2 streams,
150 on the first becomes 100 and the second gets 0, with no warning.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T8-MixOver100"


@pytest.mark.hardware_free
def test_t8_share_over_100_percent_is_clamped(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2))
    ed.add_stream("UDP", both_ways=False)
    ed.add_stream("UDP", both_ways=False)

    share = ed.stream_share("udp-1")
    share.fill("150")
    share.press("Tab")
    expect(share).to_have_value("100")
    expect(ed.stream_share("udp-2")).to_have_attribute("placeholder", "0")
