from __future__ import annotations

from typing import Any, Sequence

from src.time_resolution import resolve_relative_time, resolve_table_event_time, resolve_text_event_time
from src.utils import dump_json


CASES = [
    {"name": "quarter_header", "kind": "table", "text": "2023Q1", "expected_event_time": "2023-03-31T00:00:00Z"},
    {
        "name": "explicit_quarter_end",
        "kind": "text",
        "text": "Revenue increased for the quarter ended March 31, 2025.",
        "expected_event_time": "2025-03-31T00:00:00Z",
    },
    {
        "name": "relative_last_year",
        "kind": "relative",
        "text": "last year revenue",
        "publish_time": "2026-05-01T00:00:00Z",
        "expected_event_time": "2025-12-31T00:00:00Z",
    },
]


def run_benchmark(*, cases: Sequence[dict[str, Any]] | None = None) -> dict[str, object]:
    benchmark_cases = list(cases or CASES)
    results = []
    resolved_count = 0
    correct_count = 0
    precision_buckets: dict[str, int] = {}
    for case in benchmark_cases:
        if case["kind"] == "table":
            resolution = resolve_table_event_time(case["text"])
        elif case["kind"] == "text":
            resolution = resolve_text_event_time(case["text"])
        else:
            resolution = resolve_relative_time(case["text"], publish_time=case.get("publish_time"))
        results.append(
            {
                "name": case["name"],
                "event_time": resolution.event_time,
                "event_time_precision": resolution.event_time_precision,
                "event_time_source": resolution.event_time_source,
            }
        )
        if resolution.event_time:
            resolved_count += 1
        if resolution.event_time == case["expected_event_time"]:
            correct_count += 1
        precision_buckets[resolution.event_time_precision] = precision_buckets.get(resolution.event_time_precision, 0) + 1
    return {
        "coverage": round(resolved_count / len(benchmark_cases), 4) if benchmark_cases else 0.0,
        "resolved": resolved_count,
        "unresolved": len(benchmark_cases) - resolved_count,
        "correct": correct_count,
        "precision_buckets": precision_buckets,
        "cases": results,
    }


def main() -> None:
    print(dump_json(run_benchmark()))


if __name__ == "__main__":
    main()
