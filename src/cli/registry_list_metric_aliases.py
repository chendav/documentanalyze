from __future__ import annotations

from src.metrics import group_metric_registry_rows
from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    runtime = build_runtime()
    initialize_storage(runtime)
    print(dump_json(group_metric_registry_rows(runtime.stage_repo.list_metric_registry())))


if __name__ == "__main__":
    main()
