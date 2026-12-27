# `libraries/`: the shared test library

Every selector for the NTG and the WAN emulator lives here. When the UI
changes, fix it here once, run `pytest tests/t0_library` to confirm, and
every test picks it up.

## Three ways to build a testbed

All three run on one engine (`TrafficEngine` in `traffic_engine.py`, over the same page
objects), so a run is checked and recorded on the summary sheet the same way whichever you
pick. Cleanup is not the same: the `traffic_engine` and `wan_bench` fixtures delete the
testbeds a test created at teardown, but with `CreateTestbedPage` the test must call
`cleanup_testbed()` in a `finally` (as below), or a failed run leaves an active testbed
holding ports on the shared box.

| Entry point | Use it when | Example |
|---|---|---|
| `CreateTestbedPage` (`create_TE_testbed_page.py`) | The default for a new traffic test: build the testbed step by step, then run it. | `tests/t10_t12_lifecycle/test_t10_facade_examples.py` |
| The `traffic_engine` fixture with a `TestbedSpec` | The test acts while the run is live (stop, edit, clone, reserve). Existing tests also use it for plain runs; new plain runs use `CreateTestbedPage`. | `tests/t10_t12_lifecycle/test_t10_stop_mid_run.py` |
| The `wan_bench` fixture | The traffic goes through the WAN emulator and the test checks what the emulator did (delay, loss, bandwidth). | `tests/t15_wan_emulator/test_t15_delay_only.py` |

Session Strike testbeds have their own facade (`CreateSessionStrikeTestbedPage`, below).

## Add a traffic test (the usual case)

Use `CreateTestbedPage` (decided 2026-10-23):

```python
import pytest
from playwright.sync_api import Page
from libraries import CreateTestbedPage

@pytest.mark.stateful
def test_t10_my_scenario(dashboard: Page, run_metrics):
    tb = CreateTestbedPage(dashboard, metrics=run_metrics)
    name, ports = "TE-MyCase", (1, 2)                         # name <= 15 chars
    try:
        tb.create_testbed(name, ports)
        tb.ensure_ports_reserved(ports)                       # free or ours, never stolen
        tb.edit_testbed(name)
        tb.port_config(ports)                                 # turns the ports on
        tb.port_line_rate_config(ports, {1: "1", 2: "1"})     # Gbps unless unit=
        tb.network_config(ports, {
            1: {"ip": "30.20.20.2", "mask": "30"},
            2: {"ip": "40.0.0.12", "mask": "29", "hosts": 4},  # 4 hosts from .12 (default 1)
        })
        tb.stream_config((
            {"protocol": "UDP", "name": "udp-both", "frame_size": 1500},           # both ways (default)
            {"protocol": "TCP", "name": "tcp-1to2", "frame_size": 512, "direction": "1->2"},
        ))
        tb.load_profile_config(10)
        tb.start_test(10)              # retries a rejected start (attempts=5), then waits for the run
    finally:
        tb.cleanup_testbed(name, ports)
```

**Direction is per stream (since 5.0.14).** Ports no longer have a direction or a peer. A stream's
`"direction"` is `"bidirectional"` (the default: both ends send to each other) or
`"<from>-><to>"`, e.g. `"1->2"`: only Port 1 sends, to Port 2. A stream runs between the
first two ports' hosts, so each port's destination is the other port; `"destination_ip"` in
`network_config` is accepted from older scripts when it is the other port's IP and raises
otherwise (a stream can only address a host in the testbed). `port_config(ports, {...})` with
every port `"bidirectional"` still works; a per-port `"tx only"` / `"rx only"` raises and says
to use the stream's `"direction"`. With `TestbedSpec`, the same field is
`StreamSpec("UDP", direction="1->2")`. With more than two ports, or to choose the route as a
stream is added, `TestbedEditorPage.add_stream(protocol, source=3, destination=1, both_ways=False)`
picks the ports in the Add streams dialog.

Other editor facts since 5.0.14: prefixes go from /16 to /32; bandwidth units are Gbps / Mbps /
bps (Kbps is converted); a testbed or profile name is 16 characters at most in the field (15
for a testbed that will be activated: longer saves but 502s on activate); `set_duration()` is
"Fixed time" and `set_ramp()` is "Ramp" (Hold is set last, ramp seconds come out of Hold).

