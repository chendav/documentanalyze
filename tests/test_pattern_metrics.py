from __future__ import annotations

from dataclasses import replace
import json
import sys

from src.config import load_settings
from src.extraction import CandidateExtractor
from src.models import (
    Block,
    Document,
    FinancialFactCandidate,
    StructurePatternBlockRunStatRecord,
    StructurePatternUsageLogRecord,
)
from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json, utc_now_iso


def make_runtime(tmp_path):
    settings = replace(
        load_settings(),
        sqlite_path=tmp_path / "stage.sqlite",
        duckdb_path=tmp_path / "final.duckdb",
        raw_storage_dir=tmp_path / "raw",
    )
    runtime = build_runtime(settings)
    initialize_storage(runtime)
    return runtime


def make_document(doc_id: str = "doc_1") -> Document:
    return Document(
        doc_id=doc_id,
        source_type="pdf",
        title="Pattern Metrics Doc",
        raw_path=f"/tmp/{doc_id}.pdf",
        file_hash=f"hash_{doc_id}",
        ingestion_time=utc_now_iso(),
        parser_version="test-parser",
    )


def make_table_block(block_id: str, doc_id: str, *, raw_content: str | None = None) -> Block:
    payload = raw_content or dump_json(
        {
            "table_title": "Consolidated Statements of Operations",
            "column_headers": ["Metric", "2025", "2024"],
            "header_rows": [["Year Ended June 30", "2025", "2024"]],
            "rows": [["Revenue", "100", "90"]],
            "footnotes": [],
            "document_context": "Consolidated Statements of Operations",
        }
    )
    return Block(
        block_id=block_id,
        doc_id=doc_id,
        block_type="table",
        block_index=0,
        raw_content=payload,
        page_no=1,
        ingestion_time=utc_now_iso(),
    )


def make_candidate(
    *,
    candidate_id: str,
    doc_id: str,
    block_id: str,
    metric_code: str | None,
    event_time_source: str,
) -> FinancialFactCandidate:
    resolved = event_time_source != "unresolved"
    return FinancialFactCandidate(
        candidate_id=candidate_id,
        entity_id="microsoft_corporation",
        entity="Microsoft Corporation",
        metric="Revenue",
        metric_code=metric_code,
        value=100.0,
        unit="USD_millions",
        period="June 30, 2025",
        event_time="2025-06-30T00:00:00Z" if resolved else None,
        event_time_precision="day" if resolved else "unknown",
        event_time_source=event_time_source,
        publish_time=None,
        ingestion_time=utc_now_iso(),
        version=1,
        source_doc_id=doc_id,
        source_block_id=block_id,
        source_chunk_id=None,
        confidence=0.9,
        extractor_version="test-extractor",
    )


def usage_row(
    *,
    usage_id: str,
    run_id: str,
    doc_id: str,
    block_id: str,
    pattern_id: str,
    pattern_type: str,
    had_effect: bool,
    effect_type: str,
    unresolved_count: int = 0,
    event_time_resolved_count: int = 0,
    candidate_count: int = 0,
) -> StructurePatternUsageLogRecord:
    return StructurePatternUsageLogRecord(
        usage_id=usage_id,
        run_id=run_id,
        doc_id=doc_id,
        block_id=block_id,
        pattern_id=pattern_id,
        pattern_type=pattern_type,  # type: ignore[arg-type]
        matched_at=utc_now_iso(),
        created_at=utc_now_iso(),
        had_effect=had_effect,
        effect_type=effect_type,  # type: ignore[arg-type]
        unresolved_count=unresolved_count,
        event_time_resolved_count=event_time_resolved_count,
        candidate_count=candidate_count,
        notes_json=dump_json({"test": True}),
    )


def start_run(runtime, doc_id: str, run_id: str):
    return runtime.stage_repo.create_structure_pattern_usage_run(doc_id, run_id=run_id, created_at=utc_now_iso())


def finish_run(runtime, run_id: str):
    runtime.stage_repo.complete_structure_pattern_usage_run(run_id, completed_at=utc_now_iso())


def block_stat_row(
    *,
    run_id: str,
    doc_id: str,
    block_id: str,
    candidate_count: int,
    unresolved_count: int,
    event_time_resolved_count: int,
) -> StructurePatternBlockRunStatRecord:
    return StructurePatternBlockRunStatRecord(
        run_id=run_id,
        doc_id=doc_id,
        block_id=block_id,
        candidate_count=candidate_count,
        unresolved_count=unresolved_count,
        event_time_resolved_count=event_time_resolved_count,
        created_at=utc_now_iso(),
    )


