from __future__ import annotations

import argparse

from src.metrics import metric_codes_for_tier
from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Query final financial facts by entity, metric, and time range.")
    parser.add_argument("--entity-id", default=None)
    parser.add_argument("--metric-code", default=None)
    parser.add_argument("--metric-tier", choices=["core", "extended", "display_only"], default=None)
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--event-time-from", default=None)
    parser.add_argument("--event-time-to", default=None)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    metric_registry_rows = runtime.stage_repo.list_metric_registry()
    metric_codes = None
    display_only_only = False
    if args.metric_tier == "display_only":
        display_only_only = True
    elif args.metric_tier:
        metric_codes = metric_codes_for_tier(args.metric_tier, metric_registry_rows)
    records = runtime.final_repo.query_financial_facts(
        doc_id=args.doc_id,
        entity_id=args.entity_id,
        metric_code=args.metric_code,
        metric_codes=metric_codes,
        display_only_only=display_only_only,
        event_time_from=args.event_time_from,
        event_time_to=args.event_time_to,
        limit=args.limit,
    )
    print(dump_json([record.model_dump() for record in records]))


if __name__ == "__main__":
    main()
