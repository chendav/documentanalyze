from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from src.entity import group_entity_registry_rows
from src.llm import LLMClient
from src.metrics import group_metric_registry_rows
from src.models import Document, EntityRegistrySuggestion, MetricRegistrySuggestion, PromptRegistryRecord
from src.registry.prompts import ENTITY_PROMPT_TYPE, METRIC_PROMPT_TYPE, default_prompt_registry_rows
from src.storage import SQLiteStageRepository
from src.utils import dump_json, make_id, utc_now_iso

JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
ENTITY_SENTENCE_PREFIXES = (
    "the ",
    "we ",
    "our ",
    "this ",
    "these ",
    "those ",
    "there ",
    "last year ",
    "current ",
    "following ",
    "during ",
    "for ",
    "in ",
    "if ",
    "or ",
    "and ",
    "which ",
)
ENTITY_REJECT_TOKENS = {
    "annualreport",
    "quarterlyreport",
    "annual_report",
    "quarterly_report",
}
ENTITY_STOPWORDS = {
    "and",
    "both",
    "it",
    "its",
    "they",
    "them",
    "their",
    "there",
    "thereof",
    "this",
    "that",
    "these",
    "those",
    "which",
    "who",
    "whom",
    "our",
    "we",
    "or",
    "if",
    "for",
    "in",
    "on",
    "at",
    "by",
}
TITLE_NOISE_TOKENS = {
    "annual",
    "annualreport",
    "annual_report",
    "report",
    "quarterly",
    "quarterlyreport",
    "quarterly_report",
    "full",
    "fy",
    "q1",
    "q2",
    "q3",
    "q4",
    "10k",
    "10q",
    "form",
}
LEGAL_NAME_REJECT_TOKENS = {
    "discussion",
    "analysis",
    "contents",
    "shareholders",
    "information",
    "glance",
    "record",
    "officers",
    "directors",
    "financial statements",
}
PERIOD_ONLY_RE = re.compile(
    r"^(as of|as at|as at and for|as at and for the|as at and for the year|as at and for the years|year ended|year ending|years ended|period ended|period ending|periods ended|three months ended|six months ended|nine months ended|twelve months ended|quarter ended|quarter ending|for the quarter ended|for the year ended|for the years ended|for the periods ended)\b",
    re.IGNORECASE,
)
DATE_PREFIX_RE = re.compile(
    r"^(?:[A-Z][a-z]+(?:\s+\d{1,2})?(?:,\s*\d{4})?|\d{4}|FY\d{2,4}|Q[1-4]\s*\d{4}|[A-Z][a-z]+\s+\d{1,2})$",
    re.IGNORECASE,
)
YEAR_ONLY_RE = re.compile(r"^(?:19|20)\d{2}$")
LEGAL_NAME_RE = re.compile(
    r"\b(?:corporation|corp\.?|inc\.?|incorporated|limited|ltd\.?|llc|l\.p\.|lp|partners?|holdings?|management|group)\b",
    re.IGNORECASE,
)
GEO_ENTITY_RE = re.compile(
    r"^(?:united states|united kingdom|canada|china|hong kong|singapore|europe|asia|north america|south america|sec|nyse|nasdaq)$",
    re.IGNORECASE,
)
UNIT_ONLY_RE = re.compile(
    r"^\(?\s*(?:millions?|billions?|thousands?|percent|percentages?|per share amounts?)\s*\)?$",
    re.IGNORECASE,
)
METRIC_SENTENCE_PREFIXES = (
    "we ",
    "our ",
    "the following ",
    "following ",
    "this table ",
    "the table ",
    "we have summarized ",
    "we summarize ",
    "we present ",
    "key valuation metrics ",
)
GENERIC_METRIC_FRAGMENTS = {
    "total",
    "accumulated",
    "less",
    "other",
}


@dataclass(slots=True)
class RegistrySuggestionResult:
    entity_suggestions: list[EntityRegistrySuggestion]
    metric_suggestions: list[MetricRegistrySuggestion]
    applied_entity_aliases: int
    applied_metric_aliases: int


