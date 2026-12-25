"""The editor calls behind the two ways to configure a testbed: a
TestbedSpec through TrafficEngine.configure(), and the CreateTestbedPage
script style. Same testbed both ways: two UDP streams of 64 B and one TCP
stream that only Port 1 sends."""
import inspect
from unittest.mock import MagicMock

import pytest

from libraries.create_TE_testbed_page import CreateTestbedPage
from libraries.testbed_editor_page import TestbedEditorPage
from libraries.testbed_spec import PortSpec, StreamSpec, TestbedSpec
from libraries.traffic_engine import TrafficEngine


class RecordingEditor:
    """Records each action as (method, *args, kwargs if any). Only takes
    calls the real TestbedEditorPage would accept."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        signature = inspect.signature(getattr(TestbedEditorPage, name))

        def record(*args, **kwargs):
            signature.bind(self, *args, **kwargs)
            self.calls.append((name, *args, kwargs) if kwargs else (name, *args))

        return record

    def stream_rows(self):
        rows = MagicMock()
        rows.count.return_value = sum(call[-1]["quantity"] for call in self.calls if call[0] == "add_stream")
        return rows


PORTS = [("open_step", 1), ("set_port_enabled", 1, True), ("set_port_enabled", 2, True),
         ("set_line_rate", 1, 1, "Gbps"), ("set_line_rate", 2, 1, "Gbps"),
         ("set_port_address", 1, "10.0.0.1", 25, {"gateway_ip": None}), ("set_host_count", 1, 32),
         ("set_port_address", 2, "10.0.0.2", 25, {"gateway_ip": None})]
UDP = ("add_stream", "UDP", {"quantity": 2, "name": None})
TCP = ("add_stream", "TCP", {"quantity": 1, "name": None})
SIZES = [("set_stream_frame_size", 0, 64), ("set_stream_frame_size", 1, 64)]
ONE_WAY = ("set_stream_direction", 2, "1->2")
STREAMS = [("open_step", 3), UDP, TCP, *SIZES, ONE_WAY]


def spec(destination=None) -> TestbedSpec:
    return TestbedSpec(
        ports={1: PortSpec(rate=1, ip="10.0.0.1", cidr=25, hosts=32, dst_ip=destination),
               2: PortSpec(rate=1, ip="10.0.0.2", cidr=25)},
        streams=[StreamSpec("UDP", frame_size=64, quantity=2), StreamSpec("TCP", direction="1->2")],
        ramp=(2, 20, 2),
    )


def networks(destination=None) -> dict:
    return {1: {"ip": "10.0.0.1", "mask": 25, "hosts": 32, "destination_ip": destination},
            2: {"ip": "10.0.0.2", "mask": 25}}


def engine() -> TrafficEngine:
    traffic_engine = TrafficEngine(MagicMock())
    traffic_engine.editor = RecordingEditor()
    return traffic_engine


def facade() -> CreateTestbedPage:
    testbed_page = CreateTestbedPage(MagicMock())
    testbed_page.editor = testbed_page.engine.editor = RecordingEditor()
    return testbed_page


def test_the_engine_configures_a_spec():
    te = engine()
    te.configure(spec())
    assert te.editor.calls == PORTS + STREAMS + [("set_ramp", 2, 20, 2)]


def test_the_facade_configures_the_same_testbed():
    tb = facade()
    tb.port_config((1, 2))
    tb.port_line_rate_config((1, 2), {1: 1, 2: 1})
    tb.network_config((1, 2), networks())
    tb.stream_config(({"protocol": "UDP", "frame_size": 64, "quantity": 2},
                      {"protocol": "TCP", "direction": "1->2"}))
    tb.load_profile_config(10)
    assert tb.editor.calls == PORTS + STREAMS + [("set_duration", 10)]


def test_a_second_stream_config_leaves_the_first_streams_alone():
    tb = facade()
    tb.stream_config(({"protocol": "UDP", "frame_size": 64},))
    tb.stream_config(({"protocol": "TCP", "frame_size": 1500},))
    assert tb.editor.calls[-1] == ("set_stream_frame_size", 1, 1500)


@pytest.mark.parametrize("bad", ["10.9.9.9", "10.0.0.1"])  # nobody's, and Port 1's own
def test_a_destination_must_be_another_ports_ip(bad):
    """Refused before any address is typed, with the same error both ways."""
    tb, te = facade(), engine()
    with pytest.raises(ValueError, match=f"Port 1: destination {bad} is no other port's IP"):
        tb.network_config((1, 2), networks(destination=bad))
    assert tb.editor.calls == []
    with pytest.raises(ValueError, match=f"Port 1: destination {bad} is no other port's IP"):
        te.configure(spec(destination=bad))
    assert "set_port_address" not in [call[0] for call in te.editor.calls]


def test_a_bad_destination_on_the_last_port_is_refused_before_any_address_is_typed():
    tb = facade()
    config = networks()
    config[2]["destination_ip"] = "10.9.9.9"
    with pytest.raises(ValueError, match="Port 2"):
        tb.network_config((1, 2), config)
    te = engine()
    with pytest.raises(ValueError, match="Port 2"):
        te.set_addresses({1: PortSpec(ip="10.0.0.1", cidr=25), 2: PortSpec(ip="10.0.0.2", cidr=25, dst_ip="10.9.9.9")})
    assert tb.editor.calls == te.editor.calls == []


def test_the_other_ports_ip_is_accepted_as_destination():
    tb = facade()
    tb.network_config((1, 2), networks(destination="10.0.0.2"))
    assert tb.editor.calls == PORTS[5:]
