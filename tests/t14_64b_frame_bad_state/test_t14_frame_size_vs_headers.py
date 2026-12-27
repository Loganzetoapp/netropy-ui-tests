"""T14 — a frame too small for its stream is refused; one that fits runs.

Found 2026-10-01 on 5.0.7b: a frame smaller than the stream's own headers was
accepted, looked live for a while, then left no saved run and no error. 5.0.35
refuses it instead, in the editor ("Frame size must be 94 to 9216 bytes") or
at activation ("... raise frame_size.min to at least 74"). Every latency-
measured frame also carries a 16-byte signature, so the smallest frame that
runs is headers + signature + the 4-byte FCS:

    TCP       14 Eth + 20 IPv4 + 20 TCP + 16 + 4 = 74 B
    UDP/IPv6  14 Eth + 40 IPv6 +  8 UDP + 16 + 4 = 82 B
    TCP/IPv6  14 Eth + 40 IPv6 + 20 TCP + 16 + 4 = 94 B
    DNS       14 Eth + 20 IPv4 +  8 UDP + 29 DNS + 16 + 4 = 91 B
    NTP       14 Eth + 20 IPv4 +  8 UDP + 48 NTP + 16 + 4 = 110 B
    HTTP      14 Eth + 20 IPv4 + 20 TCP + 68 GET + 16 + 4 = 142 B

(All measured on 5.0.35, 2026-12-26.) Each protocol has a size below that and
one above; TCP has the ones around it. A lost run is a SystemBadStateError
(reported as a system failure).

Stateful: generates real traffic.
"""
import re

import pytest
from playwright.sync_api import Page

from libraries import PortSpec, StreamSpec, TestbedSpec, UnitHealth, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

# (picker label, testbed name, frame bytes, does it fit)
CASES = [
    ("UDP (IPv6)", "T14-Sz-UDP6-64", 64, False),
    ("UDP (IPv6)", "T14-Sz-UDP6-128", 128, True),
    ("NTP", "T14-Sz-NTP-90", 90, False),
    ("NTP", "T14-Sz-NTP-128", 128, True),
    ("DNS", "T14-Sz-DNS-64", 64, False),
    ("DNS", "T14-Sz-DNS-256", 256, True),
    ("TCP", "T14-Sz-TCP-66", 66, False),
    ("TCP", "T14-Sz-TCP-68", 68, False),
    ("TCP", "T14-Sz-TCP-70", 70, False),
    ("TCP", "T14-Sz-TCP-72", 72, False),
    ("TCP", "T14-Sz-TCP-74", 74, True),
    ("TCP", "T14-Sz-TCP-80", 80, True),
    ("TCP", "T14-Sz-TCP-96", 96, True),
    ("TCP", "T14-Sz-TCP-128", 128, True),
    ("TCP (IPv6)", "T14-Sz-TCP6-128", 128, True),
    ("HTTP", "T14-Sz-HTTP-256", 256, True),
    ("HTTP", "T14-Sz-HTTP1500", 1500, True),
]


@pytest.mark.stateful
@pytest.mark.parametrize(
    "case",
    CASES,
    ids=[f"{p.replace(' (', '-').rstrip(')')}-{size}B" for p, _, size, _ in CASES],
)
def test_t14_frame_size_vs_protocol_headers(dashboard: Page, traffic_engine, case):
    protocol, name, size, fits = case
    health = UnitHealth(dashboard)
    ips = ("2001:db8:14::1", "2001:db8:14::2") if protocol.endswith("(IPv6)") else (None, None)
    spec = TestbedSpec(ports={port: PortSpec(rate=500, unit="Mbps", ip=ip) for port, ip in zip((A, B), ips)},
                       streams=[StreamSpec(protocol)], frame_size=size, ramp=(2, 15, 2))

    health.assert_healthy(context=f"before {protocol} @ {size} B")
    result, refusal = traffic_engine.run_or_refusal(name, spec)
    print(f"[T14 size] {protocol} @ {size} B: {'refused: ' + refusal if refusal else result.row_text!r}")
    health.assert_healthy(context=f"after {protocol} @ {size} B", testbed=name)
    if fits:
        assert refusal is None, f"refused, though it fits: {refusal}"
        result.assert_passed()
    else:
        assert refusal, f"it ran, though it doesn't fit: {result.row_text!r}"
        assert re.search(r"frame[ _]size", refusal, re.I), f"the refusal doesn't say why: {refusal}"
