from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.api import create_app
from src.pipeline import build_runtime, initialize_storage, run_pipeline


def make_runtime(tmp_path, monkeypatch):
    fake_script = tmp_path / "fake-mineru.ps1"
    fake_script.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "stage.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "final.duckdb"))
    monkeypatch.setenv("MINERU_OUTPUT_ROOT", str(tmp_path / "mineru-output"))
    monkeypatch.setenv("MINERU_SCRIPT_PATH", str(fake_script))
    monkeypatch.setenv("ENABLE_LLM", "false")
    return build_runtime()


def test_review_confirm_complete_writes_final_lineage_and_memory(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    sample = tmp_path / "apple_quarterly_report_sample.txt"
    sample.write_text(Path("samples/apple_quarterly_report_sample.txt").read_text(encoding="utf-8"), encoding="utf-8")

    result = run_pipeline(str(sample), publish_time="2026-01-30T00:00:00Z", runtime=runtime)
    assert result.financial_facts == []

    task = runtime.review_service.create_review_task(result.document.doc_id)
    candidates = runtime.stage_repo.list_financial_fact_candidates(result.document.doc_id)
    net_sales = next(candidate for candidate in candidates if candidate.metric.lower() == "net sales")
    runtime.review_service.confirm(task["review_task_id"], net_sales.candidate_id)
    completed = runtime.review_service.complete(task["review_task_id"])

    assert completed["financial_facts"] == 1
    facts = runtime.final_repo.query_financial_facts(entity_id="apple_inc", metric_code="revenue", limit=10)
    assert len(facts) == 1
    lineage = runtime.final_repo.list_lineage(result.document.doc_id)
    assert lineage[0].candidate_id == net_sales.candidate_id
    assert lineage[0].review_action_id

    memory = runtime.stage_repo.list_memory_items(entity_id="apple_inc", memory_type="metric_alias")
    assert any(json.loads(item.content_json)["raw_label"] == "Net sales" for item in memory)


def test_second_ingest_uses_metric_alias_memory(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    first = tmp_path / "apple_quarterly_report_sample.txt"
    first.write_text(Path("samples/apple_quarterly_report_sample.txt").read_text(encoding="utf-8"), encoding="utf-8")

    first_result = run_pipeline(str(first), publish_time="2026-01-30T00:00:00Z", runtime=runtime)
    task = runtime.review_service.create_review_task(first_result.document.doc_id)
    net_sales = next(
        candidate
        for candidate in runtime.stage_repo.list_financial_fact_candidates(first_result.document.doc_id)
        if candidate.metric.lower() == "net sales"
    )
    runtime.review_service.confirm(task["review_task_id"], net_sales.candidate_id)
    runtime.review_service.complete(task["review_task_id"])

    second = tmp_path / "apple_quarterly_report_sample_q2.txt"
    second.write_text("Apple Inc. Quarterly Report Q2 2026\nNet sales were $90000 million for the quarter ended March 31, 2026.", encoding="utf-8")
    second_result = run_pipeline(str(second), publish_time="2026-04-30T00:00:00Z", runtime=runtime)
    second_net_sales = next(
        candidate
        for candidate in runtime.stage_repo.list_financial_fact_candidates(second_result.document.doc_id)
        if candidate.metric.lower() == "net sales"
    )

    assert second_net_sales.metric_code == "revenue"
    assert second_net_sales.extraction_method == "rule_with_memory"
    assert second_net_sales.confidence > net_sales.confidence


def test_fastapi_document_review_memory_endpoints(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    initialize_storage(runtime)
    sample = tmp_path / "apple_quarterly_report_sample.txt"
    sample.write_text(Path("samples/apple_quarterly_report_sample.txt").read_text(encoding="utf-8"), encoding="utf-8")
    result = run_pipeline(str(sample), publish_time="2026-01-30T00:00:00Z", runtime=runtime)

    client = TestClient(create_app())
    doc_response = client.get(f"/api/documents/{result.document.doc_id}")
    assert doc_response.status_code == 200
    nodes_response = client.get(f"/api/documents/{result.document.doc_id}/nodes")
    assert nodes_response.status_code == 200
    assert nodes_response.json()
    references_response = client.get(f"/api/documents/{result.document.doc_id}/references")
    assert references_response.status_code == 200
    candidates_response = client.get(f"/api/documents/{result.document.doc_id}/candidates")
    assert candidates_response.status_code == 200
    candidate_id = candidates_response.json()[0]["candidate_id"]

    task_response = client.post("/api/review-tasks", json={"doc_id": result.document.doc_id})
    assert task_response.status_code == 200
    review_task_id = task_response.json()["review_task_id"]
    confirm_response = client.post(f"/api/review-tasks/{review_task_id}/confirm", json={"candidate_id": candidate_id})
    assert confirm_response.status_code == 200
    complete_response = client.post(f"/api/review-tasks/{review_task_id}/complete", json={"candidate_id": candidate_id})
    assert complete_response.status_code == 200
    memory_response = client.get("/api/memory", params={"entity_id": "apple_inc"})
    assert memory_response.status_code == 200
