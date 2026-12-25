"""The WAN checks against runs recorded on the boxes (wan_golden.py): what
they said about the 2026-12-24 batch then, they still say now."""
import copy
import re
import subprocess
import sys

import pytest

from libraries import paths
from libraries.tests import wan_golden

SHEETS = wan_golden.load()
# Recorded by the bench or the traffic engine, not by a check_* method.
NOT_REPLAYED = re.compile(r"avg TX = configured rate|on the Statistics page|: frames (sent|received)$"
                          r"|: run length$|emulator buffer failures|: loss %$")
each_sheet = pytest.mark.parametrize("sheet", SHEETS, ids=lambda s: s["test"].split("::")[-1])


@each_sheet
def test_a_recorded_run_gets_the_same_checks_as_on_the_box(sheet):
    recorded = {c["name"]: c for c in sheet["checks"]}
    replayed = wan_golden.replay(sheet)
    assert replayed == [recorded.get(c["name"]) for c in replayed]


def test_the_replay_covers_every_check_method_and_leaves_out_only_known_ones():
    replayed = [{c["name"] for c in wan_golden.replay(s)} for s in SHEETS]
    assert (len(SHEETS), sum(map(len, replayed))) == (21, 289)
    left = [c["name"] for s, names in zip(SHEETS, replayed) for c in s["checks"] if c["name"] not in names]
    assert [name for name in left if not NOT_REPLAYED.search(name)] == []


@each_sheet
def test_missing_measurements_fail_the_checks_instead_of_raising(sheet):
    """No counters from the emulator, no per-second samples in the saved
    run: a failed check that says so, not a crash and not a pass."""
    bare = copy.deepcopy(sheet)
    last = bare["runs"][-1]
    last.update(wan={k: v for k, v in last["wan"].items() if k == "marks"}, samples=[])
    assert [c for c in wan_golden.replay(bare) if c["enforced"] and not c["ok"]]


def test_the_checks_load_without_playwright():
    code = "import sys, libraries.wan_checks; print('playwright' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=paths.ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_the_bench_still_offers_what_tests_import_from_it():
    from libraries import wan_bench, wan_checks

    for name in ("WanRun", "MIN_LATENCY_SLACK_MS", "latency_tolerance_ms", "burst_queue_ms",
                 "loss_tolerance_pp", "_growth"):
        assert getattr(wan_bench, name) is getattr(wan_checks, name)
