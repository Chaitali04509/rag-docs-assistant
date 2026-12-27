"""Build the embedder, store, BM25 index and retriever from settings."""

from __future__ import annotations

import logging
from pathlib import Path

from app.config import Settings
from app.logging_utils import log_event
from app.retrieval.bm25 import BM25Index, fingerprint
from app.retrieval.embeddings import Embedder, SentenceTransformerEmbedder, select_device
from app.retrieval.rerank import CrossEncoderReranker
from app.retrieval.search import Retriever
from app.retrieval.vector_store import VectorStore

logger = logging.getLogger(__name__)


def make_embedder(settings: Settings) -> SentenceTransformerEmbedder:
    return SentenceTransformerEmbedder(
        settings.embed_model,
        settings.embed_device,
        settings.embed_batch_size,
        query_instruction=settings.embed_query_instruction,
    )


def load_bm25(store: VectorStore, path: Path) -> BM25Index:
    """Use the cached tokenized corpus if it matches the store, else rebuild and save it."""
    ids, texts = store.all_texts()
    cached = BM25Index.load(path)
    if cached is not None and cached.fingerprint == fingerprint(ids):
        return cached
    index = BM25Index.from_texts(ids, texts)
    index.save(path)
    log_event(logger, "bm25_rebuilt", chunks=len(ids), path=str(path))
    return index


def build_retriever(settings: Settings, embedder: Embedder | None = None) -> Retriever:
    store = VectorStore(settings.chroma_dir, embedder or make_embedder(settings),
                        settings.collection)  # fmt: skip
    # The reranker loads its model on first use, so it costs nothing when unused.
    reranker = CrossEncoderReranker(settings.rerank_model, select_device(settings.embed_device))
    return Retriever(
        store,
        load_bm25(store, Path(settings.bm25_path)),
        reranker,
        rrf_k=settings.rrf_k,
        candidates=settings.retrieval_candidates,
        rerank_candidates=settings.rerank_candidates,
        default_mode=settings.retrieval_mode,
        default_k=settings.top_k,
        default_rerank=settings.rerank,
        dedupe_overlap=settings.dedupe_overlap,
    )
