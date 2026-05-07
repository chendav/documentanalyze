from __future__ import annotations

from collections import Counter
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from src.benchmarking import build_benchmark_delta, get_benchmark_run_details, list_benchmark_history
from src.metrics import metric_codes_for_tier
from src.pipeline import build_runtime, initialize_storage, run_pipeline
from src.utils import load_json, make_id, slugify_name


def get_runtime():
    return build_runtime()


def initialize_system() -> dict[str, str]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return get_system_info()


def get_system_info() -> dict[str, str]:
    runtime = get_runtime()
    return {
        "raw_storage_dir": str(runtime.settings.raw_storage_dir),
        "sqlite_path": str(runtime.settings.sqlite_path),
        "duckdb_path": str(runtime.settings.duckdb_path),
    }


def save_uploaded_file(name: str, content: bytes) -> str:
    upload_dir = Path(".codex-tmp") / "uploads" / uuid4().hex[:12]
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = slugify_name(Path(name).name)
    target = upload_dir / safe_name
    target.write_bytes(content)
    return str(target)


def run_ingest(path: str, publish_time: str | None = None, source_type: str | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    result = run_pipeline(path, publish_time=publish_time or None, source_type=source_type or None, runtime=runtime)
    raw_payload = {
        "document": _to_jsonable(result.document),
        "blocks": _to_jsonable(result.blocks),
        "fact_candidates": _to_jsonable(result.fact_candidates),
        "event_candidates": _to_jsonable(result.event_candidates),
        "validated_fact_candidates": _to_jsonable(result.validated_fact_candidates),
        "validated_event_candidates": _to_jsonable(result.validated_event_candidates),
        "financial_facts": _to_jsonable(result.financial_facts),
        "events": _to_jsonable(result.events),
        "lineage": _to_jsonable(result.lineage),
        "entity_registry_suggestions": _to_jsonable(result.entity_registry_suggestions),
        "metric_registry_suggestions": _to_jsonable(result.metric_registry_suggestions),
    }
    return {
        "doc_id": result.document.doc_id,
        "blocks": len(result.blocks),
        "fact_candidates": len(result.fact_candidates),
        "event_candidates": len(result.event_candidates),
        "final_financial_facts": len(result.financial_facts),
        "final_events": len(result.events),
        "lineage_count": len(result.lineage),
        "document": _to_jsonable(result.document),
        "raw": raw_payload,
    }


def list_documents() -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(record) for record in runtime.stage_repo.list_documents()]


def list_recent_documents(limit: int = 10) -> list[dict[str, Any]]:
    rows = list_documents()
    return rows[: max(limit, 0)]


def _paginate(rows: list[dict[str, Any]], page_size: int, page_number: int) -> dict[str, Any]:
    safe_size = max(page_size, 1)
    safe_page = max(page_number, 1)
    start = (safe_page - 1) * safe_size
    end = start + safe_size
    return {
        "page_size": safe_size,
        "page_number": safe_page,
        "total": len(rows),
        "rows": rows[start:end],
    }


def _to_jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {key: _to_jsonable(item) for key, item in asdict(value).items()}
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    return value


def get_document_layers(doc_id: str, page_size: int = 50, page_number: int = 1) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    document = runtime.stage_repo.get_document(doc_id)
    if document is None:
        raise ValueError(f"Document not found: {doc_id}")
    blocks = [_to_jsonable(row) for row in runtime.stage_repo.list_blocks(doc_id)]
    chunks = [_to_jsonable(row) for row in runtime.stage_repo.list_chunks(doc_id)]
    fact_candidates = [_to_jsonable(row) for row in runtime.stage_repo.list_financial_fact_candidates(doc_id)]
    event_candidates = [_to_jsonable(row) for row in runtime.stage_repo.list_event_candidates(doc_id)]
    document_nodes = [_to_jsonable(row) for row in runtime.stage_repo.list_document_nodes(doc_id)]
    document_references = [_to_jsonable(row) for row in runtime.stage_repo.list_document_references(doc_id)]
    financial_facts = [_to_jsonable(row) for row in runtime.final_repo.list_financial_facts(doc_id)]
    events = [_to_jsonable(row) for row in runtime.final_repo.list_events(doc_id)]
    lineage = [_to_jsonable(row) for row in runtime.final_repo.list_lineage(doc_id)]
    return {
        "document": _to_jsonable(document),
        "blocks": _paginate(blocks, page_size, page_number),
        "chunks": _paginate(chunks, page_size, page_number),
        "financial_fact_candidates": _paginate(fact_candidates, page_size, page_number),
        "event_candidates": _paginate(event_candidates, page_size, page_number),
        "document_nodes": _paginate(document_nodes, page_size, page_number),
        "document_references": _paginate(document_references, page_size, page_number),
        "financial_facts": _paginate(financial_facts, page_size, page_number),
        "events": _paginate(events, page_size, page_number),
        "finalization_lineage": _paginate(lineage, page_size, page_number),
    }


