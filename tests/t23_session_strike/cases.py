"""The Session Strike cases, shared by every T23 file: one stream per
protocol (HTTP, HTTPS, FTP, SMTP, QUIC) with the options the 3.5.15 scripts
used (Session_Strike.zip, 2026-11-11), on

* two ports, a Client and a Server (test_t23_ss_two_port.py),
* one Client port against an external server (test_t23_ss_single_port.py),
* two ports through the WAN emulator (test_t23_ss_wan.py).

Case ids are the protocol ("HTTP", "QUIC"), so -k and the dashboard's Cases
filter work the same way in every file. Change a protocol's options here
and every file picks it up. Ports and the external server come from .env
(libraries/settings.py): NTG_SS_PORTS, SS_TARGET_IP.
"""
import pytest

from libraries import settings
from libraries.create_SS_testbed_page import CreateSessionStrikeTestbedPage
from libraries.session_strike_editor_page import PROTOCOLS

TEST_DURATION = 50  # seconds

# The Server port and the Client port (roles as in the 3.5.15 scripts:
# lower port serves).
SERVER_PORT, CLIENT_PORT = PORTS = settings.SS_PORTS
TWO_PORT_ROLES = {SERVER_PORT: "Server", CLIENT_PORT: "Client"}
# On a unit whose Session Strike ports are the pair cabled through the WAN
# emulator (.135 has only Ports 1/2), "back to back" doesn't exist: traffic
# crosses whatever the emulator is set to. The WAN file's clean path is that
# case with the emulator in a known state.
PORTS_CROSS_THE_EMULATOR = bool(settings.WAN_URL) and set(PORTS) == set(settings.WAN_NTG_PORTS)
SINGLE_PORT_ROLES = {SERVER_PORT: "Client"}  # the single-port scripts used the lower port

# 1500 B per request, as the 3.5.15 scripts sent (5.0.34 defaults to 1 GB).
_LOAD = {"connections": 1, "file_size": 1500, "size_unit": "B"}
# What the emulated FTP client logs in with on the emulated server: traffic
# payload, not a login to any box.
_FTP_LOGIN = {"user": "test", "password": "test"}
STREAM_OPTIONS = {
    "HTTP": {**_LOAD, "method": "GET"},                      # or POST, PUT, DELETE, HEAD; "path": "/x"
    "HTTPS": {**_LOAD, "method": "GET",
              "certificate": "/etc/appload/appload_cert.pem", "key": "/etc/appload/appload_key.pem"},
    "FTP": {**_LOAD, "method": "STOR", **_FTP_LOGIN},        # or RETR; "path": "/x"
    "SMTP": {**_LOAD, "ehlo": "sender.local", "mail_from": "sender@client.local",
             "rcpt_to": "recipient@receiver.local", "hostname": "receiver.local"},
    "QUIC": dict(_LOAD),
}

# Addresses as the 3.5.15 scripts had them: HTTP put both ports' hosts in
# 10.10.10.0 (on /32s, which 5.0.34 no longer offers: /1 to /30, so /24),
# the other protocols put the two ports on different subnets.
_SAME_NET = {SERVER_PORT: {"ip": "10.10.10.100", "mask": "24"},
             CLIENT_PORT: {"ip": "10.10.10.10", "mask": "24"}}
_TWO_NETS = {SERVER_PORT: {"ip": "10.10.10.10", "mask": "30"},
             CLIENT_PORT: {"ip": "20.20.20.20", "mask": "29"}}
TWO_PORT_NETWORKS = {"HTTP": _SAME_NET, "HTTPS": _TWO_NETS, "FTP": _TWO_NETS,
                     "SMTP": _TWO_NETS, "QUIC": _TWO_NETS}
SINGLE_PORT_NETWORK = {SERVER_PORT: {"ip": "10.10.10.100", "mask": "24"}}


def protocol_cases():
    return [pytest.param(protocol, id=protocol) for protocol in PROTOCOLS]


def testbed_name(prefix: str, protocol: str) -> str:
    """"SS2-HTTPS": at most settings.MAX_TESTBED_NAME_LEN characters
    (test_t23_ss_case_names.py checks every one)."""
    return f"{prefix}-{protocol}"


# Its name starts with "test", so pytest would collect it as a test in every
# module that imports it (four fake tests with no safety marker).
testbed_name.__test__ = False


def build(ss: CreateSessionStrikeTestbedPage, name: str, port_role: dict, networks: dict,
          protocol: str, options: dict, duration: int = TEST_DURATION) -> None:
    """Create `name` and configure it up to, not including, Start."""
    ports = tuple(port_role)
    ss.create_testbed(name, ports)
    ss.ensure_ports_reserved(ports)
    ss.edit_testbed(name)
    ss.configure_ports(port_role)
    ss.port_network(networks)
    ss.stream_config(protocol, options)
    ss.load_profile(duration)
