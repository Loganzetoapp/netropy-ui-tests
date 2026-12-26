.PHONY: setup report excel excel-email run-dashboard lint unit collect-guard selector-ratchet check

# The venv's Python when there is one (scripts/setup.sh makes it), else python3
# (stock macOS has no `python`). Every target uses it; CI passes PY=python.
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
# Unit suites run hermetic: no pytest.ini addopts (no junit.xml, no history), no
# browser plugin, and scripts/no_network.py blocks any connection off this machine.
UNIT_FLAGS = -o addopts="" -p no:playwright -p no:cacheprovider -p scripts.no_network -q

# Before each push: lint, the selector ratchet (no test file gained a
# selector), the unit suites, and the collect guard (every test ID in
# scripts/reference/nodeids.txt still collects; no file fails to import).
# No lab box, no browser; a few seconds.
check: lint selector-ratchet unit collect-guard

lint:
	$(PY) -m ruff check .

unit:
	$(PY) -m pytest scripts/tests --confcutdir=scripts $(UNIT_FLAGS)
	$(PY) -m pytest webapp/tests --confcutdir=webapp $(UNIT_FLAGS)
	$(PY) -m pytest libraries/tests --confcutdir=libraries $(UNIT_FLAGS)

collect-guard:
	$(PY) scripts/collect_guard.py

selector-ratchet:
	$(PY) scripts/selector_ratchet.py

# One-time setup on a new machine: venv, Python deps, the Chromium browser
# Playwright drives, and a starter .env. Safe to re-run.
setup:
	bash scripts/setup.sh

# Rebuild results/index.html from whatever's already in results/history/,
# without running any tests. Normal test runs rebuild it automatically
# (see pytest_sessionfinish in scripts/pytest_hooks.py) — this is the manual path,
# e.g. after `git pull` brings in new history/*.json from someone else.
report:
	$(PY) scripts/build_report.py

# Excel sheet of the latest session's traffic runs (rate, frame size,
# frames, loss, delay, PASS/FAIL each) -> results/excel/<session>.xlsx.
# excel-email also sends it to REPORT_EMAIL_TO from .env.
excel:
	$(PY) scripts/excel_report.py

excel-email:
	$(PY) scripts/excel_report.py --email

# Launch the local test-runner web app. Must be -m (module), not a direct
# script path — webapp/app.py does `from webapp.catalog import ...`,
# which only resolves if the repo root (not webapp/) is on sys.path, and
# only `python -m webapp.app` (run from the repo root) does that.
run-dashboard:
	$(PY) -m webapp.app
