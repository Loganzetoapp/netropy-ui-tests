"""T5 — Bandwidth unit dropdown converts the value rather than clearing it.

5.0.14 (probe 2026-10-26): a port turned on shows its Bandwidth at the
full link, 10 Gbps; switching the unit to Mbps shows 10000, and back to
Gbps shows 10 again.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T5-RateUnit"


@pytest.mark.hardware_free
def test_t5_line_rate_unit_dropdown_converts_value(dashboard: Page, clean_up):
    ed = DashboardPage(dashboard).open_draft(NAME, ports=(1,))
    rate, unit = ed.bandwidth_field(1), ed.bandwidth_unit(1)
    expect(unit).to_have_value("Gbps")
    expect(rate).to_have_value("10")

    unit.select_option("Mbps")
    expect(rate).to_have_value("10000")

    unit.select_option("Gbps")
    expect(rate).to_have_value("10")
