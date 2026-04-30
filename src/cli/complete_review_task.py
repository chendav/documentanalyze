from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Complete a review task and write final facts/events.")
    parser.add_argument("review_task_id")
    parser.add_argument("--reviewer", default=None)
    parser.add_argument("--notes", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    result = runtime.review_service.complete(
        args.review_task_id,
        reviewer=args.reviewer,
        notes=args.notes,
    )
    for key, value in result.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
