"""The first-run setup: ask for the HubSpot key, the portal id and an optional Slack webhook,
write .env, ask who should get new demo requests (from HubSpot's owners list, written to
rotation_owner_ids in rules.yaml after asking), then run the setup check.

  * The key and the webhook are read with hidden input. They are never printed, echoed or
    logged, and never sent anywhere except to HubSpot and Slack by the setup check.
  * .env is created for the owner only (permissions 600 where the system supports them) and
    holds only the values the user typed: no empty lines, nothing else.
  * Writes stay off. The wizard never sets ALLOWED_WRITE_PORTALS: switching writes on is a
    separate, deliberate step the user takes in .env.
"""
from __future__ import annotations

import getpass
import os
from pathlib import Path
from typing import Any, Callable

from . import ui

Ask = Callable[[str], str]
Out = Callable[[str], None]
TRIES = 3


class Cancelled(Exception):
    pass


def _ask(question: str, ask: Ask, check: Callable[[str], str | None], out: Out, optional: bool = False) -> str:
    """Ask until `check` finds nothing wrong (it returns the problem, or None), at most TRIES times."""
    for _ in range(TRIES):
        try:
            answer = ask(question).strip()
        except (EOFError, KeyboardInterrupt) as e:
            raise Cancelled from e
        if not answer and optional:
            return ""
        problem = check(answer)
        if problem is None:
            return answer
        out(f"  {ui.paint(problem, ui.WARN)}")
    raise Cancelled


def _token(value: str) -> str | None:
    if not value:
        return "The key cannot be empty. Paste the access token from your HubSpot app."
    if any(c.isspace() for c in value):
        return "The key has a space in it. Paste it again, on its own."
    return None


def _portal(value: str) -> str | None:
    return None if value.isdigit() else "The portal id is digits only, for example 12345678."


def _slack(value: str) -> str | None:
    if value.startswith("https://") and " " not in value:
        return None
    return "That is not a full web address. Paste the whole webhook address, starting with https://, or press Enter to skip."


def write_env(path: Path, values: dict[str, str]) -> None:
    """Create .env readable by its owner only, holding exactly `values`, one per line."""
    lines = [f"{k}={v}" for k, v in values.items() if v]
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    try:
        os.chmod(path, 0o600)          # in case the umask allowed more; on Windows this only clears read-only
    except OSError:
        pass


def pick_owners(ask: Ask, out: Out, crm: Any = None) -> None:
    """The step "Who should get new demo requests?": read HubSpot's owners with the key just
    saved, let the user tick reps, and write them to rotation_owner_ids after asking."""
    from . import owners
    from .config import rules_path
    from .crm import get_crm
    from .crm.base import CRMError
    try:
        crm = crm or get_crm("hubspot")
    except CRMError:
        out(ui.paint(owners.NOT_CONNECTED, ui.WARN))
        crm = None
    if crm is None or owners.pick_and_write(crm, rules_path(), ask=ask, out=out) != 0:
        out("You can choose them later with `dexraflow owners pick`.")


def run(*, ask: Ask = input, secret: Ask = getpass.getpass, out: Out = print, env_path: Path = Path(".env"),
        check: Callable[[], int] | None = None, owners_step: Callable[[Ask, Out], None] | None = pick_owners) -> int | None:
    """The whole wizard. Returns the setup check's exit code, or None when the user stopped
    before anything was written."""
    out(ui.heading("Welcome to Dexraflow."))
    out("This connects Dexraflow to your HubSpot in about two minutes. It writes one file, .env, in this folder.")
    out("Nothing in HubSpot is changed: writes stay off until you switch them on yourself.")
    out("")
    out("You need a HubSpot access token (from a service key or private app) with read scopes:")
    out("  crm.objects.contacts.read, crm.objects.owners.read and forms. The README lists the optional ones.")
    out("Press Ctrl-C at any time to stop; nothing is written until the end.")
    out("")
    try:
        token = _ask("HubSpot access token (hidden as you type): ", secret, _token, out)
        portal = _ask("HubSpot portal id (the number after /contacts/ in your HubSpot address): ", ask, _portal, out)
        slack = _ask("Slack incoming webhook (optional, hidden; press Enter to skip): ", secret, _slack, out, optional=True)
    except Cancelled:
        out("")
        out("Stopped. Nothing was written. Run `dexraflow` again to start over, or `dexraflow demo` to try it on made-up data.")
        return None
    if env_path.exists():
        out(f"{env_path} appeared while you were typing, so it was left alone. Nothing was written.")
        return None
    values = {"HUBSPOT_ACCESS_TOKEN": token, "HUBSPOT_PORTAL_ID": portal, "SLACK_WEBHOOK_URL": slack}
    write_env(env_path, values)
    for key, value in values.items():
        if value:
            os.environ[key] = value
    out("")
    out(ui.verdict(f"Saved {env_path.resolve()}." + (" Only your user can read it." if os.name != "nt" else ""), ui.GOOD))
    out(f"It holds {', '.join(k for k, v in values.items() if v)}. Writes stay off: ALLOWED_WRITE_PORTALS is not set.")
    out("")
    if owners_step is not None:
        try:
            owners_step(ask, out)
        except (EOFError, KeyboardInterrupt):
            out("Stopped choosing reps. rules.yaml was left as it is; `dexraflow owners pick` asks again.")
        out("")
    out("Checking the setup now. This is read-only.")
    out("")
    if check is None:
        from . import doctor
        check = doctor.run
    return check()
