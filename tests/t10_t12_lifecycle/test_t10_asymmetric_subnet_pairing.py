"""T10 — exploratory: different prefix lengths at the two ends of one stream.

Both addresses are valid and in the same 10.0.20.0/24, but one host is a /25
and the other a /28. The editor accepts it without a word (its fields are only
checked one at a time). The question is what the run then does: send and
receive normally and pass, or start and receive nothing, or not start at all.
It has always run normally: the prefix only sizes the port's list of hosts.

A failure here is a product finding: report it, don't adjust the test.

Stateful: generates real traffic.
"""
import pytest

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

TESTBED_NAME = "T10-AsymCIDR"
# Same /24 range, different mask widths at the two ends: /25 vs /28.
SPEC = TestbedSpec(
    ports={A: PortSpec(rate=1, ip="10.0.20.1", cidr=25), B: PortSpec(rate=1, ip="10.0.20.2", cidr=28)},
    streams=[StreamSpec("UDP")], frame_size=1500, ramp=(10, 50, 10),
)


@pytest.mark.stateful
def test_t10_asymmetric_subnet_pairing(traffic_engine):
    traffic_engine.run(TESTBED_NAME, SPEC).assert_passed()
