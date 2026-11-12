"""T8 — Run length: Until stopped by default, and the ramp math.

5.0.14 (probe 2026-10-26): step 4's "How long traffic runs" radios are
Until stopped (checked by default, no ramp fields), Fixed time and Ramp.
"Run for" is ramp up + hold + ramp down (10 / 40 / 10 -> 60). A ramp
takes its seconds from Hold, so changing Ramp up leaves Run for alone
(Hold shrinks); changing Hold changes Run for.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, TestbedEditorPage

NAME = "T8-RampMath"


@pytest.fixture
def editor(dashboard: Page):
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.remove_testbed(NAME)
    board.create_testbed(NAME)
    board.open_editor(NAME)
    ed.enable_ports([1, 2])
    ed.add_stream("UDP")
    ed.open_load_profile()
    yield ed
    board.remove_testbed(NAME)


@pytest.mark.hardware_free
def test_t8_ramp_disabled_by_default(dashboard: Page, editor):
    expect(editor.run_length("Until stopped")).to_be_checked()
    expect(editor.ramp_field("Ramp up")).to_have_count(0)


@pytest.mark.hardware_free
def test_t8_ramp_math_updates_total_run_time(dashboard: Page, editor):
    editor.set_ramp(10, 40, 10)  # asserts Run for = 60 itself
    expect(editor.run_length("Ramp")).to_be_checked()

    ramp_up = editor.ramp_field("Ramp up")
    ramp_up.fill("20")
    ramp_up.press("Tab")
    expect(editor.ramp_field("Hold")).to_have_value("30")
    expect(editor.total_run_time()).to_have_value("60")

    hold = editor.ramp_field("Hold")
    hold.fill("50")
    hold.press("Tab")
    expect(editor.total_run_time()).to_have_value("80")
