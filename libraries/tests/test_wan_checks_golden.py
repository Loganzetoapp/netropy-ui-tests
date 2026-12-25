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
# Runs with an enforced check on the per-second rates or latency.
READS_SAMPLES = re.compile(r"test_t17_|test_t19_latency_steps|test_t19_outage|wifi-n")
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


def _without(sheet, part):
    """The sheet as if the impaired run had come back without the emulator's
    counters, or the saved run without its per-second samples."""
    bare = copy.deepcopy(sheet)
    last = bare["runs"][-1]
    if part == "samples":
        last["samples"] = []
    else:
        last["wan"] = {k: v for k, v in last["wan"].items() if k == "marks"}
    return bare


@pytest.mark.parametrize("part", ["counters", "samples"])
@each_sheet
def test_a_missing_measurement_fails_every_check_that_reads_it(sheet, part):
    """Not a crash, not a pass, and not a check that quietly isn't there."""
    full = {c["name"]: c for c in wan_golden.replay(sheet) if c["enforced"]}
    bare = {c["name"]: c for c in wan_golden.replay(_without(sheet, part))}
    assert [name for name in full if name not in bare] == []
    affected = [name for name in full if bare[name] != full[name]]
    assert [name for name in affected if bare[name]["ok"]] == []
    # Every run's frame counts need the counters; only these need samples.
    assert bool(affected) == (part == "counters" or READS_SAMPLES.search(sheet["test"]) is not None)


def test_the_checks_load_without_playwright():
    code = "import sys, libraries.wan_checks; print('playwright' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=paths.ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_the_bench_still_offers_what_tests_import_from_it():
    from libraries import wan_bench, wan_checks

    for name in ("WanRun", "MIN_LATENCY_SLACK_MS", "latency_tolerance_ms", "burst_queue_ms",
                 "loss_tolerance_pp", "_growth"):
        assert getattr(wan_bench, name) is getattr(wan_checks, name)
