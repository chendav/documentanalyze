from __future__ import annotations

import argparse
from src.pipeline import build_runtime
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Show registry suggestion conflicts.")
    parser.add_argument("--type", choices=["entity", "metric", "all"], default="all")
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--doc-id", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.settings.raw_storage_dir.mkdir(parents=True, exist_ok=True)
    runtime.stage_repo.initialize()
    rows = runtime.registry_auto_apply_service.list_conflicts(
        suggestion_type=args.type,
        min_confidence=args.min_confidence if args.min_confidence is not None else runtime.settings.registry_auto_apply_confidence,
        limit=args.limit,
        source_doc_id=args.doc_id,
    )
    print(dump_json(rows))


if __name__ == "__main__":
    main()
