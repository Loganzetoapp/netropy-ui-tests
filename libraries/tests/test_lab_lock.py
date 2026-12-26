"""The lab lock: one pytest run at a time on the shared boxes. An OS lock
(flock) on results/.lab.lock, so a run that dies, even by SIGKILL, frees
it; the file's pid and start time only say who holds it (Review Focus 3:
a stale file alone never blocks)."""
import errno
import fcntl
import json
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

from libraries import lab_lock, paths
from libraries.lab_lock import BUSY_EXIT_CODE, ERROR_PREFIX, LabLock, LabLockBusy, LabLockError

REPO_ROOT = Path(__file__).resolve().parents[2]
HOLD = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from libraries.lab_lock import LabLock\n"
    "LabLock(Path(sys.argv[1])).acquire()\n"
    "print('held', flush=True)\n"
    "time.sleep(60)\n"
)


@pytest.fixture
def holder(tmp_path):
    """Start a process that takes the lock at tmp_path/.lab.lock and keeps
    it; return (path, process). Killed afterwards whatever happens."""
    path = tmp_path / ".lab.lock"
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    proc = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], env=env, cwd=tmp_path,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "held", proc.stderr.read()
        yield path, proc
    finally:
        proc.kill()
        proc.wait(timeout=10)


def test_the_lock_lives_in_results():
    assert LabLock().path == paths.LAB_LOCK == paths.ROOT / "results" / ".lab.lock"


def test_a_held_lock_is_busy_and_names_the_holder(holder):
    path, proc = holder
    with pytest.raises(LabLockBusy) as exc:
        LabLock(path).acquire()
    started = json.loads(path.read_text())["started"]
    assert str(exc.value) == (
        f"Another pytest run is using the lab boxes (pid {proc.pid}, since {started}). "
        "Wait for it to finish, or stop it with Ctrl-C in its terminal or Stop on the web dashboard, "
        "so it cleans up the boxes; never run two at once."
    )
    assert "kill" not in str(exc.value)  # a killed run skips teardown on the shared box


def test_a_killed_holder_leaves_its_file_but_never_blocks(holder):
    path, proc = holder
    proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=10)
    assert json.loads(path.read_text())["pid"] == proc.pid  # the stale file is still there
    lock = LabLock(path)
    lock.acquire()
    try:
        assert json.loads(path.read_text())["pid"] == os.getpid()
    finally:
        lock.release()


def test_acquire_release_acquire_in_one_process(tmp_path):
    path = tmp_path / ".lab.lock"
    first = LabLock(path)
    first.acquire()
    with pytest.raises(LabLockBusy, match=f"pid {os.getpid()},"):
        LabLock(path).acquire()  # a second holder in the same process is still refused
    first.release()
    second = LabLock(path)
    second.acquire()
    second.release()


def test_a_missing_results_folder_is_created(tmp_path):
    lock = LabLock(tmp_path / "results" / ".lab.lock")
    lock.acquire()
    lock.release()


def test_release_without_acquire_is_harmless(tmp_path):
    LabLock(tmp_path / ".lab.lock").release()


def test_busy_is_its_own_exit_code():
    assert BUSY_EXIT_CODE == 3


def test_a_lock_file_it_cannot_open_says_which_file(tmp_path):
    """A stale file it can't write (left by `sudo pytest`, say) is a clear
    error naming the file, not an INTERNALERROR and not "busy"."""
    if os.geteuid() == 0:
        pytest.skip("root can open any file")
    path = tmp_path / ".lab.lock"
    path.write_text("{}")
    path.chmod(0o444)
    with pytest.raises(LabLockError) as exc:
        LabLock(path).acquire()
    assert not isinstance(exc.value, LabLockBusy)
    assert str(exc.value).startswith(ERROR_PREFIX) and str(path) in str(exc.value)


def test_a_filesystem_without_locks_is_an_error_not_busy(tmp_path, monkeypatch):
    def no_locks(fd, operation):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(lab_lock, "fcntl", types.SimpleNamespace(
        flock=no_locks, LOCK_EX=fcntl.LOCK_EX, LOCK_NB=fcntl.LOCK_NB, LOCK_UN=fcntl.LOCK_UN))
    path = tmp_path / ".lab.lock"
    with pytest.raises(LabLockError) as exc:
        LabLock(path).acquire()
    assert not isinstance(exc.value, LabLockBusy)
    assert str(path) in str(exc.value) and "No locks available" in str(exc.value)


def test_without_fcntl_it_imports_and_says_runs_are_not_prevented(tmp_path):
    """Windows has no fcntl: the pytest hooks and the dashboard import this
    module, so it must import there (a1238a4 fixed the same crash in
    collect_run). There the lock does nothing and says so."""
    code = ("import sys\nsys.modules['fcntl'] = None\n"
            "from pathlib import Path\n"
            "from libraries.lab_lock import LabLock\n"
            "a, b = LabLock(Path(sys.argv[1])), LabLock(Path(sys.argv[1]))\n"
            "a.acquire(); b.acquire(); b.release(); a.release()\n"
            "print('ok')\n")
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT))
    proc = subprocess.run([sys.executable, "-c", code, str(tmp_path / ".lab.lock")], env=env, cwd=tmp_path,
                          capture_output=True, text=True, timeout=30)
    assert proc.stdout.strip() == "ok", proc.stderr
    assert "two pytest runs are not prevented" in proc.stderr
