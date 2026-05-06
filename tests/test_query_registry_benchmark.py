from __future__ import annotations

from src.benchmarking import build_benchmark_delta, get_benchmark_run_details, list_benchmark_history, persist_benchmark_run, run_system_convergence_benchmark
from src.cli.benchmark_entity import run_benchmark as run_entity_benchmark
from src.cli.benchmark_metric import run_benchmark as run_metric_benchmark
from src.cli.benchmark_time import run_benchmark as run_time_benchmark
from src.config import load_settings
from src.cli.query_time_stats import build_unresolved_breakdown
from src.metrics import group_metric_registry_rows
from src.models import Block, FinancialFact, FinancialFactCandidate
from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def make_runtime(tmp_path, monkeypatch):
    fake_script = tmp_path / "fake-mineru.ps1"
    fake_script.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "stage.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "final.duckdb"))
    monkeypatch.setenv("MINERU_OUTPUT_ROOT", str(tmp_path / "mineru-output"))
    monkeypatch.setenv("MINERU_SCRIPT_PATH", str(fake_script))
    monkeypatch.setenv("PARSER_VERSION", "test-parser")
    monkeypatch.setenv("EXTRACTOR_VERSION", "test-extractor")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding")
    monkeypatch.setenv("VECTOR_DIM", "4")
    runtime = build_runtime()
    initialize_storage(runtime)
    return runtime


