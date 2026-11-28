"""The reps who get new demo requests: list the CRM's owners, pick them, and write the choice
to rotation_owner_ids in rules.yaml.

Read-only towards the CRM: it only reads the owners list. An owner's email address is never
read into this module's records, printed or stored; only the id, the display name and whether
the owner is active. Writing rules.yaml changes only the rotation_owner_ids lines (every other
line and comment stays), shows the difference first, asks before writing, and is recorded so
`dexraflow suggest undo` can put it back.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import ui

Ask = Callable[[str], str]
Out = Callable[[str], None]

QUESTION = "Who should get new demo requests?"
NO_ONE = ("No reps were chosen, so assign_owner stays off: Dexraflow assigns no owners until "
          "rotation_owner_ids lists someone.")
SCOPE = "crm.objects.owners.read"
NOT_CONNECTED = ("HubSpot is not connected. Add HUBSPOT_ACCESS_TOKEN and HUBSPOT_PORTAL_ID to .env, or run "
                 "`dexraflow` to start the setup.")


@dataclass(frozen=True)
class Owner:
    id: str
    name: str
    active: bool = True


class OwnersError(RuntimeError):
    """The owners could not be read, with what to do in plain words."""


# ---------------------------------------------------------------- reading
def parse_hubspot(rows: list[dict], active: bool) -> list[Owner]:
    """Owners from HubSpot's /crm/v3/owners results. Only the id and the name are kept."""
    out = []
    for o in rows:
        oid = str(o.get("id") or "").strip()
        if not oid:
            continue
        name = " ".join(x.strip() for x in (o.get("firstName") or "", o.get("lastName") or "") if x and x.strip())
        out.append(Owner(oid, name or f"owner {oid}", active and not o.get("archived", False)))
    return out


def read(crm: Any) -> list[Owner]:
    """Every owner the CRM knows, active ones first, by name. Raises OwnersError with the fix."""
    from .crm.base import CRMError
    try:
        owners = crm.owner_list()
    except CRMError as e:
        status = getattr(e, "status", None)
        text = str(e)
        if status == 403 or "scope" in text.lower():
            raise OwnersError(f"The HubSpot key cannot read owners. Add the scope {SCOPE} to the key, then try again.") from e
        if status == 401:
            raise OwnersError("HubSpot did not accept the key. Check HUBSPOT_ACCESS_TOKEN in .env, or run `dexraflow` "
                              "in a folder without .env to set it up again.") from e
        if "HUBSPOT_ACCESS_TOKEN" in text:
            raise OwnersError(NOT_CONNECTED) from e
        raise OwnersError(f"The owners could not be read: {text}") from e
    return sorted(owners, key=lambda o: (not o.active, o.name.lower(), o.id))


def table(owners: list[Owner], rotation: list[str], slack: dict[str, str] | None = None) -> list[str]:
    """Name, id, whether active, whether in the rotation, and, once slack_user_ids maps anyone,
    each owner's Slack user id. Plain text works without colour."""
    if not owners:
        return ["  HubSpot has no owners yet. Add users in HubSpot, then run this again."]
    slack = slack or {}
    wide = max(12, *(len(o.name) for o in owners))
    idw = max(4, *(len(o.id) for o in owners))
    lines = [f"  {'Name':<{wide}}  {'ID':<{idw}}  {'Status':<12}  {'In the rotation':<15}" + ("  Slack" if slack else "")]
    for o in owners:
        status = ui.paint(f"{'active':<12}", ui.GOOD) if o.active else ui.paint(f"{'deactivated':<12}", ui.WARN)
        row = f"  {o.name:<{wide}}  {o.id:<{idw}}  {status}  {'yes' if o.id in rotation else 'no':<15}"
        lines.append((row + (f"  {slack.get(o.id, '-')}" if slack else "")).rstrip())
    return lines


