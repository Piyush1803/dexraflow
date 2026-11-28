"""The provider interface and the guard on the model input. No live API calls."""
import pytest

from dexraflow import ask as asklib
from dexraflow import providers


def test_the_guard_stops_a_payload_that_contains_an_email():
    with pytest.raises(asklib.AskError):
        asklib.assert_no_lead_data({"rules": {"note": "ask ada@example.com"}})


def test_anthropic_provider_request_shape(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    sent = {}

    class Block:
        type, text = "text", '{"status": "clarify", "message": "Which wait?", "changes": []}'

    class Response:
        stop_reason, content = "end_turn", [Block()]

    class Client:
        def __init__(self, api_key, **options):
            self.messages = self
            sent["client"] = options

        def create(self, **kw):
            sent.update(kw)
            return Response()
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setenv(providers.KEY_ENV, "test-key-not-real")
    monkeypatch.delenv(providers.MODEL_ENV, raising=False)
    p = providers.AnthropicProvider()
    assert p.propose("SYS", {"request": "x"}, asklib.output_schema())["status"] == "clarify"
    assert sent["model"] == providers.DEFAULT_MODEL and sent["messages"] == [{"role": "user", "content": '{"request": "x"}'}]
    assert sent["output_config"]["format"]["type"] == "json_schema" and "tools" not in sent
    assert sent["client"] == {"timeout": 120.0, "max_retries": 2}          # every AI call has an explicit timeout


def test_the_ai_timeout_can_be_changed_and_a_slow_answer_is_explained(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    assert providers.ai_timeout() == 120.0
    for value, expected in (("30", 30.0), ("soon", 120.0), ("1", 120.0), ("9000", 120.0)):
        monkeypatch.setenv(providers.TIMEOUT_ENV, value)
        assert providers.ai_timeout() == expected
    monkeypatch.setenv(providers.TIMEOUT_ENV, "30")
    made = {}

    class Client:
        def __init__(self, api_key, **options):
            made.update(options)
            self.messages = self

        def create(self, **kw):
            raise anthropic.APITimeoutError.__new__(anthropic.APITimeoutError)      # built without the SDK's HTTP library
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setenv(providers.KEY_ENV, "test-key-not-real")
    with pytest.raises(providers.ProviderError) as e:
        providers.AnthropicProvider().propose("SYS", {"request": "x"}, asklib.output_schema())
    assert made["timeout"] == 30.0 and e.value.code == "DX501"
    assert str(e.value) == "The AI provider did not answer within 30 seconds. Try again, or allow more time with DEXRAFLOW_AI_TIMEOUT."


def test_missing_key_explains_how_to_set_one(monkeypatch):
    monkeypatch.delenv(providers.KEY_ENV, raising=False)
    monkeypatch.delenv(providers.PROVIDER_ENV, raising=False)
    with pytest.raises(providers.MissingKey, match="ANTHROPIC_API_KEY="):
        providers.get_provider()
    monkeypatch.setenv(providers.PROVIDER_ENV, "made-up")
    with pytest.raises(providers.ProviderError, match="Unknown AI provider"):
        providers.get_provider()


def test_fake_provider_records_what_it_was_sent():
    p = providers.FakeProvider(lambda payload: {"echo": payload["request"]})
    assert p.propose("SYS", {"request": "x"}, {"type": "object"}) == {"echo": "x"} and p.calls[0]["system"] == "SYS"
