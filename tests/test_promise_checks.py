"""Promises: the generic checks, fuzzy promises, connectors without a promise, and the kit.

Made-up ids and times only. No network, and nothing is written anywhere.
"""
import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from dexraflow import connector_kit as kit
from dexraflow import promise_checks as pc
from dexraflow.crm.memory import MemoryCRM
from dexraflow.promises import TYPES, coverage
from tests.conftest import OWNERS, World

NOW = datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc)          # a Tuesday
FORM, ENRICH = TYPES["form_to_contact"], TYPES["contact_enriched"]
ROOT = Path(__file__).resolve().parent.parent


def people(n, start=NOW - timedelta(hours=6), step=timedelta(minutes=10)):
    return [(f"person{i:02d}@example.com", start + i * step) for i in range(n)]


def outs_for(ins, after=timedelta(minutes=2)):
    return [(k, at + after) for k, at in ins]


# ---------------------------------------------------------------- each check: a silent break caught, a healthy day passed
def test_nothing_came_out():
    ins = people(6)
    assert pc.nothing_came_out(FORM, ins, outs_for(ins), NOW) == []
    (found,) = pc.nothing_came_out(FORM, ins, [], NOW)
    assert found.check == "nothing_came_out" and found.count == 6 and found.ids == ()
    assert found.text == "Nothing came out: 6 × form submitted, and not one contact created within 15 minutes."
    assert pc.nothing_came_out(FORM, people(2), [], NOW) == []                       # too few to judge: a quiet day
    fresh = people(6, start=NOW - timedelta(minutes=10), step=timedelta(minutes=1))
    assert pc.nothing_came_out(FORM, fresh, [], NOW) == []                           # still inside the window


def test_volume_dropped_against_the_same_weekday():
    tuesdays = {date(2026, 11, 24) - timedelta(weeks=w): n for w, n in ((1, 20), (2, 22), (3, 18), (4, 21))}
    other_days = {date(2026, 11, 20): 90, date(2026, 11, 21): 0}                     # other weekdays do not count
    healthy = {**tuesdays, **other_days, date(2026, 11, 24): 19}
    assert pc.volume_dropped(FORM, healthy, date(2026, 11, 24)) == []
    (found,) = pc.volume_dropped(FORM, {**healthy, date(2026, 11, 24): 4}, date(2026, 11, 24))
    assert found.check == "volume_dropped" and found.count == 4
    assert found.text == "Volume dropped: 4 × form submitted on Tuesday 24 Nov, against a usual 20.5 on Tuesdays."
    assert pc.volume_dropped(FORM, {date(2026, 11, 17): 20, date(2026, 11, 24): 0}, date(2026, 11, 24)) == []   # too little history
    quiet = {date(2026, 11, 24) - timedelta(weeks=w): 2 for w in range(1, 5)}
    assert pc.volume_dropped(FORM, quiet, date(2026, 11, 24)) == []                  # a tiny baseline says nothing
    events = people(3, start=datetime(2026, 11, 23, 23, 30, tzinfo=timezone.utc), step=timedelta(minutes=20))
    assert pc.counts_by_day(events) == {date(2026, 11, 23): 2, date(2026, 11, 24): 1}


def test_stuck_past_the_window():
    ins = people(5)
    assert pc.stuck(FORM, ins, outs_for(ins), NOW) == []
    (found,) = pc.stuck(FORM, ins, outs_for(ins[2:]), NOW)
    assert found.check == "stuck" and found.count == 2 and found.ids == ("person00@example.com", "person01@example.com")
    assert pc.stuck(FORM, ins, outs_for(ins, after=timedelta(hours=2)), NOW) == []   # late, but it did come out
    assert pc.stuck(FORM, ins, outs_for(ins, after=-timedelta(minutes=3)), NOW) == []  # stamped just before the input
    assert pc.stuck(FORM, ins, [("someone.else@example.com", NOW)] * 5, NOW)[0].count == 5   # outputs for other ids do not count


def test_fill_rate_below_the_declared_minimum():
    ins = people(30, start=NOW - timedelta(days=3), step=timedelta(hours=1))
    assert pc.fill_rate_low(ENRICH, ins, outs_for(ins[:24]), NOW) == []               # 80% enriched, above 60%
    (found,) = pc.fill_rate_low(ENRICH, ins, outs_for(ins[:10]), NOW)
    assert found.check == "fill_rate_low" and found.count == 30
    assert found.text == "Fill rate low: 33% of 30 × contact created had a contact enriched, below the expected 60%."
    assert pc.fill_rate_low(ENRICH, ins[:15], [], NOW) == []                          # under 20 items: too few to judge a rate
    assert pc.fill_rate_low(FORM, ins, [], NOW) == []                                 # only for fuzzy promises


