"""Persistent Chroma collection of chunks, using cosine distance."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.ingest.chunking import Chunk
from app.retrieval.embeddings import Embedder

UPSERT_BATCH = 256


@dataclass(frozen=True)
class SearchResult:
    chunk_id: str
    text: str
    score: float  # cosine similarity, 1.0 = identical direction
    metadata: dict[str, Any]


def chunk_metadata(chunk: Chunk) -> dict[str, Any]:
    """Chroma accepts only str, int, float and bool values, and no None."""
    meta: dict[str, Any] = {
        "doc_id": chunk.doc_id,
        "source_path": chunk.source_path,
        "file_type": chunk.file_type,
        "title": chunk.title,
        "section": chunk.section,
        "section_end": chunk.section_end,
        "section_path": " > ".join(chunk.section_path),
        "page": chunk.page,
        "page_end": chunk.page_end,
        "url": chunk.url,
        "content_hash": chunk.content_hash,
        "cleaning_version": chunk.cleaning_version,
        "chunk_index": chunk.chunk_index,
        "token_count": chunk.token_count,
        "split_code": chunk.split_code,
    }
    return {k: v for k, v in meta.items() if v is not None and v != ""}


class EmbeddingModelMismatch(RuntimeError):
    pass


class VectorStore:
    def __init__(self, path: str | Path, embedder: Embedder, collection: str = "chunks") -> None:
        self.embedder = embedder
        self.collection_name = collection
        self.client = chromadb.PersistentClient(
            path=str(path), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self.collection = self._open()

    def _open(self) -> chromadb.Collection:
        collection = self.client.get_or_create_collection(
            self.collection_name,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"embed_model": self.embedder.model_name},
            embedding_function=None,  # embeddings are always passed in explicitly
        )
        stored = (collection.metadata or {}).get("embed_model")
        if stored != self.embedder.model_name:
            raise EmbeddingModelMismatch(
                f"Index was built with {stored!r}, not {self.embedder.model_name!r}. "
                "Rebuild it with --mode full."
            )
        return collection

    def reset(self) -> None:
        """Drop every chunk, e.g. for a full rebuild."""
        self.client.delete_collection(self.collection_name)
        self.collection = self._open()

    def count(self) -> int:
        return self.collection.count()

    def count_document(self, doc_id: str) -> int:
        return len(self.collection.get(where={"doc_id": doc_id}, include=[])["ids"])

    def upsert(self, chunks: list[Chunk]) -> None:
        for start in range(0, len(chunks), UPSERT_BATCH):
            batch = chunks[start : start + UPSERT_BATCH]
            self.collection.upsert(
                ids=[c.chunk_id for c in batch],
                embeddings=self.embedder.embed_documents([c.text for c in batch]),
                documents=[c.text for c in batch],
                metadatas=[chunk_metadata(c) for c in batch],
            )

    def all_texts(self) -> tuple[list[str], list[str]]:
        """Every chunk id and text, for building the BM25 index."""
        data = self.collection.get(include=["documents"])
        return list(data["ids"]), list(data["documents"])

    def get(self, ids: list[str]) -> dict[str, tuple[str, dict[str, Any]]]:
        """Text and metadata for the given chunk ids (missing ids are skipped)."""
        if not ids:
            return {}
        data = self.collection.get(ids=ids, include=["documents", "metadatas"])
        return {
            cid: (doc, dict(meta))
            for cid, doc, meta in zip(
                data["ids"], data["documents"], data["metadatas"], strict=True
            )
        }

    def delete_document(self, doc_id: str) -> int:
        existing = self.count_document(doc_id)
        if existing:
            self.collection.delete(where={"doc_id": doc_id})
        return existing

    def query(self, text: str, k: int = 5) -> list[SearchResult]:
        if not text.strip() or self.count() == 0:
            return []
        result = self.collection.query(
            query_embeddings=[self.embedder.embed_query(text)],
            n_results=min(k, self.count()),
            include=["documents", "metadatas", "distances"],
        )
        return [
            SearchResult(chunk_id=cid, text=doc, score=1.0 - dist, metadata=dict(meta))
            for cid, doc, meta, dist in zip(
                result["ids"][0],
                result["documents"][0],
                result["metadatas"][0],
                result["distances"][0],
                strict=True,
            )
        ]