**IPv6.** Give every port an IPv6 `ip` (`PortSpec(ip="2001:db8:1::1", cidr=64)`). The stream
picker's "UDP (IPv6)" alone isn't enough: between IPv4 hosts the unit stores and sends IPv4, so
a `TestbedSpec` with an IPv6 stream and an IPv4 port raises.

`start_test()` fails unless the saved run's verdict is pass **and** frames were sent and
received, and it records the run on the **summary sheet**. More examples:
`tests/t10_t12_lifecycle/test_t10_facade_examples.py`. If `CreateTestbedPage` lacks an action,
add it there, built on the modules below.

### Underneath: `traffic_engine` and `TestbedSpec`

`CreateTestbedPage` drives these. Existing tests use them directly, and scenarios that act
mid-run still need them:

```python
import pytest
from libraries import PortSpec, StreamSpec, TestbedSpec

SPEC = TestbedSpec(
    ports={3: PortSpec(rate=1, ip="10.0.30.1", cidr=29),       # rate in Gbps unless unit=
           4: PortSpec(rate=1, ip="10.0.30.2", cidr=29)},      # dst_ip defaults to the peer's ip
    streams=[StreamSpec("UDP", frame_size=1500)],             # direction="1->2" for one way
    duration_s=30,                                            # or ramp=(up, hold, down)
)

@pytest.mark.stateful
def test_t10_my_scenario(traffic_engine):
    traffic_engine.run("T10-MyCase", SPEC).assert_passed()   # name <= 15 chars
```

`traffic_engine.run()` checks that nobody else holds the ports (if someone does, the test is
skipped, never stolen). It then creates and configures the testbed, starts it (a failed start
is diagnosed as a unit crash or an ordinary failure), waits for the saved run, and reads the run
through the API onto the **summary sheet**. `assert_passed()` requires that the NTG didn't fail
the run ("pass", or "no rules" when nothing judges it) **and** that frames were sent and
received. Teardown deletes every testbed the test created, and only those.

For a config the unit may refuse, `traffic_engine.run_or_refusal(name, spec)` returns the run or
the reason it was refused (`tests/t14_64b_frame_bad_state/`).

When a scenario needs to act mid-run (stop, edit, clone, ...), use the pieces directly:
`traffic_engine.create(name, spec)`, `.start(name)`, `traffic_engine.dashboard.*`, then
`traffic_engine.result(name, row)` to record the run. After a run that ended while you were on
the dashboard, call `dashboard.wait_for_saved_runs(name, n)` before `open_stats(name)`: the
Statistics page doesn't pick up a run saved after it opened (5.0.35). See
`tests/t10_t12_lifecycle/`.

## Add a Session Strike test

Session Strike is the stateful L7 module: a **Client** port opens connections to a **Server**
port. Since NTG 5.0.34 a testbed holds **several streams** (HTTP, HTTPS, FTP, SMTP, QUIC), each
its own card. `CreateSessionStrikeTestbedPage` mirrors `CreateTestbedPage`, with the method names
of the 3.5.15 Session Strike scripts:

```python
import pytest
from playwright.sync_api import Page
from libraries import CreateSessionStrikeTestbedPage, settings

@pytest.mark.stateful
def test_t23_my_case(dashboard: Page, run_metrics):
    ss = CreateSessionStrikeTestbedPage(dashboard, metrics=run_metrics)
    server, client = ports = settings.SS_PORTS                # from .env, not literals
    name = "SS-MyCase"                                        # <= 15 chars
    try:
        ss.create_testbed(name, ports)
        ss.ensure_ports_reserved(ports)                       # free or ours, never stolen
        ss.edit_testbed(name)
        ss.configure_ports({server: "Server", client: "Client"})     # one or two ports
        ss.port_network({server: {"ip": "10.10.10.10", "mask": "24"},   # /1 to /30
                         client: {"ip": "10.10.10.11", "mask": "24", "vhosts": 4}})
        ss.stream_config("HTTP", {"connections": 10, "file_size": 1500, "method": "GET"})
        ss.stream_config("QUIC", {"connections": 5})          # each call adds a stream
        ss.evaluation_rule(1, on=True, metric="Connection errors", side="client",
                           op="at most", value=1)             # optional pass/fail rule
        ss.load_profile(50)
        ss.start_test()                # waits for the saved run; pass + connections opened
    finally:
        ss.cleanup_testbed(name, ports)
```

