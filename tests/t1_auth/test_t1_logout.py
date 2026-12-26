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

    # The session is gone, not just the screen: opening the app again in the
    # same tab asks for a sign-in. (Not go_back(): the app pushes no history
    # entry, so that lands on about:blank, where no check can fail.)
    login.open()
    expect(login.sign_in_button).to_be_visible()
    expect(DashboardPage.loaded_marker(page)).not_to_be_visible()
    context.close()
