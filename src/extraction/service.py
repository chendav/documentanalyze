from __future__ import annotations

from dataclasses import dataclass, field
import json
import re

from src.entity import EntityNormalizer
from src.metrics import MetricNormalizer
from src.models import Block, EventCandidate, FinancialFactCandidate
from src.tables import (
    build_normalized_table,
    canonicalize_metric_context_label,
    clean_label,
    compress_descriptor_label,
    extract_standard_section,
    extract_period_label,
    extract_rollforward_phase,
    infer_financial_label_domain,
    note_title_conflicts_with_table_content,
    is_low_signal_descriptor_label,
    normalize_ocr_text,
    parse_numeric_cell,
    strip_leading_period_context,
    trim_conflicting_section_path,
)
from src.time_resolution import resolve_table_event_time, resolve_text_event_time
from src.utils import load_json, make_id


MONEY_RE = re.compile(r"(?P<metric>Revenue|Net sales|Gross profit|Operating income|Net income|Profit|EBITDA)\s+(?:was|were|reached|rose to)\s+\$?(?P<value>\d[\d,.]*)\s*(?P<unit>million|billion|mn|bn)?(?:.*?(?P<period>Q[1-4]\s*\d{4}|\d{4}|quarter ended [A-Za-z]+ \d{1,2},? \d{4}))?", re.IGNORECASE)
EVENT_RE = re.compile(r"(?P<entity>[A-Z][A-Za-z0-9&.\s]+?)\s+(?P<verb>launched|signed|acquired|announced|opened)\s+(?P<description>.+)", re.IGNORECASE)
EVENT_BLOCKLIST_PHRASES = (
    "duly caused this report",
    "thereunto duly authorized",
    "signed on its behalf",
    "pursuant to the requirements",
    "signature",
    "certification",
    "exhibit 31",
    "exhibit 32",
)
EVENT_NOISE_PATTERNS = (
    r"\bproxy\b",
    r"\bproposal\b",
    r"\bvoting\b",
    r"\bstockholder meeting\b",
    r"\bannual meeting\b",
    r"\brecord date\b",
    r"\bdirectors?\b",
    r"\belection\b",
    r"\bcompensation\b",
    r"\bvesting\b",
    r"\bvested\b",
    r"\baward\b",
    r"\boption exercise\b",
    r"\bshares? acquired on vesting\b",
)
EVENT_NOISE_RE = re.compile("|".join(EVENT_NOISE_PATTERNS), re.IGNORECASE)
EVENT_ENTITY_STOPWORDS = {
    "each",
    "it",
    "this",
    "we",
    "undersigned",
    "the registrant",
}
SEC_BOILERPLATE_RE = re.compile(r"\bPART\s+[IVXLC]+\.\s+FINANCIAL INFORMATION\b|\bITEM\s+\d+\.\s+FINANCIAL STATEMENTS\b", re.IGNORECASE)
STATEMENT_TITLE_MARKER_RE = re.compile(r"(CONSOLIDATED|CONDENSED CONSOLIDATED|STATEMENTS? OF|BALANCE SHEETS?)", re.IGNORECASE)
PERIOD_ONLY_RE = re.compile(
    r"^(as of|three months ended|six months ended|nine months ended|twelve months ended|year ended|year ending|quarter ended|quarter ending)\b",
    re.IGNORECASE,
)
DOCUMENT_TITLE_NOISE_RE = re.compile(
    r"\b(?:form\s+10[- ]?[kq]|10[- ]?[kq]|annual report|quarterly report|annual review|"
    r"quarterly results|earnings release|fiscal year|fy\s*\d{2,4}|q[1-4]\s*\d{2,4})\b",
    re.IGNORECASE,
)
UNIT_PREFIX_RE = re.compile(r"^\((?:in|amounts?\s+in)\s+[^)]+\)\s*", re.IGNORECASE)
ROLLFORWARD_ROW_MARKERS = (
    "balance as of",
    "balances as of",
    "beginning balance",
    "ending balance",
    "additions",
    "deductions",
    "payments",
    "settlements",
    "reclassifications",
    "translation adjustments",
    "charged to",
)
ROLLFORWARD_BALANCE_MARKERS = (
    "balance as of",
    "balances as of",
    "beginning balance",
    "ending balance",
)
SECTION_TOKEN_STOPWORDS = {
    "and",
    "as",
    "for",
    "from",
    "in",
    "net",
    "of",
    "on",
    "the",
    "to",
}
HEADERISH_ROW_TOKENS = {
    "component",
    "components",
    "description",
    "descriptions",
    "item",
    "items",
    "location",
    "metric",
    "metrics",
}
CONTINUATION_SUFFIXES = ("of", "for", "to", "and", "or")
ANCHOR_ROW_PREFIX_RE = re.compile(
    r"^(?:as\s+of|as\s+at|as\s+at\s+and\s+for\s+the\s+years?\s+ended|for\s+the\s+years?\s+ended|"
    r"year\s+ended|years\s+ended|year\s+ending|quarter\s+ended|quarter\s+ending|"
    r"three\s+months\s+ended|six\s+months\s+ended|nine\s+months\s+ended|twelve\s+months\s+ended)\b",
    re.IGNORECASE,
)
TABLE_INELIGIBLE_PATTERNS = (
    r"\bproxy summary\b",
    r"\belection of directors?\b",
    r"\bboard of directors?\b",
    r"\bmanagement proposals?\b",
    r"\bshareholder proposals?\b",
    r"\bsecurity ownership\b",
    r"\bbeneficial owners?\b",
    r"\bspecial shareholder meeting\b",
    r"\bannual meeting\b",
    r"\bsummary compensation\b",
    r"\bexecutive compensation\b",
    r"\boutstanding equity awards?\b",
    r"\bpay versus performance\b",
    r"\bnon-ceo neos?\b",
    r"\bvesting\b",
    r"\bvested\b",
    r"\bfees earned or paid in cash\b",
    r"\bstock awards?\b",
    r"\bstock performance graph\b",
    r"\bschedule ii\b",
    r"\bvaluation and qualifying accounts\b",
    r"\bitem 6\.\s*\[reserved\]\b",
    r"\bnasdaq 100\b",
    r"\bs&p 500\b",
    r"\boption exercises?\b",
    r"\bgrant-date fair value per share\b",
    r"\bshares? acquired on vesting\b",
    r"\bname and principal\b",
    r"\bnominees?\b",
)
TABLE_INELIGIBLE_RE = re.compile("|".join(TABLE_INELIGIBLE_PATTERNS), re.IGNORECASE)
TABLE_POSITIVE_PATTERNS = (
    r"\bstatements?\b",
    r"\bbalance sheets?\b",
    r"\bcash flows?\b",
    r"\boperations\b",
    r"\bassets?\b",
    r"\bliabilities?\b",
    r"\bequity\b",
    r"\brevenue\b",
    r"\bnet sales\b",
    r"\bincome\b",
    r"\bexpense\b",
    r"\btax\b",
    r"\binventory\b",
    r"\bdebt\b",
    r"\bpayable\b",
    r"\breceivable\b",
    r"\bmarketable securities\b",
    r"\bcash equivalents?\b",
    r"\bintangible assets?\b",
    r"\blease\b",
    r"\bsegment\b",
)
TABLE_POSITIVE_RE = re.compile("|".join(TABLE_POSITIVE_PATTERNS), re.IGNORECASE)
NOTE_TABLE_RE = re.compile(r"^\s*note\s+\d+\s*[-:]", re.IGNORECASE)


