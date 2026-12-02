import pytest
import requests

from conftest import FakeResponse, FakeSession
from social_autopilot.llm import (
    AnthropicProvider,
    LLMError,
    OfflineProvider,
    OpenAIProvider,
    get_provider,
    safe_complete,
)


def test_auto_without_keys_is_offline():
    assert isinstance(get_provider("auto"), OfflineProvider)
    assert isinstance(get_provider(None), OfflineProvider)


def test_auto_prefers_anthropic(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k1")
    monkeypatch.setenv("OPENAI_API_KEY", "k2")
    assert isinstance(get_provider("auto"), AnthropicProvider)


def test_auto_uses_openai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k2")
    assert isinstance(get_provider("auto"), OpenAIProvider)


def test_named_provider_without_key_raises():
    with pytest.raises(LLMError):
        get_provider("anthropic")
    with pytest.raises(LLMError):
        get_provider("openai")


def test_unknown_provider():
    with pytest.raises(LLMError, match="unknown provider"):
        get_provider("palm")


def test_offline_returns_empty():
    assert OfflineProvider().complete("hi") == ""


def test_anthropic_request_shape():
    session = FakeSession(FakeResponse(payload={"content": [{"type": "text", "text": " hi "}]}))
    llm = AnthropicProvider(api_key="k", model="m", session=session)
    assert llm.complete("prompt", system="sys") == "hi"
    call = session.calls[0]
    assert call["url"].endswith("/v1/messages")
    assert call["headers"]["x-api-key"] == "k"
    assert call["json"]["system"] == "sys"
    assert call["json"]["model"] == "m"


def test_openai_request_shape():
    payload = {"choices": [{"message": {"content": "ok"}}]}
    session = FakeSession(FakeResponse(payload=payload))
    llm = OpenAIProvider(api_key="k", base_url="http://local/v1/", session=session)
    assert llm.complete("p", system="s") == "ok"
    call = session.calls[0]
    assert call["url"] == "http://local/v1/chat/completions"
    assert call["json"]["messages"][0] == {"role": "system", "content": "s"}


def test_openai_bad_shape():
    session = FakeSession(FakeResponse(payload={"nope": 1}))
    with pytest.raises(LLMError):
        OpenAIProvider(api_key="k", session=session).complete("p")


def test_provider_http_error_becomes_llm_error():
    session = FakeSession(FakeResponse(status_code=500, payload={}))
    with pytest.raises(LLMError):
        AnthropicProvider(api_key="k", session=session).complete("p")


def test_safe_complete_swallows_errors():
    session = FakeSession(exc=requests.ConnectionError("down"))
    llm = OpenAIProvider(api_key="k", session=session)
    assert safe_complete(llm, "p") == ""


def test_safe_complete_offline_short_circuits():
    assert safe_complete(OfflineProvider(), "p") == ""
