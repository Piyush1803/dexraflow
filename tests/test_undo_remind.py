"""Undo for remind_owner: delete the reminder task while nobody has worked on it (#35)."""
import pytest

from dexraflow.crm.base import TaskWorkedOn
from dexraflow.engine import ActionError
from tests.test_hubspot import Response, crm


def remind(world):
    """One request with an owner and no reply after 70 minutes: a run reminds the owner."""
    world.rules["actions"].update(remind_owner="auto", escalate="off")
    world.lead("owned@example.com", 70, owner="11")
    world.run()
    (row,) = [r for r in world.storage.list_actions() if r["action"] == "remind_owner"]
    task_id = row["after_value"]["task_id"]
    assert row["status"] == "applied" and task_id in world.crm.tasks
    return row, task_id


def test_undo_deletes_the_task_and_says_so_without_touching_the_owner(world):
    row, task_id = remind(world)
    undone = world.engine().undo(row["id"])
    assert undone["status"] == "undone" and task_id not in world.crm.tasks
    assert world.crm.contact_by_email("owned@example.com")["owner_id"] == "11"
    (card,) = [c for c in world.cards if c and c["title"] == "Undone"]
    assert "the reminder task for *Riley Example* was deleted" in card["sentence"]
    assert "is back with" not in card["sentence"]


def test_an_undone_reminder_is_never_sent_again(world):
    row, _ = remind(world)
    world.engine().undo(row["id"])
    for _ in range(3):
        report = world.run()
        assert report["acted"] == []
    assert world.crm.tasks == {} and len(world.storage.list_actions()) == 1


def test_a_task_the_rep_worked_on_is_left_in_place(world):
    row, task_id = remind(world)
    world.crm.tasks[task_id]["status"] = "COMPLETED"
    with pytest.raises(ActionError, match="already worked on this reminder, so it was left in place"):
        world.engine().undo(row["id"])
    assert task_id in world.crm.tasks and world.storage.get_action(row["id"])["status"] == "applied"


def test_undo_goes_through_the_write_guard(world):
    row, task_id = remind(world)
    world.crm.writes_allowed = False
    with pytest.raises(ActionError, match="write refused"):
        world.engine().undo(row["id"])
    assert task_id in world.crm.tasks and world.storage.get_action(row["id"])["status"] == "applied"


def test_a_reminder_without_a_task_id_is_refused(world):
    row, task_id = remind(world)
    world.storage.update_action(row["id"], after_value={**row["after_value"], "task_id": None})
    with pytest.raises(ActionError, match="never confirmed"):
        world.engine().undo(row["id"])
    assert task_id in world.crm.tasks


def test_a_task_already_gone_counts_as_removed(world):
    row, task_id = remind(world)
    del world.crm.tasks[task_id]
    assert world.engine().undo(row["id"])["status"] == "undone"


# -- HubSpot ---------------------------------------------------------------------------
def test_hubspot_deletes_only_a_not_started_task():
    c, s = crm({("GET", "/objects/tasks/900"): Response(200, {"id": "900", "properties": {"hs_task_status": "NOT_STARTED"}}),
                ("DELETE", "/objects/tasks/900"): Response(204)})
    c.delete_task("900")
    assert ("DELETE", "/crm/v3/objects/tasks/900") in s.calls


@pytest.mark.parametrize("status", ["IN_PROGRESS", "COMPLETED", "WAITING", None])
def test_hubspot_leaves_a_worked_on_task_alone(status):
    c, s = crm({("GET", "/objects/tasks/900"): Response(200, {"id": "900", "properties": {"hs_task_status": status}})})
    with pytest.raises(TaskWorkedOn):
        c.delete_task("900")
    assert not [m for m, _ in s.calls if m == "DELETE"]


def test_hubspot_treats_a_missing_task_as_removed():
    c, s = crm()                                               # every task read answers 404
    c.delete_task("900")
    assert not [m for m, _ in s.calls if m == "DELETE"]


def test_hubspot_refuses_before_any_request_when_writes_are_off():
    c, s = crm(allowed=())
    with pytest.raises(Exception, match="ALLOWED_WRITE_PORTALS"):
        c.delete_task("900")
    assert s.calls == []