@dataclass(slots=True)
class TableExtractionOutcome:
    candidates: list[FinancialFactCandidate]
    pattern_effects: list[str] = field(default_factory=list)


class CandidateExtractor:
    def __init__(
        self,
        extractor_version: str,
        entity_registry_rows: list[dict[str, str]] | None = None,
        metric_registry_rows: list[dict[str, str]] | None = None,
    ) -> None:
        self.extractor_version = extractor_version
        self.entity_normalizer = EntityNormalizer(entity_registry_rows)
        self.metric_normalizer = MetricNormalizer(metric_registry_rows)
        self.metric_memory_aliases: list[dict[str, object]] = []
        self.memory_context_hash: str | None = None

    def refresh_registries(
        self,
        entity_registry_rows: list[dict[str, str]] | None,
        metric_registry_rows: list[dict[str, str]] | None,
    ) -> None:
        self.entity_normalizer = EntityNormalizer(entity_registry_rows)
        self.metric_normalizer = MetricNormalizer(metric_registry_rows)

    def set_memory_context(self, memory_context: dict[str, object] | None, context_hash: str | None = None) -> None:
        self.metric_memory_aliases = list((memory_context or {}).get("metric_aliases") or [])
        self.memory_context_hash = context_hash

    def process_table_block(self, block: Block, document_context: dict[str, str | None]) -> list[FinancialFactCandidate]:
        return self.extract_table_block_with_hints(block, document_context).candidates

    def extract_table_block_with_hints(
        self,
        block: Block,
        document_context: dict[str, str | None],
        *,
        table_payload: dict[str, object] | None = None,
        normalized_table: dict[str, object] | None = None,
        structure_hints: dict[str, object] | None = None,
        block_context: dict[str, object] | None = None,
    ) -> TableExtractionOutcome:
        pattern_effects: set[str] = set()
        candidates = self.process_table_block_with_hints(
            block,
            document_context,
            table_payload=table_payload,
            normalized_table=normalized_table,
            structure_hints=structure_hints,
            pattern_effects=pattern_effects,
            block_context=block_context,
        )
        return TableExtractionOutcome(
            candidates=candidates,
            pattern_effects=sorted(pattern_effects),
        )

    def prepare_table_payload(
        self,
        block: Block,
        document_context: dict[str, str | None],
    ) -> tuple[dict[str, object], dict[str, object]]:
        data = load_json(block.raw_content)
        if not data:
            return {}, {}
        normalized_table = data.get("normalized_table")
        if not normalized_table or self._should_rebuild_normalized_table(normalized_table, data):
            normalized_table = self._build_normalized_table_from_payload(data, document_context)
        return data, normalized_table

    def process_table_block_with_hints(
        self,
        block: Block,
        document_context: dict[str, str | None],
        *,
        table_payload: dict[str, object] | None = None,
        normalized_table: dict[str, object] | None = None,
        structure_hints: dict[str, object] | None = None,
        pattern_effects: set[str] | None = None,
        block_context: dict[str, object] | None = None,
    ) -> list[FinancialFactCandidate]:
        data = table_payload or load_json(block.raw_content)
        if not data:
            return []
        pattern_effects = pattern_effects if pattern_effects is not None else set()

        prepared_normalized_table = normalized_table
        if not prepared_normalized_table:
            prepared_normalized_table = data.get("normalized_table")
            if not prepared_normalized_table or self._should_rebuild_normalized_table(prepared_normalized_table, data):
                prepared_normalized_table = self._build_normalized_table_from_payload(data, document_context)

        table_title = (data.get("table_title") or "").strip()
        document_title = clean_label(document_context.get("document_title"))
        cleaned_table_title = self._sanitize_table_title(clean_label(table_title), document_title)
        column_headers = prepared_normalized_table.get("column_headers") or data.get("column_headers") or []
        header_rows = prepared_normalized_table.get("header_rows") or data.get("header_rows") or []
        table_semantics = prepared_normalized_table.get("table_semantics") or "standard"
        table_period_hint = clean_label(prepared_normalized_table.get("table_period_hint"))
        footnotes = data.get("footnotes") or []
        doc_context = document_context.get("document_context") or data.get("document_context") or ""
        entity_hint = document_context.get("entity_hint")
        entity_resolution = self.entity_normalizer.normalize(entity_hint, doc_context)
        hints = structure_hints or {}
        semantic_override = clean_label(hints.get("semantic_override"))
        effective_table_semantics = table_semantics
        if semantic_override == "rollforward_table":
            table_semantics = "rollforward"
        elif semantic_override in {"note_table_with_period_columns", "statement_table"}:
            table_semantics = "standard"
        if semantic_override and table_semantics != effective_table_semantics:
            pattern_effects.add("table_semantic_override")
        period_anchor_patterns = {clean_label(value) for value in (hints.get("period_anchor_patterns") or []) if clean_label(value)}
        header_shape_patterns = {clean_label(value) for value in (hints.get("header_shape_patterns") or []) if clean_label(value)}
        table_measure_labels = {
            clean_label(str(column.get("measure_label") or ""))
            for column in prepared_normalized_table.get("value_columns") or []
            if clean_label(str(column.get("measure_label") or ""))
        }
        if not self._is_financial_table_eligible(cleaned_table_title, column_headers, header_rows, prepared_normalized_table, doc_context):
            return []
        unit_hint = self._infer_unit(" ".join([cleaned_table_title, *footnotes, doc_context, *[" ".join(row) for row in header_rows]]))

        candidates: list[FinancialFactCandidate] = []
        for row in prepared_normalized_table.get("rows") or []:
            if row.get("row_type") not in {"data", "subtotal", "total"}:
                continue
            row_header = clean_label(row.get("row_header"))
            if not row_header:
                continue
            if self._should_skip_headerish_numeric_row(row_header, row.get("values") or []):
                continue
            if self._should_skip_descriptor_row(row_header):
                continue
            section_path = [clean_label(part) for part in row.get("section_path") or [] if clean_label(part)]
            if self._should_skip_rollforward_row(table_semantics, cleaned_table_title, section_path, row_header):
                continue
            effective_table_title = cleaned_table_title
            if note_title_conflicts_with_table_content(cleaned_table_title, section_path, row_header, column_headers):
                effective_table_title = ""
            if self._should_skip_contextless_aggregate_row(effective_table_title, section_path, row_header):
                continue
            metric = self._compose_metric(effective_table_title, section_path, row_header)
            row_numeric_entries = [
                value_entry
                for value_entry in (row.get("values") or [])
                if value_entry.get("numeric_value") is not None
                and clean_label(value_entry.get("semantic_type")) not in {"descriptor", "attribute_numeric"}
            ]
            for value_entry in row_numeric_entries:
                numeric_value = value_entry.get("numeric_value")
                if numeric_value is None:
                    continue
                semantic_type = clean_label(value_entry.get("semantic_type"))
                if semantic_type in {"descriptor", "attribute_numeric"}:
                    continue
                measure_label = clean_label(value_entry.get("measure_label")) or self._fallback_measure_label(
                    value_entry,
                    column_headers,
                )
                if (
                    not measure_label
                    and "left_stub + grouped_measure + right_period_values" in header_shape_patterns
                ):
                    measure_label = clean_label(value_entry.get("header")) or self._fallback_measure_label(
                        value_entry,
                        column_headers,
                    )
                force_measure_label = bool(
                    measure_label
                    and "left_stub + grouped_measure + right_period_values" in header_shape_patterns
                )
                if force_measure_label:
                    pattern_effects.add("header_measure_hint")
                pattern_period = (
                    table_period_hint
                    if period_anchor_patterns
                    and "single anchor row with table_period_hint" in period_anchor_patterns
                    else None
                )
                period = (
                    value_entry.get("period")
                    or self._extract_period(value_entry.get("header"))
                    or pattern_period
                    or self._extract_period_from_row_context(row_header, section_path, cleaned_table_title)
                    or table_period_hint
                    or self._extract_period(cleaned_table_title)
                    or self._extract_period(doc_context)
                )
                if pattern_period and period == pattern_period:
                    pattern_effects.add("event_time_hint")
                metric_with_measure = metric
                if measure_label and (
                    force_measure_label
                    or len(table_measure_labels) > 1
                    or len(row_numeric_entries) > 1
                    or not metric
                ):
                    metric_with_measure = self._append_measure_label(metric, measure_label)
                metric_resolution = self._resolve_metric_with_memory(metric_with_measure, context=doc_context)
                resolved_time = resolve_table_event_time(
                    period_text=period,
                    table_title=cleaned_table_title,
                    document_context=doc_context,
                    publish_time=block.publish_time,
                )
                candidates.append(
                    FinancialFactCandidate(
                        candidate_id=make_id("ffc"),
                        entity_id=entity_resolution.entity_id,
                        entity=entity_resolution.entity,
                        metric=metric_resolution.metric,
                        metric_code=metric_resolution.metric_code,
                        value=float(numeric_value),
                        unit=unit_hint,
                        period=period,
                        event_time=resolved_time.event_time,
                        event_time_precision=resolved_time.event_time_precision,
                        event_time_source=resolved_time.event_time_source,
                        publish_time=block.publish_time,
                        ingestion_time=block.ingestion_time,
                        version=block.version,
                        source_doc_id=block.doc_id,
                        source_block_id=block.block_id,
                        source_chunk_id=None,
                        candidate_status="pending",
                        filing_type=document_context.get("filing_type"),
                        source_page=block.page_no,
                        source_text=block.raw_content,
                        source_table_cell_json=json.dumps(
                            {
                                "row": row.get("row_index"),
                                "col": value_entry.get("column_index"),
                                "row_label": row_header,
                                "col_label": value_entry.get("header") or measure_label,
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        extraction_method="rule_with_memory" if metric_resolution.status == "memory_resolved" else "table_rule",
                        reason="Extracted from structured table block.",
                        node_id=str(block_context.get("node_id")) if block_context and block_context.get("node_id") else None,
                        section_path_json=str(block_context.get("section_path_json")) if block_context and block_context.get("section_path_json") else None,
                        retrieval_path_json=str(block_context.get("retrieval_path_json")) if block_context and block_context.get("retrieval_path_json") else None,
                        input_context_hash=self.memory_context_hash,
                        confidence=0.9 if metric_resolution.status == "memory_resolved" else 0.82,
                        extractor_version=self.extractor_version,
                    )
                )
        return candidates

    def process_text_block(
        self,
        block: Block,
        document_context: dict[str, str | None],
        *,
        block_context: dict[str, object] | None = None,
    ) -> tuple[list[FinancialFactCandidate], list[EventCandidate]]:
        financial_candidates: list[FinancialFactCandidate] = []
        event_candidates: list[EventCandidate] = []
        entity_hint = document_context.get("entity_hint")
        entity_resolution = self.entity_normalizer.normalize(entity_hint, document_context.get("document_context"))
        resolved_text_time = resolve_text_event_time(
            block.raw_content,
            publish_time=block.publish_time,
            document_context=document_context.get("document_context"),
        )

        for match in MONEY_RE.finditer(block.raw_content):
            unit = match.group("unit")
            raw_metric = match.group("metric")
            metric_resolution = self._resolve_metric_with_memory(raw_metric, context=document_context.get("document_context"))
            financial_candidates.append(
                FinancialFactCandidate(
                    candidate_id=make_id("ffc"),
                    entity_id=entity_resolution.entity_id,
                    entity=entity_resolution.entity,
                    metric=metric_resolution.metric,
                    metric_code=metric_resolution.metric_code,
                    value=float(match.group("value").replace(",", "")),
                    unit=unit,
                    period=self._extract_period(match.group("period")),
                    event_time=resolved_text_time.event_time,
                    event_time_precision=resolved_text_time.event_time_precision,
                    event_time_source=resolved_text_time.event_time_source,
                    publish_time=block.publish_time,
                    ingestion_time=block.ingestion_time,
                    version=block.version,
                    source_doc_id=block.doc_id,
                    source_block_id=block.block_id,
                    source_chunk_id=None,
                    candidate_status="pending",
                    filing_type=document_context.get("filing_type"),
                    source_page=block.page_no,
                    source_text=block.raw_content,
                    extraction_method="rule_with_memory" if metric_resolution.status == "memory_resolved" else "text_rule",
                    reason="Extracted from paragraph money pattern.",
                    node_id=str(block_context.get("node_id")) if block_context and block_context.get("node_id") else None,
                    section_path_json=str(block_context.get("section_path_json")) if block_context and block_context.get("section_path_json") else None,
                    retrieval_path_json=str(block_context.get("retrieval_path_json")) if block_context and block_context.get("retrieval_path_json") else None,
                    input_context_hash=self.memory_context_hash,
                    confidence=0.82 if metric_resolution.status == "memory_resolved" else 0.7,
                    extractor_version=self.extractor_version,
                )
            )

        event_match = EVENT_RE.search(block.raw_content)
        if event_match:
            raw_entity = (event_match.group("entity") or entity_hint or "").strip() or entity_hint
            event_entity_resolution = self.entity_normalizer.normalize(raw_entity, document_context.get("document_context"))
            event_type = event_match.group("verb").lower()
            description = event_match.group("description").strip()
            if self._should_emit_event(event_entity_resolution.entity, event_type, description, block.raw_content):
                event_candidates.append(
                    EventCandidate(
                        candidate_id=make_id("evc"),
                        entity_id=event_entity_resolution.entity_id,
                        entity=event_entity_resolution.entity,
                        event_type=event_type,
                        description=description,
                        event_time=resolved_text_time.event_time,
                        event_time_precision=resolved_text_time.event_time_precision,
                        event_time_source=resolved_text_time.event_time_source,
                        publish_time=block.publish_time,
                        ingestion_time=block.ingestion_time,
                        version=block.version,
                        source_doc_id=block.doc_id,
                        source_block_id=block.block_id,
                        source_chunk_id=None,
                        candidate_status="pending",
                        filing_type=document_context.get("filing_type"),
                        source_page=block.page_no,
                        source_text=block.raw_content,
                        extraction_method="text_rule",
                        reason="Extracted from paragraph event pattern.",
                        node_id=str(block_context.get("node_id")) if block_context and block_context.get("node_id") else None,
                        section_path_json=str(block_context.get("section_path_json")) if block_context and block_context.get("section_path_json") else None,
                        retrieval_path_json=str(block_context.get("retrieval_path_json")) if block_context and block_context.get("retrieval_path_json") else None,
                        input_context_hash=self.memory_context_hash,
                        confidence=0.66,
                        extractor_version=self.extractor_version,
                    )
                )
        return financial_candidates, event_candidates

    def _resolve_metric_with_memory(self, metric_text: str, context: str | None = None):
        cleaned_metric = clean_label(metric_text).lower()
        for alias in self.metric_memory_aliases:
            raw_label = clean_label(str(alias.get("raw_label") or alias.get("alias") or "")).lower()
            metric_code = str(alias.get("metric_code") or "")
            confidence = float(alias.get("confidence") or 1.0)
            if raw_label and metric_code and confidence >= 0.75 and re.search(rf"(?<!\w){re.escape(raw_label)}(?!\w)", cleaned_metric):
                from src.metrics import MetricResolution

                return MetricResolution(
                    metric=clean_label(metric_text),
                    metric_code=metric_code,
                    metric_tier="core",
                    status="memory_resolved",
                )
        return self.metric_normalizer.normalize(metric_text, context=context)

    def _compose_metric(self, table_title: str, section_stack: list[str], row_header: str) -> str:
        raw_parts: list[str] = []
        if table_title:
            self._append_metric_part(raw_parts, self._compress_context_part(table_title))
        for section_part in self._prune_section_parts(section_stack, row_header):
            self._append_metric_part(raw_parts, section_part)
        row_part = self._compress_row_header_part(row_header)
        if row_part:
            self._append_metric_part(raw_parts, row_part)
        parts: list[str] = []
        for part in raw_parts:
            if not part:
                continue
            if parts and clean_label(parts[-1]).lower() == clean_label(part).lower():
                continue
            parts.append(part)
        metric = " | ".join(parts)
        return metric[:255]

    def _infer_unit(self, text: str) -> str | None:
        lowered = text.lower()
        if "usd mn" in lowered or "million usd" in lowered or "usd million" in lowered:
            return "USD million"
        if "usd bn" in lowered or "billion usd" in lowered or "usd billion" in lowered:
            return "USD billion"
        if "%" in lowered:
            return "percent"
        return None

    def _parse_numeric(self, value: str) -> float | None:
        return parse_numeric_cell(value)

    def _extract_period(self, text: str | None) -> str | None:
        return extract_period_label(text)

    def _extract_period_from_row_context(self, row_header: str, section_path: list[str], table_title: str) -> str | None:
        normalized_row_header = re.sub(r"\s+", "", clean_label(row_header))
        if not re.fullmatch(r"(?:19|20)\d{2}", normalized_row_header):
            return None
        for candidate in [*reversed(section_path), table_title]:
            cleaned_candidate = UNIT_PREFIX_RE.sub("", clean_label(candidate)).strip()
            if not cleaned_candidate:
                continue
            period = extract_period_label(f"{cleaned_candidate} {normalized_row_header}")
            if period:
                return period
        return None

    def _should_emit_event(self, entity: str | None, event_type: str, description: str, block_text: str) -> bool:
        normalized_block = " ".join((block_text or "").lower().split())
        normalized_description = " ".join((description or "").lower().split())
        normalized_entity = " ".join((entity or "").lower().split())

        if any(phrase in normalized_block for phrase in EVENT_BLOCKLIST_PHRASES):
            return False
        if EVENT_NOISE_RE.search(normalized_block) or EVENT_NOISE_RE.search(normalized_description):
            return False
        if normalized_entity in EVENT_ENTITY_STOPWORDS:
            return False
        if event_type == "signed" and any(phrase in normalized_description for phrase in ("undersigned", "duly authorized", "on its behalf")):
            return False
        if normalized_description.startswith("on its behalf by the undersigned"):
            return False
        return True

    def _should_skip_rollforward_row(
        self,
        table_semantics: str,
        table_title: str,
        section_path: list[str],
        row_header: str,
    ) -> bool:
        if table_semantics != "rollforward":
            return False
        lowered_row = row_header.lower()
        rollforward_phase = extract_rollforward_phase(row_header)
        if rollforward_phase in {"beginning_balance", "ending_balance"}:
            return True
        if not any(marker in lowered_row for marker in ROLLFORWARD_ROW_MARKERS):
            return False
        compressed_title = self._compress_context_part(table_title)
        if section_path:
            return False
        return not compressed_title or self._is_period_only_label(compressed_title)

    def _compress_context_part(self, part: str) -> str:
        cleaned = clean_label(part)
        cleaned = SEC_BOILERPLATE_RE.sub(" ", cleaned)
        cleaned = " ".join(cleaned.split()).strip("| ").strip()
        cleaned = UNIT_PREFIX_RE.sub("", cleaned).strip()
        if self._is_period_only_label(cleaned):
            return ""
        cleaned = strip_leading_period_context(cleaned)
        if not cleaned:
            return ""
        cleaned = self._strip_document_title_noise(cleaned)
        if not cleaned:
            return ""
        cleaned = strip_leading_period_context(cleaned)
        if not cleaned:
            return ""
        statement_match = STATEMENT_TITLE_MARKER_RE.search(cleaned)
        if statement_match and statement_match.start() > 0:
            cleaned = cleaned[statement_match.start():].strip()
        return canonicalize_metric_context_label(cleaned)

    def _compress_row_header_part(self, part: str) -> str:
        cleaned = clean_label(part)
        cleaned = SEC_BOILERPLATE_RE.sub(" ", cleaned)
        cleaned = " ".join(cleaned.split()).strip("| ").strip()
        cleaned = UNIT_PREFIX_RE.sub("", cleaned).strip()
        cleaned = strip_leading_period_context(cleaned)
        if self._is_period_only_label(cleaned):
            return ""
        return compress_descriptor_label(cleaned)

    def _compress_section_part(self, part: str) -> str:
        cleaned = clean_label(part)
        cleaned = SEC_BOILERPLATE_RE.sub(" ", cleaned)
        cleaned = " ".join(cleaned.split()).strip("| ").strip()
        cleaned = UNIT_PREFIX_RE.sub("", cleaned).strip()
        cleaned = strip_leading_period_context(cleaned)
        if self._is_period_only_label(cleaned):
            return ""
        compressed = compress_descriptor_label(cleaned)
        return compressed or canonicalize_metric_context_label(cleaned)

    def _prune_section_parts(self, section_stack: list[str], row_header: str) -> list[str]:
        parts: list[str] = []
        current_standard_section: str | None = None
        for raw_part in section_stack:
            part = self._compress_section_part(raw_part)
            if not part:
                continue
            standard_section = extract_standard_section(part)
            if standard_section and current_standard_section and standard_section.lower() != current_standard_section.lower():
                parts = []
            elif parts and self._are_peer_sections(parts[-1], part):
                parts = parts[:-1]
            if standard_section:
                current_standard_section = standard_section
            self._append_metric_part(parts, part)
        return trim_conflicting_section_path(parts, row_header)

    def _should_skip_descriptor_row(self, row_header: str) -> bool:
        return is_low_signal_descriptor_label(row_header)

    def _should_skip_headerish_numeric_row(self, row_header: str, values: list[dict[str, object]]) -> bool:
        tokens = {token for token in re.findall(r"[a-z]+", row_header.lower()) if token}
        if len(tokens & HEADERISH_ROW_TOKENS) < 2:
            return False
        numeric_values = [value.get("numeric_value") for value in values if value.get("numeric_value") is not None]
        if not numeric_values:
            return False
        return all(float(number).is_integer() and 1900 <= abs(float(number)) <= 2100 for number in numeric_values)

    def _should_skip_contextless_aggregate_row(
        self,
        table_title: str,
        section_path: list[str],
        row_header: str,
    ) -> bool:
        normalized_row = clean_label(row_header).lower()
        if normalized_row not in {"total", "subtotal", "other"}:
            return False
        has_context = bool(self._compress_context_part(table_title)) or any(
            self._compress_section_part(part) for part in section_path
        )
        return not has_context

    def _are_peer_sections(self, left: str, right: str) -> bool:
        left_clean = clean_label(left).lower()
        right_clean = clean_label(right).lower()
        if not left_clean or not right_clean or left_clean == right_clean:
            return False
        left_tokens = self._section_tokens(left_clean)
        right_tokens = self._section_tokens(right_clean)
        if not left_tokens or not right_tokens:
            return False
        overlap = len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens))
        return overlap >= 0.5

    def _section_tokens(self, text: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-z]+", text)
            if len(token) > 2 and token not in SECTION_TOKEN_STOPWORDS
        }

    def _append_metric_part(self, parts: list[str], part: str) -> None:
        if not part:
            return
        if parts and self._should_merge_continuation(parts[-1], part):
            parts[-1] = f"{parts[-1]} {part}".strip()
            return
        parts.append(part)

    def _append_measure_label(self, metric: str, measure_label: str) -> str:
        cleaned_measure = clean_label(measure_label)
        if not cleaned_measure:
            return metric
        if not metric.strip():
            return cleaned_measure[:255]
        metric_parts = [clean_label(part) for part in metric.split("|") if clean_label(part)]
        if metric_parts and metric_parts[-1].lower() == cleaned_measure.lower():
            return metric
        return f"{metric} | {cleaned_measure}"[:255]

    def _fallback_measure_label(self, value_entry: dict[str, object], column_headers: list[str]) -> str:
        column_index = value_entry.get("column_index")
        if not isinstance(column_index, int):
            return ""
        if clean_label(value_entry.get("header")):
            return ""
        if 0 <= column_index < len(column_headers) and clean_label(column_headers[column_index]):
            return ""
        for index in range(min(column_index, len(column_headers) - 1), -1, -1):
            candidate = clean_label(column_headers[index])
            if not candidate:
                continue
            candidate = UNIT_PREFIX_RE.sub("", candidate).strip()
            candidate = strip_leading_period_context(candidate)
            if not candidate or self._is_period_only_label(candidate):
                continue
            compressed = self._compress_context_part(candidate)
            if compressed:
                return compressed
        return ""

    def _should_merge_continuation(self, previous: str, current: str) -> bool:
        previous_clean = clean_label(previous)
        current_clean = clean_label(current)
        if not previous_clean or not current_clean:
            return False
        previous_last = previous_clean.rstrip(":").split()[-1].lower()
        current_first = current_clean.split()[0]
        return previous_last in CONTINUATION_SUFFIXES or current_first.islower()

    def _is_period_only_label(self, text: str) -> bool:
        cleaned = clean_label(text)
        if not cleaned:
            return True
        if PERIOD_ONLY_RE.match(cleaned):
            return True
        if extract_period_label(cleaned) and len(cleaned.split()) <= 8:
            return True
        return False

    def _sanitize_table_title(self, table_title: str, document_title: str) -> str:
        cleaned = clean_label(table_title)
        if not cleaned:
            return ""
        if document_title and self._normalize_title_key(cleaned) == self._normalize_title_key(document_title):
            return ""
        stripped = self._strip_document_title_noise(cleaned)
        if stripped and stripped != cleaned and len(stripped.split()) <= 3 and not STATEMENT_TITLE_MARKER_RE.search(stripped):
            return ""
        return cleaned

    def _strip_document_title_noise(self, text: str) -> str:
        cleaned = clean_label(text)
        if not cleaned:
            return ""
        trailing_colon = ":" if cleaned.endswith(":") else ""
        had_noise = bool(DOCUMENT_TITLE_NOISE_RE.search(cleaned) or re.search(r"\b(?:20\d{2}|19\d{2})\b", cleaned))
        stripped = DOCUMENT_TITLE_NOISE_RE.sub(" ", cleaned)
        stripped = re.sub(r"\b(?:20\d{2}|19\d{2})\b", " ", stripped)
        stripped = " ".join(stripped.split()).strip(" -_:,|")
        if trailing_colon and stripped and not stripped.endswith(":"):
            stripped = f"{stripped}:"
        if not had_noise:
            return cleaned
        if not stripped:
            return ""
        if DOCUMENT_TITLE_NOISE_RE.search(cleaned) and len(stripped.split()) <= 3 and not STATEMENT_TITLE_MARKER_RE.search(stripped):
            return ""
        return stripped

    def _normalize_title_key(self, text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", clean_label(text).lower()).strip()

    def _is_financial_table_eligible(
        self,
        table_title: str,
        column_headers: list[str],
        header_rows: list[list[str]],
        normalized_table: dict[str, object],
        document_context: str,
    ) -> bool:
        title_context_parts = [table_title, document_context, *column_headers]
        for row in header_rows:
            title_context_parts.extend(row)
        body_parts: list[str] = []
        for row in normalized_table.get("rows") or []:
            row_header = row.get("row_header")
            if row_header:
                body_parts.append(str(row_header))
            for part in row.get("section_path") or []:
                body_parts.append(str(part))

        title_context = " ".join(clean_label(str(part)) for part in title_context_parts if part)
        body_context = " ".join(clean_label(str(part)) for part in body_parts if part)
        combined = " ".join(part for part in [title_context, body_context] if part)

        if TABLE_INELIGIBLE_RE.search(title_context):
            return False

        domains = {
            infer_financial_label_domain(part)
            for part in [table_title, document_context, *column_headers, *body_parts]
            if clean_label(str(part))
        }
        domains.discard(None)
        has_positive_signal = bool(TABLE_POSITIVE_RE.search(combined) or domains)

        if NOTE_TABLE_RE.match(table_title or "") and not has_positive_signal:
            return False
        if TABLE_INELIGIBLE_RE.search(body_context) and not has_positive_signal:
            return False
        return has_positive_signal

    def _build_normalized_table_from_payload(
        self,
        data: dict[str, object],
        document_context: dict[str, str | None],
    ) -> dict[str, object]:
        table_title = normalize_ocr_text(str(data.get("table_title") or ""))
        column_headers = [normalize_ocr_text(str(value or "")) for value in (data.get("column_headers") or [])]
        header_rows = [
            [normalize_ocr_text(str(value or "")) for value in row]
            for row in (data.get("header_rows") or [])
            if isinstance(row, list)
        ]
        rows = [
            [normalize_ocr_text(str(value or "")) for value in row]
            for row in (data.get("rows") or [])
            if isinstance(row, list)
        ]
        footnotes = [normalize_ocr_text(str(value or "")) for value in (data.get("footnotes") or [])]
        doc_context = document_context.get("document_context") or str(data.get("document_context") or "")
        return build_normalized_table(
            table_title=table_title,
            column_headers=column_headers,
            header_rows=header_rows,
            rows=rows,
            footnotes=footnotes,
            document_context=doc_context,
        )

    def _should_rebuild_normalized_table(
        self,
        normalized_table: dict[str, object],
        raw_payload: dict[str, object],
    ) -> bool:
        raw_rows = raw_payload.get("rows") or []
        if not raw_rows:
            return False

        value_columns = normalized_table.get("value_columns") or []
        numeric_entries = 0
        resolved_period_entries = 0
        for row in normalized_table.get("rows") or []:
            for value_entry in row.get("values") or []:
                if value_entry.get("numeric_value") is None:
                    continue
                numeric_entries += 1
                if clean_label(value_entry.get("period")):
                    resolved_period_entries += 1

        if numeric_entries and resolved_period_entries == 0:
            return True

        for row in normalized_table.get("rows") or []:
            row_header = clean_label(row.get("row_header"))
            if not ANCHOR_ROW_PREFIX_RE.match(row_header):
                continue
            row_values = row.get("values") or []
            if not row_values:
                continue
            numeric_year_entries = 0
            missing_period_entries = 0
            for value_entry in row_values:
                numeric_value = value_entry.get("numeric_value")
                if numeric_value is None:
                    continue
                if float(numeric_value).is_integer() and 1900 <= abs(float(numeric_value)) <= 2100:
                    numeric_year_entries += 1
                    if not clean_label(value_entry.get("period")):
                        missing_period_entries += 1
            if numeric_year_entries >= 2 and missing_period_entries == numeric_year_entries:
                return True
        return False
