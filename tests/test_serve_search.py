"""Search over an indexed folder: the filters pick the chunks, BM25 ranks them, fused with the ranking of
their vectors where a vector index is present, and every hit is traced by its id, cite and status. From
Python (`from ragnaroq import search`) and the command line. The vector tests run on the hashing embedder
(numpy, no model)."""

import json
import math
import shlex
import sys
from dataclasses import asdict, replace
from typing import TYPE_CHECKING

import pytest
from fakes_embed import HashingEmbedder

from ragnaroq import Config, cli, folder, search
from ragnaroq.chunkeval.bm25 import BM25, tokens
from ragnaroq.cli import main
from ragnaroq.folder import STATE
from ragnaroq.ocr import EngineUnavailable
from ragnaroq.serve import Filters, ServedFolder, parse_filters
from ragnaroq.serve import search as searching
from ragnaroq.serve.embed import DEFAULT, NEEDS, LocalEmbedder, default_folder
from ragnaroq.serve.fusion import RRF_K, rrf
from ragnaroq.serve.index import load_index, update_index
from ragnaroq.serve.search import MAX_K, MAX_QUERY_CHARS, Hit, SearchResult

if TYPE_CHECKING:
    import numpy as np

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

FILES = {
    "notes.md": (
        "# Notes\n\nThe invoice total is due on 2026-03-01.\nAcme Ltd issued it.\n\n"
        "## Terms\n\nPayment within thirty days.\n"
    ),
    "data.csv": "item,amount\npaper,12\nink,30\n",
    "other/invoice.md": "# Invoice 7\n\nThis invoice lists the invoice total for paper and its date.\n",
    "hindi.md": "# सूचना\n\nआयकर की अंतिम तिथि 31 जुलाई है।\n",
    "lease.md": "# Lease\n\n## Rent\n\n"
    + "The rent is paid monthly in advance to the landlord by bank transfer. " * 10
    + "\n\n## Repairs\n\n"
    + "The tenant keeps the inside of the flat in good repair and tells the landlord of damage. " * 10
    + "\n",
}


KEY = "hashing-64"  # the hashing embedder's key


def make(root):
    """FILES in `root`, indexed."""
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    folder.index(root, Config(), engines=[])
    return root


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    """An indexed folder with no vector index."""
    return make(tmp_path_factory.mktemp("search") / "folder")


@pytest.fixture
def hashing():
    pytest.importorskip("numpy")
    return HashingEmbedder()


@pytest.fixture
def embedded(tmp_path, hashing):
    """An indexed folder with a vector index of every chunk, made by the hashing embedder."""
    root = make(tmp_path / "folder")
    update_index(root, HashingEmbedder())
    return root


def rows(root) -> list[dict]:
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return [json.loads(line) for line in lines]


def auto_note(root, key=None) -> str:
    """Why an auto search of `root`, which has no vector index of the model `key` (by default the default
    model's), ran bm25."""
    if not searching.HYBRID_DEFAULT:
        return "auto chose bm25: hybrid is not the default"
    key = key or LocalEmbedder().key
    return f"auto chose bm25: no vector index of {key}; run: ragnaroq index {root} --embed"


def rankings(root, query) -> tuple[list[int], list[int], "np.ndarray"]:
    """The places of the chunks of `root` by BM25 (those holding a word of the query) and by the cosine of
    their vectors in the hashing embedder's index (every chunk), best first, and the cosines."""
    import numpy as np

    chunks = rows(root)
    bm25 = BM25([chunk["embedding_text"] for chunk in chunks])
    lexical = [place for place, _ in bm25.top(query, len(chunks))]
    cosines = load_index(root, KEY).vectors @ HashingEmbedder().embed_query(query)
    return lexical, np.argsort(-cosines, kind="stable").tolist(), cosines


