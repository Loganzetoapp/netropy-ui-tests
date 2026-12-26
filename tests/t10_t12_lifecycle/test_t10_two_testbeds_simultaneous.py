"""T10 — two testbeds running at the same time on different ports.

A (UDP) starts first with a long hold, so it is still running when B (TCP) has
been built and started. Both must be live at the same moment, and both runs
must hold up on their own.

Needs two cabled port pairs: NTG_TRAFFIC_PORTS and NTG_SECOND_TRAFFIC_PORTS in
.env. A unit with two ports (.135) can't run it, so there it skips.

Stateful: generates real traffic on two testbeds at once.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

FIRST = settings.TRAFFIC_PORTS
SECOND = settings.SECOND_TRAFFIC_PORTS

TESTBED_A_NAME = "T10-Concur-A"
TESTBED_B_NAME = "T10-Concur-B"
# A's long hold keeps it live while B is built and started.
SPEC_A = TestbedSpec(ports={port: PortSpec(rate=1) for port in FIRST},
                     streams=[StreamSpec("UDP")], frame_size=1500, ramp=(15, 180, 15))
SPEC_B = TestbedSpec(ports={port: PortSpec(rate=1) for port in SECOND},
                     streams=[StreamSpec("TCP")], frame_size=1500, ramp=(15, 60, 15))


@pytest.mark.stateful
@pytest.mark.skipif(not SECOND, reason="Needs a second cabled port pair (NTG_SECOND_TRAFFIC_PORTS in .env)")
def test_t10_two_testbeds_run_simultaneously(dashboard: Page, traffic_engine):
    board = traffic_engine.dashboard
    traffic_engine.create(TESTBED_A_NAME, SPEC_A)
    traffic_engine.start(TESTBED_A_NAME)
    traffic_engine.create(TESTBED_B_NAME, SPEC_B)
    traffic_engine.start(TESTBED_B_NAME)

    # Both live at the same moment: genuine overlap, not serialized.
    board.open()
    expect(board.is_running(TESTBED_A_NAME)).to_be_visible(timeout=15_000)
    expect(board.is_running(TESTBED_B_NAME)).to_be_visible(timeout=15_000)

    for name, spec, label in ((TESTBED_B_NAME, SPEC_B, "B (TCP)"), (TESTBED_A_NAME, SPEC_A, "A (UDP)")):
        board.open()
        expect(board.is_running(name)).to_have_count(0, timeout=spec.run_seconds * 1000 + 120_000)
        board.wait_for_saved_runs(name, 1)
        board.open_stats(name)
        row = traffic_engine.runs.wait_for_run_to_finish(1, timeout=60_000)
        traffic_engine.result(name, row, label=label, expected_seconds=spec.run_seconds).assert_passed()
