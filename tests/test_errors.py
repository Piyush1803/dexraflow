"""Errors a user can act on: a code, a type, what happened, the cause, the next step. Never a secret."""
import re
import sqlite3

import requests

from dexraflow import errors
from dexraflow.config import ConfigError
from dexraflow.crm.base import CRMError, MissingScope, WriteRefused
from dexraflow.crm.hubspot import HubSpotError
from dexraflow.engine import ActionError
from dexraflow.providers import MissingKey
from dexraflow.storage import StorageError

SECRET = "made-up-secret-value-1234567890"
HOOK = "https://hooks.slack.com/services/T00000000/B00000000/" + "x" * 24


def coded(code, text="it failed"):
    e = HubSpotError(text)
    e.code = code
    return e


def test_every_error_type_has_an_example_with_a_code_a_cause_and_a_next_step():
    examples = {
        errors.CONFIGURATION: ConfigError("rules.yaml, line 12, field `reply_window_minutes`: must be a whole number"),
        errors.CREDENTIALS: coded("DX201", "HubSpot rejected the access token (GET /crm/v3/owners -> HTTP 401)"),
        errors.PERMISSIONS: MissingScope("set_owner", ["crm.objects.contacts.write"]),
        errors.RATE_LIMIT: coded("DX401", "HubSpot is limiting requests"),
        errors.UNAVAILABLE: requests.ConnectionError("no route"),
        errors.BAD_DATA: coded("DX601", "GET /crm/v3/objects/contacts/1 -> HTTP 400"),
        errors.INTERNAL: KeyError("owner_id"),
    }
    assert set(examples) == set(errors.TYPES)
    for kind, exc in examples.items():
        told = errors.explain(exc)
        assert told.kind == kind and re.fullmatch(r"DX\d{3}", told.code)
        text = told.text()
        assert f"Error {told.code} ({kind})" in text and "Likely cause:" in text and "Next step:" in text
        assert f"TROUBLESHOOTING.md#{told.code.lower()}" in text


def test_known_exceptions_get_their_code_without_being_told():
    assert errors.code_of(WriteRefused("no")) == "DX302" and errors.code_of(MissingKey("no")) == "DX204"
    assert errors.code_of(StorageError("no")) == "DX502" and errors.code_of(sqlite3.OperationalError("locked")) == "DX502"
    assert errors.code_of(requests.ReadTimeout()) == "DX501" and errors.code_of(ActionError("no")) == "DX602"
    assert errors.code_of(CRMError("x")) == "DX901" and errors.code_of(ZeroDivisionError()) == "DX901"


def test_every_code_in_the_catalog_is_documented():
    from pathlib import Path
    doc = (Path(__file__).resolve().parent.parent / "TROUBLESHOOTING.md").read_text(encoding="utf-8")
    for code, (kind, *_rest) in errors.CATALOG.items():
        assert kind in errors.TYPES
        assert f'<a id="{code.lower()}"></a>' in doc, f"{code} has no anchor in TROUBLESHOOTING.md"


def test_secrets_are_masked_everywhere(monkeypatch):
    monkeypatch.setenv("HUBSPOT_ACCESS_TOKEN", SECRET)
    monkeypatch.setenv("SLACK_WEBHOOK_URL", HOOK)
    text = errors.mask(f"token {SECRET} at {HOOK} with Authorization: Bearer abcdef1234567890 and pat-na1-12345678-aaaa-bbbb")
    assert SECRET not in text and "x" * 24 not in text and "abcdef1234567890" not in text and "12345678-aaaa" not in text
    monkeypatch.delenv("SLACK_WEBHOOK_URL")
    assert errors.mask(f"posting to {HOOK} failed") == "posting to https://hooks.slack.com/services/*** failed"   # even when not in the environment
    assert errors.mask('{"tokenKey": "abcdefgh12345678"}') == '{"tokenKey": "***"}'
    assert errors.mask("ada.example@example.com wrote", emails=True) == "<email> wrote"


RAW = "HTTPSConnectionPool(host='api.hubapi.com', port=443): Max retries exceeded with url: /crm/v3/objects/contacts/555001 (Caused by NewConnectionError('<urllib3.connection.HTTPSConnection object at 0x10f3a1d50>: Failed to establish a new connection: [Errno 8] nodename nor servname provided'))"


def test_a_service_that_cannot_be_reached_is_said_in_plain_words():
    told = errors.explain(requests.ConnectionError(RAW))
    assert told.code == "DX501" and told.what == "Could not reach HubSpot at api.hubapi.com."
    plain = errors.render(requests.ConnectionError(RAW))
    for raw in ("HTTPSConnectionPool", "Max retries", "urllib3", "Errno", "555001", "0x10f3a1d50"):
        assert raw not in plain, raw                                     # no library text and no record id by default
    debug = errors.render(requests.ConnectionError(RAW), debug=True)
    assert debug.startswith("Error DX501 (service unavailable): Could not reach HubSpot at api.hubapi.com.")
    assert "HTTPSConnectionPool" in debug and "Max retries" in debug     # the raw text is there when asked for


def test_the_plain_sentence_names_the_service_when_it_can():
    slow = requests.ReadTimeout("HTTPSConnectionPool(host='hooks.slack.com', port=443): Read timed out. (read timeout=20)")
    assert errors.explain(slow).what == "Could not reach Slack at hooks.slack.com in time: no answer came back."
    other = requests.ConnectionError("HTTPSConnectionPool(host='leads.example.com', port=443): Max retries exceeded")
    assert errors.explain(other).what == "Could not reach the service at leads.example.com."
    assert errors.explain(requests.ConnectionError("Connection aborted.")).what == "Could not reach the service."
    with_request = requests.ConnectionError("boom")
    with_request.request = type("Req", (), {"url": "https://api.anthropic.com/v1/messages"})()
    assert errors.explain(with_request).what == "Could not reach the AI provider at api.anthropic.com."


def test_web_addresses_are_cut_to_the_server_for_the_log_and_the_bug_report():
    text = errors.mask("GET https://api.hubapi.com/crm/v3/objects/contacts/555001?properties=email failed; see https://example.com/", paths=True)
    assert text == "GET https://api.hubapi.com/... failed; see https://example.com/"
    assert "555001" in errors.mask("GET https://api.hubapi.com/crm/v3/objects/contacts/555001")      # the screen keeps it for --debug
