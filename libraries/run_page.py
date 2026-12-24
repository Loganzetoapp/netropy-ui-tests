import re
import time

from playwright.sync_api import Page, expect

from libraries.base_page import BasePage, port_label
from libraries.errors import SystemBadStateError
from libraries.stats_table import cell_at, parse_stat, stat_column
from libraries.stop_request import check_stop

# Shown on Statistics when the testbed is active but nothing is running.
# 5.0 can accept Start, look live for a while, then fall back to this with
# no saved run and no error (seen 4/4 for NTP, 2026-10-01).
_ARMED_IDLE = re.compile(r"Ports are armed and idle", re.I)
# A table cell's text as a screen reader reads it: aria-hidden parts (the
# sort arrows) skipped, the pieces (label, unit) separated by spaces.
# textContent would run them together ("Avg▲▼µs").
_READ_TEXT = """el => {
    const parts = [];
    const walk = n => n.childNodes.forEach(c => {
        if (c.nodeType === Node.TEXT_NODE) parts.push(c.textContent);
        else if (c.nodeType === Node.ELEMENT_NODE && c.getAttribute("aria-hidden") !== "true") walk(c);
    });
    walk(el);
    return parts.join(" ").replace(/\\s+/g, " ").trim();
}"""
# A saved run's Result when the testbed has no pass/fail rules. Up to 5.0.16
# such a run read "pass" (a loss-based default); 5.0.34 shows "No rules" and
# the Controller saves verdict null. The NTG hasn't judged the run, so it
# neither passes nor fails it: the summary sheet's enforced checks decide.
NOT_JUDGED = "no rules"
# Verdicts a test treats as "the NTG didn't fail the run".
ACCEPTED_VERDICTS = ("pass", NOT_JUDGED)


