"""T8 — Traffic Load "Show load as" (%/Gbps/Mbps) converts values.

5.0.14 (probe 2026-10-26): one stream on Auto over a 10 Gbps port shows
100 (%), 10 as Gbps and 10000 as Mbps. The value converts rather than
resetting, like the Bandwidth unit in step 1 (T5).
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T8-UnitToggle"


@pytest.mark.hardware_free
def test_t8_unit_toggle_converts_share_value(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2))
    ed.add_stream("UDP", both_ways=False)
    share = ed.stream_share("udp-1")
    expect(share).to_have_attribute("placeholder", "100")

    ed.show_load_as("Gbps")
    expect(share).to_have_attribute("placeholder", "10")
    ed.show_load_as("Mbps")
    expect(share).to_have_attribute("placeholder", "10000")
    ed.show_load_as("%")
    expect(share).to_have_attribute("placeholder", "100")