# ---------------------------------------------------------------- picking
def pick_numbered(owners: list[Owner], current: list[str], ask: Ask, out: Out) -> list[str] | None:
    """The picker without a full terminal: numbers, typed as a list. None when stopped."""
    out(QUESTION)
    for n, o in enumerate(owners, 1):
        out(f"  {n:>2}  [{'x' if o.id in current else ' '}] {o.name} ({o.id})")
    while True:
        try:
            typed = ask("Type the numbers of the reps, separated by commas (Enter keeps the ticked ones, "
                        "0 for nobody): ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if not typed:
            return [o.id for o in owners if o.id in current]
        if typed == "0":
            return []
        try:
            picked = [owners[int(x) - 1].id for x in typed.replace(" ", ",").split(",") if x.strip()]
            if all(1 <= int(x) <= len(owners) for x in typed.replace(" ", ",").split(",") if x.strip()):
                return list(dict.fromkeys(picked))
        except (ValueError, IndexError):
            pass
        out(f"  Type numbers from 1 to {len(owners)}, such as 1,3.")


def pick_checkbox(owners: list[Owner], current: list[str]) -> list[str] | None:
    """A checkbox list in the terminal: up and down move, space ticks, Enter confirms, Esc stops."""
    from prompt_toolkit.application import Application
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import HSplit, Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.styles import Style
    from .palette import style_rules

    ticked = {o.id for o in owners if o.id in current}
    at = [0]
    keys = KeyBindings()

    @keys.add("up")
    def _up(event: Any) -> None:
        at[0] = (at[0] - 1) % len(owners)

    @keys.add("down")
    def _down(event: Any) -> None:
        at[0] = (at[0] + 1) % len(owners)

    @keys.add(" ")
    def _tick(event: Any) -> None:
        ticked.symmetric_difference_update({owners[at[0]].id})

    @keys.add("enter")
    def _done(event: Any) -> None:
        event.app.exit(result=[o.id for o in owners if o.id in ticked])

    @keys.add("escape", eager=True)
    @keys.add("c-c")
    def _stop(event: Any) -> None:
        event.app.exit(result=None)

    def rows() -> list[tuple[str, str]]:
        out = [("class:question", QUESTION + "\n"), ("", "Up and down move, space ticks, Enter confirms, Esc stops.\n")]
        for i, o in enumerate(owners):
            style = "class:completion-menu.completion.current" if i == at[0] else ""
            out.append((style, f" [{'x' if o.id in ticked else ' '}] {o.name} ({o.id}) \n"))
        return out

    app: Application = Application(layout=Layout(HSplit([Window(FormattedTextControl(rows, focusable=True))])),
                                   key_bindings=keys, style=Style.from_dict(style_rules()), full_screen=False,
                                   erase_when_done=True)
    return app.run()


def can_use_checkbox(ask: Ask) -> bool:
    import importlib.util
    try:
        streams = sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, ValueError):
        streams = False
    return ask is input and streams and ui.colour_on() and importlib.util.find_spec("prompt_toolkit") is not None


def choose(owners: list[Owner], current: list[str], *, ask: Ask = input, out: Out = print) -> list[str] | None:
    """Ask who gets new demo requests, among the active owners. None when stopped."""
    active = [o for o in owners if o.active]
    if not active:
        out("HubSpot lists no active owners, so there is nobody to choose. Add users in HubSpot first.")
        return None
    if can_use_checkbox(ask):
        return pick_checkbox(active, current)
    return pick_numbered(active, current, ask, out)


# ---------------------------------------------------------------- writing rules.yaml
def write_rotation(path: Path, ids: list[str], *, ask: Ask = input, out: Out = print,
                   names: dict[str, str] | None = None) -> bool:
    """Write `ids` to rotation_owner_ids after showing the change and asking. True when written.
    An empty choice writes nothing and says why."""
    import yaml
    from . import rulesfile
    from .config import init_rules
    from .util import read_text
    names = names or {}
    if not ids:
        current = (yaml.safe_load(read_text(path)) or {}) if path.exists() else {}
        mode = rulesfile.normalise(current).get("actions", {}).get("assign_owner", "off") if isinstance(current, dict) else "off"
        out(NO_ONE if mode in ("off", None) else "No reps were chosen, so rules.yaml was left as it is.")
        return False
    who = ", ".join(f"{names.get(i, 'owner ' + i)} ({i})" for i in ids)
    created = False
    if not path.exists():
        if not _yes(ask(f"There is no {path.name} here. Create it with the default rules and these reps: {who}? [y/N] ")):
            out("Nothing was written.")
            return False
        init_rules(path.parent)
        created = True
    old = read_text(path)
    current = rulesfile.normalise(yaml.safe_load(old) or {})
    if [str(x) for x in current.get("rotation_owner_ids") or []] == ids:
        out(f"{path.name} already lists these reps: {who}. Nothing was changed.")
        return True
    change = [{"path": "rotation_owner_ids", "to": ids}]
    new = rulesfile.render(old, rulesfile.with_from(current, change))
    if not created:
        out(rulesfile.diff(old, new, path.name))
        if not _yes(ask(f"Write this change to {path.name}? [y/N] ")):
            out("Nothing was written.")
            return False
    entry = rulesfile.apply(path, change, by="owners", summary=f"new demo requests go to {who}")
    out(ui.verdict(f"Saved: new demo requests go to {who}, taking turns. (change {entry['id']}; "
                   "`dexraflow suggest undo` puts it back)", ui.GOOD))
    mode = rulesfile.normalise(yaml.safe_load(read_text(path)) or {}).get("actions", {}).get("assign_owner", "off")
    if mode == "off":
        out("assign_owner is off, so nobody is assigned yet. Set it to suggest in rules.yaml to approve each "
            "assignment first.")
    return True