def errors(capsys) -> list[str]:
    """The error of a command that failed: nothing on stdout, one JSON line on stderr."""
    captured = capsys.readouterr()
    assert captured.out == ""
    return [json.loads(line)["error"] for line in captured.err.splitlines()]


def test_search_returns_cites_status_and_ids(root):
    chunks = rows(root)
    bm25 = BM25([chunk["embedding_text"] for chunk in chunks])
    result = search(root, "invoice total")
    assert isinstance(result, SearchResult)
    assert (result.retriever, result.note, result.covered, result.total) == (
        "bm25",
        auto_note(root),
        0,
        len(chunks),
    )
    assert [hit.path for hit in result.hits] == ["other/invoice.md", "notes.md"]
    ids = [chunk["id"] for chunk in chunks]
    for rank, hit in enumerate(result.hits, start=1):
        place = ids.index(hit.id)
        chunk, metadata = chunks[place], chunks[place]["metadata"]
        assert hit == Hit(
            id=chunk["id"],
            text=chunk["text"],
            cite=metadata["cite"],
            status=metadata["status"],
            path=metadata["path"],
            heading_path=metadata["heading_path"],
            parent_id=metadata["parent_id"],
            kind=metadata["kind"],
            score=bm25.score(place, tokens("invoice total")),  # BM25 over each chunk's embedding_text
            ranks={"bm25": rank, "vector": None},
        )
    assert search(str(root), "invoice total", k=1, retriever="bm25").hits == result.hits[:1]

    rent, repairs = search(root, "rent landlord", k=2).hits
    assert (rent.path, rent.heading_path, rent.kind) == ("lease.md", "Lease › Rent", "text")
    assert repairs.heading_path == "Lease › Repairs" and repairs.parent_id == rent.parent_id

    served = ServedFolder.open(root)
    served.chunks[served.by_id[result.hits[1].id]]["metadata"]["status"] = "flagged"
    assert [hit.status for hit in search(served, "invoice total").hits] == ["accepted", "flagged"]


def test_search_applies_filters_before_ranking(root):
    invoice, notes = search(root, "invoice total").hits
    only = search(root, "invoice total", k=1, filters=Filters(path="notes.md"))
    # The filters pick the chunks searched: the best of them is first among them, not cut away by k.
    assert only.hits == [replace(notes, ranks={"bm25": 1, "vector": None})]
    assert only.total == 1
    assert search(root, "invoice total", filters=Filters(path="other/")).hits == [invoice]
    paper = search(root, "paper", filters=Filters(file_type=("csv",)))
    assert [hit.path for hit in paper.hits] == ["data.csv"] and paper.total == 2
    nothing = search(root, "invoice total", filters=Filters(path="missing.md"))
    assert (nothing.hits, nothing.total) == ([], 0)

    served = ServedFolder.open(root)
    served.chunks[served.by_id[invoice.id]]["metadata"]["status"] = "blocked"
    unblocked = search(served, "invoice total")
    assert [hit.path for hit in unblocked.hits] == ["notes.md"]  # blocked chunks only when asked for
    assert unblocked.total == len(served.chunks) - 1
    every = search(served, "invoice total", filters=Filters(status=("accepted", "flagged", "blocked")))
    assert [(hit.path, hit.status) for hit in every.hits] == [
        ("other/invoice.md", "blocked"),
        ("notes.md", "accepted"),
    ]


def test_empty_or_punctuation_query_is_an_error(root):
    for query in ("", "   ", "\n\t ", "?!", "— … —", "...", "--"):
        with pytest.raises(ValueError, match="^the query has no words$"):
            search(root, query)


