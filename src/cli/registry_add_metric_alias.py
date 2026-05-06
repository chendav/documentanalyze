from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Add or update a metric alias mapping.")
    parser.add_argument("metric_code")
    parser.add_argument("canonical_name")
    parser.add_argument("alias")
    parser.add_argument("--tier", default="extended")
    parser.add_argument("--category", default="other")
    parser.add_argument("--status", default="active")
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    runtime.stage_repo.add_metric_alias(
        metric_code=args.metric_code,
        canonical_name=args.canonical_name,
        alias=args.alias,
        tier=args.tier,
        category=args.category,
        status=args.status,
    )
    print("ok")


if __name__ == "__main__":
    main()
