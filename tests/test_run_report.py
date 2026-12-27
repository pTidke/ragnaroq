"""What `ragnaroq index` says of a run: the lines on stderr, `--quiet`, `--verbose` and `--dry-run`. The JSON
line on stdout stays as it was."""

import json
import os
import re
import shutil
import sys
import types

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from folder_parts import patch_inside
from test_folder import DEMO, locked, run
from test_folder_retry import Late, a_root, register
from test_folder_steps import everything

from ragnaroq import cli, folder
from ragnaroq.cli import main
from ragnaroq.config import Config
from ragnaroq.folder import CHANGED, NEW, OTHER_SETTINGS, RECUT, REJUDGED, STATE
from ragnaroq.ocr import EngineUnavailable


@pytest.fixture
def demo(tmp_path):
    """The demo folder, with a hidden file and an empty one."""
    root = tmp_path / "my demo"
    shutil.copytree(DEMO, root)
    (root / ".notes").write_text("x", encoding="utf8")
    (root / "empty.md").write_bytes(b"")
    return root


def index(root, *options, code=None):
    """Run `ragnaroq index` with no OCR; its exit code must be `code`, when that is given."""
    ended = main(["index", str(root), "--ocr", "none", *options])
    assert code in (None, ended)


def said(capsys):
    """What was printed: the lines on stderr, and the JSON line on stdout."""
    printed = capsys.readouterr()
    (line,) = printed.out.splitlines()
    return printed.err.splitlines(), json.loads(line)


def numbers(line):
    return [int(number.replace(",", "")) for number in re.findall(r"(?<![\d.])[\d,]+(?![\d.])", line)]


def test_the_summary_adds_up(demo, capsys):
    index(demo, code=1)
    lines, counts = said(capsys)
    *files, summary, states = lines
    assert len(files) == sum(counts["files"].values()) == 24
    assert re.fullmatch(
        r"24 files in \d+\.\d s: 10 read, 14 skipped \(12 unsupported, 1 hidden, 1 empty\)\.", summary
    )
    assert counts["files"] == {"ok": 2, "review": 7, "failed": 1, "skipped": 14}
    assert states == f"1 failed and 7 need review: ragnaroq status '{demo}' says why."
    # one file changed, one that is only cut again, and one that is gone
    (demo / "readme.md").write_text("# Read me\n\nOther words.\n", encoding="utf8")
    (demo / "rates.csv").unlink()
    (demo / "ragnaroq.toml").write_text('[chunking]\n"*.html" = "sentences"\n', encoding="utf8")
    index(demo, code=1)
    lines, counts = said(capsys)
    whole = r"24 files in \d+\.\d s: 1 read, 1 cut again, 7 reused, 15 skipped \(13 unsupported, 1 hidden, 1 empty\)\."
    assert re.fullmatch(whole, lines[-2])
    assert sum(counts["files"].values()) == 24 and set(counts) == {"files", "changes", "out"}


def test_one_file_that_needs_review_is_said_in_the_singular(tmp_path, capsys):
    (tmp_path / "a.json").write_text('{"a": 1, "a": 2}', encoding="utf8")
    index(tmp_path, code=2)
    assert said(capsys)[0][-1] == f"1 needs review: ragnaroq status {tmp_path} says why."


def test_a_folder_that_needs_nobody_gets_one_line(tmp_path, capsys):
    (tmp_path / "a.md").write_text("# A\n\nWords.\n", encoding="utf8")
    index(tmp_path, code=0)
    lines, _ = said(capsys)
    assert lines[0] == "ok       a.md" and re.fullmatch(r"1 file in \d+\.\d s: 1 read\.", lines[1])
    (tmp_path / "a.md").unlink()
    index(tmp_path, code=0)
    assert re.fullmatch(r"0 files in \d+\.\d s: nothing to read\.", said(capsys)[0][0])


def test_a_file_that_fails_says_why(demo, capsys):
    index(demo)
    lines, _ = said(capsys)
    why = "bomb.xml declares entities or a DTD, which are not read."
    assert [line for line in lines if line.startswith("failed")] == [f"failed   bomb.xml: {why}"]