# ---------------------------------------------------------------- a fuzzy promise watches a trend
def test_a_fuzzy_promise_tolerates_a_normal_miss_rate_and_flags_a_drop():
    ins = people(40, start=NOW - timedelta(days=5), step=timedelta(hours=2))
    normal = outs_for([e for i, e in enumerate(ins) if i % 4])                       # 75% enriched: some are never found
    assert pc.check(ENRICH, ins, normal, NOW) == []                                   # the misses are not "stuck"
    assert pc.stuck(ENRICH, ins, normal, NOW) == []
    dropped = outs_for(ins[:8])                                                       # 20%: the tool stopped working
    assert [f.check for f in pc.check(ENRICH, ins, dropped, NOW)] == ["fill_rate_low"]
    assert [f.check for f in pc.check(ENRICH, ins, [], NOW)] == ["nothing_came_out"]  # zero is never a normal rate


def test_check_runs_the_checks_that_apply():
    ins = people(6)
    assert pc.check(FORM, ins, outs_for(ins), NOW) == []
    assert [f.check for f in pc.check(FORM, ins, [], NOW)] == ["nothing_came_out"]   # not also six "stuck"
    assert [f.check for f in pc.check(FORM, ins, outs_for(ins[1:]), NOW)] == ["stuck"]
    counts = {date(2026, 11, 24) - timedelta(weeks=w): 20 for w in range(1, 5)} | {date(2026, 11, 24): 3}
    assert [f.check for f in pc.check(FORM, ins, outs_for(ins), NOW, counts, date(2026, 11, 24))] == ["volume_dropped"]


def test_checks_read_only_ids_and_times_and_write_nothing():
    with pytest.raises(ValueError, match="id, timezone-aware time"):
        pc.check(FORM, [({"email": "ada.example@example.com", "name": "Ada"}, NOW)], [], NOW)
    with pytest.raises(ValueError):
        pc.check(FORM, [("ada.example@example.com", NOW.replace(tzinfo=None))], [], NOW)
    source = (ROOT / "dexraflow" / "promise_checks.py").read_text(encoding="utf-8")
    for forbidden in ("import requests", "storage", "notify", "crm.", "open(", ".write"):
        assert forbidden not in source, forbidden


# ---------------------------------------------------------------- a connector without a promise is unchanged
class NoPromiseCRM(MemoryCRM):
    name = "no_promise_crm"
    promises = ()


def test_a_connector_without_a_promise_works_as_before(tmp_path):
    def acted(crm_class):
        (tmp_path / crm_class.name).mkdir()
        w = World(tmp_path / crm_class.name)
        w.crm = crm_class(OWNERS, account_id="acct")
        w.lead("ada.example@example.com", 45)
        w.lead("blake.sample@example.com", 300, owner="11")
        w.lead("casey.placeholder@example.com", 300, contact=False)
        return [(r["email"], r["action"], r["status"]) for r in w.run()["acted"]], w.said
    assert acted(NoPromiseCRM) == acted(MemoryCRM)                     # the same actions and the same messages
    assert coverage([NoPromiseCRM]) == [] and NoPromiseCRM.promises == ()


# ---------------------------------------------------------------- the scaffold and the check
def clone(tmp_path: Path) -> Path:
    for folder in ("crm", "sources", "notify"):
        (tmp_path / "dexraflow" / folder).mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "dexraflow"\n', encoding="utf-8")
    (tmp_path / ".env.example").write_text("", encoding="utf-8")
    return tmp_path


def rows_in_a_fresh_process(name: str, root: Path) -> list[list[str]]:
    """promise_rows, run in its own process: loading a scaffolded connector registers its class."""
    code = (f"import json, sys; from pathlib import Path; from dexraflow import connector_kit as k; "
            f"print(json.dumps(k.promise_rows({name!r}, Path({str(root)!r}))))")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("kind,folder", [("crm", "crm"), ("source", "sources")])
