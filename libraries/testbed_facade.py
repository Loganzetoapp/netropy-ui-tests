"""What the script-style facades share: the dashboard half (create, check
ports, open the editor, clean up) and the run (start -> saved run ->
summary sheet). CreateTestbedPage (Traffic Engine) and
CreateSessionStrikeTestbedPage add their module's editor steps.

Deliberate rules, the same for every module:

* Ports are never released or deactivated unless the Controller says this
  facade's own testbed holds them. Not `mine`: that only means "the same
  login", and the suite's login is shared.
* No fixed sleeps: every step waits for its own result.
* start_test() waits for the saved run and fails unless the NTG verdict is
  pass and the summary sheet's enforced checks hold.
* NTG 5.0 auto mode reserves ports on Start, so ensure_ports_reserved()
  only checks the ports are free (or ours); it doesn't reserve by hand.
"""
from playwright.sync_api import Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries import settings
from libraries.base_page import port_number
from libraries.dashboard_page import DashboardPage
from libraries.testbed_spec import TestbedSpec
from libraries.traffic_engine import TrafficEngine


class TestbedFacade:
    __test__ = False  # not a pytest test class

    MODULE = "Traffic Engine"   # the Create Testbed dialog's module radio
    CHECKS = None               # run_metrics checks for a saved run; None = the engine's default

    def __init__(self, page: Page, metrics=None):
        self.page = page
        self.dashboard = DashboardPage(page)
        self.engine = TrafficEngine(page, metrics, checks=self.CHECKS)
        self.testbed_name = None
        self.ports = ()
        self._duration = None

    # --- dashboard ----------------------------------------------------
    def testbed_entry(self, testbed_name):
        return self.dashboard.testbed_entry(testbed_name)

    def create_testbed(self, testbed_name, ports=None):
        """A fresh inactive draft, replacing one of the same name. With
        `ports`, first makes sure nobody else holds them."""
        self.go_home()
        if ports:
            self.dashboard.require_ports_free(ports, own_testbed=testbed_name)
        self.delete_if_exists(testbed_name)
        self.dashboard.create_testbed(testbed_name, module=self.MODULE)
        self.engine.created.append(testbed_name)
        self.testbed_name, self.ports = testbed_name, tuple(ports or ())

    def delete_if_exists(self, testbed_name):
        self.dashboard.remove_testbed(testbed_name)

    def port_row(self, port_number_):
        return self.dashboard.port_row(port_number_)

    def ensure_ports_reserved(self, ports=None):
        """5.0 reserves on Start; here we only make sure nobody else holds them."""
        self.dashboard.require_ports_free(ports or self.ports, own_testbed=self.testbed_name)

    reserve_ports = ensure_ports_reserved
    verify_ports_reserved = ensure_ports_reserved

    def release_port(self, port_number_):
        """Release only a port held by this facade's own testbed."""
        from libraries.ntg_api import NtgApi

        api = NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS)
        row = next((p for p in api.ports() if p["port-id"] == port_number(port_number_)), None)
        if not row or not self.testbed_name or row.get("test-name") != self.testbed_name:
            return
        self.go_home()
        self.dashboard.port_row(port_number_).get_by_role("button", name="Release", exact=True).click()
        confirm = self.page.get_by_role("button", name="Deactivate & release", exact=True)
        try:
            confirm.wait_for(state="visible", timeout=2_000)
            confirm.click()
        except PlaywrightTimeoutError:
            pass
        expect(
            self.dashboard.port_row(port_number_).get_by_role("button", name="Reserve", exact=True)
        ).to_be_visible(timeout=30_000)

    def release_ports(self, ports=None):
        for p in ports or self.ports:
            self.release_port(p)

    release_ports_if_reserved = release_ports

    def edit_testbed(self, testbed_name):
        self.dashboard.open_editor(testbed_name)

    def go_home(self):
        self.dashboard.open()

    def cleanup_testbed(self, testbed_name, ports=None):
        """Delete the testbed (deactivating it frees its ports)."""
        self.dashboard.remove_testbed(testbed_name)
        if testbed_name in self.engine.created:
            self.engine.created.remove(testbed_name)

    def click_next(self):
        """Kept for old scripts. Every step is reachable without Next (the
        library opens steps directly), so this is a no-op."""

    # --- run ----------------------------------------------------------
    def start_test(self, duration=None, assert_pass=True, attempts=5, expect_traffic=True):
        """Start (retrying a rejected start up to `attempts` times), wait
        for the saved run, record the summary sheet, and (by default) fail
        unless it passed with real traffic. `expect_traffic=False` records
        the traffic checks without enforcing them, for a run whose far end
        may not answer."""
        name = self.testbed_name
        spec = TestbedSpec(ports={}, streams=[], duration_s=int(duration or self._duration),
                           expect_traffic=expect_traffic)
        self.engine.start(name, attempts=attempts)
        result = self.engine.wait(name, spec)
        if assert_pass:
            result.assert_passed()
        return result
