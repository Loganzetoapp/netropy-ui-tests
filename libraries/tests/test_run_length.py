"""How long a run really sent. Its row, and the saved `duration-sec` and
`stages`, repeat what was configured even when it was cut short; only the
summary's `duration` is measured (5.0.35, 2026-12-26: 7.0 for a 2/20/2 run
stopped after 7 s, 25.0 for a whole one)."""
import pytest

from libraries.traffic_engine import RunResult


def _run(measured, configured=20.0):
    return RunResult("T10-Edit", "no rules", "#1 0:00:24 No rules",
                     {"duration-sec": configured, "summary": {"duration": measured}})


def test_a_whole_run():
    _run(25.0).assert_full_length(24)


@pytest.mark.parametrize("measured", [7.0, 0, None])
def test_a_run_cut_short(measured):
    with pytest.raises(AssertionError, match=rf"T10-Edit: sent for {measured} s of 24 s"):
        _run(measured).assert_full_length(24)


def test_a_run_that_went_on_too_long():
    with pytest.raises(AssertionError, match="40.0 s of 24 s"):
        _run(40.0).assert_full_length(24)
