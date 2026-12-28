"""A text that stands in several places of a folder, as in copies of a file, is one hit of a search, and its
`also_at` names the other places."""

import json
import random
import re
import shutil
import sys
from pathlib import Path

import pytest
from fakes_embed import HashingEmbedder

from ragnaroq import Config, folder, keyword, search
from ragnaroq.cli import main
from ragnaroq.folder import STATE
from ragnaroq.serve import Filters, ServedFolder
from ragnaroq.serve.index import update_index
from ragnaroq.serve.mcp import PLACES_LIMIT, _described, _search
from ragnaroq.serve.mcp import SEARCH as DESCRIPTION
from ragnaroq.serve.search import MAX_K, Hit, Place

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

# Each is long enough to be a chunk of its own.
FEE = "The harbour fee rises to 40 dollars in May of this year.\n" * 12
APPEALS = "Write to the harbour office within ten days of the letter that names the sum.\n" * 12
LAMP = "Yes, with a lamp that burns all night on the mast.\n" * 14
NOTICE = f"# Notice\n\n## Fee\n\n{FEE}\n## Appeals\n\n{APPEALS}"
FILES = {
    "notice.md": NOTICE,
    "archive/notice.md": NOTICE,
    "sent/notice-final.md": NOTICE,
    # not a copy, but one of its sections says the same as one of the notice
    "guide.md": f"# Notice\n\n## Boats\n\n{'Boats longer than ten metres pay twice.' * 20}\n\n## Appeals\n\n{APPEALS}",
    # the same words under other headings answer another question
    "faq.md": f"# Questions\n\n## Mooring\n\n{'Moor at the north pier only.' * 26}\n\n### At night\n\n{LAMP}\n"
    f"## Fishing\n\n{'Fish from the south pier only.' * 24}\n\n### At night\n\n{LAMP}",
}


