from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete or reject a candidate in a review task.")
    parser.add_argument("candidate_id")
    parser.add_argument("--review-task-id", required=True)
    parser.add_argument("--reason", default=None)
    parser.add_argument("--reviewer", default=None)
    parser.add_argument("--reject", action="store_true")
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    action = runtime.review_service.delete(
        args.review_task_id,
        args.candidate_id,
        reviewer=args.reviewer,
        reason=args.reason,
        reject=args.reject,
    )
    print(f"review_action_id={action.review_action_id}")
    print(f"candidate_id={action.candidate_id}")
    print(f"action_type={action.action_type}")


if __name__ == "__main__":
    main()
