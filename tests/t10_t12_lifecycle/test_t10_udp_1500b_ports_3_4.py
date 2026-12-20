"""T10 — UI check on the current release: one UDP stream, 1500-byte frames,
on Ports 3/4 (no WAN emulator), built with LoginPage and CreateTestbedPage.
start_test() waits for the saved run, records it on the summary sheet, and
fails unless the run PASSes with real traffic. Teardown removes the testbed.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page

from libraries import CreateTestbedPage, LoginPage
from libraries import settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "TE-UI-UDP-34"  # <= 15 chars
PORTS = (A, B)
PORT_LINE_RATES = {A: "1", B: "1"}  # Gbps
PORT_NETWORKS = {
    A: {"ip": "30.20.20.2", "mask": "30"},
    B: {"ip": "40.0.0.12", "mask": "29"},
}
STREAMS = ({"protocol": "UDP", "name": "udp-stream", "frame_size": 1500,
            "direction": "bidirectional"},)  # or e.g. "3->4": only Port 3 sends
TEST_DURATION = 10  # seconds


@pytest.mark.stateful
def test_t10_udp_1500b_ports_3_4(page: Page, run_metrics):
    LoginPage(page).login()
    create_testbed_page = CreateTestbedPage(page, metrics=run_metrics)
    try:
        create_testbed_page.create_testbed(TESTBED_NAME, PORTS)
        create_testbed_page.ensure_ports_reserved(PORTS)
        create_testbed_page.edit_testbed(TESTBED_NAME)
        create_testbed_page.port_config(PORTS)
        create_testbed_page.port_line_rate_config(PORTS, PORT_LINE_RATES)
        create_testbed_page.network_config(PORTS, PORT_NETWORKS)
        create_testbed_page.stream_config(STREAMS)
        create_testbed_page.load_profile_config(TEST_DURATION)
        create_testbed_page.start_test(TEST_DURATION)
    finally:
        create_testbed_page.cleanup_testbed(TESTBED_NAME, PORTS)
