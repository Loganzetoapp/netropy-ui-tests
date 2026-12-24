"""The lab lock: one pytest run at a time on the shared boxes. An OS lock
(flock) on results/.lab.lock, so a run that dies, even by SIGKILL, frees
it; the file's pid and start time only say who holds it (Review Focus 3:
a stale file alone never blocks)."""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from libraries import paths
from libraries.lab_lock import BUSY_EXIT_CODE, LabLock, LabLockBusy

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
        "Wait for it to finish or stop it; never run two at once."
    )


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
