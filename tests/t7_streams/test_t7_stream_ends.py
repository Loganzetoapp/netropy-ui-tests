"""T7 — a stream can't be sent to the host it comes from.

5.0.35: a stream's Source and Destination lists show every host, with the one
at the stream's other end disabled; the destination can also be External.
(Replaces the test of the 5.0.13 per-port Peer Port list, which left out the
port itself.)
"""
import pytest
from playwright.sync_api import Page

from libraries import DashboardPage, settings

NAME = "T7-StreamEnds"
A, B = settings.DRAFT_PORTS


@pytest.mark.hardware_free
def test_t7_source_and_destination_exclude_each_other(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B))
    ed.add_stream("UDP")  # A1 to B1
    assert ed.stream_end_options(0, "Destination") == {"A1": False, "B1": True, "External": True}
    assert ed.stream_end_options(0, "Source") == {"A1": True, "B1": False}
