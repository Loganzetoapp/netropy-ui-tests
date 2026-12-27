"""The T22 traffic matrix, shared by every path it runs through (no
impairment, 10 ms delay, ...): every protocol (UDP, TCP, HTTP, HTTPS, ICMP)
at every frame size (64, 128, 256, 512, 1024, 1280, 1500 B), at LINE_RATE
(Gbps, Mbps or Kbps), one stream each way for 100 s, with 1 host and with 32 hosts per port; and several
streams in one testbed (COMBOS). A test file picks a path and its checks:

    @pytest.mark.parametrize("protocol, frame_size, hosts", one_stream_cases())
    def test_...(page, wan_page, run_metrics, wan_engine_lease, protocol, frame_size, hosts):
        result = run(page, wan_page, run_metrics, wan_engine_lease,
                     one_stream_name(PREFIX, protocol, frame_size, hosts), hosts,
                     (stream(protocol, frame_size),), PATH)
        check_streams(run_metrics, result)

Case ids are the same in every file ("UDP-1500B-1host", "all-1500-32host"),
so -k and the dashboard's Cases filter work the same way everywhere.

NTG side: LoginPage + CreateTestbedPage. WAN side: WanPreflight (NTG healthy,
ports free, links up, the bench engine idle, else skip), then
WanEmulatorPage.applied(), which always puts the engine back to Emulation off +
Bypass and deletes the path.

TCP and HTTPS at 64 B and HTTP at 64 and 128 B are skipped: 5.0.35 refuses to start
them (T14 checks that). TCP and HTTPS need 74 B: 54 B of headers, the NTG's 16 B latency
signature and the 4 B FCS. HTTP frames also carry a 68 B GET: 142 B.
"""
import os
import re

import pytest

from libraries import CreateTestbedPage, LoginPage, PortSpec, TestbedSpec, settings
from libraries.wan_bench import MIN_LATENCY_SLACK_MS, latency_tolerance_ms
from libraries.wan_emulator_page import WanEmulatorPage
from libraries.wan_preflight import WanPreflight
from wan_api import WanApi

PORT_A, PORT_B = PORTS = settings.WAN_NTG_PORTS  # cabled through the emulator

# Every port's line rate: a number and Gbps, Mbps or Kbps, e.g. "10 Gbps",
# "500 Mbps", "800 Kbps". Change it here, or for one run without editing:
#     T22_LINE_RATE="1 Gbps" pytest tests/t22_ntg_wan_testbeds/... -m stateful
LINE_RATE = os.environ.get("T22_LINE_RATE") or "1 Gbps"
TEST_DURATION = 100  # seconds


