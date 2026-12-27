"""The "config block" a traffic test declares: ports, addressing, streams
and how long to run. TrafficEngine turns it into editor clicks."""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


def parse_direction(direction: str) -> Optional[Tuple[int, int]]:
    """A stream's direction. "bidirectional" -> None: both ends send to
    each other (5.0.15's default). "1->2" -> (1, 2): only Port 1 sends, to
    Port 2. 5.0.15 sets direction per stream; ports no longer have one."""
    if direction in ("bidirectional", "both"):
        return None
    match = re.fullmatch(r"\s*(\d+)\s*->\s*(\d+)\s*", str(direction))
    if not match or match.group(1) == match.group(2):
        raise ValueError(
            f"stream direction {direction!r}: use \"bidirectional\" or \"<sending port>-><receiving port>\", e.g. \"1->2\""
        )
    return int(match.group(1)), int(match.group(2))


@dataclass
class PortSpec:
    rate: Optional[float] = None          # line rate, in `unit`; None = leave the default
    unit: str = "Gbps"                    # Gbps / Mbps / Kbps (Kbps entered as bps on 5.0.15)
    peer: Optional[int] = None            # 5.0.13 only: ports have no peer since 5.0.14 (set = error)
    ip: Optional[str] = None              # source IP, IPv4 or IPv6; None = the editor's default (IPv4)
    cidr: Optional[int] = None            # IPv4: 16..32 on 5.0.15 (25..32 on 5.0.9). IPv6: 32..128
    dst_ip: Optional[str] = None          # optional; must be the other port's ip (streams address its host)
    gateway_ip: Optional[str] = None      # next hop = gateway instead of dest MAC
    hosts: int = 1                        # consecutive addresses from ip (fit the cidr)

    @property
    def rate_mbps(self) -> Optional[float]:
        if self.rate is None:
            return None
        return float(self.rate) * {"Gbps": 1000, "Mbps": 1, "Kbps": 0.001}[self.unit]


@dataclass
class StreamSpec:
    protocol: str                          # Add Stream list label: UDP, TCP, ICMP, DNS, NTP, ARP, ...
    frame_size: Optional[int] = None
    quantity: int = 1
    name: Optional[str] = None
    # "bidirectional" (both ends send) or "<from>-><to>", e.g. "1->2": only
    # Port 1 sends, to Port 2. See parse_direction.
    direction: str = "bidirectional"

    def __post_init__(self):
        parse_direction(self.direction)  # fail at declaration, not mid-UI


@dataclass
class TestbedSpec:
    __test__ = False  # not a pytest test class

    ports: Dict[int, PortSpec]
    streams: List[StreamSpec]
    duration_s: Optional[int] = None                 # flat run (0 / N / 0 ramp)
    ramp: Optional[Tuple[int, int, int]] = None      # (up, hold, down) seconds
    frame_size: Optional[int] = None                 # "apply to all"
    expect_traffic: bool = True                      # enforce frames sent/received > 0
    expect_loss: bool = False                        # frames are lost on purpose (impaired WAN)

    def __post_init__(self):
        assert self.duration_s or self.ramp, (
            "Give duration_s or ramp: a testbed with neither runs until someone presses Stop."
        )
        # The unit doesn't complain: it stores "UDP (IPv6)" between IPv4 hosts as IPv4 (5.0.35).
        ipv6 = [s.protocol for s in self.streams if s.protocol.endswith("(IPv6)")]
        ipv4_ports = [n for n, p in self.ports.items() if ":" not in (p.ip or "")]
        if ipv6 and ipv4_ports:
            raise ValueError(f"{ipv6[0]} streams go out as IPv4 unless every host is IPv6: "
                             f"give ports {ipv4_ports} an IPv6 address")

    @property
    def run_seconds(self) -> int:
        return sum(self.ramp) if self.ramp else self.duration_s

    @property
    def port_numbers(self) -> List[int]:
        return sorted(self.ports)
