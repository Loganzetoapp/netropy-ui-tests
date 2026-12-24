"""Collect one pytest run's results into results/history/<run-id>.json.

Normally invoked automatically by conftest.py's pytest_sessionfinish hook
right after a test session finishes (see conftest.py — it runs `trylast`
so results/junit.xml, written by pytest's own junitxml plugin, is already
on disk by the time this reads it). Can also be run by hand:

    python scripts/collect_run.py [--markers "hardware_free"]

for a one-off pass over the most recent results/junit.xml, e.g. to
re-collect after editing a run's XML by hand. The live conftest hook path
is authoritative — it knows the real `-m` expression from pytest's own
config; the CLI has to be told, since a bare junit.xml doesn't record it.

History files are small and deliberately committed (see .gitignore) so
the dashboard has real history across clones — junit.xml and screenshots
themselves stay gitignored, raw and regenerable.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

if __package__ in (None, ""):  # run as `python scripts/<name>.py`: make the repo root importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from libraries import paths
from scripts.history import SCHEMA_VERSION
from webapp.trace_summary import redact_call_log

# File locking for _next_run_code's counter file — the two platform APIs
# are different enough (fcntl locks a whole open file description;
# msvcrt.locking locks a byte range at the current position) that there's
# no single stdlib call for both, hence the small wrapper below rather
# than a bare `import fcntl` that would crash-on-import for every Windows
# user before even reaching the code that needs it.
if sys.platform == "win32":
    import msvcrt

    def _lock_run_seq_file(f) -> None:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)

    def _unlock_run_seq_file(f) -> None:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock_run_seq_file(f) -> None:
        fcntl.flock(f, fcntl.LOCK_EX)

    def _unlock_run_seq_file(f) -> None:
        fcntl.flock(f, fcntl.LOCK_UN)

ROOT = paths.ROOT
DEFAULT_JUNIT = paths.JUNIT_PATH
DEFAULT_HISTORY_DIR = paths.HISTORY_DIR
DEFAULT_ARTIFACTS_DIR = paths.ARTIFACTS_DIR
FAILURE_MESSAGE_LIMIT = 500
RUN_SEQ_FILENAME = ".run_seq"


def _git(*args: str) -> Optional[str]:
    """Run a git command from the repo root; None on any failure (never raise —
    a missing git binary or a detached/weird state shouldn't break collection)."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None
    except Exception:
        return None


def _screenshot_for(nodeid: str, artifacts_dir: Path) -> Optional[str]:
    """Path (relative to results/) to the failure screenshot conftest.py's
    `page` fixture would have saved for this test, if it exists: naming is
    <--output dir>/<artifact_paths.slugify(nodeid)>/test-failed-<n>.png —
    see the `page` fixture in conftest.py for why this suite writes its
    own screenshots rather than relying on pytest-playwright's (for this
    repo, inert) built-in mechanism. Wrapped defensively anyway, since a
    screenshot link is a nice-to-have, not something collection should
    ever fail over.
    """
    try:
        from scripts.artifact_paths import slugify
    except Exception:
        return None
    test_dir = artifacts_dir / slugify(nodeid)
    if not test_dir.is_dir():
        return None
    # only-on-failure is this repo's configured mode, but handle "on" too
    # (test-finished-N.png) by just taking whatever's there, failed first.
    for pattern in ("test-failed-*.png", "test-finished-*.png"):
        matches = sorted(test_dir.glob(pattern))
        if matches:
            try:
                return str(matches[0].relative_to(artifacts_dir.parent))
            except ValueError:
                return str(matches[0])
    return None


def _trace_for(nodeid: str, artifacts_dir: Path) -> Optional[str]:
    """Same convention as _screenshot_for, but for the trace.zip a
    webapp-triggered run's page fixture saves on failure (see
    conftest.py). Always safe to call for every run — returns None when
    no trace exists, which is the normal case for plain CLI-triggered
    runs (tracing is gated off for those)."""
    try:
        from scripts.artifact_paths import slugify
    except Exception:
        return None
    trace_path = artifacts_dir / slugify(nodeid) / "trace.zip"
    if trace_path.exists():
        try:
            return str(trace_path.relative_to(artifacts_dir.parent))
        except ValueError:
            return str(trace_path)
    return None


def _parse_testcase(tc: ET.Element, artifacts_dir: Path) -> dict:
    nodeid_file = tc.get("classname", "").replace(".", "/")
    # classname is dotted-module form (tests.t10_x.test_y); junit's own
    # "file" attribute (when present) is the real path and more reliable
    # than reconstructing one, so prefer it.
    file_path = tc.get("file")
    name = tc.get("name", "")
    if file_path:
        nodeid = f"{file_path}::{name}"
    else:
        nodeid = f"{nodeid_file}.py::{name}"

    duration = float(tc.get("time", 0.0) or 0.0)

    failure_el = tc.find("failure")
    error_el = tc.find("error")
    skipped_el = tc.find("skipped")

    if failure_el is not None:
        outcome = "fail"
        msg = failure_el.get("message") or (failure_el.text or "")
    elif error_el is not None:
        outcome = "error"
        msg = error_el.get("message") or (error_el.text or "")
    elif skipped_el is not None:
        outcome = "skip"
        msg = skipped_el.get("message") or (skipped_el.text or "")
    else:
        outcome = "pass"
        msg = None

    # Blanked before truncating, so a cut can't leave half a typed value behind.
    failure_message = redact_call_log(msg.strip())[:FAILURE_MESSAGE_LIMIT] if msg else None

    result = {
        "nodeid": nodeid,
        "outcome": outcome,
        "duration": duration,
        "failure_message": failure_message,
        "screenshot": _screenshot_for(nodeid, artifacts_dir),
        "trace": _trace_for(nodeid, artifacts_dir),
    }
    # conftest.py tags failures caused by the unit itself being unhealthy
    # (SystemBadStateError) as failure_kind=system — kept apart from
    # ordinary test failures in the history and the dashboard.
    if outcome in ("fail", "error"):
        for prop in tc.iter("property"):
            if prop.get("name") == "failure_kind" and prop.get("value"):
                result["failure_kind"] = prop.get("value")
    # Tests using the run_metrics fixture (run_metrics.py) attach the path
    # of their full metrics file; history keeps it minus per-second series.
    for prop in tc.iter("property"):
        if prop.get("name") == "metrics" and prop.get("value"):
            result.update(_metrics_for(prop.get("value")))
    return result


def _metrics_for(rel_path: str) -> dict:
    """{"metrics": digest, "metrics_file": path} for a run_metrics file, or
    {} if it can't be read (never let collection fail over it)."""
    try:
        record = json.loads((ROOT / rel_path).read_text())
    except Exception:
        return {}
    # Same as run_metrics.history_digest (inlined: this script also runs
    # standalone, without the repo root on sys.path).
    digest = {k: v for k, v in record.items() if k != "runs"}
    digest["runs"] = [
        {k: v for k, v in run.items() if k != "series"} for run in record.get("runs", [])
    ]
    return {"metrics": digest, "metrics_file": rel_path}


def _next_run_code(history_dir: Path = DEFAULT_HISTORY_DIR) -> str:
    """Mint the next short human-facing run code (`RUN-<n>`) from a tiny
    counter file, `results/history/.run_seq` — a plain text integer, the
    last code issued. Lock-guarded read-increment-write (see
    _lock_run_seq_file/_unlock_run_seq_file above — fcntl.flock on
    macOS/Linux, msvcrt.locking on Windows) so two pytest sessions
    finishing at the same moment (e.g. the webapp triggering back-to-back
    iterations) never mint the same code.

    Also the sequence backfill (`scripts/backfill_run_codes.py`) builds
    on: calling this repeatedly just keeps counting up from wherever the
    file was left, so new runs and backfilled old runs share one
    collision-free sequence.
    """
    history_dir.mkdir(parents=True, exist_ok=True)
    seq_path = history_dir / RUN_SEQ_FILENAME
    seq_path.touch(exist_ok=True)  # ensure it exists so "r+" below can open it
    if seq_path.stat().st_size == 0:
        # msvcrt.locking locks a byte range, not the whole file — it needs
        # at least one byte to exist at that range on a brand-new file, or
        # Windows raises rather than just locking an empty extent.
        seq_path.write_text("0")
    with open(seq_path, "r+") as f:
        _lock_run_seq_file(f)
        try:
            f.seek(0)
            raw = f.read().strip()
            try:
                n = int(raw) if raw else 0
            except ValueError:
                n = 0  # corrupt/hand-edited counter file — never fail collection over it
            n += 1
            f.seek(0)
            f.truncate()
            f.write(str(n))
        finally:
            _unlock_run_seq_file(f)
    return f"RUN-{n}"


def build_summary(
    junit_path: Path = DEFAULT_JUNIT,
    markers: str = "",
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    run_time: Optional[datetime] = None,
    batch_id: Optional[str] = None,
    history_dir: Path = DEFAULT_HISTORY_DIR,
    target_version: Optional[str] = None,
) -> Optional[dict]:
    """Parse junit_path into a history summary dict, or None if it can't be
    read/parsed (missing file, no tests ran, malformed XML).

    `target_version` is stored as given: the caller that ran against the box
    looks it up (ntg_version()); this never signs in to anything."""
    if not junit_path.exists():
        return None

    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError:
        return None

    # junit's root is <testsuites> wrapping one or more <testsuite> — pytest
    # only ever writes one, but don't assume it.
    suites = root.findall("testsuite") if root.tag == "testsuites" else [root]
    if not suites:
        return None

    tests = []
    total_duration = 0.0
    for suite in suites:
        total_duration += float(suite.get("time", 0.0) or 0.0)
        for tc in suite.findall("testcase"):
            tests.append(_parse_testcase(tc, artifacts_dir))

    if not tests:
        return None

    now = run_time or datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    run_code = _next_run_code(history_dir)

    summary = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "run_code": run_code,
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": _git("rev-parse", "--short", "HEAD") or "unknown",
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD") or "unknown",
        "markers": markers or "",
        "target": os.environ.get("NETROPY_URL", ""),
        "target_version": target_version,
        "duration": round(total_duration, 3),
        "tests": tests,
    }
    if batch_id:
        summary["batch_id"] = batch_id
    return summary


