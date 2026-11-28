"""The welcome banner: the DEXRAFLOW wordmark and the logo mark, drawn in the terminal.

Original artwork, built only from Dexraflow's own logo and name:
  * the wordmark is a block-letter font drawn for this file;
  * the logo mark is sampled from the app icon itself (assets/dexraflow-app-icon.svg, a copy
    of frontend/public/brand/dexraflow-app-icon.svg; see icon.py), so it is the real logo at
    any size, in the file's own colours: the teal tile, the white mark and the amber dot.

The wordmark and the quiet text use two of the website's colour tokens (tailwind.config.ts,
`dx`): brand-night #3BBFAF, the brand colour the site uses on dark surfaces, and
night-ink-muted #95A7A3.

The width is read every time the banner is drawn (shutil.get_terminal_size, which honours
COLUMNS), and the layout follows it:
  * wide, 100 columns or more: the wordmark and the full-size mark in a frame as wide as the
    terminal;
  * medium, 80 to 99 columns: the wordmark and a smaller mark;
  * narrow, under 80 columns: one line with the name, the version and the tagline.
No line is ever as wide as the terminal, so nothing wraps.

It shows only on a terminal, in colour (truecolor where the terminal says so, else the nearest
256 colours, else no colour), and never with NO_COLOR, --plain or --no-banner.
"""
from __future__ import annotations

import os
import shutil
import sys
from typing import Any, Callable

from . import __version__, icon, ui

# ---------------------------------------------------------------- colours
_FILL = icon.colours()
TILE, MARK, DOT = _FILL[0], _FILL[1], _FILL[-1]       # from the app icon file, in drawing order
WORDMARK = (0x3B, 0xBF, 0xAF)                          # dx.brand-night
MUTED = (0x95, 0xA7, 0xA3)                             # dx.night-ink-muted

TAGLINE = "Catches and fixes silent leaks in your GTM stack."
SUBTITLE = "Command-line interface"
HINT = "Type a number or a command name, or ? for help."     # the home screen says the same
WIDE, MEDIUM = 100, 80                                 # the smallest width of each layout
LOGO_WIDE, LOGO_MEDIUM = 20, 14                        # the mark's width in columns; it is half as many rows
LOGO_GAP = 4                                           # spaces between the wordmark and the mark

_state = {"enabled": True}

# ---------------------------------------------------------------- the wordmark: a 5-row block font
_FONT = {
    "D": ["████ ", "█   █", "█   █", "█   █", "████ "],
    "E": ["█████", "█    ", "████ ", "█    ", "█████"],
    "X": ["█   █", " █ █ ", "  █  ", " █ █ ", "█   █"],
    "R": ["████ ", "█   █", "████ ", "█  █ ", "█   █"],
    "A": [" ███ ", "█   █", "█████", "█   █", "█   █"],
    "F": ["█████", "█    ", "████ ", "█    ", "█    "],
    "L": ["█    ", "█    ", "█    ", "█    ", "█████"],
    "O": [" ███ ", "█   █", "█   █", "█   █", " ███ "],
    "W": ["█   █", "█   █", "█ █ █", "██ ██", "█   █"],
}


def wordmark(text: str = "DEXRAFLOW") -> list[str]:
    return [" ".join(_FONT[c][row] for c in text) for row in range(5)]


# ---------------------------------------------------------------- colour
def depth(env: Any = None) -> str:
    """'truecolor', '256' or 'none' for this terminal."""
    env = os.environ if env is None else env
    if not ui.colour_on():
        return "none"
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION"):
        return "truecolor"
    if "256" in env.get("TERM", "") or env.get("TERM_PROGRAM") in ("Apple_Terminal", "iTerm.app", "vscode", "WezTerm"):
        return "256"
    return "none"


def to_256(rgb: tuple[int, int, int]) -> int:
    """The nearest colour in the xterm 256-colour palette (the 6x6x6 cube or the grey ramp)."""
    levels = [0, 95, 135, 175, 215, 255]
    cube = [min(range(6), key=lambda i: abs(levels[i] - c)) for c in rgb]
    cube_rgb = [levels[i] for i in cube]
    grey_i = min(23, max(0, round((sum(rgb) / 3 - 8) / 10)))
    grey = 8 + 10 * grey_i

    def dist(a: Any) -> int:
        return sum((x - y) ** 2 for x, y in zip(a, rgb))
    return 232 + grey_i if dist((grey, grey, grey)) < dist(cube_rgb) else 16 + 36 * cube[0] + 6 * cube[1] + cube[2]


def _sgr(rgb: tuple[int, int, int], mode: str, ground: int) -> str:
    """ground 38 = foreground, 48 = background."""
    if mode == "truecolor":
        return f"{ground};2;{rgb[0]};{rgb[1]};{rgb[2]}"
    return f"{ground};5;{to_256(rgb)}"


