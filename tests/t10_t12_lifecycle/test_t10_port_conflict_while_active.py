"""T10 — a second testbed that wants the ports of a running one.

5.0.35 refuses it up front: in the second testbed's Ports step each port reads
"Running · <first testbed>", and once picked "This testbed can't activate until
it stops"; the Ports tab turns ✗ and Start is disabled. The first testbed runs
on. (Up to 5.0.7 the ports could be picked and Start failed with no message:
that finding is fixed.)

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_A_NAME = "T10-Conflict-A"
TESTBED_B_NAME = "T10-Conflict-B"
SPEC_A = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.7.1", cidr=25), B: PortSpec(rate=1, ip="10.0.7.2", cidr=25)},
    streams=[StreamSpec("UDP")], frame_size=1000, ramp=(5, 90, 5),
)


@pytest.mark.stateful
def test_t10_port_conflict_while_active(dashboard: Page, traffic_engine):
    """While A runs, B's editor names A on both ports, says why B can't
    activate, and keeps Start off; A keeps running."""
    board, ed = traffic_engine.dashboard, traffic_engine.editor
    traffic_engine.create(TESTBED_A_NAME, SPEC_A)
    traffic_engine.start(TESTBED_A_NAME)

    board.open()
    board.remove_testbed(TESTBED_B_NAME)
    board.create_testbed(TESTBED_B_NAME)
    traffic_engine.created.append(TESTBED_B_NAME)
    board.open_editor(TESTBED_B_NAME)
    ed.open_step(1)
    for port in (A, B):
        expect(ed.port_row(port)).to_contain_text(TESTBED_A_NAME)
    ed.enable_ports((A, B))
    for port in (A, B):
        expect(ed.port_row(port)).to_contain_text("can't activate until it stops")
    ed.add_stream("UDP")
    expect(ed.step_tab(1)).to_contain_text("✗")
    expect(ed.start_button).to_be_disabled()

    board.open()
    expect(board.state_cell(TESTBED_B_NAME, "inactive")).to_be_visible()
    board.keeps_running(TESTBED_A_NAME, 20)
