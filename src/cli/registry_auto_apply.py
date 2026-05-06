from __future__ import annotations

import argparse
from src.pipeline import build_runtime
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Automatically apply safe registry suggestions.")
    parser.add_argument("--type", choices=["entity", "metric", "all"], default="all")
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--min-frequency", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--doc-id", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.settings.raw_storage_dir.mkdir(parents=True, exist_ok=True)
    runtime.stage_repo.initialize()
    summary = runtime.registry_auto_apply_service.run(
        suggestion_type=args.type,
        min_confidence=args.min_confidence if args.min_confidence is not None else runtime.settings.registry_auto_apply_confidence,
        min_frequency=args.min_frequency if args.min_frequency is not None else runtime.settings.registry_auto_apply_min_frequency,
        dry_run=args.dry_run,
        limit=args.limit,
        source_doc_id=args.doc_id,
    )
    print(
        dump_json(
            {
                "run_id": summary.run_id,
                "scanned": summary.scanned,
                "eligible": summary.eligible,
                "applied": summary.applied,
                "skipped_conflict": summary.skipped_conflict,
                "skipped_low_confidence": summary.skipped_low_confidence,
                "skipped_low_frequency": summary.skipped_low_frequency,
                "skipped_action": summary.skipped_action,
                "skipped_status": summary.skipped_status,
                "skipped_missing_target": summary.skipped_missing_target,
                "dry_run": args.dry_run,
            }
        )
    )


if __name__ == "__main__":
    main()
