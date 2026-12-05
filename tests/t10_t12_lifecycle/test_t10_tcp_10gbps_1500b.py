"""T10 — one TCP stream, 1500-byte frames, 10 Gbps on Ports 3/4, built with
LoginPage and CreateTestbedPage. LoginPage.login() lands on the dashboard
(the session fixture has already signed in, so it only signs in again if
that session expired). start_test() retries a rejected start, waits for the
saved run, records it on the summary sheet, and fails unless the run PASSes
with real traffic. Teardown removes the testbed.

Stateful: generates real traffic.
"""
import pytest
from playwright.sync_api import Page

from libraries import CreateTestbedPage, LoginPage

TESTBED_NAME = "TE-TCP10G-34"  # <= 15 chars
PORTS = (3, 4)
PORT_LINE_RATES = {3: "10", 4: "10"}  # Gbps
PORT_NETWORKS = {
    3: {"ip": "30.20.20.2", "mask": "30", "destination_ip": "40.0.0.12"},
    4: {"ip": "40.0.0.12", "mask": "29", "destination_ip": "30.20.20.2"},
}
STREAMS = ({"protocol": "TCP", "name": "tcp-stream", "frame_size": 1500,
            "direction": "bidirectional"},)  # or e.g. "1->2": only Port 1 sends
TEST_DURATION = 10  # seconds


@pytest.mark.stateful
def test_t10_tcp_10gbps_1500b(page: Page, run_metrics):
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
