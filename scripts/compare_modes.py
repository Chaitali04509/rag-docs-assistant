"""Compare retrieval modes on the seed questions (a smoke test, not an evaluation).

For each seed question and each mode (vector, bm25, hybrid, hybrid + rerank) print the
top 5 with scores, whether the expected source is present, and the top-1 score and gap.
Then search the top 20 for chunk-level answer evidence (Q4, Q5, Q9) and report its rank.
Finally repeat vector and hybrid with the BGE query instruction off.

Nothing here tunes a parameter: mode and reranker are chosen in Phase 6 on the frozen
evaluation set (D-020). Build the index first with `make ingest`.

Usage: uv run python scripts/compare_modes.py [--no-rerank]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.retrieval.factory import build_retriever  # noqa: E402
from app.retrieval.search import RetrievalResult, RetrievedChunk, Retriever  # noqa: E402
from scripts.inspect_index import (  # noqa: E402
    SEED_FILE,
    expected_hit,
    location,
    parse_seed_questions,
)

TOP_K = 5
EVIDENCE_DEPTH = 20


def _has(chunk: RetrievedChunk, *words: str) -> bool:
    text = chunk.text.lower()
    return all(w.lower() in text for w in words)


def _from(chunk: RetrievedChunk, path: str) -> bool:
    return chunk.metadata.get("source_path", "").endswith(path)


Check = Callable[[RetrievedChunk], bool]
# Question number (1-based, as in the owner's notes) -> named evidence checks.
EVIDENCE: dict[int, list[tuple[str, Check]]] = {
    4: [
        ("pwdlib/Argon2", lambda c: _has(c, "pwdlib") or _has(c, "argon2")),
        ("PyJWT", lambda c: _has(c, "pyjwt")),
        ("both in one chunk", lambda c: (_has(c, "pwdlib") or _has(c, "argon2"))
                                        and _has(c, "pyjwt")),  # fmt: skip
    ],
    5: [
        ("docker.md replication at cluster level",
         lambda c: _from(c, "deployment/docker.md") and _has(c, "cluster level", "replication")),
    ],
    9: [
        ("versions.md pin the fastapi version",
         lambda c: _from(c, "deployment/versions.md") and _has(c, '"pin" the version')),
        ("SP 800-218 PW.4.1", lambda c: "SP.800-218" in c.metadata.get("source_path", "")
                                        and _has(c, "pw.4.1")),  # fmt: skip
    ],
}  # fmt: skip

MODES: list[tuple[str, str, bool]] = [
    ("vector", "vector", False),
    ("bm25", "bm25", False),
    ("hybrid", "hybrid", False),
    ("hybrid+rerank", "hybrid", True),
]


def score_text(chunk: RetrievedChunk) -> str:
    parts = []
    for name, fmt in (("vector", ".3f"), ("bm25", ".2f"), ("rrf", ".4f"), ("rerank", ".2f")):
        if name in chunk.scores:
            rank = f"#{chunk.ranks[name]}" if name in chunk.ranks else ""
            parts.append(f"{name} {chunk.scores[name]:{fmt}}{rank}")
    return " ".join(parts)


def label(source_part: str) -> str:
    """Short name for one source: 'docker.md' or 'SP 800-218'."""
    md = re.search(r"[\w-]+\.md", source_part)
    return md.group(0) if md else " ".join(source_part.split()[1:3])


def presence(source: str, chunks: list[RetrievedChunk]) -> str:
    """Is each expected source present? Two-source questions report each part."""
    if source == "NONE":
        return "n/a (unanswerable)"
    parts = [p.strip() for p in source.split(" + ")]
    found = ["yes" if any(expected_hit(p, c) for c in chunks) else "NO" for p in parts]
    if len(parts) == 1:
        return found[0]
    names = [label(p) for p in parts]
    return ", ".join(f"{n} {f}" for n, f in zip(names, found, strict=True))


def evidence_rank(result: RetrievalResult, check: Check, store_get) -> str:
    """Rank of the first hit whose text (or a chunk collapsed into it) has the evidence."""
    collapsed_ids = [cid for c in result.chunks for cid in c.collapsed]
    collapsed_texts = store_get(collapsed_ids) if collapsed_ids else {}
    for rank, chunk in enumerate(result.chunks, start=1):
        if check(chunk):
            return str(rank)
        for cid in chunk.collapsed:
            text, meta = collapsed_texts[cid]
            if check(RetrievedChunk(cid, text, meta, 0)):
                return f"{rank} (collapsed: {cid})"
    return "not found"


def fmt_num(value: float | None, digits: int = 3) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-rerank", action="store_true", help="skip the cross-encoder")
    args = parser.parse_args()

    settings = get_settings()
    retriever: Retriever = build_retriever(settings)
    embedder = retriever.store.embedder
    questions = parse_seed_questions(SEED_FILE)
    modes = [m for m in MODES if not (args.no_rerank and m[2])]
    instruction = embedder.query_instruction
    print(f"Index: {retriever.store.count()} chunks | model {settings.embed_model}")
    print(f"Query instruction: {instruction!r}")
    print(f"k={TOP_K}, candidates={retriever.candidates}, rrf_k={retriever.rrf_k}, "
          f"rerank pool={retriever.rerank_candidates} ({settings.rerank_model})")  # fmt: skip
    print("Scores: vector = cosine similarity, bm25 = Okapi score, rrf = fused, rerank = "
          "cross-encoder logit; #n = rank in that method's list.\n")  # fmt: skip

    summary: dict[tuple[str, str], list[str]] = {}

    def run(label: str, mode: str, rerank: bool, verbose: bool) -> None:
        for n, (category, question, source) in enumerate(questions, start=1):
            # One deep search: its first TOP_K hits are exactly what k=TOP_K returns.
            deep = retriever.search(question, k=EVIDENCE_DEPTH, mode=mode, rerank=rerank)
            top = deep.chunks[:TOP_K]
            result = replace(
                deep,
                chunks=top,
                k=TOP_K,
                top1_score=top[0].score if top else None,
                top1_gap=top[0].score - top[1].score if len(top) > 1 else None,
            )
            expect = presence(source, result.chunks)
            row = summary.setdefault((label, f"Q{n}"), [])
            row += [expect, fmt_num(result.top1_score), fmt_num(result.top1_gap)]
            if verbose:
                print(f"  Q{n} [{category}] expected source in top {TOP_K}: {expect} | "
                      f"top1 {fmt_num(result.top1_score)} gap {fmt_num(result.top1_gap)} | "
                      f"{result.latency_ms:.0f} ms")  # fmt: skip
                for rank, c in enumerate(result.chunks, start=1):
                    mark = "*" if source != "NONE" and expected_hit(source, c) else " "
                    note = f"  [collapsed {', '.join(c.collapsed)}]" if c.collapsed else ""
                    print(f"   {mark}{rank}. {location(c.metadata)}  ({score_text(c)}){note}")
            if n in EVIDENCE:
                for name, check in EVIDENCE[n]:
                    rank = evidence_rank(deep, check, retriever.store.get)
                    row.append(f"{name}: {rank.split(' (')[0]}{'c' if '(' in rank else ''}")
                    if verbose:
                        print(f"      evidence in top {EVIDENCE_DEPTH} - {name}: rank {rank}")

    for label, mode, rerank in modes:
        print(f"=== {label} ===")
        run(label, mode, rerank, verbose=True)
        print()

    embedder.query_instruction = ""
    print("=== Query instruction OFF (vector and hybrid; bm25 does not use embeddings) ===")
    for label, mode, rerank in modes:
        if mode != "bm25" and not rerank:
            run(f"{label} (no instr)", mode, rerank, verbose=False)
    embedder.query_instruction = instruction

    print(f"\n{'question':<9}{'mode':<20}{'expected source in top 5':<36}{'top1':>7}{'gap':>7}"
          "  evidence rank in top 20 (c = via a collapsed neighbour)")  # fmt: skip
    for (label, q), row in sorted(summary.items(), key=lambda kv: int(kv[0][1][1:])):
        expect, top1, gap, *evidence = row
        print(f"{q:<9}{label:<20}{expect:<36}{top1:>7}{gap:>7}  {'; '.join(evidence)}")


if __name__ == "__main__":
    main()
