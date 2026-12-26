"""A pytest plugin for `make check`: unit tests can't open a connection
to anything but this machine, so a test that would sign in to a lab box
(NTG, WAN emulator) fails loudly instead.

Load it with `-p scripts.no_network`. Loopback and Unix sockets still
work (TestClient, a local listener in a test). Each blocked attempt is
recorded, and the session fails if there was any, even when the code
under test swallowed the OSError (best-effort lookups do).

It guards this process only: a subprocess a test starts isn't covered.
"""
import os
import socket
from typing import List, Tuple

import pytest

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
MESSAGE = "make check: network access to {address} blocked (unit tests must not reach a lab box)"

REAL_CONNECT = socket.socket.connect
REAL_CONNECT_EX = socket.socket.connect_ex
_previous: List[Tuple] = []
# One line per blocked attempt: the address and the test that made it.
BLOCKED: List[str] = []


def _check(sock: socket.socket, address) -> None:
    if getattr(socket, "AF_UNIX", None) is not None and sock.family == socket.AF_UNIX:
        return
    host = address[0] if isinstance(address, tuple) else address
    if host not in LOOPBACK_HOSTS:
        BLOCKED.append(f"{address} from {os.environ.get('PYTEST_CURRENT_TEST', '(outside a test)')}")
        raise OSError(MESSAGE.format(address=address))


def _connect(self, address):
    _check(self, address)
    return REAL_CONNECT(self, address)


def _connect_ex(self, address):
    _check(self, address)
    return REAL_CONNECT_EX(self, address)


def install() -> None:
    """Guard socket.socket's connect and connect_ex. Calls nest with
    uninstall(), which puts back whatever was there before."""
    _previous.append((socket.socket.connect, socket.socket.connect_ex))
    socket.socket.connect = _connect
    socket.socket.connect_ex = _connect_ex


def uninstall() -> None:
    socket.socket.connect, socket.socket.connect_ex = _previous.pop()


def pytest_configure(config) -> None:
    install()


def pytest_unconfigure(config) -> None:
    uninstall()


def pytest_sessionfinish(session, exitstatus) -> None:
    if BLOCKED and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    if BLOCKED:
        terminalreporter.write_sep("=", "make check: network access blocked (fails the run)", red=True)
        for line in BLOCKED:
            terminalreporter.write_line(line)