def test_long_query_is_cut_with_a_note(root):
    query = "invoice " * 1_250 + "ink"  # 10,003 characters; "ink" (only in data.csv) comes after the cut
    assert MAX_QUERY_CHARS == 2_000
    result = search(root, query)
    # Both notes, in one line: the cut, and why auto chose bm25.
    assert result.note == f"the query was cut to its first 2,000 characters, of 10,003; {auto_note(root)}"
    assert [hit.path for hit in result.hits] == ["other/invoice.md", "notes.md"]
    assert result.hits == search(root, query[:MAX_QUERY_CHARS]).hits
    spaced = search(root, "invoice" + " \n" * 5_000 + "ink", retriever="bm25")  # collapsed before the cut
    assert spaced.note == ""
    assert "data.csv" in [hit.path for hit in spaced.hits]


def test_devanagari_query_ranks(root):
    assert [hit.path for hit in search(root, "आयकर की अंतिम तिथि").hits] == ["hindi.md"]
    long = search(root, "आयकर " * 2_000, retriever="bm25")
    assert [hit.path for hit in long.hits] == ["hindi.md"]
    assert long.note == "the query was cut to its first 2,000 characters, of 9,999"


def test_a_query_or_filters_of_the_wrong_type_are_an_error_in_one_line(root):
    for query, shown in ((None, "NoneType"), (3, "int"), (b"rent", "bytes")):
        with pytest.raises(ValueError) as raised:
            search(root, query)
        assert str(raised.value) == f"the query must be a string, not {shown}"
    for filters in (["file_type=pdf"], "status=all", {"status": ("all",)}):
        with pytest.raises(ValueError) as raised:
            search(root, "invoice", filters=filters)
        assert (
            str(raised.value) == 'filters must be a Filters; make one with parse_filters(["KEY=VALUE", ...])'
        )


# What the command line holds for the bytes b"r\xe9turns due", a Latin-1 "é" in a UTF-8 locale: Python keeps the
# byte that is not UTF-8 as a lone surrogate, which a real model's tokenizer refuses with a TypeError.
NOT_UTF8 = "r\udce9turns due"
NOT_UTF8_ERROR = "the query is not UTF-8 text: character 2 is an undecodable byte"


def test_a_query_that_is_not_utf8_is_an_error_in_one_line_before_a_model_sees_it(embedded, hashing):
    for retriever in searching.RETRIEVERS:
        with pytest.raises(ValueError) as raised:
            search(embedded, NOT_UTF8, retriever=retriever, embedder=hashing)
        assert str(raised.value) == NOT_UTF8_ERROR, retriever
    assert hashing.queries == []


def test_filters_that_let_no_chunk_through_say_so(root):
    nothing = search(root, "invoice total", filters=Filters(path="missing.md"), retriever="bm25")
    assert (nothing.hits, nothing.total, nothing.note) == ([], 0, "no chunk passes the filters")
    found = search(root, "invoice total", filters=parse_filters(["references=Section 80C"]), retriever="bm25")
    assert found.note == "no chunk passes the filters"
    assert search(root, "zebra", retriever="bm25").note == ""  # no hits, but chunks were searched


def test_k_above_50_is_an_error(root):
    assert MAX_K == 50
    assert search(root, "the", k=50).hits
    for k in (51, 0, -1):
        with pytest.raises(ValueError, match="^k must be from 1 to 50, not"):
            search(root, "invoice", k=k)


def test_k_that_is_not_a_whole_number_is_an_error(root):
    for k in (2.5, 2.0, True, False, "3", None):
        with pytest.raises(ValueError) as raised:
            search(root, "invoice", k=k)
        assert str(raised.value) == f"k must be a whole number from 1 to 50, not {k!r}"


def test_vector_and_hybrid_need_a_vector_index(root):
    key = LocalEmbedder().key  # the default model, whose files come from the cache
    for retriever in ("vector", "hybrid"):
        with pytest.raises(ValueError) as raised:
            search(root, "invoice", retriever=retriever)
        assert str(raised.value) == (
            f"the {retriever} retriever cannot run: no vector index of {key}; "
            f"run: ragnaroq index {root} --embed"
        )
        with pytest.raises(ValueError, match=f"cannot run: no vector index of {KEY}; run: ragnaroq index "):
            search(root, "invoice", retriever=retriever, embedder=HashingEmbedder())
    with pytest.raises(ValueError, match="unknown retriever 'dense'"):
        search(root, "invoice", retriever="dense")


