"""T22 — every testbed name the matrix files build fits the unit's limit
(settings.MAX_TESTBED_NAME_LEN: a longer name saves but 502s on activate)
and no two cases share one. Catches a too-long prefix before a run does.

Hardware-free: only builds the names.
"""
import pytest

from libraries import settings
from tests.t22_ntg_wan_testbeds import test_t22_clean_path_matrix as clean
from tests.t22_ntg_wan_testbeds import test_t22_delay_10ms_matrix as delay
from tests.t22_ntg_wan_testbeds.matrix import (
    COMBOS,
    CUSTOM_SHORT,
    FRAME_SIZES,
    HOST_COUNTS,
    PROTOCOLS,
    combo_name,
    one_stream_name,
    parse_line_rate,
    parse_streams,
)


@pytest.mark.hardware_free
def test_t22_custom_streams_parse():
    got = parse_streams("UDP:1500, http:1500 ICMP:64,UDP:1500")
    assert [(s["protocol"], s["frame_size"], s["name"]) for s in got] == [
        ("UDP", 1500, "udp-1500-1"), ("HTTP", 1500, "http-1500"), ("ICMP", 64, "icmp-64"),
        ("UDP", 1500, "udp-1500-2")]
    assert all(s["direction"] == "bidirectional" for s in got)


@pytest.mark.hardware_free
@pytest.mark.parametrize("text, message", [
    ("", "empty"), ("UDP", "PROTOCOL:FRAME_SIZE"), ("UDP:big", "PROTOCOL:FRAME_SIZE"),
    ("DNS:512", "protocol is one of"), ("HTTP:128", "142 to 9216"), ("UDP:63", "64 to 9216"),
    ("TCP:64", "74 to 9216"), ("HTTPS:73", "74 to 9216"), ("ICMP:9217", "64 to 9216"),
])
def test_t22_custom_streams_reject_with_a_message(text, message):
    with pytest.raises(ValueError, match=message):
        parse_streams(text)


@pytest.mark.hardware_free
@pytest.mark.parametrize("text, parsed", [
    ("10 Gbps", ("10", "Gbps")), ("2.5gbps", ("2.5", "Gbps")), ("500 Mbps", ("500", "Mbps")),
    (" 800 kbps ", ("800", "Kbps")), ("64Kbps", ("64", "Kbps")),
])
def test_t22_line_rate_units(text, parsed):
    assert parse_line_rate(text) == parsed


@pytest.mark.hardware_free
@pytest.mark.parametrize("text", ["10", "10 Gb", "fast", "0 Mbps", "-1 Gbps", "10 bps", ""])
def test_t22_line_rate_rejects_without_a_unit(text):
    with pytest.raises(ValueError, match="Gbps, Mbps or Kbps"):
        parse_line_rate(text)


@pytest.mark.hardware_free
@pytest.mark.parametrize("module", [clean, delay], ids=lambda m: m.__name__.rsplit(".", 1)[-1])
def test_t22_matrix_testbed_names_fit_and_differ(module):
    names = [one_stream_name(module.PREFIX, p, s, h)
             for p in PROTOCOLS for s in FRAME_SIZES for h in HOST_COUNTS]
    names += [combo_name(module.PREFIX, c, h) for c in COMBOS for h in HOST_COUNTS]
    names += [f"{module.PREFIX}-{CUSTOM_SHORT}-{h}h" for h in HOST_COUNTS if "custom" not in COMBOS]
    too_long = [n for n in names if len(n) > settings.MAX_TESTBED_NAME_LEN]
    assert not too_long, f"over {settings.MAX_TESTBED_NAME_LEN} characters: {too_long}"
    assert len(set(names)) == len(names)
