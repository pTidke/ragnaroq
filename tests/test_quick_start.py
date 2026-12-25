"""The README's Quick start, run as it is written: its commands on a copy of the 48 sample documents it names,
on a machine with no OCR engine installed, print the summary, the lines and the search results it shows. The
Python of the README is run too."""

import re
import shlex
import shutil
import sys
from pathlib import Path

import pytest
from folder_parts import patch_inside

from ragnaroq import cli, pipeline
from ragnaroq.cli import main

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf8")
SAMPLES = ROOT / "references" / "names" / "tuning"  # the folder the Quick start copies to my-docs


def _blocks() -> list[str]:
    """The code blocks of the README's Quick start, in order."""
    part = README.split("\n## Quick start\n")[1].split("\n## ")[0]
    return re.findall(r"```[a-z]*\n(.*?)```", part, re.S)


def _output_of(command: str) -> str:
    """The block of output the Quick start shows right after the block that holds `command` alone."""
    blocks = _blocks()
    at = [block.strip() for block in blocks].index(command)
    return blocks[at + 1]


def _run(line: str, capfd) -> tuple[int, str, str]:
    command = shlex.split(line)
    assert command[0] == "ragnaroq"
    code = main(command[1:])
    captured = capfd.readouterr()
    return code, captured.out, captured.err


def test_the_quick_start_prints_what_the_readme_shows(tmp_path, monkeypatch, capfd):
    shutil.copytree(SAMPLES, tmp_path / "my-docs")  # cp -r ragnaroq/references/names/tuning my-docs
    assert sum(1 for path in (tmp_path / "my-docs").rglob("*") if path.is_file()) == 48
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "available", lambda *args, **kwargs: [])  # no OCR engine installed

    # 1. Index a folder: some of its lines on stderr, then what the run did in as many seconds as it took, the
    # counts on stdout, and exit code 2 for the review.
    index = "ragnaroq index ./my-docs"
    *shown, summary = _output_of(index).strip().splitlines()
    elided = shown.index("...")
    code, out, err = _run(index, capfd)
    assert code == 2
    assert out.strip() == summary
    printed = [re.sub(r" in \d+\.\d s:", " in 8.7 s:", line) for line in err.splitlines()]
    assert printed[-3:] == shown[elided + 1 :]
    for line in shown[:elided]:
        assert line in printed, line

    # The page of the commands shows the same run, on a folder of another name.
    commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf8")
    assert _output_of(index).replace("my-docs", "my-folder") in commands

    # 2. Search it: the hits as shown, and the note on stderr that keyword search ran, with no vector index.
    query = 'ragnaroq search ./my-docs "when will the water supply be interrupted" --k 2'
    code, out, err = _run(query, capfd)
    assert code == 0
    assert out.strip() == _output_of(query).strip()
    assert err.startswith("auto chose bm25: no vector index of ")
    assert err.endswith("; run: ragnaroq index my-docs --embed\n")


def test_the_python_of_the_readme_runs(tmp_path, monkeypatch, capsys):
    """The blocks of "Use it from Python", one after the other, on the folder and the file that they name."""
    part = README.split("\n### Use it from Python\n")[1].split("\n### ")[0]
    blocks = re.findall(r"```python\n(.*?)```", part, re.S)
    assert blocks[0].startswith("from ragnaroq import index, search\n")
    shutil.copytree(SAMPLES, tmp_path / "my-docs")
    shutil.copy(next(SAMPLES.rglob("*.pdf")), tmp_path / "notification.pdf")
    monkeypatch.chdir(tmp_path)
    patch_inside(monkeypatch, "available", lambda *args, **kwargs: [])  # no OCR engine installed
    monkeypatch.setattr(pipeline, "available", lambda *args, **kwargs: [])
    printed = []
    for block in blocks:
        names = {}  # each block runs alone
        exec(block, names)
        printed.append(capsys.readouterr().out)
    first, second, third = printed
    assert first.splitlines()[0] == "0 True"  # no file failed, and a person has lines to look at
    assert len(first.splitlines()) > 1
    assert second.startswith("bm25 ")  # no vector index
    assert "'accepted': " in third
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == [
        "chunks.jsonl",
        "document.json",
        "document.md",
        "metadata.json",
    ]
