"""Retriever: vector, BM25 and hybrid (reciprocal rank fusion) modes, optional reranking."""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.logging_utils import log_event
from app.retrieval.bm25 import BM25Index, tokenize
from app.retrieval.rerank import Reranker
from app.retrieval.vector_store import VectorStore

logger = logging.getLogger(__name__)


class SearchMode(StrEnum):
    VECTOR = "vector"
    BM25 = "bm25"
    HYBRID = "hybrid"


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    score: float  # the score the final order is based on
    scores: dict[str, float] = field(default_factory=dict)  # vector, bm25, rrf, rerank
    ranks: dict[str, int] = field(default_factory=dict)  # 1-based rank in each list
    duplicates: list[str] = field(default_factory=list)  # duplicate hits dropped for this one


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk]
    mode: SearchMode
    rerank: bool
    k: int
    latency_ms: float
    timings_ms: dict[str, float]
    top1_score: float | None
    top1_gap: float | None  # top-1 score minus top-2 score

    @property
    def duplicate_count(self) -> int:
        return sum(len(c.duplicates) for c in self.chunks)


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Sum of 1 / (k + rank) over every list an id appears in (ranks start at 1)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


def token_overlap(a: str, b: str) -> float:
    """Shared tokens over all tokens of both texts (multiset Jaccard, BM25 tokenizer).

    Measured against both texts, not the shorter or longer one, so pages written from
    one template with a single word swapped (header-param-models.md vs
    query-param-models.md: 0.905 of the longer chunk's tokens) stay distinct.
    """
    ta, tb = Counter(tokenize(a)), Counter(tokenize(b))
    union = sum((ta | tb).values())
    return sum((ta & tb).values()) / union if union else 1.0


def is_duplicate(a: str, b: str, threshold: float) -> bool:
    """Identical text, or more than `threshold` shared tokens. Adjacency plays no part.

    Phase 4's context builder uses this same definition (D-023).
    """
    return a.strip() == b.strip() or token_overlap(a, b) > threshold


def dedupe(chunks: list[RetrievedChunk], threshold: float) -> list[RetrievedChunk]:
    """Drop hits that duplicate a higher-ranked one, recording them on the kept hit."""
    kept: list[RetrievedChunk] = []
    for chunk in chunks:
        owner = next((k for k in kept if is_duplicate(k.text, chunk.text, threshold)), None)
        if owner is None:
            kept.append(chunk)
        else:
            owner.duplicates.append(chunk.chunk_id)
    return kept


