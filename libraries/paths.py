"""Every path under results/, in one place. Imports only pathlib, so
scripts/ and webapp/ can use it without loading Playwright or .env."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"
HISTORY_DIR = RESULTS_DIR / "history"  # one JSON summary per run (committed)
ARTIFACTS_DIR = RESULTS_DIR / "artifacts"  # screenshots and traces of failures
METRICS_DIR = RESULTS_DIR / "metrics"  # per-test run measurements (git-ignored)
EXCEL_DIR = RESULTS_DIR / "excel"
JUNIT_PATH = RESULTS_DIR / "junit.xml"
REPORT_HTML = RESULTS_DIR / "index.html"
# The borrowed WAN engine's lease: where it stays (spec invariant 4).
LEASE_FILE = RESULTS_DIR / "wan-engine-borrowed.json"
LAB_LOCK = RESULTS_DIR / ".lab.lock"  # held by the pytest run using the lab boxes
