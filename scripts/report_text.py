"""Plain-language summaries for the run report (scripts/excel_report.py):
what each traffic run did and found, and every failure in a session, in
sentences someone can read without opening the spreadsheet.

Reads the same results/history/<run>.json records as the report. Nothing
here invents a criterion: a sentence only says "failed" for a check the
test itself recorded as failed on its summary sheet (run_metrics.py).
"""
from __future__ import annotations

import re
from typing import List, Optional

# A saved run with no pass/fail rules (NTG 5.0.34+): the Controller stores
# verdict null and the UI says "No rules" (libraries/run_page.py NOT_JUDGED).
NOT_JUDGED = "no rules"

# Session Strike summaries count connections, not frames.
_SS_KEYS = ("connections-total", "connections-completed", "connections-failed",
            "connection-error-pct", "connections-peak", "avg-cps")

# Why a test was skipped, from its message (conftest turns PortsBusyError /
# PortsMissingError into skips; tests/removed_features.py marks the rest).
_SKIP_KINDS = (
    (re.compile(r"Ports in use by someone else", re.I), "ports busy"),
    (re.compile(r"This unit has no Port", re.I), "port missing on this unit"),
    (re.compile(r"Removed in NTG", re.I), "control removed from the product"),
    (re.compile(r"Emulation is on|WAN emulator .* (in use|setup)", re.I), "WAN emulator busy"),
)


# --- small helpers --------------------------------------------------------
def num(value, digits: int = 3) -> str:
    """1644720 -> "1,644,720"; 0.91234 -> "0.912"; None -> "?"."""
    if value is None:
        return "?"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int) or (isinstance(value, float) and value.is_integer() and abs(value) >= 1):
        return f"{int(value):,}"
    if isinstance(value, float):
        return f"{value:,.{digits}f}".rstrip("0").rstrip(".")
    return str(value)


def first_line(text: Optional[str], limit: int = 240) -> str:
    line = (text or "").strip().split("\n")[0].strip()
    return line if len(line) <= limit else line[: limit - 1] + "…"


def ntg_verdict(ntg: dict) -> str:
    """The NTG's own verdict for a saved run: "pass", "fail", "no rules"
    (no pass/fail rule switched on, so the NTG didn't judge it) or
    "unknown" (rules were on but nothing was saved)."""
    verdict = (ntg or {}).get("verdict")
    if verdict:
        return str(verdict).lower()
    rules = ((ntg or {}).get("criteria") or {}).get("rule") or []
    return NOT_JUDGED if not any(r.get("enabled") for r in rules) else "unknown"


def is_session_strike(ntg: dict) -> bool:
    summary = (ntg or {}).get("summary") or {}
    return any(key in summary for key in _SS_KEYS)


def describe_check(check: dict) -> str:
    """One recorded check as a sentence: what was expected, what was
    measured, and whether a miss fails the test."""
    unit = f" {check['unit']}" if check.get("unit") else ""
    expected, kind, tolerance = check.get("expected"), check.get("kind"), check.get("tolerance")
    if kind == "min":
        wanted = f"at least {num(expected)}{unit}"
    elif kind == "max":
        wanted = f"at most {num(expected)}{unit}"
    elif tolerance:
        wanted = f"{num(expected)}{unit} ± {num(tolerance)}{unit}"
    else:
        wanted = f"{num(expected)}{unit}"
    text = f"{check['name']}: wanted {wanted}, measured {num(check.get('measured'))}{unit}"
    if not check.get("enforced", True):
        text += " (recorded only)"
    return text


def failed_checks(checks: list, label: str = None, labels: list = None) -> List[dict]:
    """The checks that did not hold, optionally only run `label`'s."""
    bad = [c for c in checks or [] if not c.get("ok")]
    if label is None:
        return bad
    labels = labels or [label]
    def owner(name):
        head = name.split(":", 1)[0]
        return head if head in labels else labels[-1]
    return [c for c in bad if owner(c["name"]) == label]


# --- one run --------------------------------------------------------------
def run_story(test: dict, run: dict) -> str:
    """What one saved run did and found, in a sentence or two."""
    ntg = run.get("ntg") or {}
    summary = ntg.get("summary") or {}
    verdict = ntg_verdict(ntg)
    verdict_text = ("the NTG had no pass/fail rules, so it did not judge the run"
                    if verdict == NOT_JUDGED else f"NTG verdict: {verdict}")
    length = _run_length(ntg)
    if is_session_strike(ntg):
        server = summary.get("server") or {}
        story = (f"{num(summary.get('connections-total'))} connections opened, "
                 f"{num(summary.get('connections-completed'))} closed cleanly, "
                 f"{num(summary.get('connections-failed'))} failed "
                 f"({num(summary.get('connection-error-pct'))} % errors), "
                 f"peak {num(summary.get('connections-peak'))} at once, "
                 f"{num(summary.get('avg-cps'))} connections/s on average")
        if server:
            story += (f"; the server side saw {num(server.get('connections-total'))} opened and "
                      f"{num(server.get('connections-failed'))} failed")
    else:
        rates = sorted({p.get("rate-mbps") for p in ntg.get("configured-ports") or []
                        if p.get("rate-mbps")})
        at = f" at {' / '.join(_rate(r) for r in rates)} per port" if rates else ""
        story = (f"{num(summary.get('tx-frames'))} frames sent and {num(summary.get('rx-frames'))} "
                 f"received{at}, {num(summary.get('loss-pct'))} % lost")
        if summary.get("avg-latency") is not None:
            story += f", average latency {num(summary['avg-latency'] / 1000)} ms"
    if length:
        story += f", over {num(length)} s"
    wan = run.get("wan") or {}
    impairment = (test.get("metrics") or {}).get("impairment")
    if wan or impairment:
        path = wan.get("path") or (impairment or {}).get("path") or "a path"
        story += f", through the WAN emulator ({path})"
    story = story[0].upper() + story[1:] + f". {verdict_text[0].upper() + verdict_text[1:]}."
    checks = (test.get("metrics") or {}).get("checks") or []
    labels = [r.get("label") for r in (test.get("metrics") or {}).get("runs") or []]
    bad = failed_checks(checks, run.get("label"), labels)
    if bad:
        story += " Did not hold: " + "; ".join(describe_check(c) for c in bad) + "."
    return story


