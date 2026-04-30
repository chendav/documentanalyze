from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.models import MemoryItem
from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json, make_id, utc_now_iso


router = APIRouter(tags=["memory"])


class MemoryCreateRequest(BaseModel):
    memory_type: str
    scope_type: str
    scope_key: str
    content_json: dict[str, Any]
    confidence: float = 1.0


class MemoryPatchRequest(BaseModel):
    status: str | None = None
    confidence: float | None = None
    content_json: dict[str, Any] | None = None


def _runtime():
    runtime = build_runtime()
    initialize_storage(runtime)
    return runtime


@router.get("/memory")
def list_memory(entity_id: str | None = None, filing_type: str | None = None, type: str | None = None):
    runtime = _runtime()
    return [
        item.model_dump()
        for item in runtime.stage_repo.list_memory_items(
            entity_id=entity_id,
            filing_type=filing_type,
            memory_type=type,
        )
    ]


@router.post("/memory")
def create_memory(request: MemoryCreateRequest):
    runtime = _runtime()
    now = utc_now_iso()
    item = MemoryItem(
        memory_id=make_id("mem"),
        memory_type=request.memory_type,  # type: ignore[arg-type]
        scope_type=request.scope_type,  # type: ignore[arg-type]
        scope_key=request.scope_key,
        content_json=dump_json(request.content_json),
        confidence=request.confidence,
        created_at=now,
        updated_at=now,
    )
    runtime.stage_repo.upsert_memory_item(item)
    return item.model_dump()


@router.patch("/memory/{memory_id}")
def patch_memory(memory_id: str, request: MemoryPatchRequest):
    runtime = _runtime()
    rows = runtime.stage_repo.list_memory_items(status=None)
    item = next((row for row in rows if row.memory_id == memory_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Memory item not found")
    updated = item.model_copy(
        update={
            "status": request.status if request.status is not None else item.status,
            "confidence": request.confidence if request.confidence is not None else item.confidence,
            "content_json": dump_json(request.content_json) if request.content_json is not None else item.content_json,
            "updated_at": utc_now_iso(),
        }
    )
    runtime.stage_repo.upsert_memory_item(updated)
    return updated.model_dump()
