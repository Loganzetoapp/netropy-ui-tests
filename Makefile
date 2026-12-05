.PHONY: setup report excel excel-email run-dashboard

# One-time setup on a new machine: venv, Python deps, the Chromium browser
# Playwright drives, and a starter .env. Safe to re-run.
setup:
	bash scripts/setup.sh

# Rebuild results/index.html from whatever's already in results/history/,
# without running any tests. Normal test runs rebuild it automatically
# (see conftest.py's pytest_sessionfinish hook) — this is the manual path,
# e.g. after `git pull` brings in new history/*.json from someone else.
report:
	python scripts/build_report.py

# Excel sheet of the latest session's traffic runs (rate, frame size,
# frames, loss, delay, PASS/FAIL each) -> results/excel/<session>.xlsx.
# excel-email also sends it to REPORT_EMAIL_TO from .env.
excel:
	python scripts/excel_report.py

excel-email:
	python scripts/excel_report.py --email

# Launch the local test-runner web app. Must be -m (module), not a direct
# script path — webapp/app.py does `from webapp.catalog import ...`,
# which only resolves if the repo root (not webapp/) is on sys.path, and
# only `python -m webapp.app` (run from the repo root) does that.
run-dashboard:
	python -m webapp.app
