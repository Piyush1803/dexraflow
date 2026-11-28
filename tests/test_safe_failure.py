"""When something outside fails: skip, record, go on. Never leave the CRM half-changed."""
import time

import pytest

from dexraflow.crm.base import CRMError
from dexraflow.crm.memory import MemoryCRM
from dexraflow.engine import ActionError
from dexraflow.errors import DexraflowError
from dexraflow.lock import RunLock
from dexraflow.notify.slack import SlackNotifier
from dexraflow.sources.memory import MemorySource
from dexraflow.storage import StorageError
from tests.conftest import NOW, OWNERS


# ---------------------------------------------------------------- skip, record, continue
class FlakyCRM(MemoryCRM):
    """An in-memory CRM whose calls can be made to fail."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fail_lookup, self.fail_list, self.fail_write, self.ambiguous = set(), False, 0, False

    def contacts_created_between(self, since, until):
        if self.fail_list:
            raise self._err("DX501", "HubSpot could not be reached")
        return super().contacts_created_between(since, until)

    def contact_by_email(self, email):
        if email in self.fail_lookup:
            raise self._err("DX401", "HubSpot is limiting requests")
        return super().contact_by_email(email)

    def _err(self, code, text):
        e = CRMError(text)
        e.code, e.ambiguous = code, self.ambiguous
        return e

    def _guard(self, action):
        if self.fail_write:
            self.fail_write -= 1
            raise self._err("DX501", "HubSpot had a temporary failure")
        super()._guard(action)


@pytest.fixture
def flaky(world):
    world.crm = FlakyCRM(OWNERS, account_id="acct")
    return world


class BrokenSource(MemorySource):
    name = "broken_source"

    def fetch(self, since, until, ctx):
        raise CRMError("the form tool answered HTTP 500")


def test_a_failing_source_is_skipped_and_the_others_go_on(flaky):
    flaky.lead("ada.example@example.com", 45)
    engine = flaky.engine()
    engine.sources = [BrokenSource(), flaky.source]
    report = engine.run(NOW)
    assert [(i["kind"], i["name"]) for i in report["skipped_items"]] == [("lead source", "broken_source")]
    assert [r["email"] for r in report["acted"]] == ["ada.example@example.com"]            # the rest of the run happened


def test_a_lead_that_cannot_be_looked_up_is_never_taken_for_a_missing_contact(flaky):
    flaky.lead("ada.example@example.com", 300, contact=False)           # really has no contact
    flaky.lead("blake.sample@example.com", 300)                         # has one, but HubSpot will not say so
    flaky.crm.fail_list = True
    flaky.crm.fail_lookup = {"blake.sample@example.com"}
    report = flaky.run()
    assert sorted((i["kind"], i["name"], i["code"]) for i in report["skipped_items"]) == [
        ("contact list", "memory", "DX501"), ("lead", "blake.sample@example.com", "DX401")]
    assert [l["email"] for l in report["leads"]] == ["ada.example@example.com"]
    assert [(r["email"], r["action"]) for r in report["acted"]] == [("ada.example@example.com", "create_contact")]
    assert sum(1 for c in flaky.crm.contacts.values() if c["email"] == "blake.sample@example.com") == 1    # no duplicate was created
    summary = [t for t in flaky.said if t.startswith("Dexraflow skipped")]
    assert len(summary) == 1 and "2 item(s)" in summary[0] and "DX401 rate limit" in summary[0] and "@" not in summary[0]
    flaky.crm.fail_list, flaky.crm.fail_lookup = False, set()
    assert flaky.run()["skipped_items"] == []                           # the next run picks the lead up


# ---------------------------------------------------------------- failed actions
def test_a_failed_action_says_what_was_and_was_not_done_and_is_tried_again(flaky):
    cid = flaky.lead("ada.example@example.com", 45)
    flaky.crm.fail_write = 1
    (row,) = flaky.run()["acted"]
    assert row["status"] == "failed" and row["error_code"] == "DX501" and row["uncertain"] is False
    assert "Nothing was changed in the CRM. It is safe to try again." in row["note"] and "no message was sent" in row["note"]
    assert flaky.crm.contacts[cid]["owner_id"] is None and flaky.crm.writes == []
    report = flaky.run()                                                # the next run tries again, by itself
    assert [r["status"] for r in report["acted"]] == ["applied"] and flaky.crm.contacts[cid]["owner_id"] == "11"
    assert report["acted"][0]["tries"] == 2 and flaky.run()["acted"] == []


def test_a_failed_action_is_not_tried_forever(flaky):
    flaky.lead("ada.example@example.com", 45)
    flaky.crm.fail_write = 99
    for _ in range(8):
        report = flaky.run()
    (row,) = report["attention"]
    assert row["status"] == "failed" and row["tries"] == 5 and flaky.crm.writes == []


def test_a_task_that_may_have_been_created_is_not_created_again_without_a_person(flaky):
    cid = flaky.lead("ada.example@example.com", 90, owner="11")
    flaky.crm.fail_write, flaky.crm.ambiguous = 1, True
    (row,) = [r for r in flaky.run()["acted"] if r["action"] == "remind_owner"]
    assert row["status"] == "failed" and row["uncertain"] is True and "It is not known whether the change reached the CRM" in row["note"]
    report = flaky.run()                                                # later runs leave it alone and say so
    assert report["acted"] == [] and [r["id"] for r in report["attention"]] == [row["id"]] and flaky.crm.tasks == {}
    with pytest.raises(ActionError, match="--force"):
        flaky.engine().apply(row["id"])
    assert flaky.engine().apply(row["id"], force=True)["status"] == "applied"
    assert len(flaky.crm.tasks) == 1 and list(flaky.crm.tasks.values())[0]["contact_id"] == cid


def test_a_run_that_died_mid_action_leaves_a_record_and_does_not_repeat_the_task(flaky):
    flaky.lead("ada.example@example.com", 90, owner="11")
    flaky.rules["actions"] = {**flaky.rules["actions"], "remind_owner": "suggest"}
    (row,) = [r for r in flaky.run()["acted"] if r["action"] == "remind_owner"]
    flaky.storage.update_action(row["id"], status="applying")           # what a killed process leaves behind
    report = flaky.run()
    assert [r["status"] for r in report["attention"]] == ["applying"] and flaky.crm.tasks == {}
    with pytest.raises(ActionError, match="was interrupted"):
        flaky.engine().apply(row["id"])


def test_an_owner_change_that_was_interrupted_is_safe_to_retry_because_it_checks_first(flaky):
    cid = flaky.lead("ada.example@example.com", 45)
    flaky.rules["actions"] = {**flaky.rules["actions"], "assign_owner": "suggest"}
    (row,) = flaky.run()["acted"]
    flaky.crm.contacts[cid]["owner_id"] = "22"                          # the change did reach the CRM
    flaky.storage.update_action(row["id"], status="applying")
    assert flaky.engine().apply(row["id"])["status"] == "skipped" and flaky.crm.contacts[cid]["owner_id"] == "22"


# ---------------------------------------------------------------- idempotency
def test_running_twice_never_duplicates_a_contact_an_assignment_a_task_or_a_message(world):
    world.lead("no.contact@example.com", 300, contact=False)
    world.lead("no.owner@example.com", 300)
    world.lead("no.reply@example.com", 300, owner="11")
    done = []
    for _ in range(6):                                                  # until nothing is left to do
        acted = world.run()["acted"]
        done += acted
        if not acted:
            break
    assert {r["action"] for r in done} == {"create_contact", "assign_owner", "remind_owner", "escalate"}
    assert len({(r["lead_key"], r["check_name"]) for r in done}) == len(done)       # one action per lead and check, ever
    snapshot = (dict(world.crm.contacts), dict(world.crm.tasks), list(world.crm.writes), list(world.said), len(world.storage.list_actions()))
    for _ in range(3):
        again = world.run()
        assert again["acted"] == [] and again["attention"] == []
    assert (dict(world.crm.contacts), dict(world.crm.tasks), list(world.crm.writes), list(world.said), len(world.storage.list_actions())) == snapshot
    emails = [c["email"] for c in world.crm.contacts.values()]
    assert len(emails) == len(set(emails)) and len(world.crm.tasks) == sum(1 for r in done if r["action"] == "remind_owner")
    for row in world.storage.list_actions():                            # applying a finished action again changes nothing
        world.engine().apply(row["id"])
    assert list(world.crm.writes) == snapshot[2] and list(world.said) == snapshot[3]


# ---------------------------------------------------------------- storage, the lock, Slack
def test_if_storage_is_unavailable_the_run_stops_before_any_crm_call(world):
    world.lead("ada.example@example.com", 45)

    def broken():
        raise StorageError("The database cannot be read and written right now (disk I/O error)")
    world.storage.check = broken
    world.crm.contacts_created_between = lambda *a: pytest.fail("the CRM was read although storage is down")
    with pytest.raises(StorageError):
        world.run()
    assert world.crm.writes == [] and world.said == []


def test_if_storage_fails_just_before_a_write_the_crm_is_not_touched(world):
    cid = world.lead("ada.example@example.com", 45)
    real = world.storage.update_action

    def update(action_id, **data):
        if data.get("status") == "applying":
            raise StorageError("disk full")
        return real(action_id, **data)
    world.storage.update_action = update
    with pytest.raises(StorageError):
        world.run()
    assert world.crm.writes == [] and world.crm.contacts[cid]["owner_id"] is None


def test_a_lock_stops_a_second_run_on_the_same_storage(tmp_path, world):
    path = world.storage.lock_path()
    assert path.name == "t.db.lock"
    with RunLock(path):
        with pytest.raises(DexraflowError) as e:
            RunLock(path).acquire()
        assert e.value.code == "DX503" and "Another run is in progress" in str(e.value) and str(path) in str(e.value)
    assert not path.exists()
    with RunLock(path):                                                 # free again once the first run is done
        pass
    with pytest.raises(RuntimeError):
        with RunLock(path):
            raise RuntimeError("the run crashed")
    assert not path.exists()                                            # a crash still releases it


def test_a_lock_left_by_a_dead_run_is_taken_over(tmp_path):
    path = tmp_path / "t.db.lock"
    path.write_text('{"pid": 1, "started": 1000, "host": "somewhere-else"}', encoding="utf-8")       # very old
    with RunLock(path, stale_minutes=120):
        pass
    path.write_text('{"pid": 1, "started": %f, "host": "somewhere-else"}' % time.time(), encoding="utf-8")   # fresh
    with pytest.raises(DexraflowError):
        RunLock(path, stale_minutes=120).acquire()
    assert RunLock(None).acquire() is not None                          # storage that needs no lock


def test_if_slack_is_down_the_crm_action_still_runs_and_the_message_is_sent_next_run(world):
    cid = world.lead("ada.example@example.com", 45)
    up = {"slack": False}
    sent = []

    class Slack(SlackNotifier):
        def __init__(self):
            super().__init__("https://hooks.example.com/services/made-up", post=None)

        def send(self, text, card=None, to=None):
            if not up["slack"]:
                return False
            sent.append(text)
            return True

    def engine():
        e = world.engine()
        e.ctx.notifier = Slack()
        return e
    (row,) = engine().run(NOW)["acted"]
    assert row["status"] == "applied" and world.crm.contacts[cid]["owner_id"] == "11" and sent == []
    assert [m["key"] for m in world.storage.queued_messages()] == [f"{row['id']}:applied"]
    assert engine().run(NOW)["resent"] == 0 and len(world.storage.queued_messages()) == 1          # still down: kept, not doubled
    up["slack"] = True
    report = engine().run(NOW)
    assert report["resent"] == 1 and len(sent) == 1 and "Owner assigned" in sent[0] and world.storage.queued_messages() == []
    assert engine().run(NOW)["resent"] == 0 and len(sent) == 1                                     # delivered exactly once


def test_a_notifier_that_is_not_set_up_keeps_nothing_and_a_dry_run_sends_nothing(world):
    world.lead("ada.example@example.com", 45)
    e = world.engine()
    e.ctx.notifier = SlackNotifier("")
    assert e.run(NOW)["acted"][0]["status"] == "applied" and world.storage.queued_messages() == []
    world.storage.queue_message("9:applied", "kept from before", None)
    assert world.storage.queue_message("9:applied", "kept from before", None) is False
    assert world.run(dry_run=True)["resent"] == 0 and len(world.storage.queued_messages()) == 1 and "kept from before" not in world.said
