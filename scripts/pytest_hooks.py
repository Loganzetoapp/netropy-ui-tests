"""The suite's pytest hooks: the safety markers, skips for busy ports, Stop
from the web dashboard, one run at a time on the lab boxes, and the run
history. tests/conftest.py registers them, so they run for every pytest run
of tests/, and not for the unit suites. scripts/tests/test_pytest_hooks.py
runs them for real in a throwaway project.

Reads no environment variable at import: the box and its credentials are
the root conftest.py's business."""
import pytest

from libraries.errors import PortsBusyError, SystemBadStateError
from libraries.lab_lock import BUSY_EXIT_CODE, LabLock, LabLockError
from libraries.stop_request import stop_requested

# --- the safety marker rule (CLAUDE.md "Markers", scripts/safety_markers.py) ---
_deselected_stateful = []
_selected_count = []


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Every test is exactly one of hardware_free / stateful. Checked on
    everything collected, before -m deselects anything, so a test missing
    its marker can't slip past a run that wouldn't have selected it."""
    from scripts.safety_markers import problems

    found = problems((item.nodeid, {m.name for m in item.iter_markers()}) for item in items)
    if found:
        raise pytest.UsageError("\n".join(found))


def pytest_deselected(items):
    _deselected_stateful.extend(item for item in items if item.get_closest_marker("stateful"))


def pytest_collection_finish(session):
    _selected_count[:] = [len(session.items)]


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """A plain `pytest <a traffic test>` selects nothing under the default
    -m: say why and how to run it, instead of a bare "0 selected"."""
    from scripts.safety_markers import default_marker_hint

    hint = default_marker_hint(config.getoption("markexpr") or "",
                               selected=(_selected_count or [0])[0],
                               deselected_stateful=len(_deselected_stateful))
    if hint:
        terminalreporter.write_line(hint, yellow=True, bold=True)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Stop pressed on the web dashboard (libraries/stop_request.py): start no
    further test. The session ends normally from here, so session-scoped
    fixtures still tear down (a borrowed WAN engine is handed back)."""
    if stop_requested():
        pytest.exit("Stopped from the dashboard", returncode=2)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Expose each phase's report as item.rep_<phase> (the page fixture's
    screenshot/trace logic reads rep_call — nothing set it before, so it
    treated every test as failed), and tag SystemBadStateError failures
    with a `failure_kind=system` junit property for the run history."""
    outcome = yield
    rep = outcome.get_result()
    if call.excinfo is not None and call.excinfo.errisinstance(PortsBusyError):
        # Shared box: someone else holds the ports. Not a failure; skip.
        rep.outcome = "skipped"
        rep.longrepr = (str(item.fspath), item.location[1], f"Skipped: {call.excinfo.value}")
    setattr(item, f"rep_{rep.when}", rep)
    if call.excinfo is not None and call.excinfo.errisinstance(SystemBadStateError):
        # On the item, not this report: junitxml writes properties from the
        # teardown report, which copies item.user_properties when created.
        item.user_properties.append(("failure_kind", "system"))


_LAB_LOCK = pytest.StashKey[LabLock]()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    """One pytest run at a time on the lab boxes (libraries/lab_lock.py): a
    second run exits with BUSY_EXIT_CODE before any test, naming the run
    that holds the lock (or the lock file it can't use). Listing tests (--collect-only: the web dashboard's
    case list, make check's collect guard) isn't a run and never takes it.
    pytest_sessionfinish gives it back; the OS does if the run dies."""
    if session.config.getoption("collectonly", default=False):
        return
    lock = LabLock()
    try:
        lock.acquire()
    except LabLockError as exc:
        pytest.exit(str(exc), returncode=BUSY_EXIT_CODE)
    session.config.stash[_LAB_LOCK] = lock


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    """Results dashboard wire-up: after every session, collect this run's
    results/junit.xml into results/history/<run-id>.json, then rebuild
    results/index.html from the full history — "pytest ... -> history
    written -> report rebuilt", zero extra steps.

    A conftest hook (rather than a separate wrapper script) so this fires
    for every invocation shape this suite actually uses — plain `pytest`,
    `python -m pytest`, from a Makefile target, from CI — without anyone
    having to remember to call a wrapper. trylast=True so this runs after
    pytest's own junitxml plugin (also a pytest_sessionfinish hook) has
    finished writing results/junit.xml; hook order across plugins isn't
    otherwise guaranteed, and reading before it's written would silently
    collect nothing or a stale run.

    Deliberately never lets a reporting failure affect the actual test
    run's outcome — this is best-effort bookkeeping bolted on after the
    fact, not part of the suite itself. See scripts/collect_run.py and
    scripts/build_report.py for the real logic.
    """
    try:
        if session.config.getoption("collectonly", default=False):
            return  # listing tests (e.g. the web dashboard's case list) isn't a run
        try:
            from scripts import build_report, collect_run

            markers = session.config.getoption("markexpr", default="") or ""
            written = collect_run.collect(markers=markers, version_lookup=collect_run.ntg_version)
            if written is not None:
                build_report.build()
        except Exception as exc:  # never fail the run over reporting
            print(f"\n[results dashboard] WARNING: history/report step failed: {exc}")
    finally:
        # After the history write, so the run code (results/history/.run_seq) is minted under the lock.
        lock = session.config.stash.get(_LAB_LOCK, None)
        if lock is not None:
            lock.release()
