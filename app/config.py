"""Application settings, read from environment variables or a local .env file."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Secrets default to empty so the app and tests start without a .env file.
    anthropic_api_key: SecretStr = SecretStr("")
    api_key: SecretStr = SecretStr("")

    llm_model: str = "claude-haiku-5-5"
    embed_model: str = "BAAI/bge-small-en-v1.5"
    chroma_dir: str = "data/index/chroma"
    index_dir: str = "data/index"
    corpus_manifest: str = "scripts/corpus_manifest.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
