"""An IPv6 stream needs IPv6 hosts. On 5.0.35 the picker's "UDP (IPv6)" between
IPv4 hosts is stored, and sent, as IPv4 (2026-12-26), so a spec that asks for
that fails when it is declared instead of testing the wrong thing."""
import pytest

from libraries import PortSpec, StreamSpec, TestbedSpec

V4 = {1: PortSpec(ip="10.0.1.1", cidr=24), 2: PortSpec(ip="10.0.1.2", cidr=24)}
V6 = {1: PortSpec(ip="2001:db8:1::1", cidr=64), 2: PortSpec(ip="2001:db8:1::2", cidr=64)}
DEFAULT = {1: PortSpec(), 2: PortSpec()}


@pytest.mark.parametrize("ports", [V4, DEFAULT, {1: V6[1], 2: V4[2]}])
def test_an_ipv6_stream_between_ipv4_hosts_is_refused(ports):
    with pytest.raises(ValueError, match=r"UDP \(IPv6\).*IPv6 address"):
        TestbedSpec(ports=ports, streams=[StreamSpec("UDP (IPv6)")], duration_s=5)


def test_an_ipv6_stream_between_ipv6_hosts():
    assert TestbedSpec(ports=V6, streams=[StreamSpec("UDP (IPv6)")], duration_s=5).ports == V6


def test_any_other_stream_takes_either():
    for ports in (V4, V6, DEFAULT):
        TestbedSpec(ports=ports, streams=[StreamSpec("UDP")], duration_s=5)
