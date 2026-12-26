"""FastAPI app: serves the dashboard's static frontend and its small API
— catalog, starting/streaming runs, and reading past results.

Launch with `python -m webapp.app` from the repo root (NOT
`python webapp/app.py` directly — that puts webapp/ itself on sys.path
instead of the repo root, and `from webapp.catalog import ...` would
fail to resolve `webapp` as a package).
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import socket
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import markdown
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware

from libraries import paths
from webapp import targets as targets_module
from webapp.cases import CollectError, case_label, list_cases
from webapp.catalog import TestEntry, TestGroup, discover_groups
from webapp.known_issues import (
    STATUS_FIXED,
    STATUS_INVESTIGATING,
    STATUS_OPEN,
    match_failure,
    parse_confirmed_issues,
)
from webapp.persistence import (
    HISTORY_DIR,
    get_run,
    list_batches,
    list_runs_for_nodeid,
    list_sessions,
    list_test_runs,
    session_tests,
)
from webapp.runner import AlreadyRunningError, IterationEvent, TestRunner
from webapp.targets import list_targets, run_env
from webapp.trace_summary import extract_trace_summary

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).parent / "static"

LAUNCH_MESSAGE = (
    "Start the dashboard with `make run-dashboard` (python -m webapp.app): other launchers "
    "skip its login check, and it can start real traffic on shared lab hardware."
)


@asynccontextmanager
async def _require_checked_launch(application: FastAPI):
    """Refuse to start unless serve() ran first. `uvicorn webapp.app:app`
    (or any other launcher) would skip the login and the refusal to serve
    the network without one."""
    if not getattr(application.state, "launch_checked", False):
        raise RuntimeError(LAUNCH_MESSAGE)
    yield


class _RefuseUncheckedLaunch:
    """The same check on every request, for a launcher that skips the
    startup check (`uvicorn ... --lifespan off`): 503 with LAUNCH_MESSAGE
    until serve() has run. Plain ASGI, so streamed responses pass through
    untouched once the launch is checked."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and not getattr(scope["app"].state, "launch_checked", False):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1013})
            else:
                await Response(LAUNCH_MESSAGE, status_code=503, media_type="text/plain")(scope, receive, send)
            return
        await self.inner(scope, receive, send)


app = FastAPI(title="Netropy Test Dashboard", lifespan=_require_checked_launch)
app.add_middleware(_RefuseUncheckedLaunch)
runner = TestRunner()

# (name, icon filename under webapp/static/icons/) — see DESIGN.md's
# "Module tab icons" table for where each one came from.
FUTURE_MODULES = [
    ("Session Strike", "session-strike.png"),
    ("RFC 2544", "rfc-2544.png"),
    ("RFC 9411", "rfc-9411.png"),
    ("AppPlayback", "app-playback.png"),
    ("AppStorm", "app-storm.png"),
    ("DDoS Storm", "ddos-storm.png"),
    ("DNS Storm", "dns-storm.png"),
    ("VoIP / SIP", "voip-sip.png"),
    ("OTT Video", "ott-video.png"),
    ("ThreatStorm", "threatstorm.png"),
    ("PQC", "pqc.png"),
    ("Attack Library", "attack-library.png"),
]


class RunRequest(BaseModel):
    nodeid: str
    repeat_count: int = 1
    headed: bool = False
    # Which box to run against (webapp/targets.py): "env" or None = .env as
    # it is, a saved box's id = that NTG and its WAN emulator, "custom" =
    # target_url. A target_url alone is a custom address (older pages).
    target_id: Optional[str] = None
    target_url: Optional[str] = None


class BoxRequest(BaseModel):
    label: str = ""
    url: str = ""
    wan_url: Optional[str] = None
    wan_engine: Optional[int] = None
    wan_ports: Optional[str] = None


@app.get("/api/modules")
def get_modules():
    return {
        "modules": [
            {
                "id": "traffic-generator",
                "name": "Traffic Generator",
                "icon": "/static/icons/traffic-engine.png",
                "available": True,
            }
        ]
        + [
            {
                "id": name.lower().replace(" ", "-").replace("/", ""),
                "name": name,
                "icon": f"/static/icons/{icon}",
                "available": False,
            }
            for name, icon in FUTURE_MODULES
        ]
    }


