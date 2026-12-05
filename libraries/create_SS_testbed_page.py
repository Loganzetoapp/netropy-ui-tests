"""The script-style API for Session Strike testbeds, the counterpart of
CreateTestbedPage (Traffic Engine). Method names follow the Session Strike
scripts written against NTG 3.5.15 (Session_Strike.zip, 2026-11-11) so they
port line for line:

    ss = CreateSessionStrikeTestbedPage(page, metrics=run_metrics)
    try:
        ss.create_testbed("SS-HTTP", ports)
        ss.ensure_ports_reserved(ports)
        ss.edit_testbed("SS-HTTP")
        ss.configure_ports({1: "Client", 2: "Server"})
        ss.port_network({1: {"ip": "10.10.10.10", "mask": "29"},
                         2: {"ip": "10.10.10.11", "mask": "29"}})
        ss.stream_config("HTTP", {"concurrent": 10, "file_size": 1500, "method": "GET"})
        ss.load_profile(50)
        ss.start_test()
    finally:
        ss.cleanup_testbed("SS-HTTP", ports)

Differences from those scripts, all deliberate (libraries/testbed_facade.py
has the rules every facade follows):

* One port alone is a Client that connects to stream option "target_ip"
  (an external server), or a Server that only listens.
* A testbed has one stream: stream_config() replaces a stream left by an
  earlier call instead of failing on the disabled "Add Stream".
* An option the stream has no field for raises, naming it, instead of
  being skipped.
* start_test() waits for the saved run and checks it: the NTG verdict is
  pass and connections were opened (run_metrics.session_strike_checks).
  The originals slept for duration + 15 s and passed whatever happened.
"""
from libraries.session_strike_editor_page import ROLES, SessionStrikeEditorPage
from libraries.testbed_facade import TestbedFacade


def _session_strike_checks(*args, **kwargs):
    from run_metrics import session_strike_checks

    return session_strike_checks(*args, **kwargs)


class CreateSessionStrikeTestbedPage(TestbedFacade):
    MODULE = "Session Strike"
    CHECKS = staticmethod(_session_strike_checks)

    def __init__(self, page, metrics=None):
        super().__init__(page, metrics)
        self.editor = SessionStrikeEditorPage(page)

    # --- editor -------------------------------------------------------
    def configure_ports(self, port_role):
        """{port: "Client" | "Server"} for one or two ports: turns them on
        (and any other port off) and gives each its role."""
        port_role = dict(port_role)
        if not 1 <= len(port_role) <= 2:
            raise ValueError(f"Session Strike uses one or two ports, got {sorted(port_role)}")
        bad = {p: r for p, r in port_role.items() if r not in ROLES}
        if bad:
            raise ValueError(f"Port roles {bad}: use {ROLES}")
        if len(port_role) == 2 and len(set(port_role.values())) != 2:
            raise ValueError(f"Port roles {port_role}: two ports are one Client and one Server")
        for port in self.editor.enabled_ports():
            if port not in port_role:
                self.editor.set_port_enabled(port, False)
        for port in port_role:
            self.editor.set_port_enabled(port, True)
        # With two ports on, setting one role gives the other port the opposite.
        first = next(iter(port_role))
        self.editor.set_port_role(first, port_role[first])
        for port, role in port_role.items():
            shown = self.editor.port_role(port)
            assert shown == role, f"Port {port} shows role {shown!r}, wanted {role!r}"

    def port_network(self, port_networks):
        """{port: {"ip": ..., "mask": "29", "gateway_ip": ...}}; "gateway_ip"
        is optional and "mask" is /25 to /32."""
        for port, cfg in port_networks.items():
            self.editor.set_port_address(port, cfg["ip"], cfg["mask"], gateway_ip=cfg.get("gateway_ip"))

    def stream_config(self, stream, options=None):
        """The testbed's stream: "HTTP", "HTTPS", "FTP", "SMTP" or "QUIC",
        with `options` as SessionStrikeEditorPage.configure_stream takes
        them, plus "name" for the stream's name."""
        options = dict(options or {})
        name = options.pop("name", None)
        self.editor.open_step(2)
        if self.editor.stream_name().count():
            self.editor.remove_stream()
        self.editor.add_stream(stream, name=name)
        if options:
            self.editor.configure_stream(options)

    def load_profile(self, duration):
        self._duration = int(duration)
        self.editor.set_duration(self._duration)

    load_profile_config = load_profile
