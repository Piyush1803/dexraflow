"""The welcome banner: drawn from the app icon, sized to the terminal, and left out when it should be."""
import io
from pathlib import Path

import pytest

from dexraflow import __version__, banner, cli, home, icon, ui
from tests.snapshot_util import snapshot

STATUS = "HubSpot connected | writes off | Slack not set"
FRONTEND_ICON = Path(__file__).resolve().parent.parent / "dexraflow" / "assets" / "dexraflow-app-icon.svg"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for name in ("NO_COLOR", "COLORTERM", "WT_SESSION", "TERM_PROGRAM", "COLUMNS"):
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


# ---------------------------------------------------------------- the artwork
def test_the_colours_come_from_the_app_icon_file_and_the_site_tokens():
    assert icon.colours()[0] == (0x0B, 0x6E, 0x69) and icon.colours()[-1] == (0xF2, 0xA2, 0x3A)
    assert banner.TILE == (0x0B, 0x6E, 0x69) and banner.MARK == (0xFF, 0xFF, 0xFF) and banner.DOT == (0xF2, 0xA2, 0x3A)
    assert banner.WORDMARK == (0x3B, 0xBF, 0xAF) and banner.MUTED == (0x95, 0xA7, 0xA3)   # dx.brand-night, dx.night-ink-muted
    text = FRONTEND_ICON.read_text(encoding="utf-8")
    assert 'fill="#0B6E69"' in text and 'fill="#F2A23A"' in text and 'viewBox="0 0 48 48"' in text


def test_the_logo_mark_is_sampled_from_the_svg_and_scales():
    for size in (12, 14, 20, 24, 40):
        px = icon.sample(size)
        assert len(px) == size and all(len(row) == size for row in px)
        assert px[0][0] is None and px[size // 2][size // 2] is not None            # rounded corners, a solid middle
        assert {p for row in px for p in row} <= {None, banner.TILE, banner.MARK, banner.DOT}
    big = icon.sample(48)                                                            # one cell per unit of the icon
    assert big[24][27] == banner.DOT and big[24][13] == banner.MARK and big[2][24] == banner.TILE and big[24][9] == banner.TILE
    assert big[24][21] == banner.MARK and big[24][30] == banner.TILE and big[24][36] == banner.MARK   # bar, the D's hole, its bowl
    assert icon.colour_at(27.5 * 0.708 + 7, 24 * 0.708 + 7) == banner.DOT           # the dot's centre, through the group transform


def test_the_sampler_reads_any_icon_file(tmp_path):
    other = tmp_path / "square.svg"
    other.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#123456"/>'
                     '<path fill="#ffffff" fill-rule="evenodd" d="M2 2H8V8H2Z M4 4H6V6H4Z"/></svg>', encoding="utf-8")
    px = icon.sample(10, str(other), sub=2)
    assert px[0][0] == (0x12, 0x34, 0x56) and px[3][2] == (255, 255, 255) and px[5][5] == (0x12, 0x34, 0x56)   # the hole stays empty


# ---------------------------------------------------------------- sizes
@pytest.mark.parametrize("columns", [120, 100, 80, 60])
def test_snapshot_of_the_plain_text_banner(columns):
    rows = banner.lines(STATUS, columns=columns, mode="none")
    assert all(len(r) < columns for r in rows), [len(r) for r in rows]
    text = "\n".join(rows).replace(f"v{__version__}", "v" + "#" * len(__version__))   # a release changes no snapshot
    snapshot(f"banner_{columns}", text, ascii_only=False)


@pytest.mark.parametrize("columns", [200, 140, 120, 101, 100, 99, 90, 81, 80, 79, 60, 40, 24, 12, 6])
def test_no_line_is_ever_as_wide_as_the_terminal(columns):
    for mode in ("truecolor", "256", "none"):
        for status in (STATUS, "HubSpot connected · writes off · Slack not set", None):
            rows = banner.lines(status, columns=columns, mode=mode)
            assert rows and all(len(visible(r)) < columns for r in rows), (columns, mode, [len(visible(r)) for r in rows])


def test_three_layouts_by_width():
    assert [banner.layout(c) for c in (140, 100, 99, 80, 79, 40)] == ["wide", "wide", "medium", "medium", "narrow", "narrow"]
    wide, medium = banner.lines(STATUS, columns=120, mode="truecolor"), banner.lines(STATUS, columns=90, mode="truecolor")
    assert len(visible(wide[0])) == 119 and len(visible(medium[0])) == 89                 # the frame spans the terminal
    assert visible(wide[0]).startswith("┌─") and visible(wide[0]).endswith("─┐")
    art = lambda rows: rows[1:next(i for i, r in enumerate(rows) if visible(r).startswith("└─"))]   # noqa: E731
    assert len(art(wide)) == banner.LOGO_WIDE // 2 and len(art(medium)) == banner.LOGO_MEDIUM // 2  # a smaller mark at medium
    assert all("█" in visible(r)[:56] for r in art(wide)[2:7])                             # the wordmark, left
    assert all(not visible(r)[56:].strip() == "" for r in art(wide))                       # the mark, right
    narrow = banner.lines(STATUS, columns=60, mode="none")
    assert narrow[0].startswith(f"● DEXRAFLOW v{__version__} · Catches") and "┌" not in "\n".join(narrow)
    assert narrow[1:] == [STATUS, banner.HINT]
    assert banner.lines(columns=79, mode="none") == [f"● DEXRAFLOW v{__version__} · {banner.TAGLINE}"]


