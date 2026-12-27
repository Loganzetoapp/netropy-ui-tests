"""T3 — the dashboard's port rows say what a port is doing and for whom.

5.0.35: a free port reads "Unreserved". While a testbed runs on it, its State
is "Running", it names the testbed (a link) and the account that holds it. A
port reserved by hand names no testbed (test_t3_reserve_port.py).

Stateful: naming the testbed takes an activation, and Start is what activates.
"""
import pytest
from playwright.sync_api import Page, expect

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

NAME = "T3-ActiveCols"
SPEC = TestbedSpec(ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
                   streams=[StreamSpec("UDP")], duration_s=20)


@pytest.mark.stateful
def test_t3_reserved_by_and_test_name_populate_on_activation(dashboard: Page, traffic_engine):
    board = traffic_engine.dashboard
    for port in SPEC.port_numbers:
        expect(board.port_row(port).get_by_text("Unreserved", exact=True)).to_be_visible()

    traffic_engine.create(NAME, SPEC)
    traffic_engine.start(NAME)
    board.open()
    for port in SPEC.port_numbers:
        row = board.port_row(port)
        expect(row.get_by_text("Running", exact=True)).to_be_visible()
        expect(row).to_contain_text(NAME)
        expect(row).to_contain_text(settings.NTG_USER)
