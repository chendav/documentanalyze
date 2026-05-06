from __future__ import annotations

import argparse
import json

from src.ui.services import apply_metric_suggestion


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply a validated metric registry suggestion.")
    parser.add_argument("suggestion_id")
    args = parser.parse_args()
    print(json.dumps(apply_metric_suggestion(args.suggestion_id), ensure_ascii=False))


if __name__ == "__main__":
    main()