def _run_length(ntg: dict):
    stages = ntg.get("stages") or {}
    parts = [stages.get(k) for k in ("ramp-up-sec", "main-sec", "ramp-down-sec")]
    if all(p is not None for p in parts):
        return round(sum(parts), 3)
    return ntg.get("duration-sec")


def _rate(mbps) -> str:
    return f"{mbps / 1000:g} Gbps" if mbps >= 1000 else f"{mbps:g} Mbps"


# --- a session ------------------------------------------------------------
def test_name(nodeid: str) -> str:
    return re.sub(r"\[chromium-?", "[", nodeid.split("::")[-1]).replace("[]", "")


def skip_kind(message: Optional[str]) -> str:
    for pattern, kind in _SKIP_KINDS:
        if pattern.search(message or ""):
            return kind
    return "skipped"


def counts(session: dict) -> dict:
    tests = session.get("tests") or []
    by = lambda outcome: sum(1 for t in tests if t.get("outcome") == outcome)
    return {"tests": len(tests), "passed": by("pass"), "failed": by("fail"), "errors": by("error"),
            "skipped": by("skip"),
            "system": sum(1 for t in tests if t.get("failure_kind") == "system"),
            "traffic": sum(1 for t in tests if t.get("metrics"))}


def failures(session: dict) -> List[dict]:
    """Every test that didn't pass: what happened, and what kind of thing
    it was. System failures (the unit itself unhealthy) are kept apart
    from test failures, and skips say why."""
    out = []
    for t in session.get("tests") or []:
        outcome = t.get("outcome")
        if outcome == "pass":
            continue
        message = first_line(t.get("failure_message"))
        if outcome == "skip":
            kind = skip_kind(t.get("failure_message"))
            message = re.sub(r"^Skipped:\s*", "", message)
        elif t.get("failure_kind") == "system":
            kind = "system failure (the unit, not the test)"
        else:
            kind = "test failure" if outcome == "fail" else "error"
        checks = failed_checks((t.get("metrics") or {}).get("checks"))
        out.append({
            "session": session.get("run_id"), "test": test_name(t["nodeid"]), "outcome": outcome.upper(),
            "kind": kind, "message": message,
            "checks": [describe_check(c) for c in checks],
            "screenshot": t.get("screenshot"),
        })
    # Failures and errors first, skips last.
    order = {"FAIL": 0, "ERROR": 1, "SKIP": 2}
    return sorted(out, key=lambda f: order.get(f["outcome"], 3))


def session_lines(session: dict) -> List[str]:
    """The session in a few lines: what ran where, the counts, then a line
    per traffic run (failed ones first) and per other failure."""
    c = counts(session)
    box = re.sub(r"^https?://", "", session.get("target") or "?")
    head = (f"{session.get('run_id')} on {box}"
            + (f" (NTG {session['target_version']})" if session.get("target_version") else "")
            + (f", commit {session['git_sha']}" if session.get("git_sha") else "")
            + f": {c['passed']} passed, {c['failed']} failed, {c['errors']} errors, {c['skipped']} skipped")
    if c["system"]:
        head += f" ({c['system']} were the unit, not the test)"
    lines, later = [head], []
    for t in session.get("tests") or []:
        runs = (t.get("metrics") or {}).get("runs") or []
        for run in runs:
            line = f"{t['outcome'].upper()} {test_name(t['nodeid'])} [{run.get('label')}]: {run_story(t, run)}"
            (lines if t["outcome"] != "pass" else later).append(line)
        if t.get("metrics") and not runs:
            lines.append(f"{t['outcome'].upper()} {test_name(t['nodeid'])}: no run was recorded on its summary sheet. "
                         f"{first_line(t.get('failure_message'))}")
    for f in failures(session):
        if f["outcome"] != "SKIP" and not any(f["test"] in line for line in lines):
            lines.append(f"{f['outcome']} {f['test']} ({f['kind']}): {f['message']}")
    skips = [f for f in failures(session) if f["outcome"] == "SKIP"]
    if skips:
        kinds = {}
        for f in skips:
            kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
        later.append("Skipped: " + ", ".join(f"{n} {kind}" for kind, n in kinds.items()))
    return lines + later
