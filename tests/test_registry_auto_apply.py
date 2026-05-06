from __future__ import annotations

import json
import sys
from dataclasses import replace

from src.config import load_settings
from src.models import EntityRegistrySuggestion, FinancialFactCandidate, MetricRegistrySuggestion
from src.pipeline import build_runtime, initialize_storage
from src.utils import utc_now_iso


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


def insert_metric_occurrences(runtime, alias: str, count: int) -> None:
    runtime.stage_repo.insert_financial_fact_candidates(
        [
            FinancialFactCandidate(
                candidate_id=f"ffc_{index}",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric=alias,
                metric_code=None,
                value=10.0 + index,
                unit="USD",
                period="2024",
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time=f"2026-03-28T00:00:0{index}Z",
                version=1,
                source_doc_id=f"doc_{index}",
                source_block_id=f"block_{index}",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            )
            for index in range(count)
        ]
    )


def insert_entity_occurrences(runtime, alias: str, count: int) -> None:
    runtime.stage_repo.insert_financial_fact_candidates(
        [
            FinancialFactCandidate(
                candidate_id=f"efc_{index}",
                entity_id=None,
                entity=alias,
                metric="Revenue",
                metric_code="revenue",
                value=10.0 + index,
                unit="USD",
                period="2024",
                event_time="2024-12-31T00:00:00Z",
                event_time_precision="year",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time=f"2026-03-28T01:00:0{index}Z",
                version=1,
                source_doc_id=f"entity_doc_{index}",
                source_block_id=f"entity_block_{index}",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            )
            for index in range(count)
        ]
    )


