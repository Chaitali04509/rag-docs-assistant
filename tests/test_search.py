import json
import logging
from pathlib import Path

import pytest

from app.ingest.chunking import Chunk
from app.retrieval.factory import load_bm25
from app.retrieval.search import (
    RetrievedChunk,
    Retriever,
    SearchMode,
    dedupe,
    is_duplicate,
    reciprocal_rank_fusion,
    token_overlap,
)
from app.retrieval.vector_store import VectorStore

TEXTS = {
    # doc, section, index, page, text
    ("cors", "Use CORSMiddleware", 0, None): "CORSMiddleware allow_origins list of origins allowed",
    (
        "cors",
        "Use CORSMiddleware",
        1,
        None,
    ): "CORSMiddleware allow_credentials cannot use wildcard origins",
    (
        "cors",
        "Steps",
        2,
        None,
    ): "steps the browser sends a preflight OPTIONS request to the backend",
    ("tasks", "Background Tasks", 0, None): "background tasks run after returning a response email",
    ("ssdf", "PW", 0, 21): "PW.4.1 acquire well-secured third-party software components",
    ("ssdf", "PW", 1, 22): "PW.4.4 verify third-party components comply with requirements",
    ("versions", "Pin", 0, None): "pin your fastapi version to the latest release that works",
}


def make_chunk(doc: str, section: str, index: int, page: int | None, text: str) -> Chunk:
    return Chunk(
        chunk_id=f"{doc}-{index:04d}", doc_id=doc, source_path=f"raw/{doc}.md",
        file_type="pdf" if page else "md", title=doc.title(), section=section,
        section_end=None, section_path=(doc.title(), section), page=page, page_end=page,
        url=f"https://example.com/{doc}", content_hash="h", cleaning_version=2,
        chunk_index=index, text=text, body=text, token_count=len(text.split()) + 2,
    )  # fmt: skip


class FakeReranker:
    """Scores by how many query words appear in the text."""

    def score(self, query: str, texts: list[str]) -> list[float]:
        words = set(query.lower().split())
        return [float(len(words & set(t.lower().split()))) for t in texts]


@pytest.fixture
def retriever(tmp_path: Path, fake_embedder) -> Retriever:
    store = VectorStore(tmp_path / "chroma", fake_embedder)
    store.upsert([make_chunk(*key, text) for key, text in TEXTS.items()])
    bm25 = load_bm25(store, tmp_path / "bm25.json")
    return Retriever(store, bm25, FakeReranker(), candidates=10, rerank_candidates=10)


def test_rrf_on_toy_ranked_lists() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "c", "d"]], k=60)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["d"] == pytest.approx(1 / 63)
    assert sorted(fused, key=fused.get, reverse=True) == ["b", "c", "a", "d"]
    assert reciprocal_rank_fusion([], k=60) == {}


@pytest.mark.parametrize("mode", list(SearchMode))
def test_each_mode_returns_k_results_with_its_scores(retriever: Retriever, mode) -> None:
    result = retriever.search("the third-party components origins to a response", k=3, mode=mode)
    assert len(result.chunks) == 3
    assert result.mode == mode
    expected = {"vector": {"vector"}, "bm25": {"bm25"}, "hybrid": {"rrf"}}[mode.value]
    for chunk in result.chunks:
        assert expected <= set(chunk.scores)
        assert chunk.text and chunk.metadata  # BM25-only hits are filled from the store
    scores = [c.score for c in result.chunks]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("mode", ["vector", "bm25", "hybrid"])
def test_smaller_k_is_a_prefix_of_larger_k(retriever: Retriever, mode: str) -> None:
    query = "the third-party components origins to a response"
    small = [c.chunk_id for c in retriever.search(query, k=2, mode=mode).chunks]
    large = [c.chunk_id for c in retriever.search(query, k=5, mode=mode).chunks]
    assert small == large[:2]


def test_bm25_returns_fewer_than_k_when_few_chunks_share_a_term(retriever: Retriever) -> None:
    # BM25 never pads with zero-score chunks; vector and hybrid still fill k.
    assert retriever.search("zebra", k=3, mode="bm25").chunks == []
    assert len(retriever.search("zebra", k=3, mode="hybrid").chunks) == 3


def test_hybrid_keeps_scores_and_ranks_from_both_methods(retriever: Retriever) -> None:
    result = retriever.search("PW.4.1 third-party software components", k=2, mode="hybrid")
    top = result.chunks[0]
    assert top.chunk_id == "ssdf-0000"
    assert {"vector", "bm25", "rrf"} <= set(top.scores)
    assert top.ranks["bm25"] == 1


def test_metadata_is_preserved(retriever: Retriever) -> None:
    (hit,) = retriever.search("pin fastapi version", k=1, mode="bm25").chunks
    assert hit.metadata["source_path"] == "raw/versions.md"
    assert hit.metadata["section"] == "Pin" and hit.metadata["cleaning_version"] == 2
    assert hit.metadata["url"] == "https://example.com/versions"
    (pdf_hit,) = retriever.search("PW.4.4 verify comply", k=1, mode="bm25").chunks
    assert pdf_hit.metadata["page"] == 22 and pdf_hit.metadata["file_type"] == "pdf"


@pytest.mark.parametrize("query", ["", "   "])
def test_empty_query_returns_nothing(retriever: Retriever, query: str) -> None:
    result = retriever.search(query, k=5)
    assert result.chunks == [] and result.top1_score is None and result.top1_gap is None