def test_the_width_is_read_each_time_from_the_terminal(monkeypatch):
    monkeypatch.setenv("COLUMNS", "60")
    assert banner.layout(banner.width()) == "narrow" and len(banner.lines(STATUS, mode="none")) == 3
    monkeypatch.setenv("COLUMNS", "120")
    assert banner.layout(banner.width()) == "wide" and len(visible(banner.lines(STATUS, mode="none")[0])) == 119


def test_truecolor_256_colours_and_no_colour(monkeypatch):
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
    assert banner.depth() == "none" and "\x1b" not in "\n".join(banner.lines(STATUS, columns=100))


# ---------------------------------------------------------------- when it is left out
def test_no_art_when_not_a_terminal_with_plain_no_color_or_no_banner(monkeypatch):
    ui.configure(stream=io.StringIO())                                   # a pipe, a file, a test
    assert not banner.wanted() and home.home_screen(STATUS) == home.screen(STATUS)
    ui.configure(stream=TTY(), plain=True)                               # --plain
    assert not banner.wanted() and home.home_screen(STATUS) == home.screen(STATUS)
    ui.configure(stream=TTY())
    assert banner.wanted() and "████" in "\n".join(home.home_screen(STATUS, columns=100))
    monkeypatch.setenv("NO_COLOR", "1")                                  # NO_COLOR
    ui.configure(stream=TTY())
    assert not banner.wanted() and "████" not in "\n".join(home.home_screen(STATUS, columns=100))
    monkeypatch.delenv("NO_COLOR")
    banner.configure(enabled=False)                                      # --no-banner
    ui.configure(stream=TTY())
    assert not banner.wanted() and home.home_screen(STATUS) == home.screen(STATUS)


def test_no_banner_flag(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "interactive", lambda: True)
    monkeypatch.setattr(home, "start", lambda run: seen.append(banner._state["enabled"]) or 0)
    assert cli.main(["--no-banner"]) == 0 and cli.main([]) == 0
    assert seen == [False, True]


# ---------------------------------------------------------------- redrawn with the home screen
def test_the_home_screen_redraws_the_banner_at_the_new_width_and_clear_redraws_it(monkeypatch):
    ui.configure(stream=TTY())
    script = iter([("4", "120"), ("clear", "60"), ("/quit", "90")])     # what is typed, then the width it leaves behind
    out = []

    def ask(prompt=""):
        typed, columns = next(script)
        monkeypatch.setenv("COLUMNS", columns)                           # the user resizes the window
        return typed
    monkeypatch.setenv("COLUMNS", "100")
    home.menu(run=lambda a: 0, ask=ask, out=out.append, status=lambda: STATUS)
    frames = [len(visible(l)) for l in out if visible(l).startswith("┌─")]
    assert frames == [99, 119]                                           # at 100 columns, then at 120 after the command
    narrow = [visible(l) for l in out if visible(l).startswith("● DEXRAFLOW")]
    assert len(narrow) == 1 and len(narrow[0]) < 60                      # clear redraws at 60
    assert out.index(home.CLEAR) < out.index(next(l for l in out if visible(l).startswith("● DEXRAFLOW")))


def test_clear_on_a_pipe_does_not_send_codes():
    out = []
    answers = iter(["clear", "/quit"])
    home.menu(run=lambda a: 0, ask=lambda p="": next(answers), out=out.append, status=lambda: STATUS)
    assert home.CLEAR not in out and sum(1 for l in out if l.startswith("Dexraflow ")) == 2


def test_the_banner_comes_before_the_wizard(monkeypatch, tmp_path):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("DEXRAFLOW_CRM", "memory")                       # so the status line makes no call to HubSpot
    monkeypatch.chdir(tmp_path)
    out = []
    asks, secrets = iter(["424242", "/quit"]), iter(["made-up-token-for-banner", ""])
    home.start(run=lambda a: 0, ask=lambda prompt="": next(asks), secret=lambda prompt="": next(secrets),
               out=out.append, env_path=tmp_path / ".env", check=lambda: 0)
    text = "\n".join(visible(l) for l in out)
    assert text.index("Catches and fixes silent leaks") < text.index("Welcome to Dexraflow.")
    assert text.count("Catches and fixes silent leaks") == 2             # and again with the home screen


def test_the_mark_sits_a_few_spaces_after_the_wordmark_and_the_frame_spans_the_width():
    word_end = 2 + len(banner.wordmark()[0])                             # two columns of margin, then the wordmark
    for columns in (200, 120, 100, 99, 80):
        rows = [visible(r) for r in banner.lines(STATUS, columns=columns, mode="truecolor")]
        assert len(rows[0]) == columns - 1 and rows[0].startswith("┌─") and rows[0].endswith("─┐")
        closing = next(i for i, r in enumerate(rows) if r.startswith("└─"))
        assert len(rows[closing]) == columns - 1 and all(len(r) == columns - 1 for r in rows[1:closing])
        middle = rows[1 + (closing - 1) // 2]                            # a row through the middle of the tile
        assert middle[word_end:word_end + banner.LOGO_GAP] == " " * banner.LOGO_GAP
        assert middle[word_end + banner.LOGO_GAP] != " "                 # the tile starts right there, not at the right edge