def ntg_version() -> Optional[str]:
    """The NTG firmware this run was against (e.g. "5.0.9"), so history can
    tell builds apart. Signs in to NETROPY_URL, so only collect() calls it,
    and only when a real run left results to write (conftest.py's
    sessionfinish hook and _main() pass it as version_lookup). Best effort:
    None if the unit can't be asked."""
    try:
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from libraries.ntg_api import NtgApi

        api = NtgApi(os.environ["NETROPY_URL"], os.environ["NETROPY_USER"], os.environ["NETROPY_PASS"],
                     timeout=5)
        return api.system().get("version")
    except Exception:
        return None


def write_summary(summary: dict, history_dir: Path = DEFAULT_HISTORY_DIR) -> Path:
    history_dir.mkdir(parents=True, exist_ok=True)
    out_path = history_dir / f"{summary['run_id']}.json"
    # Extremely unlikely (same-second collisions) but cheap to guard: don't
    # clobber a real prior run's file if two collections land in the same
    # second (e.g. two quick pytest invocations back to back).
    suffix = 2
    while out_path.exists():
        out_path = history_dir / f"{summary['run_id']}-{suffix}.json"
        suffix += 1
    out_path.write_text(json.dumps(summary, indent=2, sort_keys=False) + "\n")
    return out_path


