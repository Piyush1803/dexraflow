"""The home screen: what `dexraflow` with no arguments opens.

With no .env in the folder it starts the setup wizard first. Then it shows the name and
version, one status line, and a numbered menu. Pick an entry by its number or its name;
`?`, `help` or `/help` explains, `/quit` leaves. After a command finishes, the menu comes back.

Every entry runs an ordinary command, the same as typing it in the shell, with the same
flags and the same exit codes. A real run (one that may change the CRM) is not in the
menu: the menu's run is always a dry run.
"""
from __future__ import annotations

import getpass
import os
import shlex
from pathlib import Path
from typing import Any, Callable

from . import __version__, banner, ui

Ask = Callable[[str], str]
Out = Callable[[str], None]
Runner = Callable[[list[str]], int]

READ_ONLY, CHANGES = "read-only", "can change things"
MENU: list[tuple[str, str, str, list[str]]] = [        # (name, description, label, the command it runs)
    ("demo", "The whole flow on made-up data", READ_ONLY, ["demo"]),
    ("audit", "Look back 90 days at what was lost", READ_ONLY, ["audit"]),
    ("run", "Dry run: what Dexraflow would do now", READ_ONLY, ["run", "--dry-run"]),
    ("scorecard", "How requests did in the last 7 days", READ_ONLY, ["scorecard"]),
    ("suggest", "Rule changes found in your history (no AI)", READ_ONLY, ["suggest"]),
    ("ask", "Change the rules in plain words (AI)", CHANGES, ["ask"]),
    ("doctor", "Check the setup", READ_ONLY, ["doctor"]),
    ("clear", "Clear the screen and redraw this menu", READ_ONLY, ["clear"]),
    ("quit", "Leave", "", []),
]
QUIT = {"quit", "/quit", "q", "exit", "/exit"}
HELP = {"?", "help", "/help"}                          # all three do the same


# ---------------------------------------------------------------- status
def hubspot_status(http: Any = None) -> tuple[str, str]:
    """(words, tone) for the HubSpot part of the status line. One read-only call to HubSpot."""
    crm = os.environ.get("DEXRAFLOW_CRM") or "hubspot"
    if crm != "hubspot":
        return f"CRM: {crm}", ui.INFO
    if not os.environ.get("HUBSPOT_ACCESS_TOKEN") or not os.environ.get("HUBSPOT_PORTAL_ID"):
        return "HubSpot not set up", ui.BAD
    from . import doctor
    import requests
    facts = doctor.Facts(crm="hubspot", portal=(os.environ.get("HUBSPOT_PORTAL_ID") or "").strip())
    doctor.check_hubspot_key(facts, http or requests.Session())
    if facts.key_ok:
        return "HubSpot connected", ui.GOOD
    if facts.key_ok is False:
        return "HubSpot key not accepted", ui.BAD
    return "HubSpot not reachable", ui.WARN


def local_status() -> list[tuple[str, str]]:
    """The writes and Slack parts of the status line. No network call."""
    from .config import ConfigError, allowed_write_accounts, load_rules
    portal = (os.environ.get("HUBSPOT_PORTAL_ID") or "").strip()
    try:
        on = [a for a, m in load_rules()["actions"].items() if m != "off"]
        writes = ("writes on", ui.WARN) if on and portal and portal in allowed_write_accounts() else ("writes off", ui.GOOD)
    except ConfigError:
        writes = ("rules file has a problem", ui.BAD)
    slack = ("Slack set", ui.GOOD) if os.environ.get("SLACK_WEBHOOK_URL") else ("Slack not set", ui.WARN)
    return [writes, slack]


def status_line(parts: list[tuple[str, str]]) -> str:
    """The parts joined; in colour each has its icon beside the word, so colour is never alone."""
    if not ui.colour_on():
        return " | ".join(text for text, _ in parts)
    return " · ".join(ui.paint(f"{ui.icon(tone)} {text}", tone) for text, tone in parts)


# ---------------------------------------------------------------- screens
WIDE_MENU = 80          # from this width on, one row per entry with three columns


def menu_items(columns: int | None = None) -> list[str]:
    """The numbered menu. From 80 columns: number, name, description and label on one row.
    Narrower: the label becomes a short tag after the name, and the description goes on its
    own indented line, cut to fit, so no line is as wide as the terminal."""
    columns = columns or banner.width()
    lines = []
    for n, (name, text, label, _) in enumerate(MENU, 1):
        tag = ui.paint(label, ui.WARN if label == CHANGES else None) if label else ""
        if columns >= WIDE_MENU:
            lines.append(f"  {n}  {name:<10}  {text:<42}  {tag}".rstrip())      # at most 78 columns
            continue
        head = f"  {n}  {name}" + (f" ({tag})" if label else "")
        if len(ui.strip(head)) > columns - 1:
            head = f"  {n}  {banner.cut(name, columns - 6)}"
        lines.append(head)
        lines.append("       " + banner.cut(text, columns - 8))
    return lines


