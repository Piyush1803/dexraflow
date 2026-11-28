"""A lock so that two runs never work on the same storage at the same time.

The lock is a small file next to the database. It holds the process id and the start time,
never anything secret. A lock left behind by a run that was killed is taken over once it is
older than DEXRAFLOW_LOCK_STALE_MINUTES (default 120), or at once when its process is gone.
"""
from __future__ import annotations

import json
import os
import socket
import time
from datetime import timedelta
from pathlib import Path

from .errors import DexraflowError
from .util import elapsed

STALE_ENV, STALE_DEFAULT = "DEXRAFLOW_LOCK_STALE_MINUTES", 120


def _alive(pid: int) -> bool:
    """Is this process still running? Only asked on systems where asking is harmless."""
    if os.name != "posix":
        return True                       # on Windows os.kill(pid, 0) would end the process: rely on the age instead
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


class RunLock:
    def __init__(self, path: Path | str | None, stale_minutes: float | None = None):
        self.path = Path(path) if path else None
        try:
            self.stale = float(stale_minutes if stale_minutes is not None else os.environ.get(STALE_ENV) or STALE_DEFAULT)
        except ValueError:
            self.stale = float(STALE_DEFAULT)
        self._held = False

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _is_stale(self, info: dict) -> bool:
        started = float(info.get("started") or 0)
        if time.time() - started > self.stale * 60:
            return True
        return info.get("host") == socket.gethostname() and isinstance(info.get("pid"), int) and not _alive(info["pid"])

    def acquire(self) -> "RunLock":
        if self.path is None:
            return self
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                info = self._read()
                if self._is_stale(info):
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                age = elapsed(timedelta(seconds=time.time() - float(info.get("started") or time.time())))
                raise DexraflowError("DX503", f"Another run is in progress (started {age} ago, process {info.get('pid', 'unknown')}). "
                                              f"Lock file: {self.path}")
            except OSError as e:
                raise DexraflowError("DX502", f"The lock file {self.path} could not be created ({type(e).__name__})") from e
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "started": time.time(), "host": socket.gethostname()}, f)
            self._held = True
            return self
        raise DexraflowError("DX503", f"Another run is in progress. Lock file: {self.path}")

    def release(self) -> None:
        if self._held and self.path is not None:
            try:
                self.path.unlink()
            except OSError:
                pass
            self._held = False

    def __enter__(self) -> "RunLock":
        return self.acquire()

    def __exit__(self, *exc: object) -> None:
        self.release()
