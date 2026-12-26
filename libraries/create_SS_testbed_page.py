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
        ss.stream_config("HTTP", {"connections": 10, "file_size": 1500, "method": "GET"})
        ss.stream_config("QUIC")                     # a second stream (5.0.34)
        ss.load_profile(50)
        ss.start_test()
    finally:
        ss.cleanup_testbed("SS-HTTP", ports)

Differences from those scripts, all deliberate (libraries/testbed_facade.py
has the rules every facade follows):

* One port alone is a Client that connects to stream option "target_ip"
  (an external server), or a Server that only listens.
* Each stream_config() call adds a stream (a testbed holds several since
  NTG 5.0.34) and sets that stream's options.
* An option the stream has no field for raises, naming it, instead of
  being skipped. "concurrent" still means Connections, and a "file_size"
  without "size_unit" is still bytes (5.0.34 defaults the unit to GB).
* Prefixes are /1 to /30 since 5.0.34: the old scripts' /32 raises.
* start_test() waits for the saved run and checks it: the NTG verdict is
  pass and connections were opened (run_metrics.session_strike_checks).
  The originals slept for duration + 15 s and passed whatever happened.
"""
from libraries.session_strike_editor_page import ROLES, SessionStrikeEditorPage
from libraries.testbed_facade import TestbedFacade


def _session_strike_checks(*args, **kwargs):
    from libraries.run_metrics import session_strike_checks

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
        """{port: {"ip": ..., "mask": "29", "gateway_ip": ..., "vhosts": 4}};
        "gateway_ip" and "vhosts" (virtual hosts, 1-255) are optional and
        "mask" is /1 to /30."""
        for port, cfg in port_networks.items():
            self.editor.set_port_address(port, cfg["ip"], cfg["mask"], gateway_ip=cfg.get("gateway_ip"))
            if cfg.get("vhosts") is not None:
                self.editor.set_virtual_hosts(port, cfg["vhosts"])

    def stream_config(self, stream, options=None):
        """Add a stream: "HTTP", "HTTPS", "FTP", "SMTP" or "QUIC", with
        `options` as SessionStrikeEditorPage.configure_stream takes them,
        plus "name" for the stream's name. Bad options fail before the
        stream is added."""
        from libraries.session_strike_editor_page import _REMOVED_OPTIONS, STREAM_OPTIONS

        options = dict(options or {})
        name = options.pop("name", None)
        removed = {k: why for k, why in _REMOVED_OPTIONS.items() if k in options}
        unknown = sorted(set(options) - set(STREAM_OPTIONS) - set(removed))
        if removed or unknown:
            raise ValueError(f"Stream options: removed in 5.0.34 {removed}, unknown {unknown}")
        self.editor.add_stream(stream, name=name)
        if options:
            self.editor.configure_stream(options)

    def evaluation_rule(self, number=1, **rule):
        """Pass/fail rule `number` (step 3's Test Evaluation, 5.0.34):
        SessionStrikeEditorPage.set_rule's on / metric / side / op / value."""
        self.editor.set_rule(number, **rule)

    def load_profile(self, duration):
        self._duration = int(duration)
        self.editor.set_duration(self._duration)

    load_profile_config = load_profile
