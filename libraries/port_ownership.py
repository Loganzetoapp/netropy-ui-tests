"""Which of the ports a test wants are held by someone else (spec invariant
3), and which are reserved by hand: pure functions of the Controller's port
list, so the rules are checked without a box (libraries/tests/
test_port_ownership.py, test_hand_reservation.py). DashboardPage reads the
list and calls them."""
from typing import Dict, Iterable, List, Optional

from libraries.errors import PortsMissingError


def held_by_others(rows: List[dict], wanted: Iterable[int],
                   own_testbed: Optional[str] = None) -> Dict[int, str]:
    """{port number: "testbed 'X' (user)"} for each wanted port reserved by
    anything but `own_testbed`. `rows` is NtgApi.ports() (`port-id`,
    `reserved`, `test-name`, `user`): the Controller's `test-name` is exact
    where the UI's Release button is not (it shows on ports we can't
    release).

    `mine` is deliberately ignored: it only means "the same login", and the
    suite's login is a shared account (2026-10-16: another user's Session
    Strike testbed held Ports 3/4 as `mine`).

    Raises PortsMissingError (a skip) when the unit lacks a wanted port."""
    wanted = set(wanted)
    missing = sorted(wanted - {row["port-id"] for row in rows})
    if missing:
        has = ", ".join(str(row["port-id"]) for row in rows)
        raise PortsMissingError(f"This unit has no Port {'/'.join(map(str, missing))} (it has Ports {has})")
    busy = {}
    for row in rows:
        if row["port-id"] not in wanted or not row.get("reserved"):
            continue
        if own_testbed and row.get("test-name") == own_testbed:
            continue
        busy[row["port-id"]] = f"testbed {row.get('test-name')!r} ({row.get('user')})"
    return busy


def reserved_by_hand(rows: List[dict], port: int) -> bool:
    """Is `port` reserved with its own Reserve button, under this login: no
    testbed holds it (`test-name` is empty)? Here `mine` can only say no:
    True means the same shared login, not the same person."""
    return any(row["port-id"] == port and bool(row.get("reserved")) and not row.get("test-name")
               and row.get("mine") is not False
               for row in rows)