def test_auto_is_bm25_without_an_index_with_a_note(root, monkeypatch):
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    embedder = HashingEmbedder()
    result = search(root, "invoice total", embedder=embedder)
    assert (result.retriever, result.covered, result.total) == ("bm25", 0, len(rows(root)))
    assert result.note == f"auto chose bm25: no vector index of {KEY}; run: ragnaroq index {root} --embed"
    assert result.hits == search(root, "invoice total", retriever="bm25").hits
    assert embedder.queries == []  # no query embedded, and no model loaded
    # Without an embedder, auto looks for the index of the default model, whose files come from the cache.
    assert search(root, "invoice total").note == auto_note(root, LocalEmbedder().key)


class Named(HashingEmbedder):
    """The hashing embedder standing in for a candidate: its name and the key of that candidate's index."""

    def __init__(self, name: str, model_dir: str | None = None):
        super().__init__()
        self.name, self.model_dir = name, model_dir
        self.key = LocalEmbedder(pin=name).key


def test_the_advice_to_make_an_index_names_the_model_and_its_files_and_is_quoted(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    spaced = make(tmp_path / "My Drive")
    run = f"run: ragnaroq index {shlex.quote(str(spaced))} --embed"
    e5 = Named("multilingual-e5-small")
    note = search(spaced, "invoice total", embedder=e5).note
    assert note == f"auto chose bm25: no vector index of {e5.key}; {run} --embed-model multilingual-e5-small"
    assert shlex.split(note.split("run: ")[1])[2] == str(spaced)  # one folder argument
    assert search(spaced, "invoice total", embedder=Named(DEFAULT)).note.endswith(f"; {run}")
    models = Named(DEFAULT, model_dir=str(tmp_path / "my models"))
    assert search(spaced, "invoice total", embedder=models).note.endswith(
        f"; {run} --embed-models {shlex.quote(str(tmp_path / 'my models'))}"
    )
    with pytest.raises(ValueError) as raised:
        search(spaced, "invoice total", retriever="hybrid", embedder=e5)
    assert str(raised.value).endswith(f"{run} --embed-model multilingual-e5-small")

    # The folder has the index of another model: the note says which, and how to search it.
    update_index(spaced, Named(DEFAULT))
    note = search(spaced, "invoice total", embedder=Named("multilingual-e5-small")).note
    assert note == (
        f"auto chose bm25: no vector index of {e5.key}; the folder has a vector index of {DEFAULT}, searched "
        f"with --embed-model {DEFAULT}; or {run} --embed-model multilingual-e5-small"
    )


def test_search_without_an_embedder_keeps_the_default_one_while_it_works(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    made = []

    class Failing(Named):
        def embed_query(self, text):
            raise EngineUnavailable("Model files are missing")

    def local(model_dir=None, download=False, pin=DEFAULT):
        assert (model_dir, download, pin) == (None, False, DEFAULT)
        made.append((Failing if len(made) == 1 else Named)(DEFAULT))
        return made[-1]

    monkeypatch.setattr(searching, "LocalEmbedder", local)
    root = make(tmp_path / "folder")
    update_index(root, Named(DEFAULT))
    served = ServedFolder.open(root)
    assert search(served, "invoice total").retriever == "hybrid"
    assert search(served, "rent").retriever == "hybrid"
    assert len(made) == 1 and made[0].queries == ["invoice total", "rent"]  # made once, loaded once
    searching._KEPT.clear()
    failed = search(served, "invoice total")  # a failure is not kept: the next search makes a new one
    assert (failed.retriever, failed.note) == ("bm25", "auto chose bm25: Model files are missing")
    assert search(served, "invoice total").retriever == "hybrid"
    assert len(made) == 3
    # Another cache is another model folder: a new embedder.
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "other"))
    search(served, "invoice total")
    assert len(made) == 4


