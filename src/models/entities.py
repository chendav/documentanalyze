from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Document(BaseModel):
    doc_id: str
    source_type: str
    title: str
    raw_path: str
    file_hash: str
    filing_type: str | None = None
    event_time: str | None = None
    publish_time: str | None = None
    ingestion_time: str
    version: int = 1
    parser_version: str


class Block(BaseModel):
    block_id: str
    doc_id: str
    block_type: Literal["paragraph", "table", "heading", "list"]
    block_index: int
    raw_content: str
    page_no: int | None = None
    event_time: str | None = None
    publish_time: str | None = None
    ingestion_time: str
    version: int = 1


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    block_id: str
    chunk_index: int
    text: str
    event_time: str | None = None
    publish_time: str | None = None
    ingestion_time: str
    version: int = 1


class EmbeddingRecord(BaseModel):
    embedding_id: str
    chunk_id: str
    doc_id: str
    vector_model: str
    vector_dim: int
    payload_json: str


class CandidateBase(BaseModel):
    candidate_id: str
    entity_id: str | None = None
    entity: str | None = None
    event_time: str | None = None
    event_time_precision: str | None = None
    event_time_source: str | None = None
    publish_time: str | None = None
    ingestion_time: str
    version: int = 1
    source_doc_id: str
    source_block_id: str
    source_chunk_id: str | None = None
    candidate_status: str = "pending"
    filing_type: str | None = None
    source_page: int | None = None
    source_text: str | None = None
    source_table_cell_json: str | None = None
    extraction_method: str | None = None
    reason: str | None = None
    node_id: str | None = None
    section_path_json: str | None = None
    retrieval_path_json: str | None = None
    prompt_version: str | None = None
    llm_model: str | None = None
    llm_response_json: str | None = None
    input_context_hash: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    extractor_version: str


class FinancialFactCandidate(CandidateBase):
    metric: str
    metric_code: str | None = None
    value: float
    unit: str | None = None
    period: str | None = None


class EventCandidate(CandidateBase):
    event_type: str
    description: str


class FinancialFact(BaseModel):
    fact_id: str
    doc_id: str | None = None
    entity_id: str | None = None
    entity: str | None = None
    metric: str
    metric_code: str | None = None
    value: float
    unit: str | None = None
    period: str | None = None
    event_time: str | None = None
    event_time_precision: str | None = None
    event_time_source: str | None = None
    publish_time: str | None = None
    filing_type: str | None = None
    source_page: int | None = None
    source_text: str | None = None
    finalized_from_candidate_id: str | None = None
    ingestion_time: str
    version: int = 1
    source_doc_id: str
    source_block_id: str
    source_chunk_id: str | None = None
    confidence: float
    extractor_version: str


class EventRecord(BaseModel):
    event_id: str
    doc_id: str | None = None
    entity_id: str | None = None
    entity: str | None = None
    event_type: str
    description: str
    event_time: str | None = None
    event_time_precision: str | None = None
    event_time_source: str | None = None
    publish_time: str | None = None
    filing_type: str | None = None
    source_page: int | None = None
    source_text: str | None = None
    finalized_from_candidate_id: str | None = None
    ingestion_time: str
    version: int = 1
    source_doc_id: str
    source_block_id: str
    source_chunk_id: str | None = None
    confidence: float
    extractor_version: str


class FinalizationLineage(BaseModel):
    lineage_id: str
    final_table: str
    final_record_type: str | None = None
    final_record_id: str
    candidate_id: str | None = None
    review_action_id: str | None = None
    doc_id: str | None = None
    source_doc_id: str
    source_block_id: str
    source_chunk_id: str | None = None
    source_page: int | None = None
    source_text: str | None = None
    node_id: str | None = None
    retrieval_path_json: str | None = None
    ingestion_time: str
    created_at: str | None = None
    version: int = 1


class DocumentNode(BaseModel):
    node_id: str
    doc_id: str
    parent_node_id: str | None = None
    title: str
    summary: str | None = None
    section_path_json: str
    start_block_id: str
    end_block_id: str
    start_block_index: int
    end_block_index: int
    start_page: int | None = None
    end_page: int | None = None
    node_type: str
    selection_reason: str | None = None
    created_at: str
    updated_at: str


class DocumentReference(BaseModel):
    reference_id: str
    doc_id: str
    source_node_id: str | None = None
    target_node_id: str | None = None
    source_block_id: str
    reference_text: str
    reference_type: str
    target_hint: str | None = None
    confidence: float = 0.0
    created_at: str


class ReviewTask(BaseModel):
    review_task_id: str
    doc_id: str
    task_type: Literal["financial_fact_review", "event_review", "full_document_review"]
    status: Literal["pending", "in_review", "completed", "cancelled"]
    created_at: str
    updated_at: str
    completed_at: str | None = None
    reviewer: str | None = None
    notes: str | None = None


class ReviewAction(BaseModel):
    review_action_id: str
    review_task_id: str
    doc_id: str
    candidate_id: str | None = None
    action_type: Literal["confirm", "edit", "delete", "add", "reject"]
    before_json: str | None = None
    after_json: str | None = None
    reviewer: str | None = None
    reason: str | None = None
    created_at: str


class MemoryItem(BaseModel):
    memory_id: str
    memory_type: Literal[
        "entity_alias",
        "metric_alias",
        "table_template",
        "correction_rule",
        "prompt_example",
        "time_pattern",
        "unit_pattern",
    ]
    scope_type: Literal["global", "entity", "filing_type", "entity_and_filing_type"]
    scope_key: str
    content_json: str
    confidence: float = 1.0
    source_review_action_id: str | None = None
    source_doc_id: str | None = None
    created_at: str
    updated_at: str
    usage_count: int = 0
    last_used_at: str | None = None
    status: str = "active"


