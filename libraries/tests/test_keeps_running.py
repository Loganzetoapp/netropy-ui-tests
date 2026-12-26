"""keeps_running() right after the dashboard opens: the testbed's row can be up
a moment before its Stop button is (5.0.35, 2026-12-26: "run ended 0s into a
5s check" with the run live). A run that really ended is still caught."""
import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries.dashboard_page import DashboardPage


class FakeStop:
    """A Stop button on screen from `shown_ms` until `gone_ms`, on a clock that
    moves only when the page waits."""

    def __init__(self, shown_ms, gone_ms=10**9):
        self.now, self.shown_ms, self.gone_ms = 0, shown_ms, gone_ms

    def is_visible(self):
        return self.shown_ms <= self.now < self.gone_ms

    def count(self):
        return int(self.is_visible())

    def wait_for(self, state, timeout):
        assert state == "visible"
        if self.shown_ms > self.now + timeout or self.now >= self.gone_ms:
            raise PlaywrightTimeoutError("not visible")
        self.now = max(self.now, self.shown_ms)

    def wait_for_timeout(self, ms):
        self.now += ms


def _board(stop, monkeypatch):
    monkeypatch.setattr(DashboardPage, "is_running", lambda self, name: stop)
    monkeypatch.setattr(DashboardPage, "toasts", lambda self: [])
    board = DashboardPage.__new__(DashboardPage)  # no page: only the button and the clock
    board.page = stop
    return board


def test_waits_for_the_row_to_say_it_is_running(monkeypatch):
    stop = FakeStop(shown_ms=700)
    _board(stop, monkeypatch).keeps_running("T-1", 5)
    assert stop.now == 5_700


def test_a_run_that_ends_during_the_check_is_caught(monkeypatch):
    with pytest.raises(AssertionError, match="run ended 2s into a 4s"):
        _board(FakeStop(0, gone_ms=1_500), monkeypatch).keeps_running("T-1", 4)


def test_a_testbed_that_is_not_running_is_caught(monkeypatch):
    with pytest.raises(AssertionError, match="T-1: not running"):
        _board(FakeStop(shown_ms=60_000), monkeypatch).keeps_running("T-1", 2)
