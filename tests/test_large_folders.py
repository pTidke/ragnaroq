"""A folder of very many files: what a run and a server hold in memory does not grow with all that the metadata says.
The numbers are in references/results/2026-12-large-folder.md."""

import gc
import json
import statistics
import sys
import weakref
from pathlib import Path

import pytest
from folder_parts import inside, patch_inside

from ragnaroq import Config, folder
from ragnaroq.semantic.folder import (
    CatalogueEntry,
    FolderMetadata,
    brief,
    documents_in,
    folder_metadata,
    master_json,
)
from ragnaroq.semantic.model import DocumentMetadata
from ragnaroq.serve import FolderNotIndexed, ServedFolder

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")

# Text that looks like the layout of metadata.json: a value may hold any of it.
SLY = '\n  "documents": [\n    {\n    },\n    {\n  ],\n'


def note(number: int) -> str:
    """A document that other files name, that defines a term, and that has values of every kind."""
    return (
        f"# Harbour notice {number}\n\nSee note-{(number + 1) % 9}.md and Circular {number + 1}/2026.\n\n"
        f"\"Berth {number}\" means a place for one ship. The fee is ₹{number + 1},500 for "
        f"FY 2025-26, from 1 April 2025, and it is due on {number + 1} May 2026 under section {number + 10}.\n"
    )


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "folder"
    root.mkdir()
    for number in range(9):
        (root / f"note-{number}.md").write_text(note(number), encoding="utf8")
    (root / "left.txt").write_text("of no format that is read", encoding="utf8")
    return root


def master_of(root) -> bytes:
    return (root / folder.STATE / "metadata.json").read_bytes()


def documents(root) -> list[DocumentMetadata]:
    """The files' own entries, each from its own folder."""
    found = [path.read_bytes() for path in (root / folder.STATE / "files").glob("*/metadata.json")]
    return sorted(map(DocumentMetadata.model_validate_json, found), key=lambda one: one.path)


# --- what a run writes, and holds --------------------------------------------------------------------------


def test_metadata_json_is_what_one_dump_of_all_documents_gives(root):
    folder.index(root, Config(), engines=[])
    data = master_of(root)
    master = FolderMetadata.model_validate_json(data)
    assert data == master.model_dump_json(indent=2, by_alias=True).encode()
    assert len(master.documents) == 9 and master.links and master.glossary
    # each entry is the file's own, whole, with what the folder adds to it
    for own, entry in zip(documents(root), master.documents, strict=True):
        assert own.dates and own.amounts and own.periods and own.references and not own.files
        assert entry.files and entry.model_copy(update={"files": []}) == own


@pytest.mark.parametrize("count", [0, 1, 3])
def test_the_master_file_is_laid_out_as_one_dump_whatever_its_values_hold(root, count):
    folder.index(root, Config(), engines=[])
    whole = {}
    for own in documents(root)[:count]:
        title = own.title.model_copy(update={"text": SLY, "value": SLY})
        whole[own.path] = own.model_copy(update={"title": title})
    listed = [CatalogueEntry(path=path, title=SLY, kind="prose", status="ok") for path in whole]
    in_one = folder_metadata([*whole.values()], {}, listed)
    in_parts = folder_metadata([brief(one) for one in whole.values()], {}, listed)
    data = b"".join(master_json(in_parts, whole.__getitem__))
    assert data == in_one.model_dump_json(indent=2, by_alias=True).encode()


def test_a_brief_leaves_out_what_only_the_entry_shows_and_the_folder_is_the_same(root):
    folder.index(root, Config(), engines=[])
    whole = documents(root)
    briefs = [brief(one) for one in whole]
    assert not any(one.dates or one.periods or one.amounts for one in briefs)
    assert all([found.value for found in one.references] == ["circular 1/2026"] for one in briefs[:1])
    left_out = {"documents"}
    assert folder_metadata(briefs, {}, []).model_dump(exclude=left_out) == folder_metadata(
        whole, {}, []
    ).model_dump(exclude=left_out)


@pytest.mark.parametrize("again", [False, True], ids=["first run", "nothing to do"])
def test_a_run_holds_the_whole_metadata_of_few_documents_at_once(root, monkeypatch, again):
    if again:
        folder.index(root, Config(), engines=[])
    real, held, most = inside._load_metadata, [], []

    def loading(*args):
        loaded = real(*args)
        held.extend(weakref.ref(date) for date in loaded.dates)
        gc.collect()
        most.append(sum(date() is not None for date in held))
        return loaded

    patch_inside(monkeypatch, "_load_metadata", loading)
    folder.index(root, Config(), engines=[])
    assert len(most) == 18  # each document is read when it is done, and once more to be written
    assert max(most) <= 3 * max(len(one.dates) for one in documents(root))


def test_a_run_whose_stored_metadata_goes_away_before_it_is_written_stops(root, monkeypatch):
    """As when the chunks of a file go away: the last index stays, and the next run reads the file again."""
    folder.index(root, Config(), engines=[])
    before = master_of(root)
    gone = root / folder.STATE / "files" / folder.file_id("note-4.md") / "metadata.json"
    real = inside._write_chunks

    def write_chunks(*args):
        gone.unlink()
        return real(*args)

    with monkeypatch.context() as patched:
        patch_inside(patched, "_write_chunks", write_chunks)
        with pytest.raises(OSError, match="the metadata of note-4.md is gone"):
            folder.index(root, Config(), engines=[])
    assert master_of(root) == before
    report = folder.index(root, Config(), engines=[])
    assert [step.path for step in report.steps if step.action == "read"] == ["note-4.md"]
    assert master_of(root) == before


