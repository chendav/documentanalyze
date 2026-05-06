from __future__ import annotations

import argparse

from src.pipeline import build_runtime, initialize_storage
from src.utils import dump_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan staged table blocks and generate structure pattern suggestions.")
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    runtime = build_runtime()
    initialize_storage(runtime)
    documents = [runtime.stage_repo.get_document(args.doc_id)] if args.doc_id else runtime.stage_repo.list_documents()
    documents = [document for document in documents if document is not None]
    scanned_blocks = 0
    suggestion_count = 0
    match_count = 0
    for document in documents:
        blocks = runtime.stage_repo.list_blocks(document.doc_id)
        document_context = {
            "document_title": document.title,
            "document_context": document.title,
            "entity_hint": None,
        }
        for block in blocks:
            if block.block_type != "table":
                continue
            table_payload, normalized_table = runtime.extractor.prepare_table_payload(block, document_context)
            if not table_payload or not normalized_table:
                continue
            observation = runtime.structure_pattern_service.observe_table_block(block, normalized_table, persist=True)
            scanned_blocks += 1
            suggestion_count += len(observation.suggestions)
            match_count += len(observation.matches)
            if args.limit is not None and scanned_blocks >= args.limit:
                break
        if args.limit is not None and scanned_blocks >= args.limit:
            break
    print(
        dump_json(
            {
                "documents_scanned": len(documents),
                "table_blocks_scanned": scanned_blocks,
                "matches": match_count,
                "suggestions": suggestion_count,
            }
        )
    )


if __name__ == "__main__":
    main()
