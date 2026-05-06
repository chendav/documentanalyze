from __future__ import annotations

from dataclasses import replace
import json
import sys

from src.config import load_settings
from src.extraction import CandidateExtractor
from src.models import Block, StructurePatternSuggestionRecord
from src.pipeline import build_runtime, initialize_storage
from src.structure_patterns import StructurePatternService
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


def make_table_block(block_id: str = "block_1", doc_id: str = "doc_1") -> Block:
    payload = {
        "table_title": "Consolidated Statements of Operations",
        "column_headers": ["Metric", "2025", "2024"],
        "header_rows": [["Year Ended June 30", "2025", "2024"]],
        "rows": [["Revenue", "100", "90"]],
        "footnotes": [],
        "document_context": "Consolidated Statements of Operations",
        "normalized_table": {
            "table_title": "Consolidated Statements of Operations",
            "table_semantics": "standard",
            "document_context": "Consolidated Statements of Operations",
            "column_headers": ["Metric", "2025", "2024"],
            "header_rows": [["Year Ended June 30", "2025", "2024"]],
            "footnotes": [],
            "table_period_hint": "June 30, 2025",
            "value_columns": [
                {"column_index": 1, "header": "2025", "period": "June 30, 2025", "measure_label": None, "semantic_type": "period_value"},
                {"column_index": 2, "header": "2024", "period": "June 30, 2024", "measure_label": None, "semantic_type": "period_value"},
            ],
            "rows": [
                {
                    "row_index": 0,
                    "row_type": "data",
                    "row_header": "Revenue",
                    "section_path": [],
                    "rollforward_phase": None,
                    "values": [
                        {"column_index": 1, "header": "2025", "period": "June 30, 2025", "measure_label": None, "semantic_type": "period_value", "raw_value": "100", "numeric_value": 100.0},
                        {"column_index": 2, "header": "2024", "period": "June 30, 2024", "measure_label": None, "semantic_type": "period_value", "raw_value": "90", "numeric_value": 90.0},
                    ],
                }
            ],
        },
    }
    return Block(
        block_id=block_id,
        doc_id=doc_id,
        block_type="table",
        block_index=0,
        raw_content=dump_json(payload),
        page_no=1,
        ingestion_time=utc_now_iso(),
    )


def test_seed_pattern_matches_signature(tmp_path):
    runtime = make_runtime(tmp_path)
    block = make_table_block()
    data, normalized_table = runtime.extractor.prepare_table_payload(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": None},
    )
    assert data
    observation = runtime.structure_pattern_service.observe_table_block(block, normalized_table, persist=False)
    assert any(match.registry_record.canonical_name == "statement_table" for match in observation.matches)
    assert any(match.registry_record.canonical_name == "YEAR ENDED <DATE>" for match in observation.matches)


def test_unmatched_structure_pattern_writes_suggestion(tmp_path):
    runtime = make_runtime(tmp_path)
    block = make_table_block()
    data, normalized_table = runtime.extractor.prepare_table_payload(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": None},
    )
    normalized_table["table_title"] = "Note 7 - Fair Value Disclosures"
    normalized_table["table_semantics"] = "standard"
    normalized_table["rows"].append(
        {
            "row_index": 1,
            "row_type": "note",
            "row_header": "Descriptor only",
            "section_path": [],
            "rollforward_phase": None,
            "values": [],
        }
    )
    for column in normalized_table["value_columns"]:
        column["semantic_type"] = "descriptor"
        column["period"] = None
    observation = runtime.structure_pattern_service.observe_table_block(block, normalized_table, persist=True)
    assert any(suggestion.signature == "explanatory_table_with_descriptor_columns" for suggestion in observation.suggestions)


def test_structure_pattern_frequency_aggregates_across_documents(tmp_path):
    runtime = make_runtime(tmp_path)
    service = runtime.structure_pattern_service
    suggestions = [
        StructurePatternSuggestionRecord(
            suggestion_id=f"sps_{index}",
            pattern_type="table_semantic_pattern",
            signature="custom_energy_note_table",
            canonical_name="note_table_with_period_columns",
            action="map_existing",
            status="validated",
            confidence=0.96,
            reason="Observed repeatedly.",
            matcher_json="{}",
            examples_json="{}",
            source_doc_id=f"doc_{index}",
            source_block_id=f"block_{index}",
            created_at=utc_now_iso(),
        )
        for index in range(3)
    ]
    runtime.stage_repo.insert_structure_pattern_suggestions(suggestions)
    frequency = service.compute_signature_frequency("table_semantic_pattern", "custom_energy_note_table")
    assert frequency.occurrence_count == 3
    assert frequency.doc_count == 3


