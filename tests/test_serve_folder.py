"""The served folder: a read-only view of an indexed folder, reloaded when the index changes."""

import hashlib
import json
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


def assert_run_index(caught, root):
    message = str(caught.value)
    assert "\n" not in message
    assert message.endswith(f"run: ragnaroq index {root}")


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
    with pytest.raises(FolderNotIndexed, match="run: ragnaroq index") as caught:
        ServedFolder.open(tmp_path / "missing")
    assert_run_index(caught, tmp_path / "missing")


def test_open_an_old_manifest_says_run_index(root):
    path = root / STATE / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf8"))
    manifest["schema_version"] = "0.4.1"
    path.write_text(json.dumps(manifest), encoding="utf8")
    with pytest.raises(FolderNotIndexed, match="run: ragnaroq index") as caught:
        ServedFolder.open(root)
    assert "0.4.1" in str(caught.value)
    assert_run_index(caught, root)


def test_open_a_broken_index_says_run_index_in_one_line(root):
    state = root / STATE
    (state / "metadata.json").write_text('{"documents": [', encoding="utf8")
    with pytest.raises(FolderNotIndexed, match="metadata.json") as caught:
        ServedFolder.open(root)
    assert_run_index(caught, root)
    (state / "metadata.json").write_text('{"catalogue": 3}', encoding="utf8")  # a validation error is long
    with pytest.raises(FolderNotIndexed, match="metadata.json") as caught:
        ServedFolder.open(root)
    assert_run_index(caught, root)


def test_fresh_keeps_the_last_load_while_files_are_half_written(root):
    served = ServedFolder.open(root)
    state = root / STATE
    chunks, manifest = state / "chunks.jsonl", state / "manifest.json"
    whole = chunks.read_bytes()
    for cut in (len(whole) // 2, whole.index(b"\n") + 1):  # inside a line, then after the first chunk
        chunks.write_bytes(whole[:cut])
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        assert served.fresh() is served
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
    served = ServedFolder.open(root)
    whole = served.document_page("notes.md")
    assert whole == DocumentPage(
        "notes.md",
        [
            ("p1-l1", "Notes", "notes.md, lines 1–1"),
            ("p1-l2", "The invoice total is due on 2026-03-01. Acme Ltd issued it.", "notes.md, lines 3–4"),
            ("p1-l3", "Terms", "notes.md, lines 6–6"),
            ("p1-l4", "Payment within thirty days.", "notes.md, lines 8–8"),
        ],
        None,
    )
    assert served.document_page("data.csv").lines[3] == ("p1-l4", "12", "data.csv, row 2, amount")

    first = served.document_page("notes.md", max_chars=64)  # 5 + 59 characters fit, 5 more do not
    assert [line[0] for line in first.lines] == ["p1-l1", "p1-l2"] and first.next_line == 2
    rest = served.document_page("notes.md", from_line=first.next_line, max_chars=64)
    assert first.lines + rest.lines == whole.lines and rest.next_line is None

    narrow = served.document_page("notes.md", max_chars=10)  # a longer line comes whole, alone
    assert [line[0] for line in narrow.lines] == ["p1-l1"] and narrow.next_line == 1
    alone = served.document_page("notes.md", from_line=1, max_chars=10)
    assert [line[0] for line in alone.lines] == ["p1-l2"] and alone.next_line == 2

    assert served.document_page("notes.md", from_line=4) == DocumentPage("notes.md", [], None)
    with pytest.raises(ValueError, match="not a document"):
        served.document_page("missing.md")
    for bad in ({"from_line": -1}, {"max_chars": 0}):
        with pytest.raises(ValueError):
            served.document_page("notes.md", **bad)


def test_document_page_leaves_out_blocked_and_excluded_lines(root):
    served = ServedFolder.open(root)
    path = root / STATE / "files" / file_id("notes.md") / "document.json"
    document = json.loads(path.read_text(encoding="utf8"))
    lines = document["pages"][0]["lines"]
    lines[1]["status"] = "blocked"
    lines[2]["excluded"] = "a repeated header"
    path.write_text(json.dumps(document), encoding="utf8")
    assert [line[0] for line in served.document_page("notes.md").lines] == ["p1-l1", "p1-l4"]