class RunPage(BasePage):
    """Statistics — <testbed>: live view and the Test Reports table."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.heading = self.loaded_marker(page)

    @staticmethod
    def loaded_marker(page: Page):
        """Visible exactly while the Statistics page is up. Up to 5.0.16 its
        heading read "Statistics — <testbed>"; 5.0.34 heads it with the
        testbed's name and says "Statistics" only in the breadcrumb."""
        old = page.get_by_role("heading", name=re.compile(r"^Statistics"))
        crumb = page.get_by_role("navigation", name="Breadcrumb").get_by_text("Statistics", exact=True)
        return old.or_(crumb).first

    def run_row(self, run_number: int):
        # Row text runs straight into the badge ("#1LATEST…"), so no \b here.
        return self.page.get_by_role("row").filter(has_text=re.compile(rf"^\s*#{run_number}(?!\d)"))

    def wait_for_run_to_finish(self, run_number: int = 1, timeout: int = 5 * 60_000):
        """After start() from the editor (which lands on Statistics): block
        until run #`run_number` is saved to Test Reports, i.e. the run ended,
        and return that row. Saved rows are the reliable end signal; the
        Stop button is not (the hand-off briefly shows neither Start nor Stop).
        Ending up "armed and idle" with no saved run is a lost run: a
        SystemBadStateError."""
        expect(self.heading).to_be_visible(timeout=30_000)
        row = self.run_row(run_number)
        idle = self.page.get_by_text(_ARMED_IDLE)
        idle_ms, waited = 0, 0
        while row.count() != 1:
            check_stop(f"waiting for run #{run_number}")
            if waited >= timeout:
                raise AssertionError(
                    f"Run #{run_number} was not saved within {timeout // 1000}s. {self.state()}"
                )
            idle_ms = idle_ms + 1_000 if idle.count() else 0
            if idle_ms >= 15_000:
                raise SystemBadStateError(
                    f"Run #{run_number} ended but was never saved (stats lost). {self.state()}"
                )
            self.page.wait_for_timeout(1_000)  # poll interval, not a settle wait
            waited += 1_000
        return row

    @staticmethod
    def verdict(row) -> str:
        """The Result cell of a Test Reports row, lowercased: "pass",
        "fail", or NOT_JUDGED ("no rules") when the testbed has no pass/fail
        rules (5.0.34)."""
        judged = row.get_by_text(re.compile(r"^(pass|fail)$", re.I))
        no_rules = row.get_by_role("button", name="No rules", exact=True)
        expect(judged.or_(no_rules).first).to_be_visible(timeout=30_000)
        if judged.count():
            return judged.first.inner_text().strip().lower()
        return NOT_JUDGED

    def assert_passed(self, row) -> None:
        """The NTG didn't fail the run: "pass", or "no rules" (not judged).
        The whole row goes in the message, so a FAIL says why."""
        verdict = self.verdict(row)
        assert verdict in ACCEPTED_VERDICTS, f"run verdict {verdict!r}; saved run row: {row.inner_text()!r}"

    def verdict_once(self, row, expected: str, timeout: int = 15_000) -> str:
        """The row's verdict once it reads `expected`, or whatever it still
        reads after `timeout`. Re-judging a saved run (new pass criteria)
        updates the cell asynchronously; this lets the caller record the
        verdict instead of failing on the first stale read."""
        cell = row.get_by_text(re.compile(rf"^{re.escape(expected)}$", re.I))
        try:
            expect(cell).to_be_visible(timeout=timeout)
        except AssertionError:
            pass
        return self.verdict(row)

    # --- pass criteria ------------------------------------------------
    # Up to 5.0.16 the result cell's ⚙ button ("Edit pass criteria", a
    # tooltip only) opened a popover per saved run. 5.0.34 replaced it with
    # "No rules" / "Edit this run's rules" buttons; the popover's new fields
    # have not been mapped yet (it only exists on a saved run), so
    # set_pass_criteria is unverified on 5.0.34. Its three rules are number inputs
    # whose <label> isn't tied to them, so they have no accessible names
    # (a11y; data-testid wanted): each is found inside its rule's block.
    _CRITERIA_RULES = {"max_loss_pct": "Max loss", "max_latency_ms": "Max latency",
                       "min_rx_pct": "Min Rx"}

    def criteria_popover(self, run_number: int):
        title = self.page.get_by_text(re.compile(rf"^Pass criteria — Run #{run_number}$"))
        return title.locator("xpath=ancestor::div[.//button[normalize-space()='Save']][1]")

    def set_pass_criteria(self, run_number: int, max_loss_pct=None, max_latency_ms=None,
                          min_rx_pct=None) -> None:
        """Set saved run #`run_number`'s pass criteria and save. A rule
        given as None is turned off (empty field); 0 is a real threshold
        ("0 = require zero loss"). The NTG re-judges the run against them."""
        values = {"max_loss_pct": max_loss_pct, "max_latency_ms": max_latency_ms,
                  "min_rx_pct": min_rx_pct}
        self.run_row(run_number).get_by_role(
            "button", name=re.compile(r"^(⚙|Edit this run.s rules)$")
        ).click()
        popover = self.criteria_popover(run_number)
        expect(popover).to_be_visible()
        for key, label in self._CRITERIA_RULES.items():
            field = popover.locator(".fg").filter(has_text=label).get_by_role("spinbutton")
            text = "" if values[key] is None else f"{values[key]:g}"
            field.fill(text)
            expect(field).to_have_value(text)
        popover.get_by_role("button", name="Save", exact=True).click()
        expect(popover).to_be_hidden(timeout=15_000)

    def _port_stats_table(self):
        """The Statistics page's Port Statistics table (its group header
        row reads "Port ▲ ▼ Totals Tx Rate Rx Rate Latency Jitter")."""
        return self.page.get_by_role("table").filter(
            has=self.page.get_by_role("row", name=re.compile(r"^Port\b.*\bLatency\b"))
        )

    def last_run_port_avg_latency_us(self, port):
        """Port `port`'s average latency in the latest saved run, from the
        Port Statistics table, as (µs, the display's resolution in µs).
        5.0.35's saved-run page has no run-wide "Avg Latency" card; latency
        is per port, for the traffic it received, like the saved run's port
        records. Call on a Statistics page opened after the run was saved
        (DashboardPage.open_stats); opens the run with "Last run #N"."""
        last = self.page.get_by_role("button", name=re.compile(r"^Last run #"))
        live = self.page.get_by_role("button", name="↩ Return to live")
        expect(last.or_(live).first).to_be_visible(timeout=20_000)
        if last.is_visible():
            last.click()
            expect(live).to_be_visible()
        table = self._port_stats_table()
        header_rows = table.get_by_role("row").filter(has=self.page.get_by_role("columnheader"))
        expect(header_rows.first).to_be_visible(timeout=20_000)
        headers = [row.get_by_role("columnheader").evaluate_all(
                       f"hs => hs.map(h => [({_READ_TEXT})(h), h.colSpan, h.rowSpan])")
                   for row in header_rows.all()]
        col, unit = stat_column(headers, "Latency", "Avg")
        row = table.get_by_role("row", name=re.compile(rf"^{re.escape(port_label(port))} "))
        expect(row).to_be_visible(timeout=20_000)
        # The row can show "—" for a moment while the saved run loads.
        deadline = time.monotonic() + 20
        while True:
            text = cell_at(row.evaluate(f"r => Array.from(r.cells, c => [({_READ_TEXT})(c), c.colSpan])"), col)
            if re.search(r"\d", text) or time.monotonic() > deadline:
                return parse_stat(text, unit)
            self.page.wait_for_timeout(250)

    def rows(self):
        return self.page.get_by_role("row").filter(has_text=re.compile(r"^\s*#\d+"))

    def export(self, row, fmt: str):
        """Click a run row's export button (PDF / XLSX / CSV / JSON / FULL /
        ZIP) and return the Download."""
        with self.page.expect_download(timeout=30_000) as download:
            row.get_by_role("button", name=fmt, exact=True).click()
        return download.value

    def delete_run(self, row) -> None:
        row.get_by_role("button", name="Delete run").click()
        confirm = self.page.get_by_role("button", name="Delete", exact=True)
        try:
            confirm.last.wait_for(state="visible", timeout=2_000)
            confirm.last.click()
        except Exception:
            pass
        expect(row).to_have_count(0, timeout=15_000)

    def state(self) -> str:
        header = self.page.locator("h1, h2").first.locator("xpath=..").inner_text()[:300]
        status = self.page.get_by_text(
            re.compile(r"^LIVE ·|Ready to start|armed", re.I)
        ).all_inner_texts()
        return f"Header: {header!r}; status text: {status!r}; toasts: {self.toasts()!r}"