class RegistrySuggestionService:
    def __init__(
        self,
        *,
        stage_repo: SQLiteStageRepository,
        llm_client: LLMClient,
        enabled: bool = True,
        suggestion_limit: int = 20,
        auto_apply: bool = False,
        auto_apply_confidence: float = 0.90,
    ) -> None:
        self.stage_repo = stage_repo
        self.llm_client = llm_client
        self.enabled = enabled
        self.suggestion_limit = suggestion_limit
        self.auto_apply = auto_apply
        self.auto_apply_confidence = auto_apply_confidence

    def _get_prompt_record(self, prompt_type: str) -> PromptRegistryRecord:
        record = self.stage_repo.get_active_prompt_registry_record(prompt_type)
        if record:
            return record
        fallback = next(row for row in default_prompt_registry_rows(utc_now_iso()) if row["prompt_type"] == prompt_type)
        return PromptRegistryRecord(**fallback)

    def _build_prompt_instructions(self, prompt_record: PromptRegistryRecord) -> dict[str, Any]:
        return {
            "goal": prompt_record.goal,
            "constraints": self._parse_json_list(prompt_record.constraints_json),
            "negative_constraints": self._parse_json_list(prompt_record.negative_constraints_json),
            "few_shot_examples": self._parse_json_list(prompt_record.examples_json),
            "response_schema": self._parse_json_object(prompt_record.response_schema_json),
            "prompt_version": prompt_record.version,
            "prompt_id": prompt_record.prompt_id,
        }

    def suggest_for_document(self, document: Document) -> RegistrySuggestionResult:
        if not self.enabled or not getattr(self.llm_client, "configured", False):
            return RegistrySuggestionResult([], [], 0, 0)

        entity_rows = self.stage_repo.list_unresolved_entities(doc_id=document.doc_id, limit=self.suggestion_limit)
        metric_rows = self.stage_repo.list_unresolved_metrics(
            group_by="metric",
            doc_id=document.doc_id,
            limit=self.suggestion_limit,
            recent=True,
        )

        entity_suggestions = self._suggest_entities(document, entity_rows)
        metric_suggestions = self._suggest_metrics(document, metric_rows)
        if entity_suggestions:
            self.stage_repo.insert_entity_registry_suggestions(entity_suggestions)
        if metric_suggestions:
            self.stage_repo.insert_metric_registry_suggestions(metric_suggestions)

        return RegistrySuggestionResult(
            entity_suggestions=entity_suggestions,
            metric_suggestions=metric_suggestions,
            applied_entity_aliases=0,
            applied_metric_aliases=0,
        )

    def _suggest_entities(
        self,
        document: Document,
        unresolved_rows: list[dict[str, Any]],
    ) -> list[EntityRegistrySuggestion]:
        hinted_rows = [*self._document_entity_hints(document), *unresolved_rows]
        unresolved = self._prepare_unresolved_entities(hinted_rows)
        if not unresolved:
            return []
        prompt_record = self._get_prompt_record(ENTITY_PROMPT_TYPE)
        payload = {
            "document": {
                "doc_id": document.doc_id,
                "title": document.title,
                "source_type": document.source_type,
                "legal_name_hints": self._document_legal_name_hints(document),
            },
            "existing_entities": group_entity_registry_rows(self.stage_repo.list_entity_registry()),
            "unresolved_entities": unresolved,
            "instructions": self._build_prompt_instructions(prompt_record),
        }
        response = self.llm_client.generate(
            dump_json(payload),
            system_prompt=prompt_record.system_prompt,
            temperature=0.0,
            max_output_tokens=1200,
        )
        suggestions_payload = self._parse_json_payload(response.content)

        existing_rows = self.stage_repo.list_entity_registry()
        existing_by_id = {row["entity_id"]: row for row in existing_rows}
        existing_by_alias = {self._normalize_key(row["alias"]): row for row in existing_rows}
        now = utc_now_iso()
        suggestions: list[EntityRegistrySuggestion] = []
        for item in suggestions_payload.get("suggestions", []):
            alias = str(item.get("alias") or "").strip()
            if not alias:
                continue
            source_row = next((row for row in unresolved if (row.get("entity") or "").strip() == alias), None)
            confidence = self._coerce_confidence(item.get("confidence"))
            action = self._clean_action(item.get("action"))
            entity_id = self._clean_text(item.get("entity_id"))
            canonical_name = self._clean_text(item.get("canonical_name"))
            reason = self._clean_text(item.get("reason"))
            status = "suggested"

            existing_alias = existing_by_alias.get(self._normalize_key(alias))
            if existing_alias:
                action = "map_existing"
                entity_id = existing_alias["entity_id"]
                canonical_name = existing_alias["canonical_name"]
                status = "rejected"
                reason = reason or "Alias already exists in entity registry."
            elif action == "map_existing":
                target = existing_by_id.get(entity_id or "")
                if not target:
                    fallback_canonical_name = canonical_name or self._default_entity_canonical_name(alias)
                    fallback_entity_id = entity_id or self._slugify_identifier(fallback_canonical_name)
                    if fallback_entity_id in existing_by_id:
                        status = "rejected"
                        reason = reason or "Suggested entity_id does not exist."
                    else:
                        action = "create_new"
                        entity_id = fallback_entity_id
                        canonical_name = fallback_canonical_name
                        status = "validated"
                        reason = reason or "Suggested entity_id does not exist; staged as create_new for review."
                else:
                    canonical_name = target["canonical_name"]
                    status = "validated"
            elif action == "map_suspected":
                target = existing_by_id.get(entity_id or "")
                if not target:
                    status = "rejected"
                    reason = reason or "Suggested entity_id does not exist for suspected mapping."
                    entity_id = None
                    canonical_name = None
                else:
                    canonical_name = target["canonical_name"]
                    status = "needs_review"
            elif action == "create_new":
                legal_name_hint = self._linked_legal_name_hint(alias, document)
                if legal_name_hint:
                    canonical_name = legal_name_hint
                    entity_id = self._slugify_identifier(legal_name_hint)
                    confidence = max(confidence, 0.85)
                    reason = reason or "Matched document legal name hint."
                if not canonical_name:
                    status = "rejected"
                    reason = reason or "Missing canonical_name for create_new."
                else:
                    entity_id = entity_id or self._slugify_identifier(canonical_name)
                    if entity_id in existing_by_id:
                        status = "rejected"
                        reason = reason or "Suggested entity_id already exists."
                    else:
                        status = "validated"
            else:
                action = "no_match"
                entity_id = None
                canonical_name = None
                status = "rejected"
                reason = reason or "No safe entity mapping found."

            suggestions.append(
                EntityRegistrySuggestion(
                    suggestion_id=make_id("ers"),
                    alias=alias,
                    suggested_entity_id=entity_id,
                    suggested_canonical_name=canonical_name,
                    action=action,
                    confidence=confidence,
                    status=status,
                    reason=reason,
                    source_doc_id=document.doc_id,
                    evidence_json=dump_json(source_row or {"entity": alias}),
                    llm_provider=response.provider,
                    llm_model=response.model,
                    created_at=now,
                    applied_at=None,
                )
            )
        return suggestions

    def _suggest_metrics(
        self,
        document: Document,
        unresolved_rows: list[dict[str, Any]],
    ) -> list[MetricRegistrySuggestion]:
        unresolved = self._prepare_unresolved_metrics(unresolved_rows)
        if not unresolved:
            return []
        prompt_record = self._get_prompt_record(METRIC_PROMPT_TYPE)
        payload = {
            "document": {
                "doc_id": document.doc_id,
                "title": document.title,
                "source_type": document.source_type,
            },
            "existing_metrics": group_metric_registry_rows(self.stage_repo.list_metric_registry()),
            "unresolved_metrics": unresolved,
            "instructions": self._build_prompt_instructions(prompt_record),
        }
        response = self.llm_client.generate(
            dump_json(payload),
            system_prompt=prompt_record.system_prompt,
            temperature=0.0,
            max_output_tokens=1600,
        )
        suggestions_payload = self._parse_json_payload(response.content)

        existing_rows = self.stage_repo.list_metric_registry()
        existing_by_code = {row["metric_code"]: row for row in existing_rows}
        existing_by_alias = {self._normalize_key(row["alias"]): row for row in existing_rows}
        now = utc_now_iso()
        suggestions: list[MetricRegistrySuggestion] = []
        for item in suggestions_payload.get("suggestions", []):
            alias = str(item.get("alias") or "").strip()
            if not alias:
                continue
            source_row = next((row for row in unresolved if (row.get("label") or "").strip() == alias), None)
            confidence = self._coerce_confidence(item.get("confidence"))
            action = self._clean_action(item.get("action"))
            metric_code = self._clean_text(item.get("metric_code"))
            canonical_name = self._clean_text(item.get("canonical_name"))
            tier = self._clean_text(item.get("tier"))
            category = self._clean_text(item.get("category"))
            reason = self._clean_text(item.get("reason"))
            status = "suggested"

            existing_alias = existing_by_alias.get(self._normalize_key(alias))
            if existing_alias:
                action = "map_existing"
                metric_code = existing_alias["metric_code"]
                canonical_name = existing_alias["canonical_name"]
                tier = existing_alias["tier"]
                category = existing_alias["category"]
                status = "rejected"
                reason = reason or "Alias already exists in metric registry."
            elif action == "map_existing":
                target = existing_by_code.get(metric_code or "")
                if not target:
                    status = "rejected"
                    reason = reason or "Suggested metric_code does not exist."
                else:
                    canonical_name = target["canonical_name"]
                    tier = target["tier"]
                    category = target["category"]
                    status = "validated"
            elif action == "map_suspected":
                target = existing_by_code.get(metric_code or "")
                if not target:
                    status = "rejected"
                    reason = reason or "Suggested metric_code does not exist for suspected mapping."
                    metric_code = None
                    canonical_name = None
                    tier = None
                    category = None
                else:
                    canonical_name = target["canonical_name"]
                    tier = target["tier"]
                    category = target["category"]
                    status = "needs_review"
            elif action == "create_new":
                if not canonical_name:
                    status = "rejected"
                    reason = reason or "Missing canonical_name for create_new."
                else:
                    metric_code = metric_code or self._slugify_identifier(canonical_name)
                    tier = tier or "extended"
                    category = category or "other"
                    if metric_code in existing_by_code:
                        status = "rejected"
                        reason = reason or "Suggested metric_code already exists."
                    else:
                        status = "validated"
            else:
                action = "no_match"
                metric_code = None
                canonical_name = None
                tier = None
                category = None
                status = "rejected"
                reason = reason or "No safe metric mapping found."

            suggestions.append(
                MetricRegistrySuggestion(
                    suggestion_id=make_id("mrs"),
                    alias=alias,
                    suggested_metric_code=metric_code,
                    suggested_canonical_name=canonical_name,
                    suggested_tier=tier,
                    suggested_category=category,
                    action=action,
                    confidence=confidence,
                    status=status,
                    reason=reason,
                    source_doc_id=document.doc_id,
                    evidence_json=dump_json(source_row or {"label": alias}),
                    llm_provider=response.provider,
                    llm_model=response.model,
                    created_at=now,
                    applied_at=None,
                )
            )
        return suggestions

    def _parse_json_payload(self, content: str) -> dict[str, Any]:
        stripped = content.strip()
        if not stripped:
            return {"suggestions": []}
        fenced = JSON_BLOCK_RE.search(stripped)
        if fenced:
            stripped = fenced.group(1).strip()
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            start = stripped.find("{")
            end = stripped.rfind("}")
            if start < 0 or end <= start:
                return {"suggestions": []}
            payload = json.loads(stripped[start : end + 1])
        if isinstance(payload, list):
            return {"suggestions": payload}
        if not isinstance(payload, dict):
            return {"suggestions": []}
        suggestions = payload.get("suggestions")
        return {"suggestions": suggestions if isinstance(suggestions, list) else []}

    def _parse_json_list(self, value: str) -> list[Any]:
        try:
            payload = json.loads(value)
        except json.JSONDecodeError:
            return []
        return payload if isinstance(payload, list) else []

    def _parse_json_object(self, value: str) -> dict[str, Any]:
        try:
            payload = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return payload if isinstance(payload, dict) else {}

    def _clean_action(self, value: Any) -> str:
        cleaned = str(value or "").strip().lower()
        if cleaned in {"map_existing", "map_suspected", "create_new", "no_match"}:
            return cleaned
        return "no_match"

    def _coerce_confidence(self, value: Any) -> float:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(numeric, 1.0))

    def _clean_text(self, value: Any) -> str | None:
        text = str(value).strip() if value is not None else ""
        return text or None

    def _normalize_key(self, value: str | None) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()
        return cleaned

    def _slugify_identifier(self, value: str) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
        return cleaned or "candidate"

    def _default_entity_canonical_name(self, alias: str) -> str:
        cleaned = re.sub(r"\s+", " ", alias.strip()).strip(" -_|,.;:")
        return cleaned or "Unknown Entity"

    def _prepare_unresolved_entities(self, unresolved_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        prepared: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in unresolved_rows:
            alias = str(row.get("entity") or "").strip()
            if not alias:
                continue
            if self._should_reject_entity_alias(alias):
                continue
            key = self._normalize_key(alias)
            if not key or key in seen:
                continue
            seen.add(key)
            prepared.append(row)
        return prepared

    def _document_entity_hints(self, document: Document) -> list[dict[str, Any]]:
        candidates: list[str] = []
        title = str(document.title or "").replace("_", " ").strip()
        normalized = re.sub(r"[^A-Za-z0-9]+", " ", title).strip()
        if not normalized:
            return []

        raw_tokens = [token for token in normalized.split() if token]
        filtered_tokens = [
            token
            for token in raw_tokens
            if not YEAR_ONLY_RE.fullmatch(token)
            and not re.fullmatch(r"FY\d{2,4}", token, re.IGNORECASE)
            and token.lower() not in TITLE_NOISE_TOKENS
        ]
        if filtered_tokens:
            first = filtered_tokens[0]
            if len(first) > 2:
                candidates.append(first.title())
        if filtered_tokens and len(filtered_tokens) >= 2:
            pair = " ".join(filtered_tokens[:2]).title()
            if len(pair) <= 40:
                candidates.append(pair)

        seen: set[str] = set()
        rows: list[dict[str, Any]] = []
        for alias in candidates:
            key = self._normalize_key(alias)
            if not key or key in seen or self._should_reject_entity_alias(alias):
                continue
            seen.add(key)
            rows.append(
                {
                    "entity": alias,
                    "occurrence_count": 1,
                    "doc_count": 1,
                    "latest_ingestion_time": document.ingestion_time,
                }
            )
        return rows

    def _document_legal_name_hints(self, document: Document) -> list[str]:
        candidates: list[str] = []
        title = str(document.title or "").replace("_", " ").strip()
        if LEGAL_NAME_RE.search(title):
            canonical = self._canonicalize_legal_name(title)
            if self._is_plausible_legal_name_hint(canonical):
                candidates.append(canonical)

        for block in self.stage_repo.list_blocks(document.doc_id)[:30]:
            if block.block_type not in {"heading", "paragraph"}:
                continue
            text = re.sub(r"\s+", " ", block.raw_content or "").strip()
            if not text or len(text.split()) > 10:
                continue
            if LEGAL_NAME_RE.search(text):
                canonical = self._canonicalize_legal_name(text)
                if self._is_plausible_legal_name_hint(canonical):
                    candidates.append(canonical)

        seen: set[str] = set()
        hints: list[str] = []
        for candidate in candidates:
            key = self._normalize_key(candidate)
            if not key or key in seen or self._should_reject_entity_alias(candidate):
                continue
            seen.add(key)
            hints.append(candidate)
        return hints

    def _linked_legal_name_hint(self, alias: str, document: Document) -> str | None:
        alias_key = self._normalize_key(alias)
        if not alias_key:
            return None
        for legal_name in self._document_legal_name_hints(document):
            legal_key = self._normalize_key(legal_name)
            if not legal_key:
                continue
            if legal_key == alias_key or legal_key.startswith(f"{alias_key} "):
                return legal_name
        return None

    def _canonicalize_legal_name(self, value: str) -> str:
        cleaned = re.sub(r"[_|]+", " ", value)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_|,.;:")
        parts = [part for part in cleaned.split() if not YEAR_ONLY_RE.fullmatch(part) and part.lower() not in TITLE_NOISE_TOKENS]
        return " ".join(parts).strip()

    def _is_plausible_legal_name_hint(self, value: str) -> bool:
        lowered = value.lower()
        if not value:
            return False
        if len(value.split()) < 2:
            return False
        if re.search(r"[&:/]", value):
            return False
        if any(token in lowered for token in LEGAL_NAME_REJECT_TOKENS):
            return False
        if re.search(r"\d", value):
            return False
        return bool(LEGAL_NAME_RE.search(value))

    def _prepare_unresolved_metrics(self, unresolved_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        prepared: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in unresolved_rows:
            alias = str(row.get("label") or "").strip()
            cleaned_alias = self._clean_metric_alias(alias)
            if not cleaned_alias:
                continue
            key = self._normalize_key(cleaned_alias)
            if not key or key in seen:
                continue
            seen.add(key)
            prepared.append({**row, "label": cleaned_alias, "original_label": alias})
        return prepared

    def _should_reject_entity_alias(self, alias: str) -> bool:
        cleaned = alias.strip()
        lowered = cleaned.lower()
        normalized_key = self._normalize_key(cleaned)
        if not normalized_key:
            return True
        if GEO_ENTITY_RE.fullmatch(cleaned):
            return True
        if YEAR_ONLY_RE.fullmatch(cleaned):
            return True
        if normalized_key in ENTITY_STOPWORDS:
            return True
        if "|" in cleaned:
            return True
        if any(token in lowered for token in ENTITY_REJECT_TOKENS):
            return True
        if lowered.startswith(ENTITY_SENTENCE_PREFIXES) and len(cleaned.split()) >= 3:
            return True
        if len(cleaned.split()) == 1 and cleaned.islower():
            return True
        if cleaned[0].islower() and len(cleaned.split()) >= 2:
            return True
        if len(cleaned.split()) > 8:
            return True
        if len(cleaned) > 80:
            return True
        if re.search(r"[.!?;:]", cleaned) and len(cleaned.split()) > 3:
            return True
        if re.search(
            r"\b(continue|allocation|measurement|components|periods|valuation|assets|liabilities|rate|recently|fair value|distribution)\b",
            lowered,
        ) and len(cleaned.split()) >= 3:
            return True
        return False

    def _clean_metric_alias(self, alias: str) -> str | None:
        cleaned = alias.strip()
        if not cleaned:
            return None
        if PERIOD_ONLY_RE.search(cleaned):
            return None
        parts = [part.strip() for part in cleaned.split("|")]
        while parts and self._should_drop_metric_edge_fragment(parts[0]):
            parts.pop(0)
        while parts and self._should_drop_metric_edge_fragment(parts[-1]):
            parts.pop()
        while len(parts) > 1 and self._is_generic_metric_fragment(parts[0]):
            parts.pop(0)
        while len(parts) > 1 and self._is_generic_metric_fragment(parts[-1]):
            parts.pop()
        cleaned = " | ".join(part for part in parts if part)
        if not cleaned:
            return None
        if PERIOD_ONLY_RE.search(cleaned):
            return None
        if self._should_reject_metric_alias(cleaned):
            return None
        return cleaned

    def _is_period_like_fragment(self, text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return True
        if PERIOD_ONLY_RE.search(stripped):
            return True
        if DATE_PREFIX_RE.fullmatch(stripped):
            return True
        if re.fullmatch(r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}(?:,\s*\d{4})?", stripped, re.IGNORECASE):
            return True
        return False

    def _should_drop_metric_edge_fragment(self, text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return True
        if self._is_period_like_fragment(stripped):
            return True
        if UNIT_ONLY_RE.fullmatch(stripped):
            return True
        lowered = stripped.lower()
        if lowered.startswith(METRIC_SENTENCE_PREFIXES):
            return True
        if len(stripped) > 120 and (sum(ch.isdigit() for ch in stripped) >= 8 or "$" in stripped):
            return True
        return False

    def _is_generic_metric_fragment(self, text: str) -> bool:
        normalized = self._normalize_key(text)
        return normalized in GENERIC_METRIC_FRAGMENTS

    def _should_reject_metric_alias(self, alias: str) -> bool:
        lowered = alias.lower()
        if len(alias) > 180:
            return True
        if len(alias.split()) > 22:
            return True
        if lowered.startswith(METRIC_SENTENCE_PREFIXES):
            return True
        if sum(ch.isdigit() for ch in alias) >= 10 and "$" in alias:
            return True
        if re.search(r"\b(consolidating|subsidiaries|adjustments|issuer|corporation)\b", lowered) and len(alias.split()) > 8:
            return True
        return False
