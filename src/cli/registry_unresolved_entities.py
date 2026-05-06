from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List unresolved entities from staging candidates.")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    print(dump_json(runtime.stage_repo.list_unresolved_entities(limit=args.limit)))


if __name__ == "__main__":
    main()
