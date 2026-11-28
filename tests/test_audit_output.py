"""The look-back audit as people read it: the funnel, the wording, and a plain-mode snapshot."""
from pathlib import Path

import pytest

from dexraflow import audit, audit_report, cli, demo, ui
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
    assert out[0] == "Look-back audit, read-only: nothing is changed in your tools; a local history file is kept."
    assert out[-1].startswith("Next: ")
    out.clear()
    cli.cmd_audit(world.crm, [world.source], world.storage, world.rules, save=False, out=out.append)
    assert out[0] == "Look-back audit, read-only: nothing is changed in your tools; nothing is stored on this machine either."
