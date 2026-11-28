"""Tag the rep in Slack: the optional slack_user_ids mapping, the messages that use it, its
checks, and the guard that keeps Slack ids away from any AI model. Fakes only: no real Slack
or HubSpot call."""
import json
import re

import pytest

from dexraflow import cli, doctor, owners, rulesfile
from dexraflow.ask import AskError, assert_no_lead_data
from dexraflow.config import ConfigError, load_rules
from dexraflow.notify.slack import SlackNotifier
from dexraflow.providers import FakeProvider
from dexraflow.rules_check import problems
from tests.conftest import OWNERS
from tests.test_ask import change
from tests.test_owners import ACTIVE, RULES, answers, hubspot
from tests.test_rules import TEXT

RILEY, SAM = "U0AAA1111", "W0BBB2222"


def mapped(world, ids):
    world.rules["slack_user_ids"] = ids
    return world


# ---------------------------------------------------------------- the messages
def test_assigning_a_rep_tags_them(world):
    mapped(world, {"11": RILEY})
    world.lead("new@example.com", 45)
    world.run()
    (said,) = [s for s in world.said if "Owner assigned" in s]
    assert said.startswith(f"<@{RILEY}> Owner assigned.") and "*Riley Example*" in said
    (card,) = [c for c in world.cards if c and c["title"] == "Owner assigned"]
    assert card["mention"] == f"<@{RILEY}>"


def test_a_reminder_and_a_reassignment_tag_the_rep(world):
    mapped(world, {"11": RILEY, "22": SAM})
    world.lead("late@example.com", 200, owner="11")              # owned, no reply after 60 and 120 minutes
    world.run()
    reminded = [s for s in world.said if s.startswith(f"<@{RILEY}> Reminder sent.")]
    reassigned = [s for s in world.said if s.startswith(f"<@{SAM}> Escalated and reassigned.")]
    assert reminded and reassigned


def test_without_a_mapping_the_message_is_exactly_as_before(world):
    world.lead("new@example.com", 45)
    world.run()
    (said,) = [s for s in world.said if "Owner assigned" in s]
    assert said.startswith("Owner assigned.") and "<@" not in said and "*Riley Example*" in said
    assert all("mention" not in (c or {}) for c in world.cards)


def test_a_rep_missing_from_the_mapping_falls_back_to_the_name(world):
    mapped(world, {"22": SAM})                                   # Riley is not mapped
    world.lead("new@example.com", 45)
    world.run()
    (said,) = [s for s in world.said if "Owner assigned" in s]
    assert said.startswith("Owner assigned.") and "*Riley Example*" in said


def test_nobody_is_tagged_before_an_approval(world):
    mapped(world, {"11": RILEY})
    world.rules["actions"]["assign_owner"] = "suggest"
    world.lead("new@example.com", 45)
    world.run()
    assert not any("<@" in s for s in world.said if "assign an owner" in s)


def test_slack_gets_the_mention_outside_the_card_so_the_rep_is_alerted():
    sent = []

    class Reply:
        status_code = 200
    hook = SlackNotifier("https://hooks.slack.com/services/T0/B0/made-up", post=lambda url, **kw: sent.append(kw["json"]) or Reply())
    card = {"title": "Owner assigned", "sentence": "x", "facts": [], "colour": "fixed"}
    hook.send("Owner assigned. x", card)
    hook.send(f"<@{RILEY}> Owner assigned. x", {**card, "mention": f"<@{RILEY}>"})
    assert "text" not in sent[0]                                  # unchanged without a mapping
    assert sent[1]["text"] == f"<@{RILEY}> Owner assigned" and sent[1]["attachments"]


# ---------------------------------------------------------------- the mapping in rules.yaml
def test_a_valid_mapping_loads(tmp_path):
    p = tmp_path / "rules.yaml"
    p.write_text(f'slack_user_ids:\n  "101": {RILEY}\n  102: {SAM}\n', encoding="utf-8")
    assert load_rules(p)["slack_user_ids"] == {"101": RILEY, "102": SAM}
    p.write_text("timezone: UTC\n", encoding="utf-8")
    assert load_rules(p)["slack_user_ids"] == {}


@pytest.mark.parametrize("bad", ["u0123abcd", "@U0123ABCD", "<@U0123ABCD>", "C0123ABCD", "U", "U0123-ABCD", "123"])
def test_an_invalid_slack_user_id_is_rejected_naming_the_line(tmp_path, bad):
    text = f'timezone: UTC\nslack_user_ids:\n  "101": {RILEY}\n  "102": "{bad}"\n'
    found = problems(text)
    assert [(p.line, p.field) for p in found] == [(4, "slack_user_ids.102")]
    assert "is not a Slack user id" in found[0].message and "U0123ABCD" in found[0].message
    p = tmp_path / "rules.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="line 4"):
        load_rules(p)


def test_the_mapping_must_be_a_list_of_pairs():
    (found,) = problems("slack_user_ids: [U0123ABCD]\n")
    assert found.line == 1 and found.field == "slack_user_ids"


