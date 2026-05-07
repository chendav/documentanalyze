from __future__ import annotations

import sys
from types import SimpleNamespace

from src.config import load_settings
from src.extraction.llm_extractor import LLMCandidateExtractor
from src.llm import build_llm_client, override_llm_settings
from src.models import Block


def test_build_llm_client_defaults_to_openai_but_requires_api_key(monkeypatch):
    monkeypatch.delenv("ENABLE_LLM", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    settings = load_settings()
    client = build_llm_client(settings)

    assert settings.enable_llm is True
    assert settings.llm_provider == "openai"
    assert client.configured is False
    assert client.provider == "openai"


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


def test_llm_extractor_tolerates_common_response_variants():
    class FakeClient:
        configured = True

        def generate(self, *args, **kwargs):
            return SimpleNamespace(
                model="fake-model",
                content=(
                    '{"financial_facts":[{"metric_code_guess":"revenue","raw_value":"$120,000",'
                    '"raw_unit":"USD","period":"Q4 2025"}],'
                    '"events":[{"event_type":"guidance","summary":"Raised outlook","event_time":"March 2026"}]}'
                ),
            )

    block = Block(
        block_id="block_1",
        doc_id="doc_1",
        block_type="paragraph",
        block_index=0,
        raw_content="Revenue was $120,000. Outlook improved.",
        ingestion_time="2026-05-07T00:00:00Z",
        version=1,
    )
    extractor = LLMCandidateExtractor(FakeClient(), extractor_version="test")

    facts, events = extractor.extract_block(
        doc_metadata={"doc_id": "doc_1", "filing_type": "quarterly_report", "entity_hint": "Acme"},
        block=block,
        memory_context={},
        allowed_metric_codes=["revenue"],
    )

    assert facts[0].value == 120000.0
    assert facts[0].unit == "USD"
    assert events[0].event_time is None
