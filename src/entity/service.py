from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.tables import clean_label


@dataclass(slots=True)
class EntityResolution:
    entity_id: str | None
    entity: str | None
    status: str


ENTITY_REGISTRY = [
    {"entity_id": "apple_inc", "canonical_name": "Apple Inc.", "alias": "Apple Inc.", "status": "active"},
    {"entity_id": "apple_inc", "canonical_name": "Apple Inc.", "alias": "Apple", "status": "active"},
    {"entity_id": "apple_inc", "canonical_name": "Apple Inc.", "alias": "AAPL", "status": "active"},
    {"entity_id": "alphabet_inc", "canonical_name": "Alphabet Inc.", "alias": "Alphabet Inc.", "status": "active"},
    {"entity_id": "alphabet_inc", "canonical_name": "Alphabet Inc.", "alias": "Alphabet", "status": "active"},
    {"entity_id": "alphabet_inc", "canonical_name": "Alphabet Inc.", "alias": "Google", "status": "active"},
    {"entity_id": "alphabet_inc", "canonical_name": "Alphabet Inc.", "alias": "GOOGL", "status": "active"},
    {"entity_id": "alphabet_inc", "canonical_name": "Alphabet Inc.", "alias": "GOOG", "status": "active"},
    {"entity_id": "nvidia_corporation", "canonical_name": "NVIDIA Corporation", "alias": "NVIDIA Corporation", "status": "active"},
    {"entity_id": "nvidia_corporation", "canonical_name": "NVIDIA Corporation", "alias": "NVIDIA", "status": "active"},
    {"entity_id": "nvidia_corporation", "canonical_name": "NVIDIA Corporation", "alias": "NVDA", "status": "active"},
    {"entity_id": "microsoft_corporation", "canonical_name": "Microsoft Corporation", "alias": "Microsoft Corporation", "status": "active"},
    {"entity_id": "microsoft_corporation", "canonical_name": "Microsoft Corporation", "alias": "Microsoft", "status": "active"},
    {"entity_id": "microsoft_corporation", "canonical_name": "Microsoft Corporation", "alias": "MSFT", "status": "active"},
]


def default_entity_registry_rows() -> list[dict[str, str]]:
    return list(ENTITY_REGISTRY)


def group_entity_registry_rows(rows: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows or default_entity_registry_rows():
        item = grouped.setdefault(
            row["entity_id"],
            {
                "entity_id": row["entity_id"],
                "canonical_name": row["canonical_name"],
                "status": row["status"],
                "aliases": [],
            },
        )
        item["aliases"].append(row["alias"])
    return sorted(grouped.values(), key=lambda item: item["entity_id"])


class EntityNormalizer:
    def __init__(self, registry: list[dict[str, str]] | None = None) -> None:
        self.registry = registry or default_entity_registry_rows()
        self._lookup = {self._normalize_key(row["alias"]): row for row in self.registry}
        self._registry_by_alias = sorted(self.registry, key=lambda row: len(self._normalize_key(row["alias"])), reverse=True)

    def normalize(self, surface_form: str | None, document_context: str | None = None) -> EntityResolution:
        for candidate in (surface_form, document_context):
            key = self._normalize_key(candidate)
            if key and key in self._lookup:
                row = self._lookup[key]
                return EntityResolution(entity_id=row["entity_id"], entity=row["canonical_name"], status="resolved")

        normalized_context = self._normalize_key(document_context)
        if normalized_context:
            for row in self._registry_by_alias:
                alias = self._normalize_key(row["alias"])
                if alias and re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", normalized_context):
                    return EntityResolution(entity_id=row["entity_id"], entity=row["canonical_name"], status="context_resolved")

        cleaned_surface = clean_label(surface_form)
        if cleaned_surface:
            return EntityResolution(entity_id=None, entity=cleaned_surface, status="unresolved")

        cleaned_context = clean_label(document_context)
        if cleaned_context:
            return EntityResolution(entity_id=None, entity=cleaned_context, status="context_only")
        return EntityResolution(entity_id=None, entity=None, status="missing")

    def _normalize_key(self, value: str | None) -> str:
        cleaned = clean_label(value).lower()
        cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned).strip()
        return cleaned