* **One port alone** is a Client that connects to the stream option `"target_ip"` (an external
  server), or a Server that only listens. Two ports are always one Client and one Server.
* **Port options**: `ip`, `mask` (/1 to /30 since 5.0.34), `gateway_ip`, `vhosts` (virtual
  hosts, 1–255; a stream setting before 5.0.34).
* **Stream options** (`SessionStrikeEditorPage.STREAM_OPTIONS`): `connections` (`concurrent`
  still accepted), `max_requests` (the field is "Max transfers" on FTP, "Max messages" on SMTP),
  `file_size` + `size_unit`, `port`, `think_ms`, `ramp_ms` (not QUIC), `delay_ms`, `randomize`
  everywhere; `method` and `path` on HTTP / HTTPS / FTP; `requests_per_connection` and
  `http_version` on HTTP / HTTPS; `certificate`, `key` on HTTPS; `user`, `password` on FTP;
  `ehlo`, `mail_from`, `rcpt_to`, `hostname` on SMTP; `target_ip` with a lone Client port.
  A `file_size` without `size_unit` is in bytes (the editor's own default unit is now GB, and
  the library always sets the unit first, because changing it converts the number shown).
  `keep_alive`, `tls` and a stream's `vhosts` were removed in 5.0.34 and raise with the reason;
  so does any option the stream has no field for.
* **Several streams**: the editor addresses them by index in the order added (0 = first; left
  out = the newest): `field("connections", 1)`, `stream_protocol(0)`, `remove_stream(2)`,
  `route(0)`.
* **Pass/fail rules** (step 3's Test Evaluation, 5.0.34): `evaluation_rule(number, on=,
  metric=, side=, op=, value=)` with metric "Connection errors" (%) or "Average connections/s",
  side "client" / "server", op "at most" / "at least". New testbeds have rule 1 off.
* **The summary sheet** holds a Session Strike run to `run_metrics.session_strike_checks`:
  connections were opened (enforced); failed connections, connection error % and run length are
  recorded until a threshold is agreed. Pass `expect_traffic=False` to `start_test()` for a
  Client whose server may not answer.
* Through the WAN emulator: wrap `start_test()` in `WanEmulatorPage.applied(path)` after
  `WanPreflight`, as `tests/t23_session_strike/test_t23_ss_wan.py` does.

The cases live in `tests/t23_session_strike/cases.py`; `pytest tests/t0_library -k ss` checks
every Session Strike library method against the real editor, hardware-free.

## Add a WAN emulator test

```python
from libraries.wan_path_spec import Impairment, WanPathSpec

PATH = WanPathSpec("t15-delay", a_to_b=Impairment(delay_ms=50))   # b_to_a defaults to the same

@pytest.mark.stateful
def test_t15_my_case(wan_bench):
    baseline = wan_bench.baseline(TESTBED, SPEC)     # Engine 2 bypass; reused within a session
    run = wan_bench.impaired(TESTBED, SPEC, PATH)    # path applied, run, engine restored
    wan_bench.check_delay(run, baseline, PATH)
    wan_bench.assert_ok()
