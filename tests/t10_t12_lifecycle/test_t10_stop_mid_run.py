"""T10 — Stop a run by hand, from the dashboard, well before its natural end.

What has to hold: the run ends promptly, it is saved, an open Statistics page
shows it, and its record says it was stopped. 5.0.35 does the first two; the
others are findings, each with its own test and known-issue marker, so a fixed
build shows up as an XPASS (every time, for the last one).

Stateful: generates real traffic, one short run per test.
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings
from tests.t10_t12_lifecycle.known_issues import STOPPED_RUN_NOT_LABELLED, STOPPED_RUN_NOT_SHOWN

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-StopMidRun"
# 66 s, stopped about 10 s in: an end within seconds of Stop isn't the natural one.
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(3, 60, 3),
)


def _run_and_stop(traffic_engine) -> None:
    """Start the testbed, let it send for 10 s, and stop it from its row."""
    board = traffic_engine.dashboard
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.start(TESTBED_NAME)
    board.open()
    board.keeps_running(TESTBED_NAME, 10)
    board.stop_from_tile(TESTBED_NAME, timeout=20_000)


@pytest.mark.stateful
def test_t10_stop_mid_run_ends_run_and_records_result(dashboard: Page, traffic_engine):
    board = traffic_engine.dashboard
    _run_and_stop(traffic_engine)
    board.wait_for_saved_runs(TESTBED_NAME, 1, timeout=30_000)
    board.open_stats(TESTBED_NAME)
    row = traffic_engine.runs.wait_for_run_to_finish(run_number=1, timeout=30_000)
    # Summary sheet: traffic flowed before the stop. No run-length check:
    # it was stopped early on purpose.
    traffic_engine.result(TESTBED_NAME, row, label="stopped").assert_passed()


@pytest.mark.stateful
@STOPPED_RUN_NOT_SHOWN
def test_t10_statistics_opened_right_after_stop_shows_the_run(dashboard: Page, traffic_engine):
    """Correct behaviour: Statistics opened while the run is still being saved
    shows it once it is, without leaving the page and coming back."""
    board = traffic_engine.dashboard
    _run_and_stop(traffic_engine)
    board.open_stats(TESTBED_NAME)
    expect(traffic_engine.runs.run_row(1)).to_be_visible(timeout=30_000)


@pytest.mark.stateful
@STOPPED_RUN_NOT_LABELLED
def test_t10_a_stopped_run_says_it_was_stopped(dashboard: Page, traffic_engine):
    """Correct behaviour: the saved run's row reads "0:00:10 Manual stop". On
    5.0.35 it does for some stopped runs (2 of 8 in a row); the others read
    like a run that finished: the configured duration (0:01:06), whatever was
    really sent. So this one passes now and then."""
    board = traffic_engine.dashboard
    _run_and_stop(traffic_engine)
    board.wait_for_saved_runs(TESTBED_NAME, 1, timeout=30_000)
    board.open_stats(TESTBED_NAME)
    row = traffic_engine.runs.wait_for_run_to_finish(run_number=1, timeout=30_000)
    expect(row).to_contain_text(re.compile(r"stopped|manual stop", re.I))