def test_pattern_hit_rate_counts_accepted_hits(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_stats")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_stats")
    finish_run(runtime, "run_stats")
    runtime.stage_repo.insert_blocks(
        [
            make_table_block("block_a", doc.doc_id),
            make_table_block("block_b", doc.doc_id),
            make_table_block("block_c", doc.doc_id),
        ]
    )
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(run_id="run_stats", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=0, event_time_resolved_count=1),
            block_stat_row(run_id="run_stats", doc_id=doc.doc_id, block_id="block_b", candidate_count=1, unresolved_count=0, event_time_resolved_count=1),
            block_stat_row(run_id="run_stats", doc_id=doc.doc_id, block_id="block_c", candidate_count=1, unresolved_count=0, event_time_resolved_count=1),
        ]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_a",
                run_id="run_stats",
                doc_id=doc.doc_id,
                block_id="block_a",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=False,
                effect_type="none",
            ),
            usage_row(
                usage_id="spu_b",
                run_id="run_stats",
                doc_id=doc.doc_id,
                block_id="block_b",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            ),
        ]
    )
    stats = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id)
    assert stats["total_table_blocks"] == 3
    assert stats["matched_table_blocks"] == 2
    assert stats["pattern_hit_rate"] == 0.6667
    assert stats["accepted_pattern_hits"] == 2


def test_pattern_usage_rate_excludes_no_effect_hits(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_usage_none")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_usage_none")
    finish_run(runtime, "run_usage_none")
    runtime.stage_repo.insert_blocks([make_table_block("block_a", doc.doc_id)])
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_usage_none", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=0, event_time_resolved_count=1)]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_none",
                run_id="run_usage_none",
                doc_id=doc.doc_id,
                block_id="block_a",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=False,
                effect_type="none",
            )
        ]
    )
    stats = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id)
    assert stats["accepted_pattern_hits"] == 1
    assert stats["accepted_pattern_effect_hits"] == 0
    assert stats["accepted_pattern_usage_rate"] == 0.0


def test_pattern_usage_rate_includes_effect_hits(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_usage_effect")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_usage_effect")
    finish_run(runtime, "run_usage_effect")
    runtime.stage_repo.insert_blocks([make_table_block("block_a", doc.doc_id)])
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_usage_effect", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=0, event_time_resolved_count=1)]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_effect",
                run_id="run_usage_effect",
                doc_id=doc.doc_id,
                block_id="block_a",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            )
        ]
    )
    stats = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id)
    assert stats["accepted_pattern_effect_hits"] == 1
    assert stats["accepted_pattern_usage_rate"] == 1.0


def test_pattern_quality_reports_unresolved_delta(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_quality")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_quality")
    finish_run(runtime, "run_quality")
    runtime.stage_repo.insert_blocks(
        [
            make_table_block("block_with", doc.doc_id),
            make_table_block("block_without", doc.doc_id),
        ]
    )
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(run_id="run_quality", doc_id=doc.doc_id, block_id="block_with", candidate_count=2, unresolved_count=1, event_time_resolved_count=1),
            block_stat_row(run_id="run_quality", doc_id=doc.doc_id, block_id="block_without", candidate_count=3, unresolved_count=3, event_time_resolved_count=0),
        ]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_quality",
                run_id="run_quality",
                doc_id=doc.doc_id,
                block_id="block_with",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            )
        ]
    )
    runtime.stage_repo.insert_financial_fact_candidates(
        [
            make_candidate(candidate_id="ffc_1", doc_id=doc.doc_id, block_id="block_with", metric_code="revenue", event_time_source="table_header"),
            make_candidate(candidate_id="ffc_2", doc_id=doc.doc_id, block_id="block_with", metric_code=None, event_time_source="unresolved"),
            make_candidate(candidate_id="ffc_3", doc_id=doc.doc_id, block_id="block_without", metric_code=None, event_time_source="unresolved"),
            make_candidate(candidate_id="ffc_4", doc_id=doc.doc_id, block_id="block_without", metric_code=None, event_time_source="unresolved"),
            make_candidate(candidate_id="ffc_5", doc_id=doc.doc_id, block_id="block_without", metric_code=None, event_time_source="unresolved"),
        ]
    )
    quality = runtime.structure_pattern_service.get_pattern_quality(doc_id=doc.doc_id)
    assert quality["avg_unresolved_with_pattern"] == 1.0
    assert quality["avg_unresolved_without_pattern"] == 3.0
    assert quality["unresolved_delta"] == 2.0
    assert quality["event_time_coverage_with_pattern"] == 0.5
    assert quality["event_time_coverage_without_pattern"] == 0.0


