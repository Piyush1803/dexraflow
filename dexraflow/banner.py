"""The welcome banner, in the Dexraflow identity (docs/brand.md).

From 80 columns:
  * the plane: one straight teal bar across the terminal, drawn with box characters;
  * the logo mark, small, beside the name "Dexraflow", the version and the tagline. The mark is
    sampled from the logo file itself (assets/dexraflow-mark-reversed.svg on dark terminals,
    dexraflow-mark.svg with DEXRAFLOW_THEME=light, dexraflow-mark-mono.svg without colour),
    in the file's own colours, so it is the real logo. Its amber node is the one signal on
    the screen;
  * the status line and the hint.
Under 80 columns: one line with an amber dot, the name, the version and the tagline, cut to fit.

The width is read every time the banner is drawn (shutil.get_terminal_size, which honours
COLUMNS). No line is ever as wide as the terminal, so nothing wraps.

It shows only on a terminal, in colour (truecolor where the terminal says so, else the nearest
256 colours, else no colour), and never with NO_COLOR, --plain or --no-banner.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

from . import __version__, icon, theme, ui

ASSETS = Path(__file__).parent / "assets"
MARKS = {"dark": ASSETS / "dexraflow-mark-reversed.svg", "light": ASSETS / "dexraflow-mark.svg",
         "none": ASSETS / "dexraflow-mark-mono.svg"}

NAME = "Dexraflow"
TAGLINE = "Catch and fix the demo requests nobody answered."
HINT = "Type a number or a command name, or ? for help."     # the home screen says the same
FULL = 80                                              # the smallest width of the full layout
MARK_SIZE = 10                                         # the mark's width in columns; it is half as many rows
MARK_GAP = 2                                           # spaces between the mark and the words
PLANE = "━"

_state = {"enabled": True}


# ---------------------------------------------------------------- colour
def depth(env: Any = None) -> str:
    """'truecolor', '256' or 'none' for this terminal."""
    if not ui.colour_on():
        return "none"
    found = theme.depth(env)
    return "none" if found == "16" else found


def to_256(colour: theme.RGB) -> int:
    return theme.to_256(colour)


def paint(text: str, colour: theme.RGB | None, mode: str, bold: bool = False) -> str:
    if mode == "none" or not text or (colour is None and not bold):
        return text
    codes = (["1"] if bold else []) + ([theme.sgr(colour, mode)] if colour else [])
    return f"\x1b[{';'.join(codes)}m{text}\x1b[0m"


def mark_lines(mode: str, size: int = MARK_SIZE) -> list[str]:
    """The logo mark, two pixels per character cell (upper and lower half blocks), in the logo
    file's own colours. Without colour: the one-colour mark."""
    path = str(MARKS["none" if mode == "none" else theme.name()])
    px = icon.sample(size, path)
    rows = []
    for j in range(0, size - 1, 2):
        cells = []
        for top, bottom in zip(px[j], px[j + 1]):
            if mode == "none":
                t, b = top is not None, bottom is not None
                cells.append("█" if t and b else "▀" if t else "▄" if b else " ")
            elif top is None and bottom is None:
                cells.append(" ")
            elif top is None:
                cells.append(f"\x1b[{theme.sgr(bottom, mode)}m▄\x1b[0m")
            elif bottom is None or bottom == top:
                cells.append(f"\x1b[{theme.sgr(top, mode)}m{'▀' if bottom is None else '█'}\x1b[0m")
            else:
                cells.append(f"\x1b[{theme.sgr(top, mode)};{theme.sgr(bottom, mode, 48)}m▀\x1b[0m")
        rows.append("".join(cells))
    return rows


# ---------------------------------------------------------------- fitting text into a width
def fit_status(status: str, limit: int) -> list[str]:
    """The status line, broken at its separators when it would be wider than `limit`; a part
    still too long for a very narrow terminal is cut (and loses its colour)."""
    if len(ui.strip(status)) <= limit:
        return [status]
    sep = next((s for s in (" · ", " | ") if s in status), None)
    parts = status.split(sep) if sep else [status]
    parts = [p if len(ui.strip(p)) <= limit else cut(ui.strip(p), limit) for p in parts]
    lines, line = [], ""
    for part in parts:
        candidate = part if not line else line + sep + part
        if line and len(ui.strip(candidate)) > limit:
            lines.append(line)
            line = part
        else:
            line = candidate
    return [l for l in lines + [line] if ui.strip(l)]


