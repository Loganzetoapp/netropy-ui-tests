"""Orchestrates running one test N times via real pytest subprocesses,
tracking live per-iteration status for the SSE endpoint in app.py.
Exactly one batch runs at a time, globally — enforced here, not just
suggested in the UI, since two people could otherwise fight over the
same lab hardware from two browser tabs.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from libraries.lab_lock import REFUSAL_PREFIXES
from webapp import failure_review

REPO_ROOT = Path(__file__).resolve().parent.parent

_OUTCOME_RANK = {"error": 3, "fail": 2, "pass": 1, "skip": 0}

_OUTCOME_TO_STATUS = {
    "pass": "passed",
    "fail": "failed",
    "error": "error",
    "skip": "skipped",
}


@dataclass
class IterationEvent:
    batch_id: str
    iteration: int
    total: int
    status: str
    detail: Optional[str] = None
    run_code: Optional[str] = None


@dataclass
class BatchCompleteEvent:
    batch_id: str
    passed: int
    total: int
    stopped: Optional[str] = None  # STOP_GRACEFUL / STOP_FORCE when Stop ended the batch


class AlreadyRunningError(Exception):
    pass


# Stop (see TestRunner.stop). Graceful = the batch's stop file
# (libraries/stop_request.py): pytest starts no further test, and a test waiting
# for its run fails at its next check, so its finally blocks and fixture
# teardowns run (testbed deleted, emulator path removed, a borrowed engine
# handed back). Not Ctrl-C: that lands inside a Playwright call and leaves
# the cleanup hanging (seen 2026-11-02). Force = kill pytest and everything
# it started, now: nothing gets cleaned up.
STOP_GRACEFUL = "graceful"
STOP_FORCE = "force"
# How long a graceful stop may take before the runner forces it anyway: the
# test may be inside one UI wait (up to 90 s) before its next check, then
# cleanup deletes a testbed and restores the emulator (about a minute).
GRACEFUL_STOP_TIMEOUT_S = 300
_STOPPED_DETAIL = {
    STOP_GRACEFUL: "Stopped from the dashboard. The test's cleanup ran (testbed deleted, "
                   "emulator put back); anything after this was not run.",
    STOP_FORCE: "Force-stopped from the dashboard: cleanup was skipped. Check the NTG for a "
                "leftover testbed holding ports and the WAN emulator for a leftover path.",
}


@dataclass
class _Batch:
    id: str
    nodeid: str
    marker: str
    repeat_count: int
    headed: bool = False
    target_url: Optional[str] = None
    timeout_s: int = 600
    # More environment for its pytests: the chosen box's WAN emulator
    # pairing (webapp/targets.py run_env).
    extra_env: dict = field(default_factory=dict)
    events: "queue.Queue" = field(default_factory=queue.Queue)
    done: bool = False
    iteration: int = 0
    proc: Optional[subprocess.Popen] = None  # the running pytest (real runs only)
    stopping: Optional[str] = None  # STOP_GRACEFUL / STOP_FORCE once Stop was pressed
    stop_file: Optional[Path] = None  # NETROPY_STOP_FILE for this batch's pytests

    def request_stop(self) -> None:
        if self.stop_file is not None:
            self.stop_file.parent.mkdir(parents=True, exist_ok=True)
            self.stop_file.write_text("stop\n")


def _kill_tree(proc: subprocess.Popen) -> None:
    """pytest and everything it started (Playwright's driver, the browser):
    they share pytest's process group (start_new_session)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _snapshot_history_files(history_dir: Path) -> set[Path]:
    """The set of history files that exist right before an iteration's
    subprocess runs, so the file(s) that subprocess itself produces can
    be told apart from anything already sitting in the directory. See
    _new_history_file — this is the other half of that guard."""
    if not history_dir.exists():
        return set()
    return set(history_dir.glob("*.json"))


def _new_history_file(history_dir: Path, before: set[Path]) -> Optional[Path]:
    """Pick the newest history file that did NOT already exist in `before`.

    Bug fix: picking the newest file in the directory purely by mtime, with
    no check that it was actually produced by the iteration that just ran,
    is unsafe. If the triggered pytest subprocess
    fails to produce a new history file at all (e.g. a missing/rotated
    .env taking the whole session out at conftest import time, a
    collection/usage error, or build_summary returning None because
    nothing ran), the old code would silently fall back to the PRIOR
    iteration's (or even a previous batch's) file — and since all
    iterations of one batch share the same nodeid, that stale file's
    entry would match and get reported as the current iteration's
    outcome. A run that never happened could be silently reported as
    "passed". This only ever considers files that are new since `before`,
    so a subprocess that produces nothing yields None here, which the
    caller must treat as a genuine error, never a stale-file fallback."""
    after = _snapshot_history_files(history_dir)
    new_files = after - before
    if not new_files:
        return None
    return max(new_files, key=lambda p: p.stat().st_mtime)


def _run_code_for(history_file: Path) -> Optional[str]:
    """Read `run_code` back out of a session's history JSON — same
    defensive style as `_find_test_result`: any read/parse failure just
    yields None, since a missing/malformed run_code must never break
    iteration status reporting."""
    try:
        data = json.loads(history_file.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return data.get("run_code")


def _lab_lock_refusal(completed) -> Optional[str]:
    """The lab lock's message, if it refused this run (another pytest run
    holds it, or its file can't be used) and the run exited before running
    anything (scripts/pytest_hooks.py's pytest_sessionstart)."""
    for line in (getattr(completed, "stderr", None) or "").splitlines():
        for prefix in REFUSAL_PREFIXES:
            if prefix in line:
                return line[line.index(prefix):].strip()
    return None


def _find_test_result(history_file: Path, nodeid: str) -> Optional[dict]:
    """Match a triggering nodeid (constructed without a browser-parametrize
    suffix, see catalog.py) against the nodeid actually recorded by
    pytest-playwright, which always carries a `[chromium]`-style suffix.
    Falls back to an exact match in case a nodeid is ever recorded without
    a suffix (e.g. a different browser engine config, or a future
    non-parametrized test).

    A whole parametrized test records one entry per case; the worst one
    (error, then fail, then pass, then skip) stands for the run, so one
    failing case out of 70 isn't reported as a pass."""
    data = json.loads(history_file.read_text())
    matches = [test for test in data.get("tests", [])
               if test["nodeid"] == nodeid or test["nodeid"].startswith(nodeid + "[")]
    if not matches:
        return None
    return max(matches, key=lambda t: _OUTCOME_RANK.get(t.get("outcome"), 0))


def _persist_iteration_artifacts(
    history_file: Path,
    test_result: dict,
    batch_id: str,
    iteration: int,
    repo_root: Path,
) -> None:
    """Copy this iteration's screenshot/trace out of results/artifacts into
    a batch-scoped, permanent location, and rewrite the stored paths in
    the history JSON on disk to point there.

    Bug fix: pytest-playwright ships a session-scoped, autouse
    `delete_output_dir` fixture that shutil.rmtrees the --output directory
    (results/artifacts) at the START of every pytest session. Every
    webapp-triggered iteration is its own pytest subprocess/session, so
    iteration N of a batch deletes iterations 1..N-1's screenshots/traces,
    and any later run of any test deletes every earlier batch's artifacts
    too. This must run right after each iteration's subprocess completes
    (before the next iteration's subprocess can wipe results/artifacts
    again), not batched at the end.

    Downstream readers (persistence.list_batches, /api/results, the
    frontend Results page) need no changes — they just read whatever path
    is in the JSON file, and this makes that path durable.
    """
    results_dir = repo_root / "results"
    dest_dir = results_dir / "webapp-artifacts" / batch_id / str(iteration)
    stored_nodeid = test_result.get("nodeid")
    new_paths: dict[str, Optional[str]] = {}

    for key in ("screenshot", "trace"):
        rel_path = test_result.get(key)
        if not rel_path:
            continue  # nothing to copy — passed cleanly, leave untouched
        source = results_dir / rel_path
        if not source.exists():
            # Defensive only — expected to exist since we're copying it
            # immediately after the subprocess that produced it finished.
            # Never let a missing artifact break pass/fail reporting.
            print(f"webapp runner: artifact missing, cannot preserve: {source}")
            new_paths[key] = None
            continue
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / Path(rel_path).name
            shutil.copy2(source, dest)
        except OSError as exc:
            print(f"webapp runner: failed to preserve artifact {source}: {exc}")
            continue
        new_paths[key] = str(dest.relative_to(results_dir))

    if not new_paths:
        return

    data = json.loads(history_file.read_text())
    for test in data.get("tests", []):
        if test.get("nodeid") == stored_nodeid:
            test.update(new_paths)
            test_result.update(new_paths)
            break
    history_file.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")


class TestRunner:
    def __init__(
        self,
        repo_root: Path = REPO_ROOT,
        history_dir: Optional[Path] = None,
        subprocess_run=None,
        findings_path: Optional[Path] = None,
    ):
        self._repo_root = repo_root
        self._history_dir = history_dir or (repo_root / "results" / "history")
        # Tests inject a fake; real runs go through _run_pytest, which keeps
        # the process so Stop can reach it.
        self._subprocess_run = subprocess_run or self._run_pytest
        self._lock = threading.Lock()
        self._active: Optional[_Batch] = None
        self._batches: dict[str, _Batch] = {}
        self._findings_path = findings_path or (repo_root / "netropy-ui-findings.md")
        # None = disabled (the default: raw pending-review queue, no API
        # call). Deliberately not read from ANTHROPIC_API_KEY here — see
        # webapp/app.py's __main__ block, which enables this after
        # load_dotenv() runs, the same pattern used for the auth
        # middleware, so importing this module never depends on ambient
        # .env state.
        self._review_client = None

    def enable_failure_review(self, client) -> None:
        """Turn on automatic Claude review of failed/error iterations —
        each one gets its evidence (screenshot + trace summary) sent to
        `client` and the resulting finding appended straight to
        netropy-ui-findings.md, no Claude Code session required. `client`
        is any object exposing `.messages.create(...)` shaped like
        `anthropic.Anthropic()`."""
        self._review_client = client

    def start(
        self,
        nodeid: str,
        marker: str,
        repeat_count: int,
        headed: bool = False,
        target_url: Optional[str] = None,
        timeout_s: int = 600,
        extra_env: Optional[dict] = None,
    ) -> str:
        with self._lock:
            if self._active is not None and not self._active.done:
                raise AlreadyRunningError(
                    "A test is already running — try again in a moment."
                )
            batch = _Batch(
                id=str(uuid.uuid4()),
                nodeid=nodeid,
                marker=marker,
                repeat_count=repeat_count,
                headed=headed,
                target_url=target_url,
                timeout_s=timeout_s,
                extra_env=dict(extra_env or {}),
            )
            batch.stop_file = self._repo_root / "results" / ".stop" / batch.id
            self._active = batch
            self._batches[batch.id] = batch
        thread = threading.Thread(target=self._run_batch, args=(batch,), daemon=True)
        thread.start()
        return batch.id

    def events(self, batch_id: str):
        """Blocking generator the SSE endpoint iterates — yields
        IterationEvents then one final BatchCompleteEvent."""
        batch = self._batches[batch_id]
        while True:
            item = batch.events.get()
            yield item
            if isinstance(item, BatchCompleteEvent):
                return

    def active(self) -> Optional[dict]:
        """The batch running now (whoever started it), for the dashboard's
        run bar; None when nothing runs."""
        with self._lock:
            batch = self._active
            if batch is None or batch.done:
                return None
            return {"batch_id": batch.id, "nodeid": batch.nodeid, "iteration": batch.iteration,
                    "total": batch.repeat_count, "stopping": batch.stopping}

    def stop(self, force: bool = False) -> Optional[str]:
        """Stop the running batch: no further iterations, and the current
        pytest stops at its next safe point (graceful: its cleanup runs; if
        that takes over GRACEFUL_STOP_TIMEOUT_S it's forced) or, with
        `force`, is killed with everything it started. Returns the stop
        level, None when nothing was running."""
        with self._lock:
            batch = self._active
            if batch is None or batch.done:
                return None
            if batch.stopping == STOP_FORCE:
                return STOP_FORCE
            already = batch.stopping
            batch.stopping = STOP_FORCE if force else STOP_GRACEFUL
            proc = batch.proc
        if not force and already is None:
            batch.request_stop()
        if proc is not None and proc.poll() is None:
            if force:
                _kill_tree(proc)
            elif already is None:
                timer = threading.Timer(GRACEFUL_STOP_TIMEOUT_S, self._force_if_running,
                                        args=(batch, proc))
                timer.daemon = True
                timer.start()
        return batch.stopping

    @staticmethod
    def _force_if_running(batch: _Batch, proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            batch.stopping = STOP_FORCE
            _kill_tree(proc)

    def _run_pytest(self, cmd, cwd, env, capture_output, text, timeout):
        """subprocess.run, but the process is kept on the active batch (so
        Stop can reach it) and runs in its own process group (so a force
        stop or a timeout also ends the browser it started). A timeout is a
        graceful stop first, like the Stop button."""
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=text, start_new_session=True)
        with self._lock:
            batch = self._active
            if batch is not None:
                batch.proc = proc
                stopping = batch.stopping
        if batch is not None and stopping == STOP_FORCE:  # pressed while pytest was starting
            _kill_tree(proc)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            if batch is not None:
                batch.request_stop()
            try:
                proc.communicate(timeout=GRACEFUL_STOP_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                _kill_tree(proc)
                proc.communicate()
            raise
        return subprocess.CompletedProcess(cmd, proc.returncode, out, err)

    def _run_batch(self, batch: _Batch) -> None:
        passed = 0
        for i in range(1, batch.repeat_count + 1):
            if batch.stopping:
                break
            batch.iteration = i
            batch.events.put(IterationEvent(batch.id, i, batch.repeat_count, "running"))
            env = {**os.environ, "NETROPY_WEBAPP_BATCH_ID": batch.id,
                   "NETROPY_STOP_FILE": str(batch.stop_file)}
            if batch.target_url:
                # conftest.py's load_dotenv() doesn't override variables
                # already in the environment, so this wins over .env.
                env["NETROPY_URL"] = batch.target_url
            env.update(batch.extra_env)
            before = _snapshot_history_files(self._history_dir)
            test_result: Optional[dict] = None
            run_code: Optional[str] = None
            refused = False
            cmd = [sys.executable, "-m", "pytest", batch.nodeid, "-m", batch.marker]
            if batch.headed:
                cmd.append("--headed")
            try:
                completed = self._subprocess_run(
                    cmd,
                    cwd=self._repo_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=batch.timeout_s,
                )
                history_file = _new_history_file(self._history_dir, before)
                test_result = (
                    _find_test_result(history_file, batch.nodeid) if history_file else None
                )
                run_code = _run_code_for(history_file) if history_file else None
                if test_result is None:
                    status = "error"
                    refusal = _lab_lock_refusal(completed)
                    refused = refusal is not None
                    detail = refusal or "No result recorded for this run"
                else:
                    status = _OUTCOME_TO_STATUS.get(test_result["outcome"], "error")
                    detail = test_result.get("failure_message")
                    try:
                        _persist_iteration_artifacts(
                            history_file, test_result, batch.id, i, self._repo_root
                        )
                    except Exception as exc:
                        # Artifact preservation is best-effort — never let
                        # it break pass/fail reporting for this iteration.
                        print(f"webapp runner: artifact preservation failed: {exc}")
            except subprocess.TimeoutExpired:
                status, detail = "error", f"Timed out after {batch.timeout_s // 60} minutes"
            except Exception as exc:
                status, detail = "error", str(exc)
            batch.proc = None

            if batch.stopping:
                status, detail = "stopped", _STOPPED_DETAIL[batch.stopping]
            if status == "passed":
                passed += 1
            batch.events.put(
                IterationEvent(batch.id, i, batch.repeat_count, status, detail, run_code)
            )

            if refused:
                break  # the lab lock refused it: not a finding, and the next iteration would be refused too
            if status in ("failed", "error"):
                self._queue_failure_review(batch.nodeid, detail, test_result)
            if batch.stopping:
                break

        batch.done = True
        try:
            batch.stop_file.unlink()
        except FileNotFoundError:
            pass
        with self._lock:
            if self._active is batch:
                self._active = None
        batch.events.put(BatchCompleteEvent(batch.id, passed, batch.repeat_count, batch.stopping))

    def _queue_failure_review(
        self, nodeid: str, detail: Optional[str], test_result: Optional[dict]
    ) -> None:
        """Best-effort: get this failed iteration's evidence into
        netropy-ui-findings.md. When automatic review is enabled (see
        enable_failure_review), that means asking Claude for a written
        finding; otherwise it means the raw pending-review queue (no API
        call — see failure_review.py). Any failure here (malformed trace,
        disk error, bad API key, network error, ...) is logged and
        swallowed — a failure logging a failure must never itself break
        run reporting. If the API call specifically fails, this falls
        back to the raw queue rather than losing the evidence outright."""
        screenshot_rel = test_result.get("screenshot") if test_result else None
        trace_rel = test_result.get("trace") if test_result else None
        trace_path = (self._repo_root / "results" / trace_rel) if trace_rel else None

        if self._review_client is not None:
            screenshot_path = (
                (self._repo_root / "results" / screenshot_rel) if screenshot_rel else None
            )
            try:
                review_text = failure_review.review_failure(
                    nodeid, detail, screenshot_path, trace_path, self._review_client
                )
                failure_review.append_reviewed_finding(
                    self._findings_path, nodeid, review_text, screenshot_rel, trace_rel
                )
                return
            except Exception as exc:
                print(f"webapp runner: automated failure review failed, falling back to the pending-review queue: {exc}")

        try:
            failure_review.queue_pending_review(
                self._findings_path, nodeid, detail, screenshot_rel, trace_rel, trace_path
            )
        except Exception as exc:
            print(f"webapp runner: queuing failure review failed: {exc}")
