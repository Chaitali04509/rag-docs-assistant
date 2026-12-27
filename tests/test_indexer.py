"""The Phase 1 hook: a changed or removed file loses its old chunks before new ones are added."""

from pathlib import Path

import pytest

from app.ingest import pipeline
from app.ingest.chunking import ChunkingConfig
from app.ingest.indexer import Indexer
from app.ingest.models import make_doc_id
from app.ingest.pipeline import Mode, Status, run_ingest
from app.ingest.registry import Registry
from app.retrieval.vector_store import VectorStore

CFG = ChunkingConfig(max_tokens=60, cap_tokens=70, min_tokens=20, overlap_tokens=10)


@pytest.fixture
def setup(corpus: Path, tmp_path: Path, fake_embedder):
    store = VectorStore(tmp_path / "chroma", fake_embedder)
    indexer = Indexer(store, CFG)
    registry_path = tmp_path / "index/documents.json"

    def run(mode: Mode = Mode.INCREMENTAL):
        registry = Registry.load(registry_path)
        report = run_ingest(corpus, registry, mode, on_remove=indexer.remove,
                            on_documents=indexer.index)  # fmt: skip
        return report, registry

    return corpus, store, run


def ids(store: VectorStore, doc_id: str | None = None) -> set[str]:
    where = {"doc_id": doc_id} if doc_id else None
    return set(store.collection.get(where=where, include=[])["ids"])


def test_first_run_indexes_every_file(setup) -> None:
    _, store, run = setup
    _, registry = run()
    assert store.count() == sum(e.chunks for e in registry.entries.values()) > 0
    assert all(e.chunks > 0 for e in registry.entries.values())


def test_unchanged_run_leaves_the_index_alone(setup) -> None:
    _, store, run = setup
    run()
    before = ids(store)
    report, _ = run()
    assert report.count(Status.UNCHANGED) == 4
    assert ids(store) == before


def test_changed_file_replaces_its_chunks_only(setup) -> None:
    corpus, store, run = setup
    run()
    notes = make_doc_id("raw/notes.txt")
    old_notes, others = ids(store, notes), ids(store) - ids(store, notes)

    (corpus / "notes.txt").write_text("Completely new notes about rate limiting.\n")
    report, registry = run()

    assert report.statuses["raw/notes.txt"] == Status.CHANGED
    new_notes = ids(store, notes)
    assert new_notes and not (new_notes & old_notes)  # old chunks deleted first
    assert ids(store) - new_notes == others  # other files untouched
    assert store.count() == sum(e.chunks for e in registry.entries.values())
    assert "rate limiting" in store.query("rate limiting", k=1)[0].text


def test_removed_file_loses_its_chunks(setup) -> None:
    corpus, store, run = setup
    run()
    (corpus / "docs/page.html").unlink()
    run()
    assert ids(store, make_doc_id("raw/docs/page.html")) == set()


def test_new_cleaning_version_reindexes_without_duplicates(
    setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, store, run = setup
    run()
    count = store.count()
    monkeypatch.setattr(pipeline, "CLEANING_VERSION", 99)
    report, _ = run()
    assert report.count(Status.REPROCESSED) == 4
    assert store.count() == count


def test_failed_indexing_is_retried_next_run(setup, monkeypatch: pytest.MonkeyPatch) -> None:
    _, store, run = setup
    original = store.upsert

    def flaky(chunks):
        if chunks and chunks[0].source_path == "raw/notes.txt":
            raise RuntimeError("embedding service down")
        original(chunks)

    monkeypatch.setattr(store, "upsert", flaky)
    report, registry = run()
    assert report.statuses["raw/notes.txt"] == Status.FAILED
    assert "raw/notes.txt" not in registry.entries

    monkeypatch.setattr(store, "upsert", original)
    report, registry = run()
    assert report.statuses["raw/notes.txt"] == Status.NEW
    assert registry.entries["raw/notes.txt"].chunks > 0


def test_indexer_rejects_cap_above_model_limit(tmp_path: Path, fake_embedder) -> None:
    store = VectorStore(tmp_path / "chroma", fake_embedder)
    with pytest.raises(ValueError, match="model limit"):
        Indexer(store, ChunkingConfig(max_tokens=500, cap_tokens=600))
