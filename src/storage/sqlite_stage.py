from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Sequence

from src.entity import default_entity_registry_rows
from src.metrics import default_metric_registry_rows
from src.models import (
    BenchmarkRunRecord,
    Block,
    Chunk,
    CorrectionRule,
    Document,
    DocumentNode,
    DocumentReference,
    EmbeddingRecord,
    EntityRegistrySuggestion,
    EventCandidate,
    FinancialFactCandidate,
    MemoryItem,
    MetricRegistrySuggestion,
    PromptRegistryRecord,
    PromptSuggestionRecord,
    ReviewAction,
    ReviewTask,
    StructurePatternBlockRunStatRecord,
    StructurePatternRegistryRecord,
    StructurePatternSuggestionRecord,
    StructurePatternUsageLogRecord,
    StructurePatternUsageRunRecord,
    TableTemplate,
)
from src.registry.prompts import default_prompt_registry_rows
from src.structure_patterns import default_structure_pattern_registry_rows
from src.utils import utc_now_iso


class SQLiteStageRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    source_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    raw_path TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    filing_type TEXT NULL,
                    event_time TEXT NULL,
                    publish_time TEXT NULL,
                    ingestion_time TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    parser_version TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blocks (
                    block_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    block_type TEXT NOT NULL,
                    block_index INTEGER NOT NULL,
                    raw_content TEXT NOT NULL,
                    page_no INTEGER NULL,
                    event_time TEXT NULL,
                    publish_time TEXT NULL,
                    ingestion_time TEXT NOT NULL,
                    version INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    block_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    event_time TEXT NULL,
                    publish_time TEXT NULL,
                    ingestion_time TEXT NOT NULL,
                    version INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_nodes (
                    node_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    parent_node_id TEXT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NULL,
                    section_path_json TEXT NOT NULL,
                    start_block_id TEXT NOT NULL,
                    end_block_id TEXT NOT NULL,
                    start_block_index INTEGER NOT NULL,
                    end_block_index INTEGER NOT NULL,
                    start_page INTEGER NULL,
                    end_page INTEGER NULL,
                    node_type TEXT NOT NULL,
                    selection_reason TEXT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS document_references (
                    reference_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    source_node_id TEXT NULL,
                    target_node_id TEXT NULL,
                    source_block_id TEXT NOT NULL,
                    reference_text TEXT NOT NULL,
                    reference_type TEXT NOT NULL,
                    target_hint TEXT NULL,
                    confidence REAL NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS embedding_records (
                    embedding_id TEXT PRIMARY KEY,
                    chunk_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    vector_model TEXT NOT NULL,
                    vector_dim INTEGER NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS financial_fact_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    entity_id TEXT NULL,
                    entity TEXT NULL,
                    metric TEXT NOT NULL,
                    metric_code TEXT NULL,
                    value REAL NOT NULL,
                    unit TEXT NULL,
                    period TEXT NULL,
                    event_time TEXT NULL,
                    event_time_precision TEXT NULL,
                    event_time_source TEXT NULL,
                    publish_time TEXT NULL,
                    ingestion_time TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    source_doc_id TEXT NOT NULL,
                    source_block_id TEXT NOT NULL,
                    source_chunk_id TEXT NULL,
                    candidate_status TEXT NOT NULL DEFAULT 'pending',
                    filing_type TEXT NULL,
                    source_page INTEGER NULL,
                    source_text TEXT NULL,
                    source_table_cell_json TEXT NULL,
                    extraction_method TEXT NULL,
                    reason TEXT NULL,
                    node_id TEXT NULL,
                    section_path_json TEXT NULL,
                    retrieval_path_json TEXT NULL,
                    prompt_version TEXT NULL,
                    llm_model TEXT NULL,
                    llm_response_json TEXT NULL,
                    input_context_hash TEXT NULL,
                    confidence REAL NOT NULL,
                    extractor_version TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS event_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    entity_id TEXT NULL,
                    entity TEXT NULL,
                    event_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    event_time TEXT NULL,
                    event_time_precision TEXT NULL,
                    event_time_source TEXT NULL,
                    publish_time TEXT NULL,
                    ingestion_time TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    source_doc_id TEXT NOT NULL,
                    source_block_id TEXT NOT NULL,
                    source_chunk_id TEXT NULL,
                    candidate_status TEXT NOT NULL DEFAULT 'pending',
                    filing_type TEXT NULL,
                    source_page INTEGER NULL,
                    source_text TEXT NULL,
                    source_table_cell_json TEXT NULL,
                    extraction_method TEXT NULL,
                    reason TEXT NULL,
                    node_id TEXT NULL,
                    section_path_json TEXT NULL,
                    retrieval_path_json TEXT NULL,
                    prompt_version TEXT NULL,
                    llm_model TEXT NULL,
                    llm_response_json TEXT NULL,
                    input_context_hash TEXT NULL,
                    confidence REAL NOT NULL,
                    extractor_version TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS review_tasks (
                    review_task_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    reviewer TEXT,
                    notes TEXT
                );

                CREATE TABLE IF NOT EXISTS review_actions (
                    review_action_id TEXT PRIMARY KEY,
                    review_task_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    candidate_id TEXT,
                    action_type TEXT NOT NULL,
                    before_json TEXT,
                    after_json TEXT,
                    reviewer TEXT,
                    reason TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memory_items (
                    memory_id TEXT PRIMARY KEY,
                    memory_type TEXT NOT NULL,
                    scope_type TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source_review_action_id TEXT,
                    source_doc_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    usage_count INTEGER NOT NULL DEFAULT 0,
                    last_used_at TEXT,
                    status TEXT NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS table_templates (
                    template_id TEXT PRIMARY KEY,
                    entity_id TEXT,
                    filing_type TEXT,
                    table_title TEXT,
                    normalized_table_title TEXT,
                    header_signature TEXT,
                    row_label_signature TEXT,
                    expected_metrics_json TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source_doc_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS correction_rules (
                    correction_rule_id TEXT PRIMARY KEY,
                    scope_type TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    error_pattern TEXT NOT NULL,
                    correction_json TEXT NOT NULL,
                    source_review_action_id TEXT,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active'
                );

                CREATE TABLE IF NOT EXISTS entity_registry (
                    entity_id TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    alias TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (entity_id, alias)
                );

                CREATE TABLE IF NOT EXISTS metric_registry (
                    metric_code TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    alias TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    category TEXT NOT NULL,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (metric_code, alias)
                );

                CREATE TABLE IF NOT EXISTS entity_registry_suggestions (
                    suggestion_id TEXT PRIMARY KEY,
                    alias TEXT NOT NULL,
                    suggested_entity_id TEXT NULL,
                    suggested_canonical_name TEXT NULL,
                    action TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NULL,
                    source_doc_id TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    llm_provider TEXT NOT NULL,
                    llm_model TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    conflict_flag INTEGER NULL,
                    conflict_reason TEXT NULL,
                    applied_at TEXT NULL,
                    apply_mode TEXT NULL,
                    apply_run_id TEXT NULL,
                    apply_reason TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS metric_registry_suggestions (
                    suggestion_id TEXT PRIMARY KEY,
                    alias TEXT NOT NULL,
                    suggested_metric_code TEXT NULL,
                    suggested_canonical_name TEXT NULL,
                    suggested_tier TEXT NULL,
                    suggested_category TEXT NULL,
                    action TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NULL,
                    source_doc_id TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    llm_provider TEXT NOT NULL,
                    llm_model TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    conflict_flag INTEGER NULL,
                    conflict_reason TEXT NULL,
                    applied_at TEXT NULL,
                    apply_mode TEXT NULL,
                    apply_run_id TEXT NULL,
                    apply_reason TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS prompt_registry (
                    prompt_id TEXT PRIMARY KEY,
                    prompt_type TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    system_prompt TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    constraints_json TEXT NOT NULL,
                    negative_constraints_json TEXT NOT NULL,
                    response_schema_json TEXT NOT NULL,
                    examples_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS prompt_registry_suggestions (
                    suggestion_id TEXT PRIMARY KEY,
                    prompt_type TEXT NOT NULL,
                    system_prompt TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    constraints_json TEXT NOT NULL,
                    negative_constraints_json TEXT NOT NULL,
                    response_schema_json TEXT NOT NULL,
                    examples_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NULL,
                    created_at TEXT NOT NULL,
                    applied_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS structure_pattern_registry (
                    pattern_id TEXT PRIMARY KEY,
                    pattern_type TEXT NOT NULL,
                    signature TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    matcher_json TEXT NOT NULL,
                    examples_json TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    seen_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS structure_pattern_suggestions (
                    suggestion_id TEXT PRIMARY KEY,
                    pattern_type TEXT NOT NULL,
                    signature TEXT NOT NULL,
                    canonical_name TEXT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    reason TEXT NULL,
                    matcher_json TEXT NOT NULL,
                    examples_json TEXT NOT NULL,
                    source_doc_id TEXT NOT NULL,
                    source_block_id TEXT NOT NULL,
                    conflict_flag INTEGER NULL,
                    conflict_reason TEXT NULL,
                    apply_mode TEXT NULL,
                    apply_run_id TEXT NULL,
                    apply_reason TEXT NULL,
                    created_at TEXT NOT NULL,
                    applied_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS structure_pattern_usage_log (
                    usage_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    block_id TEXT NOT NULL,
                    pattern_id TEXT NOT NULL,
                    pattern_type TEXT NOT NULL,
                    matched_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    had_effect INTEGER NOT NULL,
                    effect_type TEXT NOT NULL,
                    unresolved_count INTEGER NOT NULL,
                    event_time_resolved_count INTEGER NOT NULL,
                    candidate_count INTEGER NOT NULL,
                    notes_json TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS structure_pattern_usage_runs (
                    run_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS structure_pattern_block_run_stats (
                    run_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    block_id TEXT NOT NULL,
                    candidate_count INTEGER NOT NULL,
                    unresolved_count INTEGER NOT NULL,
                    event_time_resolved_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, block_id)
                );

                CREATE TABLE IF NOT EXISTS ui_ingest_quality_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    before_json TEXT NOT NULL,
                    after_json TEXT NOT NULL,
                    delta_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    run_id TEXT PRIMARY KEY,
                    benchmark_type TEXT NOT NULL,
                    label TEXT NULL,
                    corpus_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    baseline_run_id TEXT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            self._ensure_columns(
                conn,
                "documents",
                {
                    "filing_type": "TEXT NULL",
                },
            )
            candidate_metadata_columns = {
                "candidate_status": "TEXT NOT NULL DEFAULT 'pending'",
                "filing_type": "TEXT NULL",
                "source_page": "INTEGER NULL",
                "source_text": "TEXT NULL",
                "source_table_cell_json": "TEXT NULL",
                "extraction_method": "TEXT NULL",
                "reason": "TEXT NULL",
                "node_id": "TEXT NULL",
                "section_path_json": "TEXT NULL",
                "retrieval_path_json": "TEXT NULL",
                "prompt_version": "TEXT NULL",
                "llm_model": "TEXT NULL",
                "llm_response_json": "TEXT NULL",
                "input_context_hash": "TEXT NULL",
            }
            self._ensure_columns(
                conn,
                "financial_fact_candidates",
                {
                    "entity_id": "TEXT NULL",
                    "metric_code": "TEXT NULL",
                    "event_time_precision": "TEXT NULL",
                    "event_time_source": "TEXT NULL",
                    **candidate_metadata_columns,
                },
            )
            self._ensure_columns(
                conn,
                "event_candidates",
                {
                    "entity_id": "TEXT NULL",
                    "event_time_precision": "TEXT NULL",
                    "event_time_source": "TEXT NULL",
                    **candidate_metadata_columns,
                },
            )
            self._ensure_columns(
                conn,
                "metric_registry",
                {
                    "tier": "TEXT NOT NULL DEFAULT 'core'",
                },
            )
            self._ensure_columns(
                conn,
                "entity_registry_suggestions",
                {
                    "conflict_flag": "INTEGER NULL",
                    "conflict_reason": "TEXT NULL",
                    "apply_mode": "TEXT NULL",
                    "apply_run_id": "TEXT NULL",
                    "apply_reason": "TEXT NULL",
                },
            )
            self._ensure_columns(
                conn,
                "metric_registry_suggestions",
                {
                    "conflict_flag": "INTEGER NULL",
                    "conflict_reason": "TEXT NULL",
                    "apply_mode": "TEXT NULL",
                    "apply_run_id": "TEXT NULL",
                    "apply_reason": "TEXT NULL",
                },
            )
            self._ensure_columns(
                conn,
                "structure_pattern_usage_log",
                {
                    "run_id": "TEXT NULL",
                    "created_at": "TEXT NULL",
                },
            )
            self._ensure_columns(
                conn,
                "structure_pattern_suggestions",
                {
                    "conflict_flag": "INTEGER NULL",
                    "conflict_reason": "TEXT NULL",
                    "apply_mode": "TEXT NULL",
                    "apply_run_id": "TEXT NULL",
                    "apply_reason": "TEXT NULL",
                    "applied_at": "TEXT NULL",
                    "canonical_name": "TEXT NULL",
                },
            )
            self._seed_registries(conn)

    def upsert_document(self, document: Document) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO documents (
                    doc_id, source_type, title, raw_path, file_hash,
                    filing_type, event_time, publish_time, ingestion_time, version, parser_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.doc_id,
                    document.source_type,
                    document.title,
                    document.raw_path,
                    document.file_hash,
                    document.filing_type,
                    document.event_time,
                    document.publish_time,
                    document.ingestion_time,
                    document.version,
                    document.parser_version,
                ),
            )

    def get_document(self, doc_id: str) -> Document | None:
        row = self._fetch_one("SELECT * FROM documents WHERE doc_id = ?", (doc_id,))
        return Document(**row) if row else None

    def list_documents(self) -> list[Document]:
        return [Document(**row) for row in self._fetch_all("SELECT * FROM documents ORDER BY ingestion_time DESC, doc_id ASC", ())]

    def insert_blocks(self, blocks: Sequence[Block]) -> None:
        self._executemany(
            """
            INSERT INTO blocks (
                block_id, doc_id, block_type, block_index, raw_content,
                page_no, event_time, publish_time, ingestion_time, version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    block.block_id,
                    block.doc_id,
                    block.block_type,
                    block.block_index,
                    block.raw_content,
                    block.page_no,
                    block.event_time,
                    block.publish_time,
                    block.ingestion_time,
                    block.version,
                )
                for block in blocks
            ],
        )

    def list_blocks(self, doc_id: str) -> list[Block]:
        return [Block(**row) for row in self._fetch_all("SELECT * FROM blocks WHERE doc_id = ? ORDER BY block_index", (doc_id,))]

    def insert_chunks(self, chunks: Sequence[Chunk]) -> None:
        self._executemany(
            """
            INSERT INTO chunks (
                chunk_id, doc_id, block_id, chunk_index, text,
                event_time, publish_time, ingestion_time, version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    chunk.chunk_id,
                    chunk.doc_id,
                    chunk.block_id,
                    chunk.chunk_index,
                    chunk.text,
                    chunk.event_time,
                    chunk.publish_time,
                    chunk.ingestion_time,
                    chunk.version,
                )
                for chunk in chunks
            ],
        )

    def list_chunks(self, doc_id: str) -> list[Chunk]:
        return [Chunk(**row) for row in self._fetch_all("SELECT * FROM chunks WHERE doc_id = ? ORDER BY block_id, chunk_index", (doc_id,))]

    def replace_document_nodes(self, doc_id: str, nodes: Sequence[DocumentNode]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM document_nodes WHERE doc_id = ?", (doc_id,))
            if nodes:
                conn.executemany(
                    """
                    INSERT INTO document_nodes (
                        node_id, doc_id, parent_node_id, title, summary, section_path_json,
                        start_block_id, end_block_id, start_block_index, end_block_index,
                        start_page, end_page, node_type, selection_reason, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            node.node_id,
                            node.doc_id,
                            node.parent_node_id,
                            node.title,
                            node.summary,
                            node.section_path_json,
                            node.start_block_id,
                            node.end_block_id,
                            node.start_block_index,
                            node.end_block_index,
                            node.start_page,
                            node.end_page,
                            node.node_type,
                            node.selection_reason,
                            node.created_at,
                            node.updated_at,
                        )
                        for node in nodes
                    ],
                )

    def list_document_nodes(self, doc_id: str) -> list[DocumentNode]:
        return [
            DocumentNode(**row)
            for row in self._fetch_all(
                "SELECT * FROM document_nodes WHERE doc_id = ? ORDER BY start_block_index, end_block_index, node_id",
                (doc_id,),
            )
        ]

    def get_document_node(self, node_id: str) -> DocumentNode | None:
        row = self._fetch_one("SELECT * FROM document_nodes WHERE node_id = ?", (node_id,))
        return DocumentNode(**row) if row else None

    def replace_document_references(self, doc_id: str, references: Sequence[DocumentReference]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM document_references WHERE doc_id = ?", (doc_id,))
            if references:
                conn.executemany(
                    """
                    INSERT INTO document_references (
                        reference_id, doc_id, source_node_id, target_node_id, source_block_id,
                        reference_text, reference_type, target_hint, confidence, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            reference.reference_id,
                            reference.doc_id,
                            reference.source_node_id,
                            reference.target_node_id,
                            reference.source_block_id,
                            reference.reference_text,
                            reference.reference_type,
                            reference.target_hint,
                            reference.confidence,
                            reference.created_at,
                        )
                        for reference in references
                    ],
                )

    def list_document_references(self, doc_id: str) -> list[DocumentReference]:
        return [
            DocumentReference(**row)
            for row in self._fetch_all(
                "SELECT * FROM document_references WHERE doc_id = ? ORDER BY source_block_id, reference_id",
                (doc_id,),
            )
        ]

    def insert_embeddings(self, embeddings: Sequence[EmbeddingRecord]) -> None:
        self._executemany(
            """
            INSERT INTO embedding_records (
                embedding_id, chunk_id, doc_id, vector_model, vector_dim, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    embedding.embedding_id,
                    embedding.chunk_id,
                    embedding.doc_id,
                    embedding.vector_model,
                    embedding.vector_dim,
                    embedding.payload_json,
                )
                for embedding in embeddings
            ],
        )

    def list_embeddings(self, doc_id: str) -> list[EmbeddingRecord]:
        return [EmbeddingRecord(**row) for row in self._fetch_all("SELECT * FROM embedding_records WHERE doc_id = ? ORDER BY chunk_id", (doc_id,))]

    def insert_financial_fact_candidates(self, candidates: Sequence[FinancialFactCandidate]) -> None:
        self._executemany(
            """
            INSERT INTO financial_fact_candidates (
                candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
                event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
                source_doc_id, source_block_id, source_chunk_id,
                candidate_status, filing_type, source_page, source_text, source_table_cell_json,
                extraction_method, reason, node_id, section_path_json, retrieval_path_json,
                prompt_version, llm_model, llm_response_json, input_context_hash,
                confidence, extractor_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    candidate.candidate_id,
                    candidate.entity_id,
                    candidate.entity,
                    candidate.metric,
                    candidate.metric_code,
                    candidate.value,
                    candidate.unit,
                    candidate.period,
                    candidate.event_time,
                    candidate.event_time_precision,
                    candidate.event_time_source,
                    candidate.publish_time,
                    candidate.ingestion_time,
                    candidate.version,
                    candidate.source_doc_id,
                    candidate.source_block_id,
                    candidate.source_chunk_id,
                    candidate.candidate_status,
                    candidate.filing_type,
                    candidate.source_page,
                    candidate.source_text,
                    candidate.source_table_cell_json,
                    candidate.extraction_method,
                    candidate.reason,
                    candidate.node_id,
                    candidate.section_path_json,
                    candidate.retrieval_path_json,
                    candidate.prompt_version,
                    candidate.llm_model,
                    candidate.llm_response_json,
                    candidate.input_context_hash,
                    candidate.confidence,
                    candidate.extractor_version,
                )
                for candidate in candidates
            ],
        )

    def insert_event_candidates(self, candidates: Sequence[EventCandidate]) -> None:
        self._executemany(
            """
            INSERT INTO event_candidates (
                candidate_id, entity_id, entity, event_type, description, event_time, event_time_precision, event_time_source, publish_time,
                ingestion_time, version, source_doc_id, source_block_id,
                source_chunk_id, candidate_status, filing_type, source_page, source_text, source_table_cell_json,
                extraction_method, reason, node_id, section_path_json, retrieval_path_json,
                prompt_version, llm_model, llm_response_json, input_context_hash,
                confidence, extractor_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    candidate.candidate_id,
                    candidate.entity_id,
                    candidate.entity,
                    candidate.event_type,
                    candidate.description,
                    candidate.event_time,
                    candidate.event_time_precision,
                    candidate.event_time_source,
                    candidate.publish_time,
                    candidate.ingestion_time,
                    candidate.version,
                    candidate.source_doc_id,
                    candidate.source_block_id,
                    candidate.source_chunk_id,
                    candidate.candidate_status,
                    candidate.filing_type,
                    candidate.source_page,
                    candidate.source_text,
                    candidate.source_table_cell_json,
                    candidate.extraction_method,
                    candidate.reason,
                    candidate.node_id,
                    candidate.section_path_json,
                    candidate.retrieval_path_json,
                    candidate.prompt_version,
                    candidate.llm_model,
                    candidate.llm_response_json,
                    candidate.input_context_hash,
                    candidate.confidence,
                    candidate.extractor_version,
                )
                for candidate in candidates
            ],
        )

    def list_financial_fact_candidates(self, doc_id: str) -> list[FinancialFactCandidate]:
        return [
            FinancialFactCandidate(**row)
            for row in self._fetch_all(
                "SELECT * FROM financial_fact_candidates WHERE source_doc_id = ? ORDER BY candidate_id",
                (doc_id,),
            )
        ]

    def list_event_candidates(self, doc_id: str) -> list[EventCandidate]:
        return [
            EventCandidate(**row)
            for row in self._fetch_all(
                "SELECT * FROM event_candidates WHERE source_doc_id = ? ORDER BY candidate_id",
                (doc_id,),
            )
        ]

    def list_candidates(
        self,
        *,
        doc_id: str,
        candidate_type: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if candidate_type in (None, "financial_fact", "financial_fact_candidate"):
            rows.extend(
                {
                    **row,
                    "candidate_type": "financial_fact",
                    "raw_metric_label": row.get("metric"),
                }
                for row in self._fetch_all(
                    """
                    SELECT *
                    FROM financial_fact_candidates
                    WHERE source_doc_id = ?
                      AND (? IS NULL OR candidate_status = ?)
                    ORDER BY candidate_id
                    """,
                    (doc_id, status, status),
                )
            )
        if candidate_type in (None, "event", "event_candidate"):
            rows.extend(
                {**row, "candidate_type": "event", "summary": row.get("description")}
                for row in self._fetch_all(
                    """
                    SELECT *
                    FROM event_candidates
                    WHERE source_doc_id = ?
                      AND (? IS NULL OR candidate_status = ?)
                    ORDER BY candidate_id
                    """,
                    (doc_id, status, status),
                )
            )
        return sorted(rows, key=lambda row: (str(row.get("candidate_type")), str(row.get("candidate_id"))))

    def get_candidate(self, candidate_id: str) -> tuple[str, dict[str, Any]] | None:
        row = self._fetch_one("SELECT * FROM financial_fact_candidates WHERE candidate_id = ?", (candidate_id,))
        if row:
            return "financial_fact", {**row, "candidate_type": "financial_fact", "raw_metric_label": row.get("metric")}
        row = self._fetch_one("SELECT * FROM event_candidates WHERE candidate_id = ?", (candidate_id,))
        if row:
            return "event", {**row, "candidate_type": "event", "summary": row.get("description")}
        return None

    def update_candidate_status(self, candidate_id: str, status: str) -> None:
        found = self.get_candidate(candidate_id)
        if found is None:
            raise ValueError(f"Unknown candidate_id: {candidate_id}")
        candidate_type, _ = found
        table = "financial_fact_candidates" if candidate_type == "financial_fact" else "event_candidates"
        with self._connect() as conn:
            conn.execute(f"UPDATE {table} SET candidate_status = ? WHERE candidate_id = ?", (status, candidate_id))

    def insert_review_task(self, task: ReviewTask) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO review_tasks (
                    review_task_id, doc_id, task_type, status, created_at,
                    updated_at, completed_at, reviewer, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.review_task_id,
                    task.doc_id,
                    task.task_type,
                    task.status,
                    task.created_at,
                    task.updated_at,
                    task.completed_at,
                    task.reviewer,
                    task.notes,
                ),
            )

    def get_review_task(self, review_task_id: str) -> ReviewTask | None:
        row = self._fetch_one("SELECT * FROM review_tasks WHERE review_task_id = ?", (review_task_id,))
        return ReviewTask(**row) if row else None

    def list_review_tasks(self, doc_id: str | None = None) -> list[ReviewTask]:
        if doc_id:
            rows = self._fetch_all("SELECT * FROM review_tasks WHERE doc_id = ? ORDER BY created_at DESC", (doc_id,))
        else:
            rows = self._fetch_all("SELECT * FROM review_tasks ORDER BY created_at DESC", ())
        return [ReviewTask(**row) for row in rows]

    def update_review_task(self, task: ReviewTask) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE review_tasks
                SET status = ?, updated_at = ?, completed_at = ?, reviewer = ?, notes = ?
                WHERE review_task_id = ?
                """,
                (task.status, task.updated_at, task.completed_at, task.reviewer, task.notes, task.review_task_id),
            )

    def insert_review_action(self, action: ReviewAction) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO review_actions (
                    review_action_id, review_task_id, doc_id, candidate_id, action_type,
                    before_json, after_json, reviewer, reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action.review_action_id,
                    action.review_task_id,
                    action.doc_id,
                    action.candidate_id,
                    action.action_type,
                    action.before_json,
                    action.after_json,
                    action.reviewer,
                    action.reason,
                    action.created_at,
                ),
            )

    def list_review_actions(self, review_task_id: str) -> list[ReviewAction]:
        return [
            ReviewAction(**row)
            for row in self._fetch_all(
                "SELECT * FROM review_actions WHERE review_task_id = ? ORDER BY created_at, review_action_id",
                (review_task_id,),
            )
        ]

    def get_review_action(self, review_action_id: str) -> ReviewAction | None:
        row = self._fetch_one("SELECT * FROM review_actions WHERE review_action_id = ?", (review_action_id,))
        return ReviewAction(**row) if row else None

    def upsert_memory_item(self, item: MemoryItem) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memory_items (
                    memory_id, memory_type, scope_type, scope_key, content_json, confidence,
                    source_review_action_id, source_doc_id, created_at, updated_at,
                    usage_count, last_used_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.memory_id,
                    item.memory_type,
                    item.scope_type,
                    item.scope_key,
                    item.content_json,
                    item.confidence,
                    item.source_review_action_id,
                    item.source_doc_id,
                    item.created_at,
                    item.updated_at,
                    item.usage_count,
                    item.last_used_at,
                    item.status,
                ),
            )

    def list_memory_items(
        self,
        *,
        entity_id: str | None = None,
        filing_type: str | None = None,
        memory_type: str | None = None,
        status: str | None = "active",
    ) -> list[MemoryItem]:
        where: list[str] = []
        params: list[Any] = []
        if memory_type:
            where.append("memory_type = ?")
            params.append(memory_type)
        if status:
            where.append("status = ?")
            params.append(status)
        if entity_id and filing_type:
            where.append(
                "((scope_type = 'entity_and_filing_type' AND scope_key = ?) OR "
                "(scope_type = 'entity' AND scope_key = ?) OR "
                "(scope_type = 'filing_type' AND scope_key = ?) OR scope_type = 'global')"
            )
            params.extend([f"{entity_id}:{filing_type}", entity_id, filing_type])
        elif entity_id:
            where.append(
                "((scope_type = 'entity' AND scope_key = ?) OR "
                "(scope_type = 'entity_and_filing_type' AND scope_key LIKE ?) OR "
                "scope_type = 'global')"
            )
            params.extend([entity_id, f"{entity_id}:%"])
        elif filing_type:
            where.append("((scope_type = 'filing_type' AND scope_key = ?) OR scope_type = 'global')")
            params.append(filing_type)
        sql = "SELECT * FROM memory_items"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += """
            ORDER BY
              CASE scope_type
                WHEN 'entity_and_filing_type' THEN 1
                WHEN 'entity' THEN 2
                WHEN 'filing_type' THEN 3
                ELSE 4
              END,
              confidence DESC,
              updated_at DESC
        """
        return [MemoryItem(**row) for row in self._fetch_all(sql, tuple(params))]

    def mark_memory_items_used(self, memory_ids: Sequence[str]) -> None:
        ids = [memory_id for memory_id in memory_ids if memory_id]
        if not ids:
            return
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as conn:
            conn.execute(
                f"""
                UPDATE memory_items
                SET usage_count = usage_count + 1,
                    last_used_at = ?
                WHERE memory_id IN ({placeholders})
                """,
                (utc_now_iso(), *ids),
            )

    def upsert_table_template(self, template: TableTemplate) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO table_templates (
                    template_id, entity_id, filing_type, table_title, normalized_table_title,
                    header_signature, row_label_signature, expected_metrics_json,
                    confidence, source_doc_id, created_at, updated_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    template.template_id,
                    template.entity_id,
                    template.filing_type,
                    template.table_title,
                    template.normalized_table_title,
                    template.header_signature,
                    template.row_label_signature,
                    template.expected_metrics_json,
                    template.confidence,
                    template.source_doc_id,
                    template.created_at,
                    template.updated_at,
                    template.status,
                ),
            )

    def list_table_templates(self, *, entity_id: str | None = None, filing_type: str | None = None) -> list[TableTemplate]:
        where: list[str] = ["status = 'active'"]
        params: list[Any] = []
        if entity_id:
            where.append("(entity_id = ? OR entity_id IS NULL)")
            params.append(entity_id)
        if filing_type:
            where.append("(filing_type = ? OR filing_type IS NULL)")
            params.append(filing_type)
        sql = "SELECT * FROM table_templates WHERE " + " AND ".join(where) + " ORDER BY confidence DESC, updated_at DESC"
        return [TableTemplate(**row) for row in self._fetch_all(sql, tuple(params))]

    def upsert_correction_rule(self, rule: CorrectionRule) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO correction_rules (
                    correction_rule_id, scope_type, scope_key, error_pattern, correction_json,
                    source_review_action_id, confidence, created_at, updated_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rule.correction_rule_id,
                    rule.scope_type,
                    rule.scope_key,
                    rule.error_pattern,
                    rule.correction_json,
                    rule.source_review_action_id,
                    rule.confidence,
                    rule.created_at,
                    rule.updated_at,
                    rule.status,
                ),
            )

    def list_correction_rules(
        self,
        *,
        entity_id: str | None = None,
        filing_type: str | None = None,
        status: str = "active",
    ) -> list[CorrectionRule]:
        where = ["status = ?"]
        params: list[Any] = [status]
        if entity_id and filing_type:
            where.append(
                "((scope_type = 'entity_and_filing_type' AND scope_key = ?) OR "
                "(scope_type = 'entity' AND scope_key = ?) OR "
                "(scope_type = 'filing_type' AND scope_key = ?) OR scope_type = 'global')"
            )
            params.extend([f"{entity_id}:{filing_type}", entity_id, filing_type])
        elif entity_id:
            where.append(
                "((scope_type = 'entity' AND scope_key = ?) OR "
                "(scope_type = 'entity_and_filing_type' AND scope_key LIKE ?) OR "
                "scope_type = 'global')"
            )
            params.extend([entity_id, f"{entity_id}:%"])
        elif filing_type:
            where.append("((scope_type = 'filing_type' AND scope_key = ?) OR scope_type = 'global')")
            params.append(filing_type)
        sql = "SELECT * FROM correction_rules WHERE " + " AND ".join(where) + " ORDER BY confidence DESC, updated_at DESC"
        return [CorrectionRule(**row) for row in self._fetch_all(sql, tuple(params))]

    def list_entity_registry(self) -> list[dict[str, Any]]:
        return self._fetch_all(
            """
            SELECT entity_id, canonical_name, alias, status, updated_at
            FROM entity_registry
            ORDER BY entity_id, alias
            """,
            (),
        )

    def list_metric_registry(self) -> list[dict[str, Any]]:
        return self._fetch_all(
            """
            SELECT metric_code, canonical_name, alias, tier, category, status, updated_at
            FROM metric_registry
            ORDER BY tier, metric_code, alias
            """,
            (),
        )

    def list_prompt_registry(
        self,
        *,
        prompt_type: str | None = None,
        status: str | None = None,
    ) -> list[PromptRegistryRecord]:
        where = []
        params: list[Any] = []
        if prompt_type:
            where.append("prompt_type = ?")
            params.append(prompt_type)
        if status:
            where.append("status = ?")
            params.append(status)
        sql = "SELECT * FROM prompt_registry"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY prompt_type ASC, version DESC, updated_at DESC"
        return [PromptRegistryRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_active_prompt_registry_record(self, prompt_type: str) -> PromptRegistryRecord | None:
        row = self._fetch_one(
            """
            SELECT *
            FROM prompt_registry
            WHERE prompt_type = ? AND status = 'active'
            ORDER BY version DESC, updated_at DESC, prompt_id DESC
            LIMIT 1
            """,
            (prompt_type,),
        )
        return PromptRegistryRecord(**row) if row else None

    def get_prompt_registry_record(self, prompt_id: str) -> PromptRegistryRecord | None:
        row = self._fetch_one(
            "SELECT * FROM prompt_registry WHERE prompt_id = ?",
            (prompt_id,),
        )
        return PromptRegistryRecord(**row) if row else None

    def upsert_prompt_registry_record(self, record: PromptRegistryRecord) -> None:
        with self._connect() as conn:
            if record.status == "active":
                conn.execute(
                    "UPDATE prompt_registry SET status = 'archived', updated_at = ? WHERE prompt_type = ? AND prompt_id != ? AND status = 'active'",
                    (record.updated_at, record.prompt_type, record.prompt_id),
                )
            conn.execute(
                """
                INSERT OR REPLACE INTO prompt_registry (
                    prompt_id, prompt_type, version, system_prompt, goal,
                    constraints_json, negative_constraints_json, response_schema_json,
                    examples_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.prompt_id,
                    record.prompt_type,
                    record.version,
                    record.system_prompt,
                    record.goal,
                    record.constraints_json,
                    record.negative_constraints_json,
                    record.response_schema_json,
                    record.examples_json,
                    record.status,
                    record.created_at,
                    record.updated_at,
                ),
            )

    def activate_prompt_registry_record(self, prompt_id: str) -> PromptRegistryRecord:
        existing = self.get_prompt_registry_record(prompt_id)
        if existing is None:
            raise ValueError(f"Unknown prompt_id: {prompt_id}")
        now = utc_now_iso()
        updated = existing.model_copy(update={"status": "active", "updated_at": now})
        self.upsert_prompt_registry_record(updated)
        return updated

    def list_prompt_registry_suggestions(
        self,
        *,
        prompt_type: str | None = None,
        status: str | None = None,
    ) -> list[PromptSuggestionRecord]:
        where = []
        params: list[Any] = []
        if prompt_type:
            where.append("prompt_type = ?")
            params.append(prompt_type)
        if status:
            where.append("status = ?")
            params.append(status)
        sql = "SELECT * FROM prompt_registry_suggestions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC, prompt_type ASC"
        return [PromptSuggestionRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def insert_benchmark_run(self, record: BenchmarkRunRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO benchmark_runs (
                    run_id, benchmark_type, label, corpus_json,
                    metrics_json, baseline_run_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.run_id,
                    record.benchmark_type,
                    record.label,
                    record.corpus_json,
                    record.metrics_json,
                    record.baseline_run_id,
                    record.created_at,
                ),
            )

    def get_benchmark_run(self, run_id: str) -> BenchmarkRunRecord | None:
        row = self._fetch_one(
            "SELECT * FROM benchmark_runs WHERE run_id = ?",
            (run_id,),
        )
        return BenchmarkRunRecord(**row) if row else None

    def list_benchmark_runs(
        self,
        *,
        benchmark_type: str | None = None,
        limit: int = 20,
    ) -> list[BenchmarkRunRecord]:
        params: list[Any] = []
        sql = "SELECT * FROM benchmark_runs"
        if benchmark_type:
            sql += " WHERE benchmark_type = ?"
            params.append(benchmark_type)
        sql += " ORDER BY created_at DESC, run_id DESC LIMIT ?"
        params.append(limit)
        return [BenchmarkRunRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def insert_entity_registry_suggestions(self, suggestions: Sequence[EntityRegistrySuggestion]) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO entity_registry_suggestions (
                suggestion_id, alias, suggested_entity_id, suggested_canonical_name,
                action, confidence, status, reason, source_doc_id, evidence_json,
                llm_provider, llm_model, created_at, conflict_flag, conflict_reason,
                applied_at, apply_mode, apply_run_id, apply_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    suggestion.suggestion_id,
                    suggestion.alias,
                    suggestion.suggested_entity_id,
                    suggestion.suggested_canonical_name,
                    suggestion.action,
                    suggestion.confidence,
                    suggestion.status,
                    suggestion.reason,
                    suggestion.source_doc_id,
                    suggestion.evidence_json,
                    suggestion.llm_provider,
                    suggestion.llm_model,
                    suggestion.created_at,
                    int(suggestion.conflict_flag) if suggestion.conflict_flag is not None else None,
                    suggestion.conflict_reason,
                    suggestion.applied_at,
                    suggestion.apply_mode,
                    suggestion.apply_run_id,
                    suggestion.apply_reason,
                )
                for suggestion in suggestions
            ],
        )

    def insert_metric_registry_suggestions(self, suggestions: Sequence[MetricRegistrySuggestion]) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO metric_registry_suggestions (
                suggestion_id, alias, suggested_metric_code, suggested_canonical_name,
                suggested_tier, suggested_category, action, confidence, status, reason,
                source_doc_id, evidence_json, llm_provider, llm_model, created_at,
                conflict_flag, conflict_reason, applied_at, apply_mode, apply_run_id, apply_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    suggestion.suggestion_id,
                    suggestion.alias,
                    suggestion.suggested_metric_code,
                    suggestion.suggested_canonical_name,
                    suggestion.suggested_tier,
                    suggestion.suggested_category,
                    suggestion.action,
                    suggestion.confidence,
                    suggestion.status,
                    suggestion.reason,
                    suggestion.source_doc_id,
                    suggestion.evidence_json,
                    suggestion.llm_provider,
                    suggestion.llm_model,
                    suggestion.created_at,
                    int(suggestion.conflict_flag) if suggestion.conflict_flag is not None else None,
                    suggestion.conflict_reason,
                    suggestion.applied_at,
                    suggestion.apply_mode,
                    suggestion.apply_run_id,
                    suggestion.apply_reason,
                )
                for suggestion in suggestions
            ],
        )

    def list_entity_registry_suggestions(
        self,
        source_doc_id: str | None = None,
        status: str | None = None,
        action: str | None = None,
    ) -> list[EntityRegistrySuggestion]:
        where = []
        params: list[Any] = []
        if source_doc_id:
            where.append("source_doc_id = ?")
            params.append(source_doc_id)
        if status:
            where.append("status = ?")
            params.append(status)
        if action:
            where.append("action = ?")
            params.append(action)
        sql = "SELECT * FROM entity_registry_suggestions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC, alias ASC"
        return [EntityRegistrySuggestion(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_entity_registry_suggestion(self, suggestion_id: str) -> EntityRegistrySuggestion | None:
        row = self._fetch_one(
            "SELECT * FROM entity_registry_suggestions WHERE suggestion_id = ?",
            (suggestion_id,),
        )
        return EntityRegistrySuggestion(**row) if row else None

    def list_metric_registry_suggestions(
        self,
        source_doc_id: str | None = None,
        status: str | None = None,
        action: str | None = None,
    ) -> list[MetricRegistrySuggestion]:
        where = []
        params: list[Any] = []
        if source_doc_id:
            where.append("source_doc_id = ?")
            params.append(source_doc_id)
        if status:
            where.append("status = ?")
            params.append(status)
        if action:
            where.append("action = ?")
            params.append(action)
        sql = "SELECT * FROM metric_registry_suggestions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC, alias ASC"
        return [MetricRegistrySuggestion(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_metric_registry_suggestion(self, suggestion_id: str) -> MetricRegistrySuggestion | None:
        row = self._fetch_one(
            "SELECT * FROM metric_registry_suggestions WHERE suggestion_id = ?",
            (suggestion_id,),
        )
        return MetricRegistrySuggestion(**row) if row else None

    def list_structure_pattern_registry(
        self,
        *,
        pattern_type: str | None = None,
        status: str | None = None,
    ) -> list[StructurePatternRegistryRecord]:
        where = []
        params: list[Any] = []
        if pattern_type:
            where.append("pattern_type = ?")
            params.append(pattern_type)
        if status:
            where.append("status = ?")
            params.append(status)
        sql = "SELECT * FROM structure_pattern_registry"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY pattern_type, canonical_name, signature"
        return [StructurePatternRegistryRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_structure_pattern_registry_record(self, pattern_id: str) -> StructurePatternRegistryRecord | None:
        row = self._fetch_one(
            "SELECT * FROM structure_pattern_registry WHERE pattern_id = ?",
            (pattern_id,),
        )
        return StructurePatternRegistryRecord(**row) if row else None

    def insert_structure_pattern_registry_records(
        self,
        records: Sequence[StructurePatternRegistryRecord],
    ) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO structure_pattern_registry (
                pattern_id, pattern_type, signature, canonical_name, status,
                matcher_json, examples_json, first_seen_at, last_seen_at,
                seen_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    record.pattern_id,
                    record.pattern_type,
                    record.signature,
                    record.canonical_name,
                    record.status,
                    record.matcher_json,
                    record.examples_json,
                    record.first_seen_at,
                    record.last_seen_at,
                    record.seen_count,
                    record.created_at,
                    record.updated_at,
                )
                for record in records
            ],
        )

    def list_structure_pattern_suggestions(
        self,
        *,
        pattern_type: str | None = None,
        source_doc_id: str | None = None,
        status: str | None = None,
        action: str | None = None,
    ) -> list[StructurePatternSuggestionRecord]:
        where = []
        params: list[Any] = []
        if pattern_type:
            where.append("pattern_type = ?")
            params.append(pattern_type)
        if source_doc_id:
            where.append("source_doc_id = ?")
            params.append(source_doc_id)
        if status:
            where.append("status = ?")
            params.append(status)
        if action:
            where.append("action = ?")
            params.append(action)
        sql = "SELECT * FROM structure_pattern_suggestions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC, pattern_type ASC, signature ASC"
        return [StructurePatternSuggestionRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_structure_pattern_suggestion(self, suggestion_id: str) -> StructurePatternSuggestionRecord | None:
        row = self._fetch_one(
            "SELECT * FROM structure_pattern_suggestions WHERE suggestion_id = ?",
            (suggestion_id,),
        )
        return StructurePatternSuggestionRecord(**row) if row else None

    def insert_structure_pattern_suggestions(
        self,
        suggestions: Sequence[StructurePatternSuggestionRecord],
    ) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO structure_pattern_suggestions (
                suggestion_id, pattern_type, signature, canonical_name, action,
                status, confidence, reason, matcher_json, examples_json,
                source_doc_id, source_block_id, conflict_flag, conflict_reason,
                apply_mode, apply_run_id, apply_reason, created_at, applied_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    suggestion.suggestion_id,
                    suggestion.pattern_type,
                    suggestion.signature,
                    suggestion.canonical_name,
                    suggestion.action,
                    suggestion.status,
                    suggestion.confidence,
                    suggestion.reason,
                    suggestion.matcher_json,
                    suggestion.examples_json,
                    suggestion.source_doc_id,
                    suggestion.source_block_id,
                    int(suggestion.conflict_flag) if suggestion.conflict_flag is not None else None,
                    suggestion.conflict_reason,
                    suggestion.apply_mode,
                    suggestion.apply_run_id,
                    suggestion.apply_reason,
                    suggestion.created_at,
                    suggestion.applied_at,
                )
                for suggestion in suggestions
            ],
        )

    def add_structure_pattern_registry_record(
        self,
        *,
        pattern_type: str,
        signature: str,
        canonical_name: str,
        matcher_json: str,
        examples_json: str,
        status: str = "accepted",
        pattern_id: str | None = None,
    ) -> StructurePatternRegistryRecord:
        now = utc_now_iso()
        existing = self._fetch_one(
            """
            SELECT * FROM structure_pattern_registry
            WHERE pattern_type = ? AND signature = ?
            """,
            (pattern_type, signature),
        )
        record = StructurePatternRegistryRecord(
            pattern_id=pattern_id or (existing["pattern_id"] if existing else f"spr_{signature[:24]}"),
            pattern_type=pattern_type,  # type: ignore[arg-type]
            signature=signature,
            canonical_name=canonical_name,
            status=status,  # type: ignore[arg-type]
            matcher_json=matcher_json,
            examples_json=examples_json,
            first_seen_at=existing["first_seen_at"] if existing else now,
            last_seen_at=now,
            seen_count=(int(existing["seen_count"]) + 1) if existing else 1,
            created_at=existing["created_at"] if existing else now,
            updated_at=now,
        )
        self.insert_structure_pattern_registry_records([record])
        return record

    def mark_structure_pattern_suggestion_applied(
        self,
        suggestion_id: str,
        *,
        status: str = "applied",
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE structure_pattern_suggestions
                SET status = ?,
                    applied_at = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?,
                    conflict_flag = 0,
                    conflict_reason = NULL
                WHERE suggestion_id = ?
                """,
                (status, utc_now_iso(), apply_mode, apply_run_id, apply_reason, suggestion_id),
            )

    def update_structure_pattern_suggestion_state(
        self,
        suggestion_id: str,
        *,
        status: str,
        conflict_flag: bool | None = None,
        conflict_reason: str | None = None,
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE structure_pattern_suggestions
                SET status = ?,
                    conflict_flag = ?,
                    conflict_reason = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?
                WHERE suggestion_id = ?
                """,
                (
                    status,
                    int(conflict_flag) if conflict_flag is not None else None,
                    conflict_reason,
                    apply_mode,
                    apply_run_id,
                    apply_reason,
                    suggestion_id,
                ),
            )

    def list_structure_pattern_suggestion_frequencies(
        self,
        *,
        pattern_type: str | None = None,
        source_doc_id: str | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        where = []
        params: list[Any] = []
        if pattern_type:
            where.append("pattern_type = ?")
            params.append(pattern_type)
        if source_doc_id:
            where.append("source_doc_id = ?")
            params.append(source_doc_id)
        sql = """
            SELECT
                pattern_type,
                signature,
                COUNT(*) AS occurrence_count,
                COUNT(DISTINCT source_doc_id) AS doc_count,
                GROUP_CONCAT(DISTINCT source_doc_id) AS sample_doc_ids
            FROM structure_pattern_suggestions
        """
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += """
            GROUP BY pattern_type, signature
            ORDER BY occurrence_count DESC, pattern_type ASC, signature ASC
            LIMIT ?
        """
        params.append(limit)
        rows = self._fetch_all(sql, tuple(params))
        for row in rows:
            sample_doc_ids = row.get("sample_doc_ids") or ""
            row["sample_doc_ids"] = [value for value in sample_doc_ids.split(",") if value]
        return rows

    def create_structure_pattern_usage_run(self, doc_id: str, *, run_id: str, created_at: str) -> StructurePatternUsageRunRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO structure_pattern_usage_runs (
                    run_id, doc_id, created_at, completed_at
                ) VALUES (?, ?, ?, NULL)
                """,
                (run_id, doc_id, created_at),
            )
        return StructurePatternUsageRunRecord(
            run_id=run_id,
            doc_id=doc_id,
            created_at=created_at,
            completed_at=None,
        )

    def complete_structure_pattern_usage_run(self, run_id: str, *, completed_at: str | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE structure_pattern_usage_runs
                SET completed_at = ?
                WHERE run_id = ?
                """,
                (completed_at or utc_now_iso(), run_id),
            )

    def list_structure_pattern_usage_runs(self, *, doc_id: str | None = None) -> list[StructurePatternUsageRunRecord]:
        where = []
        params: list[Any] = []
        if doc_id:
            where.append("doc_id = ?")
            params.append(doc_id)
        sql = "SELECT * FROM structure_pattern_usage_runs"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += """
            ORDER BY
                CASE WHEN completed_at IS NULL THEN 1 ELSE 0 END ASC,
                COALESCE(completed_at, created_at) DESC,
                created_at DESC,
                rowid DESC
        """
        return [StructurePatternUsageRunRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def get_latest_structure_pattern_usage_run_for_doc(self, doc_id: str) -> StructurePatternUsageRunRecord | None:
        rows = self.list_structure_pattern_usage_runs(doc_id=doc_id)
        return rows[0] if rows else None

    def get_latest_structure_pattern_usage_runs_global(self) -> list[StructurePatternUsageRunRecord]:
        rows = self._fetch_all(
            """
            WITH ranked AS (
                SELECT
                    run_id,
                    doc_id,
                    created_at,
                    completed_at,
                    ROW_NUMBER() OVER (
                        PARTITION BY doc_id
                        ORDER BY
                            CASE WHEN completed_at IS NULL THEN 1 ELSE 0 END ASC,
                            COALESCE(completed_at, created_at) DESC,
                            created_at DESC,
                            rowid DESC
                    ) AS rn
                FROM structure_pattern_usage_runs
            )
            SELECT run_id, doc_id, created_at, completed_at
            FROM ranked
            WHERE rn = 1
            ORDER BY COALESCE(completed_at, created_at) DESC, doc_id ASC
            """,
            (),
        )
        return [StructurePatternUsageRunRecord(**row) for row in rows]

    def insert_structure_pattern_usage_logs(
        self,
        rows: Sequence[StructurePatternUsageLogRecord],
    ) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO structure_pattern_usage_log (
                usage_id, run_id, doc_id, block_id, pattern_id, pattern_type, matched_at,
                created_at, had_effect, effect_type, unresolved_count, event_time_resolved_count,
                candidate_count, notes_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row.usage_id,
                    row.run_id,
                    row.doc_id,
                    row.block_id,
                    row.pattern_id,
                    row.pattern_type,
                    row.matched_at,
                    row.created_at or row.matched_at or utc_now_iso(),
                    1 if row.had_effect else 0,
                    row.effect_type,
                    row.unresolved_count,
                    row.event_time_resolved_count,
                    row.candidate_count,
                    row.notes_json,
                )
                for row in rows
            ],
        )

    def list_structure_pattern_usage_logs(
        self,
        *,
        doc_id: str | None = None,
        pattern_type: str | None = None,
        run_id: str | None = None,
    ) -> list[StructurePatternUsageLogRecord]:
        where = []
        params: list[Any] = []
        if doc_id:
            where.append("doc_id = ?")
            params.append(doc_id)
        if pattern_type:
            where.append("pattern_type = ?")
            params.append(pattern_type)
        if run_id:
            where.append("run_id = ?")
            params.append(run_id)
        sql = "SELECT * FROM structure_pattern_usage_log"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY COALESCE(created_at, matched_at) DESC, block_id ASC, pattern_type ASC"
        return [StructurePatternUsageLogRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def query_structure_pattern_usage_logs(
        self,
        *,
        doc_id: str | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
        pattern_type: str | None = None,
    ) -> list[StructurePatternUsageLogRecord]:
        scope = self._resolve_usage_run_scope(doc_id=doc_id, run_id=run_id, all_runs=all_runs)
        if scope["legacy_mode"]:
            return self.list_structure_pattern_usage_logs(doc_id=doc_id, pattern_type=pattern_type)
        rows: list[StructurePatternUsageLogRecord] = []
        for current_run_id in scope["run_ids"]:
            rows.extend(self.list_structure_pattern_usage_logs(doc_id=doc_id, pattern_type=pattern_type, run_id=current_run_id))
        rows.sort(key=lambda row: ((row.created_at or row.matched_at or ""), row.block_id, row.pattern_type), reverse=True)
        return rows

    def insert_structure_pattern_block_run_stats(
        self,
        rows: Sequence[StructurePatternBlockRunStatRecord],
    ) -> None:
        self._executemany(
            """
            INSERT OR REPLACE INTO structure_pattern_block_run_stats (
                run_id, doc_id, block_id, candidate_count, unresolved_count,
                event_time_resolved_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row.run_id,
                    row.doc_id,
                    row.block_id,
                    row.candidate_count,
                    row.unresolved_count,
                    row.event_time_resolved_count,
                    row.created_at,
                )
                for row in rows
            ],
        )

    def list_structure_pattern_block_run_stats(
        self,
        *,
        doc_id: str | None = None,
        run_id: str | None = None,
    ) -> list[StructurePatternBlockRunStatRecord]:
        where = []
        params: list[Any] = []
        if doc_id:
            where.append("doc_id = ?")
            params.append(doc_id)
        if run_id:
            where.append("run_id = ?")
            params.append(run_id)
        sql = "SELECT * FROM structure_pattern_block_run_stats"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at DESC, block_id ASC"
        return [StructurePatternBlockRunStatRecord(**row) for row in self._fetch_all(sql, tuple(params))]

    def _resolve_usage_run_scope(
        self,
        *,
        doc_id: str | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
    ) -> dict[str, Any]:
        if run_id:
            run_row = self._fetch_one(
                "SELECT run_id, doc_id, created_at, completed_at FROM structure_pattern_usage_runs WHERE run_id = ?",
                (run_id,),
            )
            return {
                "run_scope": "explicit",
                "run_ids": [run_id] if run_row else [],
                "run_count": 1 if run_row else 0,
                "legacy_mode": False,
            }
        if all_runs:
            where = []
            params: list[Any] = []
            if doc_id:
                where.append("doc_id = ?")
                params.append(doc_id)
            sql = "SELECT run_id FROM structure_pattern_usage_runs"
            if where:
                sql += " WHERE " + " AND ".join(where)
            rows = self._fetch_all(sql, tuple(params))
            return {
                "run_scope": "all_runs",
                "run_ids": [str(row["run_id"]) for row in rows],
                "run_count": len(rows),
                "legacy_mode": False,
            }
        if doc_id:
            latest = self.get_latest_structure_pattern_usage_run_for_doc(doc_id)
            if latest:
                return {
                    "run_scope": "latest",
                    "run_ids": [latest.run_id],
                    "run_count": 1,
                    "legacy_mode": False,
                }
            return {
                "run_scope": "latest",
                "run_ids": [],
                "run_count": 0,
                "legacy_mode": True,
            }
        latest_rows = self.get_latest_structure_pattern_usage_runs_global()
        if latest_rows:
            return {
                "run_scope": "latest",
                "run_ids": [row.run_id for row in latest_rows],
                "run_count": len(latest_rows),
                "legacy_mode": False,
            }
        return {
            "run_scope": "latest",
            "run_ids": [],
            "run_count": 0,
            "legacy_mode": True,
        }

    def get_structure_pattern_stats(
        self,
        *,
        doc_id: str | None = None,
        pattern_type: str | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
    ) -> dict[str, Any]:
        scope = self._resolve_usage_run_scope(doc_id=doc_id, run_id=run_id, all_runs=all_runs)
        if scope["legacy_mode"]:
            return self._get_structure_pattern_stats_legacy(doc_id=doc_id, pattern_type=pattern_type, run_scope=scope["run_scope"], run_count=scope["run_count"])
        run_ids = scope["run_ids"]
        if not run_ids:
            return {
                "run_scope": scope["run_scope"],
                "run_count": scope["run_count"],
                "total_table_blocks": 0,
                "matched_table_blocks": 0,
                "pattern_hit_rate": 0.0,
                "accepted_pattern_hits": 0,
                "accepted_pattern_effect_hits": 0,
                "accepted_pattern_usage_rate": 0.0,
                "by_pattern_type": [],
            }
        placeholders = ", ".join("?" for _ in run_ids)
        total_blocks_row = self._fetch_one(
            f"SELECT COUNT(*) AS count FROM structure_pattern_block_run_stats WHERE run_id IN ({placeholders})",
            tuple(run_ids),
        ) or {"count": 0}
        usage_where = [f"run_id IN ({placeholders})"]
        usage_params: list[Any] = list(run_ids)
        if pattern_type:
            usage_where.append("pattern_type = ?")
            usage_params.append(pattern_type)
        usage_sql = """
            SELECT
                COUNT(*) AS accepted_pattern_hits,
                COUNT(DISTINCT run_id || '|' || block_id) AS matched_table_blocks,
                SUM(CASE WHEN had_effect = 1 THEN 1 ELSE 0 END) AS accepted_pattern_effect_hits
            FROM structure_pattern_usage_log
            WHERE
        """ + " AND ".join(usage_where)
        usage_row = self._fetch_one(usage_sql, tuple(usage_params)) or {}
        by_type_sql = """
            SELECT
                pattern_type,
                COUNT(*) AS accepted_pattern_hits,
                COUNT(DISTINCT run_id || '|' || block_id) AS matched_table_blocks,
                SUM(CASE WHEN had_effect = 1 THEN 1 ELSE 0 END) AS accepted_pattern_effect_hits
            FROM structure_pattern_usage_log
            WHERE
        """ + " AND ".join(usage_where) + " GROUP BY pattern_type ORDER BY pattern_type"
        by_type_rows = self._fetch_all(by_type_sql, tuple(usage_params))
        total_table_blocks = int(total_blocks_row.get("count") or 0)
        matched_table_blocks = int(usage_row.get("matched_table_blocks") or 0)
        accepted_pattern_hits = int(usage_row.get("accepted_pattern_hits") or 0)
        accepted_pattern_effect_hits = int(usage_row.get("accepted_pattern_effect_hits") or 0)
        return {
            "run_scope": scope["run_scope"],
            "run_count": scope["run_count"],
            "total_table_blocks": total_table_blocks,
            "matched_table_blocks": matched_table_blocks,
            "pattern_hit_rate": round(matched_table_blocks / total_table_blocks, 4) if total_table_blocks else 0.0,
            "accepted_pattern_hits": accepted_pattern_hits,
            "accepted_pattern_effect_hits": accepted_pattern_effect_hits,
            "accepted_pattern_usage_rate": round(accepted_pattern_effect_hits / accepted_pattern_hits, 4) if accepted_pattern_hits else 0.0,
            "by_pattern_type": [
                {
                    "pattern_type": row["pattern_type"],
                    "accepted_pattern_hits": int(row.get("accepted_pattern_hits") or 0),
                    "matched_table_blocks": int(row.get("matched_table_blocks") or 0),
                    "accepted_pattern_effect_hits": int(row.get("accepted_pattern_effect_hits") or 0),
                    "pattern_hit_rate": round(int(row.get("matched_table_blocks") or 0) / total_table_blocks, 4) if total_table_blocks else 0.0,
                    "accepted_pattern_usage_rate": round(
                        int(row.get("accepted_pattern_effect_hits") or 0) / int(row.get("accepted_pattern_hits") or 1),
                        4,
                    ) if int(row.get("accepted_pattern_hits") or 0) else 0.0,
                }
                for row in by_type_rows
            ],
        }

    def _get_structure_pattern_stats_legacy(
        self,
        *,
        doc_id: str | None = None,
        pattern_type: str | None = None,
        run_scope: str,
        run_count: int,
    ) -> dict[str, Any]:
        block_where = ["block_type = 'table'"]
        block_params: list[Any] = []
        usage_where = []
        usage_params: list[Any] = []
        if doc_id:
            block_where.append("doc_id = ?")
            block_params.append(doc_id)
            usage_where.append("doc_id = ?")
            usage_params.append(doc_id)
        if pattern_type:
            usage_where.append("pattern_type = ?")
            usage_params.append(pattern_type)

        total_table_blocks_row = self._fetch_one(
            "SELECT COUNT(*) AS count FROM blocks WHERE " + " AND ".join(block_where),
            tuple(block_params),
        ) or {"count": 0}
        usage_sql = """
            SELECT
                COUNT(*) AS accepted_pattern_hits,
                COUNT(DISTINCT block_id) AS matched_table_blocks,
                SUM(CASE WHEN had_effect = 1 THEN 1 ELSE 0 END) AS accepted_pattern_effect_hits
            FROM structure_pattern_usage_log
        """
        if usage_where:
            usage_sql += " WHERE " + " AND ".join(usage_where)
        usage_row = self._fetch_one(usage_sql, tuple(usage_params)) or {}
        by_type_sql = """
            SELECT
                pattern_type,
                COUNT(*) AS accepted_pattern_hits,
                COUNT(DISTINCT block_id) AS matched_table_blocks,
                SUM(CASE WHEN had_effect = 1 THEN 1 ELSE 0 END) AS accepted_pattern_effect_hits
            FROM structure_pattern_usage_log
        """
        if usage_where:
            by_type_sql += " WHERE " + " AND ".join(usage_where)
        by_type_sql += " GROUP BY pattern_type ORDER BY pattern_type"
        by_type_rows = self._fetch_all(by_type_sql, tuple(usage_params))
        total_table_blocks = int(total_table_blocks_row.get("count") or 0)
        matched_table_blocks = int(usage_row.get("matched_table_blocks") or 0)
        accepted_pattern_hits = int(usage_row.get("accepted_pattern_hits") or 0)
        accepted_pattern_effect_hits = int(usage_row.get("accepted_pattern_effect_hits") or 0)
        return {
            "run_scope": run_scope,
            "run_count": run_count,
            "total_table_blocks": total_table_blocks,
            "matched_table_blocks": matched_table_blocks,
            "pattern_hit_rate": round(matched_table_blocks / total_table_blocks, 4) if total_table_blocks else 0.0,
            "accepted_pattern_hits": accepted_pattern_hits,
            "accepted_pattern_effect_hits": accepted_pattern_effect_hits,
            "accepted_pattern_usage_rate": round(accepted_pattern_effect_hits / accepted_pattern_hits, 4)
            if accepted_pattern_hits
            else 0.0,
            "by_pattern_type": [
                {
                    "pattern_type": row["pattern_type"],
                    "accepted_pattern_hits": int(row.get("accepted_pattern_hits") or 0),
                    "matched_table_blocks": int(row.get("matched_table_blocks") or 0),
                    "accepted_pattern_effect_hits": int(row.get("accepted_pattern_effect_hits") or 0),
                    "pattern_hit_rate": round(int(row.get("matched_table_blocks") or 0) / total_table_blocks, 4)
                    if total_table_blocks
                    else 0.0,
                    "accepted_pattern_usage_rate": round(
                        int(row.get("accepted_pattern_effect_hits") or 0) / int(row.get("accepted_pattern_hits") or 1),
                        4,
                    )
                    if int(row.get("accepted_pattern_hits") or 0)
                    else 0.0,
                }
                for row in by_type_rows
            ],
        }

    def get_structure_pattern_quality(
        self,
        *,
        doc_id: str | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
    ) -> dict[str, Any]:
        scope = self._resolve_usage_run_scope(doc_id=doc_id, run_id=run_id, all_runs=all_runs)
        if scope["legacy_mode"]:
            result = self._get_structure_pattern_quality_legacy(doc_id=doc_id)
            result["run_scope"] = scope["run_scope"]
            result["run_count"] = scope["run_count"]
            return result
        run_ids = scope["run_ids"]
        if not run_ids:
            return {
                "run_scope": scope["run_scope"],
                "run_count": scope["run_count"],
                "avg_unresolved_with_pattern": 0.0,
                "avg_unresolved_without_pattern": 0.0,
                "unresolved_delta": 0.0,
                "event_time_coverage_with_pattern": 0.0,
                "event_time_coverage_without_pattern": 0.0,
            }
        placeholders = ", ".join("?" for _ in run_ids)
        sql = f"""
            WITH scoped_blocks AS (
                SELECT run_id, doc_id, block_id, candidate_count, unresolved_count, event_time_resolved_count
                FROM structure_pattern_block_run_stats
                WHERE run_id IN ({placeholders})
            ),
            pattern_blocks AS (
                SELECT DISTINCT run_id, block_id
                FROM structure_pattern_usage_log
                WHERE run_id IN ({placeholders})
            ),
            block_stats AS (
                SELECT
                    sb.run_id,
                    sb.block_id,
                    CASE WHEN pb.block_id IS NULL THEN 0 ELSE 1 END AS has_pattern,
                    sb.unresolved_count,
                    sb.candidate_count,
                    sb.event_time_resolved_count
                FROM scoped_blocks sb
                LEFT JOIN pattern_blocks pb
                  ON pb.run_id = sb.run_id AND pb.block_id = sb.block_id
            )
            SELECT
                AVG(CASE WHEN has_pattern = 1 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_with_pattern,
                AVG(CASE WHEN has_pattern = 0 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_without_pattern,
                AVG(CASE WHEN has_pattern = 1 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_with_pattern,
                AVG(CASE WHEN has_pattern = 0 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_without_pattern
            FROM block_stats
        """
        quality_row = self._fetch_one(sql, tuple(run_ids + run_ids)) or {}
        avg_with = float(quality_row.get("avg_unresolved_with_pattern") or 0.0)
        avg_without = float(quality_row.get("avg_unresolved_without_pattern") or 0.0)
        return {
            "run_scope": scope["run_scope"],
            "run_count": scope["run_count"],
            "avg_unresolved_with_pattern": round(avg_with, 4),
            "avg_unresolved_without_pattern": round(avg_without, 4),
            "unresolved_delta": round(avg_without - avg_with, 4),
            "event_time_coverage_with_pattern": round(float(quality_row.get("event_time_coverage_with_pattern") or 0.0), 4),
            "event_time_coverage_without_pattern": round(float(quality_row.get("event_time_coverage_without_pattern") or 0.0), 4),
        }

    def _get_structure_pattern_quality_legacy(
        self,
        *,
        doc_id: str | None = None,
    ) -> dict[str, Any]:
        params: list[Any] = []
        usage_doc_filter = ""
        block_doc_filter = ""
        candidate_doc_filter = ""
        if doc_id:
            usage_doc_filter = "WHERE doc_id = ?"
            block_doc_filter = "AND b.doc_id = ?"
            candidate_doc_filter = "WHERE source_doc_id = ?"
            params.append(doc_id)
        sql = f"""
            WITH table_blocks AS (
                SELECT b.block_id
                FROM blocks b
                WHERE b.block_type = 'table' {block_doc_filter}
            ),
            pattern_blocks AS (
                SELECT DISTINCT block_id
                FROM structure_pattern_usage_log
                {usage_doc_filter}
            ),
            candidate_stats AS (
                SELECT
                    source_block_id AS block_id,
                    COUNT(*) AS candidate_count,
                    SUM(CASE WHEN metric_code IS NULL OR COALESCE(event_time_source, 'unresolved') = 'unresolved' THEN 1 ELSE 0 END) AS unresolved_count,
                    SUM(CASE WHEN COALESCE(event_time_source, 'unresolved') != 'unresolved' THEN 1 ELSE 0 END) AS event_time_resolved_count
                FROM financial_fact_candidates
                {candidate_doc_filter}
                GROUP BY source_block_id
            ),
            block_stats AS (
                SELECT
                    tb.block_id,
                    CASE WHEN pb.block_id IS NULL THEN 0 ELSE 1 END AS has_pattern,
                    COALESCE(cs.unresolved_count, 0) AS unresolved_count,
                    COALESCE(cs.candidate_count, 0) AS candidate_count,
                    COALESCE(cs.event_time_resolved_count, 0) AS event_time_resolved_count
                FROM table_blocks tb
                LEFT JOIN pattern_blocks pb ON pb.block_id = tb.block_id
                LEFT JOIN candidate_stats cs ON cs.block_id = tb.block_id
            )
            SELECT
                AVG(CASE WHEN has_pattern = 1 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_with_pattern,
                AVG(CASE WHEN has_pattern = 0 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_without_pattern,
                AVG(CASE WHEN has_pattern = 1 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_with_pattern,
                AVG(CASE WHEN has_pattern = 0 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_without_pattern
            FROM block_stats
        """
        if doc_id:
            quality_row = self._fetch_one(sql, (doc_id, doc_id, doc_id)) or {}
        else:
            quality_row = self._fetch_one(sql, ()) or {}
        avg_with = float(quality_row.get("avg_unresolved_with_pattern") or 0.0)
        avg_without = float(quality_row.get("avg_unresolved_without_pattern") or 0.0)
        return {
            "avg_unresolved_with_pattern": round(avg_with, 4),
            "avg_unresolved_without_pattern": round(avg_without, 4),
            "unresolved_delta": round(avg_without - avg_with, 4),
            "event_time_coverage_with_pattern": round(float(quality_row.get("event_time_coverage_with_pattern") or 0.0), 4),
            "event_time_coverage_without_pattern": round(float(quality_row.get("event_time_coverage_without_pattern") or 0.0), 4),
        }

    def get_structure_pattern_registry_health(self, *, recent_days: int = 30) -> dict[str, Any]:
        cutoff = utc_now_iso()
        if recent_days >= 0:
            from datetime import datetime, timedelta, timezone

            cutoff_dt = datetime.now(timezone.utc) - timedelta(days=int(recent_days))
            cutoff = cutoff_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        accepted_patterns_total = int(
            (self._fetch_one(
                "SELECT COUNT(*) AS count FROM structure_pattern_registry WHERE status = 'accepted'",
                (),
            ) or {"count": 0}).get("count") or 0
        )
        suggested_patterns_total = int(
            (self._fetch_one(
                "SELECT COUNT(*) AS count FROM structure_pattern_suggestions",
                (),
            ) or {"count": 0}).get("count") or 0
        )
        conflict_patterns_total = int(
            (self._fetch_one(
                """
                SELECT COUNT(*) AS count
                FROM structure_pattern_suggestions
                WHERE status = 'conflict' OR COALESCE(conflict_flag, 0) = 1
                """,
                (),
            ) or {"count": 0}).get("count") or 0
        )
        accepted_patterns_recent = int(
            (self._fetch_one(
                """
                SELECT COUNT(*) AS count
                FROM structure_pattern_registry
                WHERE status = 'accepted'
                  AND COALESCE(updated_at, created_at) >= ?
                """,
                (cutoff,),
            ) or {"count": 0}).get("count") or 0
        )
        total_usage_runs = int(
            (self._fetch_one(
                "SELECT COUNT(*) AS count FROM structure_pattern_usage_runs",
                (),
            ) or {"count": 0}).get("count") or 0
        )
        docs_with_usage_runs = int(
            (self._fetch_one(
                "SELECT COUNT(DISTINCT doc_id) AS count FROM structure_pattern_usage_runs",
                (),
            ) or {"count": 0}).get("count") or 0
        )
        latest_usage_runs = [
            {
                "doc_id": row.doc_id,
                "run_id": row.run_id,
                "created_at": row.created_at,
                "completed_at": row.completed_at,
            }
            for row in self.get_latest_structure_pattern_usage_runs_global()[:20]
        ]
        usage_run_trend = self._fetch_all(
            """
            SELECT
                SUBSTR(COALESCE(completed_at, created_at), 1, 10) AS date,
                COUNT(*) AS usage_runs,
                COUNT(DISTINCT doc_id) AS docs,
                SUM(CASE WHEN completed_at IS NOT NULL THEN 1 ELSE 0 END) AS completed_runs
            FROM structure_pattern_usage_runs
            WHERE COALESCE(completed_at, created_at) >= ?
            GROUP BY SUBSTR(COALESCE(completed_at, created_at), 1, 10)
            ORDER BY date DESC
            """,
            (cutoff,),
        )
        effectful_usage_run_trend = self._fetch_all(
            """
            WITH scoped_runs AS (
                SELECT
                    run_id,
                    doc_id,
                    created_at,
                    completed_at,
                    SUBSTR(COALESCE(completed_at, created_at), 1, 10) AS date
                FROM structure_pattern_usage_runs
                WHERE COALESCE(completed_at, created_at) >= ?
            ),
            effectful_runs AS (
                SELECT DISTINCT run_id
                FROM structure_pattern_usage_log
                WHERE COALESCE(had_effect, 0) = 1
            )
            SELECT
                sr.date AS date,
                COUNT(*) AS usage_runs,
                SUM(CASE WHEN sr.completed_at IS NOT NULL THEN 1 ELSE 0 END) AS completed_runs,
                COUNT(DISTINCT sr.doc_id) AS docs,
                SUM(CASE WHEN er.run_id IS NOT NULL THEN 1 ELSE 0 END) AS effectful_runs
            FROM scoped_runs sr
            LEFT JOIN effectful_runs er
              ON er.run_id = sr.run_id
            GROUP BY sr.date
            ORDER BY sr.date DESC
            """,
            (cutoff,),
        )
        pattern_hit_trend = self._fetch_all(
            """
            WITH scoped_runs AS (
                SELECT
                    run_id,
                    SUBSTR(COALESCE(completed_at, created_at), 1, 10) AS date
                FROM structure_pattern_usage_runs
                WHERE COALESCE(completed_at, created_at) >= ?
            ),
            scoped_hits AS (
                SELECT
                    sr.date AS date,
                    log.run_id,
                    log.block_id,
                    COALESCE(log.had_effect, 0) AS had_effect
                FROM structure_pattern_usage_log log
                JOIN scoped_runs sr
                  ON sr.run_id = log.run_id
            )
            SELECT
                date,
                COUNT(DISTINCT run_id || '|' || block_id) AS matched_blocks,
                COUNT(DISTINCT CASE WHEN had_effect = 1 THEN run_id || '|' || block_id END) AS effectful_blocks,
                COUNT(*) AS accepted_pattern_hits,
                SUM(CASE WHEN had_effect = 1 THEN 1 ELSE 0 END) AS accepted_pattern_effect_hits
            FROM scoped_hits
            GROUP BY date
            ORDER BY date DESC
            """,
            (cutoff,),
        )
        quality_trend_rows = self._fetch_all(
            """
            WITH scoped_runs AS (
                SELECT
                    run_id,
                    SUBSTR(COALESCE(completed_at, created_at), 1, 10) AS date
                FROM structure_pattern_usage_runs
                WHERE COALESCE(completed_at, created_at) >= ?
            ),
            pattern_blocks AS (
                SELECT DISTINCT run_id, block_id
                FROM structure_pattern_usage_log
                WHERE run_id IN (SELECT run_id FROM scoped_runs)
            ),
            block_stats AS (
                SELECT
                    sr.date AS date,
                    stats.run_id,
                    stats.block_id,
                    stats.candidate_count,
                    stats.unresolved_count,
                    stats.event_time_resolved_count,
                    CASE WHEN pb.block_id IS NULL THEN 0 ELSE 1 END AS has_pattern
                FROM structure_pattern_block_run_stats stats
                JOIN scoped_runs sr
                  ON sr.run_id = stats.run_id
                LEFT JOIN pattern_blocks pb
                  ON pb.run_id = stats.run_id AND pb.block_id = stats.block_id
            )
            SELECT
                date,
                AVG(CASE WHEN has_pattern = 1 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_with_pattern,
                AVG(CASE WHEN has_pattern = 0 THEN CAST(unresolved_count AS REAL) END) AS avg_unresolved_without_pattern,
                AVG(CASE WHEN has_pattern = 1 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_with_pattern,
                AVG(CASE WHEN has_pattern = 0 AND candidate_count > 0
                    THEN CAST(event_time_resolved_count AS REAL) / candidate_count END) AS event_time_coverage_without_pattern
            FROM block_stats
            GROUP BY date
            ORDER BY date DESC
            """,
            (cutoff,),
        )
        quality_trend: list[dict[str, Any]] = []
        for row in quality_trend_rows:
            with_pattern = float(row.get("avg_unresolved_with_pattern") or 0.0)
            without_pattern = float(row.get("avg_unresolved_without_pattern") or 0.0)
            quality_trend.append(
                {
                    "date": row.get("date"),
                    "avg_unresolved_with_pattern": with_pattern,
                    "avg_unresolved_without_pattern": without_pattern,
                    "unresolved_delta": without_pattern - with_pattern,
                    "event_time_coverage_with_pattern": float(row.get("event_time_coverage_with_pattern") or 0.0),
                    "event_time_coverage_without_pattern": float(row.get("event_time_coverage_without_pattern") or 0.0),
                }
            )
        return {
            "accepted_patterns_total": accepted_patterns_total,
            "suggested_patterns_total": suggested_patterns_total,
            "conflict_patterns_total": conflict_patterns_total,
            "accepted_patterns_recent": accepted_patterns_recent,
            "total_usage_runs": total_usage_runs,
            "docs_with_usage_runs": docs_with_usage_runs,
            "latest_usage_runs": latest_usage_runs,
            "usage_run_trend": usage_run_trend,
            "effectful_usage_run_trend": effectful_usage_run_trend,
            "pattern_hit_trend": pattern_hit_trend,
            "quality_trend": quality_trend,
            "rule_change_count": None,
            "pattern_vs_code_fix_ratio": None,
        }

    def add_entity_alias(self, entity_id: str, canonical_name: str, alias: str, status: str = "active") -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO entity_registry (entity_id, canonical_name, alias, status, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (entity_id, canonical_name, alias, status, utc_now_iso()),
            )

    def mark_entity_registry_suggestion_applied(
        self,
        suggestion_id: str,
        *,
        status: str = "applied",
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE entity_registry_suggestions
                SET status = ?,
                    applied_at = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?,
                    conflict_flag = 0,
                    conflict_reason = NULL
                WHERE suggestion_id = ?
                """,
                (status, utc_now_iso(), apply_mode, apply_run_id, apply_reason, suggestion_id),
            )

    def update_entity_registry_suggestion_state(
        self,
        suggestion_id: str,
        *,
        status: str,
        conflict_flag: bool | None = None,
        conflict_reason: str | None = None,
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE entity_registry_suggestions
                SET status = ?,
                    conflict_flag = ?,
                    conflict_reason = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?
                WHERE suggestion_id = ?
                """,
                (
                    status,
                    int(conflict_flag) if conflict_flag is not None else None,
                    conflict_reason,
                    apply_mode,
                    apply_run_id,
                    apply_reason,
                    suggestion_id,
                ),
            )

    def add_metric_alias(
        self,
        metric_code: str,
        canonical_name: str,
        alias: str,
        tier: str,
        category: str,
        status: str = "active",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO metric_registry (metric_code, canonical_name, alias, tier, category, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (metric_code, canonical_name, alias, tier, category, status, utc_now_iso()),
            )

    def mark_metric_registry_suggestion_applied(
        self,
        suggestion_id: str,
        *,
        status: str = "applied",
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE metric_registry_suggestions
                SET status = ?,
                    applied_at = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?,
                    conflict_flag = 0,
                    conflict_reason = NULL
                WHERE suggestion_id = ?
                """,
                (status, utc_now_iso(), apply_mode, apply_run_id, apply_reason, suggestion_id),
            )

    def update_metric_registry_suggestion_state(
        self,
        suggestion_id: str,
        *,
        status: str,
        conflict_flag: bool | None = None,
        conflict_reason: str | None = None,
        apply_mode: str | None = None,
        apply_run_id: str | None = None,
        apply_reason: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE metric_registry_suggestions
                SET status = ?,
                    conflict_flag = ?,
                    conflict_reason = ?,
                    apply_mode = ?,
                    apply_run_id = ?,
                    apply_reason = ?
                WHERE suggestion_id = ?
                """,
                (
                    status,
                    int(conflict_flag) if conflict_flag is not None else None,
                    conflict_reason,
                    apply_mode,
                    apply_run_id,
                    apply_reason,
                    suggestion_id,
                ),
            )

    def list_unresolved_metrics(
        self,
        group_by: str = "metric",
        doc_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 20,
        recent: bool = False,
    ) -> list[dict[str, Any]]:
        label_expr_map = {
            "metric": "metric",
            "doc": "source_doc_id",
            "entity": "COALESCE(NULLIF(entity_id, ''), NULLIF(entity, ''), '[unknown]')",
        }
        if group_by not in label_expr_map:
            raise ValueError(f"Unsupported unresolved metric group_by: {group_by}")

        where_clauses = ["(metric_code IS NULL OR metric_code = '')"]
        params: list[Any] = []
        if doc_id:
            where_clauses.append("source_doc_id = ?")
            params.append(doc_id)
        if entity_id:
            where_clauses.append("entity_id = ?")
            params.append(entity_id)

        order_clause = "latest_ingestion_time DESC, occurrence_count DESC, label ASC" if recent else "occurrence_count DESC, label ASC"
        sql = f"""
            SELECT
                {label_expr_map[group_by]} AS label,
                COUNT(*) AS occurrence_count,
                COUNT(DISTINCT source_doc_id) AS doc_count,
                COUNT(DISTINCT COALESCE(NULLIF(entity_id, ''), NULLIF(entity, ''), '[unknown]')) AS entity_count,
                GROUP_CONCAT(DISTINCT source_doc_id) AS sample_doc_ids,
                MAX(ingestion_time) AS latest_ingestion_time
            FROM financial_fact_candidates
            WHERE {' AND '.join(where_clauses)}
            GROUP BY label
            ORDER BY {order_clause}
            LIMIT ?
        """
        params.append(limit)
        rows = self._fetch_all(sql, tuple(params))
        for row in rows:
            sample_doc_ids = row.get("sample_doc_ids") or ""
            row["sample_doc_ids"] = [value for value in sample_doc_ids.split(",") if value]
        return rows

    def list_unresolved_entities(self, limit: int = 20, doc_id: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        source_filter = ""
        if doc_id:
            source_filter = "WHERE source_doc_id = ?"
            params.extend([doc_id, doc_id])
        return self._fetch_all(
            f"""
            SELECT
                COALESCE(entity, '') AS entity,
                COUNT(*) AS occurrence_count,
                COUNT(DISTINCT source_doc_id) AS doc_count,
                MAX(ingestion_time) AS latest_ingestion_time
            FROM (
                SELECT entity, entity_id, source_doc_id, ingestion_time FROM financial_fact_candidates {source_filter}
                UNION ALL
                SELECT entity, entity_id, source_doc_id, ingestion_time FROM event_candidates {source_filter}
            )
            WHERE entity_id IS NULL OR entity_id = ''
            GROUP BY COALESCE(entity, '')
            ORDER BY occurrence_count DESC, entity ASC
            LIMIT ?
            """,
            tuple([*params, limit]),
        )

    def get_blocks_by_ids(self, block_ids: Sequence[str]) -> list[dict[str, Any]]:
        ids = [block_id for block_id in block_ids if block_id]
        if not ids:
            return []
        placeholders = ", ".join("?" for _ in ids)
        return self._fetch_all(
            f"SELECT * FROM blocks WHERE block_id IN ({placeholders})",
            tuple(ids),
        )

    def save_ui_ingest_quality_snapshot(
        self,
        *,
        doc_id: str,
        before: dict[str, Any],
        after: dict[str, Any],
        delta: dict[str, Any],
        created_at: str | None = None,
    ) -> dict[str, Any]:
        timestamp = created_at or utc_now_iso()
        snapshot_id = f"uiqs_{doc_id}_{timestamp}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ui_ingest_quality_snapshots (
                    snapshot_id, doc_id, before_json, after_json, delta_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    doc_id,
                    json.dumps(before, ensure_ascii=False),
                    json.dumps(after, ensure_ascii=False),
                    json.dumps(delta, ensure_ascii=False),
                    timestamp,
                ),
            )
        return {
            "snapshot_id": snapshot_id,
            "doc_id": doc_id,
            "before": before,
            "after": after,
            "delta": delta,
            "created_at": timestamp,
        }

    def get_latest_ui_ingest_quality_snapshot(self) -> dict[str, Any] | None:
        row = self._fetch_one(
            """
            SELECT snapshot_id, doc_id, before_json, after_json, delta_json, created_at
            FROM ui_ingest_quality_snapshots
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (),
        )
        if row is None:
            return None
        return {
            "snapshot_id": row["snapshot_id"],
            "doc_id": row["doc_id"],
            "before": json.loads(row["before_json"]),
            "after": json.loads(row["after_json"]),
            "delta": json.loads(row["delta_json"]),
            "created_at": row["created_at"],
        }

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _fetch_one(self, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def _fetch_all(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def _executemany(self, sql: str, values: Iterable[tuple[Any, ...]]) -> None:
        rows = list(values)
        if not rows:
            return
        with self._connect() as conn:
            conn.executemany(sql, rows)

    def _ensure_columns(self, conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for column, definition in columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _seed_registries(self, conn: sqlite3.Connection) -> None:
        updated_at = utc_now_iso()
        conn.executemany(
            """
            INSERT OR REPLACE INTO entity_registry (entity_id, canonical_name, alias, status, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (row["entity_id"], row["canonical_name"], row["alias"], row["status"], updated_at)
                for row in default_entity_registry_rows()
            ],
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO metric_registry (metric_code, canonical_name, alias, tier, category, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["metric_code"],
                    row["canonical_name"],
                    row["alias"],
                    row["tier"],
                    row["category"],
                    row["status"],
                    updated_at,
                )
                for row in default_metric_registry_rows()
            ],
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO structure_pattern_registry (
                pattern_id, pattern_type, signature, canonical_name, status,
                matcher_json, examples_json, first_seen_at, last_seen_at,
                seen_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["pattern_id"],
                    row["pattern_type"],
                    row["signature"],
                    row["canonical_name"],
                    row["status"],
                    row["matcher_json"],
                    row["examples_json"],
                    row["first_seen_at"],
                    row["last_seen_at"],
                    row["seen_count"],
                    row["created_at"],
                    row["updated_at"],
                )
                for row in default_structure_pattern_registry_rows(updated_at)
            ],
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO prompt_registry (
                prompt_id, prompt_type, version, system_prompt, goal,
                constraints_json, negative_constraints_json, response_schema_json,
                examples_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    row["prompt_id"],
                    row["prompt_type"],
                    row["version"],
                    row["system_prompt"],
                    row["goal"],
                    row["constraints_json"],
                    row["negative_constraints_json"],
                    row["response_schema_json"],
                    row["examples_json"],
                    row["status"],
                    row["created_at"],
                    row["updated_at"],
                )
                for row in default_prompt_registry_rows(updated_at)
            ],
        )
