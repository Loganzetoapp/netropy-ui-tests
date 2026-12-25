"""The NTG and the WAN emulator as one bench: NTG Port 3 -> emulator
Engine 2 -> NTG Port 4. Every run through it is a known-answer test: we set
what the network does, the NTG has to report it back, and two independent
witnesses must agree (the emulator counts what it did to each frame, the
NTG what it saw).

    base = wan_bench.baseline(TESTBED, SPEC)           # Engine 2 bypass
    run = wan_bench.impaired(TESTBED, SPEC, PATH)      # through PATH
    wan_bench.check_delay(run, base, PATH)             # or check_loss / check_bandwidth / ...
    wan_bench.assert_ok()

Other ways to run (one check_* method each, listed in libraries/README.md):
    wan_bench.impaired_with_change(TESTBED, SPEC, PATH, THEN, after_s=20)  # T19b: edit mid-run
    wan_bench.routed(TESTBED, SPEC, {0: UDP_PATH, 1: TCP_PATH})            # T21: a path per stream
    path = wan_bench.read_preset("Cellular", "LTE", "t20-lte")             # T20: preset -> spec

Each run records onto the summary sheet: the NTG's saved run (via
TrafficEngine), Engine 2's counters for the path the traffic took, and the
checks every bench run gets (UI latency card = saved run, emulator frames =
NTG frames). The checks themselves are pure functions in wan_checks.py. The
emulator is configured through its UI (WanEmulatorPage); WanApi only reads.

A path that loses frames by design (random loss, an outage, or a cap
below the offered rate), or that duplicates or reorders them, makes the
NTG's default, loss-based verdict meaningless, so those runs aren't
required to "pass"; check_verdict() tests the verdict with explicit
criteria instead.
"""
import time
from dataclasses import replace
from typing import Callable, Dict, List, Optional, Tuple

from libraries import settings, wan_checks
from libraries.rules_form import enabled_rule
from libraries.run_page import ACCEPTED_VERDICTS
from libraries.traffic_engine import TrafficEngine
from libraries.wan_checks import (  # noqa: F401  (tests import the tolerances and _growth from here)
    LOSS_TOLERANCE_PP,
    MIN_LATENCY_SLACK_MS,
    SWITCH_MARGIN_S,
    WanRun,
    _growth,
    _sum,
    burst_queue_ms,
    latency_tolerance_ms,
    loss_tolerance_pp,
)
from libraries.wan_emulator_page import WanEmulatorPage
from libraries.wan_path_spec import EndpointSpec, NotModelled, WanPathSpec
from libraries.wan_preflight import WanPreflight

# How long a path edit (Apply Changes) gets to show up in the stored config.
EDIT_SAVE_TIMEOUT_S = 20


