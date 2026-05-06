from __future__ import annotations


class MongoStageRepository:
    """Optional placeholder for a future Mongo-backed staging store."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise NotImplementedError("Mongo adapter is intentionally optional in M1. Use SQLiteStageRepository for the runnable path.")
