"""T8 — Step 4 (Traffic Load): stream shares split evenly and rebalance.

5.0.14 (probe 2026-10-26): each stream's share of a port is a field left
empty while on Auto, with the computed share as its placeholder. Adding
streams splits a port evenly (1 = 100, 2 = 50/50, 3 = 33.33 each).
Setting one stream's share gives the rest of the port to the streams
still on Auto (2 streams, udp-1 at 70 -> udp-2 30).
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T8-MixRebal"


@pytest.mark.hardware_free
def test_t8_stream_mix_splits_evenly_on_add(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2))
    ed.add_stream("UDP", both_ways=False)
    expect(ed.stream_share("udp-1")).to_have_attribute("placeholder", "100")

    ed.add_stream("UDP", both_ways=False)
    for name in ("udp-1", "udp-2"):
        expect(ed.stream_share(name)).to_have_attribute("placeholder", "50")

    ed.add_stream("UDP", both_ways=False)
    for name in ("udp-1", "udp-2", "udp-3"):
        expect(ed.stream_share(name)).to_have_attribute("placeholder", "33.33")


@pytest.mark.hardware_free
def test_t8_editing_one_share_rebalances_the_other(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2))
    ed.add_stream("UDP", both_ways=False)
    ed.add_stream("UDP", both_ways=False)

    share = ed.stream_share("udp-1")
    share.fill("70")
    share.press("Tab")
    expect(share).to_have_value("70")
    expect(ed.stream_share("udp-2")).to_have_value("")
    expect(ed.stream_share("udp-2")).to_have_attribute("placeholder", "30")
