"""Under `make unit` (-p scripts.no_network) a unit test can't reach a lab
box, while loopback (TestClient, a local listener) still works."""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import no_network

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def guarded(request):
    """The guard as `make unit` loads it; installed here for this test
    alone when the suite was started without -p scripts.no_network."""
    already = len(no_network.BLOCKED)
    loaded = request.config.pluginmanager.has_plugin("scripts.no_network")
    if not loaded:
        no_network.install()
    try:
        yield
    finally:
        if not loaded:
            no_network.uninstall()
        del no_network.BLOCKED[already:]  # these tests are blocked on purpose


def test_a_remote_connect_is_blocked(guarded):
    with pytest.raises(OSError, match=r"make check: network access to .*192\.0\.2\.1.* blocked"):
        socket.create_connection(("192.0.2.1", 80), timeout=1)


def test_connect_ex_is_blocked_too(guarded):
    with socket.socket() as sock, pytest.raises(OSError, match="make check"):
        sock.settimeout(1)  # if the guard ever regresses, fail in 1 s rather than hang
        sock.connect_ex(("192.0.2.1", 80))


def test_loopback_still_works(guarded):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=1):
            conn, _ = server.accept()
            conn.close()


def test_uninstall_puts_back_what_was_there():
    """Install/uninstall nest, so a test doing both leaves `make unit`'s
    guard (or no guard) exactly as it found it."""
    before = (socket.socket.connect, socket.socket.connect_ex)
    no_network.install()
    no_network.uninstall()
    assert (socket.socket.connect, socket.socket.connect_ex) == before


def test_a_swallowed_block_is_still_recorded(guarded):
    try:
        socket.create_connection(("192.0.2.1", 80), timeout=1)
    except OSError:
        pass  # what best-effort code does (e.g. collect_run.ntg_version)
    assert "192.0.2.1" in no_network.BLOCKED[-1]
    assert "test_a_swallowed_block_is_still_recorded" in no_network.BLOCKED[-1]


def test_a_swallowed_block_fails_the_session(tmp_path):
    """The test itself passes, but the session doesn't: `make check` must
    not go green while something tried to reach a lab box."""
    (tmp_path / "test_swallow.py").write_text(
        "import socket\n\n\ndef test_swallows():\n    try:\n"
        "        socket.create_connection(('192.0.2.1', 80), timeout=1)\n"
        "    except OSError:\n        pass\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO_ROOT), env.get("PYTHONPATH")]))
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "scripts.no_network", "-p", "no:cacheprovider",
         "-p", "no:playwright", "test_swallow.py"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert "1 passed" in proc.stdout
    assert proc.returncode == 1
    assert "192.0.2.1" in proc.stdout and "test_swallow.py::test_swallows" in proc.stdout
