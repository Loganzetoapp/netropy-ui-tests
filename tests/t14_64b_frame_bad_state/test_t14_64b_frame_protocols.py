"""T14 — 64-byte frames across protocols: does any of them put the unit
in a bad state?

Source: Joe's email of 2026-09-30 about the 5.0 build of the time: "When you
create TCP and HTTP streams that have 64-byte frames it puts the system in a
bad state (UDP streams are ok at 64 bytes). Let's add a TC(s) that test a
variety of streams with different protocols using 64-byte frames."

On 5.0.7b a frame too small for its stream was accepted and the run was then
lost without a word. 5.0.35 checks the size: the editor refuses it (HTTP,
IPv6) or activation does, saying why (TCP, DNS). So for each protocol, on the
NTG_TRAFFIC_PORTS pair at 500 Mbps:
  1. the unit is healthy before starting;
  2. 64 bytes either runs and is saved (RUNS_AT_64), or is refused with a
     message about the frame size. A lost run is never right;
  3. the unit is still healthy afterwards.

"Healthy" is UnitHealth.assert_healthy (libraries/unit_health.py): the top bar
and the Controller's health check. An unhealthy unit or a lost run raises
SystemBadStateError, which the reports show as a SYSTEM failure, distinct from
an ordinary FAIL.

Order matters: UDP first as the control the email says is fine, then
other protocols, and the two the email names (TCP, HTTP) last, so a bad
state they cause can't make earlier cases look broken. Once the unit is
found unhealthy, every later case is skipped with that reason instead of
failing for it. The canary (a plain UDP run) always runs and tells
you whether the unit recovered on its own. It's the last case of the same
parametrized test (a separate test or file gets reordered ahead of the
sweep by pytest's parametrize grouping).

Recovering the unit after a bad state may need a manual reboot; nothing
here tries to recover it.

Stateful: generates real traffic, and may leave the unit unusable.
Never run without the user explicitly asking (CLAUDE.md).
"""
import re

import pytest
from playwright.sync_api import Page

from libraries import (
    DashboardPage,
    PortSpec,
    StreamSpec,
    SystemBadStateError,
    TestbedSpec,
    UnitHealth,
    settings,
)

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

RATE_MBPS = 500
FRAME_BYTES = 64
# Protocols whose headers and the NTG's latency signature fit in 64 bytes.
RUNS_AT_64 = ("UDP", "ICMP", "ARP")

# (Add Stream picker label, testbed name, frame bytes). Safe-by-report
# first; the two protocols the email names last; then the canary — plain
# UDP at 1500 B — which always runs, to show whether the unit recovered.
CANARY = ("UDP", "T14-Canary", 1500)
CASES = [
    ("UDP", "T14-64B-UDP", FRAME_BYTES),
    ("ICMP", "T14-64B-ICMP", FRAME_BYTES),
    ("ARP", "T14-64B-ARP", FRAME_BYTES),
    ("DNS", "T14-64B-DNS", FRAME_BYTES),
    ("UDP (IPv6)", "T14-64B-UDP6", FRAME_BYTES),
    ("TCP (IPv6)", "T14-64B-TCP6", FRAME_BYTES),
    ("TCP", "T14-64B-TCP", FRAME_BYTES),
    ("HTTP", "T14-64B-HTTP", FRAME_BYTES),
    CANARY,
]
CASE_IDS = [
    "canary-UDP-1500B" if c is CANARY else c[0].replace(" (", "-").rstrip(")") for c in CASES
]

# First system failure seen in this module: {"test": nodeid, "reason": str}.
_unit_broken: dict = {}


def _record_if_system_failure(request, exc: BaseException) -> None:
    """Remember the first time the UNIT was found unhealthy, so later cases
    skip instead of failing for it. A lost run on a still-healthy unit is
    reported as a system failure but does not stop the sweep."""
    if (
        isinstance(exc, SystemBadStateError)
        and str(exc).startswith("Unit unhealthy")
        and not _unit_broken
    ):
        _unit_broken.update(test=request.node.name, reason=str(exc))


def _teardown(page: Page, name: str) -> None:
    """Remove the testbed. If the unit is already known to be broken, a
    failed cleanup is expected and only reported, not raised — it would
    otherwise bury the real (system) failure under a teardown error."""
    try:
        DashboardPage(page).remove_testbed(name)
    except Exception as exc:
        if _unit_broken:
            print(f"[T14] cleanup of {name} failed on an unhealthy unit: {exc}")
        else:
            raise


def _spec(protocol: str, frame: int) -> TestbedSpec:
    ips = ("2001:db8:14::1", "2001:db8:14::2") if protocol.endswith("(IPv6)") else (None, None)
    return TestbedSpec(
        ports={port: PortSpec(rate=RATE_MBPS, unit="Mbps", ip=ip) for port, ip in zip((A, B), ips)},
        streams=[StreamSpec(protocol)], frame_size=frame, ramp=(2, 15, 2))


def _run_case(page: Page, engine, request, protocol: str, name: str, frame: int) -> None:
    health = UnitHealth(page)
    try:
        health.assert_healthy(context=f"before {protocol} {frame}B")
        # A failed start or a lost run comes back as a SystemBadStateError
        # when the unit is unhealthy (libraries/unit_health.py).
        result, refusal = engine.run_or_refusal(name, _spec(protocol, frame))
        print(f"[T14] {protocol} {frame}B: {'refused: ' + refusal if refusal else result.row_text!r}")
        health.assert_healthy(context=f"after {protocol} {frame}B", testbed=name)
        if frame > FRAME_BYTES or protocol in RUNS_AT_64:
            assert refusal is None, f"{protocol} at {frame} B was refused: {refusal}"
            result.assert_passed()
        else:
            assert refusal, f"{protocol} at {frame} B ran, though it doesn't fit: {result.row_text!r}"
            assert re.search(r"frame[ _]size", refusal, re.I), f"the refusal doesn't say why: {refusal}"
    except BaseException as exc:
        _record_if_system_failure(request, exc)
        raise


@pytest.fixture
def case_testbed(dashboard: Page, request):
    case = request.node.callspec.params["case"]
    name = case[1]
    if _unit_broken and case is not CANARY:
        pytest.skip(
            f"Unit already unhealthy after {_unit_broken['test']}: {_unit_broken['reason']}"
        )
    _teardown(dashboard, name)
    yield name
    _teardown(dashboard, name)


@pytest.mark.stateful
@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_t14_64b_frames_leave_unit_healthy(dashboard: Page, case_testbed, traffic_engine, case, request):
    protocol, name, frame = case
    _run_case(dashboard, traffic_engine, request, protocol, name, frame)
