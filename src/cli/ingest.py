from __future__ import annotations

import argparse

from src.pipeline import build_runtime, run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a file through the M1 pipeline.")
    parser.add_argument("file_path")
    parser.add_argument("--publish-time", default=None)
    parser.add_argument("--source-type", default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    result = run_pipeline(args.file_path, publish_time=args.publish_time, source_type=args.source_type, runtime=runtime)
    print(f"doc_id={result.document.doc_id}")
    print(f"blocks={len(result.blocks)}")
    print(f"fact_candidates={len(result.fact_candidates)}")
    print(f"event_candidates={len(result.event_candidates)}")
    print(f"final_financial_facts={len(result.financial_facts)}")
    print(f"final_events={len(result.events)}")


if __name__ == "__main__":
    main()
