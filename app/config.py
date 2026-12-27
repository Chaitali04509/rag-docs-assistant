"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache

from pydantic import SecretStr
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
