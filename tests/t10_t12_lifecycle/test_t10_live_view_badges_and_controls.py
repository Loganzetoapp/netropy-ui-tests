"""T10 (live view) + T11 (Statistics controls), on one run.

While traffic runs, 5.0.35 shows:
- on Statistics, the status badge beside the testbed's name ("0:00:03 /
  0:00:44 Live · running 6%"), a "Live / In progress" row in Test Reports, and
  one-second rates per port in Port Statistics;
- on the dashboard, "Running" in the testbed's State cell and a Stop button.

The graph and its controls (which graph, Aggregate / Per Stream, Scope,
Direction, time window) are there while a run is live or a saved run is open;
an idle page shows only "Ready to start traffic". So they are checked during
the run. Only the graph's title says which button is picked: the buttons
expose no pressed state (a finding), so for the rest this checks that they can
be used and leave the graph up.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings
from tests.t10_t12_lifecycle.known_issues import REPORT_TAKES_OVER

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

NAME = "T10-LiveView"
# A 40 s hold: room for the dashboard round trip and every control.
SPEC = TestbedSpec(ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
                   streams=[StreamSpec("UDP")], ramp=(5, 40, 5))


@pytest.mark.stateful
def test_t10_live_badges_and_t11_stats_controls(dashboard: Page, traffic_engine):
    board, runs = traffic_engine.dashboard, traffic_engine.runs
    traffic_engine.create(NAME, SPEC)
    traffic_engine.start(NAME)

    # --- T10: live on Statistics and on the dashboard ---
    runs.expect_running()
    expect(runs.live_row()).to_be_visible()
    board.open()
    expect(board.state_cell(NAME, "Running")).to_be_visible()
    expect(board.is_running(NAME)).to_be_visible()
    board.open_stats(NAME)
    for port in (A, B):
        runs.wait_for_traffic(port)

    # --- T11: the graph's controls ---
    for graph in ("Packet Rate", "Frame Loss", "Latency", "Jitter", "Throughput"):
        runs.graph_button(graph).click()
        expect(runs.graph_title(graph)).to_be_visible()
    for name in ("Per Stream", "Aggregate", "Average", f"Port {A}", f"Port {B}", "All Ports", "Tx", "Rx", "Both"):
        runs.graph_button(name).click()
        expect(runs.graph_title("Throughput")).to_be_visible()
    runs.graph_window().select_option(label="Entire run")
    expect(runs.graph_title("Throughput")).to_be_visible()
    runs.expect_running()  # still the same run: the controls were used live

    # --- T10: the run ends on its own: the page opens its report, and the testbed stays active ---
    expect(runs.status()).to_contain_text("Saved run · #1", timeout=60_000)
    expect(runs.live_row()).to_have_count(0)
    board.open()
    expect(board.state_cell(NAME, "active")).to_be_visible()
    board.wait_for_saved_runs(NAME, 1)
    board.open_stats(NAME)
    row = runs.wait_for_run_to_finish(1)
    traffic_engine.result(NAME, row, expected_seconds=SPEC.run_seconds).assert_passed()


@pytest.mark.stateful
@REPORT_TAKES_OVER
def test_t10_dashboard_stays_open_when_left_as_a_run_is_saved(dashboard: Page, traffic_engine):
    """Correct behaviour: "← Dashboard" stays on the dashboard, also when the
    page was left with a run's report still loading. On .135 that takes 0.2 s,
    too short to hit every time, so the report is held back until after the
    click, as a slow link would."""
    board, runs = traffic_engine.dashboard, traffic_engine.runs
    traffic_engine.create(NAME, TestbedSpec(ports=SPEC.ports, streams=SPEC.streams, ramp=(1, 3, 1)))
    traffic_engine.start(NAME)
    with runs.reports_held_back():
        expect(runs.status()).to_contain_text("Saved run · #1", timeout=60_000)
        board.back_button.click()
        expect(board.testbeds_heading()).to_be_visible()
    dashboard.wait_for_timeout(1_000)  # the report opens within 0.1 s, if at all
    expect(board.testbeds_heading()).to_be_visible()
