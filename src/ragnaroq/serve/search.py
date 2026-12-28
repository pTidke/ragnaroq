"""Search an indexed folder: the filters pick the chunks searched, BM25 ranks them, and where the folder has
a vector index of the embedding model, the cosines of their vectors with the query's rank them too, and the
two rankings are fused by reciprocal rank fusion. Each hit carries what traces it: its id, cite and status,
its path, heading path, parent and kind.

A text that stands in several of the chunks searched under the same headings, as in copies of a file, is one hit:
the one that ranks best, and its `also_at` names the others.

The command line, `from ragnaroq import search` and the server all call `search`. A hit's text is the
chunk's whole `text`; BM25 and the embedding model read each chunk's `embedding_text`, as
`evaluate --chunking` does. A vector is used for a chunk only while its row in the index was made from the
chunk's `embedding_text` as it now is, so a search never mixes new chunks with the vectors of old ones."""

import math
import threading
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..chunkeval.bm25 import tokens
from ..keyword import Place
from ..ocr import EngineUnavailable
from .embed import CANDIDATES, DEFAULT, LocalEmbedder, candidate_keys, default_folder, embed_flags
from .filters import Filters
from .folder import ServedFolder, index_command
from .fusion import RRF_K, rrf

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
    score: float  # BM25's score, the cosine of the vectors, or the fused score, as the retriever gives it
    ranks: dict[str, int | None]  # its place in each retriever's ranking, from 1; None where it has none
    # The other chunks searched with this text under the same headings, in the folder's order, whether they rank or
    # not. Each counts in the rankings.
    also_at: list[Place] = field(default_factory=list)


@dataclass
class SearchResult:
    """`retriever` is the one that ran. `note` says in one line what the search changed (a query cut to
    MAX_QUERY_CHARS), why auto chose the retriever it ran, and how many chunks the vectors ranked when they
    did not rank them all; "" when there is nothing to say. `total` counts the chunks searched (those the
    filters let through), and `covered` those of them the vectors ranked: 0 when bm25 ran."""

    hits: list[Hit]
    retriever: str
    note: str
    covered: int
    total: int


Ranked = tuple[int, float, dict[str, int | None]]  # a chunk's place, its score and its `Hit.ranks`


def _hits(
    served: ServedFolder, ranked: Iterable[Ranked], k: int, allowed: Sequence[int], all_copies: bool
) -> list[Hit]:
    """The first `k` hits of `ranked`, best first: of the chunks that say the same only the first, with the others
    of `allowed` in its `also_at`, or with `all_copies` each chunk."""
    hits: list[Hit] = []
    searched, told = set(allowed), set()
    for place, score, ranks in ranked:
        if place in told:
            continue
        hit = _hit(served.row(place), score, ranks)
        if not all_copies:
            same = served.same(place)
            told.update(same)
            hit.also_at = [found for other, found in same.items() if other != place and other in searched]
        hits.append(hit)
        if len(hits) == k:
            break
    return hits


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


class _NoVectors(Exception):
    """The vectors cannot rank the chunks: there is no vector index of the model, or the model cannot run.
    The message says why, and what to do, in one line."""


class _ModelFailed(_NoVectors):
    """The model cannot run, so a kept embedder is dropped; a folder with no index says nothing about it."""


def _make_index(served: ServedFolder, embedder: "Embedder") -> str:
    """The command that brings the vector index of `embedder` in the folder up to date, quoted for the shell:
    with the switches that choose its model and files (see `embed_flags`)."""
    command = index_command(served.root, "--embed", *embed_flags(embedder), state_dir=served.state_dir)
    return f"run: {command}"


def _no_index(served: ServedFolder, embedder: "Embedder") -> str:
    """What to do when the folder has no vector index of `embedder`: make one, or, when the folder has the
    index of another candidate model, search with that model."""
    from .index import INDEX

    others = [
        name
        for key, name in candidate_keys().items()
        if key != embedder.key and (served.state / INDEX / key / "index.json").is_file()
    ]
    if not others:
        return _make_index(served, embedder)
    if len(others) == 1:
        found = f"a vector index of {others[0]}, searched with --embed-model {others[0]}"
    else:
        found = f"vector indexes of {' and '.join(others)}, each searched with --embed-model and its name"
    return f"the folder has {found}; or {_make_index(served, embedder)}"


