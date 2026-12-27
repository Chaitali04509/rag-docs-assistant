"""Sentence-transformers embedder with batch encoding, normalized vectors and device selection."""

from __future__ import annotations

import logging
from functools import cached_property
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# BGE models retrieve better when short queries carry this instruction; passages do not.
BGE_QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    model_name: str

    @property
    def dimension(self) -> int: ...

    @property
    def max_seq_length(self) -> int: ...

    def count_tokens(self, text: str) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def select_device(preferred: str = "") -> str:
    """Use the preferred device if given, else CUDA, then Apple MPS, then CPU."""
    if preferred:
        return preferred
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class SentenceTransformerEmbedder:
    def __init__(
        self,
        model_name: str,
        device: str = "",
        batch_size: int = 32,
        query_instruction: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.device = select_device(device)
        self.batch_size = batch_size
        # None means "use the model's recommended instruction"; "" turns it off.
        if query_instruction is None:
            query_instruction = BGE_QUERY_INSTRUCTION if "bge" in model_name.lower() else ""
        self.query_instruction = query_instruction

    @cached_property
    def model(self) -> SentenceTransformer:
        # Imported here so modules that only chunk or query metadata stay fast to import.
        from sentence_transformers import SentenceTransformer

        logger.info("Loading %s on %s", self.model_name, self.device)
        return SentenceTransformer(self.model_name, device=self.device)

    @property
    def dimension(self) -> int:
        return int(self.model.get_embedding_dimension())

    @property
    def max_seq_length(self) -> int:
        return int(self.model.max_seq_length)

    def count_tokens(self, text: str) -> int:
        # Includes [CLS] and [SEP], which also count toward max_seq_length.
        # verbose=False silences the "longer than 512" warning: long candidates are
        # counted on purpose, to decide where to split.
        return len(self.model.tokenizer(text, truncation=False, verbose=False)["input_ids"])

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([self.query_instruction + text])[0]
