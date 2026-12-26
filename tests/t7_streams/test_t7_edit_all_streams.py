"""T7 — change every selected stream at once ("Edit N streams"), then one row
on its own.

5.0.35: select streams, then the toolbar's "Edit N streams" dialog changes
only what is switched on (frame size, load, direction, ...). (Replaces the
tests of 5.0.13's frame size "Apply to all" and its All Ports / Alternate /
Sequence buttons, which set every stream's port.)
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T7-EditStreams"
A, B = settings.DRAFT_PORTS


@pytest.fixture
def two_streams(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B))
    ed.add_stream("UDP", quantity=2)
    return ed


@pytest.mark.hardware_free
def test_t7_bulk_frame_size_then_one_row_on_its_own(two_streams):
    ed = two_streams
    ed.set_stream_frame_size(0, 512)
    expect(ed.stream_frame_size(1)).to_have_value("1500")

    ed.edit_all_streams(frame_size=900)
    expect(ed.stream_frame_size(0)).to_have_value("900")
    expect(ed.stream_frame_size(1)).to_have_value("900")

    ed.set_stream_frame_size(0, 777)
    expect(ed.stream_frame_size(0)).to_have_value("777")
    expect(ed.stream_frame_size(1)).to_have_value("900")


@pytest.mark.hardware_free
def test_t7_bulk_direction_picks_the_sending_port(two_streams):
    ed = two_streams
    for direction, senders in (("Left sends", ["udp-1", "udp-2"]), ("Right sends", []),
                               ("Both ways", ["udp-1", "udp-2"])):
        ed.edit_all_streams(direction=direction)
        assert ed.streams_sharing("A") == senders, f"{direction}: streams sending from port A"
    # Only the direction was switched on: the rest is as it was.
    ed.open_step(3)
    expect(ed.stream_frame_size(0)).to_have_value("1500")
