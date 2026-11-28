"""The welcome banner: the plane bar, the logo mark beside the name, sized to the terminal, and
left out when it should be."""
import io
from pathlib import Path

import pytest

from dexraflow import __version__, banner, cli, home, icon, theme, ui
from tests.snapshot_util import snapshot

STATUS = "HubSpot connected | writes off | Slack not set"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for name in ("NO_COLOR", "COLORTERM", "WT_SESSION", "TERM_PROGRAM", "COLUMNS", "DEXRAFLOW_THEME"):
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
def test_the_mark_files_are_the_brand_files_unchanged():
    for name in ("dexraflow-mark.svg", "dexraflow-mark-reversed.svg", "dexraflow-mark-mono.svg"):
        assert (ROOT / "dexraflow" / "assets" / name).read_bytes() == (ROOT / "docs" / "brand" / "logos" / name).read_bytes()


def test_the_mark_is_sampled_from_the_logo_file_in_its_own_colours():
    dark, light = (str(banner.MARKS[t]) for t in ("dark", "light"))
    assert icon.colours(dark) == [theme.rgb("#3bbfaf")] * 3 + [theme.rgb("#f2a23a")]
    assert icon.colours(light) == [theme.rgb("#0b6e69")] * 3 + [theme.rgb("#e8962e")]
    px = icon.sample(banner.MARK_SIZE, dark)
    seen = {p for row in px for p in row}
    assert seen == {None, theme.rgb("#3bbfaf"), theme.rgb("#f2a23a")}          # the mark and its amber node


def test_the_sampler_reads_any_logo_file(tmp_path):
    other = tmp_path / "square.svg"
    other.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#123456"/>'
                     '<path fill="#ffffff" fill-rule="evenodd" d="M2 2H8V8H2Z M4 4H6V6H4Z"/></svg>', encoding="utf-8")
    px = icon.sample(10, str(other), sub=2)
    assert px[0][0] == (0x12, 0x34, 0x56) and px[3][2] == (255, 255, 255) and px[5][5] == (0x12, 0x34, 0x56)


# ---------------------------------------------------------------- sizes
@pytest.mark.parametrize("columns", [120, 80, 60])
def test_snapshot_of_the_plain_text_banner(columns):
    rows = banner.lines(STATUS, columns=columns, mode="none")
    assert all(len(r) < columns for r in rows), [len(r) for r in rows]
    text = "\n".join(rows).replace(f"v{__version__}", "v" + "#" * len(__version__))   # a release changes no snapshot
    snapshot(f"banner_{columns}", text, ascii_only=False)


@pytest.mark.parametrize("columns", [200, 140, 120, 100, 81, 80, 79, 60, 40, 24, 12, 6])
def test_no_line_is_ever_as_wide_as_the_terminal(columns):
    for mode in ("truecolor", "256", "none"):
        for status in (STATUS, "HubSpot connected · writes off · Slack not set", None):
            rows = banner.lines(status, columns=columns, mode=mode)
            assert rows and all(len(visible(r)) < columns for r in rows), (columns, mode, [len(visible(r)) for r in rows])


def test_the_plane_spans_the_terminal_and_the_name_is_never_in_capitals():
    for columns in (200, 120, 80):
        rows = [visible(r) for r in banner.lines(STATUS, columns=columns, mode="truecolor")]
        assert rows[0] == banner.PLANE * (columns - 1)                           # a straight bar, no corner frame
        assert not any(c in "\n".join(rows) for c in "┌┐└┘")
    for columns in (120, 60):
        text = "\n".join(banner.lines(STATUS, columns=columns, mode="none"))
        assert "Dexraflow" in text and "DEXRAFLOW" not in text and banner.TAGLINE[:20] in text


def test_the_mark_sits_beside_the_name_and_the_tagline():
    rows = [visible(r) for r in banner.lines(STATUS, columns=120, mode="none")]
    named = next(r for r in rows if "Dexraflow" in r)
    tag = rows[rows.index(named) + 1]
    start = 2 + banner.MARK_SIZE + banner.MARK_GAP
    assert named[:2] == "  " and named[2:2 + banner.MARK_SIZE].strip() and named[start:].startswith("Dexraflow  v")
    assert tag[start:] == banner.TAGLINE and tag[2:2 + banner.MARK_SIZE].strip()


def test_two_layouts_by_width():
    assert [banner.layout(c) for c in (140, 80, 79, 40)] == ["full", "full", "narrow", "narrow"]
    narrow = banner.lines(STATUS, columns=60, mode="none")
    assert narrow[0].startswith(f"● Dexraflow v{__version__} · Catch") and banner.PLANE not in "\n".join(narrow)
    assert narrow[1:] == [STATUS, banner.HINT]
    assert banner.lines(columns=79, mode="none") == [f"● Dexraflow v{__version__} · {banner.TAGLINE}"]


