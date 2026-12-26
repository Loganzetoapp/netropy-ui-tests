"""One call from a TestbedSpec to a checked, recorded run:

    result = traffic_engine.run("T10-UDP", SPEC)
    result.assert_passed()

build (create + configure) -> start (crash check on failure) -> wait for
the saved run -> read it through the API -> summary-sheet checks."""
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from playwright.sync_api import Page

from libraries import settings
from libraries.dashboard_page import DashboardPage
from libraries.errors import SystemBadStateError
from libraries.run_page import RunPage
from libraries.testbed_editor_page import TestbedEditorPage
from libraries.testbed_spec import PortSpec, StreamSpec, TestbedSpec
from libraries.unit_health import UnitHealth

# How long a run may take beyond its configured length: activation,
# the post-run tail, and saving.
_RUN_SLACK_MS = 3 * 60_000


@dataclass
class RunResult:
    testbed: str
    verdict: str          # the Test Reports row's Result: "pass", "fail" or "no rules" (5.0.34)
    row_text: str
    ntg: Optional[dict]   # the run digest recorded on the summary sheet
    metrics: object = None
    samples: Optional[list] = None   # the saved run's per-second sample[] (never in history)

    def assert_passed(self) -> None:
        """The NTG didn't fail the run ("pass", or "no rules" when the
        testbed has no pass/fail rules) AND the summary sheet's enforced
        checks hold (traffic was really sent and received)."""
        from libraries.run_page import ACCEPTED_VERDICTS

        failed = self.metrics.failed_checks() if self.metrics else []
        assert self.verdict in ACCEPTED_VERDICTS and not failed, (
            f"{self.testbed}: verdict {self.verdict!r}; failed checks "
            f"{[(c['name'], c['measured']) for c in failed]}; saved run row: {self.row_text!r}"
        )

    def assert_full_length(self, configured_s: float, tolerance: float = 5) -> None:
        """The run really sent for `configured_s`. Judged by the summary's
        measured duration: the row and `duration-sec` show the configured
        one even for a run that was cut short (5.0.35)."""
        measured = ((self.ntg or {}).get("summary") or {}).get("duration")
        assert measured and abs(measured - configured_s) <= tolerance, (
            f"{self.testbed}: sent for {measured} s of {configured_s} s"
        )


