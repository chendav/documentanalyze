from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List staging candidates for a document.")
    parser.add_argument("--doc-id", required=True)
    parser.add_argument("--type", choices=["financial_fact", "event"], default=None)
    parser.add_argument("--status", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    rows = runtime.stage_repo.list_candidates(
        doc_id=args.doc_id,
        candidate_type=args.type,
        status=args.status,
    )
    print(dump_json(rows))


if __name__ == "__main__":
    main()
