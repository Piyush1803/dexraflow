"""`dexraflow demo` fits the terminal: every line is shorter than the terminal is wide, and the
Slack messages read as plain words, without Slack's raw markup."""
import io
from datetime import datetime, timezone

import pytest

from dexraflow import demo, ui

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


class TTY(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture(autouse=True)
def plain_output():
    ui.restore()
    yield
    ui.restore()


def lines_of(width, short, mode="none"):
    if mode == "colour":
        ui.configure(stream=TTY())
    elif mode == "plain":
        ui.configure(stream=TTY(), plain=True)
    out = []
    assert demo.run_demo(out.append, now=NOW, short=short, width=width) == 0
    return [l for chunk in out for l in chunk.split("\n")]


@pytest.mark.parametrize("width", [80, 90, 100])
@pytest.mark.parametrize("short", [True, False])
@pytest.mark.parametrize("mode", ["none", "plain", "colour"])
def test_no_line_is_wider_than_the_terminal(width, short, mode):
    lines = lines_of(width, short, mode)
    too_wide = [(len(ui.strip(l)), ui.strip(l)) for l in lines if len(ui.strip(l)) >= width]
    assert too_wide == [], too_wide[:3]
    if mode != "colour":
        assert not any("\x1b" in l for l in lines)                      # --plain and no terminal stay plain text


def test_the_slack_lines_wrap_under_the_message_and_lose_the_asterisks():
    lines = lines_of(80, short=True)
    slack = [i for i, l in enumerate(lines) if l.startswith(demo.SLACK_PREFIX)]
    assert len(slack) >= 6
    for i in slack:
        assert "*" not in lines[i]
        j = i + 1
        while j < len(lines) and lines[j].startswith(" " * len(demo.SLACK_PREFIX)) and lines[j].strip():
            assert "*" not in lines[j]                                      # a wrapped piece sits under the message
            j += 1
    text = "\n".join(lines)
    assert "belongs\n           to Riley Example." in text or "belongs to Riley Example." in text


def test_whole_lines_when_the_output_is_not_a_terminal():
    lines = lines_of(None, short=True)
    owner = [l for l in lines if l.startswith(demo.SLACK_PREFIX + "Owner assigned.")]
    assert owner and "It now belongs to Riley Example. To undo: `dexraflow undo 2`" in owner[0]   # one line, no asterisks
    assert max(len(l) for l in lines) > 100                             # nothing was wrapped


def test_the_width_comes_from_the_terminal_up_to_100(monkeypatch):
    monkeypatch.setattr(demo.sys, "stdout", io.StringIO())
    assert demo.terminal_width() is None                                 # a file or a pipe
    monkeypatch.setattr(demo.sys, "stdout", TTY())
    for columns, width in (("80", 80), ("92", 92), ("160", 100)):
        monkeypatch.setenv("COLUMNS", columns)
        assert demo.terminal_width() == width


def test_slack_markup_becomes_plain_words():
    assert demo.slack_text("It now belongs to *Riley Example*. To undo: `dexraflow undo 2`") == \
        "It now belongs to Riley Example. To undo: `dexraflow undo 2`"
    assert demo.slack_text("<@U0123ABCD> see <https://app.hubspot.com/x|ada@example.com>") == "@U0123ABCD see ada@example.com"
    assert demo.slack_text("2 * 3 and a*b stay") == "2 * 3 and a*b stay"


def test_the_opening_line_is_in_sentence_case():
    lines = lines_of(None, short=True)
    assert "  Dexraflow demo: made-up data, no accounts, no keys, nothing leaves this machine." in lines
    assert not any("DEXRAFLOW" in l for l in lines)                    # the brand: never all capitals
