from __future__ import annotations

import argparse
import json

from src.pipeline import build_runtime


def main() -> None:
    parser = argparse.ArgumentParser(description="List entity registry suggestions from staging.")
    parser.add_argument("--doc-id")
    parser.add_argument("--status")
    parser.add_argument("--action", choices=["map_existing", "map_suspected", "create_new", "no_match"])
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.stage_repo.initialize()
    suggestions = runtime.stage_repo.list_entity_registry_suggestions(
        source_doc_id=args.doc_id,
        status=args.status,
    )
    if args.action:
        suggestions = [item for item in suggestions if item.action == args.action]
    suggestions = suggestions[: max(args.limit, 0)]
    payload = [
        {
            "suggestion_id": item.suggestion_id,
            "alias": item.alias,
            "suggested_entity_id": item.suggested_entity_id,
            "suggested_canonical_name": item.suggested_canonical_name,
            "action": item.action,
            "status": item.status,
            "confidence": item.confidence,
            "conflict_flag": item.conflict_flag,
            "conflict_reason": item.conflict_reason,
            "source_doc_id": item.source_doc_id,
            "reason": item.reason,
            "created_at": item.created_at,
            "applied_at": item.applied_at,
            "apply_mode": item.apply_mode,
            "apply_run_id": item.apply_run_id,
            "apply_reason": item.apply_reason,
        }
        for item in suggestions
    ]
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
