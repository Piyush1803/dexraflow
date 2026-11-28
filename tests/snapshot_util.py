"""Plain-mode output snapshots: the exact text a command prints when colour is off.

Run with UPDATE_SNAPSHOTS=1 to rewrite them after a deliberate change, then read the diff.
"""
import os
from pathlib import Path

import pytest

SNAPSHOTS = Path(__file__).parent / "snapshots"


def snapshot(name: str, text: str, ascii_only: bool = True) -> None:
    """`ascii_only=False` for the banner, whose art is drawn with block characters."""
    path = SNAPSHOTS / f"{name}.txt"
    text = text.rstrip() + "\n"
    assert "\x1b" not in text, "plain output must not hold colour codes"
    assert not ascii_only or all(ord(c) < 128 for c in text), "plain output must be plain ASCII text"
    if os.environ.get("UPDATE_SNAPSHOTS") or not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        if not os.environ.get("UPDATE_SNAPSHOTS"):
            pytest.fail(f"wrote the new snapshot {path.name}; check it and run again")
    assert text == path.read_text(encoding="utf-8").replace("\r\n", "\n")