def collect(
    junit_path: Path = DEFAULT_JUNIT,
    history_dir: Path = DEFAULT_HISTORY_DIR,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    markers: str = "",
    batch_id: Optional[str] = None,
    target_version: Optional[str] = None,
    version_lookup: Optional[Callable[[], Optional[str]]] = None,
) -> Optional[Path]:
    """High-level entry point: parse + write. Returns the written path, or
    None if there was nothing collectible (never raises). Stores
    target_version as given; with none, calls version_lookup (a real run
    passes ntg_version, which signs in to the box) only once there is a
    summary to write, so a session that ran nothing never signs in."""
    if batch_id is None:
        batch_id = os.environ.get("NETROPY_WEBAPP_BATCH_ID")
    summary = build_summary(
        junit_path,
        markers=markers,
        artifacts_dir=artifacts_dir,
        batch_id=batch_id,
        history_dir=history_dir,
        target_version=target_version,
    )
    if summary is None:
        return None
    if target_version is None and version_lookup is not None:
        summary["target_version"] = version_lookup()
    return write_summary(summary, history_dir)


def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--markers",
        default="",
        help="The -m marker expression this run used (not recoverable from "
        "junit.xml itself — the live conftest hook knows this directly; "
        "pass it explicitly for a manual/standalone collection).",
    )
    parser.add_argument("--junit", type=Path, default=DEFAULT_JUNIT)
    parser.add_argument("--history-dir", type=Path, default=DEFAULT_HISTORY_DIR)
    parser.add_argument("--artifacts-dir", type=Path, default=DEFAULT_ARTIFACTS_DIR)
    args = parser.parse_args()

    path = collect(
        junit_path=args.junit,
        history_dir=args.history_dir,
        artifacts_dir=args.artifacts_dir,
        markers=args.markers,
        version_lookup=ntg_version,
    )
    if path is None:
        print(f"collect_run: nothing to collect from {args.junit} (missing or empty)")
        return 1
    print(f"collect_run: wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