# --- what a server reads of it -----------------------------------------------------------------------------


def parts(data: bytes, size: int) -> list[bytes]:
    return [data[start : start + size] for start in range(0, len(data), size)]


@pytest.mark.parametrize("size", [1, 7, 4096, 1 << 30])
def test_the_documents_of_a_master_file_are_found_one_at_a_time(root, size):
    folder.index(root, Config(), engines=[])
    data = master_of(root)
    found = [json.loads(one) for one in documents_in(parts(data, size))]
    assert found == json.loads(data)["documents"] and len(found) == 9


def test_no_value_is_taken_for_the_layout(root):
    folder.index(root, Config(), engines=[])
    own = documents(root)[0]
    sly = own.model_copy(update={"title": own.title.model_copy(update={"text": SLY})})
    listed = [CatalogueEntry(path=SLY, title=SLY, kind="prose", status="ok")]
    data = b"".join(master_json(folder_metadata([sly], {}, listed), lambda _: sly))
    assert [json.loads(one)["title"]["text"] for one in documents_in([data])] == [SLY]
    empty = b"".join(master_json(folder_metadata([], {}, listed), None))
    assert [*documents_in([empty])] == []


def test_a_master_file_that_ends_early_or_is_laid_out_otherwise_is_not_taken_for_a_short_one(root):
    folder.index(root, Config(), engines=[])
    data = master_of(root)
    end = data.index(b'\n  "links": [')
    for broken in (b"", b"{}", data[: end // 2], data[: end - 6], json.dumps(json.loads(data)).encode()):
        with pytest.raises(ValueError, match="documents"):
            [*documents_in([broken])]


def test_the_list_of_documents_is_made_without_holding_them_all(root):
    folder.index(root, Config(), engines=[])
    served = ServedFolder.open(root)
    listed = served.listed
    assert "documents" not in vars(served)
    assert [one["path"] for one in listed] == [f"note-{number}.md" for number in range(9)]
    for row, document in zip(listed, served.documents, strict=True):
        assert row == {
            "path": document["path"],
            "title": document["title"]["text"],
            "kind": document["kind"]["value"],
            "issuer": [],
            "parties": [],
            "dates": [date["value"] for date in document["dates"]],
        }
        assert row["dates"]


def test_a_metadata_json_laid_out_otherwise_is_listed_all_the_same(root):
    """As by a tool that wrote it anew. It is then read whole, as it was before."""
    folder.index(root, Config(), engines=[])
    listed = ServedFolder.open(root).listed
    path = root / folder.STATE / "metadata.json"
    path.write_text(json.dumps(json.loads(path.read_bytes())), encoding="utf8")
    assert ServedFolder.open(root).listed == listed


def test_a_folder_without_a_keyword_index_lists_the_same(root):
    folder.index(root, Config(), engines=[])
    listed = ServedFolder.open(root).listed
    (root / folder.STATE / "index" / "keyword.sqlite").unlink()
    served = ServedFolder.open(root)
    assert not served.on_disk and served.listed == listed


def test_a_list_from_a_broken_metadata_json_says_run_index(root):
    folder.index(root, Config(), engines=[])
    path = root / folder.STATE / "metadata.json"
    data = path.read_bytes()
    wrong = data.replace(b'"title": {', b'"title": 3, "other": {')
    for broken in (data[: len(data) // 2], wrong):
        path.write_bytes(broken)
        with pytest.raises(FolderNotIndexed, match="metadata.json cannot be read"):
            ServedFolder.open(root).listed  # noqa: B018


# --- the report ------------------------------------------------------------------------------------

REPORT = Path(__file__).parent.parent / "references" / "results" / "2026-12-large-folder.md"


def test_the_report_on_large_folders_copies_its_numbers():
    text, numbers = REPORT.read_text("utf8"), json.loads(REPORT.with_suffix(".json").read_text("utf8"))
    steps = numbers["steps"]
    for size in ("200", "2000", "20000"):
        table = text.split(f"### {int(size):,} files, {numbers['chunks'][size]:,} chunks\n")[1].split("\n#")[0]
        for step in steps["0.7.5"][size][0]:
            cells = [f"`{step}`"]
            for version in ("0.7.5", "after 0.7.5"):
                runs = [run[step] for run in steps[version][size]]
                seconds, memory = (statistics.mean(column) for column in zip(*runs, strict=True))
                cells += [f"{seconds:.2f}", f"{memory:,.0f}"]
            assert f"| {' | '.join(cells)} |" in table
    for name, size in numbers["bytes"]["20000"].items():
        if size > 1e6:
            sizes = [f"{numbers['bytes'][files][name] / 1e6:,.1f}" for files in ("200", "2000", "20000")]
            assert f"| `{name}` | {' | '.join(sizes)} |" in text
