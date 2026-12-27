import re
from typing import Set

from playwright.sync_api import Download, Locator, Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from libraries import settings
from libraries.base_page import BasePage, port_label, port_number
from libraries.errors import PortsBusyError
from libraries.login_page import LoginPage
from libraries.port_ownership import held_by_others, reserved_by_hand


class DashboardPage(BasePage):
    """The dashboard: Ports, Network Profiles, the Testbeds list (table
    rows since 5.0.16, card tiles before) and the actions on a testbed."""

    def __init__(self, page: Page):
        super().__init__(page)
        # 5.0.15: "New Testbed" in the Testbeds header, and again in the empty-list hint.
        self.create_button = page.get_by_role("button", name="New Testbed", exact=True).first
        self.testbeds_card = self._card("Testbeds")
        self.profiles_card = self._card("Network Profiles")
        self.marker = self.loaded_marker(page)
        # Port numbers this object reserved by hand and hasn't released.
        self.hand_reserved: Set[int] = set()

    def _card(self, title: str):
        """The dashboard card whose heading is "<title> <count>"."""
        return self.page.locator(".card").filter(
            has=self.page.get_by_role("heading", name=re.compile(rf"^{re.escape(title)}\b"))
        )

    @staticmethod
    def loaded_marker(page: Page):
        """Visible exactly when the dashboard is up. 5.0.15: the Ports card's
        heading, "Ports 4" (5.0.13 had a "Port Status" label). Anchored on
        the count so the editor's own "Ports" step heading doesn't match."""
        return page.get_by_role("heading", name=re.compile(r"^Ports\s*\d+$"))

    # --- navigation ---------------------------------------------------
    def open(self) -> None:
        """From anywhere in the app back to a loaded dashboard. Uses the
        SPA's own "← Dashboard" (a hard reload mid-run has crashed teardown
        before, and goto("/") stays on Settings) and discards unsaved edits.
        Works with a modal left open by a failed step (teardown needs that).
        Already on the dashboard: no reload."""
        from libraries.run_page import RunPage

        self.close_modals()
        self.dismiss_toasts()
        port_status = self.marker
        # The editor has two (page header + the sticky testbed bar); take
        # whichever is on screen.
        back = self.back_button
        # Mid-navigation neither is up yet; give the view a moment to settle
        # before deciding (any other view falls through to goto below).
        try:
            expect(port_status.or_(back).first).to_be_visible(timeout=5_000)
        except AssertionError:
            pass
        if back.count() and back.is_visible():
            # Unsaved edits prompt for Discard; otherwise the dashboard appears.
            discard = self.page.get_by_role("button", name="Discard", exact=True)
            on_statistics = RunPage(self.page).status().count() > 0
            self._leave_by(back, arrived=self.testbeds_heading().or_(discard).first,
                           watch_ms=1_000 if on_statistics else 0)
            expect(port_status.or_(discard).first).to_be_visible(timeout=20_000)
            if discard.is_visible():
                discard.click()
        elif not (port_status.is_visible() and self.create_button.is_visible()):
            self.page.goto("/")
        expect(port_status).to_be_visible(timeout=20_000)
        self.wait_loaded()

    @property
    def back_button(self) -> Locator:
        """"← Dashboard", on the editor and on Statistics."""
        return self.page.get_by_role("button", name="← Dashboard").filter(visible=True).first

    @staticmethod
    def _leave_by(back, arrived, watch_ms: int, settle_ms: int = 5_000) -> None:
        """Click `back` until the app has left its page for good. Statistics
        comes back over the dashboard when it was left while a run's report
        was loading (5.0.35, REPORT_TAKES_OVER in known_issues.py): `watch_ms`
        is how long to look out for that. The next click holds."""
        for _ in range(3):
            back.click()
            try:
                arrived.wait_for(state="visible", timeout=settle_ms)
            except PlaywrightTimeoutError:
                if back.is_visible():
                    continue
                return  # left, and the dashboard is still loading
            if not watch_ms:
                return
            try:
                back.wait_for(state="visible", timeout=watch_ms)
            except PlaywrightTimeoutError:
                return  # it stayed on the dashboard
        raise AssertionError('"← Dashboard": still on this page after 3 clicks')

    def sign_out(self) -> None:
        """Menu -> Sign out, back to the login form. Only in a context that
        signed in for itself: the `page` and `dashboard` fixtures share one
        session, and this ends it."""
        self.page.get_by_role("button", name="Menu").click()
        self.page.get_by_role("button", name="Sign out").click()
        expect(LoginPage(self.page).sign_in_button).to_be_visible()

    def close_modals(self) -> None:
        """Dismiss any open app modal via its Cancel/Close button, else
        Escape. 5.0.13's were plain .modal-overlay divs; 5.0.15's Create
        Testbed is a role="dialog"."""
        overlay = self.page.locator(".modal-overlay, [role=dialog]")
        for _ in range(3):
            if overlay.count() == 0 or not overlay.first.is_visible():
                return
            close = overlay.first.get_by_role("button", name=re.compile(r"^(Cancel|Close|✕|×)$"))
            if close.count():
                close.first.click()
            else:
                self.page.keyboard.press("Escape")
            try:
                expect(overlay).to_have_count(0, timeout=3_000)
            except AssertionError:
                continue

    def testbeds_heading(self):
        """5.0.15: "Testbeds N", N = saved testbeds (5.0.13 had "N saved · M active")."""
        return self.page.get_by_role("heading", name=re.compile(r"^Testbeds\s*\d+"))

    def wait_loaded(self) -> None:
        """Block until the Testbeds list has loaded (its heading shows the
        count). Ports renders first, so an instant tile count right after
        landing would see zero cards."""
        expect(self.testbeds_heading()).to_be_visible(timeout=20_000)

    # --- ports --------------------------------------------------------
    def port_row(self, port):
        # Anchored: "Port 3" must not also match a row whose text mentions it.
        return self.page.get_by_role("row", name=re.compile(rf"^{port_label(port)}\b"))

    def first_unreserved_port(self):
        """The lowest-numbered port showing "Unreserved", or None."""
        for n in range(1, 9):
            if self.port_row(n).get_by_text("Unreserved", exact=True).is_visible():
                return n
        return None

    def reserve_port(self, port) -> None:
        """Reserve a port by hand (no testbed). It stays reserved until
        release_port, or this same object's release_hand_reserved."""
        row, n = self.port_row(port), port_number(port)
        with self.page.expect_response(_is_port_answer("reserve", n), timeout=15_000) as answer:
            row.get_by_role("button", name="Reserve", exact=True).click()
            self.hand_reserved.add(n)  # from the click on: if nothing answers, it may still have landed
        if not answer.value.ok:
            self.hand_reserved.discard(n)  # refused: whoever holds it, it isn't this test
        _require_ok(answer.value, "reserve", n)
        expect(row.get_by_text("Reserved", exact=True)).to_be_visible()
        expect(row.get_by_role("button", name="Release", exact=True)).to_be_visible()

    def release_port(self, port) -> None:
        """Release a port this test reserved by hand (plain reservation, no
        testbed). Never call this on a port you didn't reserve."""
        row, n = self.port_row(port), port_number(port)
        held = n in self.hand_reserved
        with self.page.expect_response(_is_port_answer("release", n), timeout=15_000) as answer:
            row.get_by_role("button", name="Release", exact=True).click()
            self.hand_reserved.discard(n)  # from the click on it may be someone else's
        if held and not answer.value.ok:
            self.hand_reserved.add(n)  # refused: still this test's, so teardown tries again
        _require_ok(answer.value, "release", n)
        expect(row.get_by_text("Unreserved", exact=True)).to_be_visible()
        expect(row.get_by_role("button", name="Reserve", exact=True)).to_be_visible()

    def release_hand_reserved(self) -> None:
        """Teardown for reserve_port: release the ports this object reserved
        and hasn't released, if they are still reserved by hand. The suite's
        login is shared, so a Release button alone doesn't make a port ours."""
        if not self.hand_reserved:
            return
        self.open()
        rows = self._controller_ports()
        for port in sorted(self.hand_reserved):
            if reserved_by_hand(rows, port):
                self.release_port(port)
                continue
            self.hand_reserved.discard(port)
            row = next((r for r in rows if r["port-id"] == port and r.get("reserved")), None)
            if row:
                print(f"Port {port} is still reserved and was left alone (test-name {row.get('test-name')!r}, "
                      f"user {row.get('user')!r}, mine {row.get('mine')!r})")

    @staticmethod
    def _controller_ports() -> list:
        from libraries.ntg_api import NtgApi

        return NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS).ports()

    @staticmethod
    def port_holders(ports, own_testbed: str = None) -> dict:
        """{port number: "testbed 'X' (user)"} for each of `ports` that is
        reserved by anything but `own_testbed`, from the Controller's port
        list. The rule (never `mine`) is port_ownership.held_by_others."""
        rows = DashboardPage._controller_ports()
        return held_by_others(rows, {port_number(p) for p in ports}, own_testbed)

    def require_ports_free(self, ports, own_testbed: str = None) -> None:
        busy = self.port_holders(ports, own_testbed)
        if busy:
            held = ", ".join(f"Port {n} by {who}" for n, who in sorted(busy.items()))
            raise PortsBusyError(f"Ports in use by someone else: {held}")

    # --- testbeds -----------------------------------------------------
    def saved_count(self) -> int:
        """The Testbeds heading's count of saved testbeds."""
        self.wait_loaded()
        text = self.testbeds_heading().inner_text()
        return int(re.search(r"Testbeds\s*(\d+)", text).group(1))

    def testbed_entry(self, name: str):
        """A testbed's entry on the dashboard, matched on its exact name (so
        "T10-A" never also matches "T10-AB"). 5.0.16 dropped the card view:
        each testbed is a table row (name, Start, Stats, Edit and the Export
        / Clone / Delete icons). 5.0.13-5.0.15 card tiles (.tb-tile, which
        the page fixture pins) still match. Only rows with an Edit button:
        not a row's expanded details."""
        return (
            self.page.locator(".tb-tile, tbody tr")
            .filter(has=self.page.get_by_text(name, exact=True))
            .filter(has=self.page.get_by_role("button", name="Edit", exact=True))
        )

    def create_dialog(self):
        """The Create Testbed dialog (open it with create_button)."""
        return self.page.get_by_role("dialog").filter(has_text="Create Testbed")

    def create_name_field(self):
        return self.create_dialog().get_by_label("Testbed name")

    def pick_module(self, module: str) -> None:
        """Pick "Traffic Engine" / "Session Strike" in the open Create dialog.
        Its Create button is disabled until a module is picked (5.0.14)."""
        self.create_dialog().get_by_role("radiogroup", name="Module").get_by_role(
            "radio", name=re.compile(rf"^{re.escape(module)}\b")
        ).check()

    def create_submit_button(self) -> Locator:
        return self.create_dialog().get_by_role("button", name=re.compile(r"Create$"))

    def cancel_create(self) -> None:
        dialog = self.create_dialog()
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(dialog).to_be_hidden()

    def create_testbed(self, name: str, activatable: bool = True, module: str = "Traffic Engine"):
        """Create an inactive draft for `module` ("Traffic Engine", "Session
        Strike"); returns its tile. With `activatable` (the default) the
        name must fit the 15-char limit that activation needs; drafts that
        are never started may skip it."""
        assert not activatable or len(name) <= settings.MAX_TESTBED_NAME_LEN, (
            f"Testbed name {name!r} is over {settings.MAX_TESTBED_NAME_LEN} chars; "
            "the unit saves it but 502s on activate."
        )
        self.create_button.click()
        dialog = self.create_dialog()
        field = self.create_name_field()
        field.fill(name)
        # 5.0.15's field stops at 16 characters (maxlength) and silently drops
        # the rest; a cut name would leave a draft no teardown can find.
        try:
            expect(field).to_have_value(name, timeout=2_000)
        except AssertionError:
            self.close_modals()
            raise AssertionError(
                f"Testbed name {name!r} ({len(name)} chars) doesn't fit the Create dialog's "
                f"{field.get_attribute('maxlength')}-character limit; nothing was created"
            ) from None
        self.pick_module(module)
        self.create_submit_button().click()
        expect(dialog).to_have_count(0, timeout=10_000)
        # Since 5.0.15 the new draft opens in its editor, a moment after the
        # dialog closes. Wait for that, then go back: callers expect the
        # dashboard, and leaving early would be undone by the late navigation.
        expect(self.page.get_by_role("tablist", name="Editor steps")).to_be_visible(timeout=15_000)
        self.open()
        tile = self.testbed_entry(name)
        expect(tile).to_have_count(1, timeout=10_000)
        return tile

    def import_testbed(self, path) -> None:
        """Feed a testbed JSON to the Testbeds card's Import (a hidden file
        input behind the "Import testbed JSON" button)."""
        self.testbeds_card.locator('input[type="file"]').set_input_files(str(path))

    def export_testbed(self, name: str) -> Download:
        """The testbed's "Export config JSON" icon -> "Export anyway"; returns
        the Download ("<name>.json"). A draft always gets that confirm first
        ("incomplete and not active on the unit"), even a valid one."""
        self.tile_icon(name, "Export config JSON").click()
        confirm = self.page.get_by_role("button", name="Export anyway", exact=True)
        expect(confirm).to_be_visible(timeout=10_000)
        with self.page.expect_download(timeout=10_000) as download:
            confirm.click()
        return download.value

    def testbed_uid(self, name: str) -> str:
        """The testbed's 32-hex UID. Its row carries it only as the tooltip
        (data-tip) of the UID chip: there is no label or role to go by."""
        tips = self.testbed_entry(name).locator("[data-tip]").evaluate_all(
            "es => es.map(e => e.getAttribute('data-tip'))"
        )
        uids = [t for t in tips if re.fullmatch(r"[0-9a-f]{32}", t or "")]
        assert len(uids) == 1, f"{name}: expected one UID on its row, found {uids}"
        return uids[0]

    def open_draft(self, name: str, ports=(), step: int = None, network_view: str = None):
        """A fresh draft `name` (any old one removed) open in the editor,
        with `ports` enabled and step `step` expanded; returns the editor.
        For hardware-free tests: a draft reserves nothing."""
        from libraries.testbed_editor_page import TestbedEditorPage

        self.remove_testbed(name)
        self.create_testbed(name, activatable=False)
        self.open_editor(name)
        editor = TestbedEditorPage(self.page)
        for port in ports:
            editor.set_port_enabled(port, True)
        if step:
            editor.open_step(step, only=True)
        if network_view:
            editor.set_network_view(network_view)
        return editor

    def open_editor(self, name: str) -> None:
        """Edit -> the testbed's editor (any module: they share the stepper)."""
        self.tile_button(name, "Edit").click()
        expect(self.page.get_by_role("tablist", name="Editor steps")).to_be_visible(timeout=15_000)

    def open_stats(self, name: str) -> None:
        from libraries.run_page import RunPage

        self.tile_button(name, "Stats").click()
        expect(RunPage.loaded_marker(self.page)).to_be_visible(timeout=30_000)

    def state_cell(self, name: str, state: str):
        """Visible exactly while testbed `name`'s State cell reads `state`:
        "inactive", "active" (on the unit, nothing running) or "Running"."""
        return self.testbed_entry(name).get_by_role("cell", name=state, exact=True)

    def tile_button(self, name: str, label: str):
        """Exact on purpose: the testbed's name is a button too, and "Edit"
        would also match one called "T10-EditLive"."""
        return self.testbed_entry(name).get_by_role("button", name=label, exact=True)

    def is_running(self, name: str):
        """A locator that is visible exactly while `name` has traffic running.
        Not in the first ~0.1 s after the dashboard opens, when a running
        testbed's row still reads "active" (5.0.35): don't conclude from its
        absence there; use finds_running() or wait_for_saved_runs()."""
        return self.tile_button(name, "Stop")

    def finds_running(self, name: str, settle_ms: int = 2_000) -> bool:
        """Is `name` running now? An "active" row gets `settle_ms` to change
        to "Running" first."""
        stop = self.is_running(name)
        if self.state_cell(name, "active").count():
            try:
                stop.wait_for(state="visible", timeout=settle_ms)
            except PlaywrightTimeoutError:
                return False
        return stop.count() > 0

    def keeps_running(self, name: str, seconds: int, appear_ms: int = 10_000) -> None:
        """Assert `name` stays live (Stop visible) for `seconds` more,
        checked every second: catches a run that silently ends early. Right
        after the dashboard opens, the row can be up before its Stop is."""
        stop = self.is_running(name)
        try:
            stop.wait_for(state="visible", timeout=appear_ms)
        except PlaywrightTimeoutError:
            raise AssertionError(f"{name}: not running. Toasts: {self.toasts()!r}") from None
        for elapsed in range(seconds):
            assert stop.count() == 1 and stop.is_visible(), (
                f"{name}: run ended {elapsed}s into a {seconds}s keep-running check. "
                f"Toasts: {self.toasts()!r}"
            )
            self.page.wait_for_timeout(1_000)  # poll interval

    def start_from_tile(self, name: str, timeout: int = 90_000) -> None:
        from libraries.testbed_editor_page import TestbedEditorPage

        TestbedEditorPage(self.page).start(self.tile_button(name, "Start"), timeout)

    def stop_from_tile(self, name: str, timeout: int = 30_000) -> None:
        stop = self.tile_button(name, "Stop")
        expect(stop).to_be_visible(timeout=15_000)
        stop.click()
        expect(stop).to_have_count(0, timeout=timeout)

    def confirm_panel(self, label: str):
        """The open Delete / Clone confirm of a testbed: a plain div in the
        Testbeds card (no role="dialog"), the innermost one holding Cancel
        and `label`. Scoped to the card on purpose: Network Profiles rows
        have icon buttons named "Delete" and "Clone" too. Matches nothing
        while no confirm is open."""
        return self._confirm_in(self.testbeds_card, label)

    def _confirm_in(self, card, label: str):
        button = self.page.get_by_role("button", name=label, exact=True)
        cancel = self.page.get_by_role("button", name="Cancel", exact=True)
        return card.locator("div").filter(has=cancel).filter(has=button).last

    def confirm_button(self, label: str):
        return self.confirm_panel(label).get_by_role("button", name=label, exact=True)

    def clone_name_field(self):
        """The open Clone confirm's new-name field (prefilled "<name>-copy").
        It sits outside the Cancel/Clone button row: take the innermost div
        holding both the Clone button and a textbox."""
        clone = self.page.get_by_role("button", name="Clone", exact=True)
        return self.testbeds_card.locator("div").filter(has=clone).filter(
            has=self.page.get_by_role("textbox")
        ).last.get_by_role("textbox")

    def tile_icon(self, name: str, tip: str):
        """A testbed's icon button ("Delete", "Clone (without ports)",
        "Export config JSON"); they're named only by their wrapper's data-tip."""
        return self.testbed_entry(name).locator(f'[data-tip="{tip}"] button')

    def clone_testbed(self, name: str, new_name: str):
        """The testbed's "Clone (without ports)" icon -> name -> Clone."""
        self.tile_icon(name, "Clone (without ports)").click()
        field = self.clone_name_field()
        field.fill(new_name)
        self.confirm_button("Clone").click()
        tile = self.testbed_entry(new_name)
        expect(tile).to_have_count(1, timeout=15_000)
        return tile

    def reports_button(self, name: str):
        """5.0.9: a button labelled with the saved-run count ("1"), tooltip
        "View saved runs on the Stats page"."""
        return self.testbed_entry(name).get_by_role("button", name=re.compile(r"^\d+$"))

    def wait_for_saved_runs(self, name: str, count: int, timeout: int = 60_000) -> None:
        """Until the testbed's row counts `count` saved runs. Open Statistics
        after this, not right after a run ends: 5.0.35's Statistics page
        asks for the runs once as it opens and never again."""
        cell = self.testbed_entry(name).get_by_role("cell", name=str(count), exact=True)
        expect(cell).to_be_visible(timeout=timeout)

    def remove_testbed(self, name: str) -> None:
        """Stop, deactivate (frees its ports) and delete testbed `name` if it
        exists. Only ever touches that one testbed, and only one this
        account can delete (the delete button is disabled otherwise)."""
        self.open()
        tile = self.testbed_entry(name)
        if tile.count() == 0:
            return
        if self.finds_running(name):
            self.stop_from_tile(name)
        self.tile_icon(name, "Delete").click()
        # Active testbeds get "Deactivate / Delete" first; deactivate so the
        # ports are released cleanly, then delete the inactive draft.
        deactivate = self.page.get_by_role("button", name="Deactivate", exact=True)
        delete = self.confirm_button("Delete")
        expect(deactivate.or_(delete).first).to_be_visible(timeout=10_000)
        if deactivate.is_visible():
            deactivate.click()
            expect(deactivate).to_be_hidden(timeout=30_000)
            self.tile_icon(name, "Delete").click()
        delete.click()
        expect(tile).to_have_count(0, timeout=20_000)

    # --- network profiles -----------------------------------------------
    # The list is dashboard-global and shared: only ever touch a profile by
    # its exact name.
    def profile_row(self, name: str):
        return self.profiles_card.get_by_role(
            "row", name=re.compile(rf"^Expand details {re.escape(name)} ")
        )

    def export_profile(self, name: str):
        """Click the row's "Export profile JSON"; returns the Download
        ("<name>.netprofile.json")."""
        with self.page.expect_download(timeout=10_000) as download:
            self.profile_row(name).get_by_role("button", name="Export profile JSON").click()
        return download.value

    def import_profiles(self, path) -> None:
        """Feed a .netprofile.json to the card's Import (a hidden file input)."""
        self.profiles_card.locator('input[type="file"]').set_input_files(str(path))

    def remove_profile(self, name: str) -> None:
        """Delete profile `name` if it exists (row Delete -> confirm)."""
        self.open()
        row = self.profile_row(name)
        if row.count() == 0:
            return
        row.get_by_role("button", name="Delete", exact=True).click()
        # The confirm is a plain div in the card, beside rows whose icon
        # buttons are also named "Delete".
        self._confirm_in(self.profiles_card, "Delete").get_by_role(
            "button", name="Delete", exact=True
        ).click()
        expect(row).to_have_count(0, timeout=10_000)


def _is_port_answer(action: str, port: int):
    """Matches the unit's answer to a Reserve or Release click:
    POST /ctrl/v1/units/<unit>/ports/<port>/<action>."""
    url = re.compile(rf"/ports/{port}/{action}$")
    return lambda response: response.request.method == "POST" and bool(url.search(response.url))


def _require_ok(response, action: str, port: int) -> None:
    assert response.ok, (f"Port {port}: the unit refused to {action} it: "
                         f"HTTP {response.status} {response.text()[:300]}")