def parse_line_rate(text):
    """"10 Gbps" -> ("10", "Gbps"): the number as typed into the port's
    Bandwidth field and its unit. ValueError for anything else."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([GMK])bps\s*", text or "", re.IGNORECASE)
    if not m or float(m.group(1)) <= 0:
        raise ValueError(f"line rate {text!r}: give a number and Gbps, Mbps or Kbps, e.g. '10 Gbps'")
    return m.group(1), f"{m.group(2).upper()}bps"


LINE_RATE_VALUE, LINE_RATE_UNIT = parse_line_rate(LINE_RATE)
PORT_LINE_RATES = {PORT_A: LINE_RATE_VALUE, PORT_B: LINE_RATE_VALUE}

PROTOCOLS = ("UDP", "TCP", "HTTP", "HTTPS", "ICMP")
FRAME_SIZES = (64, 128, 256, 512, 1024, 1280, 1500)
HOST_COUNTS = (1, 32)
MIN_FRAME_SIZE = {"TCP": 74, "HTTPS": 74, "HTTP": 142}  # below it, 5.0.35 refuses the testbed


def stream(protocol, size):
    return {"protocol": protocol, "name": f"{protocol.lower()}-{size}", "frame_size": size,
            "direction": "bidirectional"}


# Several streams in one testbed: {id: (short name for the testbed, streams)}.
# Add a combination here and run it with -k "<id>" in any T22 matrix file.
# The NTG shares each port's rate evenly between the streams ("Auto" load).
COMBOS = {
    # every protocol, each at its own frame size
    "mixed": ("Mix", tuple(stream(p, s) for p, s in
                           zip(PROTOCOLS, (64, 256, 512, 1024, 1500)))),
    # every protocol at 1500 B
    "all-1500": ("All1500", tuple(stream(p, 1500) for p in PROTOCOLS)),
    # every protocol at every frame size: 31 streams (see MIN_FRAME_SIZE)
    "all-sizes": ("AllSz", tuple(stream(p, s) for p in PROTOCOLS for s in FRAME_SIZES
                                 if s >= MIN_FRAME_SIZE.get(p, 0))),
}

# Any streams in one testbed, from the command line, no editing:
#     T22_STREAMS="UDP:1500,HTTP:1500" pytest tests/t22_ntg_wan_testbeds/... -m stateful -k custom
# Without T22_STREAMS the "custom" case is skipped.
CUSTOM, CUSTOM_SHORT = "custom", "Custom"
MIN_ANY_FRAME, MAX_FRAME = 64, 9216  # the editor's frame-size range (5.0.16)


def parse_streams(text):
    """"UDP:1500, HTTP:1500" -> those streams (both ways), for one testbed.
    Each item is PROTOCOL:FRAME_SIZE; repeats are fine (they're numbered,
    since results are per stream name). ValueError naming the bad item."""
    items = [i for i in re.split(r"[,\s]+", text or "") if i]
    if not items:
        raise ValueError('T22_STREAMS is empty: list streams like "UDP:1500,HTTP:1500"')
    streams = []
    for item in items:
        m = re.fullmatch(r"([A-Za-z]+):(\d+)", item)
        if not m:
            raise ValueError(f"T22_STREAMS item {item!r}: write PROTOCOL:FRAME_SIZE, e.g. UDP:1500")
        protocol, size = m.group(1).upper(), int(m.group(2))
        if protocol not in PROTOCOLS:
            raise ValueError(f"T22_STREAMS item {item!r}: protocol is one of {', '.join(PROTOCOLS)}")
        low = max(MIN_ANY_FRAME, MIN_FRAME_SIZE.get(protocol, 0))
        if not low <= size <= MAX_FRAME:
            raise ValueError(f"T22_STREAMS item {item!r}: {protocol} frames are {low} to {MAX_FRAME} B")
        streams.append(stream(protocol, size))
    names = [s["name"] for s in streams]
    for i, s in enumerate(streams):
        if names.count(names[i]) > 1:
            s["name"] = f"{names[i]}-{names[:i + 1].count(names[i])}"
    return tuple(streams)


if os.environ.get("T22_STREAMS"):
    COMBOS[CUSTOM] = (CUSTOM_SHORT, parse_streams(os.environ["T22_STREAMS"]))


def combo_cases():
    """Every COMBOS id, plus "custom": skipped unless T22_STREAMS is set."""
    for combo in COMBOS:
        yield pytest.param(combo, id=combo)
    if CUSTOM not in COMBOS:
        yield pytest.param(CUSTOM, id=CUSTOM, marks=pytest.mark.skip(
            reason='set T22_STREAMS for it, e.g. T22_STREAMS="UDP:1500,HTTP:1500"'))
# Testbed names must fit settings.MAX_TESTBED_NAME_LEN (15; longer ones save but 502 on
# activate): "T2D-HTS1500-32h". test_t22_matrix_names.py checks every one.
SHORT = {"UDP": "UDP", "TCP": "TCP", "HTTP": "HTP", "HTTPS": "HTS", "ICMP": "ICM"}

# What pre-flight checks the ports against.
PREFLIGHT_SPEC = TestbedSpec(ports={p: PortSpec(rate=float(LINE_RATE_VALUE), unit=LINE_RATE_UNIT)
                                    for p in PORTS}, streams=[],
                             duration_s=TEST_DURATION)


def one_stream_cases():
    for protocol in PROTOCOLS:
        for size in FRAME_SIZES:
            for hosts in HOST_COUNTS:
                marks = []
                if size < MIN_FRAME_SIZE.get(protocol, 0):
                    marks = [pytest.mark.skip(
                        reason=f"{protocol} frames are at least {MIN_FRAME_SIZE[protocol]} B "
                               "(T14 checks that less is refused)")]
                yield pytest.param(protocol, size, hosts, marks=marks,
                                   id=f"{protocol}-{size}B-{hosts}host")


def one_stream_name(prefix, protocol, frame_size, hosts):
    return f"{prefix}-{SHORT[protocol]}{frame_size}-{hosts}h"


def combo_name(prefix, combo, hosts):
    return f"{prefix}-{COMBOS[combo][0]}-{hosts}h"


def networks(hosts):
    """Both ports' hosts in one /25: A from .1, B from .65 (room for 32 each)."""
    return {PORT_A: {"ip": "10.0.0.1", "mask": "25", "hosts": hosts},
            PORT_B: {"ip": "10.0.0.65", "mask": "25", "hosts": hosts}}


