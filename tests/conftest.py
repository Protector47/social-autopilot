from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests
import yaml

from social_autopilot.config import parse_config
from social_autopilot.llm import LLMProvider
from social_autopilot.templates import EXAMPLE_CONFIG

ROOT = Path(__file__).resolve().parent.parent
ENV_KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "X_USER_ACCESS_TOKEN",
    "LINKEDIN_ACCESS_TOKEN",
    "LINKEDIN_AUTHOR_URN",
)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """No real credentials and no real network in any test."""
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)

    def blocked(*args, **kwargs):
        raise AssertionError("tests must not make network calls")

    monkeypatch.setattr(requests.Session, "request", blocked)
    monkeypatch.setattr(requests, "post", blocked)


@pytest.fixture
def raw_config() -> dict:
    return yaml.safe_load(EXAMPLE_CONFIG)


@pytest.fixture
def config(raw_config, tmp_path):
    raw_config["analytics"] = {"csv": str(ROOT / "examples" / "engagement.csv")}
    return parse_config(raw_config, base_dir=tmp_path)


@pytest.fixture
def config_file(tmp_path) -> Path:
    path = tmp_path / "social-autopilot.yaml"
    path.write_text(EXAMPLE_CONFIG, encoding="utf-8")
    return path


@pytest.fixture
def engagement_csv() -> Path:
    return ROOT / "examples" / "engagement.csv"


class FakeLLM(LLMProvider):
    """Returns queued responses in order, or a router function's output."""

    name = "fake"
    is_offline = False

    def __init__(self, responses=None, router=None):
        self.responses = list(responses or [])
        self.router = router
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, system: str = "", max_tokens: int = 1500) -> str:
        self.prompts.append(prompt)
        if self.router is not None:
            return self.router(prompt)
        if self.responses:
            value = self.responses.pop(0)
            if isinstance(value, Exception):
                raise value
            return value if isinstance(value, str) else json.dumps(value)
        return ""


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeSession:
    def __init__(self, response=None, exc=None):
        self.response = response or FakeResponse()
        self.exc = exc
        self.calls: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        if self.exc:
            raise self.exc
        return self.response


@pytest.fixture
def fake_llm():
    return FakeLLM
