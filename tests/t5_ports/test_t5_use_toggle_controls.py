"""T5 — Ports step: the USE toggle adds and removes the port's controls.

5.0.14 (probe 2026-10-26): a port that is off shows only its status and
link speed, with "—" for Bandwidth and no controls. Turning it on adds it
as port A, with a Link speed switch and the Bandwidth value + unit.
Turning it off removes them again. Toggling USE sends nothing to the unit
(no reservation), so this is hardware_free.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, TestbedEditorPage

NAME = "T5-UseToggle"


@pytest.mark.hardware_free
def test_t5_use_toggle_adds_and_removes_row_controls(dashboard: Page, clean_up):
    DashboardPage(dashboard).open_draft(NAME)
    ed = TestbedEditorPage(dashboard)

    # USE off (default): no bandwidth controls.
    expect(ed.bandwidth_field(1)).to_have_count(0)
    expect(ed.bandwidth_unit(1)).to_have_count(0)
    expect(ed.link_speed_switch(1)).to_have_count(0)

    ed.set_port_enabled(1, True)
    assert ed.port_letter(1) == "A"
    expect(ed.bandwidth_field(1)).to_be_visible()
    expect(ed.bandwidth_unit(1)).to_be_enabled()
    expect(ed.link_speed_switch(1)).to_be_visible()

    ed.set_port_enabled(1, False)
    expect(ed.bandwidth_field(1)).to_have_count(0)
    expect(ed.link_speed_switch(1)).to_have_count(0)