def test_a_folder_with_no_vector_index_keeps_the_default_embedder(tmp_path, monkeypatch):
    """A folder with no vector index says nothing about the model, which never ran on it: the embedder made
    for the searches before is kept, so the next search of a folder with an index does not load it again."""
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    made = []

    def local(model_dir=None, download=False, pin=DEFAULT):
        made.append(Named(DEFAULT))
        return made[-1]

    monkeypatch.setattr(searching, "LocalEmbedder", local)
    with_index, without = make(tmp_path / "with"), make(tmp_path / "without")
    update_index(with_index, Named(DEFAULT))
    searching._KEPT.clear()
    assert search(with_index, "invoice total").retriever == "hybrid"
    assert search(without, "invoice total").retriever == "bm25"
    assert search(with_index, "rent").retriever == "hybrid"
    assert len(made) == 1 and made[0].queries == ["invoice total", "rent"]


def test_auto_is_hybrid_with_an_index(embedded, hashing, monkeypatch):
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    chunks, query = rows(embedded), "invoice total"
    count = len(chunks)
    lexical, semantic, cosines = rankings(embedded, query)
    result = search(embedded, query, embedder=hashing)
    assert (result.retriever, result.covered, result.total) == ("hybrid", count, count)
    covers = f"the vector index of {KEY} covers {count} of the {count} chunks searched"
    assert result.note == f"auto chose hybrid: {covers}"
    assert hashing.queries == [query]
    # BM25's ranking (the chunks holding a word of the query) and the vector ranking (every chunk), fused.
    assert len(lexical) == 2 < count == len(result.hits) < 10
    assert [hit.id for hit in result.hits] == [chunks[place]["id"] for place in rrf([lexical, semantic])]
    for hit in result.hits:
        place = [chunk["id"] for chunk in chunks].index(hit.id)
        ranks = {
            "bm25": lexical.index(place) + 1 if place in lexical else None,
            "vector": semantic.index(place) + 1,
        }
        assert hit.ranks == ranks
        assert hit.score == math.fsum(1 / (RRF_K + rank) for rank in ranks.values() if rank)
    assert search(embedded, query, retriever="hybrid", embedder=hashing) == replace(result, note="")

    vector = search(embedded, query, retriever="vector", embedder=hashing, k=3)
    assert (vector.retriever, vector.note, vector.covered, vector.total) == ("vector", "", count, count)
    assert [(hit.id, hit.ranks, hit.score) for hit in vector.hits] == [
        (chunks[place]["id"], {"bm25": None, "vector": rank}, float(cosines[place]))
        for rank, place in enumerate(semantic[:3], start=1)
    ]

    # When hybrid is not the default, auto is bm25, and says so; nothing is embedded.
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", False)
    hashing.queries.clear()
    off = search(embedded, query, embedder=hashing)
    assert (off.retriever, off.note, off.covered) == ("bm25", "auto chose bm25: hybrid is not the default", 0)
    assert off.hits == search(embedded, query, retriever="bm25").hits
    assert hashing.queries == []


