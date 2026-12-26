"""T23 — Session Strike on two ports: a Client port opens connections to
the Server port for 50 s, one case per protocol (HTTP GET, HTTPS GET, FTP
STOR, SMTP, QUIC) with the stream options in cases.py.

The run must end on its own, be saved with verdict pass, and have opened
connections (run_metrics.session_strike_checks). Failed connections are
recorded, not enforced, until a threshold is agreed.

Stateful: 5 runs of 50 s on settings.SS_PORTS. Skipped where those ports
are the pair cabled through the WAN emulator: there test_t23_ss_wan.py's
clean path is the same case with the emulator in a known state.
"""
import pytest
from playwright.sync_api import Page

from libraries.create_SS_testbed_page import CreateSessionStrikeTestbedPage
from tests.t23_session_strike.cases import (
    PORTS,
    PORTS_CROSS_THE_EMULATOR,
    STREAM_OPTIONS,
    TWO_PORT_NETWORKS,
    TWO_PORT_ROLES,
    build,
    protocol_cases,
    testbed_name,
)

PREFIX = "SS2"  # testbed names: "SS2-HTTPS"


@pytest.mark.stateful
@pytest.mark.skipif(PORTS_CROSS_THE_EMULATOR, reason=(
    f"Ports {PORTS} go through the WAN emulator on this unit: run "
    "test_t23_ss_wan.py -k clean, which sets the emulator's path first"))
@pytest.mark.parametrize("protocol", protocol_cases())
def test_t23_ss_two_port_client_to_server(dashboard: Page, run_metrics, protocol):
    ss = CreateSessionStrikeTestbedPage(dashboard, metrics=run_metrics)
    name = testbed_name(PREFIX, protocol)
    try:
        build(ss, name, TWO_PORT_ROLES, TWO_PORT_NETWORKS[protocol], protocol,
              STREAM_OPTIONS[protocol])
        ss.start_test()
    finally:
        ss.cleanup_testbed(name, PORTS)
