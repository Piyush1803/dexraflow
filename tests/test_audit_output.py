"""The look-back audit as people read it: the funnel, the wording, and a plain-mode snapshot."""
import io
from datetime import timedelta
from pathlib import Path

import pytest

from dexraflow import audit, audit_report, cli, demo, home, ui
from dexraflow.sources.memory import MemorySource
from dexraflow.sources.webhook import WebhookLeads
from dexraflow.storage import SqliteStorage
from tests.conftest import NOW, ago
from tests.snapshot_util import snapshot


@pytest.fixture(autouse=True)
def plain_output():
    ui.restore()
    yield
    ui.restore()


def demo_audit(tmp_path):
    crm, source = demo._audit_world(NOW)
    rules = {**cli.load_rules(Path("does-not-exist.yaml")), "audit": {"exclude_emails": ["qa.tester@example.com"]}}
    said = []
    result = audit.run_audit(crm, [source], SqliteStorage(tmp_path / "a.db"), rules, days=90, now=NOW, progress=said.append)
    return result, said


def test_snapshot_audit(tmp_path):
    result, said = demo_audit(tmp_path)
    snapshot("audit", "\n".join(said) + "\n\n" + audit_report.render(result))


def test_snapshot_audit_summary(tmp_path):
    result, _ = demo_audit(tmp_path)
    text = audit_report.render(result, names=False)
    assert "@" not in text
    snapshot("audit_summary", text)


def result_with(submissions, real, excluded, lost=0, leaked=0):
    trace = {"deal": 0, "contacted": leaked - lost, "lost": lost}
    return {"submissions_read": submissions, "excluded": excluded, "days": 90,
            "totals": {"people": real, "trace": trace, "leaked": leaked}}


def test_the_audit_says_why_submissions_became_people():
    assert audit_report.people_line(result_with(6, 1, 4)) == \
        "6 submissions, 5 people, 4 internal or test addresses left out, 1 real request."
    assert audit_report.people_line(result_with(1, 1, 0)) == \
        "1 submission, 1 person, no internal or test address left out, 1 real request."
    assert audit_report.people_line(result_with(3, 0, 1)) == \
        "3 submissions, 1 person, 1 internal or test address left out, 0 real requests."


def test_the_audit_grammar_with_one_request():
    assert audit_report.verdict(result_with(1, 1, 0, lost=1, leaked=1)) == \
        ("1 of 1 real request looks lost: it leaked and shows no further activity.", ui.BAD)
    assert audit_report.verdict(result_with(9, 9, 0, lost=2, leaked=3))[0] == \
        "2 of 9 real requests look lost: they leaked and show no further activity."
    assert audit_report.verdict(result_with(1, 1, 0, leaked=1))[0] == \
        "1 of 1 real request leaked, but it was later contacted or became a deal."
    assert audit_report.verdict(result_with(1, 1, 0))[0] == \
        "Nothing leaked: the one real request reached the CRM, got an owner and got a reply in time."


def test_a_webhook_is_called_a_source_not_a_form(world, tmp_path):
    form = MemorySource()
    form.add("ada.example@example.com", ago(3 * 24 * 60))
    world.storage.upsert_lead({"lead_key": "acct:blake.sample@example.com", "account_id": "acct", "email": "blake.sample@example.com",
                               "origin": "webhook", "source": "Typeform: demo request",
                               "submitted_at": ago(2 * 24 * 60).isoformat(), "started_at": ago(2 * 24 * 60).isoformat()})
    said = []
    r = audit.run_audit(world.crm, [form, WebhookLeads()], world.storage, world.rules, days=30, now=NOW, progress=said.append)
    text = "\n".join(said) + "\n" + audit_report.render(r)
    assert "Reading submissions from 1 form and 1 source" in text
    assert "  form 1 of 2 (memory): 1 submission" in text and "  source 2 of 2 (webhook): 1 submission" in text
    assert "Forms included: Demo request form" in text and "Sources included: Typeform: demo request" in text
    assert "By form or source" in text and "form(s)" not in text


def test_the_audit_header_says_what_is_kept(world, tmp_path, monkeypatch):
    out = []
    assert cli.cmd_audit(world.crm, [world.source], world.storage, world.rules, out=out.append) == 0
    assert out[0] == "Look-back audit of the last 90 days, read-only: nothing is changed in your tools; a local history file is kept."
    assert out[-1].startswith("Next: ")
    out.clear()
    cli.cmd_audit(world.crm, [world.source], world.storage, world.rules, save=False, out=out.append)
    assert out[0] == ("Look-back audit of the last 90 days, read-only: nothing is changed in your tools; "
                      "nothing is stored on this machine either.")


# ---------------------------------------------------------------- the polish, one test each
class TTY(io.StringIO):
    def isatty(self):
        return True


