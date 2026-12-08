"""Search an indexed folder: the filters pick the chunks searched, BM25 ranks them, and each hit carries
what traces it: its id, cite and status, its path, heading path, parent and kind.

The command line, `from ragnaroq import search` and the server all call `search`. A hit's text is the
chunk's whole `text`; BM25 reads each chunk's `embedding_text`, as `evaluate --chunking` does."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..chunkeval.bm25 import tokens
from .filters import Filters
from .folder import ServedFolder

if TYPE_CHECKING:
    from .embed import Embedder

MAX_K = 50
MAX_QUERY_CHARS = 2_000
RETRIEVERS = ("auto", "bm25", "vector", "hybrid")
# Whether auto means hybrid when a vector index for the embedding model is present: True only because hybrid
# ranked better than BM25 on the tuning set (references/results/2026-12-08-retrieval-tuning.md). The held-out
# set, scored once, may turn it off, never on.
HYBRID_DEFAULT: bool = True


@dataclass
class Hit:
    id: str
    text: str
    cite: str
    status: str
    path: str
    heading_path: str
    parent_id: str
    kind: str
    score: float
    ranks: dict[str, int | None]  # its place in each retriever's ranking, from 1; None for one not run


@dataclass
class SearchResult:
    """`retriever` is the one that ran. `note` says in one line what the search changed (a query cut to
    MAX_QUERY_CHARS), "" when nothing. `total` counts the chunks searched (those the filters let through),
    and `covered` those of them a vector index covers."""

    hits: list[Hit]
    retriever: str
    note: str
    covered: int
    total: int


def _hit(chunk: dict, score: float, ranks: dict[str, int | None]) -> Hit:
    metadata = chunk["metadata"]
    return Hit(
        id=chunk["id"],
        text=chunk["text"],
        cite=metadata["cite"],
        status=metadata["status"],
        path=metadata["path"],
        heading_path=metadata["heading_path"],
        parent_id=metadata["parent_id"],
        kind=metadata["kind"],
        score=score,
        ranks=ranks,
    )


def search(
    folder: ServedFolder | Path | str,
    query: str,
    k: int = 10,
    filters: Filters | None = None,
    retriever: str = "auto",
    embedder: "Embedder | None" = None,
) -> SearchResult:
    """The `k` (1 to MAX_K) chunks of `folder` that best match `query`, of those `filters` let through
    (by default the accepted and flagged ones). `retriever` is auto, bm25, vector or hybrid; auto is
    bm25, and vector and hybrid, which `embedder` is for, need ragnaroq[embed]. The query's whitespace is
    collapsed, a query with no word is an error, and one longer than MAX_QUERY_CHARS is cut to it, with a
    note. A chunk that holds no word of the query is no hit.

    `folder` is a loaded folder, kept by the caller so its BM25 is made once, or the path of one. A bad
    argument raises ValueError and a folder that is not indexed FolderNotIndexed, each in one line."""
    if retriever not in RETRIEVERS:
        raise ValueError(f"unknown retriever {retriever!r}; the retrievers are {', '.join(RETRIEVERS)}")
    if retriever in ("vector", "hybrid"):
        raise ValueError(f"the {retriever} retriever needs embeddings, from ragnaroq[embed]; use bm25")
    if not 1 <= k <= MAX_K:
        raise ValueError(f"k must be from 1 to {MAX_K}, not {k}")
    query = " ".join(query.split())
    if not tokens(query):
        raise ValueError("the query has no words")
    note = ""
    if len(query) > MAX_QUERY_CHARS:
        note = f"the query was cut to its first {MAX_QUERY_CHARS:,} characters, of {len(query):,}"
        query = query[:MAX_QUERY_CHARS]
    served = folder if isinstance(folder, ServedFolder) else ServedFolder.open(folder)
    filters = Filters() if filters is None else filters
    allowed = [place for place, chunk in enumerate(served.chunks) if filters.matches(chunk["metadata"])]
    ranked = served.bm25.top(query, k, allowed)
    hits = [
        _hit(served.chunks[place], score, {"bm25": rank, "vector": None})
        for rank, (place, score) in enumerate(ranked, start=1)
    ]
    return SearchResult(hits, "bm25", note, covered=0, total=len(allowed))
