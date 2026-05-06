from __future__ import annotations

import argparse

from src.config import load_settings
from src.storage import SQLiteStageRepository
from src.structure_patterns import StructurePatternService
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect structure pattern quality metrics.")
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--global", dest="global_scope", action="store_true")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--all-runs", action="store_true")
    args = parser.parse_args()

    settings = load_settings()
    stage_repo = SQLiteStageRepository(settings.sqlite_path)
    stage_repo.initialize()
    service = StructurePatternService(stage_repo)
    result = service.get_pattern_quality(
        doc_id=None if args.global_scope else args.doc_id,
        run_id=args.run_id,
        all_runs=args.all_runs,
    )
    print(dump_json(result))


if __name__ == "__main__":
    main()
