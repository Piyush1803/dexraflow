"""The terminal output layer: colour only in a terminal, plain text otherwise, and masking."""
import io

import pytest

from dexraflow import ui


@pytest.fixture(autouse=True)
def plain_output(monkeypatch):
    for name in ("COLORTERM", "WT_SESSION", "TERM_PROGRAM", "DEXRAFLOW_THEME"):     # a 16-colour terminal unless a test says otherwise,
        monkeypatch.delenv(name, raising=False)                                    # whatever terminal runs the tests
    monkeypatch.setenv("TERM", "xterm")
    ui.restore()
    yield
    ui.restore()


class TTY(io.StringIO):
    def isatty(self):
        return True


def test_colour_only_in_a_terminal_and_never_with_no_color_or_plain(monkeypatch):
    ui.configure(stream=io.StringIO())
    assert not ui.colour_on() and ui.verdict("Fine.", ui.GOOD) == "Fine." and ui.bar(1, 2, 4) == "##  "
    ui.configure(stream=TTY())
    assert ui.colour_on() and "\x1b[32" in ui.verdict("Fine.", ui.GOOD) and "█" in ui.bar(1, 2, 4)
    ui.configure(stream=TTY(), plain=True)
    assert not ui.colour_on()
    monkeypatch.setenv("NO_COLOR", "")
    ui.configure(stream=TTY())
    assert not ui.colour_on()


def test_the_coloured_result_uses_red_green_and_yellow_and_highlights_the_follow_up(monkeypatch):
    ui.configure(stream=TTY())
    lines = ui.result("Problem.", ui.BAD, ["  a"], follow=("Worth following up", ["  b"]), next_command="dexraflow x")
    assert "\x1b[31" in lines[0] and "✘" in lines[0]
    block = [l for l in lines if "┃" in l]
    assert len(block) == 2 and "\x1b[33" in block[0] and "Worth following up" in block[0]
    assert ui.strip(lines[-1]) == "Next: dexraflow x"
    monkeypatch.setenv("COLORTERM", "truecolor")                         # a full-colour terminal: the brand's danger and warning
    lines = ui.result("Problem.", ui.BAD, ["  a"], follow=("Worth following up", ["  b"]))
    assert "38;2;242;118;109" in lines[0] and "38;2;240;160;75" in [l for l in lines if "┃" in l][0]
    ui.restore()
    plain = ui.result("Problem.", ui.BAD, ["  a"], follow=("Worth following up", ["  b"]), next_command="dexraflow x")
    assert plain[0] == "Problem." and "\x1b" not in "".join(plain) and plain[-1] == "Next: dexraflow x"


def test_mask_hides_the_middle_of_email_addresses():
    assert ui.mask_text("ada.example@example.com and jo@example.com") == "ad***le@example.com and j***@example.com"
    assert ui.mask_text("prospect00@example.com, x@example.com") == "pr***00@example.com, x***@example.com"
    assert ui.mask_text("no address here") == "no address here"
