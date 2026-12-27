"""Optional cross-encoder reranker."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    """ms-marco-MiniLM-L-6-v2 accepts 512 tokens per (query, chunk) pair. Chunks are at
    most 450 tokens, so queries up to about 60 tokens are scored without truncation."""

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        self.model_name = model_name
        self.device = device

    @cached_property
    def model(self) -> CrossEncoder:
        from sentence_transformers import CrossEncoder

        return CrossEncoder(self.model_name, device=self.device)

    @property
    def max_length(self) -> int:
        return int(self.model.max_seq_length)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self.model.predict([(query, t) for t in texts])]