def cut(text: str, limit: int) -> str:
    """`text` cut at a word to at most `limit` characters, with an ellipsis when cut."""
    if len(text) <= limit:
        return text
    if limit <= 1:
        return ""
    out = ""
    for w in text.split(" "):
        if len(out) + len(w) + (1 if out else 0) + 1 > limit:
            break
        out = f"{out} {w}" if out else w
    return (out or text[:limit - 1]).rstrip(" ,.;:·") + "…"


# ---------------------------------------------------------------- the layouts
def full(mode: str, columns: int, status: str | None, hint: str = HINT) -> list[str]:
    """From 80 columns: the plane bar as wide as the terminal (one column short of it, so the
    terminal never wraps a line), then the mark beside the name and the tagline."""
    width = columns - 1
    colours = theme.palette()
    mark = [row for row in mark_lines(mode) if ui.strip(row).strip()]      # no empty rows above or below the mark
    room = width - 2 - MARK_SIZE - MARK_GAP
    version = f"v{__version__}"
    words = [paint(NAME, None, mode, bold=True) + "  " + paint(version, colours["ink-muted"], mode),
             cut(TAGLINE, room)]
    top = (len(mark) - len(words)) // 2
    body = []
    for j, row in enumerate(mark):
        w = words[j - top] if 0 <= j - top < len(words) else ""
        body.append(("  " + row + " " * MARK_GAP + w).rstrip())
    lines = [paint(PLANE * width, colours["brand"], mode), "", *body]
    if status is not None:
        lines += [""] + ["  " + s for s in fit_status(status, width - 2)] + ["  " + cut(hint, width - 2)]
    return lines


def compact(mode: str, columns: int, status: str | None, hint: str = HINT) -> list[str]:
    """Under 80 columns: one line with the signal dot, the name, the version and the tagline."""
    limit = columns - 1
    colours = theme.palette()
    head = f"● {NAME} v{__version__}"
    if limit < len(head):
        first = paint(cut(NAME, limit), None, mode, bold=True)
    else:
        room = limit - len(head)
        tail = (" · " + cut(TAGLINE, room - 3)) if room > 9 else ""
        first = (paint("●", colours["signal"], mode) + " " + paint(NAME, None, mode, bold=True) + " "
                 + paint(f"v{__version__}", colours["ink-muted"], mode) + paint(tail, colours["ink-muted"], mode))
    lines = [first]
    if status is not None:
        lines += [*fit_status(status, limit), cut(hint, limit)]
    return lines


def layout(columns: int) -> str:
    return "full" if columns >= FULL else "narrow"


def width() -> int:
    """The terminal's width now (COLUMNS wins when it is set)."""
    return shutil.get_terminal_size((FULL, 24)).columns


def lines(status: str | None = None, columns: int | None = None, mode: str | None = None, hint: str = HINT) -> list[str]:
    mode = depth() if mode is None else mode
    columns = columns or width()
    if layout(columns) == "narrow":
        return compact(mode, columns, status, hint)
    return full(mode, columns, status, hint)


# ---------------------------------------------------------------- when to show it
def wanted() -> bool:
    """A terminal, colour allowed, and neither --plain nor --no-banner."""
    return bool(_state["enabled"]) and ui.on_terminal() and "NO_COLOR" not in os.environ


def configure(enabled: bool = True) -> None:
    _state.update(enabled=enabled)


def show(out: Callable[[str], None] = print, status: str | None = None, columns: int | None = None) -> bool:
    """Draw the banner at the current width, if it is wanted. Returns True if drawn."""
    if not wanted():
        return False
    for line in lines(status, columns):
        out(line)
    return True


if __name__ == "__main__":       # a preview for screenshots: python -m dexraflow.banner [columns]
    ui.configure()
    cols = int(sys.argv[1]) if len(sys.argv) > 1 else None
    from .home import status_line
    example = status_line([("HubSpot connected", ui.GOOD), ("writes off", ui.GOOD), ("Slack not set", ui.WARN)])
    for row in lines(example, cols):
        print(row)
