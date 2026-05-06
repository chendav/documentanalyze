from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import duckdb

from src.models import EventRecord, FinalizationLineage, FinancialFact


class DuckDBFinalRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def initialize(self) -> None:
        with duckdb.connect(str(self.db_path)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS financial_facts (
                    fact_id VARCHAR PRIMARY KEY,
                    entity_id VARCHAR,
                    entity VARCHAR,
                    metric VARCHAR NOT NULL,
                    metric_code VARCHAR,
                    value DOUBLE NOT NULL,
                    unit VARCHAR,
                    period VARCHAR,
                    event_time VARCHAR,
                    event_time_precision VARCHAR,
                    event_time_source VARCHAR,
                    publish_time VARCHAR,
                    ingestion_time VARCHAR NOT NULL,
                    version INTEGER NOT NULL,
                    source_doc_id VARCHAR NOT NULL,
                    source_block_id VARCHAR NOT NULL,
                    source_chunk_id VARCHAR,
                    confidence DOUBLE NOT NULL,
                    extractor_version VARCHAR NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id VARCHAR PRIMARY KEY,
                    entity_id VARCHAR,
                    entity VARCHAR,
                    event_type VARCHAR NOT NULL,
                    description VARCHAR NOT NULL,
                    event_time VARCHAR,
                    event_time_precision VARCHAR,
                    event_time_source VARCHAR,
                    publish_time VARCHAR,
                    ingestion_time VARCHAR NOT NULL,
                    version INTEGER NOT NULL,
                    source_doc_id VARCHAR NOT NULL,
                    source_block_id VARCHAR NOT NULL,
                    source_chunk_id VARCHAR,
                    confidence DOUBLE NOT NULL,
                    extractor_version VARCHAR NOT NULL
                )
                """
            )
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS entity_id VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS metric_code VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS event_time_precision VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS event_time_source VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS doc_id VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS filing_type VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS source_page INTEGER")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS source_text VARCHAR")
            conn.execute("ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS finalized_from_candidate_id VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS entity_id VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS event_time_precision VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS event_time_source VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS doc_id VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS filing_type VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS source_page INTEGER")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS source_text VARCHAR")
            conn.execute("ALTER TABLE events ADD COLUMN IF NOT EXISTS finalized_from_candidate_id VARCHAR")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS finalization_lineage (
                    lineage_id VARCHAR PRIMARY KEY,
                    final_table VARCHAR NOT NULL,
                    final_record_id VARCHAR NOT NULL,
                    candidate_id VARCHAR NOT NULL,
                    source_doc_id VARCHAR NOT NULL,
                    source_block_id VARCHAR NOT NULL,
                    source_chunk_id VARCHAR,
                    ingestion_time VARCHAR NOT NULL,
                    version INTEGER NOT NULL
                )
                """
            )
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS final_record_type VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS review_action_id VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS doc_id VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS source_page INTEGER")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS source_text VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS node_id VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS retrieval_path_json VARCHAR")
            conn.execute("ALTER TABLE finalization_lineage ADD COLUMN IF NOT EXISTS created_at VARCHAR")

    def insert_financial_facts(self, records: Sequence[FinancialFact]) -> None:
        if not records:
            return
        rows = [
            (
                record.fact_id,
                record.entity_id,
                record.entity,
                record.metric,
                record.metric_code,
                record.value,
                record.unit,
                record.period,
                record.event_time,
                record.event_time_precision,
                record.event_time_source,
                record.publish_time,
                record.ingestion_time,
                record.version,
                record.source_doc_id,
                record.source_block_id,
                record.source_chunk_id,
                record.doc_id,
                record.filing_type,
                record.source_page,
                record.source_text,
                record.finalized_from_candidate_id,
                record.confidence,
                record.extractor_version,
            )
            for record in records
        ]
        with duckdb.connect(str(self.db_path)) as conn:
            conn.executemany(
                """
                INSERT INTO financial_facts (
                    fact_id, entity_id, entity, metric, metric_code, value, unit, period,
                    event_time, event_time_precision, event_time_source, publish_time,
                    ingestion_time, version, source_doc_id, source_block_id,
                    source_chunk_id, doc_id, filing_type, source_page, source_text,
                    finalized_from_candidate_id, confidence, extractor_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def insert_events(self, records: Sequence[EventRecord]) -> None:
        if not records:
            return
        rows = [
            (
                record.event_id,
                record.entity_id,
                record.entity,
                record.event_type,
                record.description,
                record.event_time,
                record.event_time_precision,
                record.event_time_source,
                record.publish_time,
                record.ingestion_time,
                record.version,
                record.source_doc_id,
                record.source_block_id,
                record.source_chunk_id,
                record.doc_id,
                record.filing_type,
                record.source_page,
                record.source_text,
                record.finalized_from_candidate_id,
                record.confidence,
                record.extractor_version,
            )
            for record in records
        ]
        with duckdb.connect(str(self.db_path)) as conn:
            conn.executemany(
                """
                INSERT INTO events (
                    event_id, entity_id, entity, event_type, description, event_time,
                    event_time_precision, event_time_source, publish_time, ingestion_time,
                    version, source_doc_id, source_block_id, source_chunk_id,
                    doc_id, filing_type, source_page, source_text,
                    finalized_from_candidate_id, confidence, extractor_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def insert_lineage(self, records: Sequence[FinalizationLineage]) -> None:
        if not records:
            return
        rows = [
            (
                record.lineage_id,
                record.final_table,
                record.final_record_type,
                record.final_record_id,
                record.candidate_id,
                record.review_action_id,
                record.doc_id,
                record.source_doc_id,
                record.source_block_id,
                record.source_chunk_id,
                record.source_page,
                record.source_text,
                record.node_id,
                record.retrieval_path_json,
                record.ingestion_time,
                record.created_at,
                record.version,
            )
            for record in records
        ]
        with duckdb.connect(str(self.db_path)) as conn:
            conn.executemany(
                """
                INSERT INTO finalization_lineage (
                    lineage_id, final_table, final_record_type, final_record_id, candidate_id,
                    review_action_id, doc_id, source_doc_id, source_block_id, source_chunk_id,
                    source_page, source_text, node_id, retrieval_path_json,
                    ingestion_time, created_at, version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def list_financial_facts(self, doc_id: str) -> list[FinancialFact]:
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM financial_facts WHERE source_doc_id = ? ORDER BY fact_id",
                [doc_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [FinancialFact(**dict(zip(columns, row))) for row in rows]

    def list_events(self, doc_id: str) -> list[EventRecord]:
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE source_doc_id = ? ORDER BY event_id",
                [doc_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [EventRecord(**dict(zip(columns, row))) for row in rows]

    def list_lineage(self, doc_id: str) -> list[FinalizationLineage]:
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM finalization_lineage WHERE source_doc_id = ? ORDER BY lineage_id",
                [doc_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [FinalizationLineage(**dict(zip(columns, row))) for row in rows]

    def query_financial_facts(
        self,
        entity_id: str | None = None,
        metric_code: str | None = None,
        doc_id: str | None = None,
        metric_codes: Sequence[str] | None = None,
        display_only_only: bool = False,
        event_time_from: str | None = None,
        event_time_to: str | None = None,
        limit: int | None = 100,
    ) -> list[FinancialFact]:
        sql = "SELECT * FROM financial_facts WHERE 1=1"
        params: list[Any] = []
        if doc_id:
            sql += " AND source_doc_id = ?"
            params.append(doc_id)
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        if metric_code:
            sql += " AND metric_code = ?"
            params.append(metric_code)
        if metric_codes:
            placeholders = ", ".join("?" for _ in metric_codes)
            sql += f" AND metric_code IN ({placeholders})"
            params.extend(metric_codes)
        if display_only_only:
            sql += " AND (metric_code IS NULL OR metric_code = '')"
        if event_time_from:
            sql += " AND event_time >= ?"
            params.append(event_time_from)
        if event_time_to:
            sql += " AND event_time <= ?"
            params.append(event_time_to)
        sql += " ORDER BY event_time NULLS LAST, fact_id"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            columns = [item[0] for item in conn.description]
        return [FinancialFact(**dict(zip(columns, row))) for row in rows]

    def event_time_source_stats(
        self,
        doc_id: str | None = None,
        entity_id: str | None = None,
        metric_code: str | None = None,
        event_time_from: str | None = None,
        event_time_to: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT COALESCE(event_time_source, 'unresolved') AS event_time_source, COUNT(*) AS record_count
            FROM financial_facts
            WHERE 1=1
        """
        params: list[Any] = []
        if doc_id:
            sql += " AND source_doc_id = ?"
            params.append(doc_id)
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        if metric_code:
            sql += " AND metric_code = ?"
            params.append(metric_code)
        if event_time_from:
            sql += " AND event_time >= ?"
            params.append(event_time_from)
        if event_time_to:
            sql += " AND event_time <= ?"
            params.append(event_time_to)
        sql += """
            GROUP BY COALESCE(event_time_source, 'unresolved')
            ORDER BY record_count DESC, event_time_source ASC
        """
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def event_time_precision_distribution(
        self,
        doc_id: str | None = None,
        entity_id: str | None = None,
        metric_code: str | None = None,
        event_time_from: str | None = None,
        event_time_to: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT COALESCE(event_time_precision, 'unknown') AS event_time_precision, COUNT(*) AS record_count
            FROM financial_facts
            WHERE 1=1
        """
        params: list[Any] = []
        if doc_id:
            sql += " AND source_doc_id = ?"
            params.append(doc_id)
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        if metric_code:
            sql += " AND metric_code = ?"
            params.append(metric_code)
        if event_time_from:
            sql += " AND event_time >= ?"
            params.append(event_time_from)
        if event_time_to:
            sql += " AND event_time <= ?"
            params.append(event_time_to)
        sql += """
            GROUP BY COALESCE(event_time_precision, 'unknown')
            ORDER BY record_count DESC, event_time_precision ASC
        """
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def list_display_only_metrics(
        self,
        entity_id: str | None = None,
        doc_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT
                metric AS label,
                COUNT(*) AS occurrence_count,
                COUNT(DISTINCT source_doc_id) AS doc_count,
                COUNT(DISTINCT COALESCE(NULLIF(entity_id, ''), NULLIF(entity, ''), '[unknown]')) AS entity_count
            FROM financial_facts
            WHERE (metric_code IS NULL OR metric_code = '')
        """
        params: list[Any] = []
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        if doc_id:
            sql += " AND source_doc_id = ?"
            params.append(doc_id)
        sql += """
            GROUP BY metric
            ORDER BY occurrence_count DESC, label ASC
            LIMIT ?
        """
        params.append(limit)
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def list_metric_alias_stats(
        self,
        metric_code: str,
        entity_id: str | None = None,
        doc_id: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT
                metric AS label,
                COUNT(*) AS occurrence_count,
                COUNT(DISTINCT source_doc_id) AS doc_count,
                COUNT(DISTINCT COALESCE(NULLIF(entity_id, ''), NULLIF(entity, ''), '[unknown]')) AS entity_count
            FROM financial_facts
            WHERE metric_code = ?
        """
        params: list[Any] = [metric_code]
        if entity_id:
            sql += " AND entity_id = ?"
            params.append(entity_id)
        if doc_id:
            sql += " AND source_doc_id = ?"
            params.append(doc_id)
        sql += """
            GROUP BY metric
            ORDER BY occurrence_count DESC, label ASC
            LIMIT ?
        """
        params.append(limit)
        with duckdb.connect(str(self.db_path)) as conn:
            rows = conn.execute(sql, params).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]
