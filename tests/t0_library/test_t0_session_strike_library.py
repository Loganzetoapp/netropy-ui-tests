"""T0 — Session Strike library self-tests: every SessionStrikeEditorPage /
CreateSessionStrikeTestbedPage method that drives the editor runs once
against the real UI, so a UI change shows up here as "library: X broken"
instead of as a row of failed Session Strike runs.

Hardware-free: each test builds a Session Strike draft on
settings.DRAFT_PORTS and never starts it (a draft reserves nothing), then
checks what the unit stored through the Controller's read-only /tests API.
"""
import time

import pytest
from playwright.sync_api import Page, expect

from libraries import DashboardPage, settings
from libraries.create_SS_testbed_page import CreateSessionStrikeTestbedPage
from libraries.session_strike_editor_page import PROTOCOLS, SessionStrikeEditorPage
from ntg_api import NtgApi

NAME = "T0-SS-Draft"
A, B = settings.DRAFT_PORTS


@pytest.fixture
def api():
    return NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS)


@pytest.fixture
def ss(dashboard: Page):
    """A Session Strike facade on a fresh draft, open in the editor."""
    board = DashboardPage(dashboard)
    board.remove_testbed(NAME)
    facade = CreateSessionStrikeTestbedPage(dashboard)
    facade.create_testbed(NAME)
    facade.edit_testbed(NAME)
    yield facade
    board.remove_testbed(NAME)


def _stored(api, ready, timeout_s=5):
    """The Controller's stored config once `ready(cfg)` holds (it can lag
    Save's 200 by ~0.1 s), or as it stands after `timeout_s`."""
    deadline = time.monotonic() + timeout_s
    cfg = api.test(NAME)
    while not ready(cfg) and time.monotonic() < deadline:
        time.sleep(0.1)  # poll interval
        cfg = api.test(NAME)
    return cfg


def _saved(ss, api):
    ss.editor.save()
    cfg = _stored(api, ready=lambda c: bool(c.get("stream")))
    return cfg, {p["port-id"]: p for p in cfg.get("port", [])}, cfg["stream"][0]


@pytest.mark.hardware_free
@pytest.mark.smoke
def test_t0_ss_create_makes_a_session_strike_draft(ss, api):
    assert api.test(NAME)["feature"] == "session-strike"
    assert ss.editor.step_tab(1).count() == 1 and ss.editor.step_tab(3).count() == 1


@pytest.mark.hardware_free
def test_t0_ss_two_ports_roles_addresses_duration(ss, api):
    """configure_ports + port_network + load_profile: the roles decide
    which port the stream's client and server sides run on."""
    ss.configure_ports({A: "Server", B: "Client"})
    ss.port_network({A: {"ip": "10.10.10.10", "mask": "30"},
                     B: {"ip": "20.20.20.20", "mask": "29", "gateway_ip": "20.20.20.17"}})
    ss.stream_config("HTTP", {"name": "web"})
    ss.load_profile(50)
    assert ss.editor.route() == f"P{B} client ▸ P{A} server"
    cfg, ports, stream = _saved(ss, api)
    assert cfg["duration-sec"] == 50, cfg.get("duration-sec")
    assert (stream["name"], stream["profile"]) == ("web", "http"), stream
    assert (stream["client"]["port-id"], stream["server"]["port-id"]) == (B, A), stream
    assert (ports[A]["host"]["src-ip"], ports[A]["host"]["csubnet"]) == ("10.10.10.10", 30), ports[A]
    assert (ports[B]["host"]["src-ip"], ports[B]["host"]["csubnet"]) == ("20.20.20.20", 29), ports[B]
    assert ports[B]["host"].get("gateway") == "20.20.20.17", ports[B]


@pytest.mark.hardware_free
def test_t0_ss_roles_swap(ss):
    """With two ports on, giving one a role gives the other the opposite."""
    ss.configure_ports({A: "Client", B: "Server"})
    assert (ss.editor.port_role(A), ss.editor.port_role(B)) == ("Client", "Server")
    ss.editor.set_port_role(A, "Server")
    assert (ss.editor.port_role(A), ss.editor.port_role(B)) == ("Server", "Client")


