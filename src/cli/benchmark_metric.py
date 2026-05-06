from __future__ import annotations

from typing import Any, Sequence

from src.metrics import MetricNormalizer, metric_tier_for_code
from src.utils import dump_json


CASES = [
    {"metric": "Revenue", "expected_metric_code": "revenue", "expected_tier": "core"},
    {"metric": "Net sales", "expected_metric_code": "revenue", "expected_tier": "core"},
    {"metric": "Profit", "expected_metric_code": "net_income", "expected_tier": "core"},
    {"metric": "Gross profit", "expected_metric_code": "gross_profit", "expected_tier": "core"},
    {"metric": "Operating cash flow", "expected_metric_code": "operating_cash_flow", "expected_tier": "core"},
    {"metric": "Capital expenditures", "expected_metric_code": "capital_expenditures", "expected_tier": "extended"},
    {"metric": "Deferred revenue", "expected_metric_code": "deferred_revenue", "expected_tier": "extended"},
    {"metric": "Income before provision for income taxes", "expected_metric_code": "income_before_taxes", "expected_tier": "extended"},
    {"metric": "Other income (expense), net", "expected_metric_code": "other_income_expense_net", "expected_tier": "extended"},
    {"metric": "Provision for income taxes", "expected_metric_code": "provision_for_income_taxes", "expected_tier": "extended"},
    {"metric": "Other comprehensive income (loss)", "expected_metric_code": "other_comprehensive_income", "expected_tier": "extended"},
    {"metric": "Corporate debt securities", "expected_metric_code": "debt_securities", "expected_tier": "extended"},
    {"metric": "Long-lived assets by geography", "expected_metric_code": None, "expected_tier": "display_only"},
    {"metric": "Deferred revenue", "expected_metric_code": "deferred_revenue", "expected_tier": "extended", "forbidden_metric_codes": ["revenue"]},
]


def run_benchmark(
    *,
    registry_rows: Sequence[dict[str, Any]] | None = None,
    cases: Sequence[dict[str, Any]] | None = None,
) -> dict[str, object]:
    benchmark_cases = list(cases or CASES)
    normalized_rows = list(registry_rows) if registry_rows is not None else None
    normalizer = MetricNormalizer(normalized_rows)
    results = []
    resolved_count = 0
    correct_count = 0
    tier_buckets: dict[str, int] = {}
    forbidden_match_failures = 0
    for case in benchmark_cases:
        resolution = normalizer.normalize(case["metric"])
        tier = metric_tier_for_code(resolution.metric_code, normalized_rows)
        results.append(
            {
                "metric": case["metric"],
                "metric_code": resolution.metric_code,
                "metric_tier": tier,
            }
        )
        if resolution.metric_code:
            resolved_count += 1
        if resolution.metric_code == case["expected_metric_code"] and tier == case["expected_tier"]:
            correct_count += 1
        forbidden_codes = set(case.get("forbidden_metric_codes") or [])
        if resolution.metric_code in forbidden_codes:
            forbidden_match_failures += 1
        tier_buckets[tier] = tier_buckets.get(tier, 0) + 1
    return {
        "coverage": round(resolved_count / len(benchmark_cases), 4) if benchmark_cases else 0.0,
        "resolved": resolved_count,
        "unresolved": len(benchmark_cases) - resolved_count,
        "correct": correct_count,
        "forbidden_match_failures": forbidden_match_failures,
        "precision_buckets": tier_buckets,
        "cases": results,
    }


def main() -> None:
    print(dump_json(run_benchmark()))


if __name__ == "__main__":
    main()
