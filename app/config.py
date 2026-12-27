"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ingest.chunking import ChunkingConfig


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Secrets default to empty so the app and tests start without a .env file.
    anthropic_api_key: SecretStr = SecretStr("")
    api_key: SecretStr = SecretStr("")

    llm_model: str = "claude-haiku-5-5"
    embed_model: str = "BAAI/bge-small-en-v1.5"
    chroma_dir: str = "data/index/chroma"
    index_dir: str = "data/index"
    collection: str = "chunks"

    # Embedding: device "" picks CUDA, then MPS, then CPU.
    embed_device: str = ""
    embed_batch_size: int = 32
    # Prepended to queries only, never to chunks, so changing it needs no reindex.
    # Set EMBED_QUERY_INSTRUCTION="" to turn it off. See D-019.
    embed_query_instruction: str = "Represent this sentence for searching relevant passages: "

    # Retrieval. Provisional defaults; the final mode and reranker choice is made in
    # Phase 6 on the frozen evaluation set (D-020).
    retrieval_mode: Literal["vector", "bm25", "hybrid"] = "hybrid"
    top_k: int = 5
    retrieval_candidates: int = 20  # depth of each ranked list before fusion
    rrf_k: int = 60
    rerank: bool = False
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 20
    bm25_path: str = "data/index/bm25.json"
    # Hits sharing more than this fraction of tokens (or identical) count as duplicates (D-023).
    dedupe_overlap: float = Field(0.9, gt=0, le=1)

    # Chunk sizes in model tokens (BAAI/bge-small-en-v1.5 accepts at most 512). See D-013.
    chunk_max_tokens: int = 400
    chunk_cap_tokens: int = 450
    chunk_min_tokens: int = 150
    chunk_overlap_tokens: int = 50
    corpus_manifest: str = "scripts/corpus_manifest.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def chunking_config(settings: Settings) -> ChunkingConfig:
    return ChunkingConfig(
        max_tokens=settings.chunk_max_tokens,
        cap_tokens=settings.chunk_cap_tokens,
        min_tokens=settings.chunk_min_tokens,
        overlap_tokens=settings.chunk_overlap_tokens,
    )
