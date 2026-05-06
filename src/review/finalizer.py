from __future__ import annotations

import json
from typing import Any

from src.models import EventRecord, FinalizationLineage, FinancialFact, ReviewAction
from src.storage import DuckDBFinalRepository
from src.utils import make_id, utc_now_iso


class ReviewFinalizer:
    def __init__(self, final_repo: DuckDBFinalRepository) -> None:
        self.final_repo = final_repo

    def finalize_actions(self, actions: list[ReviewAction]) -> dict[str, int]:
        latest_by_candidate: dict[str, ReviewAction] = {}
        add_actions: list[ReviewAction] = []
        for action in actions:
            if action.action_type == "add":
                add_actions.append(action)
                continue
            if action.candidate_id:
                latest_by_candidate[action.candidate_id] = action

        selected = [
            action
            for action in [*latest_by_candidate.values(), *add_actions]
            if action.action_type in {"confirm", "edit", "add"}
        ]
        facts: list[FinancialFact] = []
        events: list[EventRecord] = []
        lineage: list[FinalizationLineage] = []
        for action in selected:
            payload = self._loads(action.after_json) or self._loads(action.before_json)
            if not payload:
                continue
            candidate_type = payload.get("candidate_type") or ("event" if payload.get("event_type") else "financial_fact")
            if candidate_type == "event":
                record = self._event_from_payload(payload, action)
                events.append(record)
                lineage.append(self._lineage("events", record.event_id, action, payload))
            else:
                record = self._fact_from_payload(payload, action)
                facts.append(record)
                lineage.append(self._lineage("financial_facts", record.fact_id, action, payload))
        self.final_repo.insert_financial_facts(facts)
        self.final_repo.insert_events(events)
        self.final_repo.insert_lineage(lineage)
        return {"financial_facts": len(facts), "events": len(events), "lineage": len(lineage)}

    def _fact_from_payload(self, payload: dict[str, Any], action: ReviewAction) -> FinancialFact:
        now = utc_now_iso()
        source_doc_id = payload.get("source_doc_id") or payload.get("doc_id") or action.doc_id
        return FinancialFact(
            fact_id=make_id("fact"),
            doc_id=source_doc_id,
            entity_id=payload.get("entity_id") or payload.get("entity_id_guess"),
            entity=payload.get("entity") or payload.get("entity_label"),
            metric=payload.get("metric") or payload.get("raw_metric_label") or payload.get("metric_code") or "unknown",
            metric_code=payload.get("metric_code") or payload.get("metric_code_guess"),
            value=float(payload.get("value")),
            unit=payload.get("unit"),
            period=payload.get("period") or payload.get("period_label"),
            event_time=payload.get("event_time"),
            event_time_precision=payload.get("event_time_precision"),
            event_time_source=payload.get("event_time_source"),
            publish_time=payload.get("publish_time"),
            filing_type=payload.get("filing_type"),
            source_page=self._int_or_none(payload.get("source_page")),
            source_text=payload.get("source_text"),
            finalized_from_candidate_id=action.candidate_id or payload.get("candidate_id"),
            ingestion_time=payload.get("ingestion_time") or now,
            version=int(payload.get("version") or 1),
            source_doc_id=source_doc_id,
            source_block_id=payload.get("source_block_id") or "",
            source_chunk_id=payload.get("source_chunk_id"),
            confidence=float(payload.get("confidence") or 1.0),
            extractor_version=payload.get("extractor_version") or "human_review",
        )

    def _event_from_payload(self, payload: dict[str, Any], action: ReviewAction) -> EventRecord:
        now = utc_now_iso()
        source_doc_id = payload.get("source_doc_id") or payload.get("doc_id") or action.doc_id
        return EventRecord(
            event_id=make_id("event"),
            doc_id=source_doc_id,
            entity_id=payload.get("entity_id") or payload.get("entity_id_guess"),
            entity=payload.get("entity") or payload.get("entity_label"),
            event_type=payload.get("event_type") or "other",
            description=payload.get("description") or payload.get("summary") or "",
            event_time=payload.get("event_time"),
            event_time_precision=payload.get("event_time_precision"),
            event_time_source=payload.get("event_time_source"),
            publish_time=payload.get("publish_time"),
            filing_type=payload.get("filing_type"),
            source_page=self._int_or_none(payload.get("source_page")),
            source_text=payload.get("source_text"),
            finalized_from_candidate_id=action.candidate_id or payload.get("candidate_id"),
            ingestion_time=payload.get("ingestion_time") or now,
            version=int(payload.get("version") or 1),
            source_doc_id=source_doc_id,
            source_block_id=payload.get("source_block_id") or "",
            source_chunk_id=payload.get("source_chunk_id"),
            confidence=float(payload.get("confidence") or 1.0),
            extractor_version=payload.get("extractor_version") or "human_review",
        )

    def _lineage(
        self,
        final_table: str,
        final_record_id: str,
        action: ReviewAction,
        payload: dict[str, Any],
    ) -> FinalizationLineage:
        now = utc_now_iso()
        source_doc_id = payload.get("source_doc_id") or payload.get("doc_id") or action.doc_id
        return FinalizationLineage(
            lineage_id=make_id("lin"),
            final_table=final_table,
            final_record_type=final_table,
            final_record_id=final_record_id,
            candidate_id=action.candidate_id or payload.get("candidate_id"),
            review_action_id=action.review_action_id,
            doc_id=source_doc_id,
            source_doc_id=source_doc_id,
            source_block_id=payload.get("source_block_id") or "",
            source_chunk_id=payload.get("source_chunk_id"),
            source_page=self._int_or_none(payload.get("source_page")),
            source_text=payload.get("source_text"),
            node_id=payload.get("node_id"),
            retrieval_path_json=payload.get("retrieval_path_json"),
            ingestion_time=now,
            created_at=now,
            version=int(payload.get("version") or 1),
        )

    def _loads(self, value: str | None) -> dict[str, Any]:
        if not value:
            return {}
        loaded = json.loads(value)
        return loaded if isinstance(loaded, dict) else {}

    def _int_or_none(self, value: Any) -> int | None:
        if value in (None, ""):
            return None
        return int(value)