def one_real_request(world):
    """Like a small test portal: six submissions, five people, four of them internal, one real request."""
    world.rules["audit"] = {"internal_domains": ["example.org"]}
    for n, name in enumerate(("qa", "sales", "founder", "test")):
        world.source.add(f"{name}@example.org", ago((n + 2) * 24 * 60))
    world.source.add("founder@example.org", ago(24 * 60))                          # one person sent it twice
    world.source.add("ada.example@example.com", ago(23 * 24 * 60))                 # the real request, never a contact
    return audit.run_audit(world.crm, [world.source], world.storage, world.rules, days=30, now=NOW)


def test_snapshot_of_one_real_request_among_internal_addresses(world):
    r = one_real_request(world)
    text = audit_report.render(r)
    lines = text.splitlines()
    assert lines[0] == "1 of 1 real request looks lost: it leaked and shows no further activity."
    assert lines[1] == "6 submissions, 5 people, 4 internal or test addresses left out, 1 real request."
    assert "By form" not in text and "By month" not in text                        # one row each: left out
    snapshot("audit_one_real_request", text)


def test_details_shows_empty_rows_and_one_row_tables(world):
    r = one_real_request(world)
    short, full = audit_report.render(r), audit_report.render(r, details=True)
    assert "Contact with no owner" not in short and "Answered in time" not in short   # zero rows are left out
    assert "  Contact with no owner                0" in full and "By form" in full and "By month" in full
    snapshot("audit_one_real_request_details", full)


def test_the_funnel_starts_at_real_people_on_one_scale(tmp_path):
    result, _ = demo_audit(tmp_path)
    lines = audit_report.funnel_lines(result)
    assert lines[1::2] == ["", "", ""], "a blank line separates the bars, so full-width bars do not merge"
    rows = lines[0::2]
    assert [r.split()[0:2] for r in rows] == [["Real", "people"], ["In", "the"], ["Got", "an"], ["Got", "a"]]
    t = result["totals"]
    for row, n in zip(rows, (t["people"], t["reached_crm"], t["got_owner"], t["got_reply"])):
        share = f"{round(100 * n / t['people'])}%"
        assert row.count("#") == round(28 * n / t["people"]) and row.endswith(f"{n:>5}  {share:>4}")
    text = audit_report.render(result)
    assert "Submissions" not in text.split("Worth following up")[0]               # raw submissions are only in the note line
    assert text.splitlines()[1] == audit_report.people_line(result)


def test_the_follow_up_list_says_how_long_and_what_to_do(tmp_path):
    result, _ = demo_audit(tmp_path)
    block = audit_report.render(result).split("Worth following up now (newest first)")[1].split("-" * 40)[0]
    rows = [r for r in block.splitlines() if r.strip()]
    assert rows[0].split()[2:] == ["waiting", "3", "days", "create", "the", "contact,", "then", "reply"]
    assert "waiting 5 days    assign an owner" in rows[1] and "ask Jo Placeholder to reply" in rows[2]
    dates = [r.split()[0] for r in rows]
    assert dates == sorted(dates, reverse=True)                                     # newest first
    assert "Never became a contact     " not in block                               # the reason column is gone
    now = result["until"]
    assert audit_report.waiting({"submitted_at": now - timedelta(hours=5)}, now) == "waiting 5 hours"
    assert audit_report.waiting({"submitted_at": now - timedelta(days=1, hours=2)}, now) == "waiting 1 day"


def test_progress_is_one_line_rewritten_in_place_on_a_terminal(capsys):
    ui.configure(stream=TTY())
    progress = ui.Progress()
    progress("Reading submissions from 1 form")
    progress("contacts: 3 of 9 people looked up")
    progress.clear()
    written = capsys.readouterr().out
    assert written.count("\r\x1b[2K") == 3 and "\n" not in written and written.endswith("\r\x1b[2K")
    ui.restore()
    lines = []
    plain = ui.Progress(lines.append)                                               # plain mode: one line each, as before
    plain("a")
    plain("b")
    plain.clear()
    assert lines == ["a", "b"]


def test_the_stop_and_run_again_sentence_appears_only_when_interrupted(world):
    out = []
    assert cli.cmd_audit(world.crm, [world.source], world.storage, world.rules, out=out.append) == 0
    assert "run the same command again" not in "\n".join(out)

    class Interrupted(MemorySource):
        def fetch(self, since, until, ctx):
            raise KeyboardInterrupt
    out.clear()
    assert cli.cmd_audit(world.crm, [Interrupted()], world.storage, world.rules, out=out.append) == 130
    assert out[-1] == "Stopped. You can run the same command again; it continues where it stopped."


def test_the_coverage_block_is_dim_in_colour(tmp_path):
    result, _ = demo_audit(tmp_path)
    ui.configure(stream=TTY())
    text = audit_report.render(result)
    ui.restore()
    assert "\x1b[2mCOVERAGE\x1b[0m" in text and "\x1b[2m  Period:" in text
    assert "\x1b[2m38 submissions, 37 people" in text                              # the note line under the verdict is dim too


def test_the_scorecard_menu_entry_says_in_the_last_7_days():
    assert ("scorecard", "How requests did in the last 7 days") in [(m[0], m[1]) for m in home.MENU]
