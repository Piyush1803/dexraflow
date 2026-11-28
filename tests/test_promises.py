"""Promise declarations: well-formed or refused with every problem named. Made-up data only."""
import pytest

from dexraflow import crm, notify, sources
from dexraflow.crm.memory import MemoryCRM
from dexraflow.promises import FORM_SUBMITTED, CONTACT_CREATED, TYPES, Promise, PromiseError, Side, problems, validate


def test_every_promise_type_is_well_formed():
    assert set(TYPES) >= {"form_to_contact", "contact_to_owner", "owner_to_reply", "contact_enriched", "signal_to_alert",
                          "enrolled_to_first_touch"}
    assert all(problems(p) == [] for p in TYPES.values())
    assert TYPES["contact_enriched"].fuzzy and TYPES["contact_enriched"].min_rate == 0.6
    assert not TYPES["form_to_contact"].fuzzy and TYPES["form_to_contact"].min_rate is None


def test_a_badly_formed_promise_names_every_problem():
    bad = Promise("Bad Name", FORM_SUBMITTED, FORM_SUBMITTED, 0, fuzzy=True)
    with pytest.raises(PromiseError) as e:
        validate(bad)
    text = str(e.value)
    assert "the name must be lower case" in text and "must be different streams" in text
    assert "window_minutes must be a whole number of minutes from 1 to 43200, not 0" in text
    assert "a fuzzy promise needs min_rate" in text and "docs/promises.md" in text
    assert problems(Promise("x_y_z", FORM_SUBMITTED, CONTACT_CREATED, 15, min_rate=0.5)) == [
        "min_rate is only for a fuzzy promise; set fuzzy=True or leave min_rate out"]
    assert "goes_in.event must say in words" in "; ".join(problems(Promise("x_y_z", Side("", "counted here", "a_b_c"), CONTACT_CREATED, 5)))
    assert problems("form_to_contact") == ["a promise must be a Promise(...), not str"]


def test_a_connector_with_a_bad_promise_is_refused_when_it_is_defined():
    with pytest.raises(PromiseError, match="the connector 'broken_crm': the promise 'contact_to_owner' is declared twice"):
        type("Broken", (MemoryCRM,), {"name": "broken_crm", "promises": (TYPES["contact_to_owner"], TYPES["contact_to_owner"])})
    with pytest.raises(PromiseError, match="window_minutes"):
        type("Broken", (MemoryCRM,), {"name": "broken_crm", "promises": (Promise("abc_def", FORM_SUBMITTED, CONTACT_CREATED, -1),)})


def test_the_hubspot_path_is_the_first_declared_set_of_promises():
    assert [p.name for p in crm.connectors()["hubspot"].promises] == ["contact_to_owner", "owner_to_reply"]
    assert [p.name for p in sources.available()["hubspot_forms"].promises] == ["form_to_contact"]
    assert [(p.name, p.window_minutes) for p in (*sources.available()["hubspot_forms"].promises,
                                                 *crm.connectors()["hubspot"].promises)] == [
        ("form_to_contact", 15), ("contact_to_owner", 30), ("owner_to_reply", 60)]          # the rules' default waits
    assert notify.available()["slack"].promises == ()                                       # no promise: unchanged


# ---------------------------------------------------------------- coverage: what could not be checked
from dexraflow import audit, audit_report, doctor                                    # noqa: E402
from dexraflow.capabilities import CRM_READS                                         # noqa: E402
from dexraflow.sources.hubspot_forms import HubSpotForms                             # noqa: E402
from dexraflow.sources.memory import MemorySource                                    # noqa: E402
from tests.conftest import NOW, OWNERS, ago                                          # noqa: E402

NOT_CHECKED = 'The no_replies connector does not expose "reply logged", so the promise "owner to reply" was not checked.'


class NoReplies(MemoryCRM):
    name = "no_replies"
    capabilities = frozenset(CRM_READS)          # cannot read logged replies


def test_a_side_no_tool_exposes_is_named_and_never_a_failure(world):
    world.crm = NoReplies(OWNERS, account_id="acct")
    world.lead("ada.example@example.com", 5 * 24 * 60, owner="11")
    r = audit.run_audit(world.crm, [world.source], world.storage, world.rules, days=30, now=NOW)
    cover = "\n".join(audit_report.coverage(r))
    assert NOT_CHECKED in cover and r["totals"]["leaked"] == 0                # not counted as a leak
    assert "cannot read logged replies" not in cover                          # the old hard-coded sentence is gone
    from dexraflow.promises import coverage
    assert coverage([MemoryCRM, MemorySource]) == []                          # everything exposed: nothing to say


def test_doctor_lists_sides_that_cannot_be_checked(monkeypatch):
    monkeypatch.setattr("dexraflow.crm.connectors", lambda: {"no_replies": NoReplies})
    f = doctor.Facts(crm="no_replies", rules={"actions": {}, "sources": ["memory"]}, slack=True)
    assert NOT_CHECKED in doctor.limits(f)


def test_the_spam_note_comes_from_the_hubspot_forms_connector(world):
    assert any("blocked as spam" in n for n in HubSpotForms.coverage_notes)
    world.lead("ada.example@example.com", 3 * 24 * 60)
    plain = audit_report.coverage(audit.run_audit(world.crm, [world.source], world.storage, world.rules, days=30, now=NOW))
    assert not any("spam" in line for line in plain)                          # the in-memory form tool says nothing of the kind
    with_hubspot = audit.collect(world.crm, [world.source, HubSpotForms()], world.storage,
                                 {**world.rules, "hubspot_form_ids": []}, days=30, now=NOW)
    assert any("blocked as spam" in n for n in with_hubspot["tool_notes"])
