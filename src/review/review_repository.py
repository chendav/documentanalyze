from __future__ import annotations

from src.models import ReviewAction, ReviewTask
from src.storage import SQLiteStageRepository


class ReviewRepository:
    def __init__(self, stage_repo: SQLiteStageRepository) -> None:
        self.stage_repo = stage_repo

    def create_task(self, task: ReviewTask) -> None:
        self.stage_repo.insert_review_task(task)

    def get_task(self, review_task_id: str) -> ReviewTask | None:
        return self.stage_repo.get_review_task(review_task_id)

    def update_task(self, task: ReviewTask) -> None:
        self.stage_repo.update_review_task(task)

    def list_tasks(self, doc_id: str | None = None) -> list[ReviewTask]:
        return self.stage_repo.list_review_tasks(doc_id=doc_id)

    def add_action(self, action: ReviewAction) -> None:
        self.stage_repo.insert_review_action(action)

    def list_actions(self, review_task_id: str) -> list[ReviewAction]:
        return self.stage_repo.list_review_actions(review_task_id)
