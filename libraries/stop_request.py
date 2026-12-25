"""Stop from the web dashboard. webapp/runner.py gives each pytest it starts
a NETROPY_STOP_FILE path and creates that file when someone presses Stop.

It's checked only between browser calls: before each test (scripts/pytest_hooks.py
ends the session there) and in the library's long waits (RunPage's wait for
a saved run), where StopRequested fails the test like any error, so its
finally blocks and fixture teardowns run with a working browser: testbed
deleted, emulator path removed, a borrowed engine handed back. Ctrl-C would
land inside a Playwright call instead and leave the cleanup hanging.
"""
import os
from pathlib import Path


class StopRequested(Exception):
    """Someone pressed Stop on the dashboard."""


def stop_requested() -> bool:
    path = os.environ.get("NETROPY_STOP_FILE")
    return bool(path) and Path(path).exists()


def check_stop(where: str) -> None:
    if stop_requested():
        raise StopRequested(f"Stopped from the dashboard while {where}")