def get_review_workspace(doc_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    document = runtime.stage_repo.get_document(doc_id)
    if document is None:
        raise ValueError(f"Document not found: {doc_id}")
    tasks = [task.model_dump() for task in runtime.stage_repo.list_review_tasks(doc_id=doc_id)]
    return {
        "document": _to_jsonable(document),
        "blocks": [_to_jsonable(block) for block in runtime.stage_repo.list_blocks(doc_id)],
        "nodes": [_to_jsonable(node) for node in runtime.stage_repo.list_document_nodes(doc_id)],
        "references": [_to_jsonable(reference) for reference in runtime.stage_repo.list_document_references(doc_id)],
        "candidates": _enrich_candidates_with_nodes(
            runtime.stage_repo.list_candidates(doc_id=doc_id),
            runtime.stage_repo.list_document_nodes(doc_id),
        ),
        "review_tasks": tasks,
    }


def _enrich_candidates_with_nodes(candidates: list[dict[str, Any]], nodes: list[Any]) -> list[dict[str, Any]]:
    node_map = {node.node_id: _to_jsonable(node) for node in nodes}
    for candidate in candidates:
        node = node_map.get(candidate.get("node_id"))
        if not node:
            continue
        try:
            section_path = load_json(node.get("section_path_json")) or []
        except Exception:
            section_path = []
        candidate["source_section_path"] = " > ".join(str(part) for part in section_path if part)
        candidate["node_selection_reason"] = node.get("selection_reason")
        if candidate.get("retrieval_path_json"):
            try:
                candidate["retrieval_path"] = load_json(candidate.get("retrieval_path_json"))
            except Exception:
                candidate["retrieval_path"] = None
    return candidates


def create_review_task(doc_id: str, reviewer: str | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.create_review_task(doc_id, reviewer=reviewer or None)


def review_confirm(review_task_id: str, candidate_id: str, reviewer: str | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.confirm(review_task_id, candidate_id, reviewer=reviewer or None).model_dump()


def review_edit(
    review_task_id: str,
    candidate_id: str,
    after_json: dict[str, Any],
    reviewer: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.edit(
        review_task_id,
        candidate_id,
        after_json,
        reviewer=reviewer or None,
        reason=reason or None,
    ).model_dump()


def review_delete(
    review_task_id: str,
    candidate_id: str,
    reviewer: str | None = None,
    reason: str | None = None,
    reject: bool = False,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.delete(
        review_task_id,
        candidate_id,
        reviewer=reviewer or None,
        reason=reason or None,
        reject=reject,
    ).model_dump()


def review_add(
    review_task_id: str,
    payload: dict[str, Any],
    reviewer: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.add(
        review_task_id,
        payload,
        reviewer=reviewer or None,
        reason=reason or None,
    ).model_dump()


def complete_review_task(review_task_id: str, reviewer: str | None = None, notes: str | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.review_service.complete(
        review_task_id,
        reviewer=reviewer or None,
        notes=notes or None,
    )


def list_memory(
    *,
    entity_id: str | None = None,
    filing_type: str | None = None,
    memory_type: str | None = None,
) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [
        item.model_dump()
        for item in runtime.stage_repo.list_memory_items(
            entity_id=entity_id or None,
            filing_type=filing_type or None,
            memory_type=memory_type or None,
        )
    ]


def get_document_workbench(doc_id: str, page_size: int = 50, page_number: int = 1) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    document = runtime.stage_repo.get_document(doc_id)
    if document is None:
        raise ValueError(f"Document not found: {doc_id}")
    all_blocks = [_to_jsonable(row) for row in runtime.stage_repo.list_blocks(doc_id)]
    block_type_counter = Counter(str(row.get("block_type") or "unknown") for row in all_blocks)
    payload = get_document_layers(doc_id, page_size=page_size, page_number=page_number)
    document_json = _to_jsonable(document)

    return {
        "doc_id": doc_id,
        "document_summary": {
            "doc_id": document_json.get("doc_id"),
            "title": document_json.get("title"),
            "source_type": document_json.get("source_type"),
            "publish_time": document_json.get("publish_time"),
            "ingestion_time": document_json.get("ingestion_time"),
        },
        "document": document_json,
        "blocks_summary": {
            "total_blocks": len(all_blocks),
            "heading_blocks": int(block_type_counter.get("heading", 0)),
            "paragraph_blocks": int(block_type_counter.get("paragraph", 0)),
            "table_blocks": int(block_type_counter.get("table", 0)),
            "block_type_breakdown": [
                {"block_type": label, "count": count}
                for label, count in block_type_counter.most_common()
            ],
        },
        "blocks": payload["blocks"],
        "chunks_summary": {
            "chunks_total": int(payload["chunks"]["total"]),
        },
        "chunks": payload["chunks"],
        "candidates_summary": {
            "financial_fact_candidates": int(payload["financial_fact_candidates"]["total"]),
            "event_candidates": int(payload["event_candidates"]["total"]),
        },
        "financial_fact_candidates": payload["financial_fact_candidates"],
        "event_candidates": payload["event_candidates"],
        "final_summary": {
            "financial_facts": int(payload["financial_facts"]["total"]),
            "events": int(payload["events"]["total"]),
            "lineage": int(payload["finalization_lineage"]["total"]),
        },
        "financial_facts": payload["financial_facts"],
        "events": payload["events"],
        "finalization_lineage": payload["finalization_lineage"],
        "raw": payload,
    }


def get_document_embeddings(doc_id: str) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(row) for row in runtime.stage_repo.list_embeddings(doc_id)]


def query_facts(
    *,
    entity_id: str | None = None,
    metric_code: str | None = None,
    metric_tier: str | None = None,
    doc_id: str | None = None,
    event_time_from: str | None = None,
    event_time_to: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    metric_registry_rows = runtime.stage_repo.list_metric_registry()
    metric_codes = None
    display_only_only = False
    if metric_tier == "display_only":
        display_only_only = True
    elif metric_tier:
        metric_codes = metric_codes_for_tier(metric_tier, metric_registry_rows)
    records = runtime.final_repo.query_financial_facts(
        doc_id=doc_id or None,
        entity_id=entity_id or None,
        metric_code=metric_code or None,
        metric_codes=metric_codes,
        display_only_only=display_only_only,
        event_time_from=event_time_from or None,
        event_time_to=event_time_to or None,
        limit=limit,
    )
    return [_to_jsonable(record) for record in records]


def _table_semantics_for_block(block: dict[str, object]) -> str | None:
    if block.get("block_type") != "table":
        return None
    payload = load_json(str(block.get("raw_content") or ""))
    normalized = payload.get("normalized_table") or {}
    return normalized.get("table_semantics") or payload.get("table_semantics") or "standard"


def build_unresolved_breakdown(runtime, facts: list[Any]) -> dict[str, Any]:
    unresolved_facts = [
        fact for fact in facts if (getattr(fact, "event_time_source", None) or "unresolved") == "unresolved"
    ]
    blocks = runtime.stage_repo.get_blocks_by_ids([fact.source_block_id for fact in unresolved_facts])
    block_map = {block["block_id"]: block for block in blocks}
    block_type_counter = Counter()
    table_semantics_counter = Counter()
    block_counter = Counter()
    for fact in unresolved_facts:
        block = block_map.get(fact.source_block_id, {})
        block_type = block.get("block_type") or "unknown"
        block_type_counter[str(block_type)] += 1
        if block_type == "table":
            table_semantics_counter[_table_semantics_for_block(block) or "standard"] += 1
        block_counter[(fact.source_doc_id, fact.source_block_id)] += 1
    return {
        "unresolved_block_type_breakdown": [
            {"block_type": label, "record_count": count}
            for label, count in block_type_counter.most_common()
        ],
        "unresolved_table_semantics_breakdown": [
            {"table_semantics": label, "record_count": count}
            for label, count in table_semantics_counter.most_common()
        ],
        "top_unresolved_blocks": [
            {"source_doc_id": current_doc_id, "source_block_id": block_id, "record_count": count}
            for (current_doc_id, block_id), count in block_counter.most_common(10)
        ],
    }


def get_time_quality(
    *,
    doc_id: str | None = None,
    entity_id: str | None = None,
    metric_code: str | None = None,
    event_time_from: str | None = None,
    event_time_to: str | None = None,
    include_unresolved_breakdown: bool = True,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    result = {
        "event_time_source_breakdown": runtime.final_repo.event_time_source_stats(
            doc_id=doc_id,
            entity_id=entity_id,
            metric_code=metric_code,
            event_time_from=event_time_from,
            event_time_to=event_time_to,
        ),
        "event_time_precision_breakdown": runtime.final_repo.event_time_precision_distribution(
            doc_id=doc_id,
            entity_id=entity_id,
            metric_code=metric_code,
            event_time_from=event_time_from,
            event_time_to=event_time_to,
        ),
    }
    if not include_unresolved_breakdown:
        return result
    facts = runtime.final_repo.query_financial_facts(
        doc_id=doc_id,
        entity_id=entity_id,
        metric_code=metric_code,
        event_time_from=event_time_from,
        event_time_to=event_time_to,
        limit=None,
    )
    result.update(build_unresolved_breakdown(runtime, facts))
    return result


def get_unresolved_entities(limit: int = 20, doc_id: str | None = None) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.list_unresolved_entities(limit=limit, doc_id=doc_id or None)


def get_unresolved_metrics(
    group_by: str = "metric",
    *,
    doc_id: str | None = None,
    entity_id: str | None = None,
    limit: int = 20,
    recent: bool = False,
) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.list_unresolved_metrics(
        group_by=group_by,
        doc_id=doc_id or None,
        entity_id=entity_id or None,
        limit=limit,
        recent=recent,
    )


def list_entity_registry() -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.list_entity_registry()


def list_metric_registry() -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.list_metric_registry()


def list_entity_suggestions(source_doc_id: str | None = None, status: str | None = None, action: str | None = None) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(row) for row in runtime.stage_repo.list_entity_registry_suggestions(source_doc_id=source_doc_id, status=status, action=action)]


def list_metric_suggestions(source_doc_id: str | None = None, status: str | None = None, action: str | None = None) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(row) for row in runtime.stage_repo.list_metric_registry_suggestions(source_doc_id=source_doc_id, status=status, action=action)]


def list_prompt_registry(prompt_type: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(row) for row in runtime.stage_repo.list_prompt_registry(prompt_type=prompt_type, status=status)]


def get_active_prompt_registry() -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    rows = []
    for prompt_type in ["entity_normalization", "metric_normalization"]:
        row = runtime.stage_repo.get_active_prompt_registry_record(prompt_type)
        if row is not None:
            rows.append(_to_jsonable(row))
    return rows


def list_prompt_suggestions(prompt_type: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return [_to_jsonable(row) for row in runtime.stage_repo.list_prompt_registry_suggestions(prompt_type=prompt_type, status=status)]


def activate_prompt_version(prompt_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    record = runtime.stage_repo.activate_prompt_registry_record(prompt_id)
    return {
        "ok": True,
        "prompt_id": record.prompt_id,
        "prompt_type": record.prompt_type,
        "version": record.version,
        "status": record.status,
        "updated_at": record.updated_at,
    }


def apply_entity_suggestion(suggestion_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    suggestion = runtime.stage_repo.get_entity_registry_suggestion(suggestion_id)
    if suggestion is None:
        raise ValueError(f"Unknown suggestion_id: {suggestion_id}")
    if suggestion.action not in {"map_existing", "create_new"}:
        raise ValueError(f"Suggestion {suggestion_id} action cannot be applied.")
    if suggestion.status not in {"validated", "ready", "needs_review", "conflict", "applied", "applied_auto"}:
        raise ValueError(f"Suggestion {suggestion_id} is not validated.")
    if not suggestion.suggested_entity_id or not suggestion.suggested_canonical_name:
        raise ValueError(f"Suggestion {suggestion_id} is missing target entity details.")
    canonical_name = suggestion.suggested_canonical_name
    entity_id = suggestion.suggested_entity_id
    runtime.stage_repo.add_entity_alias(entity_id=entity_id, canonical_name=canonical_name, alias=canonical_name)
    if suggestion.alias != canonical_name:
        runtime.stage_repo.add_entity_alias(entity_id=entity_id, canonical_name=canonical_name, alias=suggestion.alias)
    if suggestion.status != "applied":
        runtime.stage_repo.mark_entity_registry_suggestion_applied(
            suggestion.suggestion_id,
            status="applied",
            apply_mode="manual",
            apply_run_id=make_id("rma"),
            apply_reason="Manual apply via UI/service.",
        )
    return {
        "suggestion_id": suggestion.suggestion_id,
        "applied": True,
        "action": suggestion.action,
        "entity_id": entity_id,
        "canonical_name": canonical_name,
        "aliases_added": [canonical_name] + ([suggestion.alias] if suggestion.alias != canonical_name else []),
        "apply_mode": "manual",
    }


def apply_metric_suggestion(suggestion_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    suggestion = runtime.stage_repo.get_metric_registry_suggestion(suggestion_id)
    if suggestion is None:
        raise ValueError(f"Unknown suggestion_id: {suggestion_id}")
    if suggestion.action != "map_existing":
        raise ValueError(f"Metric suggestion {suggestion_id} action cannot be manually applied.")
    if suggestion.status not in {"validated", "ready", "needs_review", "conflict", "applied", "applied_auto"}:
        raise ValueError(f"Metric suggestion {suggestion_id} is not validated.")
    if not (
        suggestion.suggested_metric_code
        and suggestion.suggested_canonical_name
        and suggestion.suggested_tier
        and suggestion.suggested_category
    ):
        raise ValueError(f"Metric suggestion {suggestion_id} is missing target metric details.")
    runtime.stage_repo.add_metric_alias(
        metric_code=suggestion.suggested_metric_code,
        canonical_name=suggestion.suggested_canonical_name,
        alias=suggestion.suggested_canonical_name,
        tier=suggestion.suggested_tier,
        category=suggestion.suggested_category,
    )
    if suggestion.alias != suggestion.suggested_canonical_name:
        runtime.stage_repo.add_metric_alias(
            metric_code=suggestion.suggested_metric_code,
            canonical_name=suggestion.suggested_canonical_name,
            alias=suggestion.alias,
            tier=suggestion.suggested_tier,
            category=suggestion.suggested_category,
        )
    if suggestion.status != "applied":
        runtime.stage_repo.mark_metric_registry_suggestion_applied(
            suggestion.suggestion_id,
            status="applied",
            apply_mode="manual",
            apply_run_id=make_id("rma"),
            apply_reason="Manual apply via UI/service.",
        )
    return {
        "suggestion_id": suggestion.suggestion_id,
        "applied": True,
        "action": suggestion.action,
        "metric_code": suggestion.suggested_metric_code,
        "canonical_name": suggestion.suggested_canonical_name,
        "aliases_added": [suggestion.suggested_canonical_name]
        + ([suggestion.alias] if suggestion.alias != suggestion.suggested_canonical_name else []),
        "apply_mode": "manual",
    }


def add_entity_alias(entity_id: str, canonical_name: str, alias: str, status: str = "active") -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    runtime.stage_repo.add_entity_alias(entity_id=entity_id, canonical_name=canonical_name, alias=alias, status=status)
    return {"ok": True}


def add_metric_alias(
    metric_code: str,
    canonical_name: str,
    alias: str,
    *,
    tier: str = "extended",
    category: str = "other",
    status: str = "active",
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    runtime.stage_repo.add_metric_alias(
        metric_code=metric_code,
        canonical_name=canonical_name,
        alias=alias,
        tier=tier,
        category=category,
        status=status,
    )
    return {"ok": True}


def run_registry_auto_apply(
    *,
    suggestion_type: str,
    min_confidence: float | None = None,
    min_frequency: int | None = None,
    dry_run: bool = False,
    limit: int | None = None,
    source_doc_id: str | None = None,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    summary = runtime.registry_auto_apply_service.run(
        suggestion_type=suggestion_type,
        min_confidence=min_confidence if min_confidence is not None else runtime.settings.registry_auto_apply_confidence,
        min_frequency=min_frequency if min_frequency is not None else runtime.settings.registry_auto_apply_min_frequency,
        dry_run=dry_run,
        limit=limit,
        source_doc_id=source_doc_id or None,
    )
    return {
        "run_id": summary.run_id,
        "scanned": summary.scanned,
        "eligible": summary.eligible,
        "applied": summary.applied,
        "skipped_conflict": summary.skipped_conflict,
        "skipped_low_confidence": summary.skipped_low_confidence,
        "skipped_low_frequency": summary.skipped_low_frequency,
        "skipped_action": summary.skipped_action,
        "skipped_status": summary.skipped_status,
        "skipped_missing_target": summary.skipped_missing_target,
        "dry_run": dry_run,
        "evaluations": [_to_jsonable(item) for item in summary.evaluations],
    }


def list_structure_pattern_review_queue(
    *,
    pattern_type: str = "all",
    min_confidence: float | None = None,
    min_frequency: int | None = None,
    limit: int = 20,
    source_doc_id: str | None = None,
) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.list_review_queue(
        pattern_type=pattern_type,
        min_confidence=min_confidence if min_confidence is not None else runtime.settings.structure_pattern_auto_apply_confidence,
        min_frequency=min_frequency if min_frequency is not None else runtime.settings.structure_pattern_auto_apply_min_frequency,
        limit=limit,
        source_doc_id=source_doc_id or None,
    )


def list_structure_pattern_conflicts(
    *,
    pattern_type: str = "all",
    min_confidence: float | None = None,
    limit: int = 20,
    source_doc_id: str | None = None,
) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.list_conflicts(
        pattern_type=pattern_type,
        min_confidence=min_confidence if min_confidence is not None else runtime.settings.structure_pattern_auto_apply_confidence,
        limit=limit,
        source_doc_id=source_doc_id or None,
    )


def apply_structure_pattern_suggestion(suggestion_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    record = runtime.structure_pattern_service.apply_structure_pattern_suggestion(
        suggestion_id,
        mode="manual",
        run_id=make_id("spa"),
        apply_reason="Manual apply via UI/service.",
    )
    return {
        "suggestion_id": suggestion_id,
        "applied": True,
        "pattern_id": record.pattern_id,
        "pattern_type": record.pattern_type,
        "signature": record.signature,
        "canonical_name": record.canonical_name,
        "apply_mode": "manual",
    }


def run_structure_pattern_auto_apply(
    *,
    pattern_type: str = "all",
    min_confidence: float | None = None,
    min_frequency: int | None = None,
    dry_run: bool = False,
    limit: int | None = None,
    source_doc_id: str | None = None,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.auto_apply(
        pattern_type=pattern_type,
        min_confidence=min_confidence if min_confidence is not None else runtime.settings.structure_pattern_auto_apply_confidence,
        min_frequency=min_frequency if min_frequency is not None else runtime.settings.structure_pattern_auto_apply_min_frequency,
        dry_run=dry_run,
        limit=limit,
        source_doc_id=source_doc_id or None,
    )


def get_pattern_health(days: int = 30) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.get_pattern_registry_health(recent_days=days)


def get_pattern_stats(
    *,
    doc_id: str | None = None,
    pattern_type: str | None = None,
    run_id: str | None = None,
    all_runs: bool = False,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.get_pattern_stats(
        doc_id=doc_id or None,
        pattern_type=pattern_type or None,
        run_id=run_id or None,
        all_runs=all_runs,
    )


def get_pattern_quality(
    *,
    doc_id: str | None = None,
    run_id: str | None = None,
    all_runs: bool = False,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.structure_pattern_service.get_pattern_quality(
        doc_id=doc_id or None,
        run_id=run_id or None,
        all_runs=all_runs,
    )


def get_structure_pattern_overview(
    *,
    pattern_type: str = "all",
    min_confidence: float | None = None,
    min_frequency: int | None = None,
    review_limit: int = 20,
    conflict_limit: int = 20,
    source_doc_id: str | None = None,
    health_days: int = 30,
    stats_all_runs: bool = False,
    quality_all_runs: bool = False,
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    effective_confidence = (
        min_confidence
        if min_confidence is not None
        else runtime.settings.structure_pattern_auto_apply_confidence
    )
    effective_frequency = (
        min_frequency
        if min_frequency is not None
        else runtime.settings.structure_pattern_auto_apply_min_frequency
    )
    review_queue = runtime.structure_pattern_service.list_review_queue(
        pattern_type=pattern_type,
        min_confidence=effective_confidence,
        min_frequency=effective_frequency,
        limit=review_limit,
        source_doc_id=source_doc_id or None,
    )
    conflicts = runtime.structure_pattern_service.list_conflicts(
        pattern_type=pattern_type,
        min_confidence=effective_confidence,
        limit=conflict_limit,
        source_doc_id=source_doc_id or None,
    )
    stats_pattern_type = None if pattern_type == "all" else pattern_type
    health = runtime.structure_pattern_service.get_pattern_registry_health(recent_days=health_days)
    stats = runtime.structure_pattern_service.get_pattern_stats(
        doc_id=source_doc_id or None,
        pattern_type=stats_pattern_type,
        all_runs=stats_all_runs,
    )
    quality = runtime.structure_pattern_service.get_pattern_quality(
        doc_id=source_doc_id or None,
        all_runs=quality_all_runs,
    )
    return {
        "review_queue": review_queue,
        "conflicts": conflicts,
        "health": health,
        "stats": stats,
        "quality": quality,
        "summary": {
            "review_queue_count": len(review_queue),
            "conflicts_count": len(conflicts),
            "accepted_patterns_total": int(health.get("accepted_patterns_total") or 0),
            "total_usage_runs": int(health.get("total_usage_runs") or 0),
        },
    }


COMPILE_QUALITY_AXES = [
    "entity_coverage",
    "metric_coverage",
    "event_time_coverage",
    "pattern_hit_rate",
    "pattern_usage_rate",
]


def get_compile_quality_snapshot(scope: str = "global", doc_id: str | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    if scope not in {"global", "doc"}:
        raise ValueError(f"Unsupported scope: {scope}")

    target_doc_id = doc_id if scope == "doc" else None
    facts = runtime.final_repo.query_financial_facts(doc_id=target_doc_id, limit=None)
    fact_count = len(facts)
    entity_coverage = sum(1 for fact in facts if getattr(fact, "entity_id", None)) / fact_count if fact_count else 0.0
    metric_coverage = sum(1 for fact in facts if getattr(fact, "metric_code", None)) / fact_count if fact_count else 0.0
    event_time_coverage = (
        sum(1 for fact in facts if (getattr(fact, "event_time_source", None) or "unresolved") != "unresolved") / fact_count
        if fact_count
        else 0.0
    )

    pattern_stats = get_pattern_stats(doc_id=target_doc_id, all_runs=False)
    if scope == "global":
        document_count = len(list_documents())
    else:
        document_count = 1 if (target_doc_id and runtime.stage_repo.get_document(target_doc_id)) else 0

    captured_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    snapshot = {
        "scope": scope,
        "doc_id": target_doc_id,
        "entity_coverage": float(entity_coverage),
        "metric_coverage": float(metric_coverage),
        "event_time_coverage": float(event_time_coverage),
        "pattern_hit_rate": float(pattern_stats.get("pattern_hit_rate", 0.0) or 0.0),
        "pattern_usage_rate": float(pattern_stats.get("accepted_pattern_usage_rate", 0.0) or 0.0),
        "final_fact_count": fact_count,
        "document_count": document_count,
        "accepted_pattern_hits": int(pattern_stats.get("accepted_pattern_hits", 0) or 0),
        "accepted_pattern_effect_hits": int(pattern_stats.get("accepted_pattern_effect_hits", 0) or 0),
        "run_scope": pattern_stats.get("run_scope", "latest"),
        "captured_at": captured_at,
    }
    return snapshot


def compute_compile_quality_delta(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    metrics = []
    for axis in COMPILE_QUALITY_AXES:
        before_value = float(before.get(axis, 0.0) or 0.0)
        after_value = float(after.get(axis, 0.0) or 0.0)
        metrics.append(
            {
                "metric": axis,
                "before": before_value,
                "after": after_value,
                "delta": after_value - before_value,
            }
        )
    summary = [
        {
            "metric": "final_fact_count",
            "before": int(before.get("final_fact_count", 0) or 0),
            "after": int(after.get("final_fact_count", 0) or 0),
            "delta": int(after.get("final_fact_count", 0) or 0) - int(before.get("final_fact_count", 0) or 0),
        },
        {
            "metric": "document_count",
            "before": int(before.get("document_count", 0) or 0),
            "after": int(after.get("document_count", 0) or 0),
            "delta": int(after.get("document_count", 0) or 0) - int(before.get("document_count", 0) or 0),
        },
        {
            "metric": "accepted_pattern_hits",
            "before": int(before.get("accepted_pattern_hits", 0) or 0),
            "after": int(after.get("accepted_pattern_hits", 0) or 0),
            "delta": int(after.get("accepted_pattern_hits", 0) or 0)
            - int(before.get("accepted_pattern_hits", 0) or 0),
        },
        {
            "metric": "accepted_pattern_effect_hits",
            "before": int(before.get("accepted_pattern_effect_hits", 0) or 0),
            "after": int(after.get("accepted_pattern_effect_hits", 0) or 0),
            "delta": int(after.get("accepted_pattern_effect_hits", 0) or 0)
            - int(before.get("accepted_pattern_effect_hits", 0) or 0),
        },
    ]
    return {"metrics": metrics, "summary": summary}


def build_compile_quality_radar_rows(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ordered_axes = COMPILE_QUALITY_AXES + [COMPILE_QUALITY_AXES[0]]
    for series, snapshot in (("Before", before), ("After", after)):
        for order, axis in enumerate(ordered_axes):
            rows.append(
                {
                    "series": series,
                    "axis": axis,
                    "order": order,
                    "value": float(snapshot.get(axis, 0.0) or 0.0),
                }
            )
    return rows


def save_compile_quality_comparison(
    *,
    doc_id: str,
    before: dict[str, Any],
    after: dict[str, Any],
    delta: dict[str, Any],
) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.save_ui_ingest_quality_snapshot(
        doc_id=doc_id,
        before=before,
        after=after,
        delta=delta,
    )


def get_last_compile_quality_comparison() -> dict[str, Any] | None:
    runtime = get_runtime()
    initialize_storage(runtime)
    return runtime.stage_repo.get_latest_ui_ingest_quality_snapshot()


def get_benchmark_history(limit: int = 5) -> list[dict[str, Any]]:
    runtime = get_runtime()
    initialize_storage(runtime)
    return list_benchmark_history(runtime.stage_repo, limit=limit)


def get_latest_benchmark_summary() -> dict[str, Any] | None:
    runtime = get_runtime()
    initialize_storage(runtime)
    history = list_benchmark_history(runtime.stage_repo, limit=1)
    if not history:
        return None
    latest = get_benchmark_run_details(runtime.stage_repo, history[0]["run_id"])
    if latest is None:
        return None
    baseline = None
    delta = None
    baseline_run_id = latest.get("baseline_run_id")
    if baseline_run_id:
        baseline = get_benchmark_run_details(runtime.stage_repo, str(baseline_run_id))
        if baseline is not None:
            delta = build_benchmark_delta(
                latest["summary"],
                baseline["summary"],
                baseline_run_id=baseline["run_id"],
            )
    return {
        "latest": latest,
        "baseline": baseline,
        "delta": delta,
    }


def get_pipeline_flow(doc_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    initialize_storage(runtime)
    document = runtime.stage_repo.get_document(doc_id)
    if document is None:
        raise ValueError(f"Document not found: {doc_id}")

    blocks = runtime.stage_repo.list_blocks(doc_id)
    chunks = runtime.stage_repo.list_chunks(doc_id)
    embeddings = runtime.stage_repo.list_embeddings(doc_id)
    fact_candidates = runtime.stage_repo.list_financial_fact_candidates(doc_id)
    event_candidates = runtime.stage_repo.list_event_candidates(doc_id)
    financial_facts = runtime.final_repo.list_financial_facts(doc_id)
    events = runtime.final_repo.list_events(doc_id)
    lineage = runtime.final_repo.list_lineage(doc_id)

    table_blocks = [block for block in blocks if block.block_type == "table"]
    paragraph_blocks = [block for block in blocks if block.block_type == "paragraph"]
    table_block_ids = {block.block_id for block in table_blocks}
    paragraph_block_ids = {block.block_id for block in paragraph_blocks}
    table_fact_candidates = [row for row in fact_candidates if row.source_block_id in table_block_ids]
    text_fact_candidates = [row for row in fact_candidates if row.source_block_id in paragraph_block_ids]
    text_event_candidates = [row for row in event_candidates if row.source_block_id in paragraph_block_ids]
    table_chunks = [row for row in chunks if row.block_id in table_block_ids]
    paragraph_chunks = [row for row in chunks if row.block_id in paragraph_block_ids]
    resolved_fact_count = sum(
        1 for row in financial_facts if (getattr(row, "event_time_source", None) or "unresolved") != "unresolved"
    )
    unresolved_final_metric_count = sum(1 for row in financial_facts if not getattr(row, "metric_code", None))
    unresolved_final_event_time_count = sum(
        1 for row in financial_facts if (getattr(row, "event_time_source", None) or "unresolved") == "unresolved"
    )
    unresolved_candidate_metric_count = sum(1 for row in fact_candidates if not getattr(row, "metric_code", None))
    unresolved_candidate_event_time_count = sum(
        1 for row in fact_candidates if (getattr(row, "event_time_source", None) or "unresolved") == "unresolved"
    )
    unresolved_table_metric_count = sum(1 for row in table_fact_candidates if not getattr(row, "metric_code", None))
    unresolved_text_metric_count = sum(1 for row in text_fact_candidates if not getattr(row, "metric_code", None))
    table_semantics_counter = Counter()
    for block in table_blocks:
        payload = load_json(block.raw_content) or {}
        normalized = payload.get("normalized_table") or {}
        semantics = normalized.get("table_semantics") or payload.get("table_semantics") or "standard"
        table_semantics_counter[str(semantics)] += 1
    block_type_counter = Counter(block.block_type for block in blocks)

    pattern_review_queue = runtime.structure_pattern_service.list_review_queue(
        pattern_type="all",
        min_confidence=runtime.settings.structure_pattern_auto_apply_confidence,
        min_frequency=runtime.settings.structure_pattern_auto_apply_min_frequency,
        limit=20,
        source_doc_id=doc_id,
    )
    pattern_conflicts = runtime.structure_pattern_service.list_conflicts(
        pattern_type="all",
        min_confidence=runtime.settings.structure_pattern_auto_apply_confidence,
        limit=20,
        source_doc_id=doc_id,
    )
    pattern_quality = runtime.structure_pattern_service.get_pattern_quality(doc_id=doc_id)
    pattern_stats = runtime.structure_pattern_service.get_pattern_stats(doc_id=doc_id)
    entity_suggestions = list_entity_suggestions(source_doc_id=doc_id)
    metric_suggestions = list_metric_suggestions(source_doc_id=doc_id)
    unresolved_entities = get_unresolved_entities(doc_id=doc_id)
    unresolved_metrics = get_unresolved_metrics(doc_id=doc_id, limit=20)
    registry_review_queue = runtime.registry_auto_apply_service.build_review_queue(
        suggestion_type="all",
        min_confidence=runtime.settings.registry_auto_apply_confidence,
        min_frequency=runtime.settings.registry_auto_apply_min_frequency,
        limit=20,
        source_doc_id=doc_id,
    )
    registry_conflicts = runtime.registry_auto_apply_service.list_conflicts(
        suggestion_type="all",
        min_confidence=runtime.settings.registry_auto_apply_confidence,
        limit=20,
        source_doc_id=doc_id,
    )
    latest_benchmark = get_latest_benchmark_summary()
    benchmark_history = get_benchmark_history(limit=5)
    active_prompts = get_active_prompt_registry()
    compile_snapshot = get_compile_quality_snapshot(scope="doc", doc_id=doc_id)
    time_quality = get_time_quality(doc_id=doc_id, include_unresolved_breakdown=True)

    def json_rows(records: list[Any], limit: int = 10) -> list[dict[str, Any]]:
        return [_to_jsonable(item) for item in records[:limit]]

    def block_preview(items: list[Any], limit: int = 5) -> list[dict[str, Any]]:
        preview = []
        for block in items[:limit]:
            raw_content = str(block.raw_content or "")
            preview.append(
                {
                    "block_id": block.block_id,
                    "block_type": block.block_type,
                    "block_index": block.block_index,
                    "page_no": block.page_no,
                    "preview": raw_content[:240],
                }
            )
        return preview

    def status_from_counts(primary: int, *, unresolved: int = 0, missing_when_zero: bool = False) -> str:
        if primary <= 0:
            return "missing" if missing_when_zero else "empty"
        if unresolved > 0:
            return "partial"
        return "done"

    def humanize_count_label(label: str) -> str:
        return label.replace("_", " ").strip().title()

    candidate_to_fact_gap = max(len(fact_candidates) - len(financial_facts), 0)
    candidate_to_event_gap = max(len(event_candidates) - len(events), 0)
    embedding_coverage = round(len(embeddings) / len(chunks), 4) if chunks else 0.0
    entity_coverage = round(
        sum(1 for row in [*financial_facts, *events] if getattr(row, "entity_id", None))
        / max(len(financial_facts) + len(events), 1),
        4,
    )
    metric_coverage = round(
        sum(1 for row in financial_facts if getattr(row, "metric_code", None)) / max(len(financial_facts), 1),
        4,
    )
    event_time_coverage = round(resolved_fact_count / max(len(financial_facts), 1), 4)

    steps = [
        {
            "step_key": "ingest_file",
            "title": "1. Ingest File",
            "status": "done",
            "summary": f"Ingested {document.title} into raw + staging storage.",
            "counts": {
                "document_records": 1,
                "raw_file_present": 1,
            },
            "highlights": [
                f"source_type={document.source_type}",
                f"parser_version={document.parser_version}",
                f"publish_time={document.publish_time or 'none'}",
            ],
            "tables": [
                {"title": "Document", "rows": [_to_jsonable(document)]},
            ],
            "raw": {
                "document": _to_jsonable(document),
            },
        },
        {
            "step_key": "parse_document",
            "title": "2. Parse Document",
            "status": status_from_counts(len(blocks), missing_when_zero=True),
            "summary": f"Parsed document into {len(blocks)} blocks across {len(block_type_counter)} block types.",
            "counts": {
                "blocks_total": len(blocks),
                "table_blocks": len(table_blocks),
                "paragraph_blocks": len(paragraph_blocks),
                "heading_blocks": block_type_counter.get("heading", 0),
            },
            "highlights": [
                f"{block_type}={count}" for block_type, count in block_type_counter.most_common()
            ][:4],
            "tables": [
                {
                    "title": "Block Type Breakdown",
                    "rows": [{"block_type": block_type, "count": count} for block_type, count in block_type_counter.items()],
                },
                {
                    "title": "Block Preview",
                    "rows": block_preview(blocks),
                },
            ],
            "raw": {
                "blocks": json_rows(blocks, limit=20),
            },
        },
        {
            "step_key": "process_table_blocks",
            "title": "3. Process Table Blocks",
            "status": status_from_counts(
                len(table_blocks),
                unresolved=unresolved_table_metric_count,
            ),
            "summary": f"Processed {len(table_blocks)} table blocks into {len(table_fact_candidates)} fact candidates.",
            "counts": {
                "table_blocks": len(table_blocks),
                "table_fact_candidates": len(table_fact_candidates),
                "pattern_hits": int(pattern_stats.get("accepted_pattern_hits", 0) or 0),
                "pattern_effect_hits": int(pattern_stats.get("accepted_pattern_effect_hits", 0) or 0),
            },
            "highlights": [
                f"table_semantics={name}:{count}" for name, count in table_semantics_counter.most_common(3)
            ] + [
                f"pattern_hit_rate={float(pattern_stats.get('pattern_hit_rate', 0.0) or 0.0):.2f}",
            ],
            "tables": [
                {
                    "title": "Table Semantics",
                    "rows": [{"table_semantics": name, "count": count} for name, count in table_semantics_counter.items()],
                },
                {
                    "title": "Table Candidate Preview",
                    "rows": json_rows(table_fact_candidates),
                },
            ],
            "raw": {
                "table_blocks": json_rows(table_blocks, limit=20),
                "table_fact_candidates": json_rows(table_fact_candidates, limit=20),
            },
        },
        {
            "step_key": "process_text_blocks",
            "title": "4. Process Text Blocks",
            "status": status_from_counts(
                len(paragraph_blocks),
                unresolved=unresolved_text_metric_count,
            ),
            "summary": f"Processed {len(paragraph_blocks)} paragraph blocks into {len(text_fact_candidates)} fact candidates and {len(text_event_candidates)} event candidates.",
            "counts": {
                "paragraph_blocks": len(paragraph_blocks),
                "text_fact_candidates": len(text_fact_candidates),
                "text_event_candidates": len(text_event_candidates),
            },
            "highlights": [
                f"unresolved_text_metrics={sum(1 for row in text_fact_candidates if not getattr(row, 'metric_code', None))}",
                f"events_from_text={len(text_event_candidates)}",
            ],
            "tables": [
                {
                    "title": "Paragraph Preview",
                    "rows": block_preview(paragraph_blocks),
                },
                {
                    "title": "Text Fact Candidate Preview",
                    "rows": json_rows(text_fact_candidates),
                },
                {
                    "title": "Text Event Candidate Preview",
                    "rows": json_rows(text_event_candidates),
                },
            ],
            "raw": {
                "paragraph_blocks": json_rows(paragraph_blocks, limit=20),
                "text_fact_candidates": json_rows(text_fact_candidates, limit=20),
                "text_event_candidates": json_rows(text_event_candidates, limit=20),
            },
        },
        {
            "step_key": "chunk_embeddings",
            "title": "5. Chunk + Embeddings",
            "status": status_from_counts(len(chunks), unresolved=max(len(chunks) - len(embeddings), 0)),
            "summary": f"Generated {len(chunks)} chunks and {len(embeddings)} embeddings. Table blocks skip chunking by design.",
            "counts": {
                "chunks_total": len(chunks),
                "embeddings_total": len(embeddings),
                "paragraph_chunks": len(paragraph_chunks),
                "table_chunks": len(table_chunks),
            },
            "highlights": [
                f"embedding_coverage={embedding_coverage:.2f}",
                f"table_chunk_overlap={len(table_chunks)}",
                "table blocks skip generic chunking by design",
            ],
            "tables": [
                {
                    "title": "Chunk Preview",
                    "rows": json_rows(chunks),
                },
                {
                    "title": "Embedding Preview",
                    "rows": json_rows(embeddings),
                },
            ],
            "raw": {
                "chunks": json_rows(chunks, limit=20),
                "embeddings": json_rows(embeddings, limit=20),
            },
        },
        {
            "step_key": "validate_candidates",
            "title": "6. Validate Candidates",
            "status": status_from_counts(
                len(fact_candidates) + len(event_candidates),
                unresolved=unresolved_candidate_metric_count + unresolved_candidate_event_time_count,
            ),
            "summary": "Candidate validation summarized by candidate-to-final conversion and unresolved distributions.",
            "counts": {
                "fact_candidates": len(fact_candidates),
                "final_financial_facts": len(financial_facts),
                "event_candidates": len(event_candidates),
                "final_events": len(events),
                "fact_drop_or_dedupe": candidate_to_fact_gap,
                "event_drop_or_dedupe": candidate_to_event_gap,
            },
            "highlights": [
                f"unresolved_candidate_metrics={unresolved_candidate_metric_count}",
                f"unresolved_candidate_event_time={unresolved_candidate_event_time_count}",
                f"final_unresolved_metrics={unresolved_final_metric_count}",
                f"final_unresolved_event_time={unresolved_final_event_time_count}",
            ],
            "tables": [
                {
                    "title": "Validation Summary",
                    "rows": [
                        {"metric": "fact_candidates", "value": len(fact_candidates)},
                        {"metric": "final_financial_facts", "value": len(financial_facts)},
                        {"metric": "fact_drop_or_dedupe", "value": candidate_to_fact_gap},
                        {"metric": "event_candidates", "value": len(event_candidates)},
                        {"metric": "final_events", "value": len(events)},
                        {"metric": "event_drop_or_dedupe", "value": candidate_to_event_gap},
                    ],
                },
                {
                    "title": "Unresolved Candidate Breakdown",
                    "rows": [
                        {"metric": "candidate_metrics_unresolved", "value": unresolved_candidate_metric_count},
                        {"metric": "candidate_event_time_unresolved", "value": unresolved_candidate_event_time_count},
                        {"metric": "final_metrics_unresolved", "value": unresolved_final_metric_count},
                        {"metric": "final_event_time_unresolved", "value": unresolved_final_event_time_count},
                    ],
                },
            ],
            "raw": {
                "fact_candidates": json_rows(fact_candidates, limit=20),
                "event_candidates": json_rows(event_candidates, limit=20),
                "financial_facts": json_rows(financial_facts, limit=20),
                "events": json_rows(events, limit=20),
            },
        },
        {
            "step_key": "persist_final_truth",
            "title": "7. Persist Final Truth",
            "status": status_from_counts(len(financial_facts) + len(events), unresolved=unresolved_final_metric_count + unresolved_final_event_time_count),
            "summary": f"Persisted {len(financial_facts)} final facts, {len(events)} events, and {len(lineage)} lineage records.",
            "counts": {
                "final_financial_facts": len(financial_facts),
                "final_events": len(events),
                "lineage_records": len(lineage),
            },
            "highlights": [
                f"entity_coverage={entity_coverage:.2f}",
                f"metric_coverage={metric_coverage:.2f}",
                f"event_time_coverage={event_time_coverage:.2f}",
            ],
            "tables": [
                {
                    "title": "Final Facts Preview",
                    "rows": json_rows(financial_facts),
                },
                {
                    "title": "Events Preview",
                    "rows": json_rows(events),
                },
                {
                    "title": "Lineage Preview",
                    "rows": json_rows(lineage),
                },
            ],
            "raw": {
                "financial_facts": json_rows(financial_facts, limit=20),
                "events": json_rows(events, limit=20),
                "lineage": json_rows(lineage, limit=20),
            },
        },
        {
            "step_key": "feedback_learning_loop",
            "title": "8. Feedback / Learning Loop",
            "status": "partial" if (unresolved_entities or unresolved_metrics or registry_review_queue or pattern_review_queue) else "done",
            "summary": "Shows what the compiler still does not know, what it suggested, and how the learning loop is performing.",
            "counts": {
                "unresolved_entities": len(unresolved_entities),
                "unresolved_metrics": len(unresolved_metrics),
                "entity_suggestions": len(entity_suggestions),
                "metric_suggestions": len(metric_suggestions),
                "registry_review_backlog": len(registry_review_queue),
                "registry_conflicts": len(registry_conflicts),
                "pattern_review_backlog": len(pattern_review_queue),
                "pattern_conflicts": len(pattern_conflicts),
            },
            "highlights": [
                f"registry_auto_apply={'on' if runtime.settings.registry_auto_apply else 'off'}",
                f"pattern_auto_apply={'on' if runtime.settings.structure_pattern_auto_apply else 'off'}",
                f"active_prompts={len(active_prompts)}",
                f"benchmark_history={len(benchmark_history)}",
            ],
            "tables": [
                {"title": "Unresolved Entities", "rows": unresolved_entities[:10]},
                {"title": "Unresolved Metrics", "rows": unresolved_metrics[:10]},
                {"title": "Registry Suggestions", "rows": [*entity_suggestions[:5], *metric_suggestions[:5]]},
                {"title": "Registry Review Queue", "rows": [_to_jsonable(item) for item in registry_review_queue[:10]]},
                {"title": "Structure Pattern Review Queue", "rows": pattern_review_queue[:10]},
                {"title": "Benchmark History", "rows": benchmark_history},
            ],
            "raw": {
                "entity_suggestions": entity_suggestions[:20],
                "metric_suggestions": metric_suggestions[:20],
                "registry_review_queue": [_to_jsonable(item) for item in registry_review_queue[:20]],
                "registry_conflicts": registry_conflicts[:20],
                "pattern_review_queue": pattern_review_queue[:20],
                "pattern_conflicts": pattern_conflicts[:20],
                "pattern_quality": pattern_quality,
                "time_quality": time_quality,
                "active_prompts": active_prompts,
                "latest_benchmark": latest_benchmark,
            },
        },
    ]

    kanban_specs = {
        "ingest_file": {
            "detail_title": "Ingest File Details",
            "primary_metric_keys": ["document_records", "raw_file_present"],
        },
        "parse_document": {
            "detail_title": "Parse Document Details",
            "primary_metric_keys": ["blocks_total", "table_blocks", "paragraph_blocks", "heading_blocks"],
        },
        "process_table_blocks": {
            "detail_title": "Process Table Blocks Details",
            "primary_metric_keys": ["table_blocks", "table_fact_candidates", "pattern_hits", "pattern_effect_hits"],
        },
        "process_text_blocks": {
            "detail_title": "Process Text Blocks Details",
            "primary_metric_keys": ["paragraph_blocks", "text_fact_candidates", "text_event_candidates"],
        },
        "chunk_embeddings": {
            "detail_title": "Chunk + Embeddings Details",
            "primary_metric_keys": ["chunks_total", "embeddings_total", "paragraph_chunks", "table_chunks"],
        },
        "validate_candidates": {
            "detail_title": "Validate Candidates Details",
            "primary_metric_keys": [
                "fact_candidates",
                "final_financial_facts",
                "event_candidates",
                "final_events",
            ],
        },
        "persist_final_truth": {
            "detail_title": "Persist Final Truth Details",
            "primary_metric_keys": ["final_financial_facts", "final_events", "lineage_records"],
        },
        "feedback_learning_loop": {
            "detail_title": "Feedback / Learning Loop Details",
            "primary_metric_keys": [
                "unresolved_entities",
                "unresolved_metrics",
                "registry_conflicts",
                "pattern_conflicts",
            ],
        },
    }

    def build_risk_flags(step_key: str) -> list[str]:
        flags: list[str] = []
        if step_key == "parse_document":
            if not blocks:
                flags.append("No blocks parsed.")
        elif step_key == "process_table_blocks":
            if not table_blocks:
                flags.append("No table blocks detected.")
            if unresolved_table_metric_count:
                flags.append(f"{unresolved_table_metric_count} table metrics still unresolved.")
        elif step_key == "process_text_blocks":
            if not paragraph_blocks:
                flags.append("No paragraph blocks detected.")
            if unresolved_text_metric_count:
                flags.append(f"{unresolved_text_metric_count} text metrics still unresolved.")
        elif step_key == "chunk_embeddings":
            if chunks and len(embeddings) < len(chunks):
                flags.append(f"{len(chunks) - len(embeddings)} chunks are missing embeddings.")
        elif step_key == "validate_candidates":
            if unresolved_candidate_metric_count:
                flags.append(f"{unresolved_candidate_metric_count} candidates still lack metric_code.")
            if unresolved_candidate_event_time_count:
                flags.append(f"{unresolved_candidate_event_time_count} candidates still lack event_time.")
        elif step_key == "persist_final_truth":
            if unresolved_final_metric_count:
                flags.append(f"{unresolved_final_metric_count} final facts remain display_only.")
            if unresolved_final_event_time_count:
                flags.append(f"{unresolved_final_event_time_count} final facts still have unresolved event_time.")
            if entity_coverage < 0.8:
                flags.append(f"Entity coverage is {entity_coverage:.2f}.")
            if metric_coverage < 0.8:
                flags.append(f"Metric coverage is {metric_coverage:.2f}.")
            if event_time_coverage < 0.8:
                flags.append(f"Event time coverage is {event_time_coverage:.2f}.")
        elif step_key == "feedback_learning_loop":
            if registry_conflicts:
                flags.append(f"{len(registry_conflicts)} registry conflicts need review.")
            if pattern_conflicts:
                flags.append(f"{len(pattern_conflicts)} pattern conflicts need review.")
            if registry_review_queue:
                flags.append(f"{len(registry_review_queue)} registry suggestions are waiting in review.")
            if pattern_review_queue:
                flags.append(f"{len(pattern_review_queue)} pattern suggestions are waiting in review.")
            if latest_benchmark is None:
                flags.append("No benchmark history yet.")
        return flags[:4]

    for step in steps:
        spec = kanban_specs.get(step["step_key"], {})
        step["detail_title"] = spec.get("detail_title", f"{step['title']} Details")
        primary_metric_keys = spec.get("primary_metric_keys", [])
        primary_metrics = [
            {"label": humanize_count_label(key), "value": step["counts"][key]}
            for key in primary_metric_keys
            if key in step["counts"]
        ]
        if not primary_metrics:
            primary_metrics = [
                {"label": humanize_count_label(key), "value": value}
                for key, value in list((step.get("counts") or {}).items())[:4]
            ]
        step["primary_metrics"] = primary_metrics[:4]
        step["risk_flags"] = build_risk_flags(step["step_key"])

    overall_summary = {
        "doc_id": doc_id,
        "title": document.title,
        "status_breakdown": dict(Counter(step["status"] for step in steps)),
        "final_fact_count": len(financial_facts),
        "final_event_count": len(events),
        "display_only_count": unresolved_final_metric_count,
        "unresolved_event_time_count": unresolved_final_event_time_count,
        "entity_coverage": entity_coverage,
        "metric_coverage": metric_coverage,
        "event_time_coverage": event_time_coverage,
    }
    learning_summary = {
        "unresolved_entities": len(unresolved_entities),
        "unresolved_metrics": len(unresolved_metrics),
        "registry_review_backlog": len(registry_review_queue),
        "registry_conflicts": len(registry_conflicts),
        "pattern_review_backlog": len(pattern_review_queue),
        "pattern_conflicts": len(pattern_conflicts),
        "latest_benchmark_available": latest_benchmark is not None,
        "benchmark_history_count": len(benchmark_history),
    }
    return {
        "doc_id": doc_id,
        "document_summary": _to_jsonable(document),
        "steps": steps,
        "overall_summary": overall_summary,
        "learning_summary": learning_summary,
        "compile_snapshot": compile_snapshot,
    }