def test_quiet_prints_only_problems(demo, capsys):
    index(demo, "--quiet", code=1)
    lines, counts = said(capsys)
    why = "bomb.xml declares entities or a DTD, which are not read."
    assert lines == [f"failed   bomb.xml: {why}"] and counts["files"]["review"] == 7
    (demo / "bomb.xml").unlink()
    index(demo, "--quiet", code=2)
    assert said(capsys)[0] == []


def test_what_could_not_be_opened_is_named_with_quiet_too(tmp_path, monkeypatch, capsys):
    """Its chunks leave the index, and nothing else says so."""
    (tmp_path / "a.md").write_text("# A\n\nWords.\n", encoding="utf8")
    (tmp_path / "alias.md").symlink_to("a.md")
    (tmp_path / ".notes").write_text("x", encoding="utf8")
    (tmp_path / "old/locked").mkdir(parents=True)
    resolved = os.path.realpath

    def realpath(path, *args, **options):
        if str(path).endswith("alias.md"):
            raise PermissionError(13, "Permission denied", str(path))
        return resolved(path, *args, **options)

    locked(monkeypatch)
    monkeypatch.setattr(os.path, "realpath", realpath)
    unopened = ["skipped  alias.md (unreadable)", "skipped  old/locked (unreadable folder)"]
    index(tmp_path, "--quiet", code=0)
    assert said(capsys)[0] == unopened
    index(tmp_path, code=0)
    lines, _ = said(capsys)
    assert [line for line in lines if line.startswith("skipped")] == ["skipped  .notes", *unopened]


def test_verbose_gives_seconds_a_file(demo, capsys):
    index(demo)
    capsys.readouterr()
    (demo / "readme.md").write_text("# Read me\n\nOther words.\n", encoding="utf8")
    (demo / "ragnaroq.toml").write_text('[chunking]\n"*.html" = "sentences"\n', encoding="utf8")
    index(demo, "--verbose", code=1)
    lines = {line.split()[1]: line for line in said(capsys)[0][:-2]}
    assert re.fullmatch(rf"ok       readme\.md \(read in \d+\.\d s: {CHANGED}\)", lines["readme.md"])
    assert re.fullmatch(rf"review   notice\.html \(cut again in \d+\.\d s: {RECUT}\)", lines["notice.html"])
    assert lines["deck.pptx"] == "review   deck.pptx (reused)"
    assert lines[".notes"] == "skipped  .notes (hidden)" and lines["empty.md"] == "skipped  empty.md (empty)"
    assert lines["bomb.xml"].startswith("failed   bomb.xml (reused): bomb.xml declares entities")


def test_a_file_that_is_only_judged_again_is_named_so(tmp_path, capsys):
    root = a_root(tmp_path, register_pdf=register(1))
    index(root, code=2)
    capsys.readouterr()
    index(root, "--trust-native", "--dry-run", code=0)
    lines, counts = said(capsys)
    assert lines[1:] == [
        f"judged   register.pdf ({REJUDGED})",
        "2 files: 1 would be judged again, 1 would be reused. Nothing was written.",
    ]
    assert counts == {
        "dry_run": {
            "read": 0,
            "judged": 1,
            "cut": 0,
            "moved": 0,
            "copied": 0,
            "reused": 1,
            "skipped": 0,
            "removed": 0,
        },
        "why": {REJUDGED: 1},
    }
    index(root, "--trust-native", "--verbose", code=0)
    lines, _ = said(capsys)
    assert re.fullmatch(rf"ok       register\.pdf \(judged again in \d+\.\d s: {REJUDGED}\)", lines[2])
    assert re.fullmatch(r"2 files in \d+\.\d s: 1 judged again, 1 reused\.", lines[-1])


