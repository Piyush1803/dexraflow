"""The scorecard, from stored history."""
from datetime import timedelta

from dexraflow.scorecard import render, weekly
from tests.conftest import NOW, ago


def test_scorecard_numbers_and_text(world):
    a = world.lead("fast@example.com", 300, owner="11")
    world.crm.add_reply(a, "call", ago(280))
    world.lead("quiet@example.com", 200, owner="11")
    world.lead("caught@example.com", 45)
    world.lead("pending@example.com", 5, contact=False)
    world.rules["actions"]["escalate"] = "suggest"
    engine = world.engine()
    engine.run(NOW)
    c = weekly(world.storage, world.rules, NOW, describe=engine.describe)
    assert (c["received"], c["reached_crm"], c["reached_share"], c["answered_inside_n"], c["waiting_total"]) == (4, 3, "75%", 1, 3)
    assert c["median_reply"] == "20 min" and c["caught"] == 2 and dict(c["did"]) == {"assign_owner": 1, "remind_owner": 1}
    assert [p["email"] for p in c["pending"]] == ["quiet@example.com"]
    text = render(c)
    assert "Demo requests received        4" in text and "Waiting for your approval" in text and f"dexraflow apply {c['pending'][0]['id']}" in text
    assert "Riley Example" in text and "quiet@example.com" in text
    empty = weekly(world.storage, world.rules, NOW - timedelta(days=30))
    assert empty["received"] == 0 and "n/a" in render(empty)


def test_reached_the_crm_says_how_many_only_because_dexraflow_created_the_contact(world):
    world.lead("had.contact@example.com", 300, owner="11")
    world.lead("no.contact@example.com", 300, contact=False)
    world.lead("too.new@example.com", 5, contact=False)                    # not stuck yet: still has no contact
    world.run()
    c = weekly(world.storage, world.rules, NOW)
    assert (c["received"], c["reached_crm"], c["created_by_dexraflow"]) == (3, 2, 1)
    assert "Reached the CRM               2 (67%; 1 created by Dexraflow)" in render(c)
    world.rules["actions"] = {k: "off" for k in world.rules["actions"]}
    assert "0 created by Dexraflow" in render(weekly(world.storage, world.rules, NOW - timedelta(days=30)))


def test_caught_adds_up_with_the_list_of_what_was_done_and_undone_still_counts(world):
    world.rules["actions"]["escalate"] = "suggest"
    world.lead("no.owner@example.com", 45)                                 # 1 action: assign owner
    world.lead("no.reply@example.com", 300, owner="11")                    # 2 actions: remind (done), escalate (waiting)
    engine = world.engine()
    acted = engine.run(NOW)["acted"]
    assigned = next(r for r in acted if r["action"] == "assign_owner")
    c = weekly(world.storage, world.rules, NOW, describe=engine.describe)
    assert (c["caught"], c["actions_done"], c["actions_undone"], c["actions_waiting"]) == (2, 2, 0, 1)
    assert sum(n for _, n in c["did"]) == c["actions_done"]                # the list adds up to the total
    assert "Caught by Dexraflow           2 requests: 2 actions done and 1 waiting for approval (a request can have more than one)" in render(c)
    engine.undo(assigned["id"])
    c = weekly(world.storage, world.rules, NOW, describe=engine.describe)
    assert (c["caught"], c["actions_done"], c["actions_undone"]) == (2, 2, 1)       # undone: still caught, still counted as done
    assert dict(c["did"]) == {"assign_owner": 1, "remind_owner": 1}
    text = render(c)
    assert "What Dexraflow did (actions; an undone action still counts as done)" in text
    assert "  total                        2 (of these, 1 undone afterwards)" in text
    engine.apply(c["pending"][0]["id"])                                    # the waiting one is approved: now three done, none waiting
    c = weekly(world.storage, world.rules, NOW)
    assert (c["caught"], c["actions_done"], c["actions_waiting"]) == (2, 3, 0) and sum(n for _, n in c["did"]) == 3
    assert "Caught by Dexraflow           2 requests: 3 actions done (a request can have more than one)" in render(c)
    earlier = weekly(world.storage, world.rules, NOW - timedelta(days=30))            # a period with none of these requests in it
    text = render(earlier)
    assert (earlier["received"], earlier["caught"], earlier["actions_done"], earlier["did"]) == (0, 0, 0, [])
    assert "Caught by Dexraflow           0 requests" in text and "What Dexraflow did" not in text
    assert "Not counted above: actions in this period on 2 older requests, received before the last 7 days." in text