def make(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    folder.index(root, Config(), engines=[])
    return root


def rows(root) -> list[dict]:
    return [json.loads(line) for line in (root / STATE / "chunks.jsonl").read_text("utf8").splitlines()]


def rewrite(root, chunks) -> None:
    """`chunks` in the place of the folder's, with a keyword index of them."""
    path = root / STATE / "chunks.jsonl"
    path.write_text("".join(json.dumps(chunk) + "\n" for chunk in chunks), encoding="utf8")
    with open(path, "rb") as handle:
        (root / STATE / "made.sqlite").unlink(missing_ok=True)
        keyword.write(handle, root / STATE / "made.sqlite")
    (root / STATE / "made.sqlite").replace(root / STATE / "index" / keyword.NAME)


def in_memory(root) -> ServedFolder:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("ragnaroq.serve.folder.open_stored", lambda *_: None)
        served = ServedFolder.open(root)
    assert not served.on_disk
    return served


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    """FILES, indexed, with the vectors of the hashing embedder."""
    pytest.importorskip("numpy")
    root = make(tmp_path_factory.mktemp("repeats") / "folder", FILES)
    update_index(root, HashingEmbedder())
    return root


def said(result) -> list[tuple[str, list[str]]]:
    return [(hit.path, [place.path for place in hit.also_at]) for hit in result.hits]


@pytest.mark.parametrize("retriever", ["bm25", "vector", "hybrid"])
def test_copies_of_a_file_give_one_hit_that_names_the_others(root, retriever):
    result = search(root, "harbour fee dollars May", 1, retriever=retriever, embedder=HashingEmbedder())
    assert said(result) == [("archive/notice.md", ["notice.md", "sent/notice-final.md"])]
    [hit] = result.hits
    chunks = {chunk["id"]: chunk for chunk in rows(root)}
    for place in hit.also_at:
        chunk = chunks[place.id]
        metadata = chunk["metadata"]
        assert chunk["text"] == hit.text
        assert place == Place(place.id, metadata["cite"], metadata["status"], metadata["path"])
        assert place.cite.startswith(f"{place.path}, ")


def test_a_text_that_files_of_other_content_share_is_one_hit(root):
    [appeals, *_] = search(root, "write to the office within ten days of the letter").hits
    assert appeals.heading_path == "Notice › Appeals"
    assert [appeals.path, *(place.path for place in appeals.also_at)] == [
        "archive/notice.md",
        "guide.md",
        "notice.md",
        "sent/notice-final.md",
    ]


def test_the_same_words_under_other_headings_are_hits_of_their_own(root):
    hits = [hit for hit in search(root, "a lamp on the mast").hits if hit.text.startswith("At night")]
    assert len({hit.text for hit in hits}) == 1
    assert sorted(hit.heading_path for hit in hits) == [
        "Questions › Fishing › At night",
        "Questions › Mooring › At night",
    ]
    assert all(hit.also_at == [] for hit in hits)


def test_k_hits_are_k_different_texts_however_many_copies_there_are(tmp_path):
    copies = {f"copies/{n:03}.md": NOTICE for n in range(60)}
    other = {f"other{n}.md": f"# Port {n}\n\nThe harbour of port {n} has a fee.\n" for n in range(4)}
    root = make(tmp_path / "folder", copies | other)
    result = search(root, "harbour fee", 5)
    assert len({hit.text for hit in result.hits}) == len(result.hits) == 5
    assert sorted(len(hit.also_at) for hit in result.hits) == [0, 0, 0, 0, 59]
    assert result.total == len(rows(root))  # the chunks searched, each place counted


def test_the_other_places_are_those_that_the_filters_let_through(root):
    inside = search(root, "harbour fee dollars", 1, Filters(path="*/*"))
    assert said(inside) == [("archive/notice.md", ["sent/notice-final.md"])]
    alone = search(root, "harbour fee dollars", 1, Filters(path="sent/"))
    assert said(alone) == [("sent/notice-final.md", [])]


def test_a_blocked_place_is_named_only_when_blocked_text_is_asked_for(tmp_path):
    root = make(tmp_path / "folder", FILES)
    chunks = rows(root)
    for chunk in chunks:
        if chunk["metadata"]["path"] == "notice.md":
            chunk["metadata"]["status"] = "blocked"
        if chunk["metadata"]["path"] == "sent/notice-final.md":
            chunk["metadata"]["status"] = "flagged"
    rewrite(root, chunks)
    [hit] = search(root, "harbour fee dollars", 1).hits
    assert [(place.path, place.status) for place in hit.also_at] == [("sent/notice-final.md", "flagged")]
    [hit] = search(root, "harbour fee dollars", 1, Filters(status=("accepted", "flagged", "blocked"))).hits
    assert [(place.path, place.status) for place in hit.also_at] == [
        ("notice.md", "blocked"),
        ("sent/notice-final.md", "flagged"),
    ]


def test_a_place_that_does_not_rank_is_named_too(tmp_path):
    """The title of a file is searched with its text. Here only one of the two titles has the word."""
    text = "Ask at the office.\n"
    root = make(tmp_path / "folder", {"a.md": text, "b.md": text})
    chunks = rows(root)
    assert [chunk["text"] for chunk in chunks] == ["Ask at the office."] * 2
    chunks[1]["embedding_text"] = "Moorings\n\nAsk at the office."
    rewrite(root, chunks)
    assert said(search(root, "moorings", retriever="bm25")) == [("b.md", ["a.md"])]


@pytest.mark.parametrize("retriever", ["bm25", "vector", "hybrid"])
def test_all_copies_gives_each_place_as_a_hit_of_its_own(root, retriever):
    asked = dict(retriever=retriever, embedder=HashingEmbedder())
    every = search(root, "harbour fee dollars May", MAX_K, all_copies=True, **asked)
    assert {hit.path for hit in every.hits[:3]} == {"notice.md", "archive/notice.md", "sent/notice-final.md"}
    assert all(hit.also_at == [] for hit in every.hits)
    once = search(root, "harbour fee dollars May", MAX_K, **asked)
    # The hits are the best of each text, with the scores and the ranks that they have among all places.
    texts, best = set(), []
    for hit in every.hits:
        if (hit.text, hit.heading_path) not in texts:
            texts.add((hit.text, hit.heading_path))
            best.append(hit)
    assert [(hit.id, hit.score, hit.ranks) for hit in once.hits] == [
        (hit.id, hit.score, hit.ranks) for hit in best
    ]
    assert (once.total, once.covered, once.note) == (every.total, every.covered, every.note)


def test_a_hit_with_no_other_place_has_an_empty_list(root):
    [hit] = search(root, "boats longer than ten metres").hits[:1]
    assert (hit.path, hit.also_at) == ("guide.md", [])
    assert Hit(**{name: getattr(hit, name) for name in vars(hit) if name != "also_at"}) == hit


def test_the_places_are_found_without_reading_every_chunk(root, monkeypatch):
    served = ServedFolder.open(root)
    read = []
    row = keyword.Stored.row
    monkeypatch.setattr(keyword.Stored, "row", lambda self, place: read.append(place) or row(self, place))
    [hit] = search(served, "harbour fee dollars", 1, retriever="bm25").hits
    assert len(hit.also_at) == 2 and len(read) == 1 and served.on_disk


def expected(served, ranked, k, allowed):
    """What a search gives, worked out by looking at every chunk."""
    allowed, taken, hits = set(allowed), set(), []
    for place in ranked:
        chunk = served.chunks[place]
        key = chunk["text"], chunk["metadata"]["heading_path"]
        if key in taken:
            continue
        taken.add(key)
        others = [
            other["id"]
            for at, other in enumerate(served.chunks)
            if at in allowed and at != place and (other["text"], other["metadata"]["heading_path"]) == key
        ]
        hits.append((chunk["id"], others))
    return hits[:k]


def test_any_folder_gives_what_looking_at_every_chunk_gives(tmp_path):
    """Few words, headings and paths, so that they often meet. From disk and from memory."""
    pytest.importorskip("numpy")
    root = make(tmp_path / "folder", FILES)
    pattern, several = rows(root)[0], 0
    for seed in range(25):
        r = random.Random(seed)
        chunks = []
        for n in range(r.randrange(1, 40)):
            text = " ".join(r.choices(["fee", "harbour", "lamp"], k=r.randrange(1, 3)))
            path = f"{r.choice('ab')}/{r.randrange(4)}.md"
            metadata = pattern["metadata"] | {
                "path": path,
                "cite": f"{path}, line {n}",
                "heading_path": r.choice(["", "One", "One › Two"]),
                "status": r.choice(["accepted", "accepted", "flagged", "blocked"]),
            }
            title = r.choice(["", "fee\n\n", "Port\n\n"])
            chunks.append(
                pattern | {"id": f"c{n}", "text": text, "embedding_text": title + text, "metadata": metadata}
            )
        manifest = json.loads((root / STATE / "manifest.json").read_text("utf8"))
        for number, entry in enumerate(manifest["files"]):
            entry["chunk_ids"] = [chunk["id"] for chunk in chunks] if number == 0 else []
        (root / STATE / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        rewrite(root, chunks)
        shutil.rmtree(root / STATE / "index" / "hashing-64", ignore_errors=True)
        update_index(root, HashingEmbedder())
        disk, memory = ServedFolder.open(root), in_memory(root)
        assert disk.on_disk
        for _ in range(6):
            filters = Filters(
                path=r.choice([None, "a/", "*/1.md"]),
                status=r.choice([("accepted", "flagged"), ("accepted",), ("accepted", "flagged", "blocked")]),
            )
            query, k = r.choice(["fee", "harbour lamp", "port fee"]), r.randrange(1, 12)
            for retriever in ("bm25", "vector", "hybrid"):
                asked = dict(filters=filters, retriever=retriever, embedder=HashingEmbedder())
                found = search(disk, query, k, **asked)
                assert found == search(memory, query, k, **asked)
                every = search(memory, query, MAX_K, all_copies=True, **asked)
                ranked = [memory.by_id[hit.id] for hit in every.hits]
                wanted = expected(memory, ranked, k, memory.allowed(filters))
                assert [(hit.id, [place.id for place in hit.also_at]) for hit in found.hits] == wanted
                several += sum(bool(hit.also_at) for hit in found.hits)
    assert several > 100  # the comparison means something


# ------------------------------------------------------------------------------------------------ the command


def test_the_command_names_the_other_places_under_the_text(root, capsys):
    assert main(["search", str(root), "harbour fee dollars", "--k", "1", "--retriever", "bm25"]) == 0
    [cite, text, also] = capsys.readouterr().out.splitlines()
    assert cite == "1. archive/notice.md, lines 1–16 [accepted]"
    assert text.startswith("Notice Fee The harbour fee rises")
    assert also == "also at: notice.md, lines 1–16 [accepted]; sent/notice-final.md, lines 1–16 [accepted]"


def test_the_command_names_three_places_and_counts_the_rest(tmp_path, capsys):
    root = make(tmp_path / "folder", {f"{n}.md": NOTICE for n in range(8)})
    assert main(["search", str(root), "harbour fee dollars", "--k", "1", "--retriever", "bm25"]) == 0
    [*_, also] = capsys.readouterr().out.splitlines()
    named = "; ".join(f"{n}.md, lines 1–16 [accepted]" for n in (1, 2, 3))
    assert also == f"also at: {named}; and 4 more"


def test_the_command_gives_every_place_with_all_copies_and_as_json(root, capsys):
    asked = ["search", str(root), "harbour fee dollars", "--k", "3", "--retriever", "bm25", "--json"]
    assert main(asked) == 0
    [first, *_] = json.loads(capsys.readouterr().out)["hits"]
    assert [place["path"] for place in first["also_at"]] == ["notice.md", "sent/notice-final.md"]
    assert set(first["also_at"][0]) == {"id", "cite", "status", "path"}
    assert main([*asked, "--all-copies"]) == 0
    hits = json.loads(capsys.readouterr().out)["hits"]
    assert [hit["path"] for hit in hits] == ["archive/notice.md", "notice.md", "sent/notice-final.md"]
    assert all(hit["also_at"] == [] for hit in hits)


# ------------------------------------------------------------------------------------------------- the server


def answer(root, query, k) -> dict:
    """What the server's `search` gives."""
    return _search(ServedFolder.open(root), query, k, {}, HashingEmbedder())


def test_the_server_names_the_other_places_of_a_hit(root):
    [hit] = answer(root, "harbour fee dollars", 1)["hits"]
    assert hit["also_at"] == [
        {"id": place.id, "cite": place.cite, "status": place.status}
        for place in search(root, "harbour fee dollars", 1, embedder=HashingEmbedder()).hits[0].also_at
    ]
    assert [place["cite"] for place in hit["also_at"]] == [
        "notice.md, lines 1–16",
        "sent/notice-final.md, lines 1–16",
    ]
    assert "also_at_more" not in hit


def test_the_server_says_nothing_of_other_places_when_there_are_none(root):
    [hit] = answer(root, "boats longer than ten metres", 1)["hits"]
    assert hit["path"] == "guide.md" and not {"also_at", "also_at_more"} & hit.keys()


def test_the_server_names_some_of_many_places_and_counts_the_rest(tmp_path):
    root = make(tmp_path / "folder", {f"{n:03}.md": NOTICE for n in range(PLACES_LIMIT + 8)})
    [hit] = answer(root, "harbour fee dollars", 1)["hits"]
    assert len(hit["also_at"]) == PLACES_LIMIT and hit["also_at_more"] == 7
    assert hit["also_at"][0]["cite"] == "001.md, lines 1–16"
    exact = make(tmp_path / "exact", {f"{n:03}.md": NOTICE for n in range(PLACES_LIMIT + 1)})
    [hit] = answer(exact, "harbour fee dollars", 1)["hits"]
    assert len(hit["also_at"]) == PLACES_LIMIT and "also_at_more" not in hit


def test_the_description_of_search_says_what_also_at_is():
    said = _described(DESCRIPTION)
    for phrase in ("`also_at`", f"at most {PLACES_LIMIT}", "`also_at_more`", "each with its own `status`"):
        assert phrase in said, phrase


# ---------------------------------------------------------------------------- an older index, and another store


def test_a_keyword_index_of_0_7_4_is_left_alone_and_the_next_run_makes_one_that_knows_the_places(
    tmp_path, monkeypatch
):
    root = make(tmp_path / "folder", FILES)
    stored, wanted = root / STATE / "index" / keyword.NAME, search(root, "harbour fee dollars", 3)
    with monkeypatch.context() as patch:
        patch.setattr(keyword, "FORMAT", "1")  # that of 0.7.4
        rewrite(root, rows(root))
    before = stored.read_bytes()
    served = ServedFolder.open(root)
    assert not served.on_disk
    assert search(served, "harbour fee dollars", 3) == wanted  # from memory, and the same
    assert stored.read_bytes() == before
    changes = folder.index(root, Config(), engines=[]).changes
    assert not (changes.changed or changes.chunks_changed or changes.chunks_added)
    served = ServedFolder.open(root)
    assert served.on_disk and search(served, "harbour fee dollars", 3) == wanted


def test_the_lines_of_the_guide_give_each_text_once(root):
    """The lines of docs/vector-databases.md for a store of one's own, over the hits of a search."""
    page = (Path(__file__).parents[1] / "docs" / "vector-databases.md").read_text(encoding="utf8")
    [lines] = [code for code in re.findall(r"```python\n(.*?)```", page, re.S) if "also_at" in code]
    chunks = {chunk["id"]: chunk for chunk in rows(root)}
    every = search(root, "harbour fee dollars May", MAX_K, retriever="bm25", all_copies=True).hits
    names = {"hits": [chunks[hit.id] for hit in every]}
    exec(lines, names)
    once = search(root, "harbour fee dollars May", MAX_K, retriever="bm25").hits
    assert [hit["id"] for hit in names["once"]] == [hit.id for hit in once]
    ranked = {hit.cite for hit in every}
    assert [set(names["also_at"][hit["id"]]) for hit in names["once"]] == [
        {place.cite for place in hit.also_at} & ranked for hit in once
    ]
    assert any(names["also_at"].values())
