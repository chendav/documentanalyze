from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from src.models import MetricRegistrySuggestion
from src.ui import services


def _configure_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "ui_smoke.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "ui_smoke.duckdb"))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "ui_smoke_raw"))


def test_ui_modules_import(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    importlib.import_module("src.ui.services")
    importlib.import_module("src.ui.app")


def test_save_uploaded_file_preserves_original_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    saved_path = Path(services.save_uploaded_file("NVIDIA-2025-Annual-Report.pdf", b"pdf-bytes"))

    assert saved_path.name == "NVIDIA-2025-Annual-Report.pdf"
    assert saved_path.read_bytes() == b"pdf-bytes"
    assert ".codex-tmp" in saved_path.parts


def test_ui_get_runtime_and_document_layers(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    sample_path = tmp_path / "note.txt"
    sample_path.write_text("Revenue increased in 2025.\nNet income improved.", encoding="utf-8")
    services.initialize_system()
    ingest_result = services.run_ingest(str(sample_path), source_type="txt")
    layers = services.get_document_layers(ingest_result["doc_id"], page_size=10, page_number=1)
    assert layers["document"]["doc_id"] == ingest_result["doc_id"]
    assert "blocks" in layers
    assert "financial_facts" in layers


def test_ui_run_ingest_returns_workbench_fields(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    sample_path = tmp_path / "note.txt"
    sample_path.write_text("Revenue increased in 2025.\nNet income improved.", encoding="utf-8")
    services.initialize_system()

    ingest_result = services.run_ingest(str(sample_path), source_type="txt")

    assert ingest_result["doc_id"].startswith("doc_")
    assert "document" in ingest_result
    assert "raw" in ingest_result
    assert "lineage_count" in ingest_result
    assert ingest_result["raw"]["document"]["doc_id"] == ingest_result["doc_id"]


def test_ui_compile_quality_snapshot_and_delta(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    sample_path = tmp_path / "note.txt"
    sample_path.write_text("Revenue increased in 2025.\nNet income improved.", encoding="utf-8")
    services.initialize_system()
    before = services.get_compile_quality_snapshot(scope="global")
    ingest_result = services.run_ingest(str(sample_path), source_type="txt")
    after = services.get_compile_quality_snapshot(scope="global")
    delta = services.compute_compile_quality_delta(before, after)
    radar_rows = services.build_compile_quality_radar_rows(before, after)

    assert ingest_result["doc_id"].startswith("doc_")
    for axis in services.COMPILE_QUALITY_AXES:
        assert axis in before
        assert axis in after
        assert 0.0 <= before[axis] <= 1.0
        assert 0.0 <= after[axis] <= 1.0
    assert len(delta["metrics"]) == len(services.COMPILE_QUALITY_AXES)
    assert len(radar_rows) == (len(services.COMPILE_QUALITY_AXES) + 1) * 2


def test_ui_compile_quality_snapshot_persistence(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    sample_path = tmp_path / "note.txt"
    sample_path.write_text("Revenue increased in 2025.\nNet income improved.", encoding="utf-8")
    services.initialize_system()
    before = services.get_compile_quality_snapshot(scope="global")
    ingest_result = services.run_ingest(str(sample_path), source_type="txt")
    after = services.get_compile_quality_snapshot(scope="global")
    delta = services.compute_compile_quality_delta(before, after)

    saved = services.save_compile_quality_comparison(
        doc_id=ingest_result["doc_id"],
        before=before,
        after=after,
        delta=delta,
    )
    restored = services.get_last_compile_quality_comparison()

    assert saved["doc_id"] == ingest_result["doc_id"]
    assert restored is not None
    assert restored["doc_id"] == ingest_result["doc_id"]
    assert restored["before"]["scope"] == "global"
    assert restored["after"]["final_fact_count"] >= restored["before"]["final_fact_count"]


def test_ui_apply_metric_suggestion(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    runtime = services.get_runtime()
    services.initialize_system()
    suggestion = MetricRegistrySuggestion(
        suggestion_id="mrs_ui_smoke",
        alias="Net sales",
        suggested_metric_code="revenue",
        suggested_canonical_name="Revenue",
        suggested_tier="core",
        suggested_category="income_statement",
        action="map_existing",
        confidence=0.99,
        status="validated",
        reason="smoke",
        source_doc_id="doc_ui_smoke",
        evidence_json="[]",
        llm_provider="none",
        llm_model="none",
        created_at="2026-03-29T00:00:00Z",
    )
    runtime.stage_repo.insert_metric_registry_suggestions([suggestion])
    result = services.apply_metric_suggestion("mrs_ui_smoke")
    metric_rows = runtime.stage_repo.list_metric_registry()
    assert result["applied"] is True
    assert any(row["alias"] == "Net sales" and row["metric_code"] == "revenue" for row in metric_rows)


def test_ui_prompt_registry_services(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    services.initialize_system()

    active_rows = services.get_active_prompt_registry()
    all_rows = services.list_prompt_registry()
    prompt_id = active_rows[0]["prompt_id"]
    result = services.activate_prompt_version(prompt_id)

    assert len(active_rows) >= 2
    assert len(all_rows) >= 2
    assert result["ok"] is True
    assert result["prompt_id"] == prompt_id


def test_ui_document_workbench(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    sample_path = tmp_path / "note.txt"
    sample_path.write_text("Revenue increased in 2025.\nNet income improved.", encoding="utf-8")
    services.initialize_system()

    ingest_result = services.run_ingest(str(sample_path), source_type="txt")
    payload = services.get_document_workbench(ingest_result["doc_id"], page_size=10, page_number=1)

    assert payload["doc_id"] == ingest_result["doc_id"]
    assert payload["document_summary"]["doc_id"] == ingest_result["doc_id"]
    assert "blocks_summary" in payload
    assert "chunks_summary" in payload
    assert "candidates_summary" in payload
    assert "final_summary" in payload
    assert "raw" in payload
    assert payload["blocks_summary"]["total_blocks"] >= 1
    assert "block_type_breakdown" in payload["blocks_summary"]
    assert payload["chunks_summary"]["chunks_total"] >= 1


def test_ui_registry_auto_apply_returns_evaluations(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    runtime = services.get_runtime()
    services.initialize_system()
    suggestion = MetricRegistrySuggestion(
        suggestion_id="mrs_ui_auto",
        alias="Net sales",
        suggested_metric_code="revenue",
        suggested_canonical_name="Revenue",
        suggested_tier="core",
        suggested_category="income_statement",
        action="map_existing",
        confidence=0.99,
        status="validated",
        reason="smoke",
        source_doc_id="doc_ui_auto",
        evidence_json="[]",
        llm_provider="none",
        llm_model="none",
        created_at="2026-03-29T00:00:00Z",
    )
    runtime.stage_repo.insert_metric_registry_suggestions([suggestion])
    result = services.run_registry_auto_apply(
        suggestion_type="metric",
        min_confidence=0.9,
        min_frequency=1,
        dry_run=True,
    )
    assert "evaluations" in result
    assert isinstance(result["evaluations"], list)


def test_ui_structure_pattern_overview(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    services.initialize_system()
    payload = services.get_structure_pattern_overview()
    assert "review_queue" in payload
    assert "conflicts" in payload
    assert "health" in payload
    assert "stats" in payload
    assert "quality" in payload
    assert "summary" in payload


def test_ui_pipeline_flow_missing_doc(monkeypatch, tmp_path):
    _configure_env(monkeypatch, tmp_path)
    services.initialize_system()

    with pytest.raises(ValueError, match="Document not found"):
        services.get_pipeline_flow("doc_missing")
