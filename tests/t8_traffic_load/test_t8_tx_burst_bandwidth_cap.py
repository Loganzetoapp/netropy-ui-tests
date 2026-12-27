"""T8 — TX Burst field.

5.0.14 (probe 2026-10-26): "TX Burst in packets, 1 to 32" is a text box
(maxlength 2) left blank for the device default, shown as placeholder 32,
with − / + buttons; "+" is disabled at 32. 0 is rejected: the field keeps
its previous value. 5.0.9's testbed-wide Bandwidth cap (disabled, "not
configurable yet") is gone; per-port Bandwidth in step 1 caps what each
port sends (T5's line-rate tests).

5.0.35: the field moved to step 1's "Advanced" section and counts frames
("TX Burst in frames, 1 to 32", "One frame more"); its behaviour is the same.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage

NAME = "T8-TxBurst"


@pytest.mark.hardware_free
def test_t8_tx_burst_defaults_to_max_and_rejects_zero(dashboard: Page, clean_up):
    page = dashboard
    ed = DashboardPage(page).open_draft(NAME, ports=(1, 2))
    ed.add_stream("UDP")
    burst = ed.tx_burst()
    expect(burst).to_have_value("")
    expect(burst).to_have_attribute("placeholder", "32")
    expect(ed.tx_burst_step(more=True)).to_be_disabled()

    burst.fill("5")
    burst.press("Tab")
    expect(burst).to_have_value("5")
    burst.fill("0")
    burst.press("Tab")
    expect(burst).to_have_value("5")
