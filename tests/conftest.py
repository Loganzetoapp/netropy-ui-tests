"""Registers the suite's pytest hooks for every run of tests/. The hooks are in
scripts/pytest_hooks.py, the shared fixtures in the root conftest.py."""
from scripts.pytest_hooks import (  # noqa: F401
    pytest_collection_finish,
    pytest_collection_modifyitems,
    pytest_deselected,
    pytest_runtest_makereport,
    pytest_runtest_setup,
    pytest_sessionfinish,
    pytest_sessionstart,
    pytest_terminal_summary,
)
