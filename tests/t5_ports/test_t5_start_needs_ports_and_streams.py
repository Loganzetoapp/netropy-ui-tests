"""T5 — a testbed can't be started until its steps are filled in, and the
step tabs say what is missing.

5.0.35: a new draft's tabs read "✗ Ports No ports yet", "✗ Network
Configuration Add ports first" and "✗ Streams No streams yet: at least one is
needed", and Start is disabled. The step's own Next button is never disabled
any more, so Start is what the check is about. (Replaces the 5.0.13 test on
Next, whose trigger, a port without a Peer Port, can't be set since 5.0.14.)
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings

NAME = "T5-StartNeeds"
A, B = settings.DRAFT_PORTS


@pytest.mark.hardware_free
def test_t5_start_is_disabled_until_ports_and_a_stream_are_added(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME)
    expect(ed.step_tab(1)).to_contain_text("No ports yet")
    expect(ed.step_tab(2)).to_contain_text("Add ports first")
    expect(ed.start_button).to_be_disabled()

    ed.enable_ports((A, B))
    expect(ed.step_tab(1)).to_contain_text("✓")
    expect(ed.step_tab(3)).to_contain_text("No streams yet")
    expect(ed.start_button).to_be_disabled()

    ed.add_stream("UDP")
    expect(ed.step_tab(3)).to_contain_text("✓")
    expect(ed.start_button).to_be_enabled()
