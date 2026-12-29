"""`ragnaroq status`: how the files of an indexed folder are, why some need a person, and what its search indexes
cover."""

import json
import os
import shutil
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from test_folder import DEMO, an_interrupt_after_installing, entries, file_folder, run
from test_folder_retry import Late, register
from test_folder_steps import everything

from ragnaroq import __version__, status
from ragnaroq.cli import main
from ragnaroq.config import Config
from ragnaroq.folder import STATE
from ragnaroq.model import Document
from ragnaroq.policy import needs_review
from ragnaroq.serve import FolderNotIndexed
from ragnaroq.serve.embed import DEFAULT, LocalEmbedder
from ragnaroq.serve.index import update_index

DAY = 86_400
WHEN = 1_797_968_800  # 2026-12-22 19:46:40 UTC


@pytest.fixture
def demo(tmp_path):
    root = tmp_path / "demo"
    shutil.copytree(DEMO, root)
    (root / "empty.md").write_bytes(b"")
    run(root)
    os.utime(root / STATE / "manifest.json", (WHEN, WHEN))
    return root


REVIEW = {
    "deck.pptx": {"image.no-description": 1},
    "deductions.json": {"json.duplicate-key": 1},
    "guide.docx": {"docx.comments": 1, "docx.tracked-changes": 1},
    "notice.html": {"image.no-description": 1, "image.remote-not-fetched": 1},
    "rates-nocache.xlsx": {"xlsx.no-cached-value": 1},
    "rates.csv": {"encoding.guessed": 1},
    "rates.xlsx": {"xlsx.format-unknown": 1, "xlsx.hidden": 1},
}
BOMB = "bomb.xml declares entities or a DTD, which are not read."


def test_status_of_an_indexed_folder(demo):
    found = status.look(demo)
    assert found.model_dump() == {
        "folder": str(demo),
        "state_dir": None,
        "indexed_at": "2026-12-22T19:46:40Z",
        "ragnaroq": __version__,
        "settings": json.loads((demo / STATE / "manifest.json").read_text(encoding="utf8"))["settings"],
        "files": {"ok": 2, "review": 7, "failed": 1, "skipped": 13},
        "skipped": {"unsupported": 12, "empty": 1},
        "chunks": {"accepted": 16, "flagged": 4, "blocked": 0},
        "keyword_index": "whole",
        "vector_indexes": [],
        "failed": {"bomb.xml": BOMB},
        "review": REVIEW,
        "decisions": {"entries": 0, "seen": 0},
        "decisions_error": "",
    }


def test_status_in_words(demo):
    lines = status.lines(status.look(demo), now=WHEN + 3 * DAY + 5)
    assert lines[:7] == [
        f"{demo}: indexed 3 days ago (2026-12-22 19:46 UTC) by ragnaroq {__version__}",
        "files: 2 ok, 7 review, 1 failed, 13 skipped (12 unsupported, 1 empty)",
        "chunks: 16 accepted, 4 flagged, 0 blocked",
        "settings: the defaults; OCR off",
        "keyword index: covers every chunk",
        "vector index: none",
        f"failed   bomb.xml: {BOMB}",
    ]
    assert lines[7:] == [
        f"review   {path}: {', '.join(f'{rule} {count}' for rule, count in rules.items())}"
        for path, rules in REVIEW.items()
    ] + [f"ragnaroq review {demo} lists what to compare with the page"]


@pytest.mark.parametrize(
    ("seconds", "said"),
    [
        (-5, "just now"),  # the clock was put back
        (59, "just now"),
        (60, "1 minute ago"),
        (3_599, "59 minutes ago"),
        (3_600, "1 hour ago"),
        (2 * DAY - 1, "1 day ago"),
        (1_200 * DAY, "1,200 days ago"),
    ],
)
def test_the_age_of_the_index(demo, seconds, said):
    assert f" indexed {said} (" in status.lines(status.look(demo), now=WHEN + seconds)[0]


def test_the_command_prints_it_in_words_or_as_json(demo, capsys):
    assert main(["status", str(demo)]) == 0
    printed = capsys.readouterr()
    assert printed.out.splitlines()[1:] == status.lines(status.look(demo))[1:] and printed.err == ""
    assert main(["status", str(demo), "--json"]) == 0
    (line,) = capsys.readouterr().out.splitlines()
    assert json.loads(line) == status.look(demo).model_dump()


def test_the_reasons_agree_with_the_status_of_every_file(demo):
    """A file has reasons when, and only when, its status is `review`."""
    report = run(demo)
    for entry in report.manifest.files:
        if entry.status in ("ok", "review"):
            stored = (file_folder(demo, entry) / "document.json").read_bytes()
            assert needs_review(Document.model_validate_json(stored)) == (
                entry.path in status.look(demo).review
            )


def test_a_document_that_cannot_be_read_is_said_so(demo):
    (file_folder(demo, entries(run(demo))["rates.csv"]) / "document.json").write_text("{", encoding="utf8")
    found = status.look(demo)
    assert found.review["rates.csv"] is None
    assert "review   rates.csv: its document.json cannot be read" in status.lines(found)


