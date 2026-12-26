"""T10/T12 — three streams from different layers on one testbed: ARP (layer 2,
no IP), DNS (over UDP) and VXLAN (a tunnel), sharing 1 Gbps evenly.

Every other lifecycle test runs one protocol, or two that are both plain IP.
On 4.0 (2026-09-15) it hit the VXLAN bug ("VXLAN: activation succeeds but Start
intermittently never begins traffic"), which until then had only been seen
with VXLAN alone; not seen on 5.0.35.

A failure here is a product finding: report it, don't adjust the test.

Stateful: generates real traffic.
"""
import pytest

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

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
def test_t10_cross_layer_multistream_arp_dns_vxlan(traffic_engine):
    traffic_engine.run(TESTBED_NAME, SPEC).assert_passed()
