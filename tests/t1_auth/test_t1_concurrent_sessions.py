"""T1 authentication — two concurrent sessions for the same user both work.

This test exercises login directly, so it uses fresh browser contexts
instead of the session-authenticated `page`/`dashboard` fixtures — the
whole point here is testing the login flow itself.
"""
import pytest
from playwright.sync_api import Browser, expect

from libraries import DashboardPage, LoginPage, settings


@pytest.mark.hardware_free
def test_t1_two_concurrent_sessions_both_work(browser: Browser):
    context_a = browser.new_context(base_url=settings.NTG_URL)
    context_b = browser.new_context(base_url=settings.NTG_URL)
    pages = []
    try:
        for context in (context_a, context_b):
            page = context.new_page()
            login = LoginPage(page)
            login.open()
            login.submit(settings.NTG_USER, settings.NTG_PASS)
            expect(DashboardPage.loaded_marker(page)).to_be_visible()
            pages.append(page)

        # The second sign-in didn't end the first session: both survive a reload.
        for page in pages:
            page.reload()
            expect(DashboardPage.loaded_marker(page)).to_be_visible()
    finally:
        context_a.close()
        context_b.close()
