"""Speaker 1's CreateTestbedPage API (pages.zip, 2026-10-11), kept so their
scripts run unchanged, now backed by the shared page objects. The dashboard
half, the run and the rules every facade follows are in testbed_facade.py
(shared with the Session Strike facade). Differences from the original
scripts, all deliberate:

* Since 5.0.14 direction belongs to the stream, not the port:
  port_config(ports) just turns ports on, and a stream takes "direction":
  "bidirectional" (default) or "1->2" (only Port 1 sends). A port's
  destination likewise comes from its streams: network_config's
  "destination_ip" must be the other port's IP (anything else raises
  instead of being silently dropped).
"""
from playwright.sync_api import Page

from libraries.testbed_editor_page import TestbedEditorPage
from libraries.testbed_facade import TestbedFacade
from libraries.testbed_spec import parse_direction


class CreateTestbedPage(TestbedFacade):
    MODULE = "Traffic Engine"

    def __init__(self, page: Page, metrics=None):
        super().__init__(page, metrics)
        self.editor = TestbedEditorPage(page)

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
        self.editor.open_step(1)
        for p in ports:
            self.editor.set_port_enabled(p, True)

    def port_line_rate_config(self, ports, port_line_rates, unit="Gbps"):
        for p in ports:
            if p not in port_line_rates:
                raise ValueError(f"No line rate provided for port {p}; ports are {ports}")
            self.editor.set_line_rate(p, port_line_rates[p], unit)

    def network_config(self, ports, port_networks):
        """Each port: {"ip": ..., "mask": "25", "gateway_ip": ..., "hosts": 32}
        ("gateway_ip" and "hosts" are optional; hosts = that many consecutive
        addresses from "ip", default 1). "destination_ip" from older scripts
        is checked, not set: a stream addresses the other port's host."""
        ips = {port_networks[p]["ip"] for p in ports}
        for p in ports:
            cfg = port_networks[p]
            dst = cfg.get("destination_ip")
            if dst and dst not in ips:
                raise ValueError(
                    f"Port {p}: destination_ip {dst} is no port's IP; a stream can only "
                    "address a host in the testbed"
                )
            self.editor.set_port_address(p, cfg["ip"], cfg["mask"], gateway_ip=cfg.get("gateway_ip"))
            if cfg.get("hosts", 1) != 1:
                self.editor.set_host_count(p, cfg["hosts"])

    def stream_config(self, streams):
        """Each stream: {"protocol": "UDP", "name": ..., "frame_size": 1500,
        "quantity": 1, "direction": "bidirectional"} (or a bare protocol
        string). "direction" is "bidirectional" (default: both ends send) or
        "<from>-><to>", e.g. "1->2": only Port 1 sends, to Port 2."""
        self.editor.open_step(3)
        index = self.editor.stream_rows().count()  # rows added by an earlier call stay put
        for i, stream in enumerate(streams or (), start=1):
            if isinstance(stream, str):
                stream = {"protocol": stream}
            direction = stream.get("direction", "bidirectional")
            parse_direction(direction)  # a bad value fails before any clicking
            quantity = stream.get("quantity", 1)
            self.editor.add_stream(stream["protocol"], quantity=quantity, name=stream.get("name"))
            for _ in range(quantity):
                if stream.get("frame_size") is not None:
                    self.editor.set_stream_frame_size(index, stream["frame_size"])
                if direction != "bidirectional":
                    self.editor.set_stream_direction(index, direction)
                index += 1

    def load_profile_config(self, duration):
        self._duration = int(duration)
        self.editor.set_duration(self._duration)
