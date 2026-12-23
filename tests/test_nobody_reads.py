"""What a command does when nobody reads what it prints: its work, its exit code and what it prints on the other
stream stay as they are."""

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

from ragnaroq.cli import main

if sys.platform == "win32":
    pytest.skip("another shell, and no ragnaroq index", allow_module_level=True)

DEMO = Path(__file__).parents[1] / "references" / "demo"
COMMANDS = {
    "index": "index {folder} --ocr none",
    "dry run": "index {folder} --ocr none --dry-run",
    "status": "status {folder}",
    "status as JSON": "status {folder} --json",
    "search": "search {folder} register",
    "search as JSON": "search {folder} register --json",
    "no hits": "search {folder} zebra",
    "convert": "convert {folder}/readme.md --out {out}",
    "schema": "schema",
    "engines": "engines",
    "evaluate": "evaluate {folder} --out {out}",
    "reference": "reference make {folder}/memo.pdf --out {out} --pages 1 --profile clean",
}


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    """A folder with something to say for each command."""
    folder = tmp_path_factory.mktemp("folder")
    for name in ("readme.md", "readme.md.expected.jsonl"):
        shutil.copy(DEMO / name, folder / name)
    page = canvas.Canvas(str(folder / "memo.pdf"), invariant=1)
    page.drawString(72, 700, "The harbour master keeps a register of every vessel.")
    page.save()
    main(["index", str(folder), "--ocr", "none"])
    return folder


@contextlib.contextmanager
def unread(monkeypatch, name, how):
    """A context in which nobody reads this stream: it was closed from the start, or its reader has gone."""
    with monkeypatch.context() as patch:
        if how == "closed":
            patch.setattr(sys, name, None)
            yield
            return
        reader, writer = os.pipe()
        os.close(reader)
        with open(writer, "w") as stream:
            patch.setattr(sys, name, stream)
            yield
            stream.flush()  # as Python does when a program ends: an error here makes the exit code 120


@pytest.mark.parametrize("how", ["closed", "gone"])
@pytest.mark.parametrize("name", ["stdout", "stderr"])
@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_ends_as_it_does_with_a_reader(command, name, how, indexed, tmp_path, monkeypatch, capsys):
    arguments = [part.format(folder=indexed, out=tmp_path) for part in COMMANDS[command].split()]
    capsys.readouterr()
    code = main(arguments)
    usual = capsys.readouterr()
    with unread(monkeypatch, name, how):
        assert main(arguments) == code
    left = capsys.readouterr()
    assert name == "stdout" or left.out == usual.out


RUN = '"$0" -m ragnaroq index docs --ocr none'


@pytest.mark.parametrize(
    "script",
    [
        f"{{ {RUN}; echo $? > code; }} | true",
        f"{{ {RUN} 2>&1 >/dev/null; echo $? > code; }} | true",
        f"{RUN} >&-; echo $? > code",
        f"{RUN} 2>&-; echo $? > code",
        f"{RUN} <&- >&- 2>&-; echo $? > code",
    ],
    ids=["stdout gone", "stderr gone", "stdout closed", "stderr closed", "all closed"],
)
def test_a_shell_sees_the_usual_exit_code(tmp_path, script):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("# A\n\nWords.\n", encoding="utf8")
    buffered = {name: value for name, value in os.environ.items() if name != "PYTHONUNBUFFERED"}
    command = ["sh", "-c", script, sys.executable]
    ended = subprocess.run(command, capture_output=True, text=True, cwd=tmp_path, env=buffered, timeout=60)
    assert (tmp_path / "code").read_text(encoding="utf8") == "0\n", ended.stderr
    assert "Error" not in ended.stderr
    if (
        "2>&-;" in script and ">&- 2" not in script
    ):  # Python prints on stdout what it is to print on no stream
        assert json.loads(ended.stdout)["files"]["ok"] == 1
