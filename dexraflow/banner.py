"""The welcome banner: the DEXRAFLOW wordmark and the logo mark, drawn in the terminal.

Original artwork, built only from Dexraflow's own logo and name:
  * the wordmark is a block-letter font drawn for this file;
  * the logo mark is computed from the geometry of the app icon
    (frontend/public/brand/dexraflow-app-icon.svg): a rounded teal tile, the white upright
    and D-shaped bowl joined by a bar, and the amber dot.

Colours are the website's own, never invented:
  * app icon: tile #0B6E69, mark #FFFFFF, dot #F2A23A;
  * site colour tokens (tailwind.config.ts, `dx`): brand-night #3BBFAF, the brand colour the
    site uses on dark surfaces, for the wordmark; night-ink-muted #95A7A3 for quiet text.

When it shows: only on a terminal, without --plain or --no-banner, once per session (the
home screen or the first-run wizard). In truecolor where the terminal says it supports it,
in the nearest 256 colours where it supports those, and in plain characters otherwise or
when NO_COLOR is set. Narrower than 80 columns, it is one short line instead; no line it
prints is ever wider than the terminal.
"""
from __future__ import annotations

import os
import shutil
import sys
from typing import Any, Callable

from . import __version__, ui

# ---------------------------------------------------------------- brand colours (see the docstring)
TILE = (0x0B, 0x6E, 0x69)          # app icon tile
MARK = (0xFF, 0xFF, 0xFF)          # app icon mark
DOT = (0xF2, 0xA2, 0x3A)           # app icon dot
WORDMARK = (0x3B, 0xBF, 0xAF)      # dx.brand-night
MUTED = (0x95, 0xA7, 0xA3)         # dx.night-ink-muted

TAGLINE = "Catches and fixes silent leaks in your GTM stack."
SUBTITLE = "Command-line interface"
PROMPT = "Type a number, or ? for help."
MIN_WIDTH = 80                      # narrower than this: the one-line banner

_state = {"shown": False, "enabled": True}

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


# ---------------------------------------------------------------- the logo mark, from the app icon's geometry
def _icon_pixel(u: float, v: float) -> tuple[int, int, int] | None:
    """The colour of the app icon at (u, v) in its 48 x 48 box, or None outside the tile."""
    r = 11.0                                                     # the tile's corner radius
    cx, cy = min(max(u, r), 48 - r), min(max(v, r), 48 - r)
    if not (0 <= u <= 48 and 0 <= v <= 48) or (u - cx) ** 2 + (v - cy) ** 2 > r * r:
        return None
    x, y = (u - 7) / 0.708, (v - 7) / 0.708                      # the mark's own coordinates
    if (x - 27.5) ** 2 + (y - 24) ** 2 <= 16:                    # the dot
        return DOT

    def bowl(radius: float, top: float, bottom: float) -> bool:  # the rectangle plus the half disc of the D
        return (18 <= x <= 24 and top <= y <= bottom) or (x >= 24 and (x - 24) ** 2 + (y - 24) ** 2 <= radius ** 2)
    if (6 <= x <= 14 and 6 <= y <= 42) or (14 <= x <= 24 and 21.5 <= y <= 26.5) or (bowl(18, 6, 42) and not bowl(10, 14, 34)):
        return MARK
    return TILE


LOGO = 20                           # logo width in columns; it is LOGO // 2 rows tall


def logo_pixels(size: int = LOGO) -> list[list[tuple[int, int, int] | None]]:
    """The icon sampled on a size x size grid, at the centre of each cell."""
    step = 48 / size
    return [[_icon_pixel((i + 0.5) * step, (j + 0.5) * step) for i in range(size)] for j in range(size)]


# ---------------------------------------------------------------- colour
def depth(env: Any = None) -> str:
    """'truecolor', '256' or 'none' for this terminal. 'none' whenever colour is off (NO_COLOR, --plain)."""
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

    def dist(a: list[int] | tuple[int, ...]) -> int:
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


