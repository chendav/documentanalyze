from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from src.cli.benchmark_entity import CASES as ENTITY_BENCHMARK_CASES
from src.cli.benchmark_entity import run_benchmark as run_entity_benchmark
from src.cli.benchmark_metric import CASES as METRIC_BENCHMARK_CASES
from src.cli.benchmark_metric import run_benchmark as run_metric_benchmark
from src.cli.benchmark_time import CASES as TIME_BENCHMARK_CASES
from src.cli.benchmark_time import run_benchmark as run_time_benchmark
from src.config import Settings, load_settings
from src.models import BenchmarkRunRecord
from src.pipeline import build_runtime, initialize_storage, run_pipeline
from src.registry import ENTITY_PROMPT_TYPE, METRIC_PROMPT_TYPE
from src.storage import SQLiteStageRepository
from src.utils import dump_json, load_json, make_id, utc_now_iso

BENCHMARK_TYPE_SYSTEM_CONVERGENCE = "system_convergence"
DEFAULT_SAMPLE_FILES = [
    "samples/FY26_Q1_Consolidated_Financial_Statements.pdf",
    "samples/goog-10-q-q1-2025.pdf",
    "samples/NVIDIA-2025-Annual-Report.pdf",
]
NOISE_FACT_KEYWORDS = (
    "expected remaining term",
    "effective interest rate",
    "weighted-average exercise price",
    "weighted average exercise price",
    "grant-date fair value per share",
    "shares acquired on vesting",
    "proxy summary",
    "election of directors",
)
NOISE_EVENT_KEYWORDS = (
    "proxy",
    "proposal",
    "signature",
    "stockholder meeting",
    "record date",
    "vesting",
)
TRACKED_DELTA_PATHS = {
    "normalized_entity_coverage": ("aggregate", "normalized_entity_coverage"),
    "normalized_metric_coverage": ("aggregate", "normalized_metric_coverage"),
    "display_only_rate": ("aggregate", "display_only_rate"),
    "non_null_event_time_rate": ("aggregate", "non_null_event_time_rate"),
    "registry_review_backlog_count": ("review_metrics", "registry_review_backlog_count"),
    "registry_conflict_count": ("review_metrics", "registry_conflict_count"),
    "structure_pattern_review_backlog_count": ("review_metrics", "structure_pattern_review_backlog_count"),
    "structure_pattern_conflict_count": ("review_metrics", "structure_pattern_conflict_count"),
    "pattern_unresolved_delta": ("pattern_quality", "unresolved_delta"),
    "pattern_event_time_coverage_with_pattern": ("pattern_quality", "event_time_coverage_with_pattern"),
    "pattern_event_time_coverage_without_pattern": ("pattern_quality", "event_time_coverage_without_pattern"),
    "entity_benchmark_coverage": ("independent_benchmarks", "entity", "coverage"),
    "metric_benchmark_coverage": ("independent_benchmarks", "metric", "coverage"),
    "metric_forbidden_match_failures": ("independent_benchmarks", "metric", "forbidden_match_failures"),
    "time_benchmark_coverage": ("independent_benchmarks", "time", "coverage"),
}


