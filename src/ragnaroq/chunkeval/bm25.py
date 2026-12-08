"""Keyword search (BM25) over a list of texts, used to rank chunks against a question."""

import heapq
import math
import re
from collections import Counter
from collections.abc import Sequence


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.counts = [Counter(tokens(doc)) for doc in docs]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / len(docs) if docs else 0.0
        self.norms = [1 - b + b * (length / self.average if self.average else 0.0) for length in self.lengths]
        frequency: Counter[str] = Counter()
        for c in self.counts:
            frequency.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in frequency.items()}
        self.postings: dict[str, list[tuple[int, int]]] = {}  # term -> (index, tf) of each doc holding it
        for index, c in enumerate(self.counts):
            for term, tf in c.items():
                self.postings.setdefault(term, []).append((index, tf))

    def _weight(self, term: str, tf: int, index: int) -> float:
        """What one query word `term` adds to the score of doc `index`, which holds it `tf` times."""
        return self.idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * self.norms[index])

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
        """The `k` best docs that score above 0, of those in `allowed` (all when None), as (index, score):
        the highest score first, and the lower index first among equal scores. Only the docs holding a word
        of the query are scored, through `postings`, and each score is the one `score` gives, to the bit:
        it adds the same weights in the same order. A word's weights are worked out once, however often
        the query repeats it."""
        totals = [0.0] * len(self.counts)
        weights: dict[str, list[tuple[int, float]]] = {}
        for term in tokens(query):
            if term not in weights:
                weights[term] = [(i, self._weight(term, tf, i)) for i, tf in self.postings.get(term, ())]
            for index, weight in weights[term]:
                totals[index] += weight
        kept = None if allowed is None else set(allowed)
        scored = (
            (index, total)
            for index, total in enumerate(totals)
            if total > 0 and (kept is None or index in kept)
        )
        return heapq.nsmallest(k, scored, key=lambda pair: (-pair[1], pair[0]))
