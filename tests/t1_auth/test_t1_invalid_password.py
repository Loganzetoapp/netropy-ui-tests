"""T1 authentication — invalid password shows error, no session.

This test exercises login directly, so it uses a fresh browser context
instead of the session-authenticated `page`/`dashboard` fixtures — the
whole point here is testing the login flow itself.
"""
import pytest
from playwright.sync_api import Browser, expect

from libraries import DashboardPage, LoginPage, settings


@pytest.mark.hardware_free
def test_t1_invalid_password_shows_error_no_session(browser: Browser):
    context = browser.new_context(base_url=settings.NTG_URL)
    page = context.new_page()
    login = LoginPage(page)
    login.open()
    login.submit(settings.NTG_USER, "wrong-password-123")
    expect(page.get_by_text("Sign-in failed: invalid credentials")).to_be_visible()
    expect(DashboardPage.loaded_marker(page)).not_to_be_visible()
    context.close()
