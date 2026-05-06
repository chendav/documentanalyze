from __future__ import annotations

import argparse
import json

from src.ui.services import get_document_layers


def _print_section(name: str, section: dict[str, object]) -> None:
    rows = list(section.get("rows", []))
    print(f"[{name}] count={section.get('total', len(rows))}")
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser(description="Show the stored layers for a document.")
    parser.add_argument("doc_id")
    args = parser.parse_args()

    payload = get_document_layers(args.doc_id, page_size=1000000, page_number=1)
    print("[document]")
    print(json.dumps(payload["document"], ensure_ascii=False, sort_keys=True))
    _print_section("blocks", payload["blocks"])
    _print_section("chunks", payload["chunks"])
    _print_section("financial_fact_candidates", payload["financial_fact_candidates"])
    _print_section("event_candidates", payload["event_candidates"])
    _print_section("financial_facts", payload["financial_facts"])
    _print_section("events", payload["events"])
    _print_section("finalization_lineage", payload["finalization_lineage"])


if __name__ == "__main__":
    main()