def run_system_convergence_benchmark(
    *,
    settings: Settings | None = None,
    files: list[str] | None = None,
    publish_time: str | None = None,
) -> dict[str, Any]:
    settings = settings or load_settings()
    source_runtime = build_runtime(settings)
    initialize_storage(source_runtime)

    with TemporaryDirectory(prefix="aiinvestment-benchmark-", ignore_cleanup_errors=True) as temp_dir:
        temp_root = Path(temp_dir)
        isolated_settings = replace(
            settings,
            raw_storage_dir=temp_root / "raw",
            sqlite_path=temp_root / "stage.sqlite",
            duckdb_path=temp_root / "final.duckdb",
            mineru_output_root=temp_root / "mineru-output",
        )
        runtime = build_runtime(isolated_settings)
        initialize_storage(runtime)
        _copy_formal_state(source_runtime.stage_repo, runtime.stage_repo)
        summaries, aggregate = _run_pipeline_sample_benchmark(
            runtime=runtime,
            sample_files=files or DEFAULT_SAMPLE_FILES,
            publish_time=publish_time,
        )
        review_metrics = _build_review_metrics(runtime)
        pattern_quality = runtime.structure_pattern_service.get_pattern_quality(all_runs=True)
        active_prompt_versions = _build_active_prompt_versions(runtime.stage_repo)
        independent_benchmarks = {
            "entity": run_entity_benchmark(
                registry_rows=runtime.stage_repo.list_entity_registry(),
                cases=ENTITY_BENCHMARK_CASES,
            ),
            "metric": run_metric_benchmark(
                registry_rows=runtime.stage_repo.list_metric_registry(),
                cases=METRIC_BENCHMARK_CASES,
            ),
            "time": run_time_benchmark(cases=TIME_BENCHMARK_CASES),
        }
        return {
            "benchmark_type": BENCHMARK_TYPE_SYSTEM_CONVERGENCE,
            "created_at": utc_now_iso(),
            "corpus": {
                "sample_files": [str(Path(path)) for path in (files or DEFAULT_SAMPLE_FILES)],
                "entity_case_count": len(ENTITY_BENCHMARK_CASES),
                "metric_case_count": len(METRIC_BENCHMARK_CASES),
                "time_case_count": len(TIME_BENCHMARK_CASES),
            },
            "sample_summaries": summaries,
            "aggregate": aggregate,
            "review_metrics": review_metrics,
            "pattern_quality": pattern_quality,
            "active_prompt_versions": active_prompt_versions,
            "independent_benchmarks": independent_benchmarks,
        }


def persist_benchmark_run(
    stage_repo: SQLiteStageRepository,
    summary: dict[str, Any],
    *,
    label: str | None = None,
    baseline_run_id: str | None = None,
) -> BenchmarkRunRecord:
    run_record = BenchmarkRunRecord(
        run_id=make_id("bmr"),
        benchmark_type=str(summary.get("benchmark_type") or BENCHMARK_TYPE_SYSTEM_CONVERGENCE),
        label=label,
        corpus_json=dump_json(summary.get("corpus") or {}),
        metrics_json=dump_json(summary),
        baseline_run_id=baseline_run_id,
        created_at=utc_now_iso(),
    )
    stage_repo.insert_benchmark_run(run_record)
    return run_record


def get_benchmark_run_details(
    stage_repo: SQLiteStageRepository,
    run_id: str,
) -> dict[str, Any] | None:
    record = stage_repo.get_benchmark_run(run_id)
    if record is None:
        return None
    payload = load_json(record.metrics_json) or {}
    return {
        "run_id": record.run_id,
        "benchmark_type": record.benchmark_type,
        "label": record.label,
        "baseline_run_id": record.baseline_run_id,
        "created_at": record.created_at,
        "corpus": load_json(record.corpus_json) or {},
        "summary": payload,
    }


