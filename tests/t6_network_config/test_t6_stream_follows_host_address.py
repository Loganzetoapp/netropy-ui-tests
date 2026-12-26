"""T6 — a stream follows its hosts: change a host's IP or MAC and every stream
that uses the host shows the new one at once.

5.0.35: a stream names its source and destination host, so there is no
destination address to keep in step by hand. (Replaces the tests of the 5.0.13
DST IP / Dest MAC auto-fill buttons, which copied the peer's address only when
clicked.)
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T6-HostFollow"
A, B = settings.DRAFT_PORTS


@pytest.mark.hardware_free
def test_t6_stream_destination_follows_the_hosts_ip(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B))
    ed.add_stream("UDP")
    ed.set_port_address(B, "10.0.9.9", 24)
    ed.open_step(3)
    expect(ed.stream_button(0, "Destination")).to_have_accessible_name(re.compile(r"\b10\.0\.9\.9\b"))


@pytest.mark.hardware_free
def test_t6_frames_carry_the_hosts_mac(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B))
    ed.add_stream("UDP")
    ed.open_step(2)
    mac = ed.source_mac_field(B)
    mac.fill("02:00:00:00:00:aa")
    mac.press("Tab")

    ed.open_step(3)
    stack = ed.open_protocol_stack(0)
    assert ed.stack_mac(stack, "Destination").input_value().lower() == "02:00:00:00:00:aa"
    ed.close_protocol_stack(stack)
