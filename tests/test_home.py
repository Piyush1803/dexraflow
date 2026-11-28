"""The setup wizard, the home screen and the global --mask and --plain flags."""
import os
import re
import stat
import sys

import pytest

from dexraflow import __version__, cli, home, logs, setup_wizard, ui
from dexraflow.testing import FakeHTTP

TOKEN = "made-up-wizard-token-6f2c9a41"
HOOK = "https://hooks.slack.com/services/T00000000/B00000000/" + "w" * 24
INFO = "/oauth/v2/private-apps/get/access-token-info"


@pytest.fixture(autouse=True)
def plain_output():
    ui.restore()
    yield
    ui.restore()


def answers(*items):
    """An input() stand-in that gives these answers in order; EOF after the last one."""
    left = list(items)

    def ask(prompt=""):
        asked.append(prompt)
        if not left:
            raise EOFError
        item = left.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item
    asked: list[str] = []
    ask.asked = asked
    return ask


def token_info(hub=424242):
    return {"request": {"method": "POST", "url": INFO, "json_contains": {"tokenKey": TOKEN}},
            "response": {"status": 200, "json": {"hubId": hub, "scopes": ["crm.objects.contacts.read", "crm.objects.owners.read", "forms"]}}}


# ---------------------------------------------------------------- the setup wizard
def test_the_wizard_writes_only_what_was_typed_for_the_owner_only_and_never_shows_the_key(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEXRAFLOW_LOG", str(tmp_path / "dexraflow.log"))
    logs.setup(debug=True)                                           # even the debug log must not hold the key
    out, checked = [], []
    secret = answers(TOKEN, "")                                       # the key, then Enter to skip Slack
    ask = answers("not-a-number", "424242")                           # a wrong portal id first

    def check():
        checked.append((os.environ.get("HUBSPOT_ACCESS_TOKEN") == TOKEN, os.environ.get("HUBSPOT_PORTAL_ID")))
        from dexraflow import doctor
        return doctor.run(http=FakeHTTP([token_info()]), ai_probe=None, out=out.append)
    code = setup_wizard.run(ask=ask, secret=secret, out=out.append, env_path=tmp_path / ".env", check=check, owners_step=None)
    logs.setup(to_file=False)
    env = tmp_path / ".env"
    assert code == 0 and checked == [(True, "424242")]
    assert env.read_text(encoding="utf-8") == f"HUBSPOT_ACCESS_TOKEN={TOKEN}\nHUBSPOT_PORTAL_ID=424242\n"   # no empty lines, no Slack line
    if os.name == "posix":
        assert stat.S_IMODE(env.stat().st_mode) == 0o600                                              # owner only
    assert "ALLOWED_WRITE_PORTALS" not in env.read_text(encoding="utf-8") and not os.environ.get("ALLOWED_WRITE_PORTALS")
    assert "hidden as you type" in secret.asked[0] and "optional" in secret.asked[1]                     # both secrets are hidden input
    text = "\n".join(out)
    assert "The portal id is digits only" in text and "Writes stay off: ALLOWED_WRITE_PORTALS is not set." in text
    assert "PASS  HubSpot key: is valid" in text
    log = (tmp_path / "dexraflow.log").read_text(encoding="utf-8") if (tmp_path / "dexraflow.log").exists() else ""
    assert TOKEN not in text and TOKEN not in log and TOKEN[-8:] not in text


def test_the_wizard_keeps_the_slack_webhook_secret_and_checks_its_form(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    out = []
    code = setup_wizard.run(ask=answers("424242"), secret=answers(TOKEN, "hooks.slack.com/not-a-url", HOOK),
                            out=out.append, env_path=tmp_path / ".env", check=lambda: 0, owners_step=None)
    assert code == 0
    assert (tmp_path / ".env").read_text(encoding="utf-8").splitlines() == [
        f"HUBSPOT_ACCESS_TOKEN={TOKEN}", "HUBSPOT_PORTAL_ID=424242", f"SLACK_WEBHOOK_URL={HOOK}"]
    text = "\n".join(out)
    assert "starting with https://" in text and "w" * 24 not in text and TOKEN not in text


def test_stopping_the_wizard_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for secret, ask in ((answers(EOFError()), answers()), (answers(TOKEN), answers(KeyboardInterrupt())),
                        (answers("", "", ""), answers())):                 # three empty keys in a row
        out = []
        assert setup_wizard.run(ask=ask, secret=secret, out=out.append, env_path=tmp_path / ".env", check=lambda: 0, owners_step=None) is None
        assert "Nothing was written." in "\n".join(out) and not (tmp_path / ".env").exists()
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- the home screen
def test_the_menu_runs_commands_by_number_or_name_and_comes_back(monkeypatch):
    ran, out = [], []
    ask = answers("3", "scorecard --days 28", "/help", "bogus", "10", "6", "remind reps after 30 minutes", "6", "", "run", "/quit")
    assert home.menu(run=lambda args: ran.append(args) or 0, ask=ask, out=out.append, status=lambda: "status") == 0
    assert ran == [["run", "--dry-run"], ["scorecard", "--days", "28"], ["ask", "remind reps after 30 minutes"],
                   ["run", "--dry-run"]]                               # the menu's run is always a dry run
    text = "\n".join(out)
    assert text.count("Type a number or a command name, or ? for help.") == 1 + len(ran)   # back to the menu after each command
    assert "'bogus' is not a choice." in text and "'10' is not a choice." in text
    assert "a real run is `dexraflow run`" in text and "Bye." in text
    assert "$ dexraflow run --dry-run" in text


@pytest.mark.parametrize("key", ["?", "/help", "help", " HELP "])
def test_every_help_key_shows_the_same_help(key):
    out = []
    answers_ = iter([key, "/quit"])
    home.menu(run=lambda a: pytest.fail("help ran a command"), ask=lambda p="": next(answers_), out=out.append, status=lambda: "s")
    assert home.help_lines()[0] in out and "is not a choice" not in "\n".join(out)


def test_the_banner_and_the_menu_give_the_same_hint():
    from dexraflow import banner
    assert home.screen("s")[-1] == banner.HINT == "Type a number or a command name, or ? for help."
    assert banner.lines("s", columns=100, mode="none")[-1].strip() == banner.HINT
    assert banner.lines("s", columns=60, mode="none")[-1] == banner.HINT
    out = []
    answers_ = iter(["nope", "/quit"])
    home.menu(run=lambda a: 0, ask=lambda p="": next(answers_), out=out.append, status=lambda: "s")
    assert any(l.endswith("a command name, or ? for help.") and "not a choice" in l for l in out)


def test_choices_and_the_screen():
    assert home.choose("1") == ["demo"] and home.choose(" Doctor ") == ["doctor"] and home.choose("9") == []
    assert home.choose("8") == ["clear"] and home.choose("clear") == ["clear"]
    for leave in ("quit", "/quit", "q", "exit"):
        assert home.choose(leave) == []
    assert home.choose("run --dry-run") == ["run", "--dry-run"] and home.choose("audit --days 30") == ["audit", "--days", "30"]
    assert home.choose("0") is None and home.choose("bogus") is None and home.choose('"unclosed') is None
    assert home.choose("connector list") == ["connector", "list"] and home.choose("/doctor") == ["doctor"]   # every command, by name
    lines = home.screen("HubSpot connected | writes off | Slack not set")
    assert lines[0] == f"Dexraflow {__version__}" and lines[1] == "HubSpot connected | writes off | Slack not set"
    names = [m[0] for m in home.MENU]
    assert names == ["demo", "audit", "run", "scorecard", "suggest", "ask", "doctor", "clear", "quit"]
    for name, _, label, _ in home.MENU[:-1]:
        row = next(l for l in lines if f"  {name} " in l)
        assert row.endswith(label) and label in (home.READ_ONLY, home.CHANGES)
    assert [m[0] for m in home.MENU if m[2] == home.CHANGES] == ["ask"]
    assert max(len(l) for l in lines + home.help_lines()) <= 80


def test_the_status_line(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert home.hubspot_status() == ("HubSpot not set up", ui.BAD)
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", TOKEN)
    monkeypatch.setenv("HUBSPOT_PORTAL_ID", "424242")
    assert home.hubspot_status(FakeHTTP([token_info()])) == ("HubSpot connected", ui.GOOD)
    rejected = [{"request": {}, "response": {"status": 401, "json": {}}}] * 2
    assert home.hubspot_status(FakeHTTP(rejected)) == ("HubSpot key not accepted", ui.BAD)
    assert home.hubspot_status(FakeHTTP([token_info(hub=999)])) == ("HubSpot key not accepted", ui.BAD)
    assert home.local_status() == [("writes off", ui.GOOD), ("Slack not set", ui.WARN)]
    (tmp_path / "rules.yaml").write_text("actions:\n  assign_owner: auto\n", encoding="utf-8")
    assert home.local_status()[0] == ("writes off", ui.GOOD)            # a rule is on, but the account is not allowed
    monkeypatch.setenv("ALLOWED_WRITE_PORTALS", "424242")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", HOOK)
    assert home.local_status() == [("writes on", ui.WARN), ("Slack set", ui.GOOD)]
    assert home.status_line(home.local_status()) == "writes on | Slack set"


def test_dexraflow_alone_starts_the_wizard_then_the_menu(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    out, ran = [], []
    code = home.start(run=lambda a: ran.append(a) or 0, ask=answers("424242", "1", "/quit"), secret=answers(TOKEN, ""),
                      out=out.append, env_path=tmp_path / ".env", http=FakeHTTP([token_info()]), check=lambda: 0,
                      owners_step=None)
    text = "\n".join(out)
    assert code == 0 and ran == [["demo"]] and (tmp_path / ".env").exists()
    assert "Welcome to Dexraflow." in text and "HubSpot connected | writes off | Slack not set" in text and TOKEN not in text
    out.clear()                                                        # with a .env the wizard is skipped
    home.start(run=lambda a: 0, ask=answers("/quit"), secret=answers(), out=out.append, env_path=tmp_path / ".env",
               http=FakeHTTP([token_info()]))
    assert "Welcome" not in "\n".join(out) and out[0] == f"Dexraflow {__version__}"


def test_main_opens_the_home_screen_only_in_a_terminal(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(home, "start", lambda run: opened.append(run) or 0)
    monkeypatch.setattr(cli, "interactive", lambda: True)
    assert cli.main([]) == 0 and cli.main(["--plain"]) == 0 and len(opened) == 2
    monkeypatch.setattr(cli, "interactive", lambda: False)
    with pytest.raises(SystemExit) as e:                               # a script or a pipe: unchanged, the usage error
        cli.main([])
    assert e.value.code == 2 and len(opened) == 2


# ---------------------------------------------------------------- the global flags
def test_mask_and_plain_flags_on_a_real_command(capsys):
    assert cli.main(["demo", "--short", "--mask"]) == 0
    text = capsys.readouterr().out
    emails = re.findall(r"[\w.*+-]+@[\w.-]+\.\w+", text)
    assert emails and all("***" in e for e in emails) and "alex.example@" not in text and "al***le@example.com" in text
    assert not isinstance(sys.stdout, ui.MaskingStream)                # put back afterwards
    assert cli.main(["--plain", "demo", "--short"]) == 0
    text = capsys.readouterr().out
    assert "alex.example@example.com" in text and "\x1b" not in text


# ---------------------------------------------------------------- the menu follows the terminal's width
@pytest.mark.parametrize("columns", [120, 80, 60])
def test_snapshot_of_the_home_screen_at_each_width(columns):
    from tests.snapshot_util import snapshot
    rows = home.screen("HubSpot connected | writes off | Slack not set", columns=columns)
    assert all(len(r) <= columns for r in rows), [len(r) for r in rows]
    text = "\n".join(rows).replace(f"Dexraflow {__version__}", "Dexraflow " + "#" * len(__version__))   # a release changes no snapshot
    snapshot(f"home_{columns}", text)


@pytest.mark.parametrize("columns", [200, 100, 80, 79, 70, 60, 50, 40, 30, 24])
def test_no_menu_line_is_wider_than_the_terminal(columns):
    for rows in (home.screen("HubSpot connected | writes off | Slack not set", columns=columns), home.menu_items(columns)):
        assert all(len(ui.strip(r)) <= columns for r in rows), (columns, [len(ui.strip(r)) for r in rows])


def test_a_narrow_menu_tags_each_entry_and_indents_its_description():
    wide, narrow = home.menu_items(80), home.menu_items(60)
    assert wide == home.menu_items(120) and len(wide) == len(home.MENU)          # 80 and wider: the current layout, one row each
    assert narrow[0] == "  1  demo (read-only)" and narrow[1] == "       The whole flow on made-up data"
    assert "  6  ask (can change things)" in narrow and "  9  quit" in narrow
    assert all(line.startswith("       ") for line in narrow[1::2])
