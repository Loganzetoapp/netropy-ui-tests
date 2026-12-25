"""T1 authentication — valid login lands on dashboard.

This test exercises login directly, so it uses a fresh browser context
instead of the session-authenticated `page`/`dashboard` fixtures — the
whole point here is testing the login flow itself.
"""
import pytest
from playwright.sync_api import Browser, expect

from libraries import DashboardPage, LoginPage, settings


@pytest.mark.smoke
@pytest.mark.hardware_free
def test_t1_valid_login_lands_on_dashboard(browser: Browser):
    context = browser.new_context(base_url=settings.NTG_URL)
    page = context.new_page()
    login = LoginPage(page)
    login.open()
    login.submit(settings.NTG_USER, settings.NTG_PASS)
    expect(DashboardPage.loaded_marker(page)).to_be_visible()
    context.close()
