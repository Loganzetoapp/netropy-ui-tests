"""T23 — Session Strike through the WAN emulator: the two-port cases of
test_t23_ss_two_port.py on the NTG ports cabled through the emulator
(settings.WAN_NTG_PORTS), once over a clean path and once with a 10 ms
delay each way.

NTG side: CreateSessionStrikeTestbedPage. WAN side: WanPreflight (NTG
healthy, ports free, links up, the bench engine idle, else skip), then
WanEmulatorPage.applied(), which always puts the engine back to Emulation
off + Bypass and deletes the path.

Each run must be saved with verdict pass and have opened connections, and
the emulator must have carried frames both ways on the test's path (so the
sessions really crossed it). Session Strike reports no per-frame latency,
so the delay itself is recorded as the path's setting, not measured here.

Stateful: 10 runs of 50 s through the emulator's bench engine.
"""
import pytest
from playwright.sync_api import Page

from libraries import PortSpec, TestbedSpec, settings
from libraries.create_SS_testbed_page import CreateSessionStrikeTestbedPage
from libraries.wan_bench import _growth
from libraries.wan_emulator_page import WanEmulatorPage
from libraries.wan_path_spec import Impairment, WanPathSpec
from libraries.wan_preflight import WanPreflight
from tests.t23_session_strike.cases import (
    STREAM_OPTIONS,
    TEST_DURATION,
    TWO_PORT_NETWORKS,
    build,
    protocol_cases,
    testbed_name,
)
from wan_api import WanApi

SERVER_PORT, CLIENT_PORT = PORTS = settings.WAN_NTG_PORTS  # cabled through the emulator
ROLES = {SERVER_PORT: "Server", CLIENT_PORT: "Client"}
PATHS = {
    "clean": ("SSW", WanPathSpec("t23-ss-clean")),                 # no impairment
    "delay-10ms": ("SSD", WanPathSpec("t23-ss-delay-10ms", a_to_b=Impairment(delay_ms=10))),
}
# What pre-flight checks the ports against (Session Strike runs at link speed).
PREFLIGHT_SPEC = TestbedSpec(ports={p: PortSpec() for p in PORTS}, streams=[],
                             duration_s=TEST_DURATION)


def _networks(protocol):
    """cases.py's two-port addresses, on the WAN bench's ports."""
    server, client = TWO_PORT_NETWORKS[protocol].values()
    return {SERVER_PORT: server, CLIENT_PORT: client}


@pytest.mark.stateful
@pytest.mark.parametrize("path_id", list(PATHS))
@pytest.mark.parametrize("protocol", protocol_cases())
def test_t23_ss_two_port_through_wan(dashboard: Page, wan_page: Page, run_metrics,
                                     wan_engine_lease, protocol, path_id):
    prefix, path = PATHS[path_id]
    name = testbed_name(prefix, protocol)
    emulator = WanEmulatorPage(wan_page)
    wan_api = WanApi(settings.WAN_URL, settings.WAN_USER, settings.WAN_PASS)
    WanPreflight(emulator, wan_api, run_metrics, wan_engine_lease).run(name, PREFLIGHT_SPEC)
    run_metrics.set_impairment(path.describe(emulator.ENGINE_INDEX))

    ss = CreateSessionStrikeTestbedPage(dashboard, metrics=run_metrics)
    try:
        build(ss, name, ROLES, _networks(protocol), protocol, STREAM_OPTIONS[protocol])
        with emulator.applied(path):
            index = wan_api.path_index(emulator.ENGINE_INDEX, path.name)
            before = wan_api.flows(emulator.ENGINE_INDEX, [index])
            result = ss.start_test(assert_pass=False)
            after = wan_api.flows(emulator.ENGINE_INDEX, [index])
    finally:
        ss.cleanup_testbed(name, PORTS)

    carried = {direction: _growth(before.get((index, direction)), flow)
               for (_, direction), flow in after.items()}
    run_metrics.attach("main", wan={"engine": emulator.ENGINE_INDEX, "path": path.name,
                                    "path-index": index, "delta": carried})
    for direction in ("a-to-b", "b-to-a"):
        run_metrics.at_least(f"emulator frames carried {direction} on {path.name}", minimum=1,
                             measured=(carried.get(direction) or {}).get("frames"), unit="frames")
    result.assert_passed()
