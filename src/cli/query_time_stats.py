from __future__ import annotations

import argparse

from src.ui.services import build_unresolved_breakdown, get_time_quality
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect event_time source and precision distributions.")
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--entity-id", default=None)
    parser.add_argument("--metric-code", default=None)
    parser.add_argument("--event-time-from", default=None)
    parser.add_argument("--event-time-to", default=None)
    parser.add_argument("--include-unresolved-breakdown", action="store_true")
    args = parser.parse_args()

    result = get_time_quality(
        doc_id=args.doc_id,
        entity_id=args.entity_id,
        metric_code=args.metric_code,
        event_time_from=args.event_time_from,
        event_time_to=args.event_time_to,
        include_unresolved_breakdown=args.include_unresolved_breakdown,
    )
    print(dump_json(result))


if __name__ == "__main__":
    main()
