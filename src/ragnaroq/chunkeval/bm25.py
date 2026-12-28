"""Keyword search (BM25) over a list of texts, used to rank chunks against a question.

The formula is here alone. `BM25` holds the texts' counts in memory; `keyword.py` keeps the same counts on disk
and ranks with the same functions, so both give the same scores, to the bit."""

import heapq
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence

from ..footnotes import apart

K1, B = 1.2, 0.75
# How `tokens` splits a text. Raise it when that changes: a keyword index of another version is not used.
TOKENS_VERSION = "2"


def tokens(text: str) -> list[str]:
    """The words of a text, in lower case. A raised digit is no part of one: "2024⁴" is found as 2024 and as 4,
    and "council⁴" as council."""
    return re.findall(r"\w+", apart(text).lower())


def idf(docs: int, holding: int) -> float:
    """What a word that `holding` of the `docs` texts hold is worth: the rarer, the more."""
    return math.log(1 + (docs - holding + 0.5) / (holding + 0.5))


def norms(lengths: Sequence[int], b: float = B) -> list[float]:
    """How long each text is against the average, from the number of words of each."""
    average = sum(lengths) / len(lengths) if lengths else 0.0
    return [1 - b + b * (length / average if average else 0.0) for length in lengths]


def weight(tf: int, idf: float, norm: float, k1: float = K1) -> float:
    """What one query word adds to the score of a text that holds it `tf` times."""
    return idf * tf * (k1 + 1) / (tf + k1 * norm)


Weights = Callable[[str], Iterable[tuple[int, float]]]


def _scored(query: str, weights: Weights, allowed: Sequence[int] | None) -> list[tuple[float, int]]:
    """Each text that scores above 0, of those in `allowed` (all when None), as (its score below zero, index), so
    that the lowest is the best. `weights` gives the texts that hold a word, each with what the word adds to its
    score. It is asked once for each word, however often the query repeats it; the weights are added in the order
    of the query's words."""
    known: dict[str, list[tuple[int, float]]] = {}
    totals: dict[int, float] = {}
    for word in tokens(query):
        if word not in known:
            known[word] = list(weights(word))
        for index, added in known[word]:
            totals[index] = totals.get(index, 0.0) + added
    kept = None if allowed is None else set(allowed)
    return [
        (-total, index) for index, total in totals.items() if total > 0 and (kept is None or index in kept)
    ]


def best(
    query: str, k: int, weights: Weights, allowed: Sequence[int] | None = None
) -> list[tuple[int, float]]:
    """The `k` best texts of `allowed` (all when None) that score above 0 (`_scored`), as (index, score): the
    highest score first, and the lower index first among equal scores."""
    return [(index, -below) for below, index in heapq.nsmallest(k, _scored(query, weights, allowed))]


def in_turn(
    query: str, weights: Weights, allowed: Sequence[int] | None = None
) -> Iterator[tuple[int, float]]:
    """What `best` gives with no limit, put in order only as far as it is read. Every text is scored at once."""
    scored = _scored(query, weights, allowed)
    heapq.heapify(scored)

    def walk() -> Iterator[tuple[int, float]]:
        while scored:
            below, index = heapq.heappop(scored)
            yield index, -below

    return walk()


class BM25:
    def __init__(self, docs: list[str], k1: float = K1, b: float = B):
        self.k1 = k1
        self.b = b
        self.counts = [Counter(tokens(doc)) for doc in docs]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.norms = norms(self.lengths, b)
        self.postings: dict[str, list[tuple[int, int]]] = {}  # term -> (index, tf) of each doc holding it
        for index, c in enumerate(self.counts):
            for term, tf in c.items():
                self.postings.setdefault(term, []).append((index, tf))
        self.idf = {term: idf(len(docs), len(held)) for term, held in self.postings.items()}

    def _weight(self, term: str, tf: int, index: int) -> float:
        """What one query word `term` adds to the score of doc `index`, which holds it `tf` times."""
        return weight(tf, self.idf[term], self.norms[index], self.k1)

    def score(self, index: int, query: list[str]) -> float:
        counts = self.counts[index]
        total = 0.0
        for term in query:
            tf = counts.get(term, 0)
            if tf:
                total += self._weight(term, tf, index)
        return total

    def rank(self, query: str) -> list[int]:
        words = tokens(query)
        scores = [self.score(i, words) for i in range(len(self.counts))]
        return sorted(range(len(scores)), key=lambda i: (-scores[i], i))

    def top(self, query: str, k: int, allowed: Sequence[int] | None = None) -> list[tuple[int, float]]:
        """What `best` gives: only the docs holding a word of the query are scored, through `postings`, and each
        score is the one `score` gives, to the bit: it adds the same weights in the same order."""
        return best(query, k, self._weights, allowed)

    def walk(self, query: str, allowed: Sequence[int] | None = None) -> Iterator[tuple[int, float]]:
        """What `top` gives with no limit, in order as far as it is read (`in_turn`)."""
        return in_turn(query, self._weights, allowed)

    def _weights(self, term: str) -> Iterable[tuple[int, float]]:
        return ((index, self._weight(term, tf, index)) for index, tf in self.postings.get(term, ()))
