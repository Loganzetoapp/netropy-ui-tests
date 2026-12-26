"""One pytest run at a time on the lab boxes (CLAUDE.md: never two pytest
sessions at once; the boxes and the suite's login are shared).

conftest.py's pytest_sessionstart takes the lock and pytest_sessionfinish
gives it back; a run the lock refuses exits with BUSY_EXIT_CODE before any
test and says why. Listing tests (--collect-only) never takes it, and
neither do the unit suites, which don't load the root conftest. The lock
is per checkout: it's results/.lab.lock, so a second clone or worktree has
its own.

It's an OS lock (fcntl.flock), so the OS frees it when the holder exits,
however it exits (SIGKILL included). The file's pid and start time only
say who holds it: a stale file never blocks. Windows has no fcntl; there
the lock does nothing and says so (conftest.py and the dashboard import
this module, so it must import everywhere)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from libraries import paths

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

BUSY_EXIT_CODE = 3
BUSY_PREFIX = "Another pytest run is using the lab boxes"
ERROR_PREFIX = "Can't use the lab lock file"
REFUSAL_PREFIXES = (BUSY_PREFIX, ERROR_PREFIX)  # how the web dashboard spots a refused run


class LabLockError(Exception):
    """The lock can't be taken: another run holds it (LabLockBusy), or the
    lock file can't be used."""


class LabLockBusy(LabLockError):
    """Another run holds the lab lock."""

    def __init__(self, pid, started):
        super().__init__(f"{BUSY_PREFIX} (pid {pid}, since {started}). "
                         "Wait for it to finish, or stop it with Ctrl-C in its terminal or Stop on "
                         "the web dashboard, so it cleans up the boxes; never run two at once.")
        self.pid = pid
        self.started = started


class LabLock:
    def __init__(self, path: Path = paths.LAB_LOCK):
        self.path = Path(path)
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        """Take the lock without waiting. Raises LabLockBusy if a live
        process holds it, LabLockError if the file can't be used (a file
        this user can't write, a filesystem without locks). Once held, the
        file says who holds it."""
        if fcntl is None:
            print("lab lock: this platform has no fcntl, so two pytest runs are not prevented here; "
                  "never run two at once.", file=sys.stderr)
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)  # no O_TRUNC: the holder's note stays
        except OSError as exc:
            raise self._unusable(exc) from None
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = _read_note(fd)
            os.close(fd)
            raise LabLockBusy(holder.get("pid", "unknown"), holder.get("started", "unknown")) from None
        except OSError as exc:
            os.close(fd)
            raise self._unusable(exc) from None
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

    def _unusable(self, exc: OSError) -> LabLockError:
        return LabLockError(f"{ERROR_PREFIX} {self.path}: {exc.strerror or exc}. "
                            "If no pytest run is going, delete it and run again.")


def _read_note(fd: int) -> dict:
    """The holder's {"pid", "started"}, or {} if it hasn't written it yet."""
    try:
        note = json.loads(os.pread(fd, 4096, 0).decode() or "{}")
    except ValueError:
        return {}
    return note if isinstance(note, dict) else {}