def screen(status: str, columns: int | None = None) -> list[str]:
    columns = columns or banner.width()
    title = ui.paint("Dexraflow", ui.INFO, bold=True) + " " + ui.dim(__version__) if ui.colour_on() else f"Dexraflow {__version__}"
    return ([title, *banner.fit_status(status, columns - 1), ""] + menu_items(columns)
            + ["", banner.cut(banner.HINT, columns - 1)])


def home_screen(status: str, columns: int | None = None) -> list[str]:
    """The home screen: the welcome banner drawn at the terminal's width now, then the menu.
    Without the banner (not a terminal, NO_COLOR, --plain or --no-banner): the plain screen."""
    columns = columns or banner.width()
    if banner.wanted():
        return banner.lines(status, columns) + [""] + menu_items(columns)
    return screen(status, columns)


CLEAR = "\x1b[2J\x1b[3J\x1b[H"           # clear the screen and the scrollback, cursor to the top


def help_lines() -> list[str]:
    return ["Each entry runs an ordinary command. Read-only ones change nothing in",
            "your tools.",
            "  demo       the whole flow on made-up data; no account is used",
            "  audit      a look back over 90 days; keeps a local history file",
            "             (type `audit --days 30` for 30 days)",
            "  run        always a dry run here; a real run is `dexraflow run`,",
            "             typed in your shell or run by a schedule",
            "  scorecard  the last 7 days (type `scorecard --days 28` for more)",
            "  suggest    rule changes from your history; `suggest apply <id>`",
            "             applies one",
            "  ask        shows the change and asks before writing rules.yaml",
            "  doctor     the setup check; read-only",
            "",
            "Every command also works in the shell, for example:",
            "  dexraflow audit --days 30 --csv followup.csv",
            "Add --plain for plain text, and --mask to hide the middle of email",
            "addresses (for screenshots). Nothing is written to HubSpot unless a",
            "rule is on and the account is in ALLOWED_WRITE_PORTALS."]


def choose(text: str) -> list[str] | None:
    """The command for what the user typed, or None when it is not a choice. [] means quit."""
    text = text.strip()
    if text.lower() in QUIT:
        return []
    if text.isdigit() and 1 <= int(text) <= len(MENU):
        return list(MENU[int(text) - 1][3])
    try:
        words = shlex.split(text)
    except ValueError:
        return None
    if not words:
        return None
    entry = next((m for m in MENU if m[0] == words[0].lower()), None)
    if entry is None or not entry[3]:
        return None if entry is None else []
    args = [words[0].lower(), *words[1:]]
    if args[0] == "run" and "--dry-run" not in args:
        args.append("--dry-run")                     # the menu never starts a real run
    return args


def menu(*, run: Runner, ask: Ask = input, out: Out = print, status: Callable[[], str]) -> int:
    for line in home_screen(status()):
        out(line)
    while True:
        try:
            typed = ask("> ")
        except (EOFError, KeyboardInterrupt):
            out("")
            return 0
        if typed.strip().lower() in HELP:
            for line in help_lines():
                out(line)
            continue
        args = choose(typed)
        if args is None:
            if typed.strip():
                out(f"'{typed.strip()}' is not a choice. Type a number from 1 to {len(MENU)}, a command name, or ? for help.")
            continue
        if not args:
            out("Bye.")
            return 0
        if args == ["clear"]:
            if ui.on_terminal():
                out(CLEAR)
            for line in home_screen(status()):
                out(line)
            continue
        if args == ["ask"]:
            try:
                request = ask("What should change? Say it in plain words (Enter to go back): ").strip()
            except (EOFError, KeyboardInterrupt):
                request = ""
            if not request:
                continue
            args = ["ask", request]
        out("")
        out(ui.dim("$ dexraflow " + " ".join(shlex.quote(a) for a in args)))
        try:
            run(args)
        except KeyboardInterrupt:
            out("Stopped.")
        out("")
        for line in home_screen(status()):              # redrawn at the width the terminal has now
            out(line)


def start(*, run: Runner, ask: Ask = input, secret: Ask = getpass.getpass, out: Out = print,
          env_path: Path = Path(".env"), http: Any = None, check: Callable[[], int] | None = None) -> int:
    """`dexraflow` with no arguments: the wizard when there is no .env, then the menu."""
    if not env_path.exists():
        from . import setup_wizard
        banner.show(out)                             # before the wizard; the home screen draws it again after
        if setup_wizard.run(ask=ask, secret=secret, out=out, env_path=env_path, check=check) is None:
            return 1
        out("")
    hubspot = hubspot_status(http)                   # once: it is a call to HubSpot
    return menu(run=run, ask=ask, out=out, status=lambda: status_line([hubspot, *local_status()]))
