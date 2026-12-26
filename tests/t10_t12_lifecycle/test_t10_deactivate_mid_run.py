"""T10 — Deactivate while traffic is running.

5.0.35 doesn't allow it: the editor's Options -> Deactivate is disabled until
the traffic is stopped ("Stop the traffic first"), and the run goes on. Once
it is stopped, Deactivate needs no confirm: the ports are free again, and the
configuration and the saved run stay.

Up to 5.0.7 the editor bar's Deactivate ended the run without a Stop, and the
run may not have been saved (finding "Deactivate mid-run behaves differently
from Stop mid-run", fixed by this).

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-DeactLive"
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(5, 90, 5),
)


@pytest.mark.stateful
def test_t10_deactivate_needs_the_traffic_stopped_first(dashboard: Page, traffic_engine):
    board, ed = traffic_engine.dashboard, traffic_engine.editor
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.start(TESTBED_NAME)
    board.open()
    board.keeps_running(TESTBED_NAME, 5)

    board.open_editor(TESTBED_NAME)
    deactivate = ed.options_item("Deactivate")
    expect(deactivate).to_have_attribute("aria-disabled", "true")
    expect(deactivate).to_have_attribute("data-tt", "Stop the traffic first")
    ed.close_options()
    board.open()
    board.keeps_running(TESTBED_NAME, 5)

    board.stop_from_tile(TESTBED_NAME)
    board.wait_for_saved_runs(TESTBED_NAME, 1)
    board.open_editor(TESTBED_NAME)
    ed.deactivate()
    board.open()
    expect(board.state_cell(TESTBED_NAME, "inactive")).to_be_visible()
    for port in (A, B):
        expect(board.port_row(port).get_by_text("Unreserved", exact=True)).to_be_visible(timeout=10_000)

    # The stopped run is still there. No run-length check: it was cut short on purpose.
    board.open_stats(TESTBED_NAME)
    row = traffic_engine.runs.wait_for_run_to_finish(run_number=1, timeout=30_000)
    traffic_engine.result(TESTBED_NAME, row, label="stopped, then deactivated").assert_passed()
