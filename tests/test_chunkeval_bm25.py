"""BM25's top k through its postings: the same scores and order as `rank`, over any subset of the docs."""

import itertools
import random
from pathlib import Path

from ragnaroq import Config
from ragnaroq.chunkeval import run_chunking
from ragnaroq.chunkeval.bm25 import BM25, tokens

ROOT = Path(__file__).parent.parent
GENERATED = ROOT / "references" / "chunking" / "generated"
WORDS = "tax year return due section proviso april income rent lease the a of to 10 ₹ कर वर्ष".split()


def texts(seed: int, count: int = 60) -> list[str]:
    pick = random.Random(seed)
    return [" ".join(pick.choices(WORDS, k=pick.randint(0, 30))) for _ in range(count)]


def expected(bm25: BM25, query: str) -> list[tuple[int, float]]:
    """`rank`'s order, with `score`'s scores, of the docs that score above 0."""
    scored = [(index, bm25.score(index, tokens(query))) for index in bm25.rank(query)]
    return [(index, score) for index, score in scored if score > 0]


def test_top_equals_rank_order_and_scores():
    queries = ["tax", "tax year", "the rent of the lease", "proviso proviso section", "कर वर्ष 10", "missing"]
    for seed in range(5):
        docs = texts(seed)
        bm25 = BM25(docs)
        for query in queries:
            whole = expected(bm25, query)
            assert bm25.top(query, len(docs)) == whole  # the scores equal to the bit, not only close
            assert bm25.top(query, 3) == whole[:3]
            assert all(score > 0 for _, score in whole)
    same = BM25(["tax", "tax", "rent", "tax"])  # equal scores: the lower index first
    assert [index for index, _ in same.top("tax", 3)] == [0, 1, 3]
    assert BM25(["tax"]).top("", 5) == [] and BM25([]).top("tax", 5) == []
    assert BM25(["tax"]).top("tax", 0) == []


def test_top_respects_allowed():
    docs = texts(7)
    bm25 = BM25(docs)
    allowed = [index for index in range(len(docs)) if index % 3]
    for query in ("tax year", "the lease", "कर"):
        whole = bm25.top(query, len(docs))
        kept = [(index, score) for index, score in whole if index in allowed]
        assert kept  # the test means something: some docs are kept and some are not
        assert len(kept) < len(whole)
        assert bm25.top(query, len(docs), allowed) == kept
        assert bm25.top(query, 2, allowed) == kept[:2]  # k counts the allowed docs only
        assert bm25.top(query, len(docs), tuple(allowed)) == kept
        assert bm25.top(query, len(docs), []) == []


def test_walk_gives_what_top_gives_as_far_as_it_is_read():
    for seed in range(5):
        docs = texts(seed)
        bm25 = BM25(docs)
        allowed = random.Random(seed).sample(range(len(docs)), 25)
        for query in ("tax", "the rent of the lease", "tax tax year", "missing", ""):
            for some in (None, allowed, []):
                whole = bm25.top(query, len(docs), some)
                assert list(bm25.walk(query, some)) == whole  # the scores equal to the bit
                assert list(itertools.islice(bm25.walk(query, some), 3)) == whole[:3]
    same = BM25(["tax year", "year tax", "rent", "tax year"])  # equal scores: the lower index first
    assert [index for index, _ in same.walk("tax")] == [0, 1, 3]


def test_generated_set_still_scores_0_830():
    report = run_chunking(GENERATED, GENERATED / "../generated.questions.jsonl", Config())
    assert round(report.scores["0.4"].mrr, 3) == 0.830
