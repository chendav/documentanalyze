from __future__ import annotations

from src.models import Chunk, EmbeddingRecord
from src.utils import dump_json, make_id, stable_vector


class VectorStoreAdapter:
    def upsert(self, _record: EmbeddingRecord) -> None:
        return None


class EmbeddingService:
    def __init__(self, model_name: str, vector_dim: int, vector_store: VectorStoreAdapter | None = None) -> None:
        self.model_name = model_name
        self.vector_dim = vector_dim
        self.vector_store = vector_store or VectorStoreAdapter()

    def embed_chunks(self, chunks: list[Chunk]) -> list[EmbeddingRecord]:
        embeddings: list[EmbeddingRecord] = []
        for chunk in chunks:
            vector = stable_vector(chunk.text, self.vector_dim)
            record = EmbeddingRecord(
                embedding_id=make_id("emb"),
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                vector_model=self.model_name,
                vector_dim=self.vector_dim,
                payload_json=dump_json({"text": chunk.text, "vector": vector}),
            )
            self.vector_store.upsert(record)
            embeddings.append(record)
        return embeddings
