"""T4 — Create testbed validation: create gating and duplicate name.

5.0.14 changed the dialog: you pick the module first, and Create stays
disabled until you do. An empty name is no longer blocked: the field's
placeholder offers a generated name (e.g. "TE-14"), which Create uses.
A duplicate name is reported in a toast, and the dialog stays open.

Selector note: same data-tip based icon scoping as test_t4_create_testbed.py
(no accessible name / data-testid on the icon-only card buttons).
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T4-Validation"


@pytest.mark.hardware_free
def test_t4_create_disabled_until_module_picked(dashboard: Page, clean_up):
    board = DashboardPage(dashboard)
    board.create_button.click()
    create_btn = board.create_submit_button()
    expect(create_btn).to_be_disabled()

    board.pick_module("Traffic Engine")
    board.create_name_field().fill("")
    # Empty is allowed now: the placeholder is the name Create will use.
    expect(board.create_name_field()).to_have_attribute("placeholder", re.compile(r"^TE-\d+$"))
    expect(create_btn).to_be_enabled()

    board.cancel_create()


@pytest.mark.hardware_free
def test_t4_create_duplicate_name_is_rejected(dashboard: Page, clean_up):
    board = DashboardPage(dashboard)
    board.create_testbed(NAME)

    # Second attempt with the same name is rejected, and no second card
    # is created.
    board.create_button.click()
    board.pick_module("Traffic Engine")
    board.create_name_field().fill(NAME)
    board.create_submit_button().click()

    expect(dashboard.get_by_text(f"a config named '{NAME}' already exists")).to_be_visible()
    expect(board.create_dialog()).to_be_visible()
    expect(board.testbed_entry(NAME)).to_have_count(1)

    # Back out of the still-open dialog so teardown finds a clean dashboard.
    board.cancel_create()
