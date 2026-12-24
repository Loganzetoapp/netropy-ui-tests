"""T4 — Duplicate (clone) a testbed: a new testbed with its own UID.

The testbed's clone icon is named only by its "Clone (without ports)"
tooltip (data-tip): no accessible name or data-testid, the same gap noted
in test_t4_create_testbed.py.

Clicking it opens a confirm ("Clone '<name>' — New testbed name:
<prefilled input>") rather than cloning immediately; the input is
pre-filled with "<name>-copy" and editable. This test accepts the
pre-filled default and confirms with the confirm's own "Clone" button.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T4-Dup"  # + "-copy" must fit the 16-char name limit
COPY = f"{NAME}-copy"


@pytest.fixture
def clean_up(dashboard: Page):
    # Exactly this test's testbed and its clone, by name: never someone else's.
    board = DashboardPage(dashboard)
    for name in (COPY, NAME):
        board.remove_testbed(name)
    yield
    for name in (COPY, NAME):
        board.remove_testbed(name)


@pytest.mark.hardware_free
def test_t4_duplicate_testbed_creates_card_with_distinct_uid(dashboard: Page, clean_up):
    board = DashboardPage(dashboard)
    board.create_testbed(NAME)
    original_uid = board.testbed_uid(NAME)

    board.tile_icon(NAME, "Clone (without ports)").click()
    expect(board.clone_name_field()).to_have_value(COPY, timeout=10000)
    board.confirm_button("Clone").click()

    expect(board.testbed_entry(COPY)).to_have_count(1, timeout=10000)
    expect(board.testbed_entry(NAME)).to_have_count(1)
    assert board.testbed_uid(NAME) == original_uid
    assert board.testbed_uid(COPY) != original_uid