def test_files_that_moved_and_copies_are_named_with_their_other_path(tmp_path, capsys):
    root = a_root(tmp_path, register_pdf=register(1))
    index(root)
    capsys.readouterr()
    (root / "sub").mkdir()
    (root / "note.md").rename(root / "sub" / "note.md")
    shutil.copy(root / "register.pdf", root / "a.pdf")
    index(root, "--dry-run", code=0)
    lines, counts = said(capsys)
    assert lines == [
        "copied   a.pdf (from register.pdf)",
        "moved    sub/note.md (from note.md)",
        "3 files: 1 would be moved, 1 would be copied, 1 would be reused. Nothing was written.",
    ]
    assert counts == {
        "dry_run": {
            **{"read": 0, "judged": 0, "cut": 0, "moved": 1, "copied": 1},
            **{"reused": 1, "skipped": 0, "removed": 1},
        },
        "why": {folder.COPIED: 1, folder.MOVED: 1},
    }
    index(root, "--verbose")
    lines, counts = said(capsys)
    files = {line.split()[1]: line for line in lines[:3]}
    assert re.fullmatch(r"review   a\.pdf \(copied from register\.pdf in \d+\.\d s\)", files["a.pdf"])
    assert re.fullmatch(r"ok       sub/note\.md \(moved from note\.md in \d+\.\d s\)", files["sub/note.md"])
    assert re.fullmatch(r"3 files in \d+\.\d s: 1 moved, 1 copied, 1 reused\.", lines[3])
    assert counts["changes"] == {
        **{"added": 2, "changed": 0, "removed": 1, "moved": 1},
        **{"chunks_added": 2, "chunks_changed": 0, "chunks_removed": 1},
    }


def test_quiet_and_verbose_do_not_go_together(demo, capsys):
    with pytest.raises(SystemExit) as stop:
        index(demo, "--quiet", "--verbose")
    assert stop.value.code == 2 and "not allowed with" in capsys.readouterr().err


def test_pages_that_were_not_cross_checked_are_counted(tmp_path, monkeypatch, capsys):
    root = a_root(tmp_path, register_pdf=register(3), one_pdf=register(1))
    monkeypatch.setattr(cli, "available", lambda languages, **options: [Late(2, 3)])
    assert main(["index", str(root), "--verbose"]) == 2
    lines, _ = said(capsys)
    assert "2 pages read were not cross-checked: no second reader read them." in lines
    (line,) = [line for line in lines if line.startswith("review   register.pdf")]
    assert re.search(r"\(read in \d+\.\d s: new; 2 pages not cross-checked\)$", line)
    index(root)  # with no OCR engine at all, no page is
    assert "4 pages read were not cross-checked: no second reader read them." in said(capsys)[0]
    (root / "one.pdf").write_bytes(register(1) + b"\n% changed\n")
    index(root)
    assert "1 page read was not cross-checked: no second reader read it." in said(capsys)[0]
    index(root)  # nothing is read
    assert not any("cross-checked" in line for line in said(capsys)[0])


def test_a_dry_run_says_what_and_why_and_writes_nothing(demo, capsys):
    index(demo, "--dry-run", code=0)
    lines, counts = said(capsys)
    assert not (demo / STATE).exists() and f"read     deck.pptx ({NEW})" in lines
    assert counts == {
        "dry_run": {
            "read": 10,
            "judged": 0,
            "cut": 0,
            "moved": 0,
            "copied": 0,
            "reused": 0,
            "skipped": 14,
            "removed": 0,
        },
        "why": {NEW: 10},
    }
    index(demo)
    capsys.readouterr()
    (demo / "readme.md").write_text("# Read me\n\nOther words.\n", encoding="utf8")
    (demo / "rates.csv").unlink()
    (demo / "ragnaroq.toml").write_text('[chunking]\n"*.html" = "sentences"\n', encoding="utf8")
    before = everything(demo)
    index(demo, "--dry-run", code=0)
    lines, counts = said(capsys)
    assert everything(demo) == before
    assert lines == [
        f"cut      notice.html ({RECUT})",
        f"read     readme.md ({CHANGED})",
        "remove   rates.csv",
        "24 files: 1 would be read, 1 would be cut again, 7 would be reused, 15 skipped (13 unsupported, "
        "1 hidden, 1 empty), the chunks of 1 file would be removed. Nothing was written.",
    ]
    assert counts == {
        "dry_run": {
            "read": 1,
            "judged": 0,
            "cut": 1,
            "moved": 0,
            "copied": 0,
            "reused": 7,
            "skipped": 15,
            "removed": 1,
        },
        "why": {RECUT: 1, CHANGED: 1},
    }
    index(demo, "--dry-run", "--quiet", code=0)
    assert said(capsys) == ([], counts)
    index(demo, "--dry-run", "--verbose", code=0)
    lines, _ = said(capsys)
    assert "reused   deck.pptx" in lines and "skipped  .notes (hidden)" in lines and len(lines) == 26


