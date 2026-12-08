"""Reciprocal rank fusion: several rankings of the same items made into one, by rank alone, so the scores of
the retrievers that made them (BM25's and a cosine) never need to be put on one scale."""

import math
from collections.abc import Sequence

# The k of 1 / (k + rank): the larger it is, the less a first place counts above a tenth. The best of 20,
# 60 and 100 for the default embedding model on the tuning set, as
# references/results/2026-12-08-retrieval-tuning.md reports.
RRF_K = 20


def rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]:
    """Every item of `rankings` (each lists items best first, an item at most once), best first. An item
    scores the sum, over the rankings, of 1 / (k + its rank there), counting ranks from 1; a ranking that
    lacks it adds 0. Equal scores keep the first ranking's order, the items it lacks after those it holds,
    and then the lower item first. The sum is exact before it is rounded (math.fsum), so sums that are
    equal tie, in whatever order the rankings add to them."""
    parts: dict[int, list[float]] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            parts.setdefault(item, []).append(1 / (k + rank))
    scores = {item: math.fsum(shares) for item, shares in parts.items()}
    first = {item: place for place, item in enumerate(rankings[0])} if rankings else {}
    return sorted(scores, key=lambda item: (-scores[item], first.get(item, len(first)), item))
