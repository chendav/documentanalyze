from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.pipeline import build_runtime, initialize_storage


router = APIRouter(tags=["review"])


class CreateReviewTaskRequest(BaseModel):
    doc_id: str
    task_type: str = "full_document_review"
    reviewer: str | None = None
    notes: str | None = None


class CandidateActionRequest(BaseModel):
    candidate_id: str
    reviewer: str | None = None
    reason: str | None = None
    after_json: dict[str, Any] | None = None


class AddCandidateRequest(BaseModel):
    payload: dict[str, Any]
    reviewer: str | None = None
    reason: str | None = None


def _runtime():
    runtime = build_runtime()
    initialize_storage(runtime)
    return runtime


def _handle(fn):
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/review-tasks")
def create_review_task(request: CreateReviewTaskRequest):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.create_review_task(
            request.doc_id,
            task_type=request.task_type,
            reviewer=request.reviewer,
            notes=request.notes,
        )
    )


@router.get("/review-tasks/{review_task_id}")
def get_review_task(review_task_id: str):
    runtime = _runtime()
    return _handle(lambda: runtime.review_service.get_review_task(review_task_id))


@router.post("/review-tasks/{review_task_id}/confirm")
def confirm_candidate(review_task_id: str, request: CandidateActionRequest):
    runtime = _runtime()
    return _handle(lambda: runtime.review_service.confirm(review_task_id, request.candidate_id, reviewer=request.reviewer).model_dump())


@router.post("/review-tasks/{review_task_id}/edit")
def edit_candidate(review_task_id: str, request: CandidateActionRequest):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.edit(
            review_task_id,
            request.candidate_id,
            request.after_json or {},
            reviewer=request.reviewer,
            reason=request.reason,
        ).model_dump()
    )


@router.post("/review-tasks/{review_task_id}/delete")
def delete_candidate(review_task_id: str, request: CandidateActionRequest):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.delete(
            review_task_id,
            request.candidate_id,
            reviewer=request.reviewer,
            reason=request.reason,
        ).model_dump()
    )


@router.post("/review-tasks/{review_task_id}/reject")
def reject_candidate(review_task_id: str, request: CandidateActionRequest):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.delete(
            review_task_id,
            request.candidate_id,
            reviewer=request.reviewer,
            reason=request.reason,
            reject=True,
        ).model_dump()
    )


@router.post("/review-tasks/{review_task_id}/add")
def add_candidate(review_task_id: str, request: AddCandidateRequest):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.add(
            review_task_id,
            request.payload,
            reviewer=request.reviewer,
            reason=request.reason,
        ).model_dump()
    )


@router.post("/review-tasks/{review_task_id}/complete")
def complete_review_task(review_task_id: str, request: CandidateActionRequest | None = None):
    runtime = _runtime()
    return _handle(
        lambda: runtime.review_service.complete(
            review_task_id,
            reviewer=request.reviewer if request else None,
            notes=request.reason if request else None,
        )
    )
