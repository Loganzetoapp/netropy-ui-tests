"""T22 — the traffic matrix (matrix.py) through the WAN emulator with a
10 ms delay each way: the same cases as test_t22_clean_path_matrix.py
(every protocol at every frame size, 1 stream each way for 100 s, with 1
and 32 hosts per port, and the COMBOS testbeds).

The path ("t22-delay-10ms") delays every frame 10 ms in each direction and
nothing else. Each stream must send and receive frames both ways and lose
none, its average latency must be 10 ms (±0.5 ms: ±5 % or ±0.5 ms,
whichever is larger, as the T15 delay checks), and no frame may arrive
sooner than 10 ms.

Stateful: 76 runs of 100 s through the emulator's bench engine
(settings.WAN_ENGINE), about 5 hours. Pick a subset with -k, e.g.
-k "UDP-1500B" or -k all-1500 (see docs/run-guide.txt, section 10).
"""
import pytest
from playwright.sync_api import Page

from libraries.wan_path_spec import Impairment, WanPathSpec
from tests.t22_ntg_wan_testbeds.matrix import (
    COMBOS,
    HOST_COUNTS,
    check_streams,
    combo_cases,
    combo_name,
    one_stream_cases,
    one_stream_name,
    run,
    stream,
)

PREFIX = "T2D"  # testbed names: "T2D-UDP1500-1h" (15 characters at most)
DELAY_MS = 10
PATH = WanPathSpec("t22-delay-10ms", a_to_b=Impairment(delay_ms=DELAY_MS))  # same both ways


@pytest.mark.stateful
@pytest.mark.parametrize("protocol, frame_size, hosts", one_stream_cases())
def test_t22_delay_10ms_one_stream(page: Page, wan_page: Page, run_metrics, wan_engine_lease,
                                   protocol, frame_size, hosts):
    result = run(page, wan_page, run_metrics, wan_engine_lease,
                 one_stream_name(PREFIX, protocol, frame_size, hosts), hosts,
                 (stream(protocol, frame_size),), PATH)
    check_streams(run_metrics, result, delay_ms=DELAY_MS)


@pytest.mark.stateful
@pytest.mark.parametrize("hosts", HOST_COUNTS, ids=lambda h: f"{h}host")
@pytest.mark.parametrize("combo", combo_cases())
def test_t22_delay_10ms_combo(page: Page, wan_page: Page, run_metrics, wan_engine_lease,
                              combo, hosts):
    result = run(page, wan_page, run_metrics, wan_engine_lease, combo_name(PREFIX, combo, hosts),
                 hosts, COMBOS[combo][1], PATH)
    check_streams(run_metrics, result, delay_ms=DELAY_MS)