def test_pattern_usage_log_records_period_anchor_effect(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_effect")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_effect")
    finish_run(runtime, "run_effect")
    block = Block(
        block_id="block_effect",
        doc_id=doc.doc_id,
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Lease maturity analysis",
                "column_headers": ["Metric", ""],
                "header_rows": [["", ""]],
                "rows": [],
                "footnotes": [],
                "document_context": "Lease maturity analysis",
            }
        ),
        page_no=1,
        ingestion_time=utc_now_iso(),
    )
    runtime.stage_repo.insert_blocks([block])
    normalized_table = {
        "table_title": "Lease maturity analysis",
        "table_semantics": "standard",
        "document_context": "Lease maturity analysis",
        "column_headers": ["Metric", ""],
        "header_rows": [["", ""]],
        "footnotes": [],
        "table_period_hint": "June 30, 2025",
        "value_columns": [
            {"column_index": 1, "header": "", "period": None, "measure_label": None, "semantic_type": "measure_value"},
        ],
        "rows": [
            {
                "row_index": 0,
                "row_type": "data",
                "row_header": "2024",
                "section_path": [],
                "rollforward_phase": None,
                "values": [
                    {
                        "column_index": 1,
                        "header": "",
                        "period": None,
                        "measure_label": None,
                        "semantic_type": "measure_value",
                        "raw_value": "10",
                        "numeric_value": 10.0,
                    }
                ],
            }
        ],
    }
    observation = runtime.structure_pattern_service.observe_table_block(block, normalized_table, persist=False)
    outcome = CandidateExtractor("test-extractor").extract_table_block_with_hints(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": "Microsoft"},
        table_payload=json.loads(block.raw_content),
        normalized_table=normalized_table,
        structure_hints=observation.hints,
    )
    summary = runtime.structure_pattern_service.log_pattern_usage(
        run_id="run_effect",
        block=block,
        matches=observation.matches,
        candidates=outcome.candidates,
        pattern_effects=outcome.pattern_effects,
    )
    assert summary.accepted_pattern_hits >= 1
    rows = runtime.stage_repo.list_structure_pattern_usage_logs(doc_id=doc.doc_id, pattern_type="period_anchor_pattern")
    assert any(row.effect_type == "event_time_hint" for row in rows)
    period_row = next(row for row in rows if row.effect_type == "event_time_hint")
    assert period_row.candidate_count == 1
    assert period_row.event_time_resolved_count == 1
    assert period_row.run_id == "run_effect"


def test_default_pattern_stats_uses_latest_run_only(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_latest")
    runtime.stage_repo.upsert_document(doc)
    runtime.stage_repo.insert_blocks([make_table_block("block_a", doc.doc_id)])
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    start_run(runtime, doc.doc_id, "run_old")
    finish_run(runtime, "run_old")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_old", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=1, event_time_resolved_count=0)]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [usage_row(usage_id="spu_old", run_id="run_old", doc_id=doc.doc_id, block_id="block_a", pattern_id=registry_row.pattern_id, pattern_type="table_semantic_pattern", had_effect=False, effect_type="none")]
    )
    start_run(runtime, doc.doc_id, "run_new")
    finish_run(runtime, "run_new")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_new", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=0, event_time_resolved_count=1)]
    )
    stats = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id)
    assert stats["run_scope"] == "latest"
    assert stats["run_count"] == 1
    assert stats["accepted_pattern_hits"] == 0
    assert runtime.stage_repo.get_latest_structure_pattern_usage_run_for_doc(doc.doc_id).run_id == "run_new"


