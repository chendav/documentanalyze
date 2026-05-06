from __future__ import annotations

from fastapi import APIRouter, HTTPException

from src.pipeline import build_runtime, initialize_storage


router = APIRouter(tags=["documents"])


def _runtime():
    runtime = build_runtime()
    initialize_storage(runtime)
    return runtime


@router.get("/documents/{doc_id}")
def get_document(doc_id: str):
    runtime = _runtime()
    document = runtime.stage_repo.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document.model_dump()


@router.get("/documents/{doc_id}/blocks")
def get_blocks(doc_id: str):
    runtime = _runtime()
    if runtime.stage_repo.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return [block.model_dump() for block in runtime.stage_repo.list_blocks(doc_id)]


@router.get("/documents/{doc_id}/nodes")
def get_nodes(doc_id: str):
    runtime = _runtime()
    if runtime.stage_repo.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return [node.model_dump() for node in runtime.stage_repo.list_document_nodes(doc_id)]


@router.get("/documents/{doc_id}/references")
def get_references(doc_id: str):
    runtime = _runtime()
    if runtime.stage_repo.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return [reference.model_dump() for reference in runtime.stage_repo.list_document_references(doc_id)]


@router.get("/documents/{doc_id}/candidates")
def get_candidates(doc_id: str, type: str | None = None, status: str | None = None):
    runtime = _runtime()
    if runtime.stage_repo.get_document(doc_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return runtime.stage_repo.list_candidates(doc_id=doc_id, candidate_type=type, status=status)
