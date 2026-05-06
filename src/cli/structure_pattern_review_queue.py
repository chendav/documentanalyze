from __future__ import annotations

import argparse

from src.pipeline import build_runtime
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="List structure pattern suggestions that need review.")
    parser.add_argument("--type", choices=["period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern", "all"], default="all")
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--min-frequency", type=int, default=None)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--doc-id", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.stage_repo.initialize()
    rows = runtime.structure_pattern_service.list_review_queue(
        pattern_type=args.type,
        min_confidence=args.min_confidence if args.min_confidence is not None else runtime.settings.structure_pattern_auto_apply_confidence,
        min_frequency=args.min_frequency if args.min_frequency is not None else runtime.settings.structure_pattern_auto_apply_min_frequency,
        limit=args.limit,
        source_doc_id=args.doc_id,
    )
    print(dump_json(rows))


if __name__ == "__main__":
    main()
