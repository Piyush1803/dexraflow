"""The `dexraflow` command.

  dexraflow demo                 the whole flow on built-in made-up data (no accounts, no keys)
  dexraflow run [--dry-run]      follow demo requests and act on the stuck ones
  dexraflow apply <id>           do a suggested (or blocked) action
  dexraflow undo <id>            put back the previous owner
  dexraflow scorecard            what happened over the last days
  dexraflow audit [--days 90]    look back: what was lost before Dexraflow (read-only)
  dexraflow suggest              rule changes proposed from your history (no AI)
  dexraflow ask "<request>"      change the rules in plain words
  dexraflow connector list       connectors and their status
  dexraflow connector new <name> --type crm|source|notifier
  dexraflow connector check <name>

Every action is "off" until rules.yaml turns it on, so `run` only reports at first.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

from . import __version__
from . import ask as asklib
from . import rules_schema as schema
from . import rulesfile
from .config import ConfigError, db_path, load_rules, rules_path
from .crm import CRMError, get_crm
from .engine import ActionError, Context, Engine
from .notify import get_notifier
from .providers import MissingKey, Provider, ProviderError, get_provider
from .scorecard import render, weekly
from .sources import get_sources
from .storage import Storage, open_storage
from .suggest import find_proposals, format_proposal
from .util import load_dotenv, utcnow

Out = Callable[[str], None]


def build_engine() -> Engine:
    rules = load_rules()
    ctx = Context(get_crm(os.environ.get("DEXRAFLOW_CRM") or "hubspot"), open_storage(), get_notifier(), rules)
    return Engine(ctx, get_sources(rules.get("sources") or []))


# ---------------------------------------------------------------- run / apply / undo
def cmd_run(engine: Engine, dry_run: bool, out: Out = print) -> int:
    report = engine.run(dry_run=dry_run)
    out(f"Followed {len(report['leads'])} demo request(s) from the last {engine.ctx.rules['lookback_days']} days.")
    for s in report["skipped"]:
        out(f"  skipped the check {s['check']} ({s['action'].replace('_', ' ')}): {s['reason']}")
    for row in report["acted"]:
        out(f"  action {row['id']} [{row['status']}] {row['email']}: {engine.describe(row)}")
    for w in report["would"]:
        why = "dry run" if dry_run and w["mode"] != "off" else "this rule is off"
        out(f"  would {w['action'].replace('_', ' ')} for {w['email']}: {w['reason']} ({why})")
    if report.get("backfilled"):
        out(f"  left alone: {report['backfilled']} older request(s) recorded by the look-back audit. "
            "They are in the audit report, and Dexraflow does not act on them.")
    if not report["acted"] and not report["would"]:
        out("  Nothing is stuck.")
    if any(w["mode"] == "off" for w in report["would"]):
        out("Nothing was changed. Turn a rule on in rules.yaml (or with `dexraflow ask`) to let Dexraflow act.")
    elif dry_run:
        out("Dry run: nothing was changed, logged or posted.")
    return 0


def cmd_action(engine: Engine, verb: str, action_id: str, out: Out = print) -> int:
    try:
        row = engine.apply(action_id) if verb == "apply" else engine.undo(action_id)
    except ActionError as e:
        out(f"Not done: {e}")
        return 1
    out(f"Action {row['id']} is now '{row['status']}': {engine.describe(row)}")
    return 0 if row["status"] in ("applied", "undone", "skipped") else 1


# ---------------------------------------------------------------- audit
def audit_files() -> tuple[Path, Path]:
    """(marker written once an audit has run or been offered, state file of a running audit)."""
    base = str(db_path())
    return Path(base + ".audit"), Path(base + ".audit-state.json")


def cmd_audit(crm: Any, sources: list, storage: Storage, rules: dict, *, days: int = 90, html: str | None = None,
              csv: str | None = None, summary: bool = False, fresh: bool = False, exclude_domain: list[str] | None = None,
              deal_rate: str | None = None, deal_value: float | None = None, save: bool = True,
              state_path: Path | None = None, out: Out = print) -> int:
    from . import audit, audit_report
    try:
        rate = audit.parse_rate(deal_rate)
        audit.value_estimate({"totals": {"trace": {"lost": 0}}}, rate, deal_value)      # refuse a half-given estimate before reading
        out("Look-back audit, read-only: nothing is created, changed or sent, and nothing leaves this machine.")
        result = audit.run_audit(crm, sources, storage, rules, days=days, state_path=state_path, fresh=fresh,
                                 extra_domains=exclude_domain, save=save, progress=out)
        estimate = audit.value_estimate(result, rate, deal_value)
    except audit.AuditError as e:
        out(f"dexraflow: {e}")
        return 1
    out("")
    out(audit_report.render(result, estimate, names=not summary))
    if html:
        audit_report.write_html(result, html, estimate)
        out(f"\nWrote {html}. It contains contact data: keep it on your machine.")
    if csv:
        n = audit_report.write_csv(result, csv)
        out(f"{'' if html else chr(10)}Wrote {csv} with {n} request(s) to follow up. It contains contact data: keep it on your machine.")
    return 0


def offer_audit(engine: Engine, ask: Callable[[str], str] = input, interactive: bool | None = None, out: Out = print) -> None:
    """Once, on the first run of a new install: offer the look-back audit."""
    marker, state = audit_files()
    if marker.exists():
        return
    marker.write_text(utcnow().isoformat() + "\n", encoding="utf-8")
    if interactive is None:
        interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if not interactive:
        out("Tip: `dexraflow audit` looks back over the last 90 days and shows what was lost. It is read-only.")
        return
    try:
        answer = ask("Look back over the last 90 days? Read-only. [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() in ("y", "yes"):
        cmd_audit(engine.ctx.crm, engine.sources, engine.ctx.storage, engine.ctx.rules, state_path=state, out=out)
        out("")
    else:
        out("Skipped. You can run it any time with: dexraflow audit")


# ---------------------------------------------------------------- suggest
def cmd_suggest(argv: list[str], storage: Storage, owners: dict[str, str], path: Path, out: Out = print) -> int:
    command, arg = (argv[0] if argv else "list"), (argv[1] if len(argv) > 1 else None)
    if command not in ("list", "apply", "undo", "history"):
        out("Use: dexraflow suggest [list | apply <id> | undo [n] | history]")
        return 1
    if command == "history":
        entries = rulesfile.history(path)
        for e in entries:
            out(f"{e['id']:>3}  {e['at'][:16].replace('T', ' ')}  {e['by']:8}  {e['summary']}")
        if not entries:
            out("No rule change has been applied yet.")
        return 0
    if command == "undo":
        try:
            e = rulesfile.undo(path, int(arg) if arg else None)
        except (rulesfile.RulesFileError, ValueError) as err:
            out(f"Not undone: {err}")
            return 1
        out(f"Undone. {e['summary']}")
        return 0
    rules = load_rules(path)
    since = (utcnow() - timedelta(days=28)).isoformat()
    found = find_proposals(storage.list_leads(since=since, limit=5000), storage.list_actions(limit=5000, since=since),
                           rules, owners, rules.get("timezone") or "UTC")
    if command == "list":
        for p in found:
            out(format_proposal(p, owners) + "\n")
        out("Apply one with: dexraflow suggest apply <id>" if found else
            "No proposals. Either the history is too short (a pattern needs at least 5 leads) or nothing stands out.")
        return 0
    p = next((x for x in found if x["id"] == arg), None)
    if not p:
        out(f"No proposal with id {arg!r}. Run `dexraflow suggest` to see the current ones.")
        return 1
    known = set(owners) | set(rules.get("rotation_owner_ids") or []) | {rules[k] for k in schema.OWNERS if rules.get(k)}
    problems = schema.validate(p["changes"], rules, known) or schema.risks(rules, schema.apply_changes(rules, p["changes"]), len(known))
    if problems:
        out("Not applied:\n  " + "\n  ".join(problems))
        return 1
    old = path.read_text()
    out(format_proposal(p, owners) + "\n\n" + rulesfile.diff(old, rulesfile.render(old, p["changes"])) + "\n")
    entry = rulesfile.apply(path, p["changes"], by="suggest", summary=p["title"], evidence=p["evidence"])
    out(f"Applied as change {entry['id']}. Undo with: dexraflow suggest undo {entry['id']}")
    return 0


# ---------------------------------------------------------------- ask
def cmd_ask(words: list[str], *, provider_factory: Callable[[], Provider], owners: dict[str, str], path: Path,
            scorecard: dict | None = None, confirm: Callable[[str], str] = input, out: Out = print) -> int:
    if not words:
        out('Use: dexraflow ask "<request in plain words>"   or   dexraflow ask undo')
        return 1
    if words == ["undo"]:
        try:
            e = rulesfile.undo(path, by="ask")
        except rulesfile.RulesFileError as err:
            out(f"Not undone: {err}")
            return 1
        out(f"Undone. {e['summary']}")
        return 0
    request = " ".join(words)
    try:
        result = asklib.interpret(request, provider_factory(), path, owners, scorecard)
    except MissingKey as e:
        out(str(e))
        return 2
    except (ProviderError, asklib.AskError) as e:
        out(f"Nothing was changed. {e}")
        return 1
    if result.status != "change":
        out(result.message)
        for p in result.problems:
            out(f"  - {p}")
        return 1
    if result.message:
        out(result.message + "\n")
    out("This is the change:\n" + asklib.before_after(result.changes, owners) + "\n\n" + result.diff + "\n")
    try:
        answer = confirm("Apply this change to rules.yaml? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        out("Not applied. rules.yaml is unchanged.")
        return 1
    entry = rulesfile.apply(path, result.changes, by="ask", summary=request[:160])
    out(f"Applied as change {entry['id']}. Undo with: dexraflow ask undo")
    return 0


# ---------------------------------------------------------------- entry point
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dexraflow", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"dexraflow {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="run the whole flow on built-in made-up data")
    r = sub.add_parser("run", help="follow demo requests and act on the stuck ones")
    r.add_argument("--dry-run", action="store_true", help="report only: change, log and post nothing")
    for verb, text in (("apply", "do a suggested or blocked action"), ("undo", "put back the previous owner")):
        sub.add_parser(verb, help=text).add_argument("action_id")
    s = sub.add_parser("scorecard", help="what happened over the last days")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--json", action="store_true")
    au = sub.add_parser("audit", help="look back: what was lost before Dexraflow was installed (read-only)")
    au.add_argument("--days", type=int, default=90, help="how far back to look, 7 to 365 (default 90)")
    au.add_argument("--html", metavar="FILE", help="write a one-page report (contains contact data)")
    au.add_argument("--csv", metavar="FILE", help="write the requests worth following up now (contains contact data)")
    au.add_argument("--summary", action="store_true", help="totals only: no names, emails or record ids")
    au.add_argument("--exclude-domain", action="append", default=[], metavar="DOMAIN", help="your own domain; may be given more than once")
    au.add_argument("--deal-rate", metavar="RATE", help="your lead-to-deal rate, e.g. 0.2 or 20%% (for an estimate)")
    au.add_argument("--deal-value", type=float, metavar="AMOUNT", help="your average deal value (for an estimate)")
    au.add_argument("--fresh", action="store_true", help="start again instead of continuing an interrupted audit")
    au.add_argument("--no-save", action="store_true", help="do not store the audited requests as history")
    sub.add_parser("suggest", help="rule changes proposed from your history").add_argument("args", nargs="*")
    sub.add_parser("ask", help="change the rules in plain words").add_argument("words", nargs="*")
    k = sub.add_parser("connector", help="list connectors, scaffold a new one, or check one against its contract")
    k.add_argument("action", choices=["list", "new", "check"])
    k.add_argument("name", nargs="?")
    k.add_argument("--type", dest="kind", choices=["crm", "source", "notifier"])
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_dotenv()
    try:
        if a.command == "demo":
            from .demo import run_demo
            return run_demo()
        if a.command == "connector":
            from . import connector_kit as kit
            try:
                if a.action == "list":
                    return kit.cmd_list()
                if not a.name:
                    print(f"Use: dexraflow connector {a.action} <name>" + (" --type crm|source|notifier" if a.action == "new" else ""))
                    return 1
                if a.action == "new":
                    if not a.kind:
                        print("Say what kind of connector it is: --type crm, --type source or --type notifier")
                        return 1
                    return kit.cmd_new(a.name, a.kind)
                return kit.cmd_check(a.name)
            except kit.KitError as e:
                print(f"dexraflow: {e}")
                return 1
        path = rules_path()
        if a.command == "scorecard":
            data = weekly(open_storage(), load_rules(path), days=a.days)
            print(json.dumps(data, indent=2, default=str) if a.json else render(data))
            return 0
        if a.command == "suggest" and a.args[:1] in (["undo"], ["history"]):
            return cmd_suggest(a.args, open_storage(), {}, path)
        if a.command == "ask" and a.words == ["undo"]:
            return cmd_ask(a.words, provider_factory=get_provider, owners={}, path=path)
        if a.command in ("suggest", "ask") and not path.exists():
            print(f"{path} was not found. Copy rules.yaml from the repository first.")
            return 1
        if a.command == "audit":
            rules = load_rules(path)        # no notifier is built: the audit never sends anything
            marker, state = audit_files()
            code = cmd_audit(get_crm(os.environ.get("DEXRAFLOW_CRM") or "hubspot"), get_sources(rules.get("sources") or []),
                             open_storage(), rules, days=a.days, html=a.html, csv=a.csv, summary=a.summary, fresh=a.fresh,
                             exclude_domain=a.exclude_domain, deal_rate=a.deal_rate, deal_value=a.deal_value,
                             save=not a.no_save, state_path=state)
            if code == 0:
                marker.write_text(utcnow().isoformat() + "\n", encoding="utf-8")
            return code
        engine = build_engine()
        if a.command == "run":
            offer_audit(engine)
            return cmd_run(engine, a.dry_run)
        if a.command in ("apply", "undo"):
            return cmd_action(engine, a.command, a.action_id)
        owners = engine.ctx.owners()
        if a.command == "suggest":
            return cmd_suggest(a.args, engine.ctx.storage, owners, path)
        return cmd_ask(a.words, provider_factory=get_provider, owners=owners, path=path,
                       scorecard=weekly(engine.ctx.storage, engine.ctx.rules))
    except (ConfigError, CRMError, ValueError) as e:
        print(f"dexraflow: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
