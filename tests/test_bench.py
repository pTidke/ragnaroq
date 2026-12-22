"""The scripts that time RAGnaroq still make their files and still time them, on a tiny corpus."""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader

from ragnaroq import folder
from ragnaroq.serve.folder import ServedFolder

ROOT = Path(__file__).parents[1]


def script(name: str):
    spec = importlib.util.spec_from_file_location(
        f"bench_{name}", ROOT / "references" / "bench" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    """The bench corpus at its smallest, its searchable folder made from two files of the demo."""
    made = tmp_path_factory.mktemp("bench")
    small = made / "small"
    small.mkdir()
    for name in ("readme.md", "rates.csv"):
        shutil.copy(ROOT / "references" / "demo" / name, small / name)
    maker = script("make_corpus")
    maker.TUNING = small
    maker.make(made / "corpus", pages=2, scans=1, files=4, chunks=25)
    return made / "corpus"


def test_the_corpus_holds_what_the_script_says(corpus):
    text, scan = PdfReader(corpus / "text.pdf"), PdfReader(corpus / "scan.pdf")
    assert (len(text.pages), len(scan.pages)) == (2, 1)
    assert all(len(page.extract_text()) > 2_000 for page in text.pages)
    assert not scan.pages[0].extract_text().strip()
    assert sorted(path.suffix for path in (corpus / "mixed").iterdir()) == [".docx", ".html", ".md", ".xlsx"]
    served = ServedFolder.open(corpus / "search")
    assert served.on_disk  # as a folder that ragnaroq index left is
    assert len(served.chunks) == 25 and len({chunk["id"] for chunk in served.chunks}) == 25


def test_the_same_corpus_comes_out_twice(tmp_path):
    maker = script("make_corpus")
    for name in ("one", "two"):
        maker.text_pdf(tmp_path / f"{name}.pdf", 2, "text")
        maker.markdown_file(tmp_path / f"{name}.md", maker.random.Random("x"))
    assert (tmp_path / "one.pdf").read_bytes() == (tmp_path / "two.pdf").read_bytes()
    assert (tmp_path / "one.md").read_bytes() == (tmp_path / "two.md").read_bytes()


def test_each_measure_times_the_command_line(corpus, tmp_path, monkeypatch):
    run = script("run")
    monkeypatch.setattr(run, "QUESTIONS", run.QUESTIONS[:1])
    out = tmp_path / "times.json"
    given = [str(corpus), "--only", "text", "--only", "mixed", "--only", "search", "--json", str(out)]
    monkeypatch.setattr(run.sys, "argv", ["run.py", *given, "--", "--ocr", "none"])
    assert run.main() == 0
    measures = json.loads(out.read_text())["measures"]
    assert [(m["name"], m["count"], m["unit"]) for m in measures] == [
        ("text", 2, "pages"),
        ("mixed", 4, "files"),
        ("search", 1, "searches"),
    ]
    assert all(m["wall"] > 0 and m["cpu"] > 0 and m["memory"] > 10 and m["rate"] > 0 for m in measures)
    assert not (corpus / "mixed" / folder.STATE).exists()  # it timed a copy


def test_a_command_that_fails_stops_the_run(tmp_path):
    run = script("run")
    with pytest.raises(RuntimeError, match="search failed: .*"):
        run.timed(["search", str(tmp_path), "anything"])
