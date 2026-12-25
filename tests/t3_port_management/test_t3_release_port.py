"""T3 port management — release a port returns it to Unreserved (4.0: "Available").

Port state is global on shared hardware: the `board` fixture releases what
this test reserved, even on failure.

On libraries/ (2026-10-11).
"""
import pytest

from libraries import DashboardPage


@pytest.mark.stateful
def test_t3_release_port_returns_to_available(board: DashboardPage, free_port):
    board.reserve_port(free_port)
    board.release_port(free_port)
