"""Under `make unit` (-p scripts.no_network) a unit test can't reach a lab
box, while loopback (TestClient, a local listener) still works."""
import socket

import pytest

from scripts import no_network


@pytest.fixture
def guarded(request):
    """The guard as `make unit` loads it; installed here for this test
    alone when the suite was started without -p scripts.no_network."""
    if request.config.pluginmanager.has_plugin("scripts.no_network"):
        yield
        return
    no_network.install()
    try:
        yield
    finally:
        no_network.uninstall()


def test_a_remote_connect_is_blocked(guarded):
    with pytest.raises(OSError, match=r"make check: network access to .*192\.0\.2\.1.* blocked"):
        socket.create_connection(("192.0.2.1", 80), timeout=1)


def test_connect_ex_is_blocked_too(guarded):
    with socket.socket() as sock, pytest.raises(OSError, match="make check"):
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
