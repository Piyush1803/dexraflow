"""`dexraflow rules init`, and one message for a missing rules file in suggest, ask and doctor."""
import pytest

from dexraflow import cli, doctor
from dexraflow.config import CREATE_RULES, DEFAULT_RULES_FILE, load_rules

MISSING = "No rules.yaml here. Create one with `dexraflow rules init`, or copy rules.yaml from the repository."


def test_rules_init_writes_the_packaged_default_and_never_overwrites(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["rules", "init"]) == 0
    written = (tmp_path / "rules.yaml").read_text(encoding="utf-8")
    assert written == DEFAULT_RULES_FILE.read_text(encoding="utf-8")
    assert set(load_rules(tmp_path / "rules.yaml")["actions"].values()) == {"off"}       # every action off
    out = capsys.readouterr().out
    assert "Wrote rules.yaml to this folder. Every action in it is off" in out and "Next: dexraflow doctor" in out
    (tmp_path / "rules.yaml").write_text("timezone: Europe/Berlin\n", encoding="utf-8")   # the user's own rules
    assert cli.main(["rules", "init"]) == 1
    assert "rules.yaml is already here, so it was left as it is. Nothing was written." in capsys.readouterr().out
    assert (tmp_path / "rules.yaml").read_text(encoding="utf-8") == "timezone: Europe/Berlin\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["rules.yaml"]


@pytest.mark.parametrize("argv", [["suggest"], ["ask", "remind reps sooner"]])
def test_suggest_and_ask_say_how_to_get_a_rules_file(monkeypatch, tmp_path, capsys, argv):
    monkeypatch.chdir(tmp_path)
    assert cli.main(argv) == 1
    assert capsys.readouterr().out.strip() == MISSING
    assert list(tmp_path.iterdir()) == []


def test_a_rules_file_elsewhere_is_named(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEXRAFLOW_RULES", str(tmp_path / "config" / "my-rules.yaml"))
    assert cli.main(["suggest"]) == 1
    assert capsys.readouterr().out.strip() == f"No rules file at {tmp_path / 'config' / 'my-rules.yaml'}. {CREATE_RULES}"


def test_doctor_uses_the_same_wording(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    facts = doctor.Facts()
    doctor.check_rules_file(facts)
    (line,) = facts.lines
    assert line.status == doctor.WARN
    assert line.text == "No rules.yaml here. The built-in defaults are used, so every action is off."
    assert line.fix == CREATE_RULES
