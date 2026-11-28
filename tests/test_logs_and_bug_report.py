"""The local log file and `dexraflow report-bug`: useful, and free of keys and of lead data."""
import logging
import re

from dexraflow import __version__, bugreport, logs
from dexraflow.storage import SqliteStorage

SECRET = "made-up-secret-value-0987654321"
HOOK = "https://hooks.slack.com/services/T00000000/B00000000/" + "z" * 24


def close_log():
    logs.setup(to_file=False)


def test_the_log_file_masks_keys_webhooks_and_emails_and_stays_off_the_screen(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DEXRAFLOW_LOG", str(tmp_path / "dexraflow.log"))
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", SECRET)
    logs.setup()
    log = logging.getLogger("dexraflow.engine")
    log.error("code=DX401 could not read ada.example@example.com with %s at %s", SECRET, HOOK)
    try:
        raise RuntimeError(f"Authorization: Bearer {SECRET}")
    except RuntimeError:
        log.exception("code=DX901 unexpected")
    close_log()
    text = (tmp_path / "dexraflow.log").read_text(encoding="utf-8")
    assert "code=DX401" in text and "Traceback" in text
    assert SECRET not in text and "z" * 24 not in text and "example.com" not in text and "<email>" in text
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""                     # nothing on the screen by default


def test_debug_puts_the_log_on_the_screen_still_masked(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DEXRAFLOW_LOG", "off")
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", SECRET)
    assert logs.setup(debug=True) is None
    logging.getLogger("dexraflow.hubspot").warning("calling with %s", SECRET)
    close_log()
    err = capsys.readouterr().err
    assert "calling with ***" in err and SECRET not in err and list(tmp_path.iterdir()) == []


def test_the_log_file_rotates(monkeypatch, tmp_path):
    monkeypatch.setenv("DEXRAFLOW_LOG", str(tmp_path / "dexraflow.log"))
    logs.setup()
    (handler,) = [h for h in logging.getLogger("dexraflow").handlers if hasattr(h, "maxBytes")]
    assert handler.maxBytes == 1_000_000 and handler.backupCount == 3 and handler.encoding == "utf-8"
    handler.maxBytes = 300
    for n in range(20):
        logging.getLogger("dexraflow").error("code=DX501 line %s %s", n, "x" * 40)
    close_log()
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names[0] == "dexraflow.log" and 2 <= len(names) <= 4          # the file and at most three old copies
    assert logs.recent_codes()[0][0] == "DX501"                          # read back across the rotated copies


def test_report_bug_is_safe_to_paste(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEXRAFLOW_LOG", "dexraflow.log")
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", SECRET)
    monkeypatch.setenv("HUBSPOT_PORTAL_ID", "424242")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", HOOK)
    (tmp_path / "rules.yaml").write_text("timezone: Europe/Berlin\nrotation_owner_ids: [987654, 876543]\nhubspot_form_ids: [form-abc-123]\n"
                                         "manager_slack_mention: \"<@U0SECRETID>\"\nactions:\n  assign_owner: auto\n", encoding="utf-8")
    storage = SqliteStorage(tmp_path / "dexraflow.db")
    storage.upsert_lead({"lead_key": "424242:ada.example@example.com", "email": "ada.example@example.com", "contact_id": "555001",
                         "owner_name": "Riley Example", "fields": {"company": "Example Co"}})
    storage.add_action({"lead_key": "424242:ada.example@example.com", "check_name": "no_owner", "email": "ada.example@example.com",
                        "contact_id": "555001", "action": "assign_owner", "status": "applied", "mode": "auto", "reason": "no owner"})
    storage.queue_message("1:applied", "Owner assigned. ada.example@example.com now belongs to Riley Example.")
    (tmp_path / "dexraflow.log").write_text("2026-11-27 10:00:00,000 ERROR dexraflow: code=DX401 type=rate_limit command=run\n"
                                            "2026-11-28 09:00:00,000 ERROR dexraflow.engine: code=DX401 skipped lead: CRMError\n"
                                            "2026-11-28 09:00:01,000 ERROR dexraflow: code=DX203 Slack webhook returned HTTP 404\n", encoding="utf-8")
    assert bugreport.run() == 0
    text = capsys.readouterr().out
    assert f"dexraflow: {__version__}" in text and "python:" in text and "system:" in text and "requests:" in text
    assert "HUBSPOT_ACCESS_TOKEN: set" in text and "ANTHROPIC_API_KEY: not set" in text
    assert "actions: assign_owner=auto" in text and "reps in the rotation: 2" in text and "HubSpot forms listed: 1" in text
    assert "leads followed: 1" in text and "actions by status: applied=1" in text and "messages waiting to be sent: 1" in text
    assert "DX401 (rate limit): The service is limiting requests. Seen 2 time(s), last on 2026-11-28." in text
    assert "DX203 (credentials)" in text
    for private in (SECRET, "z" * 24, "hooks.slack.com", "424242", "987654", "form-abc-123", "U0SECRETID", "555001",
                    "ada.example", "Riley", "Example Co", "@example.com"):
        assert private not in text, private
    assert not re.search(r"[\w.+-]+@[\w-]+\.\w+", text.replace("issues/new", ""))


def test_record_ids_from_request_addresses_never_reach_the_log_or_the_bug_report(monkeypatch, tmp_path, capsys):
    """A run where HubSpot fails on calls whose addresses hold a contact id: the id stays out of both."""
    import requests
    from dexraflow import cli
    from dexraflow.crm.hubspot import HubSpotCRM
    from dexraflow.engine import Context, Engine
    from dexraflow.notify import ConsoleNotifier
    from dexraflow.sources.memory import MemorySource
    from tests.conftest import NOW, ago
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEXRAFLOW_LOG", "dexraflow.log")
    monkeypatch.setattr("time.sleep", lambda s: None)
    logs.setup(debug=False)

    class Session:
        headers = {}

        def request(self, method, url, **kw):
            if "contacts/search" in url:
                return type("R", (), {"status_code": 200, "text": "x", "headers": {}, "json": lambda self: {"results": [
                    {"id": "555001", "properties": {"email": "ada.example@example.com", "createdate": ago(45).isoformat()}}]}})()
            if "/owners" in url:
                return type("R", (), {"status_code": 200, "text": "x", "headers": {}, "json": lambda self: {"results": []}})()
            raise requests.ConnectionError(f"HTTPSConnectionPool(host='api.hubapi.com', port=443): Max retries exceeded with url: {url}")
    crm = HubSpotCRM("made-up-token-000000", "424242", allowed_writes={"424242"}, session=Session())
    source = MemorySource()
    source.add("ada.example@example.com", ago(45))
    storage = SqliteStorage(tmp_path / "dexraflow.db")
    said = []
    engine = Engine(Context(crm, storage, ConsoleNotifier(said.append, prefix=""), {
        "lookback_days": 7, "grace_minutes_no_owner": 30, "reply_window_minutes": 60, "escalate_after_minutes": 120,
        "form_to_contact_minutes": 15, "rotation_owner_ids": ["11"], "fallback_owner_id": None, "timezone": "UTC",
        "actions": {"assign_owner": "auto"}, "business_hours_start": 9, "business_hours_end": 18}), [source])
    report = engine.run(NOW)                               # reading replies fails on /contacts/555001/associations/...
    assert report["skipped_items"] and report["skipped_items"][0]["reason"] == "Could not reach HubSpot at api.hubapi.com (the connection failed)"
    logging.getLogger("dexraflow.engine").warning("could not read owners: %s", "GET https://api.hubapi.com/crm/v3/objects/contacts/555001 -> HTTP 500")
    out = []
    engine.run = lambda dry_run=False: report
    assert cli.cmd_run(engine, False, out.append) == 3
    close_log()
    log_text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("dexraflow.log*"))
    assert "code=DX501" in log_text and "https://api.hubapi.com/..." in log_text
    assert bugreport.run() == 0
    bug_text = capsys.readouterr().out
    assert "DX501 (service unavailable)" in bug_text
    for text in (log_text, bug_text, "\n".join(said)):
        assert "555001" not in text and "contacts/" not in text and "ada.example" not in text and "HTTPSConnectionPool" not in text


def test_report_bug_works_on_an_empty_folder_and_makes_no_call(monkeypatch, tmp_path, capsys):
    import requests
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a network call was made")))
    assert bugreport.run(print) == 0
    text = capsys.readouterr().out
    assert "rules file: not found" in text and "database: not created yet" in text and "the log file is switched off" in text
    assert list(tmp_path.iterdir()) == []
