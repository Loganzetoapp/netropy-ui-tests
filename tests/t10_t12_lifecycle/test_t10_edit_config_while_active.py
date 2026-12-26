"""T10 — editing a testbed while its traffic runs.

The editor stays open to changes during a run, and Save is accepted. That must
not touch the run: the change is for the next one. Up to 5.0.7 it ended the
live run within seconds and the run lost its result ("Any backend write while
a run is live can silently interrupt it"); 5.0.35 leaves it alone.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-EditLive"
EDITED_FRAME_SIZE = 800
# 5/90/5 = 100s: room to act mid-run.
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.13.1", cidr=25), B: PortSpec(rate=1, ip="10.0.13.2", cidr=25)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(5, 90, 5),
)


@pytest.mark.stateful
def test_t10_edit_config_while_active(dashboard: Page, traffic_engine):
    """Correct behaviour: editing a live testbed's frame size and saving
    either is refused, or applies to the next run; the live run keeps
    going to its natural end and its result is saved."""
    board, ed = traffic_engine.dashboard, traffic_engine.editor
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.start(TESTBED_NAME)
    board.open()
    board.keeps_running(TESTBED_NAME, 5)

    board.open_editor(TESTBED_NAME)
    ed.set_stream_frame_size(0, EDITED_FRAME_SIZE)
    ed.save()
    board.open()

    board.keeps_running(TESTBED_NAME, 30)
    board.tile_button(TESTBED_NAME, "Stats").click()
    row = traffic_engine.runs.wait_for_run_to_finish(1, timeout=SPEC.run_seconds * 1000 + 180_000)
    result = traffic_engine.result(TESTBED_NAME, row, expected_seconds=SPEC.run_seconds)
    result.assert_passed()
    result.assert_full_length(SPEC.run_seconds)
