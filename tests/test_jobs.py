"""Doing several things at once: Tesseract's threads, the pages of a PDF and the files of a folder."""

import json
import os
import sys

from PIL import Image

from ragnaroq.ocr.tesseract import TesseractCli


def a_program(folder, name: str, code: str) -> str:
    """An executable that runs `code` with this Python."""
    path = folder / name
    path.write_text(f"#!{sys.executable}\n{code}\n", encoding="utf8")
    path.chmod(0o755)
    return str(path)


# ---- Tesseract


def test_tesseract_is_started_on_one_thread(tmp_path, monkeypatch):
    monkeypatch.setenv("KEPT_FOR_TESSERACT", "yes")
    monkeypatch.setenv("OMP_THREAD_LIMIT", "3")
    seen = tmp_path / "seen.json"
    said = f"import json, os, sys; sys.stdin.buffer.read(); json.dump(dict(os.environ), open({str(seen)!r}, 'w'))"
    TesseractCli(a_program(tmp_path, "tesseract", said)).read(Image.new("L", (20, 20)), ("eng",))
    started = json.loads(seen.read_text())
    assert started["OMP_THREAD_LIMIT"] == "1"
    assert started["KEPT_FOR_TESSERACT"] == "yes" and started["PATH"] == os.environ["PATH"]
    assert os.environ["OMP_THREAD_LIMIT"] == "3"  # the caller's own is left alone
