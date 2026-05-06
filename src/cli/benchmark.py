from __future__ import annotations

import argparse

from src.benchmarking import (
    BENCHMARK_TYPE_SYSTEM_CONVERGENCE,
    build_benchmark_delta,
    get_benchmark_run_details,
    list_benchmark_history,
    persist_benchmark_run,
    run_system_convergence_benchmark,
)
from src.config import load_settings
from src.storage import SQLiteStageRepository
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Run and persist convergence benchmark snapshots.")
    parser.add_argument("files", nargs="*", help="Optional list of files to benchmark.")
    parser.add_argument("--publish-time", default=None)
    parser.add_argument("--save", action="store_true", help="Persist the benchmark snapshot.")
    parser.add_argument("--label", default=None, help="Optional label when saving a snapshot.")
    parser.add_argument("--baseline-run-id", default=None, help="Compare against a saved benchmark run.")
    parser.add_argument("--compare-latest", action="store_true", help="Compare against the most recent saved run.")
    parser.add_argument("--history", action="store_true", help="List recent saved benchmark runs.")
    parser.add_argument("--history-limit", type=int, default=10)
    parser.add_argument("--run-id", default=None, help="Show one saved benchmark run.")
    args = parser.parse_args()

    settings = load_settings()
    stage_repo = SQLiteStageRepository(settings.sqlite_path)
    stage_repo.initialize()

    if args.history:
        print(
            dump_json(
                list_benchmark_history(
                    stage_repo,
                    benchmark_type=BENCHMARK_TYPE_SYSTEM_CONVERGENCE,
                    limit=args.history_limit,
                )
            )
        )
        return

    if args.run_id:
        details = get_benchmark_run_details(stage_repo, args.run_id)
        if details is None:
            raise SystemExit(f"Unknown benchmark run_id: {args.run_id}")
        output: dict[str, object] = {"run": details}
        if details.get("baseline_run_id"):
            baseline = get_benchmark_run_details(stage_repo, str(details["baseline_run_id"]))
            if baseline is not None:
                output["delta"] = build_benchmark_delta(
                    details["summary"],
                    baseline["summary"],
                    baseline_run_id=baseline["run_id"],
                )
        print(dump_json(output))
        return

    summary = run_system_convergence_benchmark(
        settings=settings,
        files=list(args.files) or None,
        publish_time=args.publish_time,
    )

    baseline = None
    if args.baseline_run_id:
        baseline = get_benchmark_run_details(stage_repo, args.baseline_run_id)
        if baseline is None:
            raise SystemExit(f"Unknown baseline run_id: {args.baseline_run_id}")
    elif args.compare_latest:
        history = list_benchmark_history(
            stage_repo,
            benchmark_type=BENCHMARK_TYPE_SYSTEM_CONVERGENCE,
            limit=1,
        )
        if history:
            baseline = get_benchmark_run_details(stage_repo, history[0]["run_id"])

    delta = None
    if baseline is not None:
        delta = build_benchmark_delta(
            summary,
            baseline["summary"],
            baseline_run_id=baseline["run_id"],
        )

    saved_run = None
    if args.save:
        saved_run = persist_benchmark_run(
            stage_repo,
            summary,
            label=args.label,
            baseline_run_id=baseline["run_id"] if baseline is not None else args.baseline_run_id,
        )

    print(
        dump_json(
            {
                "summary": summary,
                "delta": delta,
                "saved_run": {
                    "run_id": saved_run.run_id,
                    "label": saved_run.label,
                    "baseline_run_id": saved_run.baseline_run_id,
                    "created_at": saved_run.created_at,
                }
                if saved_run is not None
                else None,
            }
        )
    )


if __name__ == "__main__":
    main()
