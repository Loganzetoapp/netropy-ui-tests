"""T10 — a double-click on Start.

On an active testbed Start starts at once, so two clicks could start two runs,
or one run whose second click stops it. It must be one full-length run.

On an inactive one Start asks first ("Testbed is Inactive", Continue). 5.0.35
opens that question and the second click, which lands beside it, closes it
again within milliseconds: nothing starts and nothing says so.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings
from libraries.testbed_editor_page import START_POPUP_TITLE
from tests.t10_t12_lifecycle.known_issues import DOUBLE_CLICK_CLOSES_QUESTION

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-DblClick"
SPEC = TestbedSpec(ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
                   streams=[StreamSpec("UDP")], frame_size=1500, ramp=(2, 25, 2))


@pytest.mark.stateful
def test_t10_double_click_start_race(dashboard: Page, traffic_engine):
    """On an active testbed: exactly one more run, and it runs to its end."""
    board, runs = traffic_engine.dashboard, traffic_engine.runs
    traffic_engine.run(TESTBED_NAME, SPEC, label="single click").assert_passed()

    board.open()
    board.open_editor(TESTBED_NAME)
    traffic_engine.editor.start_button.dblclick()
    runs.expect_running()
    board.open()
    board.keeps_running(TESTBED_NAME, 10)
    board.wait_for_saved_runs(TESTBED_NAME, 2)

    board.open_stats(TESTBED_NAME)
    row = runs.wait_for_run_to_finish(2, timeout=30_000)
    result = traffic_engine.result(TESTBED_NAME, row, label="double click", expected_seconds=SPEC.run_seconds)
    result.assert_passed()
    result.assert_full_length(SPEC.run_seconds)
    expect(runs.rows()).to_have_count(2)


@pytest.mark.stateful
@DOUBLE_CLICK_CLOSES_QUESTION
def test_t10_double_click_start_on_an_inactive_testbed_still_asks(dashboard: Page, traffic_engine):
    """Correct behaviour: the question stays up for an answer."""
    traffic_engine.create(TESTBED_NAME, SPEC)
    traffic_engine.editor.start_button.dblclick()
    dashboard.wait_for_timeout(1_000)  # it opens and closes within 0.3 s
    expect(dashboard.get_by_text(START_POPUP_TITLE, exact=True)).to_be_visible()