class TrafficEngine:
    """The high-level library: what a traffic test calls."""

    def __init__(self, page: Page, metrics=None, checks=None):
        """`checks`: what a saved run is held to on the summary sheet;
        default run_metrics.standard_checks (frames sent and received).
        Session Strike passes run_metrics.session_strike_checks."""
        self.page = page
        self.metrics = metrics
        self.checks = checks
        self.dashboard = DashboardPage(page)
        self.editor = TestbedEditorPage(page)
        self.runs = RunPage(page)
        self.health = UnitHealth(page)
        self.created = []

    # --- build --------------------------------------------------------
    def create(self, name: str, spec: TestbedSpec) -> None:
        """Fresh testbed `name` configured per `spec`, left open in the editor."""
        self.dashboard.require_ports_free(spec.port_numbers, own_testbed=name)
        self.dashboard.remove_testbed(name)
        self.dashboard.create_testbed(name)
        self.created.append(name)
        self.dashboard.open_editor(name)
        self.configure(spec)

    def configure(self, spec: TestbedSpec) -> None:
        self.enable_ports(spec.port_numbers)
        self.set_line_rates(spec.ports)
        self.set_addresses(spec.ports)
        self.add_streams(spec.streams, frame_size=spec.frame_size)
        self.set_run_length(spec.duration_s, spec.ramp)

    # The five editor steps, in the order they are used. CreateTestbedPage
    # calls them one at a time.
    def enable_ports(self, ports: Iterable[int]) -> None:
        self.editor.open_step(1)
        for n in ports:
            self.editor.set_port_enabled(n, True)

    def set_line_rates(self, ports: Dict[int, PortSpec]) -> None:
        for n, p in ports.items():
            if p.peer is not None:
                self.editor.set_peer(n, p.peer)
            if p.rate is not None:
                self.editor.set_line_rate(n, p.rate, p.unit)

    def set_addresses(self, ports: Dict[int, PortSpec]) -> None:
        """Each port's IP, prefix, gateway and host count. A `dst_ip` is only
        checked, before anything is typed: a stream addresses its destination
        host, so there is nowhere else to point it (since 5.0.14)."""
        for n, p in ports.items():
            if p.dst_ip and p.dst_ip not in {q.ip for m, q in ports.items() if m != n}:
                raise ValueError(
                    f"Port {n}: destination {p.dst_ip} is no other port's IP; a stream can only "
                    "address a host in the testbed"
                )
        for n, p in ports.items():
            if p.ip:
                self.editor.set_port_address(n, p.ip, p.cidr or (64 if ":" in p.ip else 32), gateway_ip=p.gateway_ip)
                if p.hosts != 1:
                    self.editor.set_host_count(n, p.hosts)

    def add_streams(self, streams: List[StreamSpec], frame_size: int = None) -> None:
        """Add `streams` below any rows already there, then set each new
        row's own frame size and direction. `frame_size` is "apply to all":
        every row, earlier ones too."""
        self.editor.open_step(3)
        first = self.editor.stream_rows().count()
        for s in streams:
            self.editor.add_stream(s.protocol, quantity=s.quantity, name=s.name)
        if frame_size:
            self.editor.set_all_frame_sizes(frame_size)
        rows = [s for s in streams for _ in range(s.quantity)]
        for i, s in enumerate(rows, start=first):
            if s.frame_size is not None:
                self.editor.set_stream_frame_size(i, s.frame_size)
            if s.direction != "bidirectional":
                self.editor.set_stream_direction(i, s.direction)

    def set_run_length(self, duration_s: int = None, ramp: Tuple[int, int, int] = None) -> None:
        """A (up, hold, down) `ramp` if given, else a flat run of `duration_s`."""
        if ramp:
            self.editor.set_ramp(*ramp)
        else:
            self.editor.set_duration(duration_s)

    # --- run ----------------------------------------------------------
    def start(self, name: str, attempts: int = 1) -> None:
        """Start from the editor (retrying a rejected start up to `attempts`
        times); on failure decide system vs test failure."""
        try:
            self.editor.start(attempts=attempts)
        except Exception as exc:
            self.health.diagnose_failed_start(name, exc)

    def wait(self, name: str, spec: TestbedSpec, run_number: int = 1, label: str = "main") -> RunResult:
        try:
            row = self.runs.wait_for_run_to_finish(
                run_number, timeout=spec.run_seconds * 1000 + _RUN_SLACK_MS
            )
        except SystemBadStateError:
            # A lost run is a system failure; say whether the unit is still up.
            self.health.assert_healthy(context=f"{name} run #{run_number} lost", testbed=name)
            raise
        return self.result(name, row, label, expected_seconds=spec.run_seconds,
                           expect_traffic=spec.expect_traffic, expect_loss=spec.expect_loss)

    def result(self, name: str, row, label: str = "main", expected_seconds: float = None,
               expect_traffic: bool = True, run_id: str = None,
               expect_loss: bool = False) -> RunResult:
        """A RunResult for a saved Test Reports `row`, with the run recorded
        on the summary sheet. For tests that drive the run themselves
        (stop mid-run, restart, ...) after building with create()/start()."""
        verdict, row_text = self.runs.verdict(row), row.inner_text()
        digest, samples = self._record(name, label, expected_seconds, expect_traffic, run_id,
                                       expect_loss)
        return RunResult(name, verdict, row_text, digest, self.metrics, samples)

    def run(self, name: str, spec: TestbedSpec, label: str = "main") -> RunResult:
        self.create(name, spec)
        self.start(name)
        return self.wait(name, spec, label=label)

    def run_or_refusal(self, name: str, spec: TestbedSpec,
                       label: str = "main") -> Tuple[Optional[RunResult], Optional[str]]:
        """run(), for a config the unit may refuse: (the run, None), or (None,
        why) when the editor rejects a value or activation fails its config
        validation. Any other failure raises, as in run()."""
        try:
            self.create(name, spec)
        except ValueError as exc:
            return None, str(exc)
        try:
            refusal = self.editor.try_start()
            if refusal and "config validation failed" not in refusal:
                raise AssertionError(f"Start rejected: {refusal}")
        except Exception as exc:
            self.health.diagnose_failed_start(name, exc)
        if refusal:
            return None, refusal
        return self.wait(name, spec, label=label), None

    # --- summary sheet --------------------------------------------------
    def record(self, name: str, label: str = "main", expected_seconds: float = None,
               expect_traffic: bool = True, run_id: str = None) -> Optional[dict]:
        """Read the saved run (latest, or `run_id`) through the API and add
        it, plus the standard checks, to the summary sheet; returns its
        digest. Without a metrics recorder this is a no-op (hardware-free
        use)."""
        return self._record(name, label, expected_seconds, expect_traffic, run_id)[0]

    def _record(self, name, label, expected_seconds, expect_traffic, run_id, expect_loss=False):
        """record(), returning (digest, the saved run's sample[])."""
        if self.metrics is None:
            return None, None
        from libraries.ntg_api import NtgApi
        from libraries.run_metrics import capture_ntg_run, standard_checks

        api = NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS)
        if self.metrics.record.get("unit") is None:
            system = api.system()
            self.metrics.set_unit({
                "model": system.get("model"), "version": system.get("version"),
                "target": settings.NTG_URL,
            })
        digest, saved, config = capture_ntg_run(api, name, run_id)
        self.metrics.add_run(label, ntg=digest, series={"ntg": saved.get("sample"), "ntg-config": config})
        (self.checks or standard_checks)(self.metrics, label, digest,
                                         expected_seconds=expected_seconds,
                                         expect_traffic=expect_traffic, expect_loss=expect_loss)
        return digest, saved.get("sample")

    # --- teardown -----------------------------------------------------
    def cleanup(self) -> None:
        """Remove every testbed this engine created (and only those)."""
        for name in reversed(self.created):
            self.dashboard.remove_testbed(name)
        self.created.clear()