def _by_vectors(
    served: ServedFolder, embedder: "Embedder", query: str, allowed: list[int]
) -> list[tuple[int, float]]:
    """The chunks of `allowed` that the vector index of `embedder` covers, as (place, cosine with the query):
    the highest cosine first, and the lower place first among equal ones. A chunk is covered while its id
    has a row whose text digest is the digest of its `embedding_text`; the others are left out. Raises
    _NoVectors when the folder has no vector index of the model or the model cannot run."""
    key = embedder.key
    try:
        index = served.vector_index(key)
        if index is None:
            raise _NoVectors(f"no vector index of {key}; {_no_index(served, embedder)}")
        query_vector = embedder.embed_query(query)
    except EngineUnavailable as error:
        raise _ModelFailed(" ".join(str(error).split())) from None
    import numpy as np  # the index could be read, so ragnaroq[embed] is there

    query_vector = np.asarray(query_vector, dtype=np.float32)
    if query_vector.shape != (index.vectors.shape[1],):
        raise ValueError(
            f"the embedding model {key} gave a query vector of shape {query_vector.shape}, not "
            f"({index.vectors.shape[1]},)"
        )
    places, rows = index.covered(served, allowed)
    cosines = (index.vectors @ query_vector)[np.asarray(rows, dtype=np.intp)]
    return [(places[at], float(cosines[at])) for at in np.argsort(-cosines, kind="stable")]


def _fused(lexical: list[tuple[int, float]], vectors: list[tuple[int, float]]) -> Iterator[Ranked]:
    """The two rankings, each of (place, score), made into one by reciprocal rank fusion."""
    bm25_rank = {place: rank for rank, (place, _) in enumerate(lexical, start=1)}
    vector_rank = {place: rank for rank, (place, _) in enumerate(vectors, start=1)}
    for place in rrf([list(bm25_rank), list(vector_rank)], RRF_K):
        ranks = {"bm25": bm25_rank.get(place), "vector": vector_rank.get(place)}
        yield place, math.fsum(1 / (RRF_K + rank) for rank in ranks.values() if rank is not None), ranks


# The default embedder of searches given none, by the folder its files come from, kept while it works: a new
# one would load its model again. One that fails is dropped, so the next search tries again.
_KEPT: dict[str, "Embedder"] = {}
_KEEPING = threading.Lock()


def _default_embedder() -> tuple[str, "Embedder"]:
    where = str(default_folder(CANDIDATES[DEFAULT]))
    with _KEEPING:
        if where not in _KEPT:
            _KEPT[where] = LocalEmbedder()
        return where, _KEPT[where]


def _drop(where: str, embedder: "Embedder") -> None:
    with _KEEPING:
        if _KEPT.get(where) is embedder:
            del _KEPT[where]