def test_the_scaffold_writes_an_empty_promise_template_with_comments(tmp_path, kind, folder):
    root = clone(tmp_path)
    kit.cmd_new("acme_tool", kind, root=root, out=lambda s: None)
    code = (root / "dexraflow" / folder / "acme_tool.py").read_text(encoding="utf-8")
    assert "    promises = ()\n" in code and "from ..promises import TYPES, Promise, Side" in code
    assert "Write the promise in plain words in docs/connectors/acme_tool.md first" in code
    assert "Reuse a type where one fits" in code and "dexraflow connector check acme_tool` fails until" in code
    fixtures = root / "tests" / "connectors" / "fixtures" / "acme_tool"
    for expect in ("kept", "broken"):
        case = json.loads((fixtures / f"promise_{expect}.json").read_text(encoding="utf-8"))
        assert case["expect"] == expect and case["in"] == [] and case["out"] == [] and "TODO" in case["promise"]
    doc = (root / "docs" / "connectors" / "acme_tool.md").read_text(encoding="utf-8")
    assert "## What it promises" in doc and "If the tool fits none, stop and ask." in doc


def test_a_notifier_scaffold_has_no_promise(tmp_path):
    root = clone(tmp_path)
    kit.cmd_new("acme_chat", "notifier", root=root, out=lambda s: None)
    code = (root / "dexraflow" / "notify" / "acme_chat.py").read_text(encoding="utf-8")
    assert "promises = ()" not in code and "declares no promise" in code
    assert not list((root / "tests" / "connectors" / "fixtures" / "acme_chat").glob("promise_*.json"))
    assert rows_in_a_fresh_process("acme_chat", root)[0][0] == "SKIP"


def test_the_check_fails_for_a_missing_promise_then_passes_once_it_is_shown(tmp_path):
    root = clone(tmp_path)
    kit.cmd_new("acme_forms", "source", root=root, out=lambda s: None)
    ((status, label, reason),) = rows_in_a_fresh_process("acme_forms", root)
    assert status == "FAIL" and label == "Promise: it declares what the tool promises to do." and "No promise is declared" in reason

    path = root / "dexraflow" / "sources" / "acme_forms.py"                      # declare the promise type that fits
    path.write_text(path.read_text(encoding="utf-8").replace("    promises = ()\n", '    promises = (TYPES["form_to_contact"],)\n'),
                    encoding="utf-8")
    rows = rows_in_a_fresh_process("acme_forms", root)
    assert rows[0][0] == "PASS" and [r[0] for r in rows[1:]] == ["FAIL", "FAIL"]   # the fixtures are still empty templates
    assert "promise_form_to_contact_kept.json" in rows[1][2]

    fixtures = root / "tests" / "connectors" / "fixtures" / "acme_forms"
    ins = [[f"person{i}@example.com", f"2026-11-24T{9 + i:02d}:00:00+00:00"] for i in range(4)]
    kept = {"promise": "form_to_contact", "expect": "kept", "now": "2026-11-24T14:00:00+00:00", "in": ins,
            "out": [[k, t.replace(":00:00", ":02:00")] for k, t in ins]}
    (fixtures / "promise_kept.json").write_text(json.dumps(kept), encoding="utf-8")
    (fixtures / "promise_broken.json").write_text(json.dumps({**kept, "expect": "broken", "out": []}), encoding="utf-8")
    assert [r[0] for r in rows_in_a_fresh_process("acme_forms", root)] == ["PASS", "PASS", "PASS"]

    (fixtures / "promise_broken.json").write_text(json.dumps({**kept, "expect": "broken"}), encoding="utf-8")   # not really broken
    rows = rows_in_a_fresh_process("acme_forms", root)
    assert rows[2][0] == "FAIL" and "no check found the break" in rows[2][2]


def test_the_check_names_a_badly_formed_promise(tmp_path):
    root = clone(tmp_path)
    kit.cmd_new("acme_crm", "crm", root=root, out=lambda s: None)
    path = root / "dexraflow" / "crm" / "acme_crm.py"
    bad = '    promises = (Promise("acme", goes_in=TYPES["form_to_contact"].goes_in, comes_out=TYPES["form_to_contact"].goes_in, window_minutes=0),)\n'
    path.write_text(path.read_text(encoding="utf-8").replace("    promises = ()\n", bad), encoding="utf-8")
    ((status, _, reason),) = rows_in_a_fresh_process("acme_crm", root)
    assert status == "FAIL" and "PromiseError" in reason and "window_minutes" in reason and "different streams" in reason


def test_the_reference_connectors_pass_their_promise_checks():
    for name in ("hubspot", "hubspot_forms", "generic_webhook"):
        rows = rows_in_a_fresh_process(name, ROOT)
        assert rows and all(r[0] == "PASS" for r in rows), (name, rows)
    assert rows_in_a_fresh_process("slack", ROOT)[0][0] == "SKIP"
