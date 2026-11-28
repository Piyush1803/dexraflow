"""Outputs of the look-back audit: terminal text, totals only, one HTML page, a follow-up CSV.

Every output carries the coverage statement: the period, the forms, and what the audit
cannot see. Every figure is a count taken from the audit result; nothing is estimated
unless the user gives their own lead-to-deal rate and deal value.
"""
from __future__ import annotations

import csv
import html
from pathlib import Path

from .audit import CLASS_WORDS, LEAKS, TRACE_WORDS


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


def coverage(result: dict) -> list[str]:
    """What the audit covered and what it cannot see. Shown in every output."""
    lines = [f"Period: {result['since']:%d %b %Y} to {result['until']:%d %b %Y} ({result['days']} days).",
             "Forms included: " + (", ".join(result["forms"]) if result["forms"] else "none"),
             *(f"  {note}" for note in result.get("form_notes") or []),
             f"Each person is counted once, from their first request in the period. {result['totals']['repeats']} repeat "
             "submission(s) were collapsed.",
             f"Excluded as internal or test addresses: {result['excluded']}"
             + (f" (domains: {', '.join(result['settings']['internal_domains'])})." if result["settings"]["internal_domains"]
                else ". No internal domains are set; add yours under `audit.internal_domains` in rules.yaml."),
             "What the audit cannot see:",
             "  - Submissions HubSpot blocked as spam. They are not available through the API, and HubSpot deletes them "
             "after 90 days.",
             "  - Replies made outside the CRM and never logged. They look like no reply.",
             "  - Leads from forms or tools that are not connected. They are not counted."]
    lines += [f"  - {note}" for note in result["limits"]["notes"]]
    return lines


def _funnel(t: dict) -> list[tuple[str, int, str]]:
    return [("Demo requests (people)", t["people"], ""),
            ("Reached the CRM", t["reached_crm"], _pct(t["reached_crm"], t["people"])),
            ("Got an owner", t["got_owner"], _pct(t["got_owner"], t["people"])),
            ("Got a logged reply", t["got_reply"], _pct(t["got_reply"], t["people"]))]


def _money(v: float) -> str:
    return f"{v:,.0f}"


def _estimate_lines(estimate: dict | None) -> list[str]:
    if not estimate:
        return []
    return ["", "ESTIMATE (from your own figures, not a measurement)",
            f"  {estimate['lost']} likely lost x {estimate['deal_rate']:.0%} lead-to-deal rate x {_money(estimate['deal_value'])} "
            f"average deal value = {_money(estimate['estimate'])}"]


def _class_table(t: dict) -> list[str]:
    lines = [f"  {CLASS_WORDS[k]:<36} {t['classes'][k]}" for k in LEAKS]
    lines += [f"  {'Answered in time':<36} {t['classes']['ok']}"]
    if t["classes"]["recent"]:
        lines += [f"  {'Too recent to judge':<36} {t['classes']['recent']}"]
    return lines


def render(result: dict, estimate: dict | None = None, names: bool = True, limit: int = 15) -> str:
    """The terminal summary. With names=False (`--summary`) it holds totals only: no email
    address, name or record id."""
    t = result["totals"]
    lines = [f"Dexraflow look-back audit, last {result['days']} days", ""]
    if not t["people"]:
        lines += ["No demo requests were found for this period.",
                  "That can mean nothing was submitted, or that the forms are not connected. Check `hubspot_form_ids` and "
                  "`sources` in rules.yaml.", "", "COVERAGE"] + ["  " + c for c in coverage(result)]
        return "\n".join(lines)
    lines += [f"  Submissions read              {result['submissions_read']}"]
    lines += [f"  {label:<29} {n}{f' ({share})' if share else ''}" for label, n, share in _funnel(t)]
    lines += ["", "What went wrong (each request counted once)"] + _class_table(t)
    if t["leaked"]:
        lines += ["", f"What happened next to those {t['leaked']}",
                  f"  {'Later became a deal':<36} {t['trace']['deal']}",
                  f"  {'Contacted another way or late':<36} {t['trace']['contacted']}",
                  f"  {'No further activity: likely lost':<36} {t['trace']['lost']}"]
    else:
        lines += ["", "Nothing leaked in this period: every request reached the CRM, got an owner and got a reply in time."]
    lines += _estimate_lines(estimate)
    for title, groups in (("By form", result["by_form"]), ("By month", result["by_month"])):
        lines += ["", f"{title:<24} {'people':>7} {'in CRM':>7} {'owner':>7} {'reply':>7} {'leaked':>7} {'lost':>6}"]
        lines += [f"  {name[:22]:<22} {g['people']:>7} {g['reached_crm']:>7} {g['got_owner']:>7} {g['got_reply']:>7} "
                  f"{g['leaked']:>7} {g['trace']['lost']:>6}" for name, g in groups.items()]
    if names:
        lost = [r for r in result["records"] if r["trace"] == "lost"]
        if lost:
            lines += ["", "Worth following up now (newest first)"]
            lines += [f"  {r['submitted_at']:%Y-%m-%d}  {r['email']:<38} {CLASS_WORDS[r['class']]:<26} {r['owner_name'] or 'no owner'}"
                      for r in lost[:limit]]
            if len(lost) > limit:
                lines.append(f"  and {len(lost) - limit} more: write them all with --csv followup.csv")
    lines += ["", "COVERAGE"] + ["  " + c for c in coverage(result)]
    if result.get("seeded"):
        lines += ["", f"Stored {result['seeded']} request(s) as history (marked as backfilled). Dexraflow never acts on them."]
    return "\n".join(lines)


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