class WanBench:
    # Baselines measured this session, keyed by testbed and spec: one
    # bypass run serves every impaired run of the same config.
    _baselines: Dict[str, WanRun] = {}

    def __init__(self, engine: TrafficEngine, emulator: WanEmulatorPage, api, metrics, test: str,
                 lease=None):
        self.engine, self.emulator, self.api, self.metrics, self.test = (
            engine, emulator, api, metrics, test
        )
        self.runs: List[WanRun] = []
        self.engine_index = emulator.ENGINE_INDEX
        self.lease = lease
        self._ready = False

    def _preflight(self, testbed: str, spec) -> None:
        """Pre-run checks and set-up (libraries/wan_preflight.py), once per test."""
        if not self._ready:
            WanPreflight(self.emulator, self.api, self.metrics, self.lease).run(testbed, spec)
            self._ready = True

    # --- runs -----------------------------------------------------------
    def baseline(self, testbed: str, spec) -> WanRun:
        """The spec run with Engine 2 in bypass, or this session's earlier
        measurement of it (recorded as reused)."""
        self._preflight(testbed, spec)
        key = f"{testbed}|{spec!r}"
        cached = self._baselines.get(key)
        if cached:
            self.metrics.add_run("baseline", ntg=cached.result.ntg,
                                 wan={"reused-from": cached.test, "delta": cached.wan_delta})
            self.runs.append(cached)
            return cached
        self.emulator.open_engine()
        self.emulator.require_idle()
        run = self._measured_run("baseline", testbed, spec, ["Bypass"])
        if run.result.verdict in ACCEPTED_VERDICTS:
            self._baselines[key] = run
        return run

    def impaired(self, testbed: str, spec, path: WanPathSpec) -> WanRun:
        """The spec run with all Port 3 <-> 4 traffic through `path`."""
        self._preflight(testbed, spec)
        self.metrics.set_impairment(path.describe(self.engine_index))
        lossy, spec = self._by_design(spec, [path])
        with self.emulator.applied(path):
            self._assert_saved_as_asked(path)
            return self._measured_run(path.name, testbed, spec, [path.name], loses_frames=lossy)

    def impaired_with_change(self, testbed: str, spec, path: WanPathSpec, change_to: WanPathSpec,
                             after_s: float) -> WanRun:
        """The spec run through `path`, which is edited to `change_to` (same
        name) `after_s` seconds after traffic starts, while it runs. The
        edit's start and end, in seconds after Start, go in run.marks."""
        assert change_to.name == path.name, "a mid-run change edits the same path"
        assert after_s + 2 * SWITCH_MARGIN_S < spec.run_seconds, (
            f"a change {after_s} s in leaves no steady state after it in a {spec.run_seconds} s run"
        )
        self._preflight(testbed, spec)
        self.metrics.set_impairment({**path.describe(self.engine_index),
                                     "then": change_to.describe(self.engine_index),
                                     "after-s": after_s})
        lossy, spec = self._by_design(spec, [path, change_to])

        def change() -> dict:
            started = time.monotonic()
            # Scheduling, not settling: the edit has to land mid-run.
            time.sleep(after_s)
            begin = time.monotonic() - started
            self.emulator.edit_path(change_to)
            self._wait_saved(change_to)
            return {"edit-start-s": round(begin, 1),
                    "edit-end-s": round(time.monotonic() - started, 1)}

        with self.emulator.applied(path):
            self._assert_saved_as_asked(path)
            return self._measured_run(path.name, testbed, spec, [path.name], loses_frames=lossy,
                                      during=change)

    def routed(self, testbed: str, spec, routes: Dict[int, WanPathSpec]) -> WanRun:
        """The spec run with each stream through its own path: `routes`
        maps a stream's index in spec.streams to a path. Endpoints match
        the stream's protocol (UDP/TCP) on both emulator ports, so routed
        streams need different protocols. Other traffic bypasses."""
        protocols = [spec.streams[i].protocol.lower() for i in routes]
        assert len(set(protocols)) == len(protocols) and set(protocols) <= {"udp", "tcp"}, (
            f"endpoints tell streams apart by protocol (udp/tcp, one each), got {protocols}"
        )
        self._preflight(testbed, spec)
        paths = list(routes.values())
        endpoints = [EndpointSpec(f"{path.name}-p{port}", port, spec.streams[i].protocol.lower(),
                                  path.name, spec.ports[port].ip)
                     for i, path in routes.items() for port in spec.port_numbers]
        self.metrics.set_impairment({
            "engine": self.engine_index,
            "routes": {f"stream {i} ({spec.streams[i].protocol})": path.describe(self.engine_index)
                       for i, path in routes.items()},
        })
        lossy, spec = self._by_design(spec, paths)
        label = "+".join(path.name for path in paths)
        with self.emulator.routed(paths, endpoints):
            for path in paths:
                self._assert_saved_as_asked(path)
            return self._measured_run(label, testbed, spec, ["Bypass"] + [p.name for p in paths],
                                      loses_frames=lossy)

    def read_preset(self, group: str, preset, name: str) -> WanPathSpec:
        """The spec a built-in preset amounts to. The preset is created as
        path `name` (never applied to traffic), read back through the API
        and deleted; the test then runs that spec like any other, so the
        bench types the preset's values into the form itself and checks
        the box stored them. Fails, naming each setting, if the preset uses
        something WanPathSpec can't describe yet."""
        self.emulator.open_engine()
        self.emulator.delete_path(name)
        try:
            self.emulator.create_path_from_preset(name, group, preset)
            saved = next(p for p in self.api.engine(self.engine_index).get("path", [])
                         if p["label"] == name)
        finally:
            self.emulator.open_engine()
            self.emulator.delete_path(name)
        try:
            spec = WanPathSpec.from_saved(saved, name)
        except NotModelled as exc:
            raise AssertionError(
                f"preset {group} / {preset} uses settings WanPathSpec can't describe yet: {exc}. "
                "Add them to Impairment (libraries/wan_path_spec.py) to test this preset."
            ) from None
        self.metrics.record["preset"] = {"group": group, "preset": str(preset),
                                         "spec": spec.describe(self.engine_index)}
        return spec

    def _by_design(self, spec, paths) -> Tuple[bool, object]:
        """(whether `paths` drop, duplicate or reorder frames on purpose for
        this spec, the spec marked to expect loss when they do)."""
        lossy = any(
            imp.loses_frames(spec.ports[sender].rate_mbps) or imp.alters_sequence
            for path in paths
            for sender in spec.ports for receiver in spec.ports if sender != receiver
            for imp in [path.impairment(sender, receiver)]
        )
        return lossy, (replace(spec, expect_loss=True) if lossy else spec)

    def _stored(self, name: str) -> Optional[dict]:
        return next((p for p in self.api.engine(self.engine_index).get("path", [])
                     if p["label"] == name), None)

    def _assert_saved_as_asked(self, path: WanPathSpec) -> None:
        """The emulator saves asynchronously and silently; confirm the path
        it stored is the one the form was given."""
        saved = self._stored(path.name)
        assert saved is not None, f"emulator has no path {path.name!r} after Create Path"
        wrong = path.mismatches(saved)
        assert not wrong, f"emulator saved path {path.name!r} differently: {wrong}"

    def _wait_saved(self, path: WanPathSpec) -> None:
        """Poll until the stored path matches `path` (after an edit)."""
        deadline = time.monotonic() + EDIT_SAVE_TIMEOUT_S
        while True:
            wrong = path.mismatches(self._stored(path.name) or {})
            if not wrong:
                return
            if time.monotonic() >= deadline:
                raise AssertionError(f"path {path.name!r} edit not saved after "
                                     f"{EDIT_SAVE_TIMEOUT_S}s: {wrong}")
            time.sleep(1)  # poll interval

    def _measured_run(self, label: str, testbed: str, spec, path_labels: List[str],
                      loses_frames: bool = False, during: Callable[[], dict] = None) -> WanRun:
        """One NTG run, with Engine 2's counters for `path_labels` diffed
        around it. `during`, if given, runs once traffic has started and
        returns marks to keep with the run."""
        api, engine = self.api, self.engine_index
        indices = {api.path_index(engine, name): name for name in path_labels}
        before = api.flows(engine, list(indices))
        start = api.stats_summary(engine, list(indices))["current"]
        buffers_before = api.engine(engine)["status"]["buffers"]["failures"]

        marks = {}
        if during is None:
            result = self.engine.run(testbed, spec, label=label)
        else:
            self.engine.create(testbed, spec)
            self.engine.start(testbed)
            marks = during()
            result = self.engine.wait(testbed, spec, label=label)

        after = api.flows(engine, list(indices))
        end = api.stats_summary(engine, list(indices))["current"]
        buffers_after = api.engine(engine)["status"]["buffers"]["failures"]
        per_path: Dict[str, Dict[str, dict]] = {}
        for (index, direction), flow in after.items():
            per_path.setdefault(indices[index], {})[direction] = _growth(before.get((index, direction)), flow)
        delta = {direction: _sum([flows[direction] for flows in per_path.values() if direction in flows])
                 for direction in ("a-to-b", "b-to-a")}
        wan = {"engine": engine, "path": "+".join(path_labels), "path-index": list(indices) if len(indices) > 1 else next(iter(indices)),
               "delta": delta, "buffer-failures": buffers_after - buffers_before, "seq": [start, end]}
        if len(path_labels) > 1:
            wan["per-path"] = per_path
        if marks:
            wan["marks"] = marks
        self.metrics.attach(label, wan=wan, series={"wan": self._series(list(indices), start, end)})
        run = WanRun(label, self.test, result, delta, loses_frames, per_path, marks)
        self.runs.append(run)
        self._check_ui_latency(run, testbed)
        wan_checks.check_frame_accounting(self.metrics, run)
        self.metrics.check(f"{label}: emulator buffer failures during the run", expected=0,
                           measured=buffers_after - buffers_before, unit="", enforced=False)
        return run

    def _series(self, indices: List[int], start: int, end: int):
        """Per-second emulator records. Best-effort: charts are nice to
        have and must never fail a test."""
        try:
            return self.api.stats_records(self.engine_index, indices, start=start, end=end).get("data")
        except Exception as exc:
            return {"error": str(exc)}

    # --- checks every run gets -----------------------------------------
    def _check_ui_latency(self, run: WanRun, testbed: str) -> None:
        """The Statistics page shows each port's saved average latency, to
        the last digit it displays (5.0.35: in the Port Statistics table;
        the run-wide Avg Latency card is gone)."""
        self.engine.dashboard.open()
        self.engine.dashboard.open_stats(testbed)
        for port in run.result.ntg["port"]:
            shown, resolution = self.engine.runs.last_run_port_avg_latency_us(port["port-id"])
            self.metrics.check(
                f"{run.label}: Port {port['port-id']} avg latency on the Statistics page = saved run",
                expected=port["avg-latency"], measured=shown, tolerance=resolution, unit="µs",
            )

    # --- impairment checks (what each one holds a run to: wan_checks.py) ---
    def check_delay(self, run: WanRun, baseline: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_delay(self.metrics, run, baseline, path)

    def check_loss(self, run: WanRun, baseline: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_loss(self.metrics, run, baseline, path)

    def check_bandwidth(self, run: WanRun, baseline: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_bandwidth(self.metrics, run, baseline, path)

    def check_jitter(self, run: WanRun, baseline: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_jitter(self.metrics, run, baseline, path)

    def check_sequence(self, run: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_sequence(self.metrics, run, path)

    def check_outage(self, run: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_outage(self.metrics, run, path)

    def check_change(self, run: WanRun, baseline: WanRun, before: WanPathSpec,
                     after: WanPathSpec) -> None:
        wan_checks.check_change(self.metrics, run, baseline, before, after)

    def check_drain(self, run: WanRun, baseline: WanRun, path: WanPathSpec) -> None:
        wan_checks.check_drain(self.metrics, run, baseline, path)

    def check_preset(self, run: WanRun, baseline: WanRun, path: WanPathSpec,
                     frame_bytes: int = 1500) -> None:
        wan_checks.check_preset(self.metrics, run, baseline, path, frame_bytes)

    def check_per_stream(self, run: WanRun, baseline: WanRun, routes: Dict[int, WanPathSpec]) -> None:
        wan_checks.check_per_stream(self.metrics, run, baseline, routes)


    def check_verdict(self, run: WanRun, testbed: str, max_loss_pct: float) -> None:
        """The NTG's own pass/fail rule on a saved run: judge it by frame
        loss alone (the run's "Rules of run N" dialog), then the verdict must
        follow the run's measured loss, on screen and in the Controller,
        which must also have stored the rule as set (whole test, %)."""
        from libraries.ntg_api import NtgApi

        measured = run.result.ntg["summary"]["loss-pct"]
        assert abs(measured - max_loss_pct) > LOSS_TOLERANCE_PP, (
            f"max loss {max_loss_pct} % is too close to the measured {measured} % "
            "for the expected verdict to be certain; pick a threshold further away"
        )
        expected = "fail" if measured > max_loss_pct else "pass"
        number, run_id = run.result.ntg["number"], run.result.ntg["run-id"]
        self.engine.dashboard.open()
        self.engine.dashboard.open_stats(testbed)
        self.engine.runs.set_pass_criteria(number, max_loss_pct=max_loss_pct)
        shown = self.engine.runs.verdict_once(self.engine.runs.run_row(number), expected)

        saved = NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS).run(testbed, run_id)
        rule = enabled_rule(saved.get("criteria"), "frame-loss", scope="test", unit="percent")
        name = f"{run.label}: max loss {max_loss_pct:g} % on a {measured:.3f} % run"
        self.metrics.check(f"{name}, Controller stores the rule", expected=max_loss_pct,
                           measured=rule and rule.get("value"), unit="%")
        self.metrics.check(f"{name}, verdict on screen", expected=expected, measured=shown)
        self.metrics.check(f"{name}, verdict in the Controller", expected=expected,
                           measured=saved.get("verdict"))

    def assert_ok(self) -> None:
        """Every run passed (NTG verdict + traffic flowed) and every
        enforced check on the summary sheet holds. Runs through a path
        that loses frames by design are exempt from the verdict: the NTG's
        default criterion is loss-based (see check_verdict)."""
        # Not RunResult.assert_passed(): a reused baseline's result carries
        # the summary sheet of the test that measured it, not this one.
        verdicts = {run.label: run.result.verdict for run in self.runs}
        judged = {run.result.verdict for run in self.runs if not run.loses_frames}
        failed = self.metrics.failed_checks()
        assert judged <= set(ACCEPTED_VERDICTS) and not failed, (
            f"NTG verdicts {verdicts}; failed checks "
            + "; ".join(f"{c['name']}: expected {c['expected']}, measured {c['measured']}"
                        for c in failed)
        )


