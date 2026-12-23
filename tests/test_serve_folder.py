"""The served folder: a read-only view of an indexed folder, reloaded when the index changes."""

import hashlib
import json
import shlex
import sys

import pytest

from ragnaroq import Config, folder
from ragnaroq.folder import STATE, file_id
from ragnaroq.serve import DocumentPage, FolderNotIndexed, ServedFolder

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

NOTES = (
    "# Notes\n\nThe invoice total is due on 2026-03-01.\nAcme Ltd issued it.\n\n"
    "## Terms\n\nPayment within thirty days.\n"
)
DATA = "item,amount\npaper,12\nink,30\n"


def index(root):
    return folder.index(root, Config(), engines=[])


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "folder"
    root.mkdir()
    (root / "notes.md").write_text(NOTES, encoding="utf8")
    (root / "data.csv").write_text(DATA, encoding="utf8")
    index(root)
    return root


def mtimes(root):
    return {str(path.relative_to(root)): path.stat().st_mtime_ns for path in sorted(root.rglob("*"))}


def put(path, data):
    """`data` in the place of the file `path`, as a run puts it there: a new file, moved in."""
    part = path.with_name(path.name + ".new")
    part.write_bytes(data)
    part.replace(path)


def assert_run_index(caught, root):
    message = str(caught.value)
    assert "\n" not in message
    assert message.endswith(f"run: ragnaroq index {root}")


def served_chars(page):
    """The characters the page takes as the server sends it: JSON, keys and punctuation included."""
    rows = [{"id": i, "cite": cite, "text": text, "status": status} for i, text, cite, status in page.lines]
    served = {"path": page.path, "lines": rows, "next_line": page.next_line}
    return len(json.dumps(served, ensure_ascii=False))


def flag(root, path, place):
    """Mark the line at `place` of the stored reading of `path` flagged."""
    stored = root / STATE / "files" / file_id(path) / "document.json"
    document = json.loads(stored.read_text(encoding="utf8"))
    document["pages"][0]["lines"][place]["status"] = "flagged"
    stored.write_text(json.dumps(document), encoding="utf8")


