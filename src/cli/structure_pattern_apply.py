from __future__ import annotations

import argparse

from src.pipeline import build_runtime
from src.utils import dump_json, make_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply a structure pattern suggestion into the formal registry.")
    parser.add_argument("suggestion_id")
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.stage_repo.initialize()
    record = runtime.structure_pattern_service.apply_structure_pattern_suggestion(
        args.suggestion_id,
        mode="manual",
        run_id=make_id("spa"),
        apply_reason="Manual apply via structure_pattern_apply CLI.",
    )
    print(
        dump_json(
            {
                "suggestion_id": args.suggestion_id,
                "applied": True,
                "pattern_id": record.pattern_id,
                "pattern_type": record.pattern_type,
                "signature": record.signature,
                "canonical_name": record.canonical_name,
                "apply_mode": "manual",
            }
        )
    )


if __name__ == "__main__":
    main()
