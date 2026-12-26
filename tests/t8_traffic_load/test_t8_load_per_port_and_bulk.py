"""T8 — Traffic Load lists, for each port, only the streams that port sends,
and a bulk edit sets every selected stream's share.

5.0.35. (Replaces the tests of 5.0.13's Traffic profile donut with its port
selector, and of its "Edit all" Stream Bandwidth window. The share fields are
always editable now: test_t8_stream_mix_rebalances.py types in them.)
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T8-PortLoad"
A, B = settings.DRAFT_PORTS


@pytest.fixture
def two_streams(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B))
    ed.add_stream("UDP", quantity=2)
    return ed


@pytest.mark.hardware_free
def test_t8_each_port_lists_only_the_streams_it_sends(two_streams):
    ed = two_streams
    assert ed.streams_sharing("A") == ed.streams_sharing("B") == ["udp-1", "udp-2"]

    ed.set_stream_direction(0, f"{A}->{B}")
    ed.set_stream_direction(1, f"{B}->{A}")
    assert ed.streams_sharing("A") == ["udp-1"]
    assert ed.streams_sharing("B") == ["udp-2"]
    # Each now has its port to itself.
    expect(ed.stream_share("udp-1", "A")).to_have_attribute("placeholder", "100")
    expect(ed.stream_share("udp-2", "B")).to_have_attribute("placeholder", "100")


@pytest.mark.hardware_free
def test_t8_bulk_load_sets_every_streams_share(two_streams):
    ed = two_streams
    ed.edit_all_streams(load_pct=40)
    for stream in ("udp-1", "udp-2"):
        expect(ed.stream_share(stream, "A")).to_have_value("40")
