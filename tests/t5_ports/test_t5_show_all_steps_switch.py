"""T5 — the editor's "Show all steps" switch: all four steps on one page, or
one at a time, showing the same configuration.

5.0.35. On is the default. Off drops the step headers and shows only the step
whose tab is picked. (Replaces the tests of two pairs of views 5.0.14
removed: the Ports step's Roster / Topology and step 2's Cards / Table.)
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T5-AllSteps"
A, B = settings.DRAFT_PORTS


@pytest.mark.hardware_free
def test_t5_one_step_at_a_time_shows_only_the_picked_step(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B), step=1)
    expect(ed.port_row(A)).to_be_visible()

    ed.show_all_steps(False)
    ed.step_tab(2).click()
    expect(ed.ip_address_field(A)).to_be_visible()
    expect(ed.port_row(A)).to_be_hidden()

    ed.step_tab(1).click()
    expect(ed.port_row(A)).to_be_visible()
    expect(ed.ip_address_field(A)).to_be_hidden()

    ed.show_all_steps(True)
    for step in ed.STEP_TITLES:
        expect(ed.step_header(step)).to_be_visible()


@pytest.mark.hardware_free
def test_t5_an_edit_in_one_view_shows_in_the_other(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(A, B), step=2)
    ed.set_port_address(A, "10.5.5.5", 24)

    ed.show_all_steps(False)
    ed.step_tab(2).click()
    expect(ed.ip_address_field(A)).to_have_value("10.5.5.5")
    ed.ip_address_field(A).fill("10.5.5.6")
    ed.ip_address_field(A).press("Tab")

    ed.show_all_steps(True)
    ed.open_step(2)
    expect(ed.ip_address_field(A)).to_have_value("10.5.5.6")
