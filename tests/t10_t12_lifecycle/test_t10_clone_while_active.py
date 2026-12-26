"""T10 — cloning a testbed while its traffic runs.

The clone is an inactive draft without ports, and the run it was made during
goes on to its end. Up to 5.0.7 cloning ended the live run within seconds
("Any backend write while a run is live can silently interrupt it"); 5.0.35
leaves it alone.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-CloneX"
CLONE_NAME = "T10-CloneX-copy"
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.17.1", cidr=25), B: PortSpec(rate=1, ip="10.0.17.2", cidr=25)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(5, 90, 5),
)


@pytest.mark.stateful
def test_t10_clone_while_active(dashboard: Page, traffic_engine):
    """Correct behaviour: cloning a live testbed gives an inactive,
    port-free draft, and the original's run is untouched."""
    board = traffic_engine.dashboard
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.start(TESTBED_NAME)
    board.open()
    board.keeps_running(TESTBED_NAME, 5)

    board.remove_testbed(CLONE_NAME)
    clone = board.clone_testbed(TESTBED_NAME, CLONE_NAME)
    traffic_engine.created.append(CLONE_NAME)
    expect(clone.get_by_role("button", name="Stop", exact=True)).to_have_count(0)
    expect(clone.get_by_role("button", name="Start", exact=True)).to_be_visible()

    board.keeps_running(TESTBED_NAME, 30)
    board.tile_button(TESTBED_NAME, "Stats").click()
    row = traffic_engine.runs.wait_for_run_to_finish(1, timeout=SPEC.run_seconds * 1000 + 180_000)
    result = traffic_engine.result(TESTBED_NAME, row, expected_seconds=SPEC.run_seconds)
    result.assert_passed()
    result.assert_full_length(SPEC.run_seconds)
