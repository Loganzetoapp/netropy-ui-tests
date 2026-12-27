""""← Dashboard" on Statistics, clicked while a run's report is still loading:
5.0.35 opens the dashboard and goes back to Statistics when the report arrives
(2026-12-26: 4 of 4 clicks in that 0.2 s). open() has to end on the dashboard
all the same, or a cleanup would leave its testbed on the unit."""
import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries.dashboard_page import DashboardPage


class FakeApp:
    """Plays "← Dashboard" and the page each click leads to: "statistics"
    (nothing happened), "dashboard", "loading", or "pulled back" (the
    dashboard, then Statistics again 300 ms later)."""

    def __init__(self, *answers):
        self.answers, self.on, self.clicks = list(answers), "statistics", 0

    def click(self):
        self.clicks += 1
        self.on = self.answers.pop(0)

    def is_visible(self):
        return self.on == "statistics"

    def wait_for(self, state, timeout):  # "← Dashboard" again
        if self.on == "pulled back" and timeout >= 300:
            self.on = "statistics"
        if self.on != "statistics":
            raise PlaywrightTimeoutError("not visible")


class FakeTestbedList:
    def __init__(self, app):
        self.app = app

    def wait_for(self, state, timeout):
        if self.app.on not in ("dashboard", "pulled back"):
            raise PlaywrightTimeoutError("not visible")


def _leave(app, watch_ms=1_000):
    DashboardPage._leave_by(app, arrived=FakeTestbedList(app), watch_ms=watch_ms)
    return app.clicks


def test_one_click_is_enough():
    assert _leave(FakeApp("dashboard")) == 1


def test_clicks_again_when_pulled_back():
    app = FakeApp("pulled back", "dashboard")
    assert _leave(app) == 2 and app.on == "dashboard"


def test_clicks_again_when_pulled_back_before_the_list_was_seen():
    assert _leave(FakeApp("statistics", "dashboard")) == 2


def test_the_editor_is_not_watched():
    """Its Discard question comes up with "← Dashboard" still there."""
    app = FakeApp("dashboard")
    app.wait_for = None
    assert _leave(app, watch_ms=0) == 1


def test_a_dashboard_still_loading_is_left_to_the_caller():
    assert _leave(FakeApp("loading")) == 1


def test_gives_up_on_a_button_that_does_nothing():
    with pytest.raises(AssertionError, match="still on this page after 3 clicks"):
        _leave(FakeApp("statistics", "statistics", "statistics"))