@app.get("/api/catalog")
def get_catalog():
    groups = discover_groups()
    rows_by_nodeid = _rows_by_nodeid()
    return {
        "groups": [
            {
                "id": g.id,
                "label": g.label,
                "description": g.description,
                "run_all_nodeids": g.run_all_nodeids,
                "files": [
                    {
                        "path": f.path,
                        "short_description": f.short_description,
                        "full_description": f.full_description,
                        "tests": [
                            {
                                "nodeid": t.nodeid,
                                "name": t.name,
                                "markers": t.markers,
                                "safety_marker": t.safety_marker,
                                "description": t.description,
                                "full_description": t.full_description,
                                "param_count": t.param_count,
                                "uses_wan": t.uses_wan,
                                "last_result": _last_result(
                                    _rows_for_catalog_nodeid(t.nodeid, rows_by_nodeid)
                                ),
                            }
                            for t in f.tests
                        ],
                    }
                    for f in g.files
                ],
            }
            for g in groups
        ]
    }


_OUTCOME_RANK = {"error": 3, "fail": 2, "pass": 1}


def _last_result(rows: list[dict]) -> Optional[dict]:
    """The last time a test ran: every case of it (each parametrize id)
    in the newest pytest session that included it, folded into one
    outcome. A failing or erroring case wins over passing ones; a session
    of only skips reads "skip". None when the test has never run.
    `rows` are newest-first (see _rows_for_catalog_nodeid)."""
    if not rows:
        return None
    newest = rows[0]
    session = [r for r in rows if r["run_id"] == newest["run_id"]]
    worst = max(session, key=lambda r: _OUTCOME_RANK.get(r["outcome"], 0))
    return {
        "outcome": worst["outcome"],
        "failure_kind": worst.get("failure_kind"),
        "run_code": newest["run_code"],
        "timestamp": newest["timestamp"],
        "cases": len(session),
        "passed": sum(1 for r in session if r["outcome"] == "pass"),
    }


def _test_entry(nodeid: str) -> TestEntry:
    for g in discover_groups():
        for f in g.files:
            for t in f.tests:
                if t.nodeid == nodeid:
                    return t
    raise HTTPException(404, f"Unknown test: {nodeid}")


def _marker_of(test: TestEntry) -> str:
    return test.safety_marker or "hardware_free"


def _cases_of(test: TestEntry) -> list[str]:
    try:
        return list_cases(test.nodeid, _marker_of(test))
    except CollectError as exc:
        raise HTTPException(500, f"Couldn't list the cases of {test.nodeid}: {exc}")


def _marker_for(nodeid: str) -> str:
    """The safety marker of a catalog test, or of one case of it
    ("...::test_x[chromium-UDP-1500B-1host]"): a case must be one pytest
    actually collects for that test."""
    if "[" not in nodeid:
        return _marker_of(_test_entry(nodeid))
    test = _test_entry(nodeid[:nodeid.index("[")])
    if nodeid not in _cases_of(test):
        raise HTTPException(404, f"Unknown test case: {nodeid}")
    return _marker_of(test)


# runner.py's limit for one pytest run of one test; a whole parametrized
# test gets this much per case.
RUN_TIMEOUT_PER_CASE_S = 600


def _run_timeout_s(nodeid: str) -> int:
    if "[" in nodeid:
        return RUN_TIMEOUT_PER_CASE_S
    test = _test_entry(nodeid)
    if test.param_count is None:
        return RUN_TIMEOUT_PER_CASE_S
    return RUN_TIMEOUT_PER_CASE_S * max(1, len(_cases_of(test)))


@app.get("/api/cases")
def get_cases(nodeid: str):
    """Each case of a parametrized test, with its own last result: the
    Tests tab lists these so one case (or a few) can be picked and run."""
    test = _test_entry(nodeid)
    rows_by_nodeid = _rows_by_nodeid()
    return {
        "nodeid": nodeid,
        "marker": _marker_of(test),
        "cases": [
            {
                "nodeid": case,
                "label": case_label(case),
                "last_result": _last_result(
                    sorted(rows_by_nodeid.get(case, []), key=lambda r: r["timestamp"], reverse=True)
                ),
            }
            for case in _cases_of(test)
        ],
    }


