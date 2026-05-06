from __future__ import annotations

from typing import Any, Sequence

from src.entity import EntityNormalizer
from src.utils import dump_json


CASES = [
    {"surface_form": "Apple", "expected_entity_id": "apple_inc"},
    {"surface_form": "AAPL", "expected_entity_id": "apple_inc"},
    {"surface_form": "Apple Inc.", "expected_entity_id": "apple_inc"},
    {"surface_form": "Google", "expected_entity_id": "alphabet_inc"},
    {"surface_form": "Alphabet", "expected_entity_id": "alphabet_inc"},
]


def run_benchmark(
    *,
    registry_rows: Sequence[dict[str, Any]] | None = None,
    cases: Sequence[dict[str, str]] | None = None,
) -> dict[str, object]:
    benchmark_cases = list(cases or CASES)
    normalizer = EntityNormalizer(list(registry_rows) if registry_rows is not None else None)
    results = []
    resolved_count = 0
    correct_count = 0
    alias_hits: dict[str, int] = {}
    precision_buckets: dict[str, int] = {}
    for case in benchmark_cases:
        resolution = normalizer.normalize(case["surface_form"])
        results.append({"surface_form": case["surface_form"], "entity_id": resolution.entity_id, "entity": resolution.entity})
        if resolution.entity_id:
            resolved_count += 1
            alias_hits[resolution.entity_id] = alias_hits.get(resolution.entity_id, 0) + 1
        if resolution.entity_id == case["expected_entity_id"]:
            correct_count += 1
        precision_buckets[resolution.status] = precision_buckets.get(resolution.status, 0) + 1
    return {
        "coverage": round(resolved_count / len(benchmark_cases), 4) if benchmark_cases else 0.0,
        "resolved": resolved_count,
        "unresolved": len(benchmark_cases) - resolved_count,
        "correct": correct_count,
        "precision_buckets": precision_buckets,
        "alias_hits": alias_hits,
        "cases": results,
    }


def main() -> None:
    print(dump_json(run_benchmark()))


if __name__ == "__main__":
    main()
