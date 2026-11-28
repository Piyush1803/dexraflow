"""Outputs of the look-back audit: terminal text, totals only, one HTML page, a follow-up CSV.

Every output carries the coverage statement: the period, the forms, and what the audit
cannot see. Every figure is a count taken from the audit result; nothing is estimated
unless the user gives their own lead-to-deal rate and deal value.
"""
from __future__ import annotations

import csv
import html
from pathlib import Path

from . import ui
from .audit import CLASS_WORDS, LEAKS, TRACE_WORDS


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


def _of_kind(result: dict, kind: str) -> list[str]:
    kinds = result.get("kinds") or {}
    return [f for f in result["forms"] if kinds.get(f, "form") == kind]


def coverage(result: dict) -> list[str]:
    """What the audit covered and what it cannot see. Shown in every output."""
    forms, sources = _of_kind(result, "form"), _of_kind(result, "source")
    repeats = result["totals"]["repeats"]
    lines = [f"Period: {result['since']:%d %b %Y} to {result['until']:%d %b %Y} ({result['days']} days).",
             "Forms included: " + (", ".join(forms) if forms else "none"),
             *(f"  {note}" for note in result.get("form_notes") or [])]
    if sources:
        lines.append("Sources included: " + ", ".join(sources))
    lines += [f"Each person is counted once, from their first request in the period. "
              f"{ui.plural(repeats, 'repeat submission')} {'was' if repeats == 1 else 'were'} collapsed.",
              f"Excluded as internal or test addresses: {result['excluded']}"
              + (f" (domains: {', '.join(result['settings']['internal_domains'])})." if result["settings"]["internal_domains"]
                 else ". No internal domains are set; add yours under `audit.internal_domains` in rules.yaml."),
              "What the audit cannot see:"]
    lines += [f"  - {note}" for note in result.get("tool_notes") or []]          # from each connected tool
    lines += ["  - Replies made outside the CRM and never logged. They look like no reply.",
              "  - Leads from forms or tools that are not connected. They are not counted."]
    lines += [f"  - {note}" for note in result.get("promise_notes") or []]       # promise sides no tool exposes
    lines += [f"  - {note}" for note in result["limits"]["notes"]]
    return lines


def _funnel(t: dict) -> list[tuple[str, int, str]]:
    return [("Demo requests (people)", t["people"], ""),
            ("Reached the CRM", t["reached_crm"], _pct(t["reached_crm"], t["people"])),
            ("Got an owner", t["got_owner"], _pct(t["got_owner"], t["people"])),
            ("Got a logged reply", t["got_reply"], _pct(t["got_reply"], t["people"]))]


def people_line(result: dict) -> str:
    """Why the number of submissions and the number of requests differ, in one sentence."""
    real, excluded = result["totals"]["people"], result["excluded"]
    left_out = (ui.plural(excluded, "internal or test address", "internal or test addresses") + " left out"
                if excluded else "no internal or test address left out")
    return (f"{ui.plural(result['submissions_read'], 'submission')}, {ui.plural(real + excluded, 'person', 'people')}, "
            f"{left_out}, {ui.plural(real, 'real request')}.")


def funnel_lines(result: dict) -> list[str]:
    """Real people, in the CRM, got an owner, got a reply: one bar each, all on one scale
    (real people), with the count and the share on the same row."""
    t = result["totals"]
    rows = [("Real people", t["people"]), ("In the CRM", t["reached_crm"]), ("Got an owner", t["got_owner"]),
            ("Got a reply", t["got_reply"])]
    lines = [f"  {label:<13} {ui.bar(n, t['people'])}  {n:>5}  {_pct(n, t['people']):>4}" for label, n in rows]
    return [line for row in lines for line in ("", row)][1:]     # a blank line between rows, so full bars never merge