def test_a_stale_row_is_not_used_and_coverage_says_so(embedded, hashing, monkeypatch):
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    # A chunk added since the vector index was made has no row; it ranks by BM25 only.
    (embedded / "zoo.md").write_text("# Zoo\n\nThe zebra lives by the gate.\n", encoding="utf8")
    folder.index(embedded, Config(), engines=[])
    count = len(rows(embedded))
    result = search(embedded, "zebra", embedder=hashing)
    assert (result.retriever, result.covered, result.total) == ("hybrid", count - 1, count)
    assert result.note == (
        f"auto chose hybrid: the vector index of {KEY} covers {count - 1} of the {count} chunks searched; "
        f"the rest rank by BM25 only; run: ragnaroq index {embedded} --embed to cover them"
    )
    zoo = [hit for hit in result.hits if hit.path == "zoo.md"]
    assert [hit.ranks for hit in zoo] == [{"bm25": 1, "vector": None}]

    # A chunk whose text changed while its id stayed keeps a row of the old text: the row is not used.
    served = ServedFolder.open(embedded)
    rent = next(place for place, chunk in enumerate(served.chunks) if chunk["metadata"]["path"] == "lease.md")
    served.chunks[rent]["embedding_text"] = "The rent is paid weekly to the landlord in cash."
    stale = served.chunks[rent]["id"]
    hybrid = search(served, "rent landlord", retriever="hybrid", embedder=hashing)
    assert (hybrid.covered, hybrid.total) == (count - 2, count)
    assert hybrid.note == (
        f"the vector index of {KEY} covers {count - 2} of the {count} chunks searched; "
        f"the rest rank by BM25 only; run: ragnaroq index {embedded} --embed to cover them"
    )
    assert next(hit.ranks for hit in hybrid.hits if hit.id == stale) == {"bm25": 1, "vector": None}
    vector = search(served, "rent landlord", retriever="vector", embedder=hashing)
    assert stale not in [hit.id for hit in vector.hits] and len(vector.hits) == count - 2
    assert vector.note == (
        f"the vector index of {KEY} covers {count - 2} of the {count} chunks searched; the rest are left out; "
        f"run: ragnaroq index {embedded} --embed to cover them"
    )


def test_filters_apply_to_the_vector_scan(embedded, hashing):
    served = ServedFolder.open(embedded)
    lease = [chunk["id"] for chunk in served.chunks if chunk["metadata"]["path"] == "lease.md"]
    assert len(lease) == 2
    only = Filters(path="lease.md")
    vector = search(served, "invoice total", retriever="vector", embedder=hashing, filters=only)
    assert sorted(hit.id for hit in vector.hits) == sorted(lease)
    assert [hit.ranks["vector"] for hit in vector.hits] == [1, 2]  # ranked among the chunks let through
    assert (vector.covered, vector.total) == (2, 2)
    hybrid = search(served, "invoice total", retriever="hybrid", embedder=hashing, filters=only)
    assert sorted(hit.id for hit in hybrid.hits) == sorted(lease) and (hybrid.covered, hybrid.total) == (2, 2)

    # A blocked chunk is scanned only when asked for.
    served.chunks[served.by_id[lease[0]]]["metadata"]["status"] = "blocked"
    count = len(served.chunks)
    every = search(served, "invoice total", retriever="vector", embedder=hashing, k=MAX_K)
    assert lease[0] not in [hit.id for hit in every.hits]
    assert (every.covered, every.total) == (count - 1, count - 1)
    asked = Filters(status=("blocked",))
    blocked = search(served, "invoice total", retriever="vector", embedder=hashing, filters=asked)
    assert [hit.id for hit in blocked.hits] == [lease[0]]


def test_missing_model_files_fall_back_to_bm25_with_a_note(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.setattr("ragnaroq.serve.search.HYBRID_DEFAULT", True)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: (object(), object(), object())))
    default = LocalEmbedder()

    class AsTheDefaultModel(HashingEmbedder):
        """Vectors as long as the default model's, kept under its key."""

        key, dims = default.key, default.dims

    root = make(tmp_path / "folder")
    update_index(root, AsTheDefaultModel())
    bm25 = search(root, "invoice total", retriever="bm25").hits
    given = LocalEmbedder(model_dir=str(tmp_path / "none"))
    for embedder, where in ((None, default_folder(default.pinned)), (given, tmp_path / "none")):
        result = search(root, "invoice total", embedder=embedder)
        assert (result.retriever, result.covered, result.hits) == ("bm25", 0, bm25)
        assert result.note.startswith(f"auto chose bm25: Model files are missing from {where} (")
        assert all(words in result.note for words in ("--embed-models", "--embed-download", "134 MB"))
        assert "\n" not in result.note
        why = result.note.removeprefix("auto chose bm25: ")
        for retriever in ("vector", "hybrid"):
            with pytest.raises(ValueError) as raised:
                search(root, "invoice total", retriever=retriever, embedder=embedder)
            assert str(raised.value) == f"the {retriever} retriever cannot run: {why}"

    # Without ragnaroq[embed], the vector index cannot be read: auto says so, and vector and hybrid stop.
    def no_numpy():
        raise EngineUnavailable(NEEDS)

    monkeypatch.setattr("ragnaroq.serve.index._numpy", no_numpy)
    result = search(root, "invoice total")
    assert (result.retriever, result.note, result.hits) == ("bm25", f"auto chose bm25: {NEEDS}", bm25)
    with pytest.raises(ValueError) as raised:
        search(root, "invoice total", retriever="hybrid")
    assert str(raised.value) == f"the hybrid retriever cannot run: {NEEDS}"