```

`Impairment` fields, per direction:

| Field(s) | Emulator setting |
|---|---|
| `delay_ms` | constant delay |
| `delay_ms` + `jitter_ms` | normal delay: mean, σ (mean ≥ 3σ) |
| `delay_ms` + `delay_max_ms` | uniform delay between the two |
| `allow_reordering` | variable delay may reorder frames (off: delays are skewed to keep order) |
| `loss_pct` | random loss |
| `bandwidth_mbps` | a cap on the direction's access link, where its queue sits |
| `duplicate_pct` | duplication |
| `reorder_pct`, `reorder_offset` | reordering: % of frames, held back by N frames |
| `outage_s`, `outage_every_s` | periodic outage |

Ways to run, besides `baseline` / `impaired`:

| Call | What it does |
|---|---|
| `impaired_with_change(testbed, spec, path, change_to, after_s)` | edits the path (Apply Changes) `after_s` into the run; the edit's timing goes in `run.marks` |
| `routed(testbed, spec, {stream index: path})` | endpoints send each stream (UDP / TCP, matched by protocol, a full port range and the NTG port's IP) through its own path; everything else bypasses |
| `read_preset(group, item, name)` | a built-in preset ("Cellular", "4G LTE") read back as a `WanPathSpec`; fails, naming the setting, if it uses something `Impairment` can't describe |

Each kind of impairment has a check:

| Check | What must hold |
|---|---|
| `check_delay(run, baseline, path)` | latency rises by the delay; no frame arrives early; nothing dropped |
| `check_loss(run, baseline, path)` | NTG loss % = the setting; NTG lost frames = emulator WAN drops; no added latency |
| `check_bandwidth(run, baseline, path)` | cap below the offer: received rate = cap, NTG lost frames = emulator queue drops. Cap above it: nothing lost, full rate, no added latency |
| `check_verdict(run, testbed, max_loss_pct)` | sets the saved run's Max loss criterion in the UI; the verdict follows the measured loss on screen and in the Controller |
| `check_jitter(run, baseline, path)` | latency rises by the mean, none above mean + 6σ or below bypass, jitter rises (its size vs 2σ/√π recorded) |
| `check_sequence(run, path)` | duplicates/reorders: NTG loss never negative, received ≤ sent + duplicates; how the NTG counts them recorded |
| `check_outage(run, path)` | run saved; the per-second receive rate goes dark; NTG lost frames = emulator drops |
| `check_change(run, baseline, before, after)` | per-second latency at the old delay before the edit and the new one after; run saved |
| `check_drain(run, baseline, path)` | run saved; latency rises by the delay; `tail-not-settled` set exactly when frames were in flight |
| `check_preset(run, baseline, path)` | below the preset's caps: its mean delay and loss, frame for frame with the emulator, full rate |
| `check_per_stream(run, baseline, routes)` | each stream's latency and loss show only its own path; the emulator carried it on that path |

Before a test's first run, `wan_preflight.py` checks and sets up the bench: NTG healthy, the bench's
NTG ports (`WAN_NTG_PORTS`) free (or ours), their links up (it waits out a flap) at a speed that
covers the spec, the bench engine (`WAN_ENGINE`) idle (our own leftovers are cleaned up), and no
leftover endpoints or paths of ours. Someone else's engine setup is
never overwritten while traffic flows through it; when it's idle, tests skip unless `.env` has
`WAN_BORROW_IDLE_ENGINE=true`, in which case it's borrowed and put back at session end. Results go on
the summary sheet as `preflight`.

Every bench run also checks that the UI's Avg Latency card matches the saved run and that both
boxes count the same frames: emulator delivered = NTG received, delivered + dropped − duplicated = NTG sent. A path that loses,
duplicates or reorders frames by design isn't required to have a "pass" verdict (the NTG's default is loss-based); `check_verdict` tests the
verdict itself. A new kind of impairment goes into `Impairment.fields()`, with a `check_*`
function in `wan_checks.py` and a one-line method on `WanBench` that calls it.

## What's where

| Module | What it covers |
|---|---|
| `login_page.py` | sign-in (credentials from `.env`) |
| `dashboard_page.py` | Ports, port ownership (Controller API; a port is ours only if our own testbed holds it, or this test reserved it by hand, since the login is shared), reserving by hand (`reserve_port`, and `release_hand_reserved` for teardown), testbeds (table rows since 5.0.16): create for a module, edit, start/stop, clone, export, import, reports, remove; Network Profiles: export, import, remove; sign out |
| `testbed_editor_page.py` | `EditorBar` (the steps and the bottom bar, Save / Start, every module's editor shares) and `TestbedEditorPage`, the Traffic Engine editor's steps 1–4 |
| `session_strike_editor_page.py` | `SessionStrikeEditorPage`: ports and roles, addresses, the stream and its options, run length |
| `run_page.py` | Statistics: wait for the saved run, verdict, pass criteria (the ⚙ popover), exports, delete run |
| `unit_health.py` | crash detection: UI top bar + Controller health and datapath state |
| `traffic_engine.py` | `TestbedSpec` → checked, recorded run; the five editor steps (`enable_ports`, `set_line_rates`, `set_addresses`, `add_streams`, `set_run_length`) that `CreateTestbedPage` uses too |
| `testbed_spec.py` | the config block: `TestbedSpec` / `PortSpec` / `StreamSpec` |
| `wan_emulator_page.py` | WAN emulator UI: engine state (Emulation, Default Actions), create / edit / delete a path, create one from a preset, endpoints, and `applied(spec)` / `path_created(spec)` / `routed(paths, endpoints)` context managers that always restore the engine (see `docs/wan-emulator-reference.md`) |
| `wan_path_spec.py` | `WanPathSpec` / `Impairment`: a path's config block, per direction; checks the box's stored path against it and reads a stored path (a preset) back into a spec. `EndpointSpec` for per-stream routing |
| `wan_bench.py` | `WanBench` (the `wan_bench` fixture): NTG Port 3 → Engine 2 → Port 4. Baseline vs impaired runs (also: edited mid-run, routed per stream, from a preset), both boxes' counters on the summary sheet, a `check_*` call per impairment |
| `wan_checks.py` | What a WAN run is held to: `WanRun`, the tolerances, and one pure function per check. Opens no page; `libraries/tests/test_wan_checks_golden.py` replays recorded runs through it |
| `wan_preflight.py` | pre-run checks and set-up for the bench; `EngineLease` borrows an idle Engine 2 (opt-in) and puts it back |
| `testbed_facade.py` | `TestbedFacade`: what the two script-style APIs share (create, port checks, clean-up, `start_test`) |
| `create_TE_testbed_page.py` | `CreateTestbedPage`, the API for new Traffic Engine tests, built on the above |
| `create_SS_testbed_page.py` | `CreateSessionStrikeTestbedPage`, the same for Session Strike |
| `stop_request.py` | Stop pressed on the web dashboard: checked between tests and in the library's long waits |
| `ntg_api.py`, `wan_api.py` | read-only Controller / emulator API clients (never live `/stats` on a stopped test). The root `ntg_api.py` / `wan_api.py` are shims for older imports |
| `run_metrics.py` | the `run_metrics` fixture's `RunMetrics`: the summary sheet, written to `results/metrics/`; the summary-sheet checks |
| `paths.py` | every `results/` path (imports only `pathlib`, so `scripts/` and `webapp/` can use it) |
| `port_ownership.py` | `held_by_others`: which wanted ports someone else holds, by the Controller's `test-name` (never `mine`); `reserved_by_hand`: whether a port is held by its own Reserve button. `DashboardPage` calls both |
| `lab_lock.py` | `LabLock`: one pytest run at a time per checkout (`results/.lab.lock`, taken in `scripts/pytest_hooks.py`); a second run exits 3 naming the holder |
| `settings.py`, `errors.py` | `.env` targets and which ports the tests use (`WAN_ENGINE`, `WAN_NTG_PORTS`, `NTG_DRAFT_PORTS`, `NTG_TRAFFIC_PORTS`, `NTG_SECOND_TRAFFIC_PORTS`, `NTG_SS_PORTS`); `SystemBadStateError`, `PortsBusyError` / `PortsMissingError` (both skip the test) |

## Rules
- Selectors only here. Role-based and scoped to a row, tile or modal. No `nth()` on lists of
  testbeds, no CSS chains. Where the UI gives nothing better, use one documented fallback with
  a comment saying why (e.g. the unlabelled Quantity field).
- No `wait_for_timeout` except as a poll interval; every action ends with an `expect()`.
- Set, don't toggle: read a checkbox's state before clicking it.
- Never release, stop or delete anything this test didn't create.

## Before you push: `make check`
`make check` takes a few seconds and needs no lab box and no browser. It runs four things:
- `ruff check .` (settings in `pyproject.toml`);
- the unit suites in `scripts/tests`, `webapp/tests` and `libraries/tests`, with any connection
  off this machine blocked (`scripts/no_network.py`), so a unit test can't sign in to a box;
- the collect guard (`scripts/collect_guard.py`): every test ID in `scripts/reference/nodeids.txt`
  still collects, and no test file fails to import. A test you add or rename changes the IDs:
  update `nodeids.txt` in the same commit (the guard prints the lines);
- the selector ratchet (`scripts/selector_ratchet.py`): no test file holds more selectors than its
  line in `scripts/reference/selector-counts.txt`. Put a new selector in `libraries/`. When you
  move one out of a test, lower that test's number in the same commit. For the one exception
  CLAUDE.md allows, a one-off assertion specific to that test, raise the number and say why in the PR.

It doesn't run any UI test; for those, `pytest -m hardware_free`.
