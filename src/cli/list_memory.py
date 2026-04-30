from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List learned memory items.")
    parser.add_argument("--entity-id", default=None)
    parser.add_argument("--filing-type", default=None)
    parser.add_argument("--type", default=None, dest="memory_type")
    parser.add_argument("--include-inactive", action="store_true")
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    rows = runtime.stage_repo.list_memory_items(
        entity_id=args.entity_id,
        filing_type=args.filing_type,
        memory_type=args.memory_type,
        status=None if args.include_inactive else "active",
    )
    print(dump_json([row.model_dump() for row in rows]))


if __name__ == "__main__":
    main()
