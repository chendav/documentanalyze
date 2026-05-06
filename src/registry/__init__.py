from .prompts import ENTITY_PROMPT_TYPE, METRIC_PROMPT_TYPE, default_prompt_registry_rows

__all__ = [
    "RegistrySuggestionResult",
    "RegistrySuggestionService",
    "ENTITY_PROMPT_TYPE",
    "METRIC_PROMPT_TYPE",
    "default_prompt_registry_rows",
]


def __getattr__(name: str):
    if name in {"RegistrySuggestionResult", "RegistrySuggestionService"}:
        from .service import RegistrySuggestionResult, RegistrySuggestionService

        return {
            "RegistrySuggestionResult": RegistrySuggestionResult,
            "RegistrySuggestionService": RegistrySuggestionService,
        }[name]
    raise AttributeError(name)
