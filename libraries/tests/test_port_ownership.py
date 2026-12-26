"""The port-ownership rule (spec invariant 3), checked without a box. A port
is ours only when our own testbed holds it, read from the Controller's
`test-name`. `mine` means only "the same login", and the suite's login is
a shared account (2026-10-16: another user's Session Strike testbed held
Ports 3/4 as `mine`)."""
import pytest

from libraries.errors import PortsBusyError, PortsMissingError
from libraries.port_ownership import held_by_others


def row(port, reserved=False, test_name=None, user=None, mine=False):
    """One entry of NtgApi.ports(), with the keys the rule reads."""
    return {"port-id": port, "reserved": reserved, "test-name": test_name, "user": user, "mine": mine}


FREE = [row(1), row(2)]


def test_a_port_held_by_another_testbed_is_busy():
    assert held_by_others([row(1, True, "X", "bob"), row(2)], {1, 2}) == {1: "testbed 'X' (bob)"}


def test_a_port_held_by_our_own_testbed_is_not():
    assert held_by_others([row(1, True, "T10-A", "test"), row(2)], {1, 2}, own_testbed="T10-A") == {}


def test_mine_does_not_make_a_port_ours():
    rows = [row(1, True, "SS-Other", "test", mine=True), row(2)]
    assert held_by_others(rows, {1, 2}, own_testbed="T10-A") == {1: "testbed 'SS-Other' (test)"}


def test_an_unreserved_port_is_free():
    assert held_by_others(FREE, {1, 2}) == {}


def test_a_port_that_is_not_wanted_is_ignored():
    assert held_by_others([row(1), row(2, True, "X", "bob")], {1}) == {}


def test_without_an_own_testbed_every_held_port_is_busy():
    rows = [row(1, True, "T10-A", "test"), row(2, True, "T10-A", "test")]
    assert held_by_others(rows, [1, 2]) == {1: "testbed 'T10-A' (test)", 2: "testbed 'T10-A' (test)"}


def test_a_wanted_port_the_unit_lacks_raises_with_todays_message():
    with pytest.raises(PortsMissingError) as exc:
        held_by_others(FREE, {1, 3})
    assert str(exc.value) == "This unit has no Port 3 (it has Ports 1, 2)"
    assert isinstance(exc.value, PortsBusyError)  # spec invariant 7: it becomes a skip


def test_several_missing_ports_are_named_together():
    with pytest.raises(PortsMissingError, match=r"^This unit has no Port 3/4 \(it has Ports 1, 2\)$"):
        held_by_others(FREE, {4, 3})


def test_port_holders_reads_the_controller_and_applies_the_rule(monkeypatch):
    from libraries import ntg_api
    from libraries.dashboard_page import DashboardPage

    class FakeApi:
        def __init__(self, *_):
            pass

        def ports(self):
            return [row(1, True, "X", "bob"), row(2, True, "Ours", "test", mine=True)]

    monkeypatch.setattr(ntg_api, "NtgApi", FakeApi)
    assert DashboardPage.port_holders(["Port 1", "2"], own_testbed="Ours") == {1: "testbed 'X' (bob)"}
