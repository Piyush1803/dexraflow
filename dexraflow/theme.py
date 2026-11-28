"""Dexraflow's colours in a terminal, taken from the brand tokens (docs/brand/tokens.css).

Two palettes: the dark theme's tokens by default, since most terminals are dark, and the
light theme's tokens when DEXRAFLOW_THEME=light. Every text colour holds at least 4.5:1
against its theme's surface (see docs/brand.md and tests/test_theme.py). Amber (`signal`) is
a mark only, never text.

How many colours a terminal can show is read from the environment: truecolor, the 256-colour
palette, or only the basic 16 (where the standard ANSI colours are used instead).
"""
from __future__ import annotations

import os
from typing import Any

RGB = tuple[int, int, int]

DARK = {"surface": "#0c1315", "surface-raised": "#131d20", "on-brand": "#04201d", "ink": "#e6eeec", "ink-muted": "#95a7a3", "brand": "#3bbfaf", "signal": "#f2a23a",
        "success": "#4cc48a", "warning": "#f0a04b", "danger": "#f2766d"}
LIGHT = {"surface": "#f5f7f6", "surface-raised": "#ffffff", "on-brand": "#ffffff", "ink": "#0f1a1f", "ink-muted": "#4f5e5b", "brand": "#0b6e69", "signal": "#e8962e",
         "success": "#1e7a4a", "warning": "#9a5b00", "danger": "#b8322b"}
TEXT = ("ink", "ink-muted", "brand", "success", "warning", "danger")      # the colours used for words
PAIRS = (("ink", "surface-raised"), ("ink-muted", "surface-raised"), ("on-brand", "brand"))   # the "/" list: rows, fixes, selected row
MINIMUM_CONTRAST = 4.5


def rgb(value: str) -> RGB:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def name(env: Any = None) -> str:
    """'light' when DEXRAFLOW_THEME=light, else 'dark'."""
    env = os.environ if env is None else env
    return "light" if env.get("DEXRAFLOW_THEME", "").strip().lower() == "light" else "dark"


def palette(env: Any = None) -> dict[str, RGB]:
    return {k: rgb(v) for k, v in (LIGHT if name(env) == "light" else DARK).items()}


# ---------------------------------------------------------------- contrast (WCAG 2)
def _channel(c: int) -> float:
    s = c / 255
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def luminance(colour: RGB) -> float:
    r, g, b = (_channel(c) for c in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: RGB, b: RGB) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------- what the terminal can show
def depth(env: Any = None) -> str:
    """'truecolor', '256' or '16' for this terminal."""
    env = os.environ if env is None else env
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION"):
        return "truecolor"
    if "256" in env.get("TERM", "") or env.get("TERM_PROGRAM") in ("Apple_Terminal", "iTerm.app", "vscode", "WezTerm"):
        return "256"
    return "16"


def to_256(colour: RGB) -> int:
    """The nearest colour in the xterm 256-colour palette (the 6x6x6 cube or the grey ramp)."""
    levels = [0, 95, 135, 175, 215, 255]
    cube = [min(range(6), key=lambda i: abs(levels[i] - c)) for c in colour]
    cube_rgb = [levels[i] for i in cube]
    grey_i = min(23, max(0, round((sum(colour) / 3 - 8) / 10)))
    grey = 8 + 10 * grey_i

    def dist(a: Any) -> int:
        return sum((x - y) ** 2 for x, y in zip(a, colour))
    return 232 + grey_i if dist((grey, grey, grey)) < dist(cube_rgb) else 16 + 36 * cube[0] + 6 * cube[1] + cube[2]


def sgr(colour: RGB, mode: str, ground: int = 38) -> str:
    """The escape parameters for `colour`; ground 38 = text, 48 = background."""
    if mode == "truecolor":
        return f"{ground};2;{colour[0]};{colour[1]};{colour[2]}"
    return f"{ground};5;{to_256(colour)}"