# ---------------------------------------------------------------- the setup check
def test_doctor_warns_about_unmapped_reps_only_with_slack_and_only_as_a_warning(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "rules.yaml").write_text(f'rotation_owner_ids: [101, 102]\nslack_user_ids:\n  "101": {RILEY}\n',
                                         encoding="utf-8")
    facts = doctor.examine(network=False)
    assert not [x for x in facts.lines if x.name == "Slack mentions"]      # no Slack: nothing to say
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T0/B0/made-up")
    facts = doctor.examine(network=False)
    (line,) = [x for x in facts.lines if x.name == "Slack mentions"]
    assert line.status == doctor.WARN and "1 rep in rotation_owner_ids has no Slack user id (102)" in line.text
    assert "dexraflow owners pick" in line.fix and "slack_user_ids" in line.fix
    (tmp_path / "rules.yaml").write_text(f'rotation_owner_ids: [101]\nslack_user_ids:\n  "101": {RILEY}\n', encoding="utf-8")
    (line,) = [x for x in doctor.examine(network=False).lines if x.name == "Slack mentions"]
    assert line.status == doctor.PASS


# ---------------------------------------------------------------- filling it in
def test_owners_pick_adds_slack_ids_one_rep_at_a_time_and_keeps_every_other_line(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "rules.yaml"
    path.write_text(RULES.replace("timezone: Europe/Berlin   # our team\n",
                                  'timezone: Europe/Berlin   # our team\nmanager_slack_mention: ""  # the boss\n'), encoding="utf-8")
    before = path.read_text(encoding="utf-8")
    crm, _ = hubspot(ACTIVE)
    out = []
    # reps 1 and 2 (Jo, Riley), yes to the rotation, yes to Slack ids: Jo skipped, a typo, then Riley's id, then yes
    owners.pick_and_write(crm, path, ask=answers("1,2", "y", "y", "", "not-an-id", RILEY.lower(), "y"), out=out.append)
    text = path.read_text(encoding="utf-8")
    assert text == before.replace("rotation_owner_ids: []            # reps who take new leads in turn\n",
                                  'rotation_owner_ids:\n  - "103"\n  - "101"\n') \
                         .replace('manager_slack_mention: ""  # the boss\n',
                                  f'manager_slack_mention: ""  # the boss\nslack_user_ids:\n  "101": {RILEY}\n')
    shown = "\n".join(out)
    assert "That is not a Slack user id" in shown and f"+  \"101\": {RILEY}" in shown          # the diff came first
    assert [e["by"] for e in rulesfile.history(path)] == ["owners", "owners"]
    rulesfile.undo(path)                                               # undo works as for every rules change
    assert "slack_user_ids" not in path.read_text(encoding="utf-8").replace("slack_user_ids: {}", "")


def test_the_owners_command_shows_the_slack_column_once_anyone_is_mapped(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    crm, _ = hubspot(ACTIVE)
    out = []
    cli.cmd_owners("list", crm=crm, out=out.append)
    assert "Slack" not in out[2]
    (tmp_path / "rules.yaml").write_text(f'slack_user_ids:\n  "101": {RILEY}\n', encoding="utf-8")
    out = []
    cli.cmd_owners("list", crm=crm, out=out.append)
    assert out[2].rstrip().endswith("Slack")
    assert next(l for l in out if " 101 " in l).rstrip().endswith(RILEY)
    assert next(l for l in out if " 102 " in l).rstrip().endswith("-")


# ---------------------------------------------------------------- never to an AI model
def test_slack_ids_never_reach_an_ai_model(tmp_path):
    p = tmp_path / "rules.yaml"
    p.write_text(TEXT + f'manager_slack_mention: "<@{SAM}>"\nslack_user_ids:\n  "11": {RILEY}\n  "22": {SAM}\n',
                 encoding="utf-8")
    provider = FakeProvider(change(("reply_window_minutes", 30)))
    code = cli.cmd_ask(["remind", "reps", "after", "30", "minutes"], provider_factory=lambda: provider, owners=OWNERS,
                       path=p, confirm=lambda prompt: "n", out=lambda line: None)
    assert code == 1 and provider.calls                                # the model was asked; nothing was applied
    for call in provider.calls:
        sent = json.dumps(call)
        assert RILEY not in sent and SAM not in sent and not re.search(r"<@[UW][A-Z0-9]+>", sent), \
            "a Slack user id was in a payload sent to an AI model"
        assert "Riley Example" in sent                                 # display names are still allowed


def test_the_last_guard_stops_a_payload_with_a_slack_id():
    with pytest.raises(AskError, match="Slack user id"):
        assert_no_lead_data({"rules": {"note": f"tell <@{RILEY}>"}})
    with pytest.raises(AskError, match="Slack user id"):
        assert_no_lead_data({"rules": {"x": RILEY}}, slack_ids=[RILEY])
    assert_no_lead_data({"rules": {"x": "Riley Example"}}, slack_ids=[RILEY]) is None
