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
