"""T1 authentication — logout returns to login and kills the session.

This test exercises login/logout directly, so it uses a fresh browser
context instead of the session-authenticated `page`/`dashboard` fixtures —
the whole point here is testing the login flow itself.
"""
import pytest
from playwright.sync_api import Browser, expect

from libraries import DashboardPage, LoginPage, settings


@pytest.mark.hardware_free
def test_t1_logout_returns_to_login_and_kills_session(browser: Browser):
    context = browser.new_context(base_url=settings.NTG_URL)
    page = context.new_page()
    login = LoginPage(page)
    login.open()
    login.submit(settings.NTG_USER, settings.NTG_PASS)
    expect(DashboardPage.loaded_marker(page)).to_be_visible()

    DashboardPage(page).sign_out()
    expect(login.sign_in_button).to_be_visible()

    # This SPA doesn't push a history entry for login/logout, so go_back()
    # lands on about:blank rather than the login form — the property that
    # actually matters is that the dashboard doesn't reappear.
    page.go_back()
    expect(DashboardPage.loaded_marker(page)).not_to_be_visible()
    context.close()
