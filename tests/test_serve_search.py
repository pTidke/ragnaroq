"""Search over an indexed folder: the filters pick the chunks, BM25 ranks them, and every hit is traced by
its id, cite and status. From Python (`from ragnaroq import search`) and the command line."""

import json
import sys
from dataclasses import asdict, replace

import pytest

from ragnaroq import Config, folder, search
from ragnaroq.chunkeval.bm25 import BM25, tokens
from ragnaroq.cli import main
from ragnaroq.folder import STATE
from ragnaroq.serve import Filters, ServedFolder
from ragnaroq.serve.search import MAX_K, MAX_QUERY_CHARS, Hit, SearchResult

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


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    root = tmp_path_factory.mktemp("search") / "folder"
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    folder.index(root, Config(), engines=[])
    return root


def rows(root) -> list[dict]:
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return [json.loads(line) for line in lines]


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
    assert (result.retriever, result.note, result.covered, result.total) == ("bm25", "", 0, len(chunks))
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
    assert result.note == "the query was cut to its first 2,000 characters, of 10,003"
    assert [hit.path for hit in result.hits] == ["other/invoice.md", "notes.md"]
    assert result.hits == search(root, query[:MAX_QUERY_CHARS]).hits
    spaced = search(root, "invoice" + " \n" * 5_000 + "ink")  # whitespace is collapsed before the cut
    assert spaced.note == ""
    assert "data.csv" in [hit.path for hit in spaced.hits]


def test_devanagari_query_ranks(root):
    assert [hit.path for hit in search(root, "आयकर की अंतिम तिथि").hits] == ["hindi.md"]
    long = search(root, "आयकर " * 2_000)
    assert [hit.path for hit in long.hits] == ["hindi.md"]
    assert long.note == "the query was cut to its first 2,000 characters, of 9,999"


def test_k_above_50_is_an_error(root):
    assert MAX_K == 50
    assert search(root, "the", k=50).hits
    for k in (51, 0, -1):
        with pytest.raises(ValueError, match="^k must be from 1 to 50, not"):
            search(root, "invoice", k=k)


def test_vector_and_hybrid_need_ragnaroq_embed(root):
    for retriever in ("vector", "hybrid"):
        with pytest.raises(ValueError, match=r"ragnaroq\[embed\]"):
            search(root, "invoice", retriever=retriever)
    with pytest.raises(ValueError, match="unknown retriever 'dense'"):
        search(root, "invoice", retriever="dense")


def test_a_served_folder_builds_its_bm25_once_on_the_first_search(root, monkeypatch):
    built = []

    def counted(docs):
        built.append(len(docs))
        return BM25(docs)

    monkeypatch.setattr("ragnaroq.serve.folder.BM25", counted)
    served = ServedFolder.open(root)
    assert built == []  # loading makes none
    first = search(served, "invoice total")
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
        (["--retriever", "hybrid"], "ragnaroq[embed]"),
    ):
        assert main(["search", str(root), "invoice", *wrong]) == 1
        [error] = errors(capsys)
        assert message in error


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
    assert captured.err == "the query was cut to its first 2,000 characters, of 2,399\n"
    assert captured.out.startswith("1. other/invoice.md")


def test_cli_search_unindexed_folder_exits_1_with_one_line(tmp_path, capsys):
    (tmp_path / "notes.md").write_text(FILES["notes.md"], encoding="utf8")
    assert main(["search", str(tmp_path), "invoice"]) == 1
    [error] = errors(capsys)
    assert error.endswith(f"run: ragnaroq index {tmp_path}")
