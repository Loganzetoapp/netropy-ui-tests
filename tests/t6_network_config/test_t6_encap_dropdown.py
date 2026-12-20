"""T6 — Tagging (5.0.9's "Encap") options render.

5.0.14 (probe 2026-10-26): a host's "More" panel has a Tagging group of
buttons: None / 802.1Q / QinQ / MPLS, None pressed. Picking 802.1Q shows
the VLAN ID (default 100) and Priority (PCP) fields. 5.0.34 renamed them
None / C-Tag / S-Tag / MPLS (S-Tag picks 802.1ad or QinQ as its outer tag
type); C-Tag is the old 802.1Q. A light smoke check, not a full
VLAN-tagging suite.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T6-Encap"


@pytest.mark.hardware_free
def test_t6_encap_dropdown_options_render(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1, 2), step=2)
    panel = ed.host_details(1)
    tagging = panel.get_by_role("group", name="Tagging")
    assert tagging.get_by_role("button").all_inner_texts() == ["None", "C-Tag", "S-Tag", "MPLS"]
    expect(tagging.get_by_role("button", name="None")).to_have_attribute("aria-pressed", "true")
    expect(panel.get_by_role("textbox", name="VLAN ID")).to_have_count(0)

    tagging.get_by_role("button", name="C-Tag").click()
    expect(panel.get_by_role("textbox", name="VLAN ID")).to_have_value("100")
    expect(panel.get_by_role("combobox", name="Priority (PCP)")).to_have_value("0")
