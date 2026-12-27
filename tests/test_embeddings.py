"""The BGE query instruction goes on queries only, never on documents."""

import numpy as np

from app.retrieval.embeddings import BGE_QUERY_INSTRUCTION, SentenceTransformerEmbedder


class RecordingModel:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def encode(self, texts, **kwargs):
        self.seen.extend(texts)
        return np.ones((len(texts), 3)) / np.sqrt(3)


def embedder(instruction: str | None) -> tuple[SentenceTransformerEmbedder, RecordingModel]:
    e = SentenceTransformerEmbedder("BAAI/bge-small-en-v1.5", device="cpu",
                                    query_instruction=instruction)  # fmt: skip
    model = RecordingModel()
    e.__dict__["model"] = model  # skip loading the real model
    return e, model


def test_instruction_is_added_to_queries_only() -> None:
    e, model = embedder(None)  # None = model default
    e.embed_documents(["a chunk"])
    e.embed_query("a question")
    assert model.seen == ["a chunk", BGE_QUERY_INSTRUCTION + "a question"]


def test_empty_instruction_turns_it_off() -> None:
    e, model = embedder("")
    e.embed_query("a question")
    assert model.seen == ["a question"]
