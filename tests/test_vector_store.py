from pathlib import Path

import pytest

from app.ingest.chunking import Chunk
from app.retrieval.vector_store import EmbeddingModelMismatch, VectorStore


def make_chunk(i: int, doc_id: str, text: str, page: int | None = None) -> Chunk:
    return Chunk(
        chunk_id=f"{doc_id}-{i:04d}", doc_id=doc_id, source_path=f"raw/{doc_id}.md",
        file_type="pdf" if page else "md", title=f"Title {doc_id}", section=f"S{i}",
        section_end=None, section_path=(f"Title {doc_id}", f"S{i}"), page=page,
        page_end=page, url=None, content_hash="h", cleaning_version=2, chunk_index=i,
        text=text, body=text, token_count=len(text.split()) + 2,
    )  # fmt: skip


@pytest.fixture
def store(tmp_path: Path, fake_embedder) -> VectorStore:
    s = VectorStore(tmp_path / "chroma", fake_embedder)
    s.upsert(
        [
            make_chunk(0, "a", "pin the fastapi version in requirements"),
            make_chunk(1, "a", "background tasks run after the response"),
            make_chunk(0, "b", "govern map measure manage functions", page=25),
        ]
    )
    return s


def test_query_returns_k_results_best_first_with_metadata(store: VectorStore) -> None:
    results = store.query("govern map measure manage", k=2)

    assert len(results) == 2
    assert results[0].chunk_id == "b-0000"
    assert results[0].score > results[1].score
    meta = results[0].metadata
    assert meta["page"] == 25 and meta["doc_id"] == "b" and meta["cleaning_version"] == 2
    assert meta["section_path"] == "Title b > S0"
    assert "url" not in meta and "section_end" not in meta  # None values are dropped


def test_empty_query_and_k_larger_than_index(store: VectorStore) -> None:
    assert store.query("   ", k=3) == []
    assert len(store.query("anything", k=50)) == 3


def test_upsert_by_id_does_not_duplicate(store: VectorStore) -> None:
    store.upsert([make_chunk(0, "b", "replaced text", page=25)])
    assert store.count() == 3
    assert store.query("replaced text", k=1)[0].text == "replaced text"


def test_delete_document_removes_only_its_chunks(store: VectorStore) -> None:
    assert store.delete_document("a") == 2
    assert store.count() == 1 and store.count_document("a") == 0
    assert store.delete_document("a") == 0


def test_reset_and_model_mismatch(store: VectorStore, tmp_path: Path, fake_embedder) -> None:
    store.reset()
    assert store.count() == 0

    class OtherModel(type(fake_embedder)):
        model_name = "another-model"

    with pytest.raises(EmbeddingModelMismatch, match="--mode full"):
        VectorStore(tmp_path / "chroma", OtherModel())