def test_auto_apply_metric_map_existing_when_high_confidence_high_frequency_and_no_conflict(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Sales revenue", 3)
    suggestion = MetricRegistrySuggestion(
        suggestion_id="mrs_auto_ok",
        alias="Sales revenue",
        suggested_metric_code="revenue",
        suggested_canonical_name="Revenue",
        suggested_tier="core",
        suggested_category="income_statement",
        action="map_existing",
        confidence=0.95,
        status="validated",
        reason="Safe alias.",
        source_doc_id="doc_0",
        evidence_json="{}",
        llm_provider="fake",
        llm_model="fake",
        created_at=utc_now_iso(),
    )
    runtime.stage_repo.insert_metric_registry_suggestions([suggestion])

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.scanned == 1
    assert summary.eligible == 1
    assert summary.applied == 1
    assert any(row["alias"] == "Sales revenue" and row["metric_code"] == "revenue" for row in runtime.stage_repo.list_metric_registry())
    refreshed = runtime.stage_repo.get_metric_registry_suggestion("mrs_auto_ok")
    assert refreshed is not None
    assert refreshed.status == "applied_auto"
    assert refreshed.apply_mode == "auto"
    assert refreshed.apply_run_id == summary.run_id
    assert refreshed.apply_reason is not None


def test_auto_apply_metric_skips_low_confidence(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Sales revenue", 3)
    runtime.stage_repo.insert_metric_registry_suggestions(
        [
            MetricRegistrySuggestion(
                suggestion_id="mrs_low_conf",
                alias="Sales revenue",
                suggested_metric_code="revenue",
                suggested_canonical_name="Revenue",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.7,
                status="validated",
                reason="Too weak.",
                source_doc_id="doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            )
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.applied == 0
    assert summary.skipped_low_confidence == 1
    refreshed = runtime.stage_repo.get_metric_registry_suggestion("mrs_low_conf")
    assert refreshed is not None
    assert refreshed.status == "validated"
    assert not any(row["alias"] == "Sales revenue" and row["metric_code"] == "revenue" for row in runtime.stage_repo.list_metric_registry())


def test_auto_apply_metric_skips_low_frequency(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Sales revenue", 2)
    runtime.stage_repo.insert_metric_registry_suggestions(
        [
            MetricRegistrySuggestion(
                suggestion_id="mrs_low_freq",
                alias="Sales revenue",
                suggested_metric_code="revenue",
                suggested_canonical_name="Revenue",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.95,
                status="validated",
                reason="Too rare.",
                source_doc_id="doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            )
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.applied == 0
    assert summary.skipped_low_frequency == 1


def test_auto_apply_entity_conflict_with_formal_registry_blocks_apply(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_entity_occurrences(runtime, "Microsoft", 3)
    runtime.stage_repo.add_entity_alias(
        entity_id="microsoft_inc",
        canonical_name="Microsoft Inc.",
        alias="Microsoft Inc.",
    )
    runtime.stage_repo.insert_entity_registry_suggestions(
        [
            EntityRegistrySuggestion(
                suggestion_id="ers_conflict_registry",
                alias="Microsoft",
                suggested_entity_id="microsoft_inc",
                suggested_canonical_name="Microsoft Inc.",
                action="map_existing",
                confidence=0.96,
                status="validated",
                reason="Conflicting target.",
                source_doc_id="entity_doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            )
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="entity",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.applied == 0
    assert summary.skipped_conflict == 1
    refreshed = runtime.stage_repo.get_entity_registry_suggestion("ers_conflict_registry")
    assert refreshed is not None
    assert refreshed.status == "conflict"
    assert refreshed.conflict_flag is True
    assert refreshed.conflict_reason is not None


def test_auto_apply_metric_conflict_with_multiple_staged_targets_blocks_apply(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Net profit", 4)
    runtime.stage_repo.insert_metric_registry_suggestions(
        [
            MetricRegistrySuggestion(
                suggestion_id="mrs_conflict_a",
                alias="Net profit",
                suggested_metric_code="net_income",
                suggested_canonical_name="Net income",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.96,
                status="validated",
                reason="Candidate A.",
                source_doc_id="doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            ),
            MetricRegistrySuggestion(
                suggestion_id="mrs_conflict_b",
                alias="Net profit",
                suggested_metric_code="gross_profit",
                suggested_canonical_name="Gross profit",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.95,
                status="validated",
                reason="Candidate B.",
                source_doc_id="doc_1",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            ),
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.applied == 0
    assert summary.skipped_conflict == 2
    assert runtime.stage_repo.get_metric_registry_suggestion("mrs_conflict_a").status == "conflict"
    assert runtime.stage_repo.get_metric_registry_suggestion("mrs_conflict_b").status == "conflict"


def test_create_new_never_auto_applies(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_entity_occurrences(runtime, "Adobe", 5)
    runtime.stage_repo.insert_entity_registry_suggestions(
        [
            EntityRegistrySuggestion(
                suggestion_id="ers_create_new",
                alias="Adobe",
                suggested_entity_id="adobe_inc",
                suggested_canonical_name="Adobe Inc.",
                action="create_new",
                confidence=0.99,
                status="validated",
                reason="Needs review.",
                source_doc_id="entity_doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            )
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="entity",
        min_confidence=0.9,
        min_frequency=3,
    )

    assert summary.applied == 0
    assert summary.skipped_action == 1
    assert not any(row["entity_id"] == "adobe_inc" for row in runtime.stage_repo.list_entity_registry())


def test_dry_run_does_not_write_registry_or_update_status(tmp_path):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Sales revenue", 3)
    runtime.stage_repo.insert_metric_registry_suggestions(
        [
            MetricRegistrySuggestion(
                suggestion_id="mrs_dry_run",
                alias="Sales revenue",
                suggested_metric_code="revenue",
                suggested_canonical_name="Revenue",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.95,
                status="validated",
                reason="Safe alias.",
                source_doc_id="doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            )
        ]
    )

    summary = runtime.registry_auto_apply_service.run(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=3,
        dry_run=True,
    )

    assert summary.eligible == 1
    assert summary.applied == 0
    refreshed = runtime.stage_repo.get_metric_registry_suggestion("mrs_dry_run")
    assert refreshed is not None
    assert refreshed.status == "validated"
    assert not any(row["alias"] == "Sales revenue" and row["metric_code"] == "revenue" for row in runtime.stage_repo.list_metric_registry())


def test_review_queue_and_conflict_cli_outputs(tmp_path, monkeypatch, capsys):
    runtime = make_runtime(tmp_path)
    insert_metric_occurrences(runtime, "Net profit", 4)
    runtime.stage_repo.insert_metric_registry_suggestions(
        [
                MetricRegistrySuggestion(
                    suggestion_id="mrs_review_1",
                    alias="Net profit",
                    suggested_metric_code="net_income",
                    suggested_canonical_name="Net income",
                    suggested_tier="core",
                    suggested_category="income_statement",
                    action="map_suspected",
                    confidence=0.91,
                    status="needs_review",
                    reason="Looks close.",
                source_doc_id="doc_0",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            ),
            MetricRegistrySuggestion(
                suggestion_id="mrs_review_2",
                alias="Net profit",
                suggested_metric_code="gross_profit",
                suggested_canonical_name="Gross profit",
                suggested_tier="core",
                suggested_category="income_statement",
                action="map_existing",
                confidence=0.95,
                status="validated",
                reason="Conflicting target.",
                source_doc_id="doc_1",
                evidence_json="{}",
                llm_provider="fake",
                llm_model="fake",
                created_at=utc_now_iso(),
            ),
        ]
    )

    from src.cli.registry_review_queue import main as review_main
    from src.cli.registry_conflicts import main as conflicts_main

    monkeypatch.setenv("SQLITE_PATH", str(runtime.settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(runtime.settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(runtime.settings.raw_storage_dir))

    monkeypatch.setattr(sys, "argv", ["registry_review_queue", "--type", "metric", "--limit", "10"])
    review_main()
    review_rows = json.loads(capsys.readouterr().out)
    assert {row["suggestion_id"] for row in review_rows} == {"mrs_review_1", "mrs_review_2"}

    monkeypatch.setattr(sys, "argv", ["registry_conflicts", "--type", "metric", "--limit", "10"])
    conflicts_main()
    conflict_rows = json.loads(capsys.readouterr().out)
    assert len(conflict_rows) == 1
    assert conflict_rows[0]["conflict_type"] == "staging_multiple_targets"
    assert set(conflict_rows[0]["conflicting_targets"]) == {"gross_profit", "net_income"}
