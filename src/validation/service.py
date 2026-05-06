from __future__ import annotations

from src.models import EventCandidate, FinancialFactCandidate
from src.utils import normalize_datetime


class CandidateValidator:
    def validate(
        self,
        fact_candidates: list[FinancialFactCandidate],
        event_candidates: list[EventCandidate],
    ) -> tuple[list[FinancialFactCandidate], list[EventCandidate]]:
        return self._validate_facts(fact_candidates), self._validate_events(event_candidates)

    def _validate_facts(self, candidates: list[FinancialFactCandidate]) -> list[FinancialFactCandidate]:
        seen: set[tuple[object, ...]] = set()
        validated: list[FinancialFactCandidate] = []
        for candidate in candidates:
            normalized = candidate.model_copy(
                update={
                    "publish_time": normalize_datetime(candidate.publish_time),
                    "ingestion_time": self._require_datetime(candidate.ingestion_time, "ingestion_time"),
                    "event_time": normalize_datetime(candidate.event_time),
                    "event_time_precision": candidate.event_time_precision or "unknown",
                    "event_time_source": candidate.event_time_source or "unresolved",
                }
            )
            self._require_source_ids(normalized.source_doc_id, normalized.source_block_id)
            key = (
                normalized.entity_id or normalized.entity,
                normalized.metric_code or normalized.metric,
                normalized.value,
                normalized.unit,
                normalized.period,
                normalized.event_time,
                normalized.source_block_id,
                normalized.version,
            )
            if key in seen:
                continue
            seen.add(key)
            validated.append(normalized)
        return validated

    def _validate_events(self, candidates: list[EventCandidate]) -> list[EventCandidate]:
        seen: set[tuple[object, ...]] = set()
        validated: list[EventCandidate] = []
        for candidate in candidates:
            normalized = candidate.model_copy(
                update={
                    "publish_time": normalize_datetime(candidate.publish_time),
                    "ingestion_time": self._require_datetime(candidate.ingestion_time, "ingestion_time"),
                    "event_time": normalize_datetime(candidate.event_time),
                    "event_time_precision": candidate.event_time_precision or "unknown",
                    "event_time_source": candidate.event_time_source or "unresolved",
                }
            )
            self._require_source_ids(normalized.source_doc_id, normalized.source_block_id)
            key = (
                normalized.entity_id or normalized.entity,
                normalized.event_type,
                normalized.description,
                normalized.event_time,
                normalized.source_block_id,
                normalized.version,
            )
            if key in seen:
                continue
            seen.add(key)
            validated.append(normalized)
        return validated

    def _require_datetime(self, value: str | None, field: str) -> str:
        normalized = normalize_datetime(value)
        if not normalized:
            raise ValueError(f"{field} is required")
        return normalized

    def _require_source_ids(self, doc_id: str, block_id: str) -> None:
        if not doc_id or not block_id:
            raise ValueError("source_doc_id and source_block_id are required")
