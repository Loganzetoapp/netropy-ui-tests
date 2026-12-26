"""The run-history format (results/history/<run-id>.json) and the one
loader every reader uses: the report (build_report), the dashboard
(webapp.persistence) and the spreadsheet (excel_report).

Schema versions:
  1  every file written before the field existed (no "schema_version").
  2  collect_run's summaries from 2026-12-24: the same keys, plus
     "schema_version". A reader that needs to tell them apart calls
     schema_version(run).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List

SCHEMA_VERSION = 2


def schema_version(run: dict) -> int:
    """The version a run was written with: the stored value, else 1."""
    return run.get("schema_version", 1)


def load_runs(history_dir: Path) -> List[dict]:
    """Every run in history_dir, in filename (run id) order. A file that
    isn't JSON, or isn't a dict with run_id and tests, is skipped with a
    warning on stderr: one bad file (a partial write, a hand edit) must not
    take a reader down. Never raises; a missing folder is no runs."""
    runs = []
    for path in sorted(Path(history_dir).glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except (ValueError, OSError) as exc:  # ValueError covers bad JSON and bad UTF-8
            print(f"history: WARNING skipping unreadable {path}: {exc}", file=sys.stderr)
            continue
        if not isinstance(data, dict) or "tests" not in data or "run_id" not in data:
            print(f"history: WARNING skipping malformed {path}", file=sys.stderr)
            continue
        runs.append(data)
    return runs
