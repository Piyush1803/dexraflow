"""Suggest: patterns found in synthetic history with plain code. No AI, no key."""
from datetime import datetime, timedelta, timezone

from dexraflow.config import load_rules
from dexraflow import cli
from dexraflow.suggest import find_proposals, format_proposal
from tests.conftest import OWNERS
from tests.test_rules import TEXT

MONDAY = datetime(2026, 11, 16, 14, 0, tzinfo=timezone.utc)


def lead(i, start, owner="11", reply_after=None):
    return {"lead_key": f"acct:l{i}@example.com", "account_id": "acct", "email": f"l{i}@example.com", "owner_id": owner,
            "owner_name": OWNERS.get(owner), "contact_id": str(i), "source": "Demo request form", "started_at": start.isoformat(),
            "owner_assigned_at": (start + timedelta(minutes=2)).isoformat() if owner else None,
            "replied_at": (start + timedelta(minutes=reply_after)).isoformat() if reply_after is not None else None}


def history(base=MONDAY):
    leads = [lead(i, base + timedelta(days=i % 5, minutes=i), owner=("11", "22")[i % 2], reply_after=20 if i % 8 else 200) for i in range(40)]
    saturday = base + timedelta(days=5)
    return leads + [lead(100 + i, saturday + timedelta(minutes=30 * i), owner="33" if i < 3 else "11", reply_after=15 if i < 3 else None) for i in range(8)]


def test_slow_weekends_become_a_proposal_with_evidence(tmp_path):
    p = tmp_path / "rules.yaml"
    p.write_text(TEXT)
    (found,) = [x for x in find_proposals(history(), [], load_rules(p), OWNERS) if x["kind"] == "slow_weekends"]
    assert found["changes"] == [{"path": "weekend_owner_id", "from": None, "to": "33"}] and "Jo Placeholder" in found["title"]
    assert found["evidence"] == ["At the weekend: 3 of 8 answered inside 60 minutes (38%).", "All other times: 35 of 40 (88%).",
                                 "Why Jo Placeholder: answered 3 of 3 of these on time (100%). "
                                 "The next best: Riley Example answered 0 of 5 of these on time (0%)."]
    assert find_proposals(history()[:4], [], load_rules(p), OWNERS) == []           # too little history


def weekend(owners_and_replies):
    """Forty quick weekday leads, then weekend leads as [(owner, reply after minutes or None)]."""
    leads = [lead(i, MONDAY + timedelta(days=i % 5, minutes=i), owner=("11", "22")[i % 2], reply_after=20) for i in range(40)]
    saturday = MONDAY + timedelta(days=5)
    return leads + [lead(100 + i, saturday + timedelta(minutes=30 * i), owner=o, reply_after=r) for i, (o, r) in enumerate(owners_and_replies)]


def rules_file(tmp_path, fallback=None):
    p = tmp_path / "rules.yaml"
    p.write_text(TEXT.replace("fallback_owner_id: null", f'fallback_owner_id: "{fallback}"') if fallback else TEXT)
    return p


def test_a_named_owner_comes_with_the_reason_and_the_numbers(tmp_path):
    p = rules_file(tmp_path)
    (found,) = find_proposals(weekend([("33", 10), ("33", 10), ("33", None), ("11", None), ("11", None), ("22", None), ("22", 30), ("11", None)]),
                              [], load_rules(p), OWNERS)
    assert found["changes"][0]["to"] == "33" and "pick" not in found
    assert found["evidence"][-1] == ("Why Jo Placeholder: answered 2 of 3 of these on time (67%). "
                                     "The next best: Sam Sample answered 1 of 2 of these on time (50%).")
    assert "Why Jo Placeholder: answered 2 of 3" in format_proposal(found, OWNERS)


def test_with_no_clear_reason_the_owner_is_left_for_the_user(tmp_path):
    p = rules_file(tmp_path, fallback="33")                # a fallback owner is not a reason to name them
    cases = {
        "Two reps are level: Sam Sample answered 1 of 2 of these on time (50%), and Riley Example answered 1 of 2 of these on time (50%).":
            [("11", 10), ("11", None), ("22", 10), ("22", None), (None, None), (None, None), (None, None), (None, None), (None, None)],
        "No rep has handled at least two of these leads, so there is nothing to compare.":
            [("11", None), ("22", None), (None, None), (None, None), (None, None), (None, None)],
        "No rep does better on these leads than the group as a whole. The best: Riley Example answered 0 of 6 of these on time (0%).":
            [("11", None)] * 6,
    }
    for why, replies in cases.items():
        (found,) = find_proposals(weekend(replies), [], load_rules(p), OWNERS)
        assert found["changes"] == [] and found["pick"] == {"path": "weekend_owner_id", "from": None}, why
        assert found["title"] == "Leads that arrive at the weekend wait much longer. Pick a rep for them."
        assert found["evidence"][-1] == why
        assert all(name not in found["title"] for name in OWNERS.values())
    text = format_proposal(found, OWNERS)
    assert "change: weekend_owner_id: empty -> (you choose)" in text and f"dexraflow suggest apply {found['id']} <owner>" in text


def test_applying_an_open_proposal_needs_the_users_pick(world, monkeypatch):
    from dexraflow import suggest
    world.rules_path.write_text(TEXT)
    open_one = {"id": "abc123", "kind": "slow_weekends", "title": "Leads that arrive at the weekend wait much longer. Pick a rep for them.",
                "evidence": ["At the weekend: 0 of 6 answered inside 60 minutes (0%)."], "changes": [],
                "pick": {"path": "weekend_owner_id", "from": None}}
    monkeypatch.setattr(cli, "find_proposals", lambda *a, **k: [open_one])
    out = []
    run = lambda *argv: cli.cmd_suggest(list(argv), world.storage, OWNERS, world.rules_path, out.append,   # noqa: E731
                                        confirm=lambda prompt: "y")
    assert run("apply", "abc123") == 1 and "This proposal leaves the rep to you." in out
    assert "Jo Placeholder (33)" in out[-1] and load_rules(world.rules_path)["weekend_owner_id"] is None      # nothing was written
    assert run("apply", "abc123", "Nobody", "Known") == 1 and "'Nobody Known' is not one of your reps." in out
    out.clear()
    assert run("apply", "abc123", "jo", "placeholder") == 0                 # by name, or by id
    assert load_rules(world.rules_path)["weekend_owner_id"] == "33" and "Applied as change 1" in out[-1]
    assert suggest.with_owner(open_one, "22")["changes"] == [{"path": "weekend_owner_id", "from": None, "to": "22"}]
