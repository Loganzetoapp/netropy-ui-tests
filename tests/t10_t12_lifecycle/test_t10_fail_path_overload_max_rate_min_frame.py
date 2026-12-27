"""T10 — FAIL path: a run that breaks its rule is reported as failed.

Every other lifecycle test proves the PASS path. These prove the NTG can also
say "fail", and only when it should.

Since 5.0.34 a run is judged by its rules ("Test Evaluation"); with none on, it
reads "no rules". So a sure FAIL no longer needs traffic that breaks: a rule
the run can't meet gives one (two 1 Gbps ports can't receive 5 Gbps).

The second test is this file's original one: both ports at full line rate with
64-byte frames, the most frames a second the box can be asked for. Up to 5.0.16
it expected loss, which never came (nor with a wrong destination IP or MAC:
the ports count whatever arrives). Whether the box loses frames there is the
hardware's business; the verdict has to match the loss it measured, whichever
way that goes. The measured loss is on the summary sheet.

If a port drops its link during the overload, stop and treat it as a hardware
finding; don't retry blindly.

Stateful: generates real traffic, at the highest rate and frame rate there is.
"""
import pytest

from libraries import PortSpec, StreamSpec, TestbedSpec, settings

# The NTG port pair this runs on (.env NTG_TRAFFIC_PORTS; .135 has only Ports 1/2).
A, B = settings.TRAFFIC_PORTS

RULE_NAME, OVERLOAD_NAME = "T10-FailRule", "T10-FailPath"
RULE_SPEC = TestbedSpec(ports={A: PortSpec(rate=1), B: PortSpec(rate=1)},
                        streams=[StreamSpec("UDP")], ramp=(2, 10, 2))
# No rate given: each port's own maximum.
OVERLOAD_SPEC = TestbedSpec(ports={A: PortSpec(), B: PortSpec()},
                            streams=[StreamSpec("UDP")], frame_size=64, ramp=(2, 20, 2))


@pytest.mark.stateful
def test_t10_a_run_that_breaks_its_rule_is_failed(traffic_engine):
    runs = traffic_engine.runs
    traffic_engine.run(RULE_NAME, RULE_SPEC).assert_passed()
    for least_gbps, verdict in ((5, "fail"), (0.5, "pass")):
        runs.judge_run(1, metric="Received rate", op="at least", value=least_gbps, unit="Gbps")
        assert runs.verdict_once(runs.run_row(1), verdict) == verdict, (
            f"received at least {least_gbps} Gbps: {runs.run_row(1).inner_text()!r}")


@pytest.mark.stateful
def test_t10_overload_verdict_matches_the_measured_loss(traffic_engine):
    runs = traffic_engine.runs
    traffic_engine.create(OVERLOAD_NAME, OVERLOAD_SPEC)
    traffic_engine.start(OVERLOAD_NAME)
    row = runs.wait_for_run_to_finish(1)
    result = traffic_engine.result(OVERLOAD_NAME, row, expected_seconds=OVERLOAD_SPEC.run_seconds, expect_loss=True)
    lost_pct = result.ntg["summary"]["loss-pct"]
    expected = "fail" if lost_pct > 0 else "pass"
    runs.set_pass_criteria(1, max_loss_pct=0)
    assert runs.verdict_once(row, expected) == expected, f"{lost_pct} % lost: {row.inner_text()!r}"