def test_a_file_that_a_run_under_way_has_read_again(tmp_path, monkeypatch):
    """What the last run said of it is still in the manifest, but its new reading has nothing to review."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.pdf").write_bytes(register(2))
    (root / "b.pdf").write_bytes(register(3))
    run(root, engines=[])
    with monkeypatch.context() as killed:
        an_interrupt_after_installing(killed, {"a.pdf"})
        with pytest.raises(KeyboardInterrupt):
            run(root, Config(jobs=1), engines=[Late()])
    found = status.look(root)
    assert found.review == {"a.pdf": {}, "b.pdf": {"crosscheck.not-run": 3}}
    assert "review   a.pdf: nothing any more: it was read again, by a run that has not ended" in status.lines(
        found
    )


def test_status_says_when_the_keyword_index_is_missing_or_old(demo):
    where = demo / STATE / "index" / "keyword.sqlite"
    old = where.read_bytes()
    where.unlink()
    found = status.look(demo)
    assert found.keyword_index == "missing" and found.chunks == {"accepted": 16, "flagged": 4, "blocked": 0}
    assert (
        f"keyword index: none, so each search reads every chunk; run: ragnaroq index {demo}"
        in status.lines(found)
    )
    (demo / "readme.md").write_text("# Read me\n\nOther words.\n", encoding="utf8")
    run(demo)
    assert status.look(demo).keyword_index == "whole"
    where.write_bytes(old)
    found = status.look(demo)
    assert found.keyword_index == "stale"
    assert (
        f"keyword index: of another version, damaged, or not of these chunks, so each search reads them all; run: ragnaroq index {demo}"
        in status.lines(found)
    )


def test_status_says_what_each_vector_index_covers(demo, monkeypatch):
    pytest.importorskip("numpy")
    from fakes_embed import HashingEmbedder

    class AsDefault(HashingEmbedder):
        key = LocalEmbedder().key

    class AsE5(HashingEmbedder):
        key = LocalEmbedder(pin="multilingual-e5-small").key

    for embedder in (HashingEmbedder(), AsDefault(), AsE5()):
        update_index(demo, embedder)
    whole = sorted(
        [(AsDefault.key, DEFAULT, 20), (AsE5.key, "multilingual-e5-small", 20), (HashingEmbedder.key, "", 20)]
    )
    assert [(i.key, i.model, i.covered) for i in status.look(demo).vector_indexes] == whole
    (demo / "readme.md").write_text("# Read me\n\nOther words.\n", encoding="utf8")
    kept = len(entries(run(demo))["readme.md"].chunk_ids)
    (demo / STATE / "index" / AsE5.key / "rows.jsonl").write_text("{", encoding="utf8")
    (demo / STATE / "index" / ".half-written").mkdir()
    monkeypatch.setitem(sys.modules, "numpy", None)  # it needs none
    found = status.look(demo)
    total = sum(found.chunks.values())
    covered = total - kept
    assert {i.model: i.covered for i in found.vector_indexes} == {
        DEFAULT: covered,
        "multilingual-e5-small": None,
        "": covered,
    }
    again = f"ragnaroq index {demo} --embed"
    lines = status.lines(found)
    assert f"vector index of {DEFAULT}: covers {covered} of {total} chunks; run: {again}" in lines
    assert (
        f"vector index of multilingual-e5-small: cannot be read; run: {again} --embed-model multilingual-e5-small"
        in lines
    )
    assert f"vector index of {HashingEmbedder.key}: covers {covered} of {total} chunks" in lines


def test_status_writes_nothing(demo, capsys):
    before = everything(demo)
    assert main(["status", str(demo)]) == 0
    assert everything(demo) == before


@pytest.mark.parametrize("options", [[], ["--json"]])
def test_a_folder_that_is_not_indexed(tmp_path, capsys, options):
    assert main(["status", str(tmp_path), *options]) == 1
    printed = capsys.readouterr()
    assert printed.out == "" and json.loads(printed.err)["error"].endswith(f"run: ragnaroq index {tmp_path}")
    with pytest.raises(FolderNotIndexed, match="no such folder"):
        status.look(tmp_path / "nowhere")


def test_a_folder_whose_name_is_not_utf8(tmp_path, capsys):
    """As an old disk or archive has them: a name in Latin-1."""
    root = tmp_path / os.fsdecode(b"dossi\xe9")
    try:
        root.mkdir()
    except OSError:
        pytest.skip("this file system takes only names in UTF-8")
    (root / "a.md").write_text("# A\n\nWords.\n", encoding="utf8")
    run(root, Config())
    assert main(["status", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["folder"] == str(root)
    assert main(["status", str(root)]) == 0
    assert f"{tmp_path}/dossi\\xe9: indexed" in capsys.readouterr().out


def test_names_are_printed_without_control_characters(tmp_path, capsys):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a\x1b[31m.json").write_text("not json", encoding="utf8")
    run(root, Config())
    assert main(["status", str(root)]) == 0
    printed = capsys.readouterr().out
    assert "failed   a\\x1b[31m.json: " in printed and "\x1b" not in printed
