from __future__ import annotations

import argparse

from src.config import load_settings
from src.storage import SQLiteStageRepository
from src.structure_patterns import StructurePatternService
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect structure pattern registry health.")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()

    settings = load_settings()
    stage_repo = SQLiteStageRepository(settings.sqlite_path)
    stage_repo.initialize()
    service = StructurePatternService(stage_repo)
    result = service.get_pattern_registry_health(recent_days=args.days)
    print(dump_json(result))


if __name__ == "__main__":
    main()
