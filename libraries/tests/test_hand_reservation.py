"""Releasing a port reserved by hand (T3's teardown), checked without a box.
The suite's login is shared, so a visible Release button doesn't make a
reservation ours: only a port this test reserved, still held by hand under
this login, is released."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from libraries import dashboard_page, ntg_api
from libraries.dashboard_page import DashboardPage
from libraries.port_ownership import reserved_by_hand


def plain(port, **changes) -> dict:
    """A port reserved by hand under the suite's login, as NtgApi.ports() lists it."""
    return {"port-id": port, "reserved": True, "test-name": None, "user": "test", "mine": True, **changes}


class Unit:
    """A stand-in dashboard and Controller: which buttons were clicked, how
    the unit answers each click, and its port list."""

    def __init__(self):
        self.released = []
        self.rows = []
        self.opened = 0
        self.click_error = None
        self.refuses = {}  # "reserve" / "release": the HTTP status it answers with; None: no answer
        self.sent = []

    def port_row(self, port):
        def click(action):
            if self.click_error:
                raise self.click_error
            self.sent.append((action, port))
            if action == "release":
                self.released.append(port)

        buttons = {"Reserve": MagicMock(), "Release": MagicMock()}
        buttons["Reserve"].click.side_effect = lambda: click("reserve")
        buttons["Release"].click.side_effect = lambda: click("release")
        row = MagicMock()
        row.get_by_role.side_effect = lambda role, name, exact: buttons[name]
        return row

    @contextmanager
    def expect_response(self, matches, timeout):
        answer = SimpleNamespace(value=None)
        yield answer
        action, port = self.sent[-1]
        status = self.refuses.get(action, 200)
        if status is None:
            raise TimeoutError("no answer")
        answer.value = MagicMock(ok=status < 400, status=status)
        answer.value.text.return_value = "" if status < 400 else "Forbidden"
        answer.value.request.method = "POST"
        answer.value.url = f"http://box:8080/ctrl/v1/units/local/ports/{port}/{action}"
        assert matches(answer.value), answer.value.url


@pytest.fixture
def unit(monkeypatch) -> Unit:
    unit = Unit()
    monkeypatch.setattr(dashboard_page, "expect", MagicMock())
    monkeypatch.setattr(DashboardPage, "open", lambda self: setattr(unit, "opened", unit.opened + 1))
    monkeypatch.setattr(DashboardPage, "port_row", lambda self, port: unit.port_row(port))
    monkeypatch.setattr(ntg_api, "NtgApi", lambda *_: MagicMock(ports=lambda: unit.rows))
    return unit


@pytest.fixture
def board(unit) -> DashboardPage:
    page = MagicMock()
    page.expect_response = unit.expect_response
    return DashboardPage(page)


def test_a_port_this_test_reserved_is_released(board, unit):
    board.reserve_port(1)
    unit.rows = [plain(1), plain(2)]
    board.release_hand_reserved()
    assert unit.released == [1]
    assert unit.opened == 1  # back on the dashboard first: a failed test can leave a dialog open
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
    unit.click_error = TimeoutError("no Reserve button: someone else got the port first")
    with pytest.raises(TimeoutError):
        board.reserve_port(1)
    assert board.hand_reserved == set()


def test_a_reserve_whose_check_fails_is_still_released(board, unit, monkeypatch):
    with monkeypatch.context() as slow:
        slow.setattr(dashboard_page, "expect", MagicMock(side_effect=AssertionError("slow table")))
        with pytest.raises(AssertionError):
            board.reserve_port("Port 1")
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == [1]


def test_a_reserve_the_unit_refuses_is_not_ours(board, unit):
    # Someone else reserved the port after this page loaded; the row then reads Reserved, with a Release button.
    unit.refuses = {"reserve": 409}
    with pytest.raises(AssertionError, match="Port 1: the unit refused to reserve it: HTTP 409 Forbidden"):
        board.reserve_port(1)
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == []


def test_a_reserve_nobody_answered_is_still_released(board, unit):
    unit.refuses = {"reserve": None}
    with pytest.raises(TimeoutError):
        board.reserve_port(1)
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == [1]


def test_a_release_the_unit_refuses_is_tried_again_in_teardown(board, unit):
    board.reserve_port(1)
    unit.refuses = {"release": 403}
    with pytest.raises(AssertionError, match="Port 1: the unit refused to release it: HTTP 403 Forbidden"):
        board.release_port(1)
    unit.refuses = {}
    unit.rows = [plain(1)]
    board.release_hand_reserved()
    assert unit.released == [1, 1]


def test_a_release_nobody_answered_is_given_up(board, unit):
    # It may have landed, and the port may be someone else's by now.
    board.reserve_port(1)
    unit.refuses = {"release": None}
    with pytest.raises(TimeoutError):
        board.release_port(1)
    assert board.hand_reserved == set()


def test_teardown_says_which_port_it_left_reserved(board, unit, capsys):
    board.reserve_port(1)
    unit.rows = [plain(1, mine=False, user="bob")]
    board.release_hand_reserved()
    assert unit.released == []
    assert "Port 1 is still reserved and was left alone (test-name None, user 'bob', mine False)" in capsys.readouterr().out


def test_teardown_says_nothing_about_a_port_that_is_free_again(board, unit, capsys):
    board.reserve_port(1)
    unit.rows = [plain(1, reserved=False)]
    board.release_hand_reserved()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("url, method, ours", [
    ("http://box:8080/ctrl/v1/units/local/ports/1/reserve", "POST", True),
    ("http://box/ctrl/v1/units/local/ports/1/release", "POST", False),
    ("http://box/ctrl/v1/units/local/ports/11/reserve", "POST", False),
    ("http://box/ctrl/v1/units/local/ports/1/reserve", "OPTIONS", False),
])
def test_only_this_ports_own_answer_counts(url, method, ours):
    response = MagicMock(url=url)
    response.request.method = method
    assert dashboard_page._is_port_answer("reserve", 1)(response) is ours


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
