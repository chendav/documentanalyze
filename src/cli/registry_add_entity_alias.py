from __future__ import annotations

import argparse

from src.pipeline import build_runtime


def main() -> None:
    parser = argparse.ArgumentParser(description="Add or update an entity alias mapping.")
    parser.add_argument("entity_id")
    parser.add_argument("canonical_name")
    parser.add_argument("alias")
    parser.add_argument("--status", default="active")
    args = parser.parse_args()

    runtime = build_runtime()
    runtime.stage_repo.initialize()
    runtime.stage_repo.add_entity_alias(
        entity_id=args.entity_id,
        canonical_name=args.canonical_name,
        alias=args.alias,
        status=args.status,
    )
    print("ok")


if __name__ == "__main__":
    main()