def list_benchmark_history(
    stage_repo: SQLiteStageRepository,
    *,
    benchmark_type: str = BENCHMARK_TYPE_SYSTEM_CONVERGENCE,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in stage_repo.list_benchmark_runs(benchmark_type=benchmark_type, limit=limit):
        payload = load_json(record.metrics_json) or {}
        aggregate = payload.get("aggregate") or {}
        review_metrics = payload.get("review_metrics") or {}
        rows.append(
            {
                "run_id": record.run_id,
                "label": record.label,
                "benchmark_type": record.benchmark_type,
                "baseline_run_id": record.baseline_run_id,
                "created_at": record.created_at,
                "normalized_entity_coverage": aggregate.get("normalized_entity_coverage", 0.0),
                "normalized_metric_coverage": aggregate.get("normalized_metric_coverage", 0.0),
                "display_only_rate": aggregate.get("display_only_rate", 0.0),
                "non_null_event_time_rate": aggregate.get("non_null_event_time_rate", 0.0),
                "registry_review_backlog_count": review_metrics.get("registry_review_backlog_count", 0),
                "structure_pattern_review_backlog_count": review_metrics.get("structure_pattern_review_backlog_count", 0),
            }
        )
    return rows


def build_benchmark_delta(
    current_summary: dict[str, Any],
    baseline_summary: dict[str, Any],
    *,
    baseline_run_id: str | None = None,
) -> dict[str, Any]:
    changes: dict[str, dict[str, Any]] = {}
    for name, path in TRACKED_DELTA_PATHS.items():
        current_value = _read_nested(current_summary, path)
        baseline_value = _read_nested(baseline_summary, path)
        if current_value is None and baseline_value is None:
            continue
        delta = None
        if isinstance(current_value, (int, float)) and isinstance(baseline_value, (int, float)):
            delta = round(float(current_value) - float(baseline_value), 4)
        changes[name] = {
            "current": current_value,
            "baseline": baseline_value,
            "delta": delta,
        }
    return {
        "baseline_run_id": baseline_run_id,
        "corpus_match": (current_summary.get("corpus") or {}) == (baseline_summary.get("corpus") or {}),
        "active_prompt_versions_changed": current_summary.get("active_prompt_versions") != baseline_summary.get("active_prompt_versions"),
        "changes": changes,
    }


def _copy_formal_state(source_repo: SQLiteStageRepository, target_repo: SQLiteStageRepository) -> None:
    for row in source_repo.list_entity_registry():
        target_repo.add_entity_alias(
            entity_id=str(row["entity_id"]),
            canonical_name=str(row["canonical_name"]),
            alias=str(row["alias"]),
        )
    for row in source_repo.list_metric_registry():
        target_repo.add_metric_alias(
            metric_code=str(row["metric_code"]),
            canonical_name=str(row["canonical_name"]),
            alias=str(row["alias"]),
            tier=str(row["tier"]),
            category=str(row["category"]),
        )
    for prompt_record in source_repo.list_prompt_registry():
        target_repo.upsert_prompt_registry_record(prompt_record)
    target_repo.insert_structure_pattern_registry_records(source_repo.list_structure_pattern_registry())


def _run_pipeline_sample_benchmark(
    *,
    runtime: Any,
    sample_files: list[str],
    publish_time: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    totals = {
        "files_total": len(sample_files),
        "files_processed": 0,
        "files_missing": 0,
        "fact_candidates": 0,
        "final_financial_facts": 0,
        "event_candidates": 0,
        "final_events": 0,
        "resolved_fact_times": 0,
        "total_fact_records": 0,
        "entity_covered_records": 0,
        "total_records": 0,
        "normalized_metric_records": 0,
        "display_only_metric_records": 0,
        "table_blocks": 0,
    }

    for sample_file in sample_files:
        sample_path = Path(sample_file)
        if not sample_path.exists():
            totals["files_missing"] += 1
            summaries.append({"file": str(sample_path), "status": "missing"})
            continue

        result = run_pipeline(str(sample_path), publish_time=publish_time, runtime=runtime)
        chunks = runtime.stage_repo.list_chunks(result.document.doc_id)
        table_block_ids = {block.block_id for block in result.blocks if block.block_type == "table"}
        final_fact_metrics = [fact.metric.lower() for fact in result.financial_facts]
        final_event_descriptions = [event.description.lower() for event in result.events]
        resolved_fact_times = [fact.event_time for fact in result.financial_facts if fact.event_time]
        time_source_breakdown: dict[str, int] = {}
        time_precision_breakdown: dict[str, int] = {}
        for fact in result.financial_facts:
            source = fact.event_time_source or "unresolved"
            time_source_breakdown[source] = time_source_breakdown.get(source, 0) + 1
            precision = fact.event_time_precision or "unknown"
            time_precision_breakdown[precision] = time_precision_breakdown.get(precision, 0) + 1
        entity_covered_records = [
            record for record in [*result.financial_facts, *result.events] if getattr(record, "entity_id", None)
        ]
        normalized_metric_records = [fact for fact in result.financial_facts if fact.metric_code]
        display_only_metric_records = [fact for fact in result.financial_facts if not fact.metric_code]
        summaries.append(
            {
                "file": str(sample_path),
                "doc_id": result.document.doc_id,
                "table_blocks": len(table_block_ids),
                "table_chunk_overlap": sum(1 for chunk in chunks if chunk.block_id in table_block_ids),
                "fact_candidates": len(result.fact_candidates),
                "final_financial_facts": len(result.financial_facts),
                "event_candidates": len(result.event_candidates),
                "final_events": len(result.events),
                "non_null_event_time_rate": round(len(resolved_fact_times) / len(result.financial_facts), 4) if result.financial_facts else 0.0,
                "resolved_event_time_source_breakdown": time_source_breakdown,
                "event_time_precision_breakdown": time_precision_breakdown,
                "normalized_entity_coverage": round(
                    len(entity_covered_records) / max(len(result.financial_facts) + len(result.events), 1),
                    4,
                ),
                "normalized_metric_coverage": round(len(normalized_metric_records) / len(result.financial_facts), 4)
                if result.financial_facts else 0.0,
                "display_only_rate": round(len(display_only_metric_records) / len(result.financial_facts), 4)
                if result.financial_facts else 0.0,
                "noise_fact_hits": {
                    keyword: sum(1 for metric in final_fact_metrics if keyword in metric)
                    for keyword in NOISE_FACT_KEYWORDS
                },
                "noise_event_hits": {
                    keyword: sum(1 for description in final_event_descriptions if keyword in description)
                    for keyword in NOISE_EVENT_KEYWORDS
                },
            }
        )
        totals["files_processed"] += 1
        totals["fact_candidates"] += len(result.fact_candidates)
        totals["final_financial_facts"] += len(result.financial_facts)
        totals["event_candidates"] += len(result.event_candidates)
        totals["final_events"] += len(result.events)
        totals["resolved_fact_times"] += len(resolved_fact_times)
        totals["total_fact_records"] += len(result.financial_facts)
        totals["entity_covered_records"] += len(entity_covered_records)
        totals["total_records"] += len(result.financial_facts) + len(result.events)
        totals["normalized_metric_records"] += len(normalized_metric_records)
        totals["display_only_metric_records"] += len(display_only_metric_records)
        totals["table_blocks"] += len(table_block_ids)

    aggregate = {
        "files_total": totals["files_total"],
        "files_processed": totals["files_processed"],
        "files_missing": totals["files_missing"],
        "table_blocks": totals["table_blocks"],
        "fact_candidates": totals["fact_candidates"],
        "final_financial_facts": totals["final_financial_facts"],
        "event_candidates": totals["event_candidates"],
        "final_events": totals["final_events"],
        "non_null_event_time_rate": round(
            totals["resolved_fact_times"] / totals["total_fact_records"],
            4,
        ) if totals["total_fact_records"] else 0.0,
        "normalized_entity_coverage": round(
            totals["entity_covered_records"] / totals["total_records"],
            4,
        ) if totals["total_records"] else 0.0,
        "normalized_metric_coverage": round(
            totals["normalized_metric_records"] / totals["total_fact_records"],
            4,
        ) if totals["total_fact_records"] else 0.0,
        "display_only_rate": round(
            totals["display_only_metric_records"] / totals["total_fact_records"],
            4,
        ) if totals["total_fact_records"] else 0.0,
    }
    return summaries, aggregate


def _build_review_metrics(runtime: Any) -> dict[str, Any]:
    registry_review_queue = runtime.registry_auto_apply_service.build_review_queue(
        suggestion_type="all",
        min_confidence=runtime.settings.registry_auto_apply_confidence,
        min_frequency=runtime.settings.registry_auto_apply_min_frequency,
        limit=100000,
    )
    registry_conflicts = runtime.registry_auto_apply_service.list_conflicts(
        suggestion_type="all",
        min_confidence=runtime.settings.registry_auto_apply_confidence,
        limit=100000,
    )
    structure_pattern_review_queue = runtime.structure_pattern_service.list_review_queue(
        pattern_type="all",
        min_confidence=runtime.settings.structure_pattern_auto_apply_confidence,
        min_frequency=runtime.settings.structure_pattern_auto_apply_min_frequency,
        limit=100000,
    )
    structure_pattern_conflicts = runtime.structure_pattern_service.list_conflicts(
        pattern_type="all",
        min_confidence=runtime.settings.structure_pattern_auto_apply_confidence,
        limit=100000,
    )
    return {
        "registry_review_backlog_count": len(registry_review_queue),
        "registry_conflict_count": len(registry_conflicts),
        "structure_pattern_review_backlog_count": len(structure_pattern_review_queue),
        "structure_pattern_conflict_count": len(structure_pattern_conflicts),
    }


def _build_active_prompt_versions(stage_repo: SQLiteStageRepository) -> dict[str, int]:
    versions: dict[str, int] = {}
    for prompt_type in (ENTITY_PROMPT_TYPE, METRIC_PROMPT_TYPE):
        active = stage_repo.get_active_prompt_registry_record(prompt_type)
        if active is not None:
            versions[prompt_type] = active.version
    return versions


def _read_nested(payload: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = payload
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current
