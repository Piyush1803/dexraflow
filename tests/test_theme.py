"""The terminal colours are the brand tokens, and every text colour is readable."""
import io
import re
from pathlib import Path

import pytest

from dexraflow import theme, ui

TOKENS = (Path(__file__).resolve().parent.parent / "docs" / "brand" / "tokens.css").read_text(encoding="utf-8")


def _block(selector: str) -> dict[str, str]:
    body = TOKENS.split(selector, 1)[1].split("}", 1)[0]
    return {k: v.lower() for k, v in re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})", body)}


@pytest.mark.parametrize("palette, selector", [(theme.LIGHT, ':root, [data-theme="light"] {'),
                                                (theme.DARK, '[data-theme="dark"] {')])
def test_every_colour_is_a_brand_token(palette, selector):
    tokens = _block(selector)
    for key, value in palette.items():
        assert tokens[key] == value, f"{key} is {value}, but tokens.css says {tokens[key]}"


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT])
def test_every_text_colour_holds_4_5_to_1_on_its_surface(palette):
    surface = theme.rgb(palette["surface"])
    for key in theme.TEXT:
        ratio = theme.contrast(theme.rgb(palette[key]), surface)
        assert ratio >= theme.MINIMUM_CONTRAST, f"{key} {palette[key]} is {ratio:.2f}:1 on {palette['surface']}"
    assert "signal" not in theme.TEXT                                    # amber is a mark, never words


def test_the_contrast_numbers_in_the_brand_note_are_current():
    note = (Path(__file__).resolve().parent.parent / "docs" / "brand.md").read_text(encoding="utf-8")
    for name, palette in (("dark", theme.DARK), ("light", theme.LIGHT)):
        for key in theme.TEXT:
            ratio = theme.contrast(theme.rgb(palette[key]), theme.rgb(palette["surface"]))
            assert f"| {name} | `{key}` | `{palette[key]}` | {ratio:.2f}:1 |" in note, (name, key)


def test_the_theme_is_dark_unless_set_to_light():
    assert theme.name({}) == "dark" and theme.name({"DEXRAFLOW_THEME": "Light"}) == "light"
    assert theme.palette({"DEXRAFLOW_THEME": "light"})["brand"] == (0x0B, 0x6E, 0x69)
    assert theme.palette({})["brand"] == (0x3B, 0xBF, 0xAF)


def test_status_colours_come_from_the_tokens(monkeypatch):
    class TTY(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("DEXRAFLOW_THEME", raising=False)
    monkeypatch.setenv("COLORTERM", "truecolor")
    ui.configure(stream=TTY())
    try:
        assert "38;2;76;196;138" in ui.paint("fine", ui.GOOD) and "38;2;242;118;109" in ui.paint("broken", ui.BAD)
        monkeypatch.delenv("COLORTERM")
        monkeypatch.setenv("TERM", "xterm")                              # only 16 colours: the standard ones
        assert ui.paint("fine", ui.GOOD) == "\x1b[32mfine\x1b[0m"
    finally:
        ui.restore()


@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT])
def test_the_command_list_pairs_hold_4_5_to_1(palette):
    for fg, bg in theme.PAIRS:
        ratio = theme.contrast(theme.rgb(palette[fg]), theme.rgb(palette[bg]))
        assert ratio >= theme.MINIMUM_CONTRAST, f"{fg} on {bg}: {ratio:.2f}:1"


def test_the_pair_numbers_in_the_brand_note_are_current():
    note = (Path(__file__).resolve().parent.parent / "docs" / "brand.md").read_text(encoding="utf-8")
    for name, palette in (("dark", theme.DARK), ("light", theme.LIGHT)):
        for fg, bg in theme.PAIRS:
            ratio = theme.contrast(theme.rgb(palette[fg]), theme.rgb(palette[bg]))
            assert f"| {name} | `{fg}` on `{bg}` | {ratio:.2f}:1 |" in note, (name, fg, bg)
