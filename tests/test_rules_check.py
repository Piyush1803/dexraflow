"""The rules file is checked on load, and a mistake is reported with its line and field."""
from pathlib import Path

import pytest

from dexraflow.config import ConfigError, check_rules, load_rules
from dexraflow.rules_check import problems

ROOT = Path(__file__).resolve().parent.parent
ACTIONS = ["create_contact", "assign_owner", "remind_owner", "escalate"]
SOURCES = ["hubspot_forms", "webhook"]


def found(text):
    return [(p.line, p.field) for p in problems(text, ACTIONS, SOURCES)]


def test_the_shipped_rules_files_have_no_problems():
    assert check_rules(ROOT / "dexraflow" / "default_rules.yaml") == [] and check_rules(ROOT / "tests" / "data" / "default_rules.yaml") == []
    assert check_rules(ROOT / "does-not-exist.yaml") == [] and problems("") == []


def test_each_mistake_names_its_line_and_field():
    text = ("timezone: Mars/Olympus\n"            # 1
            "lookback_days: 0\n"                  # 2
            "# a comment\n"                       # 3
            "reply_window_minutes: soon\n"        # 4
            "grace_minutes_no_owner: -5\n"        # 5
            "business_hours_start: 19\n"          # 6
            "business_hours_end: 18\n"            # 7
            "rotation_owner_ids: 101\n"           # 8
            "sources: [hubspot_form]\n"           # 9
            "reply_windw_minutes: 30\n"           # 10
            "actions:\n"                          # 11
            "  escalate: sometimes\n"             # 12
            "  asign_owner: auto\n")              # 13
    assert found(text) == [(1, "timezone"), (2, "lookback_days"), (4, "reply_window_minutes"), (5, "grace_minutes_no_owner"),
                           (7, "business_hours_end"), (8, "rotation_owner_ids"), (9, "sources"), (10, "reply_windw_minutes"),
                           (12, "actions.escalate"), (13, "actions.asign_owner")]
    by_field = {p.field: p.message for p in problems(text, ACTIONS, SOURCES)}
    assert "Did you mean `reply_window_minutes`?" in by_field["reply_windw_minutes"]
    assert "Did you mean `assign_owner`?" in by_field["actions.asign_owner"]
    assert "Did you mean `hubspot_forms`?" in by_field["sources"]
    assert "not 'soon'" in by_field["reply_window_minutes"]


def test_yaml_that_cannot_be_read_names_the_line():
    (p,) = problems("timezone: UTC\nactions:\n  escalate: auto\n escalate: off\n")
    assert p.line == 4 and "indentation" in p.message
    (p,) = problems("- just\n- a list\n")
    assert p.line == 1 and "name: value" in p.message


def test_a_bare_off_is_still_a_mode():
    assert problems("actions:\n  escalate: off\n  assign_owner: \"off\"\n", ACTIONS, SOURCES) == []


def test_loading_a_wrong_file_is_refused_with_the_line(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("lookback_days: 7\nescalate_after_minutes: two hours\ntimezone: Nowhere/Land\n", encoding="utf-8")
    with pytest.raises(ConfigError) as e:
        load_rules(path)
    assert "line 2" in str(e.value) and "`escalate_after_minutes`" in str(e.value) and "and 1 more" in str(e.value)
    assert e.value.code == "DX101" and [p.line for p in e.value.problems] == [2, 3]
