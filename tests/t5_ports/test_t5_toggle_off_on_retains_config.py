"""T5 — Toggling a configured port's USE off then on: is config remembered?

The plan asks to document and assert whether config clears or is
remembered. 5.0.9 remembered it. 5.0.14 clears it (probe 2026-10-26),
matching the step's own hint: "Turn a port on to add it, off to remove it
and its hosts". A port turned off and on again is back at the full link
(10 Gbps) with "bandwidth uses all of it".
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T5-TglRetain"


@pytest.mark.hardware_free
def test_t5_toggle_off_then_on_resets_bandwidth(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1,))
    ed.set_line_rate(1, 7)
    expect(ed.link_speed_switch(1)).to_have_attribute("aria-label", "Link speed 10 Gbps, bandwidth set lower")

    ed.set_port_enabled(1, False)
    expect(ed.bandwidth_field(1)).to_have_count(0)
    ed.set_port_enabled(1, True)

    expect(ed.bandwidth_field(1)).to_have_value("10")
    expect(ed.link_speed_switch(1)).to_have_attribute(
        "aria-label", "Link speed 10 Gbps, bandwidth uses all of it"
    )
