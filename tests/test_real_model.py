"""Checks against the real embedding model. Marked slow: they download about 130 MB.

Run with: make test-slow
"""

from pathlib import Path

import pytest

from app.config import Settings, chunking_config
from app.ingest.chunking import chunk_document
from app.ingest.loaders import load_file

pytestmark = pytest.mark.slow

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def embedder():
    from app.retrieval.embeddings import SentenceTransformerEmbedder

    return SentenceTransformerEmbedder(Settings(_env_file=None).embed_model, device="cpu")


def test_model_limits_match_the_chunking_config(embedder) -> None:
    settings = Settings(_env_file=None)
    assert embedder.max_seq_length == 512
    assert embedder.dimension == 384
    assert settings.chunk_cap_tokens < embedder.max_seq_length


def test_no_chunk_exceeds_the_cap_or_model_limit(embedder) -> None:
    config = chunking_config(Settings(_env_file=None))
    paths = [FIXTURES / "markup.md", *sorted((FIXTURES / "corpus").rglob("*.*"))]
    chunks = []
    for path in paths:
        docs = load_file(path, path.name)
        chunks += chunk_document(docs, embedder.count_tokens, config, cleaning_version=2)
    assert chunks
    for c in chunks:
        assert embedder.count_tokens(c.text) == c.token_count
        assert c.token_count <= config.cap_tokens <= embedder.max_seq_length


def test_embeddings_are_normalized_and_rank_sensibly(embedder) -> None:
    docs = ["Pin the FastAPI version in your requirements file.", "Bananas are yellow."]
    vectors = embedder.embed_documents(docs)
    assert all(abs(sum(v * v for v in vec) - 1.0) < 1e-4 for vec in vectors)
    query = embedder.embed_query("how do I pin fastapi")
    scores = [sum(q * d for q, d in zip(query, vec, strict=True)) for vec in vectors]
    assert scores[0] > scores[1]


def test_reranker_fits_our_chunks_and_ranks_sensibly() -> None:
    from app.retrieval.rerank import CrossEncoderReranker

    settings = Settings(_env_file=None)
    reranker = CrossEncoderReranker(settings.rerank_model, device="cpu")
    # A 450-token chunk plus a question must fit the reranker without truncation.
    assert reranker.max_length >= settings.chunk_cap_tokens + 40
    scores = reranker.score(
        "how do I run code after returning a response",
        ["Background tasks run after returning a response.", "Bananas are yellow."],
    )
    assert scores[0] > scores[1]
