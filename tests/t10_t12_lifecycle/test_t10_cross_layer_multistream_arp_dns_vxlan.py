"""T10/T12 — three streams from different layers on one testbed: ARP (layer 2,
no IP), DNS (over UDP) and VXLAN (a tunnel), sharing 1 Gbps evenly.

Every other lifecycle test runs one protocol, or two that are both plain IP.
The mix found nothing of its own on 4.0 (2026-09-15): adding the streams and
activating worked, and then it hit the VXLAN bug (VXLAN_START_IDLE: Start says
traffic runs, but none does), which until then had only been seen with VXLAN
alone.

A failure here is a product finding: report it, don't adjust the test.

Stateful: generates real traffic.
"""
import pytest

from libraries import PortSpec, StreamSpec, TestbedSpec, settings
from tests.t10_t12_lifecycle.known_issues import VXLAN_START_IDLE

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-XLayer"
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.13.1", cidr=27), B: PortSpec(rate=1, ip="10.0.13.2", cidr=27)},
    streams=[StreamSpec("ARP", frame_size=64), StreamSpec("DNS", frame_size=128),
             StreamSpec("VXLAN", frame_size=1500)],
    ramp=(4, 20, 4),
)


@pytest.mark.stateful
@VXLAN_START_IDLE
def test_t10_cross_layer_multistream_arp_dns_vxlan(traffic_engine):
    traffic_engine.run(TESTBED_NAME, SPEC).assert_passed()
