"""T10 — stop and restart the same active testbed, back to back.

    Start -> traffic flows -> Stop -> Start -> traffic flows -> Stop
    -> Start -> traffic flows -> runs to its natural end

Every Start after the first is on a testbed that is already active, so there
is no "Testbed is Inactive" popup and no second activation. After each Start
both ports must really send and receive (their one-second rates, so figures
left from the run before don't count), and at the end the run history has
exactly one row per cycle, each with its own start time.

Stateful: generates real traffic, three runs on one testbed.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-RapidCycle"
# 60 s: long enough to stop twice well clear of the natural end.
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(5, 50, 5),
)


@pytest.mark.stateful
def test_t10_rapid_stop_restart_cycle(dashboard: Page, traffic_engine):
    board, runs = traffic_engine.dashboard, traffic_engine.runs
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.editor.save()
    board.open()

    for cycle in (1, 2, 3):
        board.start_from_tile(TESTBED_NAME)
        board.open_stats(TESTBED_NAME)
        for port in (A, B):
            runs.wait_for_traffic(port)
        board.open()
        if cycle < 3:
            board.keeps_running(TESTBED_NAME, 10)
            board.stop_from_tile(TESTBED_NAME, timeout=20_000)
        else:
            expect(board.is_running(TESTBED_NAME)).to_have_count(0, timeout=SPEC.run_seconds * 1000 + 60_000)
        board.wait_for_saved_runs(TESTBED_NAME, cycle)

    board.open_stats(TESTBED_NAME)
    runs.wait_for_run_to_finish(run_number=3, timeout=30_000)
    expect(runs.rows()).to_have_count(3)
    started = [runs.started(runs.run_row(n)) for n in (1, 2, 3)]
    assert len(set(started)) == 3, f"expected 3 different start times, got {started}"

    # Summary sheet: the third run, which ran to its own end.
    result = traffic_engine.result(TESTBED_NAME, runs.run_row(3), label="cycle 3",
                                   expected_seconds=SPEC.run_seconds)
    result.assert_passed()
    result.assert_full_length(SPEC.run_seconds)
