"""T22 — an NTG testbed of our own through the WAN emulator: one UDP stream
each way, 1500-byte frames, 500 Mbps on the NTG ports cabled through the emulator (settings.WAN_NTG_PORTS),
with a 50 ms delay path applied. The NTG must measure the delay.

NTG side: LoginPage + CreateTestbedPage. WAN side: WanPreflight (NTG healthy,
ports free, links up, the bench engine idle, else skip), then WanEmulatorPage.applied(),
which always puts the engine back to Emulation off + Bypass and deletes the path.

500 Mbps: the emulator's own port 4 negotiated 1 Gbps (netropy-ui-findings.md).

Stateful: one run through the emulator's bench engine (settings.WAN_ENGINE).
"""
import pytest
from playwright.sync_api import Page

from libraries import CreateTestbedPage, LoginPage, PortSpec, TestbedSpec
from libraries import settings
from libraries.wan_emulator_page import WanEmulatorPage
from libraries.wan_path_spec import Impairment, WanPathSpec
from libraries.wan_preflight import WanPreflight
from wan_api import WanApi

TESTBED_NAME = "T22-UDP-Delay"  # <= 15 chars
PORT_A, PORT_B = PORTS = settings.WAN_NTG_PORTS  # cabled through the emulator
PORT_LINE_RATES = {PORT_A: "500", PORT_B: "500"}  # Mbps
PORT_NETWORKS = {
    PORT_A: {"ip": "10.0.0.1", "mask": "25", "destination_ip": "10.0.0.2"},
    PORT_B: {"ip": "10.0.0.2", "mask": "25", "destination_ip": "10.0.0.1"},
}
STREAMS = ({"protocol": "UDP", "name": "udp-stream", "frame_size": 1500,
            "direction": "bidirectional"},)  # or e.g. "1->2": only Port 1 sends
TEST_DURATION = 20  # seconds

DELAY_MS = 50
PATH = WanPathSpec("t22-udp-delay", a_to_b=Impairment(delay_ms=DELAY_MS))  # same both ways
# docs/wan-integration-plan.md §7.3: latency ±5 % or ±0.5 ms, whichever is larger.
LATENCY_TOLERANCE_MS = max(DELAY_MS * 0.05, 0.5)

# What pre-flight checks the ports against.
PREFLIGHT_SPEC = TestbedSpec(ports={p: PortSpec(rate=500, unit="Mbps") for p in PORTS}, streams=[],
                             duration_s=TEST_DURATION)


@pytest.mark.stateful
def test_t22_udp_500mbps_1500b_delay_50ms(page: Page, wan_page: Page, run_metrics,
                                          wan_engine_lease):
    LoginPage(page).login()
    emulator = WanEmulatorPage(wan_page)
    wan_api = WanApi(settings.WAN_URL, settings.WAN_USER, settings.WAN_PASS)
    WanPreflight(emulator, wan_api, run_metrics, wan_engine_lease).run(TESTBED_NAME, PREFLIGHT_SPEC)
    run_metrics.set_impairment(PATH.describe(emulator.ENGINE_INDEX))

    create_testbed_page = CreateTestbedPage(page, metrics=run_metrics)
    try:
        create_testbed_page.create_testbed(TESTBED_NAME, PORTS)
        create_testbed_page.ensure_ports_reserved(PORTS)
        create_testbed_page.edit_testbed(TESTBED_NAME)
        create_testbed_page.port_config(PORTS)
        create_testbed_page.port_line_rate_config(PORTS, PORT_LINE_RATES, unit="Mbps")
        create_testbed_page.network_config(PORTS, PORT_NETWORKS)
        create_testbed_page.stream_config(STREAMS)
        create_testbed_page.load_profile_config(TEST_DURATION)
        with emulator.applied(PATH):
            result = create_testbed_page.start_test(TEST_DURATION, assert_pass=False)
    finally:
        create_testbed_page.cleanup_testbed(TESTBED_NAME, PORTS)

    for direction in result.ntg["direction"]:
        run_metrics.check(
            f"{direction['from-port']}→{direction['to-port']} NTG avg latency = path delay",
            expected=DELAY_MS, measured=round(direction["avg-latency"] / 1000, 3),  # saved in µs
            tolerance=LATENCY_TOLERANCE_MS, unit="ms",
        )
    result.assert_passed()
