"""One pytest run at a time on the lab boxes (CLAUDE.md: never two pytest
sessions at once; the boxes and the suite's login are shared).

conftest.py's pytest_sessionstart takes the lock and pytest_sessionfinish
gives it back; a second run exits with BUSY_EXIT_CODE and says who holds
it. Listing tests (--collect-only) never takes it, and neither do the unit
suites, which don't load the root conftest.

It's an OS lock (fcntl.flock) on results/.lab.lock, so the OS frees it
when the holder exits, however it exits (SIGKILL included). The file's
pid and start time only say who holds it: a stale file never blocks."""
from __future__ import annotations

import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from libraries import paths

BUSY_EXIT_CODE = 3
BUSY_PREFIX = "Another pytest run is using the lab boxes"


class LabLockBusy(Exception):
    """Another run holds the lab lock."""

    def __init__(self, pid, started):
        super().__init__(f"{BUSY_PREFIX} (pid {pid}, since {started}). "
                         "Wait for it to finish or stop it; never run two at once.")
        self.pid = pid
        self.started = started


class LabLock:
    def __init__(self, path: Path = paths.LAB_LOCK):
        self.path = Path(path)
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        """Take the lock without waiting; raise LabLockBusy if a live
        process holds it. Once held, the file says who holds it."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)  # no O_TRUNC: the holder's note stays
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            holder = _read_note(fd)
            os.close(fd)
            raise LabLockBusy(holder.get("pid", "unknown"), holder.get("started", "unknown")) from None
        note = {"pid": os.getpid(), "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps(note).encode(), 0)
        self._fd = fd

    def release(self) -> None:
        """Give the lock back. The note stays in the file; it no longer
        blocks anyone. Harmless when not held."""
        if self._fd is None:
            return
        fcntl.flock(self._fd, fcntl.LOCK_UN)
        os.close(self._fd)
        self._fd = None


def _read_note(fd: int) -> dict:
    """The holder's {"pid", "started"}, or {} if it hasn't written it yet."""
    try:
        note = json.loads(os.pread(fd, 4096, 0).decode() or "{}")
    except ValueError:
        return {}
    return note if isinstance(note, dict) else {}
