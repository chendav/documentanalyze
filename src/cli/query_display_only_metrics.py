from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List top display-only metric labels from final financial facts.")
    parser.add_argument("--entity-id", default=None)
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    rows = runtime.final_repo.list_display_only_metrics(
        entity_id=args.entity_id,
        doc_id=args.doc_id,
        limit=args.limit,
    )
    print(dump_json(rows))


if __name__ == "__main__":
    main()