def run(page, wan_page, run_metrics, wan_engine_lease, name, hosts, streams, path):
    """Build `name` with `streams` (both ways) and `hosts` per port, run it
    for TEST_DURATION through `path`, and return the result (verdict not yet
    asserted). The testbed is always deleted."""
    LoginPage(page).login()
    emulator = WanEmulatorPage(wan_page)
    wan_api = WanApi(settings.WAN_URL, settings.WAN_USER, settings.WAN_PASS)
    WanPreflight(emulator, wan_api, run_metrics, wan_engine_lease).run(name, PREFLIGHT_SPEC)
    run_metrics.set_impairment(path.describe(emulator.ENGINE_INDEX))

    create_testbed_page = CreateTestbedPage(page, metrics=run_metrics)
    try:
        create_testbed_page.create_testbed(name, PORTS)
        create_testbed_page.ensure_ports_reserved(PORTS)
        create_testbed_page.edit_testbed(name)
        create_testbed_page.port_config(PORTS)
        create_testbed_page.port_line_rate_config(PORTS, PORT_LINE_RATES, unit=LINE_RATE_UNIT)
        create_testbed_page.network_config(PORTS, networks(hosts))
        create_testbed_page.stream_config(streams)
        create_testbed_page.load_profile_config(TEST_DURATION)
        with emulator.applied(path):
            return create_testbed_page.start_test(TEST_DURATION, assert_pass=False)
    finally:
        create_testbed_page.cleanup_testbed(name, PORTS)


def check_streams(run_metrics, result, delay_ms=0):
    """Every stream sent and received frames each way and lost none. With
    `delay_ms`, each direction's average latency is the delay (±5 % or
    ±0.5 ms, whichever is larger, as the T15 delay checks) and no frame
    arrived sooner than it."""
    for flow in result.ntg["flow"]:
        for d in flow["direction"]:
            label = f"{flow['name']} {d['from-port']}→{d['to-port']}"
            run_metrics.at_least(f"{label} frames sent", minimum=1, measured=d["tx-frames"],
                                 unit="frames")
            run_metrics.at_least(f"{label} frames received", minimum=1, measured=d["rx-frames"],
                                 unit="frames")
            run_metrics.check(f"{label} loss %", expected=0.0, measured=d["loss-pct"],
                              tolerance=0.01, unit="%")
            if delay_ms:
                # The saved run's latencies are in µs.
                run_metrics.check(f"{label} avg latency = path delay", expected=delay_ms,
                                  measured=round(d["avg-latency"] / 1000, 3),
                                  tolerance=latency_tolerance_ms(delay_ms), unit="ms")
                run_metrics.at_least(f"{label} min latency", minimum=delay_ms - MIN_LATENCY_SLACK_MS,
                                     measured=round(d["min-latency"] / 1000, 3), unit="ms")
    result.assert_passed()
