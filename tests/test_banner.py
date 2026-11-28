"""The welcome banner: brand colours, colour depth, narrow terminals, and when it is left out."""
import io

import pytest

from dexraflow import __version__, banner, cli, home, ui

STATUS = "HubSpot connected | writes off | Slack not set"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for name in ("NO_COLOR", "COLORTERM", "WT_SESSION", "TERM_PROGRAM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    ui.restore()
    banner.configure()
    yield
    ui.restore()
    banner.configure()


class TTY(io.StringIO):
    def isatty(self):
        return True


def visible(line: str) -> str:
    return ui.strip(line)


def test_the_colours_are_the_websites_own():
    assert banner.TILE == (0x0B, 0x6E, 0x69) and banner.MARK == (0xFF, 0xFF, 0xFF) and banner.DOT == (0xF2, 0xA2, 0x3A)   # app icon
    assert banner.WORDMARK == (0x3B, 0xBF, 0xAF) and banner.MUTED == (0x95, 0xA7, 0xA3)   # dx.brand-night, dx.night-ink-muted


def test_the_logo_mark_is_drawn_from_the_app_icon():
    px = banner.logo_pixels(20)
    colours = {p for row in px for p in row}
    assert colours == {None, banner.TILE, banner.MARK, banner.DOT}
    assert px[0][0] is None and px[10][10] in (banner.TILE, banner.MARK, banner.DOT)       # rounded corners, solid middle
    middle = px[10]
    assert banner.DOT in middle and middle.index(banner.DOT) > middle.index(banner.MARK)   # the dot sits right of the upright
    assert all(len(row) == 20 for row in px) and len(px) == 20


def test_truecolor_256_colours_and_plain_text(monkeypatch):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLORTERM", "truecolor")
    assert banner.depth() == "truecolor"
    text = "\n".join(banner.lines(STATUS, columns=100))
    assert "38;2;59;191;175" in text and "11;110;105" in text and "242;162;58" in text and "255;255;255" in text
    monkeypatch.delenv("COLORTERM")
    assert banner.depth() == "256"
    text = "\n".join(banner.lines(STATUS, columns=100))
    assert ";2;" not in text and f"38;5;{banner.to_256(banner.WORDMARK)}" in text
    monkeypatch.setenv("TERM", "xterm")
    assert banner.depth() == "none"
    assert "\x1b" not in "\n".join(banner.lines(STATUS, columns=100))
    assert banner.to_256((0x0B, 0x6E, 0x69)) == 23 and banner.to_256((0xFF, 0xFF, 0xFF)) == 231


def test_no_color_keeps_the_banner_but_drops_every_colour(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("COLORTERM", "truecolor")
    ui.configure(stream=TTY())
    assert banner.wanted() and banner.depth() == "none"
    out = []
    assert banner.show_once(out.append, STATUS, columns=100)
    text = "\n".join(out)
    assert "\x1b" not in text and "████" in text and "Command-line interface" in text
    assert "Catches and fixes silent leaks in your GTM stack." in text and "Type a number, or ? for help." in text


def test_the_wide_banner_layout_fits_80_columns_exactly():
    ui.configure(stream=TTY())
    for mode in ("truecolor", "256", "none"):
        rows = banner.lines(STATUS, columns=100, mode=mode)
        widths = {len(visible(r)) for r in rows}
        assert max(widths) == 80, mode
        assert visible(rows[0]).startswith("┌─") and visible(rows[0]).endswith("─┐")
        closing = next(r for r in rows if visible(r).startswith("└─"))
        assert visible(closing).endswith("─┘")
        art = rows[1:rows.index(closing)]
        assert any("████" in visible(r) for r in art)                    # the wordmark is on the left ...
        assert all(visible(r)[:2] == "  " for r in art)
        after = [visible(r) for r in rows[rows.index(closing) + 1:]]
        assert after[0].strip().startswith("Command-line interface") and after[1].strip() == banner.TAGLINE
        assert after[3].strip() == STATUS and after[4].strip() == "Type a number, or ? for help."
    words = banner.wordmark()
    assert len(words) == 5 and len({len(w) for w in words}) == 1


def test_a_narrow_terminal_gets_one_line_that_never_wraps():
    ui.configure(stream=TTY())
    for columns in (79, 60, 40, 20, 12, 8):
        rows = banner.lines(STATUS, columns=columns, mode="truecolor")
        assert len(visible(rows[0])) <= columns, columns
        assert "████" not in "\n".join(rows) and "┌" not in "\n".join(rows)
        assert rows[1:] == [STATUS, banner.PROMPT]
    assert visible(banner.lines(columns=60, mode="none")[0]) == f"● DEXRAFLOW  Command-line interface  v{__version__}"
    assert visible(banner.lines(columns=20, mode="none")[0]) == "● DEXRAFLOW"


def test_the_width_comes_from_the_terminal(monkeypatch):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLUMNS", "60")
    assert len(banner.lines(STATUS)) == 3
    monkeypatch.setenv("COLUMNS", "100")
    assert len(banner.lines(STATUS)) > 10


def test_no_banner_when_not_a_terminal_or_with_plain():
    ui.configure(stream=io.StringIO())                                   # a pipe, a file, a test
    assert not banner.wanted() and banner.show_once(lambda s: None, STATUS) is False
    assert home.first_screen(STATUS) == home.screen(STATUS)
    ui.configure(stream=TTY(), plain=True)                               # --plain
    assert not banner.wanted() and home.first_screen(STATUS) == home.screen(STATUS)
    assert "████" not in "\n".join(home.first_screen(STATUS))


def test_no_banner_flag(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "interactive", lambda: True)
    monkeypatch.setattr(home, "start", lambda run: seen.append(banner._state["enabled"]) or 0)
    assert cli.main(["--no-banner"]) == 0 and cli.main([]) == 0
    assert seen == [False, True]
    banner.configure(enabled=False)
    ui.configure(stream=TTY())
    assert not banner.wanted() and home.first_screen(STATUS) == home.screen(STATUS)


def test_the_banner_shows_once_per_session(monkeypatch, tmp_path):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLUMNS", "100")
    first = home.first_screen(STATUS)
    assert any("████" in visible(l) for l in first) and visible(first[-1]).strip().startswith("8  quit")
    assert "Type a number or a command name." not in "\n".join(first)    # the banner's own prompt line replaces it
    assert home.first_screen(STATUS) == home.screen(STATUS)              # not again after a command

    banner.configure()                                                   # a new session that starts with the wizard
    monkeypatch.chdir(tmp_path)
    out = []
    monkeypatch.setenv("DEXRAFLOW_CRM", "memory")                       # so the status line makes no call to HubSpot
    asks, secrets = iter(["424242", "/quit"]), iter(["made-up-token-for-banner", ""])
    home.start(run=lambda a: 0, ask=lambda prompt="": next(asks), secret=lambda prompt="": next(secrets),
               out=out.append, env_path=tmp_path / ".env", check=lambda: 0)
    text = "\n".join(visible(l) for l in out)
    assert text.count("Catches and fixes silent leaks") == 1                # before the wizard, and not again at the menu
    assert text.index("Catches and fixes silent leaks") < text.index("Welcome to Dexraflow.")
    assert f"Dexraflow {__version__}" in text                                     # the menu that follows is the ordinary screen
