from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from src.llm import LLMClient
from src.models import Block, EventCandidate, FinancialFactCandidate
from src.utils import dump_json, make_id, normalize_datetime, sha256_text, utc_now_iso


PROMPT_VERSION = "disclosure-llm-extraction-v1"


class LLMCandidateExtractor:
    def __init__(self, llm_client: LLMClient, *, extractor_version: str) -> None:
        self.llm_client = llm_client
        self.extractor_version = extractor_version
        self.prompt_dir = Path(__file__).parent / "prompts"

    def extract_block(
        self,
        *,
        doc_metadata: dict[str, Any],
        block: Block,
        memory_context: dict[str, Any],
        allowed_metric_codes: list[str],
        block_context: dict[str, Any] | None = None,
    ) -> tuple[list[FinancialFactCandidate], list[EventCandidate]]:
        if not self.llm_client.configured:
            return [], []
        block_payload = self._block_payload(block)
        llm_input = {
            "doc_metadata": doc_metadata,
            "block": block_payload,
            "memory_context": memory_context,
            "allowed_metric_codes": allowed_metric_codes,
            "retrieval_context": block_context or {},
        }
        input_hash = sha256_text(dump_json(llm_input))
        system_prompt = self._load_prompt("financial_fact_extraction.md") + "\n\n" + self._load_prompt("event_extraction.md")
        response = self.llm_client.generate(
            dump_json(llm_input),
            system_prompt=system_prompt,
            temperature=0.0,
            max_output_tokens=2000,
        )
        payload = self._loads_strict(response.content)
        response_json = dump_json(payload)
        facts: list[FinancialFactCandidate] = []
        for item in payload.get("financial_facts", []):
            if not isinstance(item, dict):
                continue
            try:
                facts.append(self._fact_candidate(item, doc_metadata, block, response.model, response_json, input_hash, block_context))
            except (KeyError, TypeError, ValueError):
                continue
        events: list[EventCandidate] = []
        for item in payload.get("events", []):
            if not isinstance(item, dict):
                continue
            try:
                events.append(self._event_candidate(item, doc_metadata, block, response.model, response_json, input_hash, block_context))
            except (TypeError, ValueError):
                continue
        return facts, events

    def _fact_candidate(
        self,
        item: dict[str, Any],
        doc_metadata: dict[str, Any],
        block: Block,
        llm_model: str,
        response_json: str,
        input_hash: str,
        block_context: dict[str, Any] | None,
    ) -> FinancialFactCandidate:
        now = utc_now_iso()
        return FinancialFactCandidate(
            candidate_id=item.get("candidate_id") or make_id("ffc"),
            entity_id=item.get("entity_id_guess") or item.get("entity_id") or doc_metadata.get("entity_id"),
            entity=item.get("entity_label") or item.get("entity") or doc_metadata.get("entity_hint"),
            metric=item.get("raw_metric_label") or item.get("metric") or item.get("metric_code_guess") or "unknown",
            metric_code=item.get("metric_code_guess") or item.get("metric_code"),
            value=self._coerce_value(item),
            unit=item.get("unit") or item.get("raw_unit"),
            period=item.get("period_label") or item.get("period"),
            event_time=self._coerce_event_time(item.get("event_time")),
            event_time_precision=item.get("event_time_precision"),
            publish_time=item.get("publish_time") or doc_metadata.get("publish_time"),
            ingestion_time=block.ingestion_time or now,
            version=block.version,
            source_doc_id=block.doc_id,
            source_block_id=item.get("source_block_id") or block.block_id,
            source_chunk_id=None,
            candidate_status="pending",
            filing_type=doc_metadata.get("filing_type"),
            source_page=item.get("source_page") or block.page_no,
            source_text=item.get("source_text") or block.raw_content,
            source_table_cell_json=json.dumps(item.get("source_table_cell"), ensure_ascii=False, sort_keys=True)
            if item.get("source_table_cell")
            else None,
            extraction_method="memory_assisted_llm",
            reason=item.get("reason"),
            node_id=str(block_context.get("node_id")) if block_context and block_context.get("node_id") else None,
            section_path_json=str(block_context.get("section_path_json")) if block_context and block_context.get("section_path_json") else None,
            retrieval_path_json=str(block_context.get("retrieval_path_json")) if block_context and block_context.get("retrieval_path_json") else None,
            prompt_version=PROMPT_VERSION,
            llm_model=llm_model,
            llm_response_json=response_json,
            input_context_hash=input_hash,
            confidence=float(item.get("confidence") or 0.5),
            extractor_version=self.extractor_version,
        )

    def _event_candidate(
        self,
        item: dict[str, Any],
        doc_metadata: dict[str, Any],
        block: Block,
        llm_model: str,
        response_json: str,
        input_hash: str,
        block_context: dict[str, Any] | None,
    ) -> EventCandidate:
        now = utc_now_iso()
        return EventCandidate(
            candidate_id=item.get("candidate_id") or make_id("evc"),
            entity_id=item.get("entity_id_guess") or item.get("entity_id") or doc_metadata.get("entity_id"),
            entity=item.get("entity_label") or item.get("entity") or doc_metadata.get("entity_hint"),
            event_type=item.get("event_type") or "other",
            description=item.get("details") or item.get("summary") or "",
            event_time=self._coerce_event_time(item.get("event_time")),
            event_time_precision=item.get("event_time_precision"),
            publish_time=item.get("publish_time") or doc_metadata.get("publish_time"),
            ingestion_time=block.ingestion_time or now,
            version=block.version,
            source_doc_id=block.doc_id,
            source_block_id=item.get("source_block_id") or block.block_id,
            source_chunk_id=None,
            candidate_status="pending",
            filing_type=doc_metadata.get("filing_type"),
            source_page=item.get("source_page") or block.page_no,
            source_text=item.get("source_text") or block.raw_content,
            extraction_method="llm",
            reason=item.get("reason"),
            node_id=str(block_context.get("node_id")) if block_context and block_context.get("node_id") else None,
            section_path_json=str(block_context.get("section_path_json")) if block_context and block_context.get("section_path_json") else None,
            retrieval_path_json=str(block_context.get("retrieval_path_json")) if block_context and block_context.get("retrieval_path_json") else None,
            prompt_version=PROMPT_VERSION,
            llm_model=llm_model,
            llm_response_json=response_json,
            input_context_hash=input_hash,
            confidence=float(item.get("confidence") or 0.5),
            extractor_version=self.extractor_version,
        )

    def _block_payload(self, block: Block) -> dict[str, Any]:
        table_json: dict[str, Any] = {}
        text = block.raw_content
        if block.block_type == "table":
            try:
                table_json = json.loads(block.raw_content)
                text = dump_json(table_json)
            except json.JSONDecodeError:
                table_json = {}
        return {
            "block_id": block.block_id,
            "block_type": block.block_type,
            "page": block.page_no,
            "section_path": [],
            "text": text,
            "table_json": table_json,
        }

    def _coerce_value(self, item: dict[str, Any]) -> float:
        value = item.get("value", item.get("raw_value"))
        if value is None:
            raise ValueError("LLM financial fact is missing value/raw_value")
        if isinstance(value, int | float):
            return float(value)
        text = str(value).strip()
        negative = text.startswith("(") and text.endswith(")")
        match = re.search(r"-?\d+(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?", text)
        if not match:
            raise ValueError(f"LLM financial fact value is not numeric: {value}")
        number = float(match.group(0).replace(",", ""))
        return -abs(number) if negative else number

    def _coerce_event_time(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        try:
            return normalize_datetime(str(value))
        except (TypeError, ValueError):
            return None

    def _load_prompt(self, name: str) -> str:
        return (self.prompt_dir / name).read_text(encoding="utf-8")

    def _loads_strict(self, content: str) -> dict[str, Any]:
        loaded = json.loads(content)
        if not isinstance(loaded, dict):
            raise ValueError("LLM response must be a JSON object")
        loaded.setdefault("financial_facts", [])
        loaded.setdefault("events", [])
        loaded.setdefault("unresolved_terms", [])
        loaded.setdefault("notes", [])
        return loaded
