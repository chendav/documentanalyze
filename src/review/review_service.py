from __future__ import annotations

import json
from typing import Any

from src.memory import MemoryGenerator
from src.models import ReviewAction, ReviewTask
from src.review.finalizer import ReviewFinalizer
from src.review.review_repository import ReviewRepository
from src.storage import SQLiteStageRepository
from src.utils import make_id, utc_now_iso


class ReviewService:
    def __init__(
        self,
        *,
        stage_repo: SQLiteStageRepository,
        review_repo: ReviewRepository,
        finalizer: ReviewFinalizer,
        memory_generator: MemoryGenerator,
    ) -> None:
        self.stage_repo = stage_repo
        self.review_repo = review_repo
        self.finalizer = finalizer
        self.memory_generator = memory_generator

    def create_review_task(
        self,
        doc_id: str,
        *,
        task_type: str = "full_document_review",
        reviewer: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        document = self.stage_repo.get_document(doc_id)
        if document is None:
            raise ValueError(f"Document not found: {doc_id}")
        existing = [
            task
            for task in self.review_repo.list_tasks(doc_id=doc_id)
            if task.status in {"pending", "in_review"}
        ]
        if existing:
            task = existing[0]
        else:
            now = utc_now_iso()
            task = ReviewTask(
                review_task_id=make_id("rt"),
                doc_id=doc_id,
                task_type=task_type,  # type: ignore[arg-type]
                status="pending",
                created_at=now,
                updated_at=now,
                reviewer=reviewer,
                notes=notes,
            )
            self.review_repo.create_task(task)
        candidate_count = len(self.stage_repo.list_candidates(doc_id=doc_id, status="pending"))
        return {
            "review_task_id": task.review_task_id,
            "doc_id": task.doc_id,
            "candidate_count": candidate_count,
            "status": task.status,
        }

    def get_review_task(self, review_task_id: str) -> dict[str, Any]:
        task = self._require_task(review_task_id)
        return {
            **task.model_dump(),
            "actions": [action.model_dump() for action in self.review_repo.list_actions(review_task_id)],
        }

    def confirm(self, review_task_id: str, candidate_id: str, *, reviewer: str | None = None) -> ReviewAction:
        task = self._mark_in_review(review_task_id, reviewer=reviewer)
        before = self._require_candidate(candidate_id, task.doc_id)
        action = self._action(
            task,
            candidate_id=candidate_id,
            action_type="confirm",
            before=before,
            after=before,
            reviewer=reviewer,
        )
        self.review_repo.add_action(action)
        self.stage_repo.update_candidate_status(candidate_id, "confirmed")
        return action

    def edit(
        self,
        review_task_id: str,
        candidate_id: str,
        after: dict[str, Any],
        *,
        reviewer: str | None = None,
        reason: str | None = None,
    ) -> ReviewAction:
        task = self._mark_in_review(review_task_id, reviewer=reviewer)
        before = self._require_candidate(candidate_id, task.doc_id)
        merged = {**before, **after, "candidate_id": candidate_id}
        action = self._action(
            task,
            candidate_id=candidate_id,
            action_type="edit",
            before=before,
            after=merged,
            reviewer=reviewer,
            reason=reason,
        )
        self.review_repo.add_action(action)
        self.stage_repo.update_candidate_status(candidate_id, "edited")
        return action

    def delete(
        self,
        review_task_id: str,
        candidate_id: str,
        *,
        reviewer: str | None = None,
        reason: str | None = None,
        reject: bool = False,
    ) -> ReviewAction:
        task = self._mark_in_review(review_task_id, reviewer=reviewer)
        before = self._require_candidate(candidate_id, task.doc_id)
        action_type = "reject" if reject else "delete"
        action = self._action(
            task,
            candidate_id=candidate_id,
            action_type=action_type,
            before=before,
            after=None,
            reviewer=reviewer,
            reason=reason,
        )
        self.review_repo.add_action(action)
        self.stage_repo.update_candidate_status(candidate_id, "rejected" if reject else "deleted")
        return action

    def add(
        self,
        review_task_id: str,
        payload: dict[str, Any],
        *,
        reviewer: str | None = None,
        reason: str | None = None,
    ) -> ReviewAction:
        task = self._mark_in_review(review_task_id, reviewer=reviewer)
        candidate_id = payload.get("candidate_id") or make_id("hrc")
        after = {
            **payload,
            "candidate_id": candidate_id,
            "source_doc_id": payload.get("source_doc_id") or task.doc_id,
            "doc_id": payload.get("doc_id") or task.doc_id,
            "candidate_type": payload.get("candidate_type") or ("event" if payload.get("event_type") else "financial_fact"),
            "extractor_version": payload.get("extractor_version") or "human_review",
            "confidence": payload.get("confidence", 1.0),
            "ingestion_time": payload.get("ingestion_time") or utc_now_iso(),
        }
        action = self._action(
            task,
            candidate_id=candidate_id,
            action_type="add",
            before=None,
            after=after,
            reviewer=reviewer,
            reason=reason,
        )
        self.review_repo.add_action(action)
        return action

    def complete(self, review_task_id: str, *, reviewer: str | None = None, notes: str | None = None) -> dict[str, Any]:
        task = self._require_task(review_task_id)
        if task.status == "completed":
            raise ValueError(f"Review task already completed: {review_task_id}")
        if task.status == "cancelled":
            raise ValueError(f"Review task is cancelled: {review_task_id}")
        actions = self.review_repo.list_actions(review_task_id)
        final_counts = self.finalizer.finalize_actions(actions)
        memory_counts = self.memory_generator.generate_for_review_task(review_task_id)
        now = utc_now_iso()
        completed = task.model_copy(
            update={
                "status": "completed",
                "updated_at": now,
                "completed_at": now,
                "reviewer": reviewer or task.reviewer,
                "notes": notes if notes is not None else task.notes,
            }
        )
        self.review_repo.update_task(completed)
        return {
            "review_task_id": review_task_id,
            "doc_id": task.doc_id,
            "status": "completed",
            **final_counts,
            **memory_counts,
        }

    def _require_task(self, review_task_id: str) -> ReviewTask:
        task = self.review_repo.get_task(review_task_id)
        if task is None:
            raise ValueError(f"Review task not found: {review_task_id}")
        return task

    def _mark_in_review(self, review_task_id: str, *, reviewer: str | None = None) -> ReviewTask:
        task = self._require_task(review_task_id)
        if task.status == "completed":
            raise ValueError(f"Review task already completed: {review_task_id}")
        if task.status == "cancelled":
            raise ValueError(f"Review task is cancelled: {review_task_id}")
        if task.status == "pending" or (reviewer and task.reviewer != reviewer):
            task = task.model_copy(
                update={
                    "status": "in_review",
                    "updated_at": utc_now_iso(),
                    "reviewer": reviewer or task.reviewer,
                }
            )
            self.review_repo.update_task(task)
        return task

    def _require_candidate(self, candidate_id: str, doc_id: str) -> dict[str, Any]:
        found = self.stage_repo.get_candidate(candidate_id)
        if found is None:
            raise ValueError(f"Candidate not found: {candidate_id}")
        _, candidate = found
        if candidate.get("source_doc_id") != doc_id:
            raise ValueError(f"Candidate {candidate_id} does not belong to review doc {doc_id}")
        return candidate

    def _action(
        self,
        task: ReviewTask,
        *,
        candidate_id: str | None,
        action_type: str,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
        reviewer: str | None,
        reason: str | None = None,
    ) -> ReviewAction:
        return ReviewAction(
            review_action_id=make_id("ra"),
            review_task_id=task.review_task_id,
            doc_id=task.doc_id,
            candidate_id=candidate_id,
            action_type=action_type,  # type: ignore[arg-type]
            before_json=json.dumps(before, ensure_ascii=False, sort_keys=True) if before is not None else None,
            after_json=json.dumps(after, ensure_ascii=False, sort_keys=True) if after is not None else None,
            reviewer=reviewer or task.reviewer,
            reason=reason,
            created_at=utc_now_iso(),
        )