def test_metric_registry_groups_rows_by_metric_code(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    grouped = group_metric_registry_rows(runtime.stage_repo.list_metric_registry())

    revenue = next(item for item in grouped if item["metric_code"] == "revenue")
    assert revenue["tier"] == "core"
    assert "revenue" in revenue["aliases"]
    assert "net sales" in revenue["aliases"]


def test_query_financial_facts_filters_by_entity_metric_and_time(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.final_repo.insert_financial_facts(
        [
            FinancialFact(
                fact_id="fact_1",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Revenue",
                metric_code="revenue",
                value=120.0,
                unit="USD million",
                period="2023Q1",
                event_time="2023-03-31T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time="2026-03-20T00:00:00Z",
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_1",
                source_block_id="block_1",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_2",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Revenue",
                metric_code="revenue",
                value=130.0,
                unit="USD million",
                period="2023Q2",
                event_time="2023-06-30T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time="2026-03-20T00:00:00Z",
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_1",
                source_block_id="block_2",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
        ]
    )

    records = runtime.final_repo.query_financial_facts(
        entity_id="apple_inc",
        metric_code="revenue",
        event_time_from="2023-04-01T00:00:00Z",
        event_time_to="2023-12-31T00:00:00Z",
    )
    assert [record.fact_id for record in records] == ["fact_2"]


def test_query_financial_facts_filters_by_doc_and_metric_tier(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.final_repo.insert_financial_facts(
        [
            FinancialFact(
                fact_id="fact_core",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Gross profit",
                metric_code="gross_profit",
                value=55.0,
                unit="USD million",
                period="2023Q1",
                event_time="2023-03-31T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_core",
                source_block_id="block_1",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_display",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Long-lived assets by geography",
                metric_code=None,
                value=10.0,
                unit="USD million",
                period="2023Q1",
                event_time="2023-03-31T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_core",
                source_block_id="block_2",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
        ]
    )

    core_records = runtime.final_repo.query_financial_facts(
        doc_id="doc_core",
        metric_codes=["gross_profit"],
        limit=None,
    )
    display_only_records = runtime.final_repo.query_financial_facts(
        doc_id="doc_core",
        display_only_only=True,
        limit=None,
    )

    assert [record.fact_id for record in core_records] == ["fact_core"]
    assert [record.fact_id for record in display_only_records] == ["fact_display"]


def test_query_time_stats_reports_source_and_precision_distribution(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.final_repo.insert_financial_facts(
        [
            FinancialFact(
                fact_id="fact_1",
                entity_id="alphabet_inc",
                entity="Alphabet Inc.",
                metric="Revenue",
                metric_code="revenue",
                value=90.0,
                unit="USD million",
                period="2023Q1",
                event_time="2023-03-31T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time="2026-03-20T00:00:00Z",
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_2",
                source_block_id="block_1",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_2",
                entity_id="alphabet_inc",
                entity="Alphabet Inc.",
                metric="Operating income",
                metric_code="operating_income",
                value=20.0,
                unit="USD million",
                period="2023",
                event_time="2023-12-31T00:00:00Z",
                event_time_precision="year",
                event_time_source="explicit",
                publish_time="2026-03-20T00:00:00Z",
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_2",
                source_block_id="block_2",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
        ]
    )

    source_stats = runtime.final_repo.event_time_source_stats("doc_2")
    precision_stats = runtime.final_repo.event_time_precision_distribution(doc_id="doc_2", entity_id="alphabet_inc")

    assert {item["event_time_source"]: item["record_count"] for item in source_stats} == {"explicit": 1, "table_header": 1}
    assert {item["event_time_precision"]: item["record_count"] for item in precision_stats} == {"quarter": 1, "year": 1}


def test_registry_add_metric_alias_updates_runtime_normalizer(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.stage_repo.add_metric_alias(
        metric_code="deferred_revenue",
        canonical_name="Deferred revenue",
        alias="customer advances",
        tier="extended",
        category="balance_sheet",
    )
    runtime.extractor.refresh_registries(
        runtime.stage_repo.list_entity_registry(),
        runtime.stage_repo.list_metric_registry(),
    )

    resolution = runtime.extractor.metric_normalizer.normalize("Customer advances")
    assert resolution.metric_code == "deferred_revenue"
    assert resolution.metric_tier == "extended"


def test_registry_add_entity_alias_updates_runtime_normalizer(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.stage_repo.add_entity_alias(
        entity_id="tesla_inc",
        canonical_name="Tesla, Inc.",
        alias="TSLA",
    )
    runtime.extractor.refresh_registries(
        runtime.stage_repo.list_entity_registry(),
        runtime.stage_repo.list_metric_registry(),
    )

    resolution = runtime.extractor.entity_normalizer.normalize("TSLA")
    assert resolution.entity_id == "tesla_inc"
    assert resolution.entity == "Tesla, Inc."


def test_independent_benchmarks_report_expected_coverage():
    time_result = run_time_benchmark()
    entity_result = run_entity_benchmark()
    metric_result = run_metric_benchmark()

    assert time_result["coverage"] == 1.0
    assert entity_result["coverage"] == 1.0
    assert metric_result["coverage"] >= 0.8
    assert metric_result["forbidden_match_failures"] == 0
    deferred_case = next(case for case in metric_result["cases"] if case["metric"] == "Deferred revenue")
    assert deferred_case["metric_code"] == "deferred_revenue"


def test_list_unresolved_metrics_supports_grouping_and_recent(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.stage_repo.insert_financial_fact_candidates(
        [
            FinancialFactCandidate(
                candidate_id="ffc_1",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Custom metric A",
                metric_code=None,
                value=1.0,
                unit=None,
                period="2023Q1",
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time="2026-03-26T00:00:00Z",
                version=1,
                source_doc_id="doc_a",
                source_block_id="block_a",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            ),
            FinancialFactCandidate(
                candidate_id="ffc_2",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Custom metric A",
                metric_code=None,
                value=2.0,
                unit=None,
                period="2023Q2",
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_b",
                source_block_id="block_b",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            ),
            FinancialFactCandidate(
                candidate_id="ffc_3",
                entity_id="alphabet_inc",
                entity="Alphabet Inc.",
                metric="Custom metric B",
                metric_code=None,
                value=3.0,
                unit=None,
                period="2023Q2",
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time="2026-03-27T12:00:00Z",
                version=1,
                source_doc_id="doc_b",
                source_block_id="block_c",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            ),
        ]
    )

    by_metric = runtime.stage_repo.list_unresolved_metrics(group_by="metric", limit=10)
    by_doc = runtime.stage_repo.list_unresolved_metrics(group_by="doc", limit=10)
    by_entity = runtime.stage_repo.list_unresolved_metrics(group_by="entity", limit=10)
    recent = runtime.stage_repo.list_unresolved_metrics(group_by="metric", recent=True, limit=10)

    assert by_metric[0]["label"] == "Custom metric A"
    assert by_metric[0]["occurrence_count"] == 2
    assert set(by_metric[0]["sample_doc_ids"]) == {"doc_a", "doc_b"}
    assert {row["label"] for row in by_doc} == {"doc_a", "doc_b"}
    assert {row["label"] for row in by_entity} == {"apple_inc", "alphabet_inc"}
    assert recent[0]["label"] == "Custom metric B"


def test_unresolved_time_breakdown_reports_block_type_and_table_semantics(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.stage_repo.insert_blocks(
        [
            Block(
                block_id="block_table",
                doc_id="doc_time",
                block_type="table",
                block_index=0,
                raw_content=dump_json({"normalized_table": {"table_semantics": "rollforward"}}),
                page_no=1,
                event_time=None,
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
            ),
            Block(
                block_id="block_para",
                doc_id="doc_time",
                block_type="paragraph",
                block_index=1,
                raw_content="Narrative block",
                page_no=1,
                event_time=None,
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
            ),
        ]
    )
    runtime.final_repo.insert_financial_facts(
        [
            FinancialFact(
                fact_id="fact_table",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Unresolved table fact",
                metric_code=None,
                value=1.0,
                unit=None,
                period=None,
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_time",
                source_block_id="block_table",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_para",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Unresolved paragraph fact",
                metric_code=None,
                value=1.0,
                unit=None,
                period=None,
                event_time=None,
                event_time_precision=None,
                event_time_source=None,
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_time",
                source_block_id="block_para",
                source_chunk_id=None,
                confidence=0.8,
                extractor_version="test",
            ),
        ]
    )

    facts = runtime.final_repo.query_financial_facts(doc_id="doc_time", limit=None)
    breakdown = build_unresolved_breakdown(runtime, facts)

    assert {item["block_type"]: item["record_count"] for item in breakdown["unresolved_block_type_breakdown"]} == {
        "table": 1,
        "paragraph": 1,
    }
    assert breakdown["unresolved_table_semantics_breakdown"] == [{"table_semantics": "rollforward", "record_count": 1}]
    assert breakdown["top_unresolved_blocks"][0]["source_block_id"] in {"block_table", "block_para"}


def test_display_only_and_metric_alias_queries(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    runtime.final_repo.insert_financial_facts(
        [
            FinancialFact(
                fact_id="fact_1",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Revenue",
                metric_code="revenue",
                value=100.0,
                unit="USD million",
                period="2023Q1",
                event_time="2023-03-31T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_x",
                source_block_id="block_1",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_2",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Net sales",
                metric_code="revenue",
                value=105.0,
                unit="USD million",
                period="2023Q2",
                event_time="2023-06-30T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_y",
                source_block_id="block_2",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
            FinancialFact(
                fact_id="fact_3",
                entity_id="apple_inc",
                entity="Apple Inc.",
                metric="Custom display metric",
                metric_code=None,
                value=10.0,
                unit="USD million",
                period="2023Q2",
                event_time="2023-06-30T00:00:00Z",
                event_time_precision="quarter",
                event_time_source="table_header",
                publish_time=None,
                ingestion_time="2026-03-27T00:00:00Z",
                version=1,
                source_doc_id="doc_y",
                source_block_id="block_3",
                source_chunk_id=None,
                confidence=0.9,
                extractor_version="test",
            ),
        ]
    )

    display_only_rows = runtime.final_repo.list_display_only_metrics(entity_id="apple_inc", limit=10)
    doc_filtered_display_only_rows = runtime.final_repo.list_display_only_metrics(doc_id="doc_y", limit=10)
    alias_rows = runtime.final_repo.list_metric_alias_stats("revenue", limit=10)

    assert display_only_rows[0]["label"] == "Custom display metric"
    assert display_only_rows[0]["occurrence_count"] == 1
    assert doc_filtered_display_only_rows == [
        {
            "label": "Custom display metric",
            "occurrence_count": 1,
            "doc_count": 1,
            "entity_count": 1,
        }
    ]
    assert {row["label"] for row in alias_rows} == {"Revenue", "Net sales"}


def test_benchmark_run_persistence_and_history(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    summary = {
        "benchmark_type": "system_convergence",
        "created_at": "2026-03-30T00:00:00Z",
        "corpus": {"sample_files": ["samples/a.pdf"], "entity_case_count": 5, "metric_case_count": 14, "time_case_count": 3},
        "aggregate": {
            "normalized_entity_coverage": 0.75,
            "normalized_metric_coverage": 0.5,
            "display_only_rate": 0.5,
            "non_null_event_time_rate": 0.8,
        },
        "review_metrics": {
            "registry_review_backlog_count": 3,
            "registry_conflict_count": 1,
            "structure_pattern_review_backlog_count": 2,
            "structure_pattern_conflict_count": 1,
        },
        "pattern_quality": {
            "unresolved_delta": 0.4,
            "event_time_coverage_with_pattern": 0.9,
            "event_time_coverage_without_pattern": 0.6,
        },
        "active_prompt_versions": {
            "entity_normalization": 1,
            "metric_normalization": 1,
        },
        "independent_benchmarks": {
            "entity": {"coverage": 1.0},
            "metric": {"coverage": 0.9, "forbidden_match_failures": 0},
            "time": {"coverage": 1.0},
        },
    }

    record = persist_benchmark_run(runtime.stage_repo, summary, label="baseline")
    details = get_benchmark_run_details(runtime.stage_repo, record.run_id)
    history = list_benchmark_history(runtime.stage_repo, limit=5)

    assert details is not None
    assert details["run_id"] == record.run_id
    assert details["summary"]["aggregate"]["normalized_entity_coverage"] == 0.75
    assert history[0]["run_id"] == record.run_id
    assert history[0]["registry_review_backlog_count"] == 3


def test_build_benchmark_delta_reports_changes():
    baseline = {
        "corpus": {"sample_files": ["samples/a.pdf"]},
        "aggregate": {
            "normalized_entity_coverage": 0.7,
            "normalized_metric_coverage": 0.6,
            "display_only_rate": 0.4,
            "non_null_event_time_rate": 0.5,
        },
        "review_metrics": {
            "registry_review_backlog_count": 4,
            "registry_conflict_count": 2,
            "structure_pattern_review_backlog_count": 3,
            "structure_pattern_conflict_count": 1,
        },
        "pattern_quality": {
            "unresolved_delta": 0.2,
            "event_time_coverage_with_pattern": 0.7,
            "event_time_coverage_without_pattern": 0.3,
        },
        "independent_benchmarks": {
            "entity": {"coverage": 1.0},
            "metric": {"coverage": 0.8, "forbidden_match_failures": 1},
            "time": {"coverage": 1.0},
        },
        "active_prompt_versions": {"entity_normalization": 1, "metric_normalization": 1},
    }
    current = {
        "corpus": {"sample_files": ["samples/a.pdf"]},
        "aggregate": {
            "normalized_entity_coverage": 0.8,
            "normalized_metric_coverage": 0.7,
            "display_only_rate": 0.2,
            "non_null_event_time_rate": 0.9,
        },
        "review_metrics": {
            "registry_review_backlog_count": 2,
            "registry_conflict_count": 1,
            "structure_pattern_review_backlog_count": 1,
            "structure_pattern_conflict_count": 0,
        },
        "pattern_quality": {
            "unresolved_delta": 0.6,
            "event_time_coverage_with_pattern": 0.9,
            "event_time_coverage_without_pattern": 0.4,
        },
        "independent_benchmarks": {
            "entity": {"coverage": 1.0},
            "metric": {"coverage": 0.9, "forbidden_match_failures": 0},
            "time": {"coverage": 1.0},
        },
        "active_prompt_versions": {"entity_normalization": 2, "metric_normalization": 1},
    }

    delta = build_benchmark_delta(current, baseline, baseline_run_id="bmr_old")

    assert delta["baseline_run_id"] == "bmr_old"
    assert delta["corpus_match"] is True
    assert delta["active_prompt_versions_changed"] is True
    assert delta["changes"]["normalized_entity_coverage"]["delta"] == 0.1
    assert delta["changes"]["metric_forbidden_match_failures"]["delta"] == -1.0


def test_run_system_convergence_benchmark_handles_missing_files(tmp_path, monkeypatch):
    make_runtime(tmp_path, monkeypatch)
    missing_file = tmp_path / "missing.pdf"

    summary = run_system_convergence_benchmark(
        settings=load_settings(),
        files=[str(missing_file)],
    )

    assert summary["aggregate"]["files_total"] == 1
    assert summary["aggregate"]["files_missing"] == 1
    assert summary["sample_summaries"] == [{"file": str(missing_file), "status": "missing"}]
    assert summary["active_prompt_versions"]["entity_normalization"] >= 1
