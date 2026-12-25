"""Fixtures for the tests that reserve a port by hand. Port state is global
on shared hardware: whatever a test reserves is released afterwards, even
when it fails, and nothing else is."""
import pytest
from playwright.sync_api import Page

from libraries import DashboardPage


@pytest.fixture
def board(dashboard: Page):
    """The dashboard. Reserve ports through this one: teardown releases
    those it still holds, and no others."""
    board = DashboardPage(dashboard)
    yield board
    board.release_hand_reserved()


@pytest.fixture
def free_port(board: DashboardPage) -> int:
    """A port nobody holds."""
    port = board.first_unreserved_port()
    if port is None:
        pytest.skip("No unreserved port: all 8 may be held by other users")
    return port