def search(
    folder: ServedFolder | Path | str,
    query: str,
    k: int = 10,
    filters: Filters | None = None,
    retriever: str = "auto",
    embedder: "Embedder | None" = None,
    state_dir: Path | str | None = None,
    all_copies: bool = False,
) -> SearchResult:
    """The `k` (1 to MAX_K) chunks of `folder` that best match `query`, of those `filters` let through
    (by default the accepted and flagged ones). Of the chunks with the same text under the same headings only the
    best is a hit, and its `also_at` names the others; `all_copies` gives each as a hit of its own. The query's
    whitespace is collapsed, a query with no word or one that is not UTF-8 text is an error, and one longer than
    MAX_QUERY_CHARS is cut to it, with a note.

    `retriever` is bm25, vector, hybrid or auto. bm25 ranks the chunks that hold a word of the query. vector
    ranks the chunks the vector index of `embedder` covers by the cosine of their vectors with the query's.
    hybrid fuses the two rankings by reciprocal rank fusion (RRF_K), so a chunk the index does not cover
    ranks by BM25 only. auto is hybrid when HYBRID_DEFAULT is set, the folder has a vector index of
    `embedder`, and the model runs; otherwise it is bm25, and the note says why. `embedder` defaults to
    the default embedding model, its files from the Hugging Face cache, never downloaded, kept for the next
    search while it works; vector and hybrid need ragnaroq[embed]. Keep the folder and the embedder for many
    searches: a new embedder loads its model again.

    `folder` is a loaded folder, kept by the caller so its BM25 and its vector index are read once, or the
    path of one, with `state_dir` the folder that holds its index, when `index` was given one. A bad argument
    raises ValueError, as do vector and hybrid when there is no vector index of the model or the model cannot
    run, and a folder that is not indexed raises FolderNotIndexed, each in one line."""
    if not isinstance(query, str):
        raise ValueError(f"the query must be a string, not {type(query).__name__}")
    try:
        # A command line keeps a byte that is not UTF-8 as a lone surrogate, which no model can embed.
        query.encode("utf8")
    except UnicodeEncodeError as error:
        raise ValueError(
            f"the query is not UTF-8 text: character {error.start + 1} is an undecodable byte"
        ) from None
    if filters is not None and not isinstance(filters, Filters):
        raise ValueError('filters must be a Filters; make one with parse_filters(["KEY=VALUE", ...])')
    if retriever not in RETRIEVERS:
        raise ValueError(f"unknown retriever {retriever!r}; the retrievers are {', '.join(RETRIEVERS)}")
    if isinstance(k, bool) or not isinstance(k, int):
        raise ValueError(f"k must be a whole number from 1 to {MAX_K}, not {k!r}")
    if not 1 <= k <= MAX_K:
        raise ValueError(f"k must be from 1 to {MAX_K}, not {k}")
    query = " ".join(query.split())
    if not tokens(query):
        raise ValueError("the query has no words")
    notes = []
    if len(query) > MAX_QUERY_CHARS:
        notes.append(f"the query was cut to its first {MAX_QUERY_CHARS:,} characters, of {len(query):,}")
        query = query[:MAX_QUERY_CHARS]
    served = folder if isinstance(folder, ServedFolder) else ServedFolder.open(folder, state_dir)
    if served.behind:
        notes.insert(0, served.behind)
    picked = Filters() if filters is None else filters
    allowed = served.allowed(picked)
    if filters is not None and not allowed:
        notes.append("no chunk passes the filters")
    ran, vectors = "bm25", None
    if retriever == "auto" and not HYBRID_DEFAULT:
        notes.append("auto chose bm25: hybrid is not the default")
    elif retriever != "bm25":
        kept = None
        if embedder is None:
            kept, embedder = _default_embedder()
        try:
            vectors = _by_vectors(served, embedder, query, allowed)
        except _NoVectors as why:
            if kept is not None and isinstance(why, _ModelFailed):
                _drop(kept, embedder)
            if retriever != "auto":
                raise ValueError(f"the {retriever} retriever cannot run: {why}") from None
            notes.append(f"auto chose bm25: {why}")
        else:
            ran = "hybrid" if retriever == "auto" else retriever
            covers = (
                f"the vector index of {embedder.key} covers {len(vectors):,} of the {len(allowed):,} "
                "chunks searched"
            )
            if len(vectors) < len(allowed):
                covers += "; the rest rank by BM25 only" if ran == "hybrid" else "; the rest are left out"
                covers += f"; {_make_index(served, embedder)} to cover them"
            if retriever == "auto":
                notes.append(f"auto chose hybrid: {covers}")
            elif len(vectors) < len(allowed):
                notes.append(covers)
    ranked: Iterable[Ranked]
    if ran == "bm25":
        ranked = (
            (place, score, {"bm25": rank, "vector": None})
            for rank, (place, score) in enumerate(served.walk(query, allowed), start=1)
        )
    elif ran == "vector":
        ranked = (
            (place, cosine, {"bm25": None, "vector": rank})
            for rank, (place, cosine) in enumerate(vectors, start=1)
        )
    else:
        lexical = served.top(query, len(allowed), allowed)
        ranked = _fused(lexical, vectors)
    hits = _hits(served, ranked, k, allowed, all_copies)
    covered = 0 if vectors is None else len(vectors)
    return SearchResult(hits, ran, "; ".join(notes), covered=covered, total=len(allowed))