class Retriever:
    def __init__(
        self,
        store: VectorStore,
        bm25: BM25Index,
        reranker: Reranker | None = None,
        rrf_k: int = 60,
        candidates: int = 20,
        rerank_candidates: int = 20,
        default_mode: SearchMode | str = SearchMode.HYBRID,
        default_k: int = 5,
        default_rerank: bool = False,
        dedupe_overlap: float = 0.9,
    ) -> None:
        self.store = store
        self.bm25 = bm25
        self.reranker = reranker
        self.rrf_k = rrf_k
        self.candidates = candidates
        self.rerank_candidates = rerank_candidates
        self.default_mode = SearchMode(default_mode)
        self.default_k = default_k
        self.default_rerank = default_rerank
        self.dedupe_overlap = dedupe_overlap

    def search(
        self,
        query: str,
        k: int | None = None,
        mode: SearchMode | str | None = None,
        rerank: bool | None = None,
    ) -> RetrievalResult:
        """Search with the configured mode, k and rerank unless overridden per call."""
        k = self.default_k if k is None else k
        mode = SearchMode(self.default_mode if mode is None else mode)
        rerank = self.default_rerank if rerank is None else rerank
        if rerank and self.reranker is None:
            raise ValueError("Reranking requested but no reranker is configured")
        started = time.perf_counter()
        timings: dict[str, float] = {}
        chunks: list[RetrievedChunk] = []
        if query.strip() and k > 0:
            chunks = self._search(query, k, mode, rerank, timings)
        latency = (time.perf_counter() - started) * 1000
        result = RetrievalResult(
            chunks=chunks,
            mode=mode,
            rerank=rerank,
            k=k,
            latency_ms=latency,
            timings_ms=timings,
            top1_score=chunks[0].score if chunks else None,
            top1_gap=chunks[0].score - chunks[1].score if len(chunks) > 1 else None,
        )
        log_event(
            logger,
            "retrieval",
            mode=mode.value,
            rerank=rerank,
            k=k,
            returned=len(chunks),
            query_chars=len(query),  # length only: the query itself is user text
            latency_ms=round(latency, 1),
            timings_ms={name: round(ms, 1) for name, ms in timings.items()},
            top1_score=_round(result.top1_score),
            top1_gap=_round(result.top1_gap),
            duplicates=result.duplicate_count,
            chunk_ids=[c.chunk_id for c in chunks],
        )
        return result

    def _search(
        self, query: str, k: int, mode: SearchMode, rerank: bool, timings: dict[str, float]
    ) -> list[RetrievedChunk]:
        # Same candidate pool for any k up to `candidates`, so the top 5 of k=20 is k=5.
        depth = max(self.candidates, self.rerank_candidates if rerank else 0, k)
        hits: dict[str, RetrievedChunk] = {}

        if mode in (SearchMode.VECTOR, SearchMode.HYBRID):
            t = time.perf_counter()
            for rank, r in enumerate(self.store.query(query, k=depth), start=1):
                hit = hits.setdefault(r.chunk_id, RetrievedChunk(r.chunk_id, r.text, r.metadata, 0))
                hit.scores["vector"], hit.ranks["vector"] = r.score, rank
            timings["vector"] = (time.perf_counter() - t) * 1000

        if mode in (SearchMode.BM25, SearchMode.HYBRID):
            t = time.perf_counter()
            for rank, (chunk_id, score) in enumerate(self.bm25.search(query, depth), start=1):
                hit = hits.setdefault(chunk_id, RetrievedChunk(chunk_id, "", {}, 0))
                hit.scores["bm25"], hit.ranks["bm25"] = score, rank
            timings["bm25"] = (time.perf_counter() - t) * 1000

        if mode == SearchMode.HYBRID:
            by_method = [
                sorted((h for h in hits.values() if m in h.ranks), key=lambda h: h.ranks[m])
                for m in ("vector", "bm25")
            ]
            fused = reciprocal_rank_fusion([[h.chunk_id for h in lst] for lst in by_method],
                                           self.rrf_k)  # fmt: skip
            for chunk_id, score in fused.items():
                hits[chunk_id].scores["rrf"] = score
        key = {SearchMode.VECTOR: "vector", SearchMode.BM25: "bm25", SearchMode.HYBRID: "rrf"}[mode]
        ordered = sorted(hits.values(), key=lambda h: (-h.scores[key], h.chunk_id))
        for h in ordered:
            h.score = h.scores[key]
        self._fill_missing(ordered)

        if rerank:
            t = time.perf_counter()
            pool = ordered[: self.rerank_candidates]
            assert self.reranker is not None
            for h, s in zip(pool, self.reranker.score(query, [h.text for h in pool]), strict=True):
                h.scores["rerank"] = h.score = s
            ordered = sorted(pool, key=lambda h: (-h.score, h.chunk_id))
            timings["rerank"] = (time.perf_counter() - t) * 1000

        return dedupe(ordered, self.dedupe_overlap)[:k]

    def _fill_missing(self, hits: list[RetrievedChunk]) -> None:
        """BM25 knows only chunk ids; fetch their text and metadata from the store."""
        missing = [h.chunk_id for h in hits if not h.text]
        if not missing:
            return
        found = self.store.get(missing)
        for h in hits:
            if not h.text and h.chunk_id in found:
                h.text, h.metadata = found[h.chunk_id]


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 4)
