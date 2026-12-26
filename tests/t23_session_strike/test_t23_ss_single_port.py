"""T23 — Session Strike on one port: a Client port alone opens connections
to an external server (settings.SS_TARGET_IP) for 50 s, one case per
protocol with the stream options in cases.py.

What has to hold is that the run starts, ends on its own and is saved.
Whether its connections succeed depends on what answers at the target, so
the connection counts and the NTG's verdict are recorded on the summary
sheet, not enforced.

Stateful: 5 runs of 50 s on the first of settings.SS_PORTS.
"""
import pytest
from playwright.sync_api import Page

from libraries import settings
from libraries.create_SS_testbed_page import CreateSessionStrikeTestbedPage
from tests.t23_session_strike.cases import (
    SINGLE_PORT_NETWORK,
    SINGLE_PORT_ROLES,
    STREAM_OPTIONS,
    build,
    protocol_cases,
    testbed_name,
)

PREFIX = "SS1"  # testbed names: "SS1-HTTPS"


@pytest.mark.stateful
@pytest.mark.parametrize("protocol", protocol_cases())
def test_t23_ss_single_port_client_to_external_server(dashboard: Page, run_metrics, protocol):
    ss = CreateSessionStrikeTestbedPage(dashboard, metrics=run_metrics)
    name = testbed_name(PREFIX, protocol)
    options = {"target_ip": settings.SS_TARGET_IP, **STREAM_OPTIONS[protocol]}
    try:
        build(ss, name, SINGLE_PORT_ROLES, SINGLE_PORT_NETWORK, protocol, options)
        result = ss.start_test(assert_pass=False, expect_traffic=False)
    finally:
        ss.cleanup_testbed(name, tuple(SINGLE_PORT_ROLES))
    assert result.verdict, f"{name}: the saved run has no verdict ({result.row_text!r})"
