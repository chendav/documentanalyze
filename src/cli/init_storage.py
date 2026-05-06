from __future__ import annotations

from src.pipeline.service import build_runtime, initialize_storage


def main() -> None:
    runtime = build_runtime()
    initialize_storage(runtime)
    print(f"raw_storage_dir={runtime.settings.raw_storage_dir}")
    print(f"sqlite_path={runtime.settings.sqlite_path}")
    print(f"duckdb_path={runtime.settings.duckdb_path}")


if __name__ == "__main__":
    main()
