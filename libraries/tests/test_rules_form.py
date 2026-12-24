"""Reading a saved run's pass/fail rules as the Controller stores them
(NTG 5.0.35, seen 2026-12-24 on T22 runs: `criteria` = {"rule": [...],
"result": [...]}; a new testbed has rule r1, average latency, off)."""
from libraries.rules_form import enabled_rule

DEFAULT_R1 = {"id": "r1", "metric": "latency-avg", "scope": "stream", "op": "at-most",
              "value": 5.0, "unit": "ms", "enabled": False}
LOSS_R2 = {"id": "r2", "metric": "frame-loss", "scope": "test", "op": "at-most",
           "value": 1.0, "unit": "percent", "enabled": True}


def _criteria(*rules):
    return {"rule": list(rules), "result": [{"id": r["id"], "held": None} for r in rules]}


def test_finds_the_enabled_whole_test_loss_rule():
    assert enabled_rule(_criteria(DEFAULT_R1, LOSS_R2), "frame-loss") == LOSS_R2


def test_a_rule_that_is_off_does_not_count():
    assert enabled_rule(_criteria(dict(LOSS_R2, enabled=False)), "frame-loss") is None


def test_scope_and_unit_must_match():
    assert enabled_rule(_criteria(dict(LOSS_R2, scope="stream")), "frame-loss") is None
    assert enabled_rule(_criteria(dict(LOSS_R2, unit="frames")), "frame-loss", unit="percent") is None
    assert enabled_rule(_criteria(LOSS_R2), "frame-loss", unit="percent") == LOSS_R2


def test_a_run_without_rules():
    assert enabled_rule(None, "frame-loss") is None
    assert enabled_rule({}, "frame-loss") is None
