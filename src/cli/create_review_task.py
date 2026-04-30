from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a human review task for a document.")
    parser.add_argument("doc_id")
    parser.add_argument("--task-type", default="full_document_review")
    parser.add_argument("--reviewer", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    result = runtime.review_service.create_review_task(
        args.doc_id,
        task_type=args.task_type,
        reviewer=args.reviewer,
    )
    print(f"review_task_id={result['review_task_id']}")
    print(f"doc_id={result['doc_id']}")
    print(f"candidate_count={result['candidate_count']}")
    print(f"status={result['status']}")


if __name__ == "__main__":
    main()
