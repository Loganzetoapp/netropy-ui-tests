"""Releasing a port reserved by hand (T3's teardown), checked without a box.
The suite's login is shared, so a visible Release button doesn't make a
reservation ours: only a port this test reserved, still held by hand under
this login, is released."""
from unittest.mock import MagicMock

import pytest

from libraries import dashboard_page, ntg_api
from libraries.dashboard_page import DashboardPage
from libraries.port_ownership import reserved_by_hand


def plain(port, **changes) -> dict:
    """A port reserved by hand under the suite's login, as NtgApi.ports() lists it."""
    return {"port-id": port, "reserved": True, "test-name": None, "user": "test", "mine": True, **changes}


class Unit:
    """A stand-in dashboard: which buttons were clicked, and the Controller's port list."""

    def __init__(self):
        self.released = []
        self.rows = []
        self.reserve_error = None

    def port_row(self, port):
        def click_reserve():
            if self.reserve_error:
                raise self.reserve_error

        buttons = {"Reserve": MagicMock(), "Release": MagicMock()}
        buttons["Reserve"].click.side_effect = click_reserve
        buttons["Release"].click.side_effect = lambda: self.released.append(port)
        row = MagicMock()
        row.get_by_role.side_effect = lambda role, name, exact: buttons[name]
        return row


@pytest.fixture
def unit(monkeypatch) -> Unit:
    unit = Unit()
    monkeypatch.setattr(dashboard_page, "expect", MagicMock())
    monkeypatch.setattr(DashboardPage, "open", lambda self: None)
    monkeypatch.setattr(DashboardPage, "port_row", lambda self, port: unit.port_row(port))
    monkeypatch.setattr(ntg_api, "NtgApi", lambda *_: MagicMock(ports=lambda: unit.rows))
    return unit


@pytest.fixture
def board(unit) -> DashboardPage:
    return DashboardPage(MagicMock())


def test_a_port_this_test_reserved_is_released(board, unit):
    board.reserve_port(1)
    unit.rows = [plain(1), plain(2)]
    board.release_hand_reserved()
    assert unit.released == [1]
    assert board.hand_reserved == set()


def test_a_port_this_test_never_reserved_is_left_alone(board, unit):
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == []


def test_a_port_already_released_and_taken_by_someone_else_is_left_alone(board, unit):
    board.reserve_port(1)
    board.release_port(1)
    unit.released.clear()
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == []


def test_a_release_whose_check_fails_is_still_given_up(board, unit, monkeypatch):
    # The click landed; the port reads "Reserved" because someone else took it at once.
    board.reserve_port(1)
    monkeypatch.setattr(dashboard_page, "expect", MagicMock(side_effect=AssertionError("still Reserved")))
    with pytest.raises(AssertionError):
        board.release_port(1)
    assert board.hand_reserved == set()


def test_a_port_a_testbed_holds_by_now_is_left_alone(board, unit):
    board.reserve_port(1)
    unit.rows = [plain(1, **{"test-name": "TE-02"})]
    board.release_hand_reserved()
    assert unit.released == []


def test_a_reserve_click_that_never_landed_is_not_ours(board, unit):
    unit.reserve_error = TimeoutError("no Reserve button: someone else got the port first")
    with pytest.raises(TimeoutError):
        board.reserve_port(1)
    assert board.hand_reserved == set()


def test_a_reserve_whose_check_fails_is_still_released(board, unit, monkeypatch):
    monkeypatch.setattr(dashboard_page, "expect", MagicMock(side_effect=AssertionError("slow table")))
    with pytest.raises(AssertionError):
        board.reserve_port("Port 1")
    assert board.hand_reserved == {1}


@pytest.mark.parametrize("row, ours", [
    (plain(1), True),
    (plain(1, **{"test-name": ""}), True),
    (plain(1, **{"test-name": "TE-02"}), False),
    (plain(1, reserved=False), False),
    (plain(1, user="bob", mine=False), False),
    (plain(2), False),
], ids=["by hand", "empty test name", "testbed", "unreserved", "another login", "another port"])
def test_reserved_by_hand(row, ours):
    assert reserved_by_hand([row], 1) is ours