def offer_slack_ids(path: Path, ids: list[str], *, ask: Ask = input, out: Out = print,
                    names: dict[str, str] | None = None) -> bool:
    """After the reps are chosen: offer to add their Slack user ids, one rep at a time, each
    skippable, so Slack messages about them tag them. Shows the change and asks before
    writing; only the slack_user_ids lines change. True when written."""
    import yaml
    from . import rulesfile
    from .rules_check import SLACK_USER_ID
    from .util import read_text
    names = names or {}
    if not ids or not path.exists():
        return False
    data = rulesfile.normalise(yaml.safe_load(read_text(path)) or {})
    current = {str(k): str(v) for k, v in (data.get("slack_user_ids") or {}).items()}
    if not _yes(ask("Add Slack user ids so Slack messages tag these reps? Each one can be skipped. [y/N] ")):
        out("Skipped. Messages about a rep use their name without tagging; `dexraflow owners pick` asks again.")
        return False
    out("A Slack user id is in the person's Slack profile: More, Copy member ID. It looks like U0123ABCD.")
    new = dict(current)
    for oid in ids:
        now = f" (now {current[oid]})" if oid in current else ""
        while True:
            typed = ask(f"Slack user id for {names.get(oid, 'owner ' + oid)} ({oid}){now} (Enter to skip): ").strip().upper()
            if not typed:
                break
            if SLACK_USER_ID.fullmatch(typed):
                new[oid] = typed
                break
            out("  That is not a Slack user id: it starts with U or W followed by capital letters and digits, "
                "such as U0123ABCD. Press Enter to skip this rep.")
    if new == current:
        out("No Slack user ids were added. Nothing was changed.")
        return False
    old = read_text(path)
    change = [{"path": "slack_user_ids", "to": new}]
    out(rulesfile.diff(old, rulesfile.render(old, rulesfile.with_from(data, change)), path.name))
    if not _yes(ask(f"Write this change to {path.name}? [y/N] ")):
        out("Nothing was written.")
        return False
    entry = rulesfile.apply(path, change, by="owners", summary="Slack user ids for messages about reps")
    out(ui.verdict(f"Saved: Slack messages tag {ui.plural(len(new), 'rep')} by their Slack user id. (change {entry['id']}; "
                   "`dexraflow suggest undo` puts it back)", ui.GOOD))
    return True


def _yes(answer: str) -> bool:
    return answer.strip().lower() in ("y", "yes")


# ---------------------------------------------------------------- the steps, for the wizard and `owners pick`
def pick_and_write(crm: Any, path: Path, *, ask: Ask = input, out: Out = print) -> int:
    """Read the owners, ask who gets new demo requests, and write the choice. 0 done, 1 not."""
    import yaml
    from .util import read_text
    try:
        owners = read(crm)
    except OwnersError as e:
        out(ui.paint(str(e), ui.WARN))
        return 1
    current = []
    if path.exists():
        data = yaml.safe_load(read_text(path)) or {}
        current = [str(x) for x in (data.get("rotation_owner_ids") or [])] if isinstance(data, dict) else []
    picked = choose(owners, current, ask=ask, out=out)
    if picked is None:
        out("Stopped. Nothing was written.")
        return 1
    names = {o.id: o.name for o in owners}
    if write_rotation(path, picked, ask=ask, out=out, names=names):
        offer_slack_ids(path, picked, ask=ask, out=out, names=names)
    return 0