def test_pattern_stats_can_scope_to_explicit_run_or_all_runs(tmp_path):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_runs")
    runtime.stage_repo.upsert_document(doc)
    runtime.stage_repo.insert_blocks([make_table_block("block_a", doc.doc_id)])
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    start_run(runtime, doc.doc_id, "run_one")
    finish_run(runtime, "run_one")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_one", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=1, event_time_resolved_count=0)]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [usage_row(usage_id="spu_one", run_id="run_one", doc_id=doc.doc_id, block_id="block_a", pattern_id=registry_row.pattern_id, pattern_type="table_semantic_pattern", had_effect=False, effect_type="none")]
    )
    start_run(runtime, doc.doc_id, "run_two")
    finish_run(runtime, "run_two")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_two", doc_id=doc.doc_id, block_id="block_a", candidate_count=1, unresolved_count=0, event_time_resolved_count=1)]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [usage_row(usage_id="spu_two", run_id="run_two", doc_id=doc.doc_id, block_id="block_a", pattern_id=registry_row.pattern_id, pattern_type="table_semantic_pattern", had_effect=True, effect_type="table_semantic_override")]
    )
    explicit = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id, run_id="run_one")
    all_runs = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc.doc_id, all_runs=True)
    assert explicit["run_scope"] == "explicit"
    assert explicit["run_count"] == 1
    assert explicit["accepted_pattern_effect_hits"] == 0
    assert all_runs["run_scope"] == "all_runs"
    assert all_runs["run_count"] == 2
    assert all_runs["accepted_pattern_hits"] == 2


def test_pattern_quality_defaults_to_latest_run_and_global_uses_latest_per_doc(tmp_path):
    runtime = make_runtime(tmp_path)
    doc_a = make_document("doc_quality_a")
    doc_b = make_document("doc_quality_b")
    runtime.stage_repo.upsert_document(doc_a)
    runtime.stage_repo.upsert_document(doc_b)
    runtime.stage_repo.insert_blocks([
        make_table_block("block_a1", doc_a.doc_id),
        make_table_block("block_b1", doc_b.doc_id),
    ])
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    start_run(runtime, doc_a.doc_id, "run_a_old")
    finish_run(runtime, "run_a_old")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_a_old", doc_id=doc_a.doc_id, block_id="block_a1", candidate_count=2, unresolved_count=2, event_time_resolved_count=0)]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [usage_row(usage_id="spu_a_old", run_id="run_a_old", doc_id=doc_a.doc_id, block_id="block_a1", pattern_id=registry_row.pattern_id, pattern_type="table_semantic_pattern", had_effect=False, effect_type="none")]
    )
    start_run(runtime, doc_a.doc_id, "run_a_new")
    finish_run(runtime, "run_a_new")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_a_new", doc_id=doc_a.doc_id, block_id="block_a1", candidate_count=2, unresolved_count=0, event_time_resolved_count=2)]
    )
    start_run(runtime, doc_b.doc_id, "run_b_new")
    finish_run(runtime, "run_b_new")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_b_new", doc_id=doc_b.doc_id, block_id="block_b1", candidate_count=1, unresolved_count=1, event_time_resolved_count=0)]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [usage_row(usage_id="spu_b_new", run_id="run_b_new", doc_id=doc_b.doc_id, block_id="block_b1", pattern_id=registry_row.pattern_id, pattern_type="table_semantic_pattern", had_effect=True, effect_type="table_semantic_override")]
    )
    latest_quality = runtime.structure_pattern_service.get_pattern_quality(doc_id=doc_a.doc_id)
    all_quality = runtime.structure_pattern_service.get_pattern_quality(doc_id=doc_a.doc_id, all_runs=True)
    global_quality = runtime.structure_pattern_service.get_pattern_quality()
    assert latest_quality["run_scope"] == "latest"
    assert latest_quality["run_count"] == 1
    assert latest_quality["avg_unresolved_without_pattern"] == 0.0
    assert all_quality["run_scope"] == "all_runs"
    assert all_quality["run_count"] == 2
    assert global_quality["run_scope"] == "latest"
    assert global_quality["run_count"] == 2