def test_adjacent_chunks_with_different_text_are_both_kept(retriever: Retriever) -> None:
    # cors-0000 and cors-0001 are neighbours in one section but say different things.
    result = retriever.search("CORSMiddleware origins", k=5, mode="bm25")
    ids = [c.chunk_id for c in result.chunks]
    assert "cors-0000" in ids and "cors-0001" in ids
    assert result.duplicate_count == 0


def test_true_duplicates_are_collapsed(tmp_path: Path, fake_embedder) -> None:
    text = "the lifespan event runs startup code before the app takes requests and " * 3
    store = VectorStore(tmp_path / "chroma", fake_embedder)
    store.upsert([
        make_chunk("a", "Events", 0, None, text),
        make_chunk("b", "Events", 4, None, text),  # identical text, another document
        make_chunk("c", "Lifespan", 0, None, text + "today"),  # 36 of 37 tokens shared
        make_chunk("d", "Other", 0, None, "background tasks run after the response"),
    ])  # fmt: skip
    retriever = Retriever(store, load_bm25(store, tmp_path / "bm25.json"))
    result = retriever.search("lifespan startup code requests", k=5, mode="vector")
    kept = [c for c in result.chunks if c.chunk_id in ("a-0000", "b-0004", "c-0000")]
    assert len(kept) == 1
    assert sorted(kept[0].duplicates + [kept[0].chunk_id]) == ["a-0000", "b-0004", "c-0000"]
    assert result.duplicate_count == 2
    assert "d-0000" in [c.chunk_id for c in result.chunks]


def test_duplicate_threshold_is_strict_and_symmetric() -> None:
    base = " ".join(f"w{i}" for i in range(19))
    near = base + " extra"  # 19 shared of 20 distinct tokens: 0.95
    assert token_overlap(base, near) == token_overlap(near, base) == pytest.approx(0.95)
    assert is_duplicate(base, near, 0.9) and not is_duplicate(base, near, 0.95)
    assert is_duplicate(base, " " + base + "\n", 1.0)  # identical text always counts
    assert not is_duplicate(base, near, 1.0)

    def hit(cid: str, text: str) -> RetrievedChunk:
        return RetrievedChunk(cid, text, {}, 1.0)

    kept = dedupe([hit("1", base), hit("2", "something else"), hit("3", near)], 0.9)
    assert [c.chunk_id for c in kept] == ["1", "2"] and kept[0].duplicates == ["3"]


def test_rerank_reorders_the_candidates(retriever: Retriever) -> None:
    plain = retriever.search("background tasks after returning a response", k=3, mode="vector")
    reranked = retriever.search("background tasks after returning a response", k=3,
                                mode="vector", rerank=True)  # fmt: skip
    assert reranked.chunks[0].chunk_id == "tasks-0000"
    assert all("rerank" in c.scores and c.score == c.scores["rerank"] for c in reranked.chunks)
    assert "rerank" in reranked.timings_ms and "rerank" not in plain.timings_ms


def test_rerank_without_reranker_is_an_error(retriever: Retriever) -> None:
    retriever.reranker = None
    with pytest.raises(ValueError, match="no reranker"):
        retriever.search("anything", rerank=True)


def test_every_query_logs_latency_top1_and_gap(retriever: Retriever, caplog) -> None:
    with caplog.at_level(logging.INFO, logger="app.retrieval.search"):
        result = retriever.search("pin fastapi version", k=3, mode="hybrid")
    event = json.loads(caplog.records[-1].getMessage())
    assert event["event"] == "retrieval" and event["mode"] == "hybrid"
    assert event["latency_ms"] >= 0 and "vector" in event["timings_ms"]
    assert event["top1_score"] == pytest.approx(result.top1_score, abs=1e-4)
    assert event["top1_gap"] == pytest.approx(result.top1_gap, abs=1e-4)
    assert event["query_chars"] == len("pin fastapi version")
    assert "pin fastapi version" not in caplog.records[-1].getMessage()  # no raw query


def test_bm25_cache_is_reused_and_rebuilt_when_chunks_change(tmp_path: Path, fake_embedder) -> None:
    store = VectorStore(tmp_path / "chroma", fake_embedder)
    store.upsert([make_chunk("a", "S", 0, None, "alpha beta")])
    path = tmp_path / "bm25.json"
    first = load_bm25(store, path)
    mtime = path.stat().st_mtime_ns
    assert load_bm25(store, path).fingerprint == first.fingerprint
    assert path.stat().st_mtime_ns == mtime  # cache hit: file not rewritten

    store.upsert([make_chunk("b", "S", 0, None, "gamma delta")])
    rebuilt = load_bm25(store, path)
    assert rebuilt.fingerprint != first.fingerprint and len(rebuilt.ids) == 2


def test_mode_k_and_rerank_come_from_config(tmp_path: Path, fake_embedder) -> None:
    from app.config import Settings
    from app.retrieval.factory import build_retriever

    settings = Settings(_env_file=None, chroma_dir=str(tmp_path / "chroma"),
                        bm25_path=str(tmp_path / "bm25.json"), retrieval_mode="bm25",
                        top_k=2, rerank=False)  # fmt: skip
    store = VectorStore(settings.chroma_dir, fake_embedder, settings.collection)
    store.upsert([make_chunk(*key, text) for key, text in TEXTS.items()])
    retriever = build_retriever(settings, embedder=fake_embedder)
    result = retriever.search("the third-party components origins to a response")
    assert result.mode == "bm25" and result.k == 2 and not result.rerank
    assert len(result.chunks) == 2
    assert retriever.search("pin fastapi", mode="vector", k=1).mode == "vector"  # per-call override