def test_the_width_is_read_each_time_from_the_terminal(monkeypatch):
    monkeypatch.setenv("COLUMNS", "60")
    assert banner.layout(banner.width()) == "narrow" and len(banner.lines(STATUS, mode="none")) == 3
    monkeypatch.setenv("COLUMNS", "120")
    assert banner.layout(banner.width()) == "full" and len(visible(banner.lines(STATUS, mode="none")[0])) == 119


# ---------------------------------------------------------------- colour
def test_teal_for_dark_terminals_and_the_light_teal_with_the_light_theme(monkeypatch):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLORTERM", "truecolor")
    text = "\n".join(banner.lines(STATUS, columns=100))
    assert "38;2;59;191;175" in text and "11;110;105" not in text                # #3bbfaf
    monkeypatch.setenv("DEXRAFLOW_THEME", "light")
    text = "\n".join(banner.lines(STATUS, columns=100))
    assert "38;2;11;110;105" in text and "59;191;175" not in text                # #0b6e69


def test_one_amber_signal_on_the_screen(monkeypatch):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLORTERM", "truecolor")
    for theme_name, amber in (("dark", "242;162;58"), ("light", "232;150;46")):
        monkeypatch.setenv("DEXRAFLOW_THEME", theme_name)
        for columns in (120, 60):
            status = home.status_line([("HubSpot connected", ui.GOOD), ("writes off", ui.GOOD), ("Slack not set", ui.WARN)])
            rows = banner.lines(status, columns=columns) + [""] + home.menu_items(columns)
            ambers = [r for r in rows if amber in r]
            assert len(ambers) == 1, (theme_name, columns, len(ambers))           # the mark's node, or the dot when narrow
            assert ambers[0].count(amber) <= 2                                   # one node: at most two half cells


def test_status_words_carry_an_icon_beside_the_colour(monkeypatch):
    ui.configure(stream=TTY())
    line = visible(home.status_line([("HubSpot connected", ui.GOOD), ("Slack not set", ui.WARN), ("rules file has a problem", ui.BAD)]))
    assert line == "✔ HubSpot connected · ▲ Slack not set · ✘ rules file has a problem"
    ui.configure(stream=io.StringIO())
    assert home.status_line([("HubSpot connected", ui.GOOD), ("Slack not set", ui.WARN)]) == "HubSpot connected | Slack not set"


def test_truecolor_256_colours_and_no_colour(monkeypatch):
    ui.configure(stream=TTY())
    monkeypatch.setenv("COLORTERM", "truecolor")
    assert banner.depth() == "truecolor"
    monkeypatch.delenv("COLORTERM")
    assert banner.depth() == "256"
    text = "\n".join(banner.lines(STATUS, columns=100))
    assert ";2;" not in text and f"38;5;{banner.to_256(theme.rgb('#3bbfaf'))}" in text
    monkeypatch.setenv("TERM", "xterm")
    assert banner.depth() == "none" and "\x1b" not in "\n".join(banner.lines(STATUS, columns=100))


# ---------------------------------------------------------------- when it is left out
def test_no_art_when_not_a_terminal_with_plain_no_color_or_no_banner(monkeypatch):
    ui.configure(stream=io.StringIO())                                   # a pipe, a file, a test
    assert not banner.wanted() and home.home_screen(STATUS) == home.screen(STATUS)
    ui.configure(stream=TTY(), plain=True)                               # --plain
    assert not banner.wanted() and home.home_screen(STATUS) == home.screen(STATUS)
    ui.configure(stream=TTY())
    assert banner.wanted() and banner.PLANE in "\n".join(home.home_screen(STATUS, columns=100))
    monkeypatch.setenv("NO_COLOR", "1")                                  # NO_COLOR
    ui.configure(stream=TTY())
    assert not banner.wanted() and banner.PLANE not in "\n".join(home.home_screen(STATUS, columns=100))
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
    planes = [len(visible(l)) for l in out if visible(l).startswith(banner.PLANE)]
    assert planes == [99, 119]                                           # at 100 columns, then at 120 after the command
    narrow = [visible(l) for l in out if visible(l).startswith("● Dexraflow")]
    assert len(narrow) == 1 and len(narrow[0]) < 60                      # clear redraws at 60
    assert out.index(home.CLEAR) < out.index(next(l for l in out if visible(l).startswith("● Dexraflow")))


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
               out=out.append, env_path=tmp_path / ".env", check=lambda: 0, owners_step=None)
    text = "\n".join(visible(l) for l in out)
    assert text.index(banner.TAGLINE) < text.index("Welcome to Dexraflow.")
    assert text.count(banner.TAGLINE) == 2                               # and again with the home screen
