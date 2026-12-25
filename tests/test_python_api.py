"""What `ragnaroq` gives to Python: `index`, `convert` and `write` do what the commands of the same names do."""

import json
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import ragnaroq
from ragnaroq import Config, ConversionError, Document, convert, write
from ragnaroq.cli import main
from ragnaroq.readers import ReaderUnavailable

DEMO = Path(__file__).parent.parent / "references" / "demo"
ONE_OF_EACH = [
    "deck.pptx",
    "deductions.json",
    "guide.docx",
    "notice.html",
    "notice.xml",
    "rates.csv",
    "rates.xlsx",
    "readme.md",
]
posix = pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")


def _written(out: Path) -> dict[str, bytes]:
    """Every file under `out`, but for the time that document.json was made."""
    files = {path.relative_to(out).as_posix(): path.read_bytes() for path in out.rglob("*") if path.is_file()}
    document = json.loads(files["document.json"])
    del document["created_at"]
    return {**files, "document.json": json.dumps(document).encode()}


# ---- index


@posix
def test_index_from_python_leaves_a_folder_as_the_command_does(tmp_path, capsys):
    from ragnaroq import IndexReport, index

    folder = tmp_path / "docs"
    shutil.copytree(DEMO, folder)
    report = index(folder, engines=[])  # no Config: the defaults of the command
    assert isinstance(report, IndexReport)
    assert [file.path for file in report.manifest.files if file.status == "failed"] == ["bomb.xml"]
    assert report.failed == 1 and report.needs_review

    capsys.readouterr()
    assert main(["index", str(folder), "--ocr", "none"]) == 1  # for bomb.xml
    skipped = sum(file.status == "skipped" for file in report.manifest.files)
    taken = len(report.manifest.files) - skipped
    # the settings are the same, so the command has nothing to read or to cut again
    assert re.search(rf": {taken} reused, {skipped} skipped ", capsys.readouterr().err)


@posix
def test_index_from_python_says_what_stops_it(tmp_path):
    from ragnaroq import FolderError, index

    with pytest.raises(FolderError, match="is not a folder"):
        index(tmp_path / "nowhere")


# ---- convert and write


@pytest.mark.parametrize("name", ONE_OF_EACH)
def test_convert_and_write_give_the_files_of_the_command_for_every_format(name, tmp_path):
    assert main(["convert", str(DEMO / name), "--out", str(tmp_path / "command")]) in (0, 2)
    document = convert(DEMO / name)
    assert document.source.filename == name
    files = write(document, tmp_path / "python")
    assert set(files) == {"document", "markdown", "chunks", "metadata"}
    assert _written(tmp_path / "python") == _written(tmp_path / "command")


def test_a_document_keeps_its_pictures_until_it_is_written(tmp_path):
    document = convert(DEMO / "guide.docx")
    before = document.model_dump_json()
    write(document, tmp_path / "one")
    [picture] = (tmp_path / "one" / "images").iterdir()
    assert picture.stat().st_size
    write(document, tmp_path / "two")  # writing takes nothing from it
    assert _written(tmp_path / "two") == _written(tmp_path / "one")

    stored = Document.model_validate_json(before)  # the JSON holds no picture, so none is saved
    write(stored, tmp_path / "three")
    assert not (tmp_path / "three" / "images").exists()


def test_bytes_are_told_by_their_content_or_by_the_name_given_with_them():
    word = (DEMO / "guide.docx").read_bytes()
    assert convert(word).source.filename == "document.docx"
    assert convert(word, filename="guide.docx").source.filename == "guide.docx"
    table = (DEMO / "rates.csv").read_bytes()
    assert convert(table, filename="rates.csv").pages[0].tables
    with pytest.raises(ConversionError, match="filename") as raised:
        convert(table)  # nothing in a CSV file says that it is one
    assert raised.value.rule == "format.unknown"


def test_a_file_that_cannot_be_read_raises_one_error_with_its_rule(tmp_path):
    with pytest.raises(ConversionError, match="entities or a DTD") as raised:
        convert(DEMO / "bomb.xml")
    assert raised.value.rule == "xml.entities"

    note = tmp_path / "note.txt"
    note.write_text("hello", encoding="utf8")
    with pytest.raises(ConversionError, match="note.txt is not a format RAGnaroq reads: pdf, docx") as raised:
        convert(note)
    assert raised.value.rule == "format.unknown"

    with pytest.raises(ConversionError, match="it was stopped") as raised:  # the limits of the command hold
        convert(DEMO / "guide.docx", config=replace(Config(), file_timeout_seconds=0.0001))
    assert raised.value.rule == "file.timeout"


def test_a_missing_library_is_not_called_a_fault_of_the_file(monkeypatch):
    from ragnaroq import isolation

    def missing(*args, **kwargs):
        raise ReaderUnavailable("The docx reader needs docx: pip install 'ragnaroq[formats]'")

    monkeypatch.setattr(isolation, "read_file", missing)
    with pytest.raises(ReaderUnavailable, match="pip install"):
        convert(DEMO / "guide.docx")


# ---- the package


def test_the_package_gives_these_names_and_says_that_it_is_typed():
    assert ragnaroq.__all__ == [
        "Config",
        "ConversionError",
        "Document",
        "FolderError",
        "IndexReport",
        "Policy",
        "convert",
        "index",
        "read_bytes",
        "search",
        "write",
        "__version__",
    ]
    assert all(hasattr(ragnaroq, name) for name in ragnaroq.__all__)
    assert (Path(ragnaroq.__file__).parent / "py.typed").is_file()
