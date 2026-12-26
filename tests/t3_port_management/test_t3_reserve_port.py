"""T3 port management — reserve a port updates status and Reserved By.

Port state is global on shared hardware: the `board` fixture releases what
this test reserved, even on failure.

On libraries/ (2026-10-11).
"""
import pytest
from playwright.sync_api import expect

from libraries import DashboardPage, settings


@pytest.mark.stateful
def test_t3_reserve_port_updates_status_and_reserved_by(board: DashboardPage, free_port):
    board.reserve_port(free_port)
    expect(board.port_row(free_port)).to_contain_text(settings.NTG_USER)
