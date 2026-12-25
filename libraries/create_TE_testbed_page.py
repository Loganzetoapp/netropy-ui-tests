"""Speaker 1's CreateTestbedPage API (pages.zip, 2026-10-11), kept so their
scripts run unchanged, now backed by the shared page objects: each method
turns its arguments into PortSpec / StreamSpec and calls the matching
TrafficEngine step, the same steps a TestbedSpec goes through. The
dashboard half, the run and the rules every facade follows are in
testbed_facade.py (shared with the Session Strike facade). Differences
from the original scripts, all deliberate:

* Since 5.0.14 direction belongs to the stream, not the port:
  port_config(ports) just turns ports on, and a stream takes "direction":
  "bidirectional" (default) or "1->2" (only Port 1 sends). A port's
  destination likewise comes from its streams: network_config's
  "destination_ip" must be the other port's IP (anything else raises
  instead of being silently dropped).
"""
from playwright.sync_api import Page

from libraries.testbed_facade import TestbedFacade
from libraries.testbed_spec import PortSpec, StreamSpec


class CreateTestbedPage(TestbedFacade):
    MODULE = "Traffic Engine"

    def __init__(self, page: Page, metrics=None):
        super().__init__(page, metrics)
        self.editor = self.engine.editor

    # --- editor -------------------------------------------------------
    def port_config(self, ports, port_directions=None):
        """Turn on `ports`. 5.0.15 has no per-port direction: set it per
        stream instead (stream_config's "direction"). `port_directions` is
        still accepted from older scripts when every port is bidirectional."""
        odd = {p: d for p, d in (port_directions or {}).items() if d != "bidirectional"}
        if odd:
            raise ValueError(
                f"Port directions {odd}: 5.0.15 sets direction per stream, e.g. "
                '{"protocol": "UDP", "direction": "1->2"} in stream_config'
            )
        self.engine.enable_ports(ports)

    def port_line_rate_config(self, ports, port_line_rates, unit="Gbps"):
        for p in ports:
            if port_line_rates.get(p) is None:
                raise ValueError(f"No line rate provided for port {p}; ports are {ports}")
        self.engine.set_line_rates({p: PortSpec(rate=port_line_rates[p], unit=unit) for p in ports})

    def network_config(self, ports, port_networks):
        """Each port: {"ip": ..., "mask": "25", "gateway_ip": ..., "hosts": 32}
        ("gateway_ip" and "hosts" are optional; hosts = that many consecutive
        addresses from "ip", default 1). "destination_ip" from older scripts
        is checked, not set: it has to be another port's IP, since a stream
        addresses the other port's host."""
        specs = {}
        for p in ports:
            cfg = port_networks[p]
            # PortSpec reads a blank one as "leave the default"; a script means it.
            if not cfg["ip"] or not cfg["mask"]:
                raise ValueError(f"Port {p}: needs an ip and a mask, got {cfg['ip']!r} and {cfg['mask']!r}")
            specs[p] = PortSpec(ip=cfg["ip"], cidr=cfg["mask"], dst_ip=cfg.get("destination_ip"),
                                gateway_ip=cfg.get("gateway_ip"), hosts=cfg.get("hosts", 1))
        self.engine.set_addresses(specs)

    def stream_config(self, streams):
        """Each stream: {"protocol": "UDP", "name": ..., "frame_size": 1500,
        "quantity": 1, "direction": "bidirectional"} (or a bare protocol
        string). "direction" is "bidirectional" (default: both ends send) or
        "<from>-><to>", e.g. "1->2": only Port 1 sends, to Port 2."""
        specs = []  # built first, so a bad direction fails before any clicking
        for stream in streams or ():
            if isinstance(stream, str):
                stream = {"protocol": stream}
            specs.append(StreamSpec(stream["protocol"], frame_size=stream.get("frame_size"),
                                    quantity=stream.get("quantity", 1), name=stream.get("name"),
                                    direction=stream.get("direction", "bidirectional")))
        self.engine.add_streams(specs)

    def load_profile_config(self, duration):
        self._duration = int(duration)
        self.engine.set_run_length(self._duration)
