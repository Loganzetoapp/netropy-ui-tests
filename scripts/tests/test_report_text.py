"""Unit tests for the run report's sentences and sheets (scripts/report_text.py,
scripts/excel_report.py), on hand-made history records. No lab, no browser:

    pytest --confcutdir=scripts scripts/tests -p no:cacheprovider \
        --junitxml=/tmp/report-junit.xml

(--confcutdir keeps the suite's conftest, and with it the run-history hook, out.)
"""
from openpyxl import load_workbook

from scripts import excel_report
from scripts import report_text as rt


def _check(name, expected, measured, ok, kind=None, tolerance=None, unit="", enforced=True):
    return {"name": name, "expected": expected, "measured": measured, "ok": ok, "kind": kind,
            "tolerance": tolerance, "unit": unit, "enforced": enforced}


TE_RUN = {"label": "main", "ntg": {
    "verdict": None, "criteria": {"rule": [{"id": "r1", "enabled": False}], "result": []},
    "summary": {"tx-frames": 1644720, "rx-frames": 1644720, "loss-pct": 0.0, "avg-latency": 37.444},
    "stages": {"ramp-up-sec": 0, "main-sec": 10, "ramp-down-sec": 0},
    "configured-ports": [{"port-id": 1, "rate-mbps": 1000}, {"port-id": 2, "rate-mbps": 1000}],
    "port": [{"port-id": 1, "tx-frames": 822360, "rx-frames": 822360}]}}
WAN_RUN = {"label": "t15-delay", "wan": {"path": "t15-delay"}, "ntg": {
    "verdict": "fail", "summary": {"tx-frames": 1000, "rx-frames": 990, "loss-pct": 1.0, "avg-latency": 17000.0},
    "configured-ports": [{"port-id": 3, "rate-mbps": 500}], "port": []}}
SS_RUN = {"label": "main", "ntg": {
    "verdict": "pass", "summary": {"connections-total": 5000, "connections-completed": 4990,
                                   "connections-failed": 10, "connection-error-pct": 0.2,
                                   "connections-peak": 12, "avg-cps": 99.8,
                                   "server": {"connections-total": 5000, "connections-failed": 0}},
    "port": []}}

SESSION = {
    "run_id": "20990101T000000Z", "target": "http://192.168.173.135", "target_version": "5.0.35",
    "git_sha": "abc1234", "tests": [
        {"nodeid": "tests/t10/test_a.py::test_udp[chromium]", "outcome": "pass",
         "metrics": {"runs": [TE_RUN], "checks": [_check("main: frames sent", 1, 1644720, True, "min")]}},
        {"nodeid": "tests/t15/test_b.py::test_delay[chromium-50ms]", "outcome": "fail",
         "failure_message": "AssertionError: latency off\nmore", "metrics": {"runs": [WAN_RUN], "checks": [
             _check("t15-delay: 3→4 NTG avg latency = path delay", 10, 17, False, tolerance=0.5, unit="ms"),
             _check("t15-delay: loss %", 0.0, 1.0, False, tolerance=0.01, unit="%", enforced=False)]}},
        {"nodeid": "tests/t23/test_c.py::test_ss[chromium-HTTP]", "outcome": "pass",
         "metrics": {"runs": [SS_RUN], "checks": []}},
        {"nodeid": "tests/t10/test_d.py::test_lost[chromium]", "outcome": "fail", "failure_kind": "system",
         "failure_message": "SystemBadStateError: Unit unhealthy: controller health", "metrics": {"runs": [], "checks": []}},
        {"nodeid": "tests/t10/test_e.py::test_busy[chromium]", "outcome": "skip",
         "failure_message": "Skipped: Ports in use by someone else: Port 1 by testbed 'X' (admin)"},
        {"nodeid": "tests/t5/test_f.py::test_ui[chromium]", "outcome": "skip",
         "failure_message": "Removed in NTG 5.0.14 (editor redesign): the share pencil"},
    ]}


def test_verdicts():
    assert rt.ntg_verdict(TE_RUN["ntg"]) == rt.NOT_JUDGED          # 5.0.34: no rules on, verdict null
    assert rt.ntg_verdict(WAN_RUN["ntg"]) == "fail"
    assert rt.ntg_verdict({"verdict": None, "criteria": {"rule": [{"enabled": True}]}}) == "unknown"


