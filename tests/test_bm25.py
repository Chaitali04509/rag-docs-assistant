from pathlib import Path

from app.retrieval.bm25 import BM25Index, tokenize


def test_identifiers_stay_whole_and_add_their_parts() -> None:
    assert tokenize("Set allow_credentials=True") == [
        "set", "allow_credentials", "allow", "credentials", "true",
    ]  # fmt: skip
    assert tokenize("response_model_exclude") == [
        "response_model_exclude", "response", "model", "exclude",
    ]  # fmt: skip
    assert tokenize("See PW.4.1 in SP 800-218.") == [
        "see", "pw.4.1", "pw", "4", "1", "pw.4", "in", "sp", "800-218", "800", "218",
    ]  # fmt: skip


def test_punctuation_and_case_are_dropped() -> None:
    assert tokenize("Use `CORSMiddleware`, (really)!") == ["use", "corsmiddleware", "really"]
    assert tokenize("end of sentence. Next") == ["end", "of", "sentence", "next"]
    assert tokenize("   ") == []


def corpus() -> BM25Index:
    return BM25Index.from_texts(
        ["a", "b", "c", "d"],
        [
            "Set allow_credentials to True for cookies.",
            "PW.4.1: acquire well-secured components. PW.4.4: verify them.",
            "Background tasks run after the response is returned.",
            "Pin your fastapi version to a known release.",
        ],
    )


def test_search_matches_identifiers_and_their_parts() -> None:
    index = corpus()
    assert index.search("allow_credentials", 2)[0][0] == "a"
    assert index.search("PW.4", 2)[0][0] == "b"  # dotted prefix of PW.4.1 / PW.4.4
    assert index.search("credentials", 2)[0][0] == "a"  # part of the identifier


def test_search_returns_only_positive_scores_best_first() -> None:
    results = corpus().search("background tasks response", 10)
    assert results[0][0] == "c"
    assert all(score > 0 for _, score in results)
    assert [s for _, s in results] == sorted((s for _, s in results), reverse=True)
    assert corpus().search("zebra", 5) == []
    assert corpus().search("", 5) == []


def test_empty_index_and_round_trip(tmp_path: Path) -> None:
    assert BM25Index([], []).search("anything", 5) == []
    index = corpus()
    index.save(tmp_path / "bm25.json")
    loaded = BM25Index.load(tmp_path / "bm25.json")
    assert loaded is not None and loaded.fingerprint == index.fingerprint
    assert loaded.search("pin fastapi", 1) == index.search("pin fastapi", 1)
    assert BM25Index.load(tmp_path / "missing.json") is None


def test_idf_falls_as_terms_get_more_common() -> None:
    # 'a' is in 9 of 10 chunks, 'b' in 4, 'c' in 1. A term in most chunks must never
    # outweigh a rarer one (plain BM25Okapi floors 'a' at 0.25 x mean idf, above 'b').
    texts = [f"a filler{i}" for i in range(5)] + [f"a b filler{i}" for i in range(5, 9)]
    texts.append("b c")
    index = BM25Index.from_texts([str(i) for i in range(10)], texts)
    idf = index._bm25.idf
    assert 0 < idf["a"] < idf["b"] < idf["c"]
    # Equal-length chunks: matching only the rarer term must score higher.
    scores = dict(index.search("a b", 10))
    assert scores["5"] > scores["0"]  # 'a b' beats 'a' alone
