from __future__ import annotations

import argparse
from src.pipeline import build_runtime
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Show registry suggestions that need human review.")
    parser.add_argument("--type", choices=["entity", "metric", "all"], default="all")
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--min-frequency", type=int, default=None)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--doc-id", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.settings.raw_storage_dir.mkdir(parents=True, exist_ok=True)
    runtime.stage_repo.initialize()
    rows = runtime.registry_auto_apply_service.build_review_queue(
        suggestion_type=args.type,
        min_confidence=args.min_confidence if args.min_confidence is not None else runtime.settings.registry_auto_apply_confidence,
        min_frequency=args.min_frequency if args.min_frequency is not None else runtime.settings.registry_auto_apply_min_frequency,
        limit=args.limit,
        source_doc_id=args.doc_id,
    )
    print(
        dump_json(
            [
                {
                    "type": row.suggestion_type,
                    "suggestion_id": row.suggestion_id,
                    "alias": row.alias,
                    "suggested_target": row.suggested_target,
                    "action": row.action,
                    "status": row.status,
                    "confidence": row.confidence,
                    "frequency": row.frequency,
                    "doc_count": row.doc_count,
                    "reason": row.reason,
                    "conflict_summary": row.conflict_summary,
                }
                for row in rows
            ]
        )
    )


if __name__ == "__main__":
    main()
