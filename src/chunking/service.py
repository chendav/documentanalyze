from __future__ import annotations

import re

from src.models import Block, Chunk
from src.utils import make_id


class TextChunker:
    def __init__(self, max_chars: int = 220) -> None:
        self.max_chars = max_chars

    def chunk_block(self, block: Block) -> list[Chunk]:
        if block.block_type != "paragraph":
            return []
        pieces = self._split_text(block.raw_content)
        return [
            Chunk(
                chunk_id=make_id("chunk"),
                doc_id=block.doc_id,
                block_id=block.block_id,
                chunk_index=index,
                text=text,
                event_time=None,
                publish_time=block.publish_time,
                ingestion_time=block.ingestion_time,
                version=block.version,
            )
            for index, text in enumerate(pieces)
        ]

    def _split_text(self, text: str) -> list[str]:
        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]
        if not sentences:
            return [text.strip()] if text.strip() else []
        chunks: list[str] = []
        current = ""
        for sentence in sentences:
            candidate = f"{current} {sentence}".strip()
            if current and len(candidate) > self.max_chars:
                chunks.append(current)
                current = sentence
            else:
                current = candidate
        if current:
            chunks.append(current)
        return chunks
