from __future__ import annotations

import argparse
import json

from src.pipeline import build_runtime
from src.utils import make_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply a validated entity registry suggestion.")
    parser.add_argument("suggestion_id")
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.stage_repo.initialize()
    suggestion = runtime.stage_repo.get_entity_registry_suggestion(args.suggestion_id)
    if suggestion is None:
        raise SystemExit(f"Unknown suggestion_id: {args.suggestion_id}")
    if suggestion.status not in {"validated", "ready", "needs_review", "conflict", "applied", "applied_auto"}:
        raise SystemExit(f"Suggestion {args.suggestion_id} is not validated.")
    if not suggestion.suggested_entity_id or not suggestion.suggested_canonical_name:
        raise SystemExit(f"Suggestion {args.suggestion_id} is missing target entity details.")
    if suggestion.action not in {"map_existing", "create_new"}:
        raise SystemExit(f"Suggestion {args.suggestion_id} action cannot be applied.")

    canonical_name = suggestion.suggested_canonical_name
    entity_id = suggestion.suggested_entity_id
    runtime.stage_repo.add_entity_alias(
        entity_id=entity_id,
        canonical_name=canonical_name,
        alias=canonical_name,
    )
    if suggestion.alias != canonical_name:
        runtime.stage_repo.add_entity_alias(
            entity_id=entity_id,
            canonical_name=canonical_name,
            alias=suggestion.alias,
        )
    if suggestion.status != "applied":
        runtime.stage_repo.mark_entity_registry_suggestion_applied(
            suggestion.suggestion_id,
            status="applied",
            apply_mode="manual",
            apply_run_id=make_id("rma"),
            apply_reason="Manual apply via registry_apply_entity_suggestion CLI.",
        )

    print(
        json.dumps(
            {
                "suggestion_id": suggestion.suggestion_id,
                "applied": True,
                "action": suggestion.action,
                "entity_id": entity_id,
                "canonical_name": canonical_name,
                "aliases_added": [canonical_name] + ([suggestion.alias] if suggestion.alias != canonical_name else []),
                "apply_mode": "manual",
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