def test_open_reads_chunks_documents_and_stamp(root):
    served = ServedFolder.open(str(root))
    state = root / STATE
    lines = (state / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    assert served.root == root
    assert len(served.chunks) == len(lines) == 3
    assert [chunk["id"] for chunk in served.chunks] == [json.loads(line)["id"] for line in lines]
    for chunk in served.chunks:
        assert served.chunks[served.by_id[chunk["id"]]] is chunk
    assert [document["path"] for document in served.documents] == ["data.csv", "notes.md"]
    assert served.documents[1]["title"]["text"] == "Notes"
    assert served.stamp == hashlib.sha256((state / "manifest.json").read_bytes()).hexdigest()


def test_open_an_unindexed_folder_says_run_index(tmp_path):
    (tmp_path / "notes.md").write_text(NOTES, encoding="utf8")
    with pytest.raises(FolderNotIndexed, match="run: ragnaroq index") as caught:
        ServedFolder.open(tmp_path)
    assert_run_index(caught, tmp_path)


def test_the_index_command_it_gives_is_quoted_for_the_shell(tmp_path):
    spaced = tmp_path / "My Drive" / "it's here"
    spaced.mkdir(parents=True)
    (spaced / "notes.md").write_text(NOTES, encoding="utf8")
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(spaced)
    message = str(caught.value)
    assert message.startswith(f"{spaced}: ")  # the folder as it is, then the command to type
    command = message.split("; run: ", 1)[1]
    assert command == f"ragnaroq index {shlex.quote(str(spaced))}"
    assert shlex.split(command) == ["ragnaroq", "index", str(spaced)]  # one folder argument


def test_a_path_that_is_no_folder_of_documents_says_what_to_give_instead(root, tmp_path):
    # A path that is not there, or a file, gets no advice to index it: indexing it would fail too.
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(tmp_path / "missing")
    assert str(caught.value) == f"{tmp_path / 'missing'}: no such folder"
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(root / "notes.md")
    assert (
        str(caught.value) == f"{root / 'notes.md'} is a file, not a folder; search the folder that holds it"
    )
    # The index's own folder: indexing it would index the index; the folder it is in is what to give.
    for given in (root / STATE, root / STATE / "files"):
        with pytest.raises(FolderNotIndexed) as caught:
            ServedFolder.open(given)
        message = str(caught.value)
        assert "\n" not in message and "run: ragnaroq index" not in message
        assert message == (
            f"{given} is inside the index ragnaroq keeps for a folder; give that folder instead: "
            f"{shlex.quote(str(root))}"
        )
    # A folder of documents that holds a manifest.json of its own is no index.
    own = tmp_path / "web"
    own.mkdir()
    (own / "manifest.json").write_text("{}", encoding="utf8")
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(own)
    assert_run_index(caught, own)
    assert not (root / STATE / STATE).exists()


def test_open_an_old_manifest_says_run_index(root):
    path = root / STATE / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf8"))
    manifest["schema_version"] = "0.4.1"
    path.write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(FolderNotIndexed, match="run: ragnaroq index") as caught:
        ServedFolder.open(root)
    assert "0.4.1" in str(caught.value)
    assert_run_index(caught, root)


def test_a_broken_metadata_json_says_run_index_in_one_line(root):
    state = root / STATE
    for broken in ('{"documents": [', '{"catalogue": 3}'):  # not JSON, and a validation error, which is long
        (state / "metadata.json").write_text(broken, encoding="utf8")
        served = ServedFolder.open(root)  # no search needs it, so it is read when it is asked for
        assert served.top("invoice", 1)
        with pytest.raises(FolderNotIndexed, match="metadata.json") as caught:
            served.documents  # noqa: B018
        assert_run_index(caught, root)
    (state / "metadata.json").unlink()
    with pytest.raises(FolderNotIndexed, match="metadata.json") as caught:
        ServedFolder.open(root)
    assert_run_index(caught, root)


def test_open_a_broken_index_with_no_keyword_index_says_run_index_in_one_line(root):
    state = root / STATE
    (state / "index" / "keyword.sqlite").unlink()
    for name, broken in (("metadata.json", '{"documents": ['), ("chunks.jsonl", '{"id": 3}\n')):
        whole = (state / name).read_bytes()
        (state / name).write_text(broken, encoding="utf8")
        with pytest.raises(FolderNotIndexed, match=name) as caught:
            ServedFolder.open(root)
        assert_run_index(caught, root)
        (state / name).write_bytes(whole)


def test_fresh_keeps_the_last_load_while_files_are_half_written(root):
    served = ServedFolder.open(root)
    state = root / STATE
    chunks, manifest = state / "chunks.jsonl", state / "manifest.json"
    whole = chunks.read_bytes()
    for cut in (len(whole) // 2, whole.index(b"\n") + 1):  # inside a line, then after the first chunk
        put(chunks, whole[:cut])
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        assert served.fresh() is served
        assert len(served.top("notes item amount", 3)) == 3
    assert len(served.chunks) == 3


def test_fresh_reloads_after_a_new_index(root):
    served = ServedFolder.open(root)
    assert served.fresh() is served  # the manifest is unchanged
    (root / "more.md").write_text("# More\n\nA second note about ink.\n", encoding="utf8")
    index(root)
    again = served.fresh()
    assert again is not served
    assert again.stamp != served.stamp
    assert "more.md" in [document["path"] for document in again.documents]
    assert len(again.chunks) == 4
    assert again.fresh() is again


def test_open_writes_nothing(root):
    before = mtimes(root)
    served = ServedFolder.open(root)
    served.fresh()
    served.document_page("notes.md")
    assert mtimes(root) == before
    (root / "more.md").write_text("# More\n\nA second note about ink.\n", encoding="utf8")
    index(root)
    before = mtimes(root)
    assert served.fresh() is not served  # a reload writes nothing either
    assert mtimes(root) == before


def test_document_page_pages_by_chars_with_line_ids_and_cites(root):
    flag(root, "notes.md", 3)
    served = ServedFolder.open(root)
    whole = served.document_page("notes.md")
    assert whole == DocumentPage(
        "notes.md",
        [
            ("p1-l1", "Notes", "notes.md, line 1", "accepted"),
            (
                "p1-l2",
                "The invoice total is due on 2026-03-01. Acme Ltd issued it.",
                "notes.md, lines 3–4",
                "accepted",
            ),
            ("p1-l3", "Terms", "notes.md, line 6", "accepted"),
            ("p1-l4", "Payment within thirty days.", "notes.md, line 8", "flagged"),
        ],
        None,
    )
    assert served.document_page("data.csv").lines[3] == (
        "p1-l4",
        "12",
        "data.csv, row 2, amount",
        "accepted",
    )

    two = served_chars(DocumentPage("notes.md", whole.lines[:2], 2))  # ids, cites and JSON count too
    first = served.document_page("notes.md", max_chars=two + 10)
    assert first == DocumentPage("notes.md", whole.lines[:2], 2) and served_chars(first) <= two + 10
    rest = served.document_page("notes.md", from_line=first.next_line, max_chars=two + 10)
    assert rest == DocumentPage("notes.md", whole.lines[2:], None)
    assert served.document_page("notes.md", max_chars=two - 1).lines == whole.lines[:1]

    narrow = served.document_page("notes.md", from_line=1, max_chars=178)  # a longer line is cut
    assert narrow == DocumentPage(
        "notes.md",
        [("p1-l2", "The invoice total [cut: 42 more characters]", "notes.md, lines 3–4", "accepted")],
        2,
    )
    assert served_chars(narrow) <= 178
    tiny = served.document_page("notes.md", max_chars=10)  # even the cite does not fit: no text
    assert tiny.lines == [("p1-l1", "[cut: 5 more characters]", "notes.md, line 1", "accepted")]
    assert tiny.next_line == 1

    assert served.document_page("notes.md", from_line=4) == DocumentPage("notes.md", [], None)
    with pytest.raises(ValueError, match="not a document"):
        served.document_page("missing.md")
    for bad in ({"from_line": -1}, {"max_chars": 0}):
        with pytest.raises(ValueError):
            served.document_page("notes.md", **bad)


def test_document_page_keeps_a_page_of_many_cells_within_max_chars(tmp_path):
    root = tmp_path / "grid"
    root.mkdir()
    rows = ["a,b,c,d,e", *(",".join(str(row * 5 + column) for column in range(5)) for row in range(300))]
    (root / "grid.csv").write_text("\n".join(rows) + "\n", encoding="utf8")
    index(root)
    served = ServedFolder.open(root)
    whole = served.document_page("grid.csv", max_chars=1_000_000)
    assert len(whole.lines) == 1_505 and whole.next_line is None
    pages, from_line = [], 0
    while from_line is not None:  # each cell is a short text with a longer id, cite and status
        page = served.document_page("grid.csv", from_line=from_line, max_chars=2_000)
        assert page.lines and served_chars(page) <= 2_000
        pages.append(page.lines)
        from_line = page.next_line
    assert [line for lines in pages for line in lines] == whole.lines


def test_document_page_cuts_a_line_longer_than_the_page(tmp_path):
    root = tmp_path / "long"
    root.mkdir()
    (root / "long.md").write_text("# Long\n\n" + "word " * 6_000 + "\n", encoding="utf8")
    index(root)
    served = ServedFolder.open(root)
    first = served.document_page("long.md")
    assert [line[0] for line in first.lines] == ["p1-l1"] and first.next_line == 1
    page = served.document_page("long.md", from_line=1)
    assert page.next_line is None  # the rest of the line is not served, and paging moves on
    [(line_id, text, cite, status)] = page.lines
    assert (line_id, cite, status) == ("p1-l2", "long.md, line 3", "accepted")
    kept, note = text.split(" [cut: ")
    assert kept == ("word " * 6_000)[: len(kept)] and note == f"{29_999 - len(kept):,} more characters]"
    assert 19_000 < served_chars(page) <= 20_000


def test_document_page_leaves_out_blocked_and_excluded_lines(root):
    served = ServedFolder.open(root)
    path = root / STATE / "files" / file_id("notes.md") / "document.json"
    document = json.loads(path.read_text(encoding="utf8"))
    lines = document["pages"][0]["lines"]
    lines[1]["status"] = "blocked"
    lines[2]["excluded"] = "a repeated header"
    path.write_text(json.dumps(document), encoding="utf8")
    assert [line[0] for line in served.document_page("notes.md").lines] == ["p1-l1", "p1-l4"]
