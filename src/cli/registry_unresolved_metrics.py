from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List unresolved metrics from staging candidates.")
    parser.add_argument("--group-by", choices=["metric", "doc", "entity"], default="metric")
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--entity-id", default=None)
    parser.add_argument("--recent", action="store_true")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    print(
        dump_json(
            runtime.stage_repo.list_unresolved_metrics(
                group_by=args.group_by,
                doc_id=args.doc_id,
                entity_id=args.entity_id,
                limit=args.limit,
                recent=args.recent,
            )
        )
    )


if __name__ == "__main__":
    main()
