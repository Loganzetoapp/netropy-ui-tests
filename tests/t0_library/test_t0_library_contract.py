"""T0 — library self-tests: every libraries/ method that drives the editor runs
once against the real UI, so a UI change shows up here as "library: X
broken" instead of as 30 unrelated stateful failures.

Hardware-free: each test builds a draft testbed on two ports (A, B) and never
starts it (a draft reserves nothing), then checks what the unit stored
through the Controller's read-only /tests API. Run these first.
"""
import time

import pytest
from playwright.sync_api import Page, expect

from libraries import (
    CreateTestbedPage,
    DashboardPage,
    PortSpec,
    StreamSpec,
    TestbedEditorPage,
    TestbedSpec,
    TrafficEngine,
    settings,
)
from libraries.errors import PortsBusyError, PortsMissingError
from libraries.testbed_spec import parse_direction
from ntg_api import NtgApi

NAME = "T0-Lib-Draft"
# The two ports the self-tests build drafts on (a draft reserves nothing):
# settings.DRAFT_PORTS, Ports 1/2 unless NTG_DRAFT_PORTS says otherwise.
A, B = settings.DRAFT_PORTS


@pytest.fixture
def api():
    return NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS)


@pytest.fixture
def draft(dashboard: Page):
    board = DashboardPage(dashboard)
    board.remove_testbed(NAME)
    yield NAME
    board.remove_testbed(NAME)


def _stored(api, name, ready=lambda cfg: bool(cfg.get("port")), timeout_s=5):
    """The Controller's stored config once `ready(cfg)` holds, or as it
    stands after `timeout_s`. It can return the old config for ~0.1 s
    after Save's PUT has already answered 200 (probe 2026-10-16), so a
    read straight after save() polls, like a web-first assertion."""
    deadline = time.monotonic() + timeout_s
    cfg = api.test(name)
    while not ready(cfg) and time.monotonic() < deadline:
        time.sleep(0.1)  # poll interval
        cfg = api.test(name)
    ports = {p["port-id"]: p for p in cfg.get("port", [])}
    return cfg, ports


@pytest.mark.hardware_free
@pytest.mark.smoke
def test_t0_dashboard_create_and_remove_testbed(dashboard: Page, draft):
    board = DashboardPage(dashboard)
    tile = board.create_testbed(draft)
    expect(tile).to_have_count(1)
    board.remove_testbed(draft)
    expect(board.testbed_entry(draft)).to_have_count(0)


@pytest.mark.hardware_free
def test_t0_a_port_the_unit_lacks_is_reported_not_timed_out():
    """A test written for ports this unit doesn't have is skipped with the
    reason (PortsMissingError is a PortsBusyError), before any clicking."""
    with pytest.raises(PortsMissingError, match="This unit has no Port 99"):
        DashboardPage.port_holders((A, 99))
    assert issubclass(PortsMissingError, PortsBusyError)


@pytest.mark.hardware_free
def test_t0_create_testbed_rejects_names_over_15_chars(dashboard: Page):
    with pytest.raises(AssertionError, match="over 15 chars"):
        DashboardPage(dashboard).create_testbed("T0-name-way-too-long")


@pytest.mark.hardware_free
def test_t0_editor_ports_step_rate(dashboard: Page, draft, api):
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B], rate=500, unit="Mbps")
    ed.add_stream("UDP")
    ed.set_duration(5)
    ed.save()
    _, ports = _stored(api, draft)
    assert sorted(ports) == [A, B], ports
    assert ports[A].get("rate-mbps") == 500, ports[A]


def _sends(stream) -> list:
    """A stored stream's sending directions, as (from port, to port)."""
    return sorted((d["port-id"], d["peer-port-id"]) for d in stream.get("direction", []))


@pytest.mark.hardware_free
def test_t0_editor_stream_direction(dashboard: Page, draft, api):
    """5.0.15 sets direction per stream: "1->2" and "2->1" store one
    sending direction each, "bidirectional" both."""
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B])
    ed.add_stream("UDP", quantity=3, name="dir")
    ed.set_stream_direction(0, f"{A}->{B}")
    ed.set_stream_direction(1, f"{B}->{A}")
    ed.set_stream_direction(2, "bidirectional")
    ed.set_duration(5)
    ed.save()
    cfg, _ = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) == 3
                     and len(c["stream"][0].get("direction", [])) == 1)
    sends = {s["name"]: _sends(s) for s in cfg["stream"]}
    assert sends == {"dir-1": [(A, B)], "dir-2": [(B, A)], "dir-3": [(A, B), (B, A)]}, sends


@pytest.mark.hardware_free
def test_t0_editor_add_stream_route(dashboard: Page, draft, api):
    """add_stream's own route: `source` / `destination` pick the ports and
    `both_ways=False` makes the new streams one way, source to destination."""
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B])
    ed.add_stream("UDP", name="back", source=B, destination=A, both_ways=False)
    ed.add_stream("TCP", name="both", source=A, destination=B, both_ways=True)
    ed.set_duration(5)
    ed.save()
    cfg, _ = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) == 2)
    sends = {s["name"]: _sends(s) for s in cfg["stream"]}
    assert sends == {"back": [(B, A)], "both": [(A, B), (B, A)]}, sends