def waiting(record: dict, until) -> str:
    """How long the request has waited, in words: "waiting 23 days", "waiting 5 hours"."""
    hours = max(0, int((until - record["submitted_at"]).total_seconds() // 3600))
    return f"waiting {ui.plural(hours // 24, 'day')}" if hours >= 24 else f"waiting {ui.plural(hours, 'hour')}"


def action(record: dict) -> str:
    """A short suggested next step for a request that looks lost."""
    if record["class"] == "never_contact":
        return "create the contact, then reply"
    if record["class"] == "no_owner":
        return "assign an owner"
    return f"ask {record['owner_name']} to reply" if record.get("owner_name") else "reply"


def _money(v: float) -> str:
    return f"{v:,.0f}"


def _estimate_lines(estimate: dict | None) -> list[str]:
    if not estimate:
        return []
    return ["", "ESTIMATE (from your own figures, not a measurement)",
            f"  {estimate['lost']} likely lost x {estimate['deal_rate']:.0%} lead-to-deal rate x {_money(estimate['deal_value'])} "
            f"average deal value = {_money(estimate['estimate'])}"]


def _class_table(t: dict, details: bool = False) -> list[str]:
    rows = [(CLASS_WORDS[k], t["classes"][k]) for k in LEAKS]
    rows += [("Answered in time", t["classes"]["ok"]), ("Too recent to judge", t["classes"]["recent"])]
    return [f"  {label:<36} {n}" for label, n in rows if n or details]


def verdict(result: dict) -> tuple[str, str]:
    """(one sentence, tone) for an audit result. Every number is a count from the result."""
    t, days = result["totals"], result["days"]
    if not t["people"]:
        return f"No demo requests were found in the last {days} days.", ui.WARN
    lost, leaked, n = t["trace"]["lost"], t["leaked"], t["people"]
    if lost:
        one = lost == 1
        return (f"{lost} of {ui.plural(n, 'real request')} {'looks' if one else 'look'} lost: "
                f"{'it' if one else 'they'} leaked and {'shows' if one else 'show'} no further activity."), ui.BAD
    if leaked:
        return (f"{leaked} of {ui.plural(n, 'real request')} leaked, but "
                f"{'it was' if leaked == 1 else 'each was'} later contacted or became a deal."), ui.WARN
    return (f"Nothing leaked: {'the one real request' if n == 1 else f'all {n} real requests'} reached the CRM, "
            f"got an owner and got a reply in time."), ui.GOOD


def next_step(result: dict, names: bool = True, csv_written: bool = False) -> tuple[str, str]:
    t = result["totals"]
    lost = t["trace"]["lost"]
    if not t["people"]:
        return "dexraflow doctor", "check that your forms and sources are connected"
    if lost and not names:
        return "dexraflow audit", "see which requests they are"
    if lost and not csv_written:
        what = "the request" if lost == 1 else f"the {lost} requests"
        return "dexraflow audit --csv followup.csv", f"write {what} worth following up to a file; it contains contact data"
    return "dexraflow run --dry-run", "see what Dexraflow would catch from now on, without changing anything"


def render(result: dict, estimate: dict | None = None, names: bool = True, limit: int = 15, with_next: bool = True,
           csv_written: bool = False, details: bool = False) -> str:
    """The terminal result: the verdict with one dim line under it saying how submissions
    became requests, the funnel, the requests worth following up, the details, the coverage
    and the next step. Rows with a zero count and tables with one row are left out unless
    `details` (--details). With names=False (`--summary`) it holds totals only: no email
    address, name or record id."""
    t = result["totals"]
    text, tone = verdict(result)
    command, why = next_step(result, names, csv_written) if with_next else (None, "")
    note = [people_line(result)] if result["submissions_read"] else []
    cover = [ui.dim("COVERAGE")] + [ui.dim("  " + c) for c in coverage(result)]
    if not t["people"]:
        summary = ["  That can mean nothing was submitted, or that the forms are not connected. Check `hubspot_form_ids` and "
                   "`sources` in rules.yaml."]
        return "\n".join(ui.result(text, tone, summary, summary_title=None, note=note, details=cover,
                                   next_command=command, next_why=why))
    lost = [r for r in result["records"] if r["trace"] == "lost"]
    follow: list[str] = []
    if lost and names:
        follow = [f"  {r['submitted_at']:%Y-%m-%d}  {r['email']:<36} {waiting(r, result['until']):<17} {action(r)}"
                  for r in lost[:limit]]
        if len(lost) > limit:
            follow.append(f"  and {len(lost) - limit} more: write them all with --csv followup.csv")
    elif lost:
        follow = [f"  {ui.plural(len(lost), 'request')} with no further activity. This summary leaves out names and "
                  "addresses; run `dexraflow audit` to see them."]
    out = ["What went wrong (each request counted once)"] + _class_table(t, details)
    if t["leaked"]:
        nexts = [("Later became a deal", t["trace"]["deal"]), ("Contacted another way or late", t["trace"]["contacted"]),
                 ("No further activity: likely lost", t["trace"]["lost"])]
        out += ["", f"What happened next to {'that' if t['leaked'] == 1 else 'those'} {ui.plural(t['leaked'], 'request')}"]
        out += [f"  {label:<36} {n}" for label, n in nexts if n or details]
    else:
        out += ["", "Nothing leaked in this period: every request reached the CRM, got an owner and got a reply in time."]
    out += _estimate_lines(estimate)
    by_title = "By form or source" if _of_kind(result, "source") else "By form"
    for name_, groups in ((by_title, result["by_form"]), ("By month", result["by_month"])):
        if len(groups) < 2 and not details:
            continue                                     # one row says nothing the totals do not
        out += ["", f"{name_:<24} {'people':>7} {'in CRM':>7} {'owner':>7} {'reply':>7} {'leaked':>7} {'lost':>6}"]
        out += [f"  {name[:22]:<22} {g['people']:>7} {g['reached_crm']:>7} {g['got_owner']:>7} {g['got_reply']:>7} "
                f"{g['leaked']:>7} {g['trace']['lost']:>6}" for name, g in groups.items()]
    out += [""] + cover
    if result.get("seeded"):
        out += ["", f"Stored {ui.plural(result['seeded'], 'request')} as history (marked as backfilled). "
                    f"Dexraflow never acts on {'it' if result['seeded'] == 1 else 'them'}."]
    return "\n".join(ui.result(text, tone, funnel_lines(result), summary_title=None, note=note,
                               follow=("Worth following up now (newest first)", follow),
                               details=out, next_command=command, next_why=why))


FOLLOWUP_COLUMNS = ("submitted_at", "email", "form", "problem", "what_happened_next", "owner", "repeat_submissions", "crm_link")


def write_csv(result: dict, path: Path | str) -> int:
    """The requests worth following up now: leaked, with no further activity. Newest first.
    The file contains contact data."""
    rows = [r for r in result["records"] if r["trace"] == "lost"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FOLLOWUP_COLUMNS)
        for r in rows:
            w.writerow([r["submitted_at"].isoformat(), r["email"], r["form"], CLASS_WORDS[r["class"]], TRACE_WORDS[r["trace"]],
                        r["owner_name"] or "", r["repeats"], r["url"] or ""])
    return len(rows)


CSS = """body{font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1c2b2a;background:#f6f8f7;margin:0}
main{max-width:980px;margin:0 auto;padding:32px 16px}h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 8px}
.sub{color:#5b6f6c;margin:0 0 24px}.bar{background:#dfe8e6;border-radius:4px;height:22px;position:relative;margin:4px 0 12px}
.bar i{display:block;height:100%;background:#0b6e69;border-radius:4px}.row{display:flex;justify-content:space-between}
table{border-collapse:collapse;width:100%;background:#fff}th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #e3eae8}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#5b6f6c}td.n,th.n{text-align:right}
.lost{color:#b8322b;font-weight:600}.warn{background:#fff6e5;border:1px solid #e8962e;padding:10px 14px;border-radius:6px}
.cov{background:#fff;border:1px solid #e3eae8;padding:12px 18px;border-radius:6px}.scroll{overflow-x:auto}"""


def write_html(result: dict, path: Path | str, estimate: dict | None = None) -> None:
    """One self-contained page: funnel, classes, per form, per month, affected records and the
    coverage statement. It loads nothing from the network. The file contains contact data."""
    e = html.escape
    t = result["totals"]
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>Dexraflow look-back audit</title><style>{CSS}</style></head><body><main>",
           "<h1>Look-back audit</h1>",
           f"<p class='sub'>{e(format(result['since'], '%d %b %Y'))} to {e(format(result['until'], '%d %b %Y'))}, "
           f"{result['days']} days. Read-only: nothing in your CRM was changed.</p>",
           "<p class='warn'>This file contains contact data (email addresses). Keep it on your machine and share it with care.</p>"]
    if not t["people"]:
        out.append("<p>No demo requests were found for this period.</p>")
    else:
        out.append("<h2>Funnel</h2>")
        for label, n, share in _funnel(t):
            width = 100 * n / t["people"] if t["people"] else 0
            out.append(f"<div class='row'><span>{e(label)}</span><span>{n}{' (' + share + ')' if share else ''}</span></div>"
                       f"<div class='bar'><i style='width:{width:.1f}%'></i></div>")
        out.append("<h2>What went wrong (each request counted once)</h2><table><tr><th>Problem</th><th class='n'>Requests</th></tr>")
        out += [f"<tr><td>{e(CLASS_WORDS[k])}</td><td class='n'>{t['classes'][k]}</td></tr>" for k in (*LEAKS, "ok", "recent")]
        out.append("</table><h2>What happened next to the leaked requests</h2><table>"
                   f"<tr><td>Later became a deal</td><td class='n'>{t['trace']['deal']}</td></tr>"
                   f"<tr><td>Contacted another way or late</td><td class='n'>{t['trace']['contacted']}</td></tr>"
                   f"<tr><td class='lost'>No further activity: likely lost</td><td class='n lost'>{t['trace']['lost']}</td></tr></table>")
        if estimate:
            out.append(f"<h2>Estimate</h2><p class='warn'>An estimate from your own figures, not a measurement: {estimate['lost']} likely lost "
                       f"&times; {estimate['deal_rate']:.0%} lead-to-deal rate &times; {_money(estimate['deal_value'])} average deal value "
                       f"= <b>{_money(estimate['estimate'])}</b>.</p>")
        for title, groups in (("By form", result["by_form"]), ("By month", result["by_month"])):
            out.append(f"<h2>{title}</h2><div class='scroll'><table><tr><th>{title[3:].capitalize()}</th><th class='n'>People</th>"
                       "<th class='n'>In CRM</th><th class='n'>Owner</th><th class='n'>Reply</th><th class='n'>Leaked</th><th class='n'>Likely lost</th></tr>")
            out += [f"<tr><td>{e(name)}</td><td class='n'>{g['people']}</td><td class='n'>{g['reached_crm']}</td><td class='n'>{g['got_owner']}</td>"
                    f"<td class='n'>{g['got_reply']}</td><td class='n'>{g['leaked']}</td><td class='n'>{g['trace']['lost']}</td></tr>"
                    for name, g in groups.items()]
            out.append("</table></div>")
        leaked = [r for r in result["records"] if r["class"] in LEAKS]
        out.append(f"<h2>Affected requests ({len(leaked)}), newest first</h2>")
        if leaked:
            out.append("<div class='scroll'><table><tr><th>Date</th><th>Email</th><th>Form</th><th>Problem</th><th>Next</th><th>Owner</th></tr>")
            for r in leaked:
                email = f"<a href='{e(r['url'], quote=True)}'>{e(r['email'])}</a>" if r["url"] else e(r["email"])
                out.append(f"<tr><td>{r['submitted_at']:%Y-%m-%d}</td><td>{email}</td><td>{e(r['form'])}</td><td>{e(CLASS_WORDS[r['class']])}</td>"
                           f"<td class='{'lost' if r['trace'] == 'lost' else ''}'>{e(TRACE_WORDS[r['trace']])}</td><td>{e(r['owner_name'] or 'no owner')}</td></tr>")
            out.append("</table></div>")
        else:
            out.append("<p>None. Every request reached the CRM, got an owner and got a reply in time.</p>")
    out.append("<h2>Coverage</h2><div class='cov'>" + "".join(f"<div>{e(c)}</div>" for c in coverage(result)) + "</div>")
    out.append("</main></body></html>")
    Path(path).write_text("\n".join(out), encoding="utf-8")