def test_a_served_folder_builds_its_bm25_at_most_once(root, monkeypatch):
    built = []

    def counted(docs):
        built.append(len(docs))
        return BM25(docs)

    monkeypatch.setattr("ragnaroq.serve.folder.BM25", counted)
    first = search(ServedFolder.open(root), "invoice total")
    assert built == []  # the keyword index has its counts
    monkeypatch.setattr("ragnaroq.serve.folder.open_stored", lambda *_: None)  # there is none
    served = ServedFolder.open(root)
    assert built == []  # loading makes none
    assert search(served, "invoice total") == first
    assert search(served, "ink").hits and search(served.fresh(), "invoice total") == first
    assert built == [len(served.chunks)]


def test_cli_search_json(root, capsys):
    assert main(["search", str(root), "invoice total", "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["retriever"] == "bm25"
    assert printed == asdict(search(root, "invoice total"))  # each hit whole, its full text included
    assert [hit["path"] for hit in printed["hits"]] == ["other/invoice.md", "notes.md"]


def test_cli_search_filter_and_k(root, capsys):
    assert main(["search", str(root), "invoice total", "--k", "1", "--json"]) == 0
    assert [hit["path"] for hit in json.loads(capsys.readouterr().out)["hits"]] == ["other/invoice.md"]
    argv = ["search", str(root), "invoice total", "--filter", "path=notes.md", "--k", "1", "--json"]
    assert main(argv) == 0
    printed = json.loads(capsys.readouterr().out)
    assert [(hit["path"], hit["ranks"]) for hit in printed["hits"]] == [
        ("notes.md", {"bm25": 1, "vector": None})
    ]
    assert printed["total"] == 1
    argv = ["search", str(root), "paper ink", "--filter", "file_type=md", "--filter", "file_type=csv"]
    assert main([*argv, "--filter", "kind=table", "--json"]) == 0  # keys AND, a repeated key ORs
    assert [hit["path"] for hit in json.loads(capsys.readouterr().out)["hits"]] == ["data.csv"]

    for wrong, message in (
        (["--filter", "colour=red"], "unknown filter key 'colour'"),
        (["--filter", "date_from=March"], "date_from='March' is not a date"),
        (["--k", "51"], "k must be from 1 to 50, not 51"),
        (["--retriever", "hybrid"], f"run: ragnaroq index {root} --embed"),
    ):
        assert main(["search", str(root), "invoice", *wrong]) == 1
        [error] = errors(capsys)
        assert message in error


def test_cli_search_of_a_query_that_is_not_utf8_exits_1_with_the_error(root, capsys):
    assert main(["search", str(root), NOT_UTF8]) == 1
    assert errors(capsys) == [NOT_UTF8_ERROR]


def test_cli_search_prints_rank_cite_status_and_300_characters(root, capsys):
    assert main(["search", str(root), "ink"]) == 0
    assert capsys.readouterr().out == (
        "1. data.csv, row 1, item–row 3, amount [accepted]\n"
        "| item | amount | | --- | --- | | paper | 12 | | ink | 30 |\n"
    )
    assert main(["search", str(root), "rent landlord", "--k", "2"]) == 0
    hits = search(root, "rent landlord", k=2).hits
    assert all(len(hit.text) > 300 for hit in hits)
    shown = [
        f"{rank}. {hit.cite} [{hit.status}]\n{' '.join(hit.text.split())[:299]}…"
        for rank, hit in enumerate(hits, 1)
    ]
    assert capsys.readouterr().out == "\n\n".join(shown) + "\n"
    assert main(["search", str(root), "invoice " * 300]) == 0
    captured = capsys.readouterr()
    assert captured.err == f"the query was cut to its first 2,000 characters, of 2,399; {auto_note(root)}\n"
    assert captured.out.startswith("1. other/invoice.md")


def test_cli_search_says_no_hits_on_stderr(root, capsys):
    assert main(["search", str(root), "zebra", "--retriever", "bm25"]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", "no hits\n")
    assert main(["search", str(root), "zebra"]) == 0
    captured = capsys.readouterr()
    assert (captured.out, captured.err) == ("", f"{auto_note(root)}\nno hits\n")
    assert main(["search", str(root), "zebra", "--retriever", "bm25", "--json"]) == 0
    captured = capsys.readouterr()
    assert (json.loads(captured.out)["hits"], captured.err) == ([], "")


def test_cli_search_runs_hybrid_and_vector_with_the_model_files_given(embedded, hashing, monkeypatch, capsys):
    asked = []

    def local(model_dir=None, download=False, pin=DEFAULT):
        asked.append((model_dir, download, pin))
        return hashing

    monkeypatch.setattr(cli, "LocalEmbedder", local)
    argv = ["search", str(embedded), "invoice total", "--json"]
    assert main([*argv, "--retriever", "hybrid", "--embed-models", "models"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["retriever"] == "hybrid"
    expected = search(embedded, "invoice total", retriever="hybrid", embedder=HashingEmbedder())
    assert printed == asdict(expected)
    assert (
        main([*argv, "--retriever", "vector", "--embed-download", "--embed-model", "multilingual-e5-small"])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["retriever"] == "vector"
    assert asked == [("models", False, DEFAULT), (None, True, "multilingual-e5-small")]


def test_cli_search_unindexed_folder_exits_1_with_one_line(tmp_path, capsys):
    (tmp_path / "notes.md").write_text(FILES["notes.md"], encoding="utf8")
    assert main(["search", str(tmp_path), "invoice"]) == 1
    [error] = errors(capsys)
    assert error.endswith(f"run: ragnaroq index {tmp_path}")


def test_cli_search_into_a_reader_that_stops_early_ends_quietly(tmp_path):
    import subprocess

    big = tmp_path / "big"
    big.mkdir()
    (big / "ragnaroq.toml").write_text(
        '[chunking]\n"*.md" = { strategy = "single", max_chars = 4000 }\n', encoding="utf8"
    )
    for number in range(60):
        text = f"# Shelf {number}\n\n" + "The ledger archive keeps the records of every year. " * 70 + "\n"
        (big / f"shelf-{number}.md").write_text(text, encoding="utf8")
    folder.index(big, Config(), engines=[])
    command = [sys.executable, "-m", "ragnaroq", "search", str(big), "ledger archive", "--k", "50", "--json"]
    whole = subprocess.run(command, capture_output=True, timeout=120)
    assert len(whole.stdout) > 128 * 1024  # more than a pipe holds
    reader = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert reader.stdout.read(100)  # as `| head -c 100`: read a little, then stop
    reader.stdout.close()
    errors = reader.stderr.read().decode()
    reader.stderr.close()
    assert reader.wait(timeout=120) == 0
    assert "Traceback" not in errors and "BrokenPipeError" not in errors, errors
