"""A local log file, off the screen by default.

The file (DEXRAFLOW_LOG, default ./dexraflow.log) rotates at 1 MB and keeps three old
copies. Every line is masked before it is written: keys, tokens, webhook addresses and
email addresses never reach it, and a web address is cut down to its server, so a record id
in a request address cannot reach it either. Nothing is ever sent anywhere. Set DEXRAFLOW_LOG=off to
keep no file. `--debug` also prints the log to the screen, masked the same way.
"""
from __future__ import annotations

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .errors import mask

LOG_ENV, DEFAULT = "DEXRAFLOW_LOG", "dexraflow.log"
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
CODE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T][\d:,.]+ \w+ [\w.]+: code=(DX\d{3})\b")
log = logging.getLogger("dexraflow")


class Masked(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = mask(record.getMessage(), emails=True, paths=True), ()
        if record.exc_info:
            record.exc_text, record.exc_info = mask(logging.Formatter().formatException(record.exc_info), emails=True, paths=True), None
        return True


def log_path() -> Path | None:
    value = (os.environ.get(LOG_ENV) or DEFAULT).strip()
    return None if value.lower() in ("off", "none", "0", "false") else Path(value)


def setup(debug: bool = False, to_file: bool = True) -> Path | None:
    """Point the `dexraflow` logger at the log file (and the screen with --debug)."""
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.setLevel(logging.DEBUG if debug else logging.INFO)
    log.propagate = False
    log.addHandler(logging.NullHandler())
    path = log_path() if to_file else None
    if path is not None:
        try:
            handler: logging.Handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
            handler.setFormatter(logging.Formatter(FORMAT))
            handler.addFilter(Masked())
            log.addHandler(handler)
        except OSError:
            path = None                  # a folder that cannot be written to: go on without a file
    if debug:
        screen = logging.StreamHandler(sys.stderr)
        screen.setFormatter(logging.Formatter("debug %(name)s: %(message)s"))
        screen.addFilter(Masked())
        log.addHandler(screen)
    return path


def record_error(code: str, kind: str, command: str) -> None:
    """One line per error shown to the user: the code and the command, nothing else."""
    try:
        log.error("code=%s type=%s command=%s", code, kind.replace(" ", "_"), command)
    except Exception:                    # logging must never be the reason a command fails
        pass


def recent_codes(limit_lines: int = 2000) -> list[tuple[str, int, str]]:
    """[(code, how often, last day seen)] from the log file and its rotated copies, newest file first."""
    path = log_path()
    if path is None:
        return []
    seen: dict[str, list] = {}
    for p in [path, *(Path(f"{path}.{n}") for n in (1, 2, 3))]:
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-limit_lines:]
        except OSError:
            continue
        for line in lines:
            m = CODE_RE.match(line)
            if m:
                entry = seen.setdefault(m.group(2), [0, m.group(1)])
                entry[0] += 1
                entry[1] = max(entry[1], m.group(1))
    return sorted(((c, n, day) for c, (n, day) in seen.items()), key=lambda x: (x[2], x[1]), reverse=True)
