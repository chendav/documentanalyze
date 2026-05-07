from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clear_real_llm_credentials(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
