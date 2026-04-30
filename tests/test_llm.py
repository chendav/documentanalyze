from __future__ import annotations

import sys
from types import SimpleNamespace

from src.config import load_settings
from src.llm import build_llm_client, override_llm_settings


def test_build_llm_client_disabled_by_default(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    settings = load_settings()
    client = build_llm_client(settings)

    assert client.configured is False
    assert client.provider in {"none", "disabled"}


def test_build_llm_client_supports_openai_when_api_key_present(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("ENABLE_LLM", "true")

    settings = load_settings()
    client = build_llm_client(settings)

    assert client.configured is True
    assert client.provider == "openai"
    assert client.model == "gpt-4o-mini"


def test_override_llm_settings_applies_runtime_overrides(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = load_settings()

    overridden = override_llm_settings(
        settings,
        provider="openai",
        model="gpt-4.1-mini",
        api_key="override-key",
        temperature=0.2,
    )

    assert overridden.llm_provider == "openai"
    assert overridden.llm_model == "gpt-4.1-mini"
    assert overridden.openai_api_key == "override-key"
    assert overridden.llm_temperature == 0.2


def test_openai_client_generate_uses_sdk(monkeypatch):
    captured: dict[str, object] = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured["kwargs"] = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client_kwargs"] = kwargs
            self.chat = FakeChat()

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("ENABLE_LLM", "true")

    settings = override_llm_settings(
        load_settings(),
        provider="openai",
        model="gpt-4o-mini",
        api_key="fake-key",
        base_url="https://example.test/v1",
        timeout_seconds=12,
    )
    client = build_llm_client(settings)
    response = client.generate(
        "Say hello",
        system_prompt="You are a JSON bot.",
        temperature=0.1,
        max_output_tokens=50,
    )

    assert response.content == '{"ok": true}'
    assert captured["client_kwargs"] == {
        "api_key": "fake-key",
        "base_url": "https://example.test/v1",
        "timeout": 12,
    }
    assert captured["kwargs"]["model"] == "gpt-4o-mini"
    assert captured["kwargs"]["temperature"] == 0.1
    assert captured["kwargs"]["max_tokens"] == 50
