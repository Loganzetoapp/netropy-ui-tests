"""The cases of a parametrized test ("...::test_x[chromium-UDP-1500B-1host]"),
listed by pytest itself. catalog.py reads source with the AST, so it can't
count cases built in code (a generator, a loop over a dict); pytest's
--collect-only can. Collection only imports the test files:
scripts/pytest_hooks.py records no history for a collect-only session, and nothing talks to the
box. Results are cached until the test's file changes.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
COLLECT_TIMEOUT_S = 60

_cache: dict[str, tuple[float, list[str]]] = {}


class CollectError(Exception):
    pass


def list_cases(
    nodeid: str,
    marker: str,
    repo_root: Path = REPO_ROOT,
    subprocess_run: Callable = subprocess.run,
) -> list[str]:
    """Every case nodeid of the test `nodeid` (no "[...]" suffix), in
    pytest's order. `marker` is the test's safety marker: pytest.ini
    deselects nothing by it, but -m keeps the listing to what a run of
    that marker would execute."""
    path = repo_root / nodeid.split("::")[0]
    mtime = path.stat().st_mtime
    hit = _cache.get(nodeid)
    if hit and hit[0] == mtime:
        return hit[1]
    # -o addopts= : no junit.xml written (pytest.ini's addopts) for a listing.
    cmd = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
           "-o", "addopts=", "-m", marker, nodeid]
    try:
        out = subprocess_run(cmd, cwd=repo_root, capture_output=True, text=True,
                             timeout=COLLECT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise CollectError(f"Listing the cases took over {COLLECT_TIMEOUT_S} s")
    cases = [line.strip() for line in out.stdout.splitlines()
             if line.strip().startswith(nodeid + "[")]
    if not cases:
        tail = (out.stdout + out.stderr).strip().splitlines()
        raise CollectError(tail[-1] if tail else "no cases found")
    _cache[nodeid] = (mtime, cases)
    return cases


def case_label(case_nodeid: str) -> str:
    """"...::test_x[chromium-UDP-1500B-1host]" -> "UDP-1500B-1host"; the
    browser prefix pytest-playwright adds is the same on every case."""
    params = case_nodeid[case_nodeid.index("[") + 1:-1]
    for browser in ("chromium-", "firefox-", "webkit-"):
        if params.startswith(browser):
            return params[len(browser):]
    return params