def test_a_dry_run_of_a_folder_that_cannot_be_indexed_fails_as_the_run_would(tmp_path, demo, capsys):
    assert main(["index", str(tmp_path / "nowhere"), "--dry-run"]) == 1
    assert "is not a folder" in json.loads(capsys.readouterr().err)["error"]
    (demo / "ragnaroq.toml").write_text("[chunking\n", encoding="utf8")
    assert main(["index", str(demo), "--dry-run"]) == 1
    assert "ragnaroq.toml" in json.loads(capsys.readouterr().err)["error"]


def test_a_dry_run_loads_and_fetches_no_model(tmp_path, monkeypatch, capsys):
    from ragnaroq.ocr.describe import SmolVlm
    from ragnaroq.ocr.paddle_vl import PaddleOcrVl
    from ragnaroq.semantic.namer import LocalNamer
    from ragnaroq.serve.embed import LocalEmbedder

    def refuse(*args, **kwargs):
        raise AssertionError("a dry run needs no model")

    for model in (SmolVlm, PaddleOcrVl, LocalNamer, LocalEmbedder):
        for name in ("prepare", "_load", "_locate"):
            if hasattr(model, name):
                monkeypatch.setattr(model, name, refuse)
    for model in (SmolVlm, PaddleOcrVl, LocalNamer):
        monkeypatch.setattr(model, "version", lambda self: "1")
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: None))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "no models here"))
    asked = []

    def engines(languages, **options):
        asked.append(options)
        return [Late()]

    monkeypatch.setattr(cli, "available", engines)
    monkeypatch.setattr(cli.EasyOcr, "version", lambda self: "1.7")
    root = a_root(tmp_path, register_pdf=register(1))
    run(root, Config(), engines=[Late()])
    index_it = ["index", str(root), "--dry-run"]
    assert main(index_it) == 0
    assert said(capsys)[1]["dry_run"]["reused"] == 2
    models = ["--third-reader", "--vlm-download", "--describe-images", "--describe-download"]
    models += ["--semantic", "--semantic-download", "--embed", "--embed-download"]
    assert main([*index_it, *models]) == 0
    lines, counts = said(capsys)
    # a Markdown file may show images, which the describer would describe
    assert lines[:5] == [
        "--third-reader was off in the last run and is on now: 1 file is read again for it.",
        "--describe-images was off in the last run and is on now: 1 file is read again for it.",
        "--semantic was off in the last run and is on now.",
        *[f"read     {name} ({OTHER_SETTINGS})" for name in ("note.md", "register.pdf")],
    ]
    assert counts["dry_run"] == {
        "read": 2,
        "judged": 0,
        "cut": 0,
        "moved": 0,
        "copied": 0,
        "reused": 0,
        "skipped": 0,
        "removed": 0,
    }
    assert lines[-1] == "What --semantic and --embed would do afterwards is not in this plan."
    # EasyOCR's models are not here: the run would fetch them, then read again what has pages or images.
    assert main([*index_it, "--easyocr-download"]) == 0
    assert said(capsys)[1]["dry_run"]["read"] == 2
    assert [options["easyocr_download"] for options in asked] == [False, False, False]

    def missing(self):
        raise EngineUnavailable("The easyocr package is not installed.")

    monkeypatch.setattr(cli.EasyOcr, "version", missing)
    assert main([*index_it, "--easyocr-download"]) == 0  # as the run, which goes on without it
    assert said(capsys)[1]["dry_run"]["read"] == 0


MODELS = ["--third-reader", "--describe-images", "--semantic", "--embed"]
FOLDERS = ["--vlm-models", "--describe-models", "--semantic-models", "--embed-models"]


