"""T4 — Duplicate (clone) a testbed: new card, distinct UID.

The card's clone icon is labelled "Clone (without ports)" via its
data-tip tooltip attribute — no accessible name/data-testid, same gap
noted in test_t4_create_testbed.py.

Clicking it opens a confirm dialog ("Clone '<name>' — New testbed name:
<prefilled input>") rather than cloning immediately; the input is
pre-filled with "<name>-copy" and editable. This test accepts the
pre-filled default and confirms via the dialog's own "Clone" button.
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T4-Dup"  # + "-copy" must fit the 16-char name limit


def _tiles(page: Page, name: str = NAME):
    # Exactly this test's testbed and its clone: the box is shared, so never
    # a substring match that could take someone else's testbed.
    exact = re.compile(rf"^{re.escape(name)}(-copy)?$")
    return page.locator(".tb-tile").filter(has=page.get_by_text(exact))


def _delete_all(page: Page, name: str = NAME):
    tiles = _tiles(page, name)
    # Delete from the end so indices stay valid as cards disappear.
    while tiles.count() > 0:
        before = tiles.count()
        tiles.last.locator('[data-tip="Delete"] button').click()
        DashboardPage(page).confirm_button("Delete").click()
        expect(tiles).to_have_count(before - 1, timeout=10000)


@pytest.fixture
def clean_up(dashboard: Page):
    _delete_all(dashboard)
    yield
    _delete_all(dashboard)


@pytest.mark.hardware_free
def test_t4_duplicate_testbed_creates_card_with_distinct_uid(dashboard: Page, clean_up):
    page = dashboard

    DashboardPage(page).create_testbed(NAME)
    expect(_tiles(page)).to_have_count(1, timeout=10000)

    original_uid = (
        _tiles(page)
        .locator("span:has-text('UID:') span[data-tip]")
        .first.get_attribute("data-tip")
    )

    _tiles(page).first.locator('[data-tip="Clone (without ports)"] button').click()
    name_input = DashboardPage(page).clone_name_field()
    expect(name_input).to_have_value(f"{NAME}-copy", timeout=10000)
    DashboardPage(page).confirm_button("Clone").click()

    expect(_tiles(page)).to_have_count(2, timeout=10000)

    uids = {
        span.get_attribute("data-tip")
        for span in _tiles(page).locator("span:has-text('UID:') span[data-tip]").all()
    }
    assert len(uids) == 2, f"expected two distinct UIDs across original + clone, got {uids}"
    assert original_uid in uids
