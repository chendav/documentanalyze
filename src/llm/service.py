from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from src.config import Settings


@dataclass(slots=True)
class LLMResponse:
    provider: str
    model: str
    content: str


@dataclass(slots=True)
class DisabledLLMClient:
    provider: str
    model: str
    reason: str

    @property
    def configured(self) -> bool:
        return False

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        raise RuntimeError(self.reason)


@dataclass(slots=True)
class OpenAILLMClient:
    model: str
    api_key: str
    base_url: str | None = None
    timeout_seconds: float = 60.0
    provider: str = "openai"

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model)

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        from openai import OpenAI

        client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url or None,
            timeout=self.timeout_seconds,
        )
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        request_kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        if temperature is not None:
            request_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            request_kwargs["max_tokens"] = max_output_tokens

        response = client.chat.completions.create(**request_kwargs)
        content = response.choices[0].message.content or ""
        return LLMResponse(provider=self.provider, model=self.model, content=content)


LLMClient = DisabledLLMClient | OpenAILLMClient


def build_llm_client(settings: Settings) -> LLMClient:
    if not settings.enable_llm:
        return DisabledLLMClient(
            provider="disabled",
            model=settings.llm_model,
            reason="LLM is disabled. Set ENABLE_LLM=true plus LLM_PROVIDER/openai credentials to enable it.",
        )
    provider = settings.llm_provider.lower().strip()
    if provider in {"", "none", "disabled", "mock"}:
        return DisabledLLMClient(
            provider=provider or "none",
            model=settings.llm_model,
            reason="LLM provider is disabled. Set LLM_PROVIDER=openai and provide OPENAI_API_KEY to enable it.",
        )
    if provider == "openai":
        if not settings.openai_api_key:
            return DisabledLLMClient(
                provider="openai",
                model=settings.llm_model,
                reason="OPENAI_API_KEY is required when LLM_PROVIDER=openai.",
            )
        return OpenAILLMClient(
            model=settings.llm_model,
            api_key=settings.openai_api_key,
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    return DisabledLLMClient(
        provider=provider,
        model=settings.llm_model,
        reason=f"Unsupported LLM provider: {provider}",
    )


def override_llm_settings(
    settings: Settings,
    *,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    temperature: float | None = None,
    timeout_seconds: float | None = None,
) -> Settings:
    return replace(
        settings,
        llm_provider=provider or settings.llm_provider,
        llm_model=model or settings.llm_model,
        openai_api_key=api_key or settings.openai_api_key,
        llm_base_url=base_url if base_url is not None else settings.llm_base_url,
        llm_temperature=temperature if temperature is not None else settings.llm_temperature,
        llm_timeout_seconds=timeout_seconds if timeout_seconds is not None else settings.llm_timeout_seconds,
    )