def logo_lines(mode: str, size: int = LOGO) -> list[str]:
    """The logo mark, two pixels per character cell (upper and lower half blocks).
    In colour: the teal tile, white mark and amber dot. Without colour: the mark alone, as in
    the site's lockup, since a tile and a mark cannot be told apart in one colour."""
    px = logo_pixels(size)
    rows = []
    for j in range(0, size, 2):
        cells = []
        for top, bottom in zip(px[j], px[j + 1]):
            if mode == "none":                                   # the mark alone; the dot is left as a gap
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


# ---------------------------------------------------------------- the banner
def full(mode: str, status: str | None = None) -> list[str]:
    """The wide banner, exactly MIN_WIDTH columns: thin corner brackets, the wordmark on the
    left and the logo on the right, then the subtitle and the tagline."""
    words, logo = wordmark(), logo_lines(mode)
    gap = MIN_WIDTH - 4 - len(words[0]) - LOGO                  # two columns of margin on each side
    top_pad = (len(logo) - len(words)) // 2
    blank = " " * len(words[0])
    body = []
    for j, mark in enumerate(logo):
        w = words[j - top_pad] if 0 <= j - top_pad < len(words) else blank
        body.append("  " + paint(w, WORDMARK, mode, bold=True) + " " * gap + mark + "  ")
    edge = lambda left, right: paint(left, MUTED, mode) + " " * (MIN_WIDTH - 4) + paint(right, MUTED, mode)   # noqa: E731
    version = f"v{__version__}"
    if mode == "none":                                       # without the tile, its empty rows only add height
        body = [row for row in body if row.strip()]
    lines = [edge("┌─", "─┐"), *body, edge("└─", "─┘"),
             "  " + paint(SUBTITLE, MUTED, mode) + " " * (MIN_WIDTH - 4 - len(SUBTITLE) - len(version)) + paint(version, MUTED, mode),
             "  " + TAGLINE]
    if status is not None:
        lines += ["", "  " + status, "  " + PROMPT]
    return lines


def compact(mode: str, columns: int, status: str | None = None) -> list[str]:
    """One line for a narrow terminal, cut to fit: the logo's dot, the name, and as much of
    the subtitle as there is room for. The status and prompt lines follow if given."""
    head = "● DEXRAFLOW"
    tail = f"  {SUBTITLE}  v{__version__}"
    room = max(0, columns - 1 - len(head))
    tail = tail if len(tail) <= room else ""
    line = paint("●", DOT, mode) + " " + paint("DEXRAFLOW", WORDMARK, mode, bold=True) + paint(tail, MUTED, mode)
    lines = [line if columns > len(head) else paint("DEXRAFLOW"[:max(1, columns - 1)], WORDMARK, mode, bold=True)]
    if status is not None:
        lines += [status, PROMPT]
    return lines


def lines(status: str | None = None, columns: int | None = None, mode: str | None = None) -> list[str]:
    mode = depth() if mode is None else mode
    columns = columns or shutil.get_terminal_size((MIN_WIDTH, 24)).columns
    return full(mode, status) if columns >= MIN_WIDTH else compact(mode, columns, status)


def wanted() -> bool:
    """A terminal, and neither --plain nor --no-banner."""
    return bool(_state["enabled"]) and ui.on_terminal()


def configure(enabled: bool = True) -> None:
    _state.update(enabled=enabled, shown=False)


def show_once(out: Callable[[str], None] = print, status: str | None = None, columns: int | None = None) -> bool:
    """Print the banner the first time it is asked for in this session. Returns True if printed."""
    if _state["shown"] or not wanted():
        return False
    _state["shown"] = True
    for line in lines(status, columns):
        out(line)
    return True


if __name__ == "__main__":       # a preview for screenshots: python -m dexraflow.banner [columns]
    ui.configure()
    width = int(sys.argv[1]) if len(sys.argv) > 1 else None
    for row in lines("HubSpot connected | writes off | Slack not set" if not ui.colour_on() else
                     ui.paint("HubSpot connected", ui.GOOD) + " · " + ui.paint("writes off", ui.GOOD) + " · "
                     + ui.paint("Slack not set", ui.WARN), width):
        print(row)
