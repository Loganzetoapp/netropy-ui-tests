import re
import time
from contextlib import contextmanager

from playwright.sync_api import Page, expect

from libraries.base_page import BasePage, port_label
from libraries.errors import SystemBadStateError
from libraries.rules_form import RulesForm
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

    # --- live view ----------------------------------------------------
    def status(self):
        """The badge beside the testbed's name: "0:00:03 / 0:00:44 Live · running
        6%", "Live · Idle" (active, nothing running), "Inactive", or "Saved run
        · #1" once a run's report is open, which a page watching a run does by
        itself when it ends (5.0.35)."""
        return self.page.get_by_role("status", name=re.compile(r"^Run (duration and )?status$"))

    def expect_running(self, timeout: int = 30_000) -> None:
        expect(self.status()).to_contain_text("Live · running", timeout=timeout)

    @contextmanager
    def reports_held_back(self):
        """While this is open, no saved run's report reaches the page, as on
        a slow link; they all arrive when it closes. Only the browser's own
        requests wait: the unit isn't touched."""
        held = []
        report = re.compile(r"/runs/[^/?]+\?since=")
        self.page.route(report, lambda route: held.append(route))
        try:
            yield
        finally:
            for route in held:
                route.continue_()
            self.page.unroute(report)

    def live_row(self):
        """The Test Reports row of the run in progress: "Live / In progress /
        0:00:03 / Running". Gone once the run is saved under its number."""
        return self.page.get_by_role("row").filter(has_text="In progress")

    def wait_for_traffic(self, port, timeout: int = 20_000) -> None:
        """Until `port` is sending and receiving right now: its one-second Tx
        and Rx rates in Port Statistics are both above zero. Totals don't
        count, so figures frozen from an earlier run never pass."""
        deadline = time.monotonic() + timeout / 1000
        while True:
            shown = {way: self._port_stat(port, "Current (Last 1 s)", f"{way} Rate")[0] for way in ("Tx", "Rx")}
            if all(re.search(r"[1-9]", text) for text in shown.values()):
                return
            assert time.monotonic() < deadline, (
                f"{port_label(port)} is not passing traffic both ways: current rates {shown}. {self.state()}"
            )
            self.page.wait_for_timeout(500)  # poll interval

    # The live view's graph card: GRAPHS picks what is drawn; "Aggregate" /
    # "Per Stream", the Scope and the Direction buttons what of it.
    GRAPHS = ("Throughput", "Packet Rate", "Frame Loss", "Latency", "Jitter")

    def _graph_card(self):
        """The innermost element holding the graph's buttons and its title.
        Anchored on "Scope", which every graph has: Frame Loss has no Tx / Rx
        buttons, and Per Stream swaps All Ports / Average for Total."""
        return (
            self.page.locator("div, section")
            .filter(has=self.page.get_by_role("combobox", name="Graph time window"))
            .filter(has=self.page.get_by_role("button", name=re.compile(r"^\S+ Throughput$")))
            .filter(has=self.page.get_by_text("Scope", exact=True))
            .last
        )

    def graph_button(self, name: str):
        """A button of the graph card by its label ("Latency", "Per Stream",
        "Port 1", "Tx"). A graph's own button has an icon before the label."""
        icon = r"\S+ " if name in self.GRAPHS else ""
        return self._graph_card().get_by_role("button", name=re.compile(rf"^{icon}{re.escape(name)}$"))

    def graph_title(self, name: str):
        """Visible exactly while graph `name` is the one drawn."""
        return self._graph_card().get_by_text(name, exact=True)

    def graph_window(self):
        return self.page.get_by_role("combobox", name="Graph time window")

    # --- pass criteria ------------------------------------------------
    # Up to 5.0.16 the result cell's ⚙ button opened a "Pass criteria" popover
    # (Max loss / Max latency / Min Rx). 5.0.35's "Edit this run's rules"
    # button opens the "Rules of run N" dialog instead: the same rule list as
    # the testbed's Test Evaluation (RulesForm), for this run only.
    def rules_dialog(self, run_number: int):
        return self.page.get_by_role("dialog", name=f"Rules of run {run_number}")

    def set_pass_criteria(self, run_number: int, max_loss_pct) -> None:
        """Judge saved run #`run_number` by frame loss alone: at most
        `max_loss_pct` % over the whole test (0 is a real threshold: zero loss)."""
        self.judge_run(run_number, metric="Frame loss", op="at most", value=max_loss_pct, unit="%")

    def judge_run(self, run_number: int, metric: str, op: str, value, unit: str = None,
                  applies_to: str = "Whole test") -> None:
        """Judge saved run #`run_number` by one rule: rule 1 becomes this one
        and is turned on, every other rule is turned off, and the dialog is
        saved. The NTG then judges the run again (read it with
        verdict_once). `metric`: "Frame loss", "Latency, average", "Latency,
        maximum", "Jitter" or "Received rate" (5.0.35)."""
        self.run_row(run_number).get_by_role(
            "button", name=re.compile(r"^Edit this run.s rules$")
        ).click()
        dialog = self.rules_dialog(run_number)
        expect(dialog).to_be_visible()
        rules = RulesForm(dialog)
        rules.set_rule(1, metric=metric, applies_to=applies_to, op=op, value=value, unit=unit, on=True)
        for number in range(2, rules.count() + 1):
            rules.set_rule(number, on=False)
        dialog.get_by_role("button", name="Save", exact=True).click()
        expect(dialog).to_be_hidden(timeout=15_000)

    def _port_stats_table(self):
        """The Statistics page's Port Statistics table (its group header
        row reads "Port ▲ ▼ Totals Tx Rate Rx Rate Latency Jitter")."""
        return self.page.get_by_role("table").filter(
            has=self.page.get_by_role("row", name=re.compile(r"^Port\b.*\bLatency\b"))
        )

    def _port_stat(self, port, group: str, stat: str):
        """`port`'s cell under `group` / `stat` in the Port Statistics table,
        as (text, the unit in the column's header). Call it once the page shows
        the table, live or for a saved run."""
        table = self._port_stats_table()
        header_rows = table.get_by_role("row").filter(has=self.page.get_by_role("columnheader"))
        expect(header_rows.first).to_be_visible(timeout=20_000)
        headers = [row.get_by_role("columnheader").evaluate_all(
                       f"hs => hs.map(h => [({_READ_TEXT})(h), h.colSpan, h.rowSpan])")
                   for row in header_rows.all()]
        col, unit = stat_column(headers, group, stat)
        row = table.get_by_role("row", name=re.compile(rf"^{re.escape(port_label(port))} "))
        expect(row).to_be_visible(timeout=20_000)
        cells = row.evaluate(f"r => Array.from(r.cells, c => [({_READ_TEXT})(c), c.colSpan])")
        return cell_at(cells, col), unit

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
        # The row can show "—" for a moment while the saved run loads.
        deadline = time.monotonic() + 20
        while True:
            text, unit = self._port_stat(port, "Latency", "Avg")
            if re.search(r"\d", text) or time.monotonic() > deadline:
                return parse_stat(text, unit)
            self.page.wait_for_timeout(250)

    def rows(self):
        return self.page.get_by_role("row").filter(has_text=re.compile(r"^\s*#\d+"))

    @staticmethod
    def started(row) -> str:
        """A run row's Started cell ("Dec 26, 13:57:07"): the one with a time of
        day after a date (Duration is a bare "0:00:44")."""
        return row.get_by_role("cell", name=re.compile(r"^\w+ \d+, \d+:\d\d:\d\d$")).inner_text().strip()

    @staticmethod
    def duration_cell(row, duration: str):
        """Visible exactly while a run row's Duration reads `duration` ("0:00:20")."""
        return row.get_by_role("cell", name=duration, exact=True)

    # The row's PDF button downloads at once. Every format is in the "Export
    # this run" dialog behind "More formats", with a range and a resolution
    # (5.0.34; up to 5.0.16 the row had one button per format).
    EXPORT_FORMATS = ("PDF", "CSV", "XLSX", "JSON", "ZIP", "Report JSON")

    def export(self, row, fmt: str):
        """Export a run in one of EXPORT_FORMATS, the entire run at the
        dialog's defaults, and return the Download."""
        row.get_by_role("button", name="More formats", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="Export this run")
        choice = dialog.get_by_role("button", name=fmt, exact=True)
        choice.click()
        expect(choice).to_have_attribute("aria-pressed", "true")
        with self.page.expect_download(timeout=30_000) as download:
            dialog.get_by_role("button", name="Download", exact=True).click()
        expect(dialog).to_be_hidden()
        return download.value

    def download_pdf(self, row):
        """The run row's own PDF button; returns the Download."""
        with self.page.expect_download(timeout=30_000) as download:
            row.get_by_role("button", name="PDF", exact=True).click()
        return download.value

    def delete_run(self, row) -> None:
        """Delete a saved run. One click, no confirmation (5.0.35)."""
        row.get_by_role("button", name="Delete this run", exact=True).click()
        expect(row).to_have_count(0, timeout=15_000)

    def state(self) -> str:
        header = self.page.locator("h1, h2").first.locator("xpath=..").inner_text()[:300]
        status = self.page.get_by_text(
            re.compile(r"^LIVE ·|Ready to start|armed", re.I)
        ).all_inner_texts()
        return f"Header: {header!r}; status text: {status!r}; toasts: {self.toasts()!r}"
