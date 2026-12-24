"""The collect guard for `make check`: collect every test (no lab, no
browser) and compare the IDs with scripts/reference/nodeids.txt.

Fails when a test ID went missing, a new one isn't recorded in the
reference, a test file doesn't import (it would otherwise just show up
as fewer IDs), or collecting changed anything under results/.

    python scripts/collect_guard.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = REPO_ROOT / "scripts" / "reference" / "nodeids.txt"
NEW = "new (add to scripts/reference/nodeids.txt in the same commit): "
# Collection must not need the lab's sign-in: placeholders where .env or the
# environment doesn't set them (CI has no .env). Nothing connects anyway:
# scripts.no_network blocks it.
PLACEHOLDER_ENV = {"NETROPY_URL": "http://127.0.0.1:9", "NETROPY_USER": "ci", "NETROPY_PASS": "ci"}

_ID = re.compile(r"^\S+\.py::")
_IMPORT_ERROR = re.compile(r"^_+ ERROR collecting (\S+) _+$", re.M)


def compare(reference: List[str], collected: List[str], collect_errors: List[str]) -> List[str]:
    """Problem lines: collection errors, then missing IDs, then new ones."""
    ref, got = set(reference), set(collected)
    return ([f"collection error: {path}" for path in collect_errors]
            + [f"missing: {nodeid}" for nodeid in sorted(ref - got)]
            + [f"{NEW}{nodeid}" for nodeid in sorted(got - ref)])


def parse_collect_output(out: str) -> Tuple[List[str], List[str]]:
    """The test IDs and the files that failed to import, from
    `pytest --collect-only -q` output."""
    ids = [line.rstrip() for line in out.splitlines() if _ID.match(line)]
    errors = list(dict.fromkeys(_IMPORT_ERROR.findall(out)))
    return ids, errors


def collect_command() -> List[str]:
    # The same collection as scripts/reference/nodeids.txt was made with (every
    # marker, no addopts so no junit.xml), with the network blocked and every
    # file tried even after one fails to import.
    return [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "", "-o", "addopts=",
            "-p", "no:cacheprovider", "-p", "scripts.no_network", "--continue-on-collection-errors"]


def _results_status() -> str:
    return subprocess.run(["git", "status", "--porcelain", "results/"], cwd=REPO_ROOT,
                          capture_output=True, text=True, check=True).stdout


def main() -> int:
    before = _results_status()
    env = dict(os.environ)
    for key, value in PLACEHOLDER_ENV.items():
        env.setdefault(key, value)
    proc = subprocess.run(collect_command(), cwd=REPO_ROOT, env=env, capture_output=True, text=True)
    ids, errors = parse_collect_output(proc.stdout)
    reference = [line for line in REFERENCE.read_text().splitlines() if line.strip()]
    problems = compare(reference, ids, errors)
    if proc.returncode != 0 and not errors:
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-15:])
        problems.append(f"pytest --collect-only exited {proc.returncode}:\n{tail}")
    after = _results_status()
    if after != before:
        problems.append(f"collecting changed results/ (git status before/after):\n{before or '(clean)'}\n{after}")
    if problems:
        print("collect guard: FAILED")
        print("\n".join(problems))
        return 1
    print(f"collect guard: {len(ids)} test IDs match scripts/reference/nodeids.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