class TableTemplate(BaseModel):
    template_id: str
    entity_id: str | None = None
    filing_type: str | None = None
    table_title: str | None = None
    normalized_table_title: str | None = None
    header_signature: str | None = None
    row_label_signature: str | None = None
    expected_metrics_json: str
    confidence: float = 1.0
    source_doc_id: str | None = None
    created_at: str
    updated_at: str
    status: str = "active"


class CorrectionRule(BaseModel):
    correction_rule_id: str
    scope_type: Literal["global", "entity", "filing_type", "entity_and_filing_type"]
    scope_key: str
    error_pattern: str
    correction_json: str
    source_review_action_id: str | None = None
    confidence: float = 1.0
    created_at: str
    updated_at: str
    status: str = "active"


class EntityRegistrySuggestion(BaseModel):
    suggestion_id: str
    alias: str
    suggested_entity_id: str | None = None
    suggested_canonical_name: str | None = None
    action: Literal["map_existing", "map_suspected", "create_new", "no_match"]
    confidence: float = Field(ge=0.0, le=1.0)
    status: Literal["suggested", "validated", "ready", "applied", "applied_auto", "rejected", "conflict", "needs_review"]
    reason: str | None = None
    source_doc_id: str
    evidence_json: str
    llm_provider: str
    llm_model: str
    created_at: str
    conflict_flag: bool | None = None
    conflict_reason: str | None = None
    applied_at: str | None = None
    apply_mode: Literal["manual", "auto"] | None = None
    apply_run_id: str | None = None
    apply_reason: str | None = None


class MetricRegistrySuggestion(BaseModel):
    suggestion_id: str
    alias: str
    suggested_metric_code: str | None = None
    suggested_canonical_name: str | None = None
    suggested_tier: str | None = None
    suggested_category: str | None = None
    action: Literal["map_existing", "map_suspected", "create_new", "no_match"]
    confidence: float = Field(ge=0.0, le=1.0)
    status: Literal["suggested", "validated", "ready", "applied", "applied_auto", "rejected", "conflict", "needs_review"]
    reason: str | None = None
    source_doc_id: str
    evidence_json: str
    llm_provider: str
    llm_model: str
    created_at: str
    conflict_flag: bool | None = None
    conflict_reason: str | None = None
    applied_at: str | None = None
    apply_mode: Literal["manual", "auto"] | None = None
    apply_run_id: str | None = None
    apply_reason: str | None = None


class PromptRegistryRecord(BaseModel):
    prompt_id: str
    prompt_type: Literal["entity_normalization", "metric_normalization"]
    version: int
    system_prompt: str
    goal: str
    constraints_json: str
    negative_constraints_json: str
    response_schema_json: str
    examples_json: str
    status: Literal["active", "draft", "archived"]
    created_at: str
    updated_at: str


class PromptSuggestionRecord(BaseModel):
    suggestion_id: str
    prompt_type: Literal["entity_normalization", "metric_normalization"]
    system_prompt: str
    goal: str
    constraints_json: str
    negative_constraints_json: str
    response_schema_json: str
    examples_json: str
    status: Literal["suggested", "applied", "rejected"]
    reason: str | None = None
    created_at: str
    applied_at: str | None = None


class StructurePatternRegistryRecord(BaseModel):
    pattern_id: str
    pattern_type: Literal["period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"]
    signature: str
    canonical_name: str
    status: Literal["accepted", "experimental", "rejected"]
    matcher_json: str
    examples_json: str
    first_seen_at: str
    last_seen_at: str
    seen_count: int = 1
    created_at: str
    updated_at: str


class StructurePatternSuggestionRecord(BaseModel):
    suggestion_id: str
    pattern_type: Literal["period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"]
    signature: str
    canonical_name: str | None = None
    action: Literal["map_existing", "map_suspected", "create_new", "no_match"]
    status: Literal["suggested", "validated", "ready", "applied", "applied_auto", "rejected", "conflict", "needs_review"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str | None = None
    matcher_json: str
    examples_json: str
    source_doc_id: str
    source_block_id: str
    conflict_flag: bool | None = None
    conflict_reason: str | None = None
    apply_mode: Literal["manual", "auto"] | None = None
    apply_run_id: str | None = None
    apply_reason: str | None = None
    created_at: str
    applied_at: str | None = None


class StructurePatternUsageLogRecord(BaseModel):
    usage_id: str
    run_id: str | None = None
    doc_id: str
    block_id: str
    pattern_id: str
    pattern_type: Literal["period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"]
    matched_at: str
    created_at: str | None = None
    had_effect: bool = False
    effect_type: Literal["event_time_hint", "header_measure_hint", "table_semantic_override", "none"] = "none"
    unresolved_count: int = 0
    event_time_resolved_count: int = 0
    candidate_count: int = 0
    notes_json: str | None = None


class StructurePatternUsageRunRecord(BaseModel):
    run_id: str
    doc_id: str
    created_at: str
    completed_at: str | None = None


class StructurePatternBlockRunStatRecord(BaseModel):
    run_id: str
    doc_id: str
    block_id: str
    candidate_count: int = 0
    unresolved_count: int = 0
    event_time_resolved_count: int = 0
    created_at: str


class BenchmarkRunRecord(BaseModel):
    run_id: str
    benchmark_type: str
    label: str | None = None
    corpus_json: str
    metrics_json: str
    baseline_run_id: str | None = None
    created_at: str