@app.get("/api/targets")
def get_targets():
    return list_targets()


# The saved boxes, managed from the Run dialog ("Manage boxes").
@app.post("/api/targets", status_code=201)
def add_target(req: BoxRequest):
    try:
        return targets_module.add_box(req.dict())
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.put("/api/targets/{box_id}")
def update_target(box_id: str, req: BoxRequest):
    try:
        box = targets_module.update_box(box_id, req.dict())
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if box is None:
        raise HTTPException(404, "No such box.")
    return box


@app.delete("/api/targets/{box_id}")
def delete_target(box_id: str):
    if not targets_module.delete_box(box_id):
        raise HTTPException(404, "No such box.")
    return {"deleted": box_id}


@app.post("/api/runs")
def start_run(req: RunRequest):
    marker = _marker_for(req.nodeid)
    try:
        target_url, extra_env = run_env(req.target_id, req.target_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    try:
        batch_id = runner.start(
            req.nodeid, marker, req.repeat_count, req.headed, target_url=target_url,
            timeout_s=_run_timeout_s(req.nodeid), extra_env=extra_env,
        )
    except AlreadyRunningError as exc:
        raise HTTPException(409, str(exc))
    return {"batch_id": batch_id}


class StopRequest(BaseModel):
    # False: Ctrl-C, the test cleans up. True: kill it now, no cleanup.
    force: bool = False


# Declared before /api/runs/{run_code}, which would otherwise take "active".
@app.get("/api/runs/active")
def get_active_run():
    """What's running now, whoever started it (another tab, a reload)."""
    return {"active": runner.active()}


@app.post("/api/runs/stop")
def stop_run(req: StopRequest):
    level = runner.stop(force=req.force)
    if level is None:
        raise HTTPException(404, "Nothing is running.")
    return {"stopping": level}


def _sse_format(event) -> str:
    if isinstance(event, IterationEvent):
        payload = {
            "type": "iteration",
            "iteration": event.iteration,
            "total": event.total,
            "status": event.status,
            "detail": event.detail,
            "run_code": event.run_code,
        }
    else:
        payload = {"type": "batch_complete", "passed": event.passed, "total": event.total,
                   "stopped": event.stopped}
    return f"data: {json.dumps(payload)}\n\n"


@app.get("/api/runs/{batch_id}/stream")
def stream_run(batch_id: str):
    def generate():
        for event in runner.events(batch_id):
            yield _sse_format(event)

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/api/history")
def get_history():
    """Every run (dashboard and command line), newest first: the Results
    page's list. Each run's tests load on demand from /api/history/{run_id}."""
    return {"sessions": list_sessions(HISTORY_DIR)}


@app.get("/api/history/{run_id}")
def get_history_session(run_id: str):
    tests = session_tests(run_id, HISTORY_DIR)
    if tests is None:
        raise HTTPException(404, f"Unknown run: {run_id}")
    return {"run_id": run_id, "tests": tests}


@app.get("/api/results")
def get_results():
    batches = list_batches()
    return {
        "batches": [
            {
                "batch_id": b.batch_id,
                "nodeid": b.nodeid,
                "started_at": b.started_at,
                "pass_count": b.pass_count,
                "total": len(b.iterations),
                "total_duration": b.total_duration,
                "run_code": b.run_code,
                "iterations": [
                    {
                        "run_id": i.run_id,
                        "timestamp": i.timestamp,
                        "outcome": i.outcome,
                        "duration": i.duration,
                        "failure_message": i.failure_message,
                        "screenshot": i.screenshot,
                        "trace": i.trace,
                        "run_code": i.run_code,
                    }
                    for i in b.iterations
                ],
            }
            for b in batches
        ]
    }


FINDINGS_PATH = REPO_ROOT / "netropy-ui-findings.md"
# The running write-up of the current investigation (status table, evidence,
# suite changes) — shown above the full findings doc on the Findings tab.
INVESTIGATION_LOG_PATH = REPO_ROOT / "docs" / "ntg5-investigation-log.md"


def _render_markdown(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    return markdown.markdown(path.read_text(), extensions=["fenced_code", "tables"])


@app.get("/api/findings")
def get_findings():
    html = _render_markdown(FINDINGS_PATH) or "<p>No findings recorded yet.</p>"
    return {"html": html, "investigation_html": _render_markdown(INVESTIGATION_LOG_PATH)}


# --- Run-detail and area-rollup endpoints -----------------------------------
#
# Both build on the same two cheap primitives: catalog.discover_groups()
# (static, from source — the t1_auth/t10_t12_lifecycle-style taxonomy) and
# persistence.list_test_runs() (every history file, flattened to one row
# per test). Neither endpoint keeps any new state — everything is derived
# fresh from what's already on disk.

SIBLING_RUN_LIMIT = 5  # "other runs of this test" — last N, excluding this one
FLAKY_WINDOW = 10  # N-of-last-M rule: disagreement among the last M outcomes

_LEADING_AREA_TOKEN_RE = re.compile(r"^t\d+$")


def _group_area_tokens(group_id: str) -> set[str]:
    """The leading T-number tokens of a catalog group id, e.g.
    "t10_t12_lifecycle" -> {"T10", "T12"} — the same tokens `catalog.py`'s
    `_group_label` reads off the directory name, uppercased to match the
    "T10"-style area `known_issues.py` infers from a finding's body."""
    tokens: set[str] = set()
    for part in group_id.split("_"):
        if _LEADING_AREA_TOKEN_RE.match(part):
            tokens.add(part.upper())
        else:
            break
    return tokens


def _area_for_nodeid(nodeid: str, groups: list[TestGroup]) -> Optional[dict]:
    """Map a test's nodeid back to its catalog group by matching the file
    path (the part of the nodeid before "::") against each group's known
    test files — not by matching the individual test entry, so a test
    that's excluded from the catalog itself (e.g. quarantined, or run out
    of a "_all" combined-suite file `catalog.py` deliberately skips) can
    still resolve an area as long as its *file* belongs to a group.
    Returns None when nothing matches (unknown/combined-suite file) —
    always a possible outcome here, never an error."""
    file_path = nodeid.split("::", 1)[0]
    for group in groups:
        for f in group.files:
            if f.path == file_path:
                return {"id": group.id, "label": group.label}
    return None


def _is_flaky(rows: list[dict]) -> bool:
    """`rows` newest-first for one nodeid (see `list_runs_for_nodeid`) —
    flaky iff the outcomes among the last `FLAKY_WINDOW` disagree rather
    than being uniform (Allure-style N-of-last-M rule)."""
    outcomes = {r["outcome"] for r in rows[:FLAKY_WINDOW]}
    return len(outcomes) > 1


def _known_issue_area_token(nodeid: str, area: Optional[dict]) -> Optional[str]:
    """`known_issues.match_failure`'s `area` parameter expects a single
    "T10"-style token (matching what it infers from a finding's body),
    not a catalog group id like "t10_t12_lifecycle" — a group can bundle
    several T-numbers (see `_group_area_tokens`). For a single-number
    group this is unambiguous; for a multi-number one, prefer whichever
    token literally appears in this test's own file name, falling back to
    the lowest-numbered token so a multi-area group still contributes
    *some* signal rather than none."""
    if not area:
        return None
    tokens = _group_area_tokens(area["id"])
    if not tokens:
        return None
    if len(tokens) == 1:
        return next(iter(tokens))
    file_stem = Path(nodeid.split("::", 1)[0]).stem.lower()
    for token in sorted(tokens):
        if token.lower() in file_stem:
            return token
    return sorted(tokens)[0]


def _metrics_url(metrics_file):
    """The /results URL of a run_metrics sidecar, or None. Only files under
    results/metrics/ are exposed (history is local, but don't link out of it)."""
    if not metrics_file:
        return None
    rel = Path(metrics_file)
    if rel.is_absolute() or ".." in rel.parts or rel.parts[:2] != ("results", "metrics"):
        return None
    return "/" + rel.as_posix()


@app.get("/api/runs/{run_code}")
def get_run_detail(run_code: str):
    run = get_run(run_code, HISTORY_DIR)
    if run is None:
        raise HTTPException(404, f"Unknown run: {run_code}")

    groups = discover_groups()
    tests_out = []
    sibling_runs: dict[str, list[dict]] = {}
    any_flaky = False

    for test in run.get("tests", []):
        nodeid = test.get("nodeid")
        outcome = test.get("outcome")
        failure_message = test.get("failure_message")
        area = _area_for_nodeid(nodeid, groups) if nodeid else None

        known_issue_matches: list[dict] = []
        if outcome in ("fail", "error"):
            known_issue_matches = match_failure(
                nodeid, failure_message, _known_issue_area_token(nodeid, area), FINDINGS_PATH
            )

        trace_summary = None
        trace_rel = test.get("trace")
        if outcome in ("fail", "error") and trace_rel:
            trace_path = paths.RESULTS_DIR / trace_rel
            try:
                trace_summary = extract_trace_summary(trace_path)
            except Exception as exc:
                # Best-effort, same defensive posture as failure_review.py —
                # a bad/missing trace must never break the whole endpoint.
                trace_summary = f"(trace could not be read: {exc})"

        rows = list_runs_for_nodeid(nodeid, HISTORY_DIR) if nodeid else []
        if nodeid and nodeid not in sibling_runs:
            sibling_runs[nodeid] = [
                {
                    "run_code": r["run_code"],
                    "timestamp": r["timestamp"],
                    "outcome": r["outcome"],
                    "failure_kind": r.get("failure_kind"),
                }
                for r in rows
                if r["run_code"] != run_code
            ][:SIBLING_RUN_LIMIT]
        if rows and _is_flaky(rows):
            any_flaky = True

        tests_out.append(
            {
                "nodeid": nodeid,
                "outcome": outcome,
                "failure_kind": test.get("failure_kind"),
                "duration": test.get("duration", 0.0),
                "failure_message": failure_message,
                "screenshot": test.get("screenshot"),
                "trace": trace_rel,
                "area": area,
                "known_issue_matches": known_issue_matches,
                "trace_summary": trace_summary,
                # Measured numbers (run_metrics.py): checks and per-run
                # digests inline; the per-second series stay in the sidecar
                # file, which the page fetches from the /results mount.
                "metrics": test.get("metrics"),
                "metrics_file": _metrics_url(test.get("metrics_file")),
            }
        )

    return {
        "run_code": run.get("run_code"),
        "run_id": run.get("run_id"),
        "timestamp": run.get("timestamp"),
        "git_sha": run.get("git_sha"),
        "git_branch": run.get("git_branch"),
        "markers": run.get("markers"),
        "duration": run.get("duration"),
        "batch_id": run.get("batch_id"),
        "tests": tests_out,
        "sibling_runs": sibling_runs,
        "flaky": any_flaky,
    }


def _matches_catalog_nodeid(catalog_nodeid: str, history_nodeid: str) -> bool:
    """Same nodeid-matching rule as `runner.py`'s `_find_test_result`: a
    catalog nodeid is built from source (no browser-parametrize suffix —
    see catalog.py), but the nodeid pytest-playwright actually records in
    history always carries one, e.g. "...::test_x" vs "...::test_x[chromium]".
    Exact match still allowed as a fallback for an unparametrized test."""
    return history_nodeid == catalog_nodeid or history_nodeid.startswith(catalog_nodeid + "[")


def _rows_for_catalog_nodeid(
    catalog_nodeid: str, rows_by_nodeid: dict[str, list[dict]]
) -> list[dict]:
    matched = [
        row
        for history_nodeid, rows in rows_by_nodeid.items()
        if _matches_catalog_nodeid(catalog_nodeid, history_nodeid)
        for row in rows
    ]
    matched.sort(key=lambda r: r["timestamp"], reverse=True)
    return matched


def _rows_by_nodeid() -> dict[str, list[dict]]:
    """Every history row (see `list_test_runs`), grouped by the *recorded*
    (possibly browser-parametrized) nodeid — the shared starting point
    for both the overview rollup and the area-detail endpoint below."""
    rows_by_nodeid: dict[str, list[dict]] = defaultdict(list)
    for row in list_test_runs(HISTORY_DIR):
        if row["nodeid"]:
            rows_by_nodeid[row["nodeid"]].append(row)
    return rows_by_nodeid


def _status_breakdown(issues: list[dict]) -> dict:
    """`{"open": n, "investigating": n, "fixed": n}` for a list of
    confirmed-issue dicts (each carrying a `status` from
    `known_issues.classify_status`). Always all three keys, even when a
    bucket is empty, so the frontend never has to guess a default."""
    breakdown = {STATUS_OPEN: 0, STATUS_INVESTIGATING: 0, STATUS_FIXED: 0}
    for issue in issues:
        status = issue.get("status", STATUS_OPEN)
        breakdown[status] = breakdown.get(status, 0) + 1
    return breakdown


def _compute_area_rollup(
    group: TestGroup, rows_by_nodeid: dict[str, list[dict]], confirmed_issues: list[dict]
) -> dict:
    """The pass-rate/last-run/flaky-tests/confirmed-issue-count summary
    for one catalog group — shared by `/api/overview` (one of these per
    area) and `/api/areas/{area_id}` (the header of one area's own
    detail page), so the two always agree with each other."""
    nodeids = group.run_all_nodeids
    # rows_by_nodeid is keyed by the *recorded* (possibly
    # browser-suffixed) nodeid; catalog nodeids never carry that suffix,
    # so look each one up via _matches_catalog_nodeid rather than a
    # direct dict hit (see runner.py's _find_test_result).
    per_nid_rows = {nid: _rows_for_catalog_nodeid(nid, rows_by_nodeid) for nid in nodeids}
    group_rows = [r for rows in per_nid_rows.values() for r in rows]

    pass_rate = None
    last_run = None
    if group_rows:
        pass_count = sum(1 for r in group_rows if r["outcome"] == "pass")
        pass_rate = round(pass_count / len(group_rows), 4)
        latest = max(group_rows, key=lambda r: r["timestamp"])
        last_run = {
            "run_code": latest["run_code"],
            "timestamp": latest["timestamp"],
            "outcome": latest["outcome"],
        }

    flaky_tests = [nid for nid, rows in per_nid_rows.items() if _is_flaky(rows)]

    area_tokens = _group_area_tokens(group.id)
    area_issues = [issue for issue in confirmed_issues if issue.get("area") in area_tokens]

    return {
        "id": group.id,
        "label": group.label,
        "pass_rate": pass_rate,
        "last_run": last_run,
        "flaky_tests": flaky_tests,
        # Kept for backward compatibility (webapp/tests/test_run_detail_and_overview.py
        # and test_area_detail.py both assert on this) — always equals the
        # sum of status_breakdown's three buckets.
        "confirmed_issue_count": len(area_issues),
        "status_breakdown": _status_breakdown(area_issues),
    }


@app.get("/api/overview")
def get_overview():
    groups = discover_groups()
    confirmed_issues = parse_confirmed_issues(FINDINGS_PATH)
    rows_by_nodeid = _rows_by_nodeid()
    return {
        "areas": [_compute_area_rollup(g, rows_by_nodeid, confirmed_issues) for g in groups]
    }


@app.get("/api/areas/{area_id}")
def get_area_detail(area_id: str):
    """The Overview area card's click-through target: this area's own
    confirmed known issues (cross-referenced against which of this
    area's tests actually failed/errored with a matching signature) plus
    a full list of the area's tests, each with its latest run. Everything
    here derives from the same two primitives `/api/overview` and
    `/api/runs/{run_code}` already use — catalog.discover_groups() and
    persistence.list_test_runs() — no new state, nothing cached."""
    groups = discover_groups()
    group = next((g for g in groups if g.id == area_id), None)
    if group is None:
        raise HTTPException(404, f"Unknown area: {area_id}")

    confirmed_issues = parse_confirmed_issues(FINDINGS_PATH)
    rows_by_nodeid = _rows_by_nodeid()
    area = {"id": group.id, "label": group.label}
    rollup = _compute_area_rollup(group, rows_by_nodeid, confirmed_issues)

    # --- every test in this area, with its latest run/pass-rate --------
    tests_out = []
    rows_by_test_nodeid: dict[str, list[dict]] = {}
    for f in group.files:
        for t in f.tests:
            rows = _rows_for_catalog_nodeid(t.nodeid, rows_by_nodeid)  # newest-first
            rows_by_test_nodeid[t.nodeid] = rows

            pass_rate = None
            last_run = None
            if rows:
                pass_rate = round(sum(1 for r in rows if r["outcome"] == "pass") / len(rows), 4)
                latest = rows[0]
                last_run = {
                    "run_code": latest["run_code"],
                    "timestamp": latest["timestamp"],
                    "outcome": latest["outcome"],
                    "failure_kind": latest.get("failure_kind"),
                }

            tests_out.append(
                {
                    "nodeid": t.nodeid,
                    "name": t.name,
                    "file": f.path,
                    "safety_marker": t.safety_marker,
                    "total_runs": len(rows),
                    "pass_rate": pass_rate,
                    "last_run": last_run,
                }
            )

    # --- this area's confirmed issues, each with its connected tests ---
    area_tokens = _group_area_tokens(group.id)
    issues_out = []
    for issue in confirmed_issues:
        if issue.get("area") not in area_tokens:
            continue
        connected: list[dict] = []
        for f in group.files:
            for t in f.tests:
                token = _known_issue_area_token(t.nodeid, area)
                for row in rows_by_test_nodeid.get(t.nodeid, []):
                    if row["outcome"] not in ("fail", "error"):
                        continue
                    # strict=True: this loop cross-references every
                    # failed/errored run in the area against every one of
                    # the area's confirmed issues — the loose default
                    # floor (fine for one-at-a-time review-queue
                    # suggestions) produces near-blanket matches at that
                    # scale. See known_issues.match_failure's docstring.
                    matches = match_failure(
                        t.nodeid, row.get("failure_message"), token, FINDINGS_PATH, strict=True
                    )
                    if any(m["title"] == issue["title"] for m in matches):
                        connected.append(
                            {
                                "nodeid": t.nodeid,
                                "run_code": row["run_code"],
                                "timestamp": row["timestamp"],
                                "outcome": row["outcome"],
                                "failure_kind": row.get("failure_kind"),
                            }
                        )
        issues_out.append(
            {
                "title": issue["title"],
                "body": issue["body"],
                "status": issue["status"],
                "connected_tests": connected,
            }
        )

    return {
        "id": rollup["id"],
        "label": rollup["label"],
        "pass_rate": rollup["pass_rate"],
        "last_run": rollup["last_run"],
        "flaky_tests": rollup["flaky_tests"],
        "confirmed_issue_count": rollup["confirmed_issue_count"],
        "status_breakdown": rollup["status_breakdown"],
        "known_issues": issues_out,
        "tests": tests_out,
    }


class NoCacheStaticFiles(StaticFiles):
    """This app changes frequently during development — a browser that
    caches app.js/styles.css/index.html from before an update can end up
    with, e.g., a nav button that renders (from a freshly-fetched index.html)
    but does nothing (from a stale cached app.js with no listener for it).
    `no-cache` still lets the browser reuse a cached file, but only after
    revalidating with the server (a cheap conditional request against the
    ETag Starlette already sets) — so updates are always picked up on the
    next load, no hard-refresh required, without giving up caching
    entirely. Only applied to /static — /results (screenshots/traces) are
    genuinely immutable once written, so those are fine to cache normally.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


# The frontend (index.html, styles.css, app.js, icons, logo) is served
# under /static — matching the paths /api/modules returns and the ones
# index.html itself uses. "/" serves index.html directly so the app
# still opens at the root URL.
app.mount("/results", StaticFiles(directory=str(paths.RESULTS_DIR)), name="results")
app.mount("/static", NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


# --- Sharing this dashboard beyond localhost -------------------------------
#
# By default this only listens on 127.0.0.1 (your own machine) with no
# login — that's unchanged. Sharing it with other people means other
# machines can reach a tool that can trigger real traffic on the lab
# hardware, so that mode requires a login (WEBAPP_USER/WEBAPP_PASSWORD in
# .env) and the server refuses to start without one. See webapp/README.md.
#
# Deliberately kept out of any code that runs at import time (nothing here
# runs unless this file is executed directly) so importing this module for
# tests never depends on ambient .env contents.


def _is_loopback_host(host: str) -> bool:
    return host in ("127.0.0.1", "localhost", "::1")


def _check_basic_auth(header_value: Optional[str], user: str, password: str) -> bool:
    if not header_value or not header_value.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header_value[len("Basic "):]).decode("utf-8")
        supplied_user, _, supplied_password = decoded.partition(":")
    except (ValueError, UnicodeDecodeError):
        return False
    # constant-time comparison — this gates real traffic on shared hardware
    return secrets.compare_digest(supplied_user, user) and secrets.compare_digest(
        supplied_password, password
    )


class BasicAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, user: str, password: str):
        super().__init__(app)
        self._user = user
        self._password = password

    async def dispatch(self, request, call_next):
        if _check_basic_auth(request.headers.get("authorization"), self._user, self._password):
            return await call_next(request)
        return Response(
            status_code=401,
            headers={"WWW-Authenticate": 'Basic realm="Netropy Test Dashboard"'},
        )


def _guess_lan_ip() -> Optional[str]:
    """Best-effort LAN-facing IP to print for people sharing this dashboard.
    Opens a UDP "connect" to a public address — this never actually sends a
    packet (UDP connect just picks the local route/interface), it's just the
    standard trick for asking the OS "which of my IPs would this traffic use",
    which is far more reliable than gethostbyname(gethostname()) on machines
    where the hostname resolves to loopback."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


def _validate_sharing_config(host: str, user: Optional[str], password: Optional[str]) -> None:
    """Refuse a non-loopback bind with no credentials configured. This
    dashboard can trigger real traffic on shared lab hardware — opening it
    to the network without a login would let anyone who can reach this
    machine do that. Loopback stays credential-free by default, unchanged."""
    if not _is_loopback_host(host) and not (user and password):
        raise SystemExit(
            f"Refusing to start on host {host!r} (not localhost) without both "
            "WEBAPP_USER and WEBAPP_PASSWORD set in .env — anyone who can reach "
            "this machine could otherwise trigger real traffic on the lab "
            "hardware with no login at all. Set both in .env, or unset WEBAPP_HOST "
            "to go back to localhost-only. See webapp/README.md."
        )


def _ensure_port_free(host: str, port: int) -> None:
    """Fail fast, with a readable message, when another process (usually a
    dashboard left running in some other terminal) already holds the port.
    Otherwise uvicorn prints "Application startup complete" and only then
    an Errno 48 bind error, which reads like the dashboard itself is broken.
    SO_REUSEADDR matches uvicorn's own bind, so a socket in TIME_WAIT from
    a just-stopped dashboard doesn't count as taken."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError as exc:
            raise SystemExit(
                f"Port {port} is already in use ({exc.strerror}) — most likely the "
                f"dashboard is already running in another terminal. Open "
                f"http://127.0.0.1:{port}/ to use it, or stop it first "
                f"(`lsof -nP -iTCP:{port} -sTCP:LISTEN` shows the PID). "
                "To run a second copy, set WEBAPP_PORT in .env."
            ) from None


def serve(host: str, port: int, user: Optional[str], password: Optional[str],
          application: FastAPI = app) -> None:
    """Start the dashboard the one safe way: refuse a network bind without
    a login, fail fast on a taken port, add the login when it's set, then
    mark the launch checked (see _require_checked_launch) and run."""
    import uvicorn

    _validate_sharing_config(host, user, password)
    _ensure_port_free(host, port)
    if user and password:
        application.add_middleware(BasicAuthMiddleware, user=user, password=password)
        print(f"Netropy Test Dashboard (login required): http://{host}:{port}/", flush=True)
    else:
        print(f"Netropy Test Dashboard: http://{host}:{port}/", flush=True)

    if not _is_loopback_host(host):
        lan_ip = _guess_lan_ip()
        if lan_ip:
            print(f"  From another machine on the network: http://{lan_ip}:{port}/", flush=True)

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    if anthropic_key:
        import anthropic

        runner.enable_failure_review(anthropic.Anthropic(api_key=anthropic_key))
        print("Automatic Claude failure review: enabled (see netropy-ui-findings.md)", flush=True)

    application.state.launch_checked = True
    # Passing the app object directly (not the "webapp.app:app" string form)
    # avoids uvicorn re-importing this module under a different name — that
    # second import wouldn't be this one, so the middleware just added above
    # would silently vanish from the server uvicorn actually runs.
    uvicorn.run(application, host=host, port=port, reload=False)


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    serve(
        os.environ.get("WEBAPP_HOST", "127.0.0.1"),
        int(os.environ.get("WEBAPP_PORT", "8765")),
        os.environ.get("WEBAPP_USER"),
        os.environ.get("WEBAPP_PASSWORD"),
    )
