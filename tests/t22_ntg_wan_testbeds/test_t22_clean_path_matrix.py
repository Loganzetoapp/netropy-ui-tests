"""T22 — the traffic matrix (matrix.py) through the WAN emulator with no
impairment: every protocol at every frame size, one stream each way for
100 s, with 1 and 32 hosts per port, and the COMBOS testbeds (several
streams in one testbed).

The path ("t22-clean") has nothing set but a wide-open access link, so the
emulator must pass every frame: each stream must send and receive frames in
both directions and lose none (latency through the emulator is on the
summary sheet with the rest of the saved run).

Stateful: 76 runs of 100 s through the emulator's bench engine
(settings.WAN_ENGINE), about 5 hours. Pick a subset with -k, e.g.
-k "UDP-1500B" or -k all-1500 (see docs/run-guide.txt, section 9).
"""
import pytest
from playwright.sync_api import Page

from libraries.wan_path_spec import WanPathSpec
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

PREFIX = "T22"
PATH = WanPathSpec("t22-clean")  # no impairment, access link wide open


@pytest.mark.stateful
@pytest.mark.parametrize("protocol, frame_size, hosts", one_stream_cases())
def test_t22_clean_path_one_stream(page: Page, wan_page: Page, run_metrics, wan_engine_lease,
                                   protocol, frame_size, hosts):
    result = run(page, wan_page, run_metrics, wan_engine_lease,
                 one_stream_name(PREFIX, protocol, frame_size, hosts), hosts,
                 (stream(protocol, frame_size),), PATH)
    check_streams(run_metrics, result)


@pytest.mark.stateful
@pytest.mark.parametrize("hosts", HOST_COUNTS, ids=lambda h: f"{h}host")
@pytest.mark.parametrize("combo", combo_cases())
def test_t22_clean_path_combo(page: Page, wan_page: Page, run_metrics, wan_engine_lease,
                              combo, hosts):
    result = run(page, wan_page, run_metrics, wan_engine_lease, combo_name(PREFIX, combo, hosts),
                 hosts, COMBOS[combo][1], PATH)
    check_streams(run_metrics, result)