@pytest.mark.hardware_free
def test_t0_ss_single_client_port_targets_an_external_server(ss, api):
    ss.configure_ports({A: "Client"})
    ss.port_network({A: {"ip": "10.10.10.100", "mask": "32"}})
    ss.stream_config("HTTP", {"target_ip": "10.10.10.200", "concurrent": 3})
    ss.load_profile(20)
    assert ss.editor.enabled_ports() == [A]
    assert ss.editor.route() == f"P{A} client ▸ external"
    _, _, stream = _saved(ss, api)
    assert stream["client"]["target-ip"] == "10.10.10.200", stream
    assert stream["client"]["concurrency"] == 3, stream


@pytest.mark.hardware_free
def test_t0_ss_http_options_are_stored(ss, api):
    """Plain and Advanced fields, checkboxes and the method select."""
    ss.configure_ports({A: "Server", B: "Client"})
    ss.stream_config("HTTP", {
        "concurrent": 7, "max_requests": 100, "file_size": 1500, "method": "POST",
        "path": "/upload", "keep_alive": True, "randomize": True,
        "vhosts": 2, "think_ms": 25, "ramp_ms": 500,
    })
    assert not ss.editor.advanced_switch.is_checked(), "configure_stream left Advanced on"
    _, _, stream = _saved(ss, api)
    client = stream["client"]
    expected = {"concurrency": 7, "max-requests": 100, "request-body-size": 1500,
                "http-method": "POST", "target-path": "/upload", "keep-alive": True,
                "randomize-body": True, "virtual-hosts": 2, "think-time-ms": 25, "ramp-up-ms": 500}
    assert {k: client.get(k) for k in expected} == expected, client


@pytest.mark.hardware_free
@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_t0_ss_each_protocol_adds_its_stream(ss, api, protocol):
    """Every protocol's stream is added and its T23 options find their
    fields (tests/t23_session_strike/cases.py)."""
    from tests.t23_session_strike.cases import STREAM_OPTIONS

    ss.configure_ports({A: "Server", B: "Client"})
    ss.stream_config(protocol, STREAM_OPTIONS[protocol])
    assert ss.editor.stream_protocol() == protocol
    for option, value in STREAM_OPTIONS[protocol].items():
        if option not in ("method",):
            expect(ss.editor.field(option)).to_have_value(str(value))
    _, _, stream = _saved(ss, api)
    assert stream["profile"] == protocol.lower(), stream


@pytest.mark.hardware_free
def test_t0_ss_stream_config_replaces_the_stream(ss, api):
    """One stream per testbed: a second stream_config swaps it."""
    ss.configure_ports({A: "Server", B: "Client"})
    ss.stream_config("HTTP")
    expect(ss.editor.add_stream_button()).to_be_disabled()
    ss.stream_config("QUIC", {"name": "q"})
    expect(ss.editor.stream_name()).to_have_value("q")
    _, _, stream = _saved(ss, api)
    assert stream["profile"] == "quic", stream


@pytest.mark.hardware_free
def test_t0_ss_bad_input_fails_before_any_clicking(ss):
    editor: SessionStrikeEditorPage = ss.editor
    with pytest.raises(ValueError, match="one or two ports"):
        ss.configure_ports({})
    with pytest.raises(ValueError, match="one Client and one Server"):
        ss.configure_ports({A: "Client", B: "Client"})
    with pytest.raises(ValueError, match="use one of"):
        editor.add_stream("DNS")
    with pytest.raises(ValueError, match="/25 to /32"):
        editor.set_port_address(A, "10.0.0.1", 24)
    ss.configure_ports({A: "Server", B: "Client"})
    ss.stream_config("QUIC")
    with pytest.raises(ValueError, match="Stream options"):
        editor.configure_stream({"frame_size": 64})          # not an option at all
    with pytest.raises(ValueError, match="has no such field"):
        editor.configure_stream({"method": "GET"})           # QUIC has no method
    with pytest.raises(ValueError, match="has no such field"):
        editor.configure_stream({"target_ip": "10.0.0.9"})   # needs a Client port alone


@pytest.mark.hardware_free
def test_t0_ss_until_stopped_and_back(ss, api):
    ss.configure_ports({A: "Server", B: "Client"})
    ss.stream_config("HTTP")
    ss.load_profile(30)
    ss.editor.set_until_stopped()
    expect(ss.editor.duration_checkbox()).not_to_be_checked()
    ss.editor.set_duration(15)
    cfg, _, _ = _saved(ss, api)
    assert cfg["duration-sec"] == 15, cfg.get("duration-sec")
