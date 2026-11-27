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