def paint(text: str, rgb: tuple[int, int, int], mode: str, bold: bool = False) -> str:
    if mode == "none" or not text:
        return text
    return f"\x1b[{'1;' if bold else ''}{_sgr(rgb, mode, 38)}m{text}\x1b[0m"


def logo_lines(mode: str, size: int) -> list[str]:
    """The sampled logo mark, two pixels per character cell (upper and lower half blocks).
    In colour: the tile, the mark and the dot. Without colour: the mark alone, as in the
    site's lockup, since a tile and a mark cannot be told apart in one colour."""
    px = icon.sample(size)
    rows = []
    for j in range(0, size - 1, 2):
        cells = []
        for top, bottom in zip(px[j], px[j + 1]):
            if mode == "none":
                t, b = top == MARK, bottom == MARK
                cells.append("█" if t and b else "▀" if t else "▄" if b else " ")
            elif top is None and bottom is None:
                cells.append(" ")
            elif top is None:
                cells.append(f"\x1b[{_sgr(bottom, mode, 38)}m▄\x1b[0m")
            elif bottom is None:
                cells.append(f"\x1b[{_sgr(top, mode, 38)}m▀\x1b[0m")
            else:
                cells.append(f"\x1b[{_sgr(top, mode, 38)};{_sgr(bottom, mode, 48)}m▀\x1b[0m")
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
def framed(mode: str, columns: int, logo_size: int, status: str | None) -> list[str]:
    """Wide and medium: the wordmark, then the logo mark a few spaces after it, inside thin
    corner brackets as wide as the terminal (one column short of it, so the terminal never
    wraps a line)."""
    width = columns - 1
    words, logo = wordmark(), logo_lines(mode, logo_size)
    gap = min(LOGO_GAP, width - 4 - len(words[0]) - logo_size)
    after = width - 2 - len(words[0]) - gap - logo_size         # the rest of the row, up to the frame
    top_pad = (len(logo) - len(words)) // 2
    blank = " " * len(words[0])
    body = []
    for j, mark in enumerate(logo):
        w = words[j - top_pad] if 0 <= j - top_pad < len(words) else blank
        body.append("  " + paint(w, WORDMARK, mode, bold=True) + " " * gap + mark + " " * after)
    if mode == "none":                                   # without the tile, its empty rows only add height
        body = [row for row in body if row.strip()]
    edge = lambda left, right: paint(left, MUTED, mode) + " " * (width - 4) + paint(right, MUTED, mode)   # noqa: E731
    version = f"v{__version__}"
    lines = [edge("┌─", "─┐"), *body, edge("└─", "─┘"),
             "  " + paint(SUBTITLE, MUTED, mode) + " " * (width - 4 - len(SUBTITLE) - len(version)) + paint(version, MUTED, mode),
             "  " + TAGLINE]
    if status is not None:
        lines += [""] + ["  " + s for s in fit_status(status, width - 2)] + ["  " + cut(HINT, width - 2)]
    return lines


def compact(mode: str, columns: int, status: str | None) -> list[str]:
    """Narrow: one line with the name, the version and the tagline, cut to fit."""
    limit = columns - 1
    head = f"● DEXRAFLOW v{__version__}"
    if limit < len(head):
        first = paint(cut("DEXRAFLOW", limit), WORDMARK, mode, bold=True)
    else:
        room = limit - len(head)
        tail = (" · " + cut(TAGLINE, room - 3)) if room > 9 else ""
        first = (paint("●", DOT, mode) + " " + paint("DEXRAFLOW", WORDMARK, mode, bold=True) + " "
                 + paint(f"v{__version__}", MUTED, mode) + paint(tail, MUTED, mode))
    lines = [first]
    if status is not None:
        lines += [*fit_status(status, limit), cut(HINT, limit)]
    return lines


def layout(columns: int) -> str:
    return "wide" if columns >= WIDE else "medium" if columns >= MEDIUM else "narrow"


def width() -> int:
    """The terminal's width now (COLUMNS wins when it is set)."""
    return shutil.get_terminal_size((MEDIUM, 24)).columns


def lines(status: str | None = None, columns: int | None = None, mode: str | None = None) -> list[str]:
    mode = depth() if mode is None else mode
    columns = columns or width()
    kind = layout(columns)
    if kind == "narrow":
        return compact(mode, columns, status)
    return framed(mode, columns, LOGO_WIDE if kind == "wide" else LOGO_MEDIUM, status)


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
    sep = " · " if ui.colour_on() else " | "
    example = sep.join([ui.paint("HubSpot connected", ui.GOOD), ui.paint("writes off", ui.GOOD), ui.paint("Slack not set", ui.WARN)])
    for row in lines(example, cols):
        print(row)