def test_check_sentences():
    assert rt.describe_check(_check("latency", 10, 17, False, tolerance=0.5, unit="ms")) == \
        "latency: wanted 10 ms ± 0.5 ms, measured 17 ms"
    assert rt.describe_check(_check("frames", 1, 0, False, kind="min", unit="frames")) == \
        "frames: wanted at least 1 frames, measured 0 frames"
    assert rt.describe_check(_check("loss", 0.0, 1.5, False, unit="%", enforced=False)).endswith("(recorded only)")


def test_run_stories():
    te = rt.run_story(SESSION["tests"][0], TE_RUN)
    assert te.startswith("1,644,720 frames sent and 1,644,720 received at 1 Gbps per port, 0 % lost")
    assert "0.037 ms" in te and "over 10 s" in te and "did not judge" in te
    wan = rt.run_story(SESSION["tests"][1], WAN_RUN)
    assert "through the WAN emulator (t15-delay)" in wan and "NTG verdict: fail" in wan
    assert "Did not hold: t15-delay: 3→4 NTG avg latency = path delay: wanted 10 ms ± 0.5 ms, measured 17 ms" in wan
    ss = rt.run_story(SESSION["tests"][2], SS_RUN)
    assert ss.startswith("5,000 connections opened, 4,990 closed cleanly, 10 failed (0.2 % errors)")
    assert "server side saw 5,000 opened and 0 failed" in ss


def test_failures_are_sorted_and_classified():
    got = [(f["test"], f["outcome"], f["kind"]) for f in rt.failures(SESSION)]
    assert got == [
        ("test_delay[50ms]", "FAIL", "test failure"),
        ("test_lost", "FAIL", "system failure (the unit, not the test)"),
        ("test_busy", "SKIP", "ports busy"),
        ("test_ui", "SKIP", "control removed from the product"),
    ], got
    assert rt.failures(SESSION)[0]["checks"][0].startswith("t15-delay: 3→4 NTG avg latency")


def test_session_lines_put_failures_first():
    lines = rt.session_lines(SESSION)
    assert lines[0].startswith("20990101T000000Z on 192.168.173.135 (NTG 5.0.35), commit abc1234: "
                               "2 passed, 2 failed, 0 errors, 2 skipped (1 were the unit, not the test)")
    assert lines[1].startswith("FAIL test_delay[50ms] [t15-delay]")
    assert any(l.startswith("FAIL test_lost: no run was recorded") for l in lines)
    assert lines[-1] == "Skipped: 1 ports busy, 1 control removed from the product"


def test_workbook_has_every_sheet(tmp_path):
    out = excel_report.write(excel_report.rows(SESSION), tmp_path / "r.xlsx", [SESSION])
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Failures", "Test runs", "Session Strike"]
    summary = [r for r in wb["Summary"].iter_rows(min_row=6, values_only=True) if r[1]]
    assert [r[1] for r in summary][:2] == ["test_delay[50ms]", "test_lost"]   # failures first
    assert summary[0][4] == "FAIL" and "measured 17 ms" in summary[0][5]
    header = [c.value for c in wb["Test runs"][6]]
    assert header[4:6] == ["RESULT", "NTG VERDICT"]
    te_row = next(r for r in wb["Test runs"].iter_rows(min_row=7, values_only=True) if r[1] == "test_udp")
    assert te_row[5] == "NO RULES"
    ss = [r for r in wb["Session Strike"].iter_rows(min_row=6, values_only=True) if r[1]]
    assert ss[0][5:8] == (5000, 4990, 10)


def test_email_body_uses_the_sentences(tmp_path, capsys):
    out = excel_report.write(excel_report.rows(SESSION), tmp_path / "r.xlsx", [SESSION])
    excel_report.email(out, excel_report.rows(SESSION), ["someone@example.invalid"], dry_run=True,
                       chosen=[SESSION])
    printed = capsys.readouterr().out
    assert "dry run, not sent" in printed and "Did not hold:" in printed
