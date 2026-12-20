"""T7 — A stream's protocol opens its protocol-stack editor.

5.0.9 had per-layer chips. 5.0.14 (probe 2026-10-26): the row's
"Protocol UDP. Edit the protocol stack" button opens the dialog
"Protocol stack of stream N": a frame layout (Eth / IPv4 / UDP /
Payload), one button per layer (L2 Ethernet "Source A1 · destination
B1", L3 IPv4, L4 UDP, Payload), the selected layer's fields, and Done.
5.0.34 renamed the dialog "Edit stream N" and put the stream's route,
name, frame size, load and packet profile above the same frame layout.
Only a smoke check that it opens on the stream's own hosts and closes.
"""
import re

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T7-LayerChip"


@pytest.mark.hardware_free
def test_t7_protocol_opens_stack_editor(dashboard: Page, clean_up):
    page = dashboard
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2), step=3)
    ed.add_stream("UDP")

    ed.stream_button(0, "Protocol").click()
    stack = page.get_by_role("dialog", name=re.compile(r"^(Protocol stack of|Edit) stream 1$"))
    expect(stack).to_be_visible()
    layout = stack.get_by_role("group", name=re.compile(r"^Frame layout"))
    assert [t.split()[0] for t in layout.get_by_role("button").all_inner_texts()] == [
        "Eth", "IPv4", "UDP", "Payload"
    ]
    expect(stack.get_by_role("button", name=re.compile(r"^L2 Ethernet Source A1 · destination B1"))).to_be_visible()
    expect(stack.get_by_role("button", name=re.compile(r"^L4 UDP Ports 10000 to 20000"))).to_be_visible()

    stack.get_by_role("button", name="Done", exact=True).click()
    expect(stack).to_be_hidden()