def test_structure_pattern_conflict_blocks_auto_apply(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.stage_repo.insert_structure_pattern_suggestions(
        [
            StructurePatternSuggestionRecord(
                suggestion_id="sps_conflict_1",
                pattern_type="table_semantic_pattern",
                signature="custom_statement_variant",
                canonical_name="statement_table",
                action="map_existing",
                status="validated",
                confidence=0.96,
                reason="A",
                matcher_json="{}",
                examples_json="{}",
                source_doc_id="doc_a",
                source_block_id="block_a",
                created_at=utc_now_iso(),
            ),
            StructurePatternSuggestionRecord(
                suggestion_id="sps_conflict_2",
                pattern_type="table_semantic_pattern",
                signature="custom_statement_variant",
                canonical_name="note_table_with_period_columns",
                action="map_existing",
                status="validated",
                confidence=0.95,
                reason="B",
                matcher_json="{}",
                examples_json="{}",
                source_doc_id="doc_b",
                source_block_id="block_b",
                created_at=utc_now_iso(),
            ),
        ]
    )
    summary = runtime.structure_pattern_service.auto_apply(
        pattern_type="all",
        min_confidence=0.95,
        min_frequency=1,
        dry_run=False,
    )
    assert summary["applied"] == 0
    assert summary["skipped_conflict"] == 2
    assert runtime.stage_repo.get_structure_pattern_suggestion("sps_conflict_1").status == "conflict"


def test_create_new_structure_pattern_never_auto_applies(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.stage_repo.insert_structure_pattern_suggestions(
        [
            StructurePatternSuggestionRecord(
                suggestion_id="sps_create_new",
                pattern_type="header_shape_pattern",
                signature="totally_new_header_shape",
                canonical_name="totally_new_header_shape",
                action="create_new",
                status="validated",
                confidence=0.99,
                reason="New.",
                matcher_json="{}",
                examples_json="{}",
                source_doc_id="doc_a",
                source_block_id="block_a",
                created_at=utc_now_iso(),
            )
        ]
    )
    summary = runtime.structure_pattern_service.auto_apply(
        pattern_type="all",
        min_confidence=0.95,
        min_frequency=1,
        dry_run=False,
    )
    assert summary["applied"] == 0
    assert summary["skipped_action"] == 1


def test_map_existing_structure_pattern_auto_applies_when_safe(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.stage_repo.insert_structure_pattern_suggestions(
        [
            StructurePatternSuggestionRecord(
                suggestion_id=f"sps_apply_{index}",
                pattern_type="table_semantic_pattern",
                signature="custom_statement_variant",
                canonical_name="statement_table",
                action="map_existing",
                status="validated",
                confidence=0.97,
                reason="Safe.",
                matcher_json=dump_json({"shape": "variant"}),
                examples_json=dump_json({"example": index}),
                source_doc_id=f"doc_{index}",
                source_block_id=f"block_{index}",
                created_at=utc_now_iso(),
            )
            for index in range(3)
        ]
    )
    summary = runtime.structure_pattern_service.auto_apply(
        pattern_type="all",
        min_confidence=0.95,
        min_frequency=3,
        dry_run=False,
    )
    assert summary["eligible"] == 3
    assert summary["applied"] == 3
    registry_rows = runtime.stage_repo.list_structure_pattern_registry(pattern_type="table_semantic_pattern")
    assert any(row.signature == "custom_statement_variant" and row.canonical_name == "statement_table" for row in registry_rows)
    refreshed = runtime.stage_repo.get_structure_pattern_suggestion("sps_apply_0")
    assert refreshed is not None
    assert refreshed.status == "applied_auto"
    assert refreshed.apply_mode == "auto"
    assert refreshed.apply_run_id is not None
    assert refreshed.apply_reason is not None


def test_structure_pattern_dry_run_does_not_write_registry(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.stage_repo.insert_structure_pattern_suggestions(
        [
            StructurePatternSuggestionRecord(
                suggestion_id=f"sps_dry_{index}",
                pattern_type="table_semantic_pattern",
                signature="custom_dry_variant",
                canonical_name="statement_table",
                action="map_existing",
                status="validated",
                confidence=0.97,
                reason="Safe.",
                matcher_json=dump_json({"shape": "variant"}),
                examples_json=dump_json({"example": index}),
                source_doc_id=f"doc_{index}",
                source_block_id=f"block_{index}",
                created_at=utc_now_iso(),
            )
            for index in range(3)
        ]
    )
    summary = runtime.structure_pattern_service.auto_apply(
        pattern_type="all",
        min_confidence=0.95,
        min_frequency=3,
        dry_run=True,
    )
    assert summary["eligible"] == 3
    assert summary["applied"] == 0
    assert not any(row.signature == "custom_dry_variant" for row in runtime.stage_repo.list_structure_pattern_registry())
    assert runtime.stage_repo.get_structure_pattern_suggestion("sps_dry_0").status == "validated"


def test_manual_apply_updates_status_and_registry(tmp_path):
    runtime = make_runtime(tmp_path)
    suggestion = StructurePatternSuggestionRecord(
        suggestion_id="sps_manual",
        pattern_type="period_anchor_pattern",
        signature="custom_anchor_variant",
        canonical_name="YEAR ENDED <DATE>",
        action="map_existing",
        status="validated",
        confidence=0.97,
        reason="Manual.",
        matcher_json=dump_json({"anchor": "custom"}),
        examples_json=dump_json({"example": 1}),
        source_doc_id="doc_manual",
        source_block_id="block_manual",
        created_at=utc_now_iso(),
    )
    runtime.stage_repo.insert_structure_pattern_suggestions([suggestion])
    record = runtime.structure_pattern_service.apply_structure_pattern_suggestion(
        "sps_manual",
        mode="manual",
        run_id="run_manual",
        apply_reason="Manual test apply.",
    )
    assert record.signature == "custom_anchor_variant"
    refreshed = runtime.stage_repo.get_structure_pattern_suggestion("sps_manual")
    assert refreshed is not None
    assert refreshed.status == "applied"
    assert refreshed.apply_mode == "manual"


def test_structure_pattern_cli_outputs(tmp_path, monkeypatch, capsys):
    runtime = make_runtime(tmp_path)
    runtime.stage_repo.insert_structure_pattern_suggestions(
        [
            StructurePatternSuggestionRecord(
                suggestion_id="sps_cli_a",
                pattern_type="table_semantic_pattern",
                signature="custom_cli_variant",
                canonical_name="statement_table",
                action="map_suspected",
                status="needs_review",
                confidence=0.96,
                reason="Review.",
                matcher_json="{}",
                examples_json="{}",
                source_doc_id="doc_a",
                source_block_id="block_a",
                created_at=utc_now_iso(),
            ),
            StructurePatternSuggestionRecord(
                suggestion_id="sps_cli_b",
                pattern_type="table_semantic_pattern",
                signature="custom_cli_variant",
                canonical_name="note_table_with_period_columns",
                action="map_existing",
                status="validated",
                confidence=0.96,
                reason="Conflict.",
                matcher_json="{}",
                examples_json="{}",
                source_doc_id="doc_b",
                source_block_id="block_b",
                created_at=utc_now_iso(),
            ),
        ]
    )
    monkeypatch.setenv("SQLITE_PATH", str(runtime.settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(runtime.settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(runtime.settings.raw_storage_dir))

    from src.cli.structure_pattern_review_queue import main as review_main
    from src.cli.structure_pattern_conflicts import main as conflicts_main

    monkeypatch.setattr(sys, "argv", ["structure_pattern_review_queue", "--type", "all", "--limit", "10"])
    review_main()
    review_rows = json.loads(capsys.readouterr().out)
    assert {row["suggestion_id"] for row in review_rows} == {"sps_cli_a", "sps_cli_b"}

    monkeypatch.setattr(sys, "argv", ["structure_pattern_conflicts", "--type", "all", "--limit", "10"])
    conflicts_main()
    conflict_rows = json.loads(capsys.readouterr().out)
    assert len(conflict_rows) == 1
    assert conflict_rows[0]["conflict_type"] == "staging_multiple_targets"


def test_period_anchor_pattern_hint_changes_event_time_resolution(tmp_path):
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_period_hint",
        doc_id="doc_period_hint",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Consolidated Statements of Operations | Year Ended June 30",
                "column_headers": ["Metric", "", ""],
                "header_rows": [["Year Ended June 30", "2025", "2024"]],
                "rows": [],
                "footnotes": [],
                "document_context": "Consolidated Statements of Operations",
            }
        ),
        ingestion_time=utc_now_iso(),
    )
    normalized_table = {
        "table_title": "Consolidated Statements of Operations | Year Ended June 30",
        "table_semantics": "standard",
        "document_context": "Consolidated Statements of Operations",
        "column_headers": ["Metric", "", ""],
        "header_rows": [["Year Ended June 30", "2025", "2024"]],
        "footnotes": [],
        "table_period_hint": "June 30, 2025",
        "value_columns": [{"column_index": 1, "header": "", "period": None, "measure_label": None, "semantic_type": "measure_value"}],
        "rows": [
            {
                "row_index": 0,
                "row_type": "data",
                "row_header": "2024",
                "section_path": [],
                "rollforward_phase": None,
                "values": [
                    {"column_index": 1, "header": "", "period": None, "measure_label": None, "semantic_type": "measure_value", "raw_value": "10", "numeric_value": 10.0},
                ],
            }
        ],
    }
    candidates_without_hint = extractor.process_table_block_with_hints(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": "Microsoft"},
        table_payload=load_table_payload(block),
        normalized_table=normalized_table,
        structure_hints={},
    )
    candidates_with_hint = extractor.process_table_block_with_hints(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": "Microsoft"},
        table_payload=load_table_payload(block),
        normalized_table=normalized_table,
        structure_hints={"period_anchor_patterns": ["single anchor row with table_period_hint"]},
    )
    assert candidates_without_hint[0].event_time != candidates_with_hint[0].event_time
    assert candidates_with_hint[0].event_time == "2025-06-30T00:00:00Z"


def test_header_shape_pattern_hint_adds_measure_label(tmp_path):
    extractor = CandidateExtractor("test-extractor")
    block = make_table_block("block_measure_hint", "doc_measure_hint")
    normalized_table = {
        "table_title": "Lease maturity analysis",
        "table_semantics": "standard",
        "document_context": "Lease maturity analysis",
        "column_headers": ["Metric", "", "Thereafter"],
        "header_rows": [["Lease maturity analysis", "2025", "Thereafter"]],
        "footnotes": [],
        "table_period_hint": None,
        "value_columns": [
            {"column_index": 1, "header": "", "period": "2025", "measure_label": None, "semantic_type": "measure_value"},
            {"column_index": 2, "header": "Thereafter", "period": None, "measure_label": None, "semantic_type": "measure_value"},
        ],
        "rows": [
            {
                "row_index": 0,
                "row_type": "data",
                "row_header": "Operating leases",
                "section_path": [],
                "rollforward_phase": None,
                "values": [
                    {"column_index": 2, "header": "Thereafter", "period": None, "measure_label": None, "semantic_type": "measure_value", "raw_value": "50", "numeric_value": 50.0},
                ],
            }
        ],
    }
    without_hint = extractor.process_table_block_with_hints(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": "Microsoft"},
        table_payload=load_table_payload(block),
        normalized_table=normalized_table,
        structure_hints={},
    )
    with_hint = extractor.process_table_block_with_hints(
        block,
        {"document_title": "Doc", "document_context": "Doc", "entity_hint": "Microsoft"},
        table_payload=load_table_payload(block),
        normalized_table=normalized_table,
        structure_hints={"header_shape_patterns": ["left_stub + grouped_measure + right_period_values"]},
    )
    assert "Thereafter" not in without_hint[0].metric
    assert with_hint[0].metric.endswith(" | Thereafter")


def load_table_payload(block: Block) -> dict[str, object]:
    from src.utils import load_json

    return load_json(block.raw_content)