@pytest.mark.hardware_free
def test_t0_facade_host_count(dashboard: Page, draft, api):
    """network_config's "hosts": every stream direction stores that many
    consecutive addresses ("addressing" count, 5.0.16)."""
    tb = CreateTestbedPage(dashboard)
    tb.create_testbed(draft)
    tb.edit_testbed(draft)
    tb.port_config((A, B))
    tb.network_config((A, B), {A: {"ip": "10.0.0.1", "mask": "25", "hosts": 32},
                               B: {"ip": "10.0.0.65", "mask": "25", "hosts": 32}})
    tb.stream_config(("UDP",))
    tb.load_profile_config(5)
    tb.editor.save()
    cfg, _ = _stored(api, draft, ready=lambda c: bool(c.get("stream")))
    counts = [d.get("addressing", {}).get("count") for d in cfg["stream"][0]["direction"]]
    assert counts == [32, 32], cfg["stream"][0]["direction"]


@pytest.mark.hardware_free
def test_t0_facade_frame_size_per_protocol(dashboard: Page, draft, api):
    """Each stream_config call sets its own rows' frame sizes (a second call
    doesn't renumber from row 1), and a size the editor rejects raises with
    its message: HTTP's frames carry a GET, so its minimum is 74 (5.0.16)."""
    tb = CreateTestbedPage(dashboard)
    tb.create_testbed(draft)
    tb.edit_testbed(draft)
    tb.port_config((A, B))
    tb.stream_config(({"protocol": "HTTPS", "name": "s", "frame_size": 64},))
    tb.stream_config(({"protocol": "TCP", "name": "t", "frame_size": 1500},))
    with pytest.raises(ValueError, match="74 to 9216"):
        tb.stream_config(({"protocol": "HTTP", "name": "h", "frame_size": 64},))
    tb.editor.set_stream_frame_size(2, 74)
    tb.load_profile_config(5)
    tb.editor.save()
    cfg, _ = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) == 3)
    assert {s["name"]: s["frame-size"] for s in cfg["stream"]} == {"s": 64, "t": 1500, "h": 74}


@pytest.mark.hardware_free
def test_t0_parse_direction():
    assert parse_direction("bidirectional") is None
    assert parse_direction("1->2") == (1, 2)
    assert parse_direction(" 4 -> 3 ") == (4, 3)
    for bad in ("tx only", "1->1", "1-2", ""):
        with pytest.raises(ValueError, match="stream direction"):
            parse_direction(bad)
    with pytest.raises(ValueError):
        StreamSpec("UDP", direction="rx only")


@pytest.mark.hardware_free
def test_t0_facade_port_config_rejects_port_direction(dashboard: Page):
    """Old scripts' per-port "tx only" fails before any clicking, pointing
    at the stream's "direction"."""
    with pytest.raises(ValueError, match="per stream"):
        CreateTestbedPage(dashboard).port_config((A, B), {A: "tx only", B: "rx only"})


@pytest.mark.hardware_free
def test_t0_editor_full_spec_is_stored(dashboard: Page, draft, api):
    """TrafficEngine.configure(): every field of a TestbedSpec lands in the
    stored config."""
    spec = TestbedSpec(
        ports={
            A: PortSpec(rate=1, ip="10.20.0.1", cidr=29),
            B: PortSpec(rate=1, ip="10.20.0.2", cidr=29),
        },
        streams=[StreamSpec("UDP", frame_size=512), StreamSpec("TCP", quantity=2)],
        frame_size=1024,
        ramp=(2, 6, 2),
    )
    board, engine = DashboardPage(dashboard), TrafficEngine(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    engine.configure(spec)
    engine.editor.save()
    cfg, ports = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) == 3)
    assert len(cfg.get("stream", [])) == 3, cfg.get("stream")
    assert ports[A].get("rate-mbps") == 1000, ports[A]
    text = repr(cfg)
    for expected in ("10.20.0.1", "10.20.0.2", "512", "1024"):
        assert expected in text, f"{expected} not in stored config: {text[:800]}"


