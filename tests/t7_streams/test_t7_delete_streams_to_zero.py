"""T7 — Deleting all streams flags the step invalid; Start disabled.

5.0.14 (probe 2026-10-26): the stepper tab for step 3 is named "✗ Streams"
with none and "✓ Streams" with one (the "No streams yet" status is shown,
not part of its name); the editor's Start is disabled with no streams. A row's "Remove
stream N" removes it without a confirm. The Start click never enters
this test.
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, TestbedEditorPage

NAME = "T7-DelStreams"


@pytest.fixture
def editor(dashboard: Page):
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.remove_testbed(NAME)
    board.create_testbed(NAME)
    board.open_editor(NAME)
    ed.enable_ports([1, 2])
    ed.open_step(3)
    yield ed
    board.remove_testbed(NAME)


@pytest.mark.hardware_free
def test_t7_deleting_all_streams_disables_apply(dashboard: Page, editor):
    tab = editor.step_tab(3)
    expect(tab).to_have_accessible_name(re.compile(r"^✗ Streams\b"))
    expect(editor.start_button).to_be_disabled()

    editor.add_stream("UDP")
    expect(tab).to_have_accessible_name(re.compile(r"^✓ Streams"))
    # A complete draft can start, unless someone else holds its ports: then
    # the editor keeps Start off ("can't activate until it is free", 5.0.16).
    if not DashboardPage.port_holders((1, 2)):
        expect(editor.start_button).to_be_enabled()

    editor.stream_button(0, "Remove").click()
    expect(editor.stream_rows()).to_have_count(0)
    expect(tab).to_have_accessible_name(re.compile(r"^✗ Streams\b"))
    expect(editor.start_button).to_be_disabled()
