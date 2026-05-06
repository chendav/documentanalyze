from __future__ import annotations

import argparse
import json

from src.config import load_settings
from src.pipeline.service import build_runtime, initialize_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Show prompt registry records.")
    parser.add_argument(
        "--type",
        choices=["entity_normalization", "metric_normalization"],
        default=None,
        dest="prompt_type",
    )
    parser.add_argument("--status", default=None)
    parser.add_argument("--active-only", action="store_true")
    args = parser.parse_args()

    runtime = build_runtime(load_settings())
    initialize_storage(runtime)
    status = "active" if args.active_only and not args.status else args.status
    rows = runtime.stage_repo.list_prompt_registry(prompt_type=args.prompt_type, status=status)
    output = []
    for row in rows:
        output.append(
            {
                "prompt_id": row.prompt_id,
                "prompt_type": row.prompt_type,
                "version": row.version,
                "status": row.status,
                "system_prompt": row.system_prompt,
                "goal": row.goal,
                "constraints_json": row.constraints_json,
                "negative_constraints_json": row.negative_constraints_json,
                "response_schema_json": row.response_schema_json,
                "examples_json": row.examples_json,
                "updated_at": row.updated_at,
            }
        )
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
