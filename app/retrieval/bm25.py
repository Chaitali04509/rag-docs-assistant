"""BM25 keyword search over chunk texts, with the tokenized corpus cached on disk."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

# A token is a run of letters/digits, optionally joined by '.', '_' or '-' into one
# identifier: allow_credentials, response_model_exclude, PW.4.1, 800-218.
TOKEN = re.compile(r"[^\W_]+(?:[._-][^\W_]+)*")
PARTS = re.compile(r"[._-]")


def tokenize(text: str) -> list[str]:
    """Lowercase tokens; identifiers are kept whole and their parts are added too.

    'PW.4.1' -> ['pw.4.1', 'pw', '4', '1', 'pw.4'], so a query for 'PW.4' or 'pw'
    still matches. Dotted prefixes are added for IDs with three or more parts.
    """
    tokens: list[str] = []
    for token in TOKEN.findall(text.lower()):
        tokens.append(token)
        if not PARTS.search(token):
            continue
        tokens.extend(p for p in PARTS.split(token) if p)
        dotted = token.split(".")
        tokens.extend(".".join(dotted[:i]) for i in range(2, len(dotted)))
    return tokens


class LuceneBM25(BM25Okapi):
    """BM25Okapi with Lucene's idf: log(1 + (N - n + 0.5) / (n + 0.5)).

    Plain BM25Okapi gives terms found in more than half the chunks a floor of
    0.25 x the mean idf, so 'the' (663 of 689 chunks) outweighed 'ai' (182). Lucene's
    idf is always positive and falls as a term gets more common (D-022).
    """

    def _calc_idf(self, nd: dict[str, int]) -> None:
        n_docs = self.corpus_size
        self.idf = {w: math.log(1 + (n_docs - n + 0.5) / (n + 0.5)) for w, n in nd.items()}
        self.average_idf = sum(self.idf.values()) / len(self.idf)


def fingerprint(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


class BM25Index:
    def __init__(self, ids: list[str], tokens: list[list[str]]) -> None:
        self.ids = ids
        self.tokens = tokens
        self.fingerprint = fingerprint(ids)
        # rank_bm25 cannot handle an empty corpus.
        self._bm25 = LuceneBM25(tokens) if ids else None

    @classmethod
    def from_texts(cls, ids: list[str], texts: list[str]) -> BM25Index:
        return cls(ids, [tokenize(t) for t in texts])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"fingerprint": self.fingerprint, "ids": self.ids, "tokens": self.tokens}
        path.write_text(json.dumps(payload))

    @classmethod
    def load(cls, path: Path) -> BM25Index | None:
        if not path.exists():
            return None
        raw = json.loads(path.read_text())
        return cls(raw["ids"], raw["tokens"])

    def search(self, query: str, n: int) -> list[tuple[str, float]]:
        """Top n (chunk_id, score) pairs with a positive score, best first."""
        terms = tokenize(query)
        if not terms or self._bm25 is None:
            return []
        scores = self._bm25.get_scores(terms)
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], self.ids[i]))
        return [(self.ids[i], float(scores[i])) for i in order[:n] if scores[i] > 0]
