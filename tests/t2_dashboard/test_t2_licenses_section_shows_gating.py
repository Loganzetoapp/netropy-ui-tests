"""T2 dashboard smoke — Licenses section shows license gating.

If this passes, auth, fixtures, and connectivity all work.
"""
import re

import pytest
from playwright.sync_api import Page, expect


@pytest.mark.smoke
@pytest.mark.hardware_free
def test_t2_licenses_section_shows_gating(dashboard: Page):
    # 5.0.15: a <section aria-label="Licenses"> (5.0.13: a .card with a "Licenses" heading).
    licenses_card = dashboard.get_by_role("region", name="Licenses")
    # A time-limited module carries its expiry inside the same element
    # ("RFC 2544" + "until Oct 6, 2027"), so match the start of the text.
    for module in ("Traffic Engine", "RFC 2544", "SessionStrike"):
        expect(licenses_card.get_by_text(re.compile(rf"^{re.escape(module)}"))).to_be_visible()