def test_pattern_stats_cli_outputs_core_fields(tmp_path, monkeypatch, capsys):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_cli_stats")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_cli_stats")
    finish_run(runtime, "run_cli_stats")
    runtime.stage_repo.insert_blocks([make_table_block("block_stats", doc.doc_id)])
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [block_stat_row(run_id="run_cli_stats", doc_id=doc.doc_id, block_id="block_stats", candidate_count=1, unresolved_count=0, event_time_resolved_count=1)]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_cli_stats",
                run_id="run_cli_stats",
                doc_id=doc.doc_id,
                block_id="block_stats",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            )
        ]
    )
    monkeypatch.setenv("SQLITE_PATH", str(runtime.settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(runtime.settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(runtime.settings.raw_storage_dir))
    from src.cli.pattern_stats import main as stats_main

    monkeypatch.setattr(sys, "argv", ["pattern_stats", "--doc-id", doc.doc_id])
    stats_main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_scope"] == "latest"
    assert "total_table_blocks" in payload
    assert "pattern_hit_rate" in payload
    assert "accepted_pattern_usage_rate" in payload
    assert "by_pattern_type" in payload


def test_pattern_quality_cli_outputs_core_fields(tmp_path, monkeypatch, capsys):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_cli_quality")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_cli_quality")
    finish_run(runtime, "run_cli_quality")
    runtime.stage_repo.insert_blocks([make_table_block("block_with", doc.doc_id), make_table_block("block_without", doc.doc_id)])
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(run_id="run_cli_quality", doc_id=doc.doc_id, block_id="block_with", candidate_count=1, unresolved_count=0, event_time_resolved_count=1),
            block_stat_row(run_id="run_cli_quality", doc_id=doc.doc_id, block_id="block_without", candidate_count=1, unresolved_count=1, event_time_resolved_count=0),
        ]
    )
    registry_row = next(row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table")
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_cli_quality",
                run_id="run_cli_quality",
                doc_id=doc.doc_id,
                block_id="block_with",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            )
        ]
    )
    runtime.stage_repo.insert_financial_fact_candidates(
        [
            make_candidate(candidate_id="ffc_cli_1", doc_id=doc.doc_id, block_id="block_with", metric_code="revenue", event_time_source="table_header"),
            make_candidate(candidate_id="ffc_cli_2", doc_id=doc.doc_id, block_id="block_without", metric_code=None, event_time_source="unresolved"),
        ]
    )
    monkeypatch.setenv("SQLITE_PATH", str(runtime.settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(runtime.settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(runtime.settings.raw_storage_dir))
    from src.cli.pattern_quality import main as quality_main

    monkeypatch.setattr(sys, "argv", ["pattern_quality", "--doc-id", doc.doc_id])
    quality_main()
    payload = json.loads(capsys.readouterr().out)
    assert payload["run_scope"] == "latest"
    assert "avg_unresolved_with_pattern" in payload
    assert "avg_unresolved_without_pattern" in payload
    assert "unresolved_delta" in payload
    assert "event_time_coverage_with_pattern" in payload


def test_pattern_registry_health_cli_outputs_core_fields(tmp_path, monkeypatch, capsys):
    runtime = make_runtime(tmp_path)
    doc = make_document("doc_health")
    runtime.stage_repo.upsert_document(doc)
    start_run(runtime, doc.doc_id, "run_health")
    finish_run(runtime, "run_health")
    monkeypatch.setenv("SQLITE_PATH", str(runtime.settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(runtime.settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(runtime.settings.raw_storage_dir))
    from src.cli.pattern_registry_health import main as health_main

    monkeypatch.setattr(sys, "argv", ["pattern_registry_health"])
    health_main()
    payload = json.loads(capsys.readouterr().out)
    assert "accepted_patterns_total" in payload
    assert "suggested_patterns_total" in payload
    assert "conflict_patterns_total" in payload
    assert "accepted_patterns_recent" in payload
    assert "total_usage_runs" in payload
    assert "docs_with_usage_runs" in payload
    assert "latest_usage_runs" in payload
    assert "usage_run_trend" in payload
    assert "effectful_usage_run_trend" in payload
    assert "pattern_hit_trend" in payload
    assert "quality_trend" in payload
    assert "rule_change_count" in payload
    assert "pattern_vs_code_fix_ratio" in payload


def test_pattern_registry_health_includes_usage_run_trend(tmp_path):
    runtime = make_runtime(tmp_path)
    doc_a = make_document("doc_health_trend_a")
    doc_b = make_document("doc_health_trend_b")
    runtime.stage_repo.upsert_document(doc_a)
    runtime.stage_repo.upsert_document(doc_b)
    start_run(runtime, doc_a.doc_id, "run_health_trend_1")
    finish_run(runtime, "run_health_trend_1")
    start_run(runtime, doc_b.doc_id, "run_health_trend_2")
    finish_run(runtime, "run_health_trend_2")

    health = runtime.structure_pattern_service.get_pattern_registry_health()
    assert health["total_usage_runs"] == 2
    assert health["docs_with_usage_runs"] == 2
    assert health["usage_run_trend"]
    trend_row = health["usage_run_trend"][0]
    assert trend_row["usage_runs"] == 2
    assert trend_row["docs"] == 2
    assert trend_row["completed_runs"] == 2


def test_pattern_registry_health_includes_effect_and_quality_trends(tmp_path):
    runtime = make_runtime(tmp_path)
    doc_a = make_document("doc_health_effect_a")
    doc_b = make_document("doc_health_effect_b")
    runtime.stage_repo.upsert_document(doc_a)
    runtime.stage_repo.upsert_document(doc_b)
    runtime.stage_repo.insert_blocks(
        [
            make_table_block("block_a_old", doc_a.doc_id),
            make_table_block("block_a_with", doc_a.doc_id),
            make_table_block("block_b_with", doc_b.doc_id),
            make_table_block("block_b_without", doc_b.doc_id),
        ]
    )
    registry_row = next(
        row for row in runtime.stage_repo.list_structure_pattern_registry() if row.canonical_name == "statement_table"
    )

    start_run(runtime, doc_a.doc_id, "run_effect_old")
    finish_run(runtime, "run_effect_old")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(
                run_id="run_effect_old",
                doc_id=doc_a.doc_id,
                block_id="block_a_old",
                candidate_count=2,
                unresolved_count=2,
                event_time_resolved_count=0,
            )
        ]
    )

    start_run(runtime, doc_a.doc_id, "run_effect_mid")
    finish_run(runtime, "run_effect_mid")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(
                run_id="run_effect_mid",
                doc_id=doc_a.doc_id,
                block_id="block_a_with",
                candidate_count=2,
                unresolved_count=1,
                event_time_resolved_count=0,
            )
        ]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_effect_mid",
                run_id="run_effect_mid",
                doc_id=doc_a.doc_id,
                block_id="block_a_with",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=False,
                effect_type="none",
            )
        ]
    )

    start_run(runtime, doc_b.doc_id, "run_effect_new")
    finish_run(runtime, "run_effect_new")
    runtime.stage_repo.insert_structure_pattern_block_run_stats(
        [
            block_stat_row(
                run_id="run_effect_new",
                doc_id=doc_b.doc_id,
                block_id="block_b_with",
                candidate_count=2,
                unresolved_count=0,
                event_time_resolved_count=2,
            ),
            block_stat_row(
                run_id="run_effect_new",
                doc_id=doc_b.doc_id,
                block_id="block_b_without",
                candidate_count=2,
                unresolved_count=2,
                event_time_resolved_count=0,
            ),
        ]
    )
    runtime.stage_repo.insert_structure_pattern_usage_logs(
        [
            usage_row(
                usage_id="spu_effect_new",
                run_id="run_effect_new",
                doc_id=doc_b.doc_id,
                block_id="block_b_with",
                pattern_id=registry_row.pattern_id,
                pattern_type="table_semantic_pattern",
                had_effect=True,
                effect_type="table_semantic_override",
            )
        ]
    )

    health = runtime.structure_pattern_service.get_pattern_registry_health()
    effect_row = health["effectful_usage_run_trend"][0]
    assert effect_row["usage_runs"] == 3
    assert effect_row["completed_runs"] == 3
    assert effect_row["docs"] == 2
    assert effect_row["effectful_runs"] == 1

    hit_row = health["pattern_hit_trend"][0]
    assert hit_row["matched_blocks"] == 2
    assert hit_row["effectful_blocks"] == 1
    assert hit_row["accepted_pattern_hits"] == 2
    assert hit_row["accepted_pattern_effect_hits"] == 1

    quality_row = health["quality_trend"][0]
    assert quality_row["avg_unresolved_with_pattern"] == 0.5
    assert quality_row["avg_unresolved_without_pattern"] == 2.0
    assert quality_row["unresolved_delta"] == 1.5
    assert quality_row["event_time_coverage_with_pattern"] == 0.5
    assert quality_row["event_time_coverage_without_pattern"] == 0.0
