"""Glue between ingestion and the vector store: chunk, embed and replace a file's chunks."""

from __future__ import annotations

from app.ingest.chunking import Chunk, ChunkingConfig, chunk_document
from app.ingest.cleaning import CLEANING_VERSION
from app.ingest.models import Document
from app.retrieval.vector_store import VectorStore


class Indexer:
    def __init__(self, store: VectorStore, config: ChunkingConfig) -> None:
        limit = store.embedder.max_seq_length
        if config.cap_tokens > limit:
            # Anything over the limit would be silently truncated by the model.
            raise ValueError(f"cap_tokens {config.cap_tokens} exceeds the model limit {limit}")
        self.store = store
        self.config = config

    def chunk(self, docs: list[Document]) -> list[Chunk]:
        return chunk_document(docs, self.store.embedder.count_tokens, self.config, CLEANING_VERSION)

    def remove(self, doc_id: str) -> None:
        self.store.delete_document(doc_id)

    def index(self, docs: list[Document]) -> int:
        chunks = self.chunk(docs)
        self.store.upsert(chunks)
        return len(chunks)