@pytest.mark.parametrize(("stage", "models"), list(zip(MODELS, FOLDERS, strict=True)))
def test_a_dry_run_stops_where_the_run_does_for_want_of_a_models_files(
    tmp_path, monkeypatch, capsys, stage, models
):
    from ragnaroq.serve.embed import LocalEmbedder

    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: None))
    root, why = a_root(tmp_path), []
    for options in ([], ["--dry-run"]):
        index(root, stage, models, str(tmp_path / "none"), *options, code=1)
        printed = capsys.readouterr()
        assert printed.out == "" and not (root / STATE).exists()
        why.append(json.loads(printed.err)["error"])
    assert why[0] == why[1] and f"missing from {tmp_path / 'none'}" in why[0]


def test_a_dry_run_with_a_models_files_in_place_loads_nothing(tmp_path, monkeypatch, capsys):
    from ragnaroq.ocr import describe, paddle_vl
    from ragnaroq.semantic import namer

    kept = tmp_path / "models"
    for name in {*describe.FILES, *paddle_vl.FILES, *namer.LocalNamer()._pin.files}:
        (kept / name).parent.mkdir(parents=True, exist_ok=True)
        (kept / name).write_text("x", encoding="utf8")
    for model in (describe.SmolVlm, paddle_vl.PaddleOcrVl, namer.LocalNamer):
        monkeypatch.setattr(model, "version", lambda self: "1")
        monkeypatch.setattr(model, "prepare", lambda self: pytest.fail("a dry run loads no model"))
    for library in ("torch", "transformers"):
        monkeypatch.setitem(sys.modules, library, types.ModuleType(library))
    root = a_root(tmp_path)
    here = [option for models in FOLDERS[:3] for option in (models, str(kept))]
    index(root, "--dry-run", *MODELS[:3], *here, code=0)
    assert said(capsys)[1]["dry_run"]["read"] == 1 and not (root / STATE).exists()


def test_a_model_that_cannot_run_stops_a_dry_run_too(tmp_path, monkeypatch, capsys):
    from ragnaroq.ocr.paddle_vl import PaddleOcrVl

    def missing(self):
        raise EngineUnavailable("Install the third reader.")

    monkeypatch.setattr(PaddleOcrVl, "version", missing)
    options = ["--dry-run", "--third-reader", "--vlm-download"]
    assert main(["index", str(a_root(tmp_path)), *options]) == 1
    assert json.loads(capsys.readouterr().err) == {"error": "Install the third reader."}


def test_a_name_with_control_characters_is_safe_in_every_line(tmp_path, capsys):
    root = tmp_path / "b\x1b[32m"
    root.mkdir()
    (root / "a\x1b[31m.json").write_text("not json", encoding="utf8")
    for options in (["--dry-run"], [], ["--quiet"], ["--verbose"]):
        index(root, *options)
        printed = capsys.readouterr()
        assert "a\\x1b[31m.json" in printed.err and "\x1b" not in printed.err + printed.out


def test_a_run_that_finds_no_memory_says_so_in_one_line(tmp_path, monkeypatch, capsys):
    def no_memory(*args, **named):
        raise MemoryError

    (tmp_path / "note.md").write_text("# Note\n\nThe harbour.\n", encoding="utf8")
    patch_inside(monkeypatch, "_from_stored", no_memory)
    assert main(["index", str(tmp_path), "--ocr", "none", "--jobs", "1"]) == 0
    capsys.readouterr()
    assert main(["index", str(tmp_path), "--ocr", "none", "--jobs", "1", "--chunk-chars", "500"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert json.loads(err.splitlines()[-1]) == {
        "error": "No memory was left, so the run stopped before its end."
    }


def test_a_closed_stderr_never_stops_a_run(demo, monkeypatch, capsys):
    class Closed:
        def write(self, text):
            raise BrokenPipeError(32, "Broken pipe")

        def flush(self):
            pass

    monkeypatch.setattr(sys, "stderr", Closed())
    index(demo, "--dry-run", code=0)
    assert said(capsys)[1]["dry_run"]["read"] == 10
    index(demo, code=1)
    assert said(capsys)[1]["files"]["failed"] == 1
    assert (demo / STATE / "manifest.json").is_file()
    assert folder.plan(demo, Config(), engines=[]).removed == []
