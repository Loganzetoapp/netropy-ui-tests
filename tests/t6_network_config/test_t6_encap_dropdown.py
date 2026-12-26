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
    assert ed.tagging_options(1) == ["None", "C-Tag", "S-Tag", "MPLS"]
    expect(ed.tagging_button(1, "None")).to_have_attribute("aria-pressed", "true")
    vlan_id, priority = ed.vlan_id_field(1), ed.vlan_priority_select(1)
    expect(vlan_id).to_have_count(0)

    ed.tagging_button(1, "C-Tag").click()
    expect(vlan_id).to_have_value("100")
    expect(priority).to_have_value("0")
