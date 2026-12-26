"""T10 — creating and deleting an unrelated testbed while another one runs.

The two share no name, ID or port. Up to 5.0.7 even that ended the live run
("Any backend write while a run is live can silently interrupt it"), which
made it a problem for everyone on a shared box; 5.0.35 leaves the run alone.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

LIVE_NAME = "T10-LiveCtrl"
UNRELATED_NAME = "T10-Unrelated"
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.22.1", cidr=25), B: PortSpec(rate=1, ip="10.0.22.2", cidr=25)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(5, 90, 5),
)


@pytest.mark.stateful
def test_t10_unrelated_action_during_live_run(dashboard: Page, traffic_engine):
    """Correct behaviour: creating and deleting an unrelated draft (no
    shared name, ID or ports) has no effect on a live run."""
    board = traffic_engine.dashboard
    traffic_engine.create(LIVE_NAME, SPEC)
    traffic_engine.start(LIVE_NAME)
    board.open()
    board.keeps_running(LIVE_NAME, 5)

    board.remove_testbed(UNRELATED_NAME)
    board.create_testbed(UNRELATED_NAME)
    board.remove_testbed(UNRELATED_NAME)

    board.keeps_running(LIVE_NAME, 30)
    board.tile_button(LIVE_NAME, "Stats").click()
    row = traffic_engine.runs.wait_for_run_to_finish(1, timeout=SPEC.run_seconds * 1000 + 180_000)
    result = traffic_engine.result(LIVE_NAME, row, expected_seconds=SPEC.run_seconds)
    result.assert_passed()
    result.assert_full_length(SPEC.run_seconds)
