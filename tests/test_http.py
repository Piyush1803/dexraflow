"""Outside calls: a timeout on each, and retries that honour the service's own hint."""
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
import requests

from dexraflow import http
from dexraflow.crm.hubspot import HubSpotCRM, HubSpotError
from dexraflow.notify.slack import SlackNotifier
from dexraflow.testing import FakeHTTP


class R:
    def __init__(self, status=200, headers=None, body=None):
        self.status_code, self.headers, self._body, self.text = status, headers or {}, body or {}, "x"

    def json(self):
        return self._body


@pytest.fixture
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(time, "sleep", slept.append)
    return slept


def series(*answers):
    """A call that gives these answers (or raises these errors) one after another."""
    left = list(answers)

    def call():
        item = left.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    call.left = left
    return call


def test_a_rate_limit_is_retried_and_the_service_hint_is_honoured(waits):
    r = http.send(series(R(429, {"Retry-After": "7"}), R(429, {"Retry-After": "600"}), R(429), R(200)))
    assert r.status_code == 200 and waits == [7.0, http.MAX_WAIT, 4.0]       # the hint, the hint capped, then our own wait
    soon = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
    assert 25 < http.retry_after(R(429, {"Retry-After": soon})) <= 30        # a date works too
    assert http.retry_after(R(429, {"Retry-After": "soon"})) is None and http.retry_after(R(429)) is None


def test_it_gives_up_after_four_tries_and_hands_back_the_last_answer(waits):
    call = series(R(503), R(503), R(503), R(503), R(200))
    assert http.send(call).status_code == 503 and len(call.left) == 1 and waits == [1.0, 2.0, 4.0]


def test_no_answer_at_all_is_retried_then_reported(waits):
    assert http.send(series(requests.ConnectionError(), requests.ReadTimeout(), R(200))).status_code == 200
    with pytest.raises(http.Unreachable) as e:
        http.send(series(*[requests.ConnectionError()] * 4))
    assert not e.value.ambiguous and len(waits) == 2 + 3


def test_a_call_that_creates_something_is_repeated_only_when_it_surely_did_not_happen(waits):
    assert http.send(series(R(429), R(200)), repeatable=False).status_code == 200        # 429: HubSpot did nothing
    assert http.send(series(requests.ConnectTimeout(), R(200)), repeatable=False).status_code == 200   # never connected
    call = series(R(500), R(200))
    assert http.send(call, repeatable=False).status_code == 500 and len(call.left) == 1  # may have happened: not repeated
    with pytest.raises(http.Unreachable) as e:
        http.send(series(requests.ReadTimeout(), R(200)), repeatable=False)
    assert e.value.ambiguous


def test_every_outside_call_has_a_timeout(waits):
    seen = []

    class Session:
        headers = {}

        def request(self, method, url, **kw):
            seen.append(kw.get("timeout"))
            return R(200, body={"results": []})
    HubSpotCRM("made-up-token", "424242", session=Session()).owners()
    SlackNotifier("https://hooks.example.com/services/made-up", post=lambda url, **kw: (seen.append(kw.get("timeout")), R(200))[1]).send("hello")
    assert seen and all(t and t > 0 for t in seen)


def test_hubspot_errors_carry_a_code_and_say_whether_a_write_may_have_happened(waits):
    def crm(*answers):
        account = {"request": {"url": "/account-info/v3/details"}, "response": {"json": {"portalId": 424242}}}
        return HubSpotCRM("made-up-token", "424242", allowed_writes={"424242"}, session=FakeHTTP([account, *answers]))
    task = {"request": {"method": "POST", "url": "/crm/v3/objects/tasks"}}
    with pytest.raises(HubSpotError) as e:
        crm({**task, "response": {"status": 502}}).create_task("1", "7", "Reply")
    assert e.value.code == "DX501" and e.value.ambiguous                     # sent once, answer unknown, not repeated
    limited = {"request": {"method": "GET", "url": "/crm/v3/owners"}, "response": {"status": 429, "headers": {"Retry-After": "1"}}}
    with pytest.raises(HubSpotError) as e:
        HubSpotCRM("made-up-token", "424242", session=FakeHTTP([limited] * 4)).owners()
    assert e.value.code == "DX401" and not e.value.ambiguous and "made-up-token" not in str(e.value)
    assert str(e.value) == "HubSpot at api.hubapi.com is limiting requests and kept doing so after 4 tries"


def test_a_hubspot_error_message_never_holds_a_record_id(waits):
    class Down:
        headers = {}

        def request(self, method, url, **kw):
            raise requests.ConnectionError(f"HTTPSConnectionPool(host='api.hubapi.com', port=443): Max retries exceeded with url: {url}")
    with pytest.raises(HubSpotError) as e:
        HubSpotCRM("made-up-token", "424242", session=Down()).contact_by_id("555001")
    assert str(e.value) == "Could not reach HubSpot at api.hubapi.com (the connection failed)" and e.value.code == "DX501"
    assert e.value.detail == "GET https://api.hubapi.com/crm/v3/objects/contacts/555001"              # kept for --debug only
    from dexraflow import errors
    assert "555001" not in errors.render(e.value) and "HTTPSConnectionPool" not in errors.render(e.value)
    assert "Request: GET https://api.hubapi.com/crm/v3/objects/contacts/555001" in errors.render(e.value, debug=True)
    bad = FakeHTTP([{"request": {}, "response": {"status": 400}}])
    with pytest.raises(HubSpotError) as e:
        HubSpotCRM("made-up-token", "424242", session=bad).contact_by_id("555001")
    assert str(e.value) == "HubSpot answered HTTP 400 to a GET request" and "555001" in e.value.detail
    with pytest.raises(HubSpotError) as e:
        HubSpotCRM("made-up-token", "424242", session=FakeHTTP([{"request": {}, "response": {"status": 401}}])).owners()
    assert e.value.code == "DX201"


def test_slack_never_raises_and_remembers_why(waits):
    def down(url, **kw):
        raise requests.ConnectionError(f"cannot reach {url}")
    n = SlackNotifier("https://hooks.example.com/services/made-up-secret", post=down)
    assert n.send("hello") is False and n.last_error == "DX501" and n.ready()
    n = SlackNotifier("https://hooks.example.com/services/made-up-secret", post=lambda url, **kw: R(404))
    assert n.send("hello") is False and n.last_error == "DX203"
    assert not SlackNotifier("").ready()