@pytest.mark.hardware_free
def test_t0_editor_ipv6_hosts_make_ipv6_streams(dashboard: Page, draft, api):
    """An IPv6 PortSpec address reaches the stored hosts, and the stream
    between them is stored as IPv6 (between IPv4 hosts it would be IPv4)."""
    spec = TestbedSpec(ports={A: PortSpec(ip="2001:db8:5::1", cidr=64), B: PortSpec(ip="2001:db8:5::2", cidr=64)},
                       streams=[StreamSpec("UDP (IPv6)")], frame_size=128, duration_s=5)
    board, engine = DashboardPage(dashboard), TrafficEngine(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    engine.configure(spec)
    stack = engine.editor.open_protocol_stack(0)
    assert engine.editor.stack_layers(stack) == ["Eth", "IPv6", "UDP", "Payload"]
    engine.editor.close_protocol_stack(stack)
    engine.editor.save()
    cfg, ports = _stored(api, draft, ready=lambda c: c.get("stream"))
    assert [ports[p]["virtual-host"][0]["src-ip"] for p in (A, B)] == ["2001:db8:5::1", "2001:db8:5::2"]
    assert "'ipv6'" in repr(cfg["stream"]) and "'ipv4'" not in repr(cfg["stream"]), cfg["stream"]


@pytest.mark.hardware_free
def test_t0_editor_bulk_edit_is_stored(dashboard: Page, draft, api):
    """edit_all_streams(): the Controller stores the new frame size, load and
    direction for every stream."""
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B])
    ed.add_stream("UDP", quantity=2)
    ed.set_duration(5)
    ed.edit_all_streams(frame_size=640, load_pct=30, direction="Left sends")
    ed.save()
    cfg, _ = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) == 2)
    assert [s["frame-size"] for s in cfg["stream"]] == [640, 640]
    assert [[d["port-id"] for d in s["direction"]] for s in cfg["stream"]] == [[A], [A]], cfg["stream"]
    assert ed.stream_share("udp-1", "A").input_value() == "30"


@pytest.mark.hardware_free
def test_t0_editor_load_profile_toggle_and_ramp(dashboard: Page, draft):
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B])
    ed.add_stream("UDP")
    ed.set_ramp(3, 10, 3)            # asserts "= 16s" itself
    ed.set_load_profile_enabled(False)
    ed.set_duration(7)               # 0 / 7 / 0
    # A complete draft can start, unless someone else holds its ports: then
    # the editor keeps Start off ("can't activate until it is free", 5.0.16).
    if not board.port_holders((A, B)):
        expect(ed.start_button).to_be_enabled()


@pytest.mark.hardware_free
def test_t0_editor_gateway_next_hop(dashboard: Page, draft, api):
    board, ed = DashboardPage(dashboard), TestbedEditorPage(dashboard)
    board.create_testbed(draft)
    board.open_editor(draft)
    ed.enable_ports([A, B])
    ed.set_port_address(A, "30.20.20.2", 30, dst_ip="40.0.0.12", gateway_ip="30.20.20.1")
    ed.set_port_address(B, "40.0.0.12", 29, dst_ip="30.20.20.2", gateway_ip="40.0.0.9")
    ed.add_stream("UDP")
    ed.set_duration(5)
    ed.save()
    text = repr(_stored(api, draft, ready=lambda c: "40.0.0.9" in repr(c))[0])
    assert "30.20.20.1" in text and "40.0.0.9" in text, text[:800]


@pytest.mark.hardware_free
def test_t0_speaker1_facade_builds_their_config(dashboard: Page, draft, api):
    """Speaker 1's script shape (pages.zip test_tcp_udp_1500) up to, not
    including, start_test()."""
    tb = CreateTestbedPage(dashboard)
    ports = (A, B)
    tb.create_testbed(draft, ports)
    tb.ensure_ports_reserved(ports)
    tb.edit_testbed(draft)
    tb.port_config(ports, {A: "bidirectional", B: "bidirectional"})
    tb.port_line_rate_config(ports, {A: "1", B: "1"})
    tb.network_config(ports, {
        A: {"ip": "30.20.20.2", "mask": "30", "destination_ip": "40.0.0.12"},
        B: {"ip": "40.0.0.12", "mask": "29", "destination_ip": "30.20.20.2"},
    })
    tb.stream_config((
        {"protocol": "TCP", "name": "tcp-stream", "frame_size": 1500},
        {"protocol": "UDP", "name": "udp-stream", "frame_size": 1500},
    ))
    tb.load_profile_config(10)
    tb.editor.save()
    cfg, _ = _stored(api, draft, ready=lambda c: len(c.get("stream", [])) >= 2)
    names = [s.get("name") for s in cfg.get("stream", [])]
    assert any("tcp-stream" in str(n) for n in names) and any("udp-stream" in str(n) for n in names), names


@pytest.mark.hardware_free
def test_t0_port_holders_reads_ownership(dashboard: Page):
    """Every reserved port is reported busy unless it is held by the
    caller's own testbed, even when the Controller marks it `mine` (the
    login is shared, so `mine` can be someone else's run)."""
    api = NtgApi(settings.NTG_URL, settings.NTG_USER, settings.NTG_PASS)
    ports = api.ports()  # the unit's own ports: units have 2 to 8
    reserved = {p["port-id"]: p.get("test-name") for p in ports if p.get("reserved")}
    busy = DashboardPage(dashboard).port_holders([p["port-id"] for p in ports])
    assert set(busy) == set(reserved), (busy, reserved)
    for port, holder in reserved.items():
        if holder:
            assert port not in DashboardPage.port_holders([port], own_testbed=holder), (port, holder)
