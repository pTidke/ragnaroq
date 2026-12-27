"""What a run did with each file and why (`IndexReport.steps`), and `plan`, which says what a run would do."""

import contextlib
import json
import os
import shutil
import sys
import zipfile
from dataclasses import replace

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from folder_parts import inside, patch_inside
from test_folder import an_interrupt_after_installing, count_reads, entries, file_folder, run
from test_folder_retry import Late, a_root, register

from ragnaroq import Config, isolation
from ragnaroq.config import Policy
from ragnaroq.folder import (
    CHANGED,
    FAILED,
    FRESH,
    LOST,
    NEW,
    OTHER_SETTINGS,
    PARTLY,
    RECUT,
    REJUDGED,
    STATE,
    FolderError,
    Step,
    plan,
)
from ragnaroq.readers import ReaderUnavailable

ONE = Config(jobs=1)
PAGES = {"register_pdf": register(2), "second_pdf": register(1)}


@pytest.fixture
def root(tmp_path):
    """A folder with two PDFs, two Markdown files, a hidden file and an empty one, indexed."""
    made = a_root(tmp_path, **PAGES, empty_md=b"", _hidden=b"x")
    (made / "other.md").write_text("# Another\n\nWords of its own.\n", encoding="utf8")
    run(made, ONE, engines=[Late()])
    return made


def everything(root):
    """Every file and folder below `root`: its bytes, its inode, its mode and when it changed."""
    found = {}
    for path in sorted([root, *root.rglob("*")]):
        info = path.lstat()
        data = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
        found[str(path)] = (data, info.st_ino, info.st_mode, info.st_mtime_ns)
    return found


def told(steps):
    return {step.path: (step.action, step.why) for step in steps}


def steps_of(root, config=ONE, engines=None, **options):
    """What the plan says, once it is sure that the plan wrote nothing and that the run then does the same."""
    engines = [Late()] if engines is None else engines
    before = everything(root)
    planned = plan(root, config, engines=engines, **options)
    assert everything(root) == before
    known = []
    with contextlib.suppress(OSError, ValueError):  # no manifest, or a broken one
        known = json.loads((root / STATE / "manifest.json").read_bytes())["files"]
    report = run(root, config, engines=engines, **options)
    assert planned.steps == [
        Step(path=s.path, action=s.action, why=s.why, source=s.source) for s in report.steps
    ]
    assert {f["file_id"] for f in known if f["path"] in planned.removed} == set(report.changes.removed)
    assert [step.path for step in report.steps] == [entry.path for entry in report.manifest.files]
    return told(planned.steps)


def test_a_first_run_reads_every_file_because_it_is_new(tmp_path):
    root = a_root(tmp_path, **PAGES, empty_md=b"")
    assert steps_of(root) == {
        "empty.md": ("skipped", "empty"),
        "note.md": ("read", NEW),
        "register.pdf": ("read", NEW),
        "second.pdf": ("read", NEW),
    }


AS_BEFORE = {
    ".hidden": ("skipped", "hidden"),
    "empty.md": ("skipped", "empty"),
    "note.md": ("reused", ""),
    "other.md": ("reused", ""),
    "register.pdf": ("reused", ""),
    "second.pdf": ("reused", ""),
}


def test_a_run_with_nothing_to_do_reuses_every_file(root):
    assert steps_of(root) == AS_BEFORE


def test_new_changed_and_missing_files(root):
    (root / "note.md").write_text("# A note\n\nOther words.\n", encoding="utf8")
    (root / "empty.md").write_text("It has words now.\n", encoding="utf8")
    (root / "other.md").write_bytes(b"")
    (root / "third.md").write_text("The third.\n", encoding="utf8")
    (root / "second.pdf").unlink()
    assert steps_of(root) == {
        ".hidden": ("skipped", "hidden"),
        "empty.md": ("read", NEW),
        "note.md": ("read", CHANGED),
        "other.md": ("skipped", "empty"),
        "register.pdf": ("reused", ""),
        "third.md": ("read", NEW),
    }


def test_a_plan_names_the_files_whose_chunks_would_go(root):
    (root / "other.md").write_bytes(b"")
    (root / "second.pdf").unlink()
    (root / "empty.md").unlink()  # it had none
    assert plan(root, ONE, engines=[Late()]).removed == ["other.md", "second.pdf"]
    steps_of(root)


def test_a_setting_reads_again_only_what_depends_on_it(root):
    read = ("read", OTHER_SETTINGS)
    assert steps_of(root, replace(ONE, max_pages=9)) == AS_BEFORE | {"register.pdf": read, "second.pdf": read}


def test_a_setting_of_the_rules_only_judges_again_what_depends_on_it(root):
    trusting = replace(ONE, policy=Policy(accept_native_without_crosscheck=True))
    judged = ("judged", REJUDGED)
    assert steps_of(root, trusting) == AS_BEFORE | {"register.pdf": judged, "second.pdf": judged}


def test_the_chunk_size_only_cuts_again(root):
    cut = ("cut", RECUT)
    assert steps_of(root, replace(ONE, chunk_chars=600)) == AS_BEFORE | {
        "note.md": cut,
        "other.md": cut,
        "register.pdf": cut,
        "second.pdf": cut,
    }


def test_a_pattern_in_ragnaroq_toml_cuts_the_files_it_matches(root):
    (root / "ragnaroq.toml").write_text('[chunking]\n"*.md" = "sentences"\n', encoding="utf8")
    cut = ("cut", RECUT)
    assert steps_of(root) == AS_BEFORE | {
        "note.md": cut,
        "other.md": cut,
        "ragnaroq.toml": ("skipped", "unsupported"),
    }


def test_fresh_reads_every_file(root):
    (root / "third.md").write_text("The third.\n", encoding="utf8")
    read = ("read", FRESH)
    assert steps_of(root, fresh=True) == AS_BEFORE | {
        "note.md": read,
        "other.md": read,
        "register.pdf": read,
        "second.pdf": read,
        "third.md": ("read", NEW),
    }


@pytest.mark.parametrize(
    "name", ["document.json", "metadata.json", "mentions.json", "entry.json", "chunks.jsonl"]
)
@pytest.mark.parametrize("damage", ["missing", "broken"])
def test_a_lost_output_is_made_again(root, name, damage):
    stored = file_folder(root, entries(run(root, ONE, engines=[Late()]))["note.md"]) / name
    if damage == "missing":
        stored.unlink()
    else:
        stored.write_text("{", encoding="utf8")
    said = steps_of(root)
    if (name, damage) == ("document.json", "broken"):
        assert said == AS_BEFORE  # only a cut reads it: see the next test
    else:
        assert said == AS_BEFORE | {"note.md": ("read", LOST)}


@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize("damage", ["broken", "rows", "columns"])
def test_a_damaged_document_is_found_only_when_it_is_cut(root, damage, jobs):
    """The one thing a plan does not foresee. A table that says it has ten million million rows would take all the
    memory, and every run would stop for that."""
    (root / "note.md").write_text("| Name | Berth |\n| --- | --- |\n| Anna | 3 |\n", encoding="utf8")
    whole = run(root, smaller := replace(ONE, chunk_chars=600), engines=[Late()]).manifest
    stored = file_folder(root, entries(run(root, ONE, engines=[Late()]))["note.md"]) / "document.json"
    document = json.loads(stored.read_bytes())
    document["pages"][0]["tables"][0].update({damage: 10**13, "cells": []})
    stored.write_text("{" if damage == "broken" else json.dumps(document), encoding="utf8")
    assert told(plan(root, smaller, engines=[Late()]).steps)["note.md"] == ("cut", RECUT)
    report = run(root, replace(smaller, jobs=jobs), engines=[Late()])
    assert told(report.steps)["note.md"] == ("read", LOST) and report.manifest == whole


def test_a_sheet_whose_rows_have_huge_numbers_is_cut_again_and_not_read(root, monkeypatch):
    """A sheet's table spans the row numbers that are written in it, whatever they are: only a table without cells
    is laid out over the size it says it has."""
    with zipfile.ZipFile(root / "far.xlsx", "w") as book:
        for name, text in far_sheet(200_000_000).items():
            book.writestr(name, text)
    entry = entries(run(root, ONE, engines=[Late()]))["far.xlsx"]
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    assert document["pages"][0]["tables"][0]["rows"] == 200_000_000 and entry.status == "ok"
    reads = count_reads(monkeypatch)
    report = run(root, replace(ONE, chunk_chars=600), engines=[Late()])
    assert told(report.steps)["far.xlsx"] == ("cut", RECUT) and reads.paths == []


def far_sheet(last: int) -> dict[str, str]:
    """The parts of an .xlsx file with one value in row 1 and one in the row `last`."""
    office = "http://schemas.openxmlformats.org"
    main, rel = f"{office}/spreadsheetml/2006/main", f"{office}/officeDocument/2006/relationships"
    types = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    cell = '<row r="{0}"><c r="A{0}" t="inlineStr"><is><t>{1}</t></is></c></row>'
    return {
        "[Content_Types].xml": f'<Types xmlns="{office}/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{types}.sheet.main+xml"/>'
        f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{types}.worksheet+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{office}/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
        '<sheet name="Berths" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{office}/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{main}"><sheetData>{cell.format(1, "Name")}'
        f"{cell.format(last, 'Anna')}</sheetData></worksheet>",
    }


def test_a_failure_that_may_pass_is_tried_again(root, monkeypatch):
    def missing(data, name, config, **kwargs):
        raise ReaderUnavailable("The reader needs a library.")

    (root / "note.md").write_text("# A note\n\nChanged.\n", encoding="utf8")
    with monkeypatch.context() as patched:
        patched.setattr(isolation, "read_file", missing)
        assert entries(run(root, ONE, engines=[Late()]))["note.md"].status == "failed"
    assert steps_of(root) == AS_BEFORE | {"note.md": ("read", FAILED)}


def test_what_was_left_unread_is_tried_once_more(root):
    late = [Late(2)]
    (root / "register.pdf").write_bytes(register(3))
    assert entries(run(root, ONE, engines=late))["register.pdf"].retry == "ocr"
    assert steps_of(root, engines=late) == AS_BEFORE | {"register.pdf": ("read", PARTLY)}
    assert steps_of(root, engines=late) == AS_BEFORE
    longer = replace(ONE, ocr_timeout_seconds=300)
    assert steps_of(root, longer, engines=late) == AS_BEFORE | {"register.pdf": ("read", PARTLY)}


def test_a_skipped_entry_does_not_hide_the_file_of_its_path(root):
    """0.6.1 named a folder that it could not open by the last part of its path. For `old/note.md` that is the path,
    and so the id, of the file `note.md`, which was then taken for new and read again."""
    run(root, ONE, engines=[Late()])
    stored = root / STATE / "manifest.json"
    manifest = json.loads(stored.read_bytes())
    (note,) = (entry for entry in manifest["files"] if entry["path"] == "note.md")
    same = {name: note[name] for name in ("path", "file_id")}
    manifest["files"].append({**same, "status": "skipped", "skipped": "unreadable folder"})
    stored.write_text(json.dumps(manifest), encoding="utf8")
    assert steps_of(root) == AS_BEFORE
    # And a dry run did not say so when the file was gone.
    stored.write_text(json.dumps(manifest), encoding="utf8")
    (root / "note.md").unlink()
    assert plan(root, ONE, engines=[Late()]).removed == ["note.md"]
    assert run(root, ONE, engines=[Late()]).changes.removed == [note["file_id"]]


def test_a_folder_with_no_usable_manifest_is_new(root):
    (root / STATE / "manifest.json").write_text("{", encoding="utf8")
    planned = plan(root, ONE, engines=[Late()])
    assert any("reading every file again" in note for note in planned.notes)
    assert {why for action, why in steps_of(root).values() if action == "read"} == {NEW}


def test_after_an_interrupted_run(root, monkeypatch):
    for name in ("note.md", "other.md"):
        (root / name).write_text(f"# {name}\n\nEdited.\n", encoding="utf8")
    real = an_interrupt_after_installing(monkeypatch, {"note.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=[Late()])
    patch_inside(monkeypatch, "_install", real)
    # note.md was read by the run that was interrupted. The manifest does not know it, and its output is there.
    assert steps_of(root) == AS_BEFORE | {"other.md": ("read", CHANGED)}


def test_a_plan_makes_no_state_folder_and_takes_no_lock(tmp_path, root):
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / "a.md").write_text("Words.\n", encoding="utf8")
    assert told(plan(bare, ONE, engines=[]).steps) == {"a.md": ("read", NEW)}
    assert os.listdir(bare) == ["a.md"]
    state = os.open(root / STATE, os.O_RDONLY)
    lock = inside._lock(state)
    try:
        with pytest.raises(FolderError, match="already running"):
            run(root, ONE, engines=[Late()])
        assert told(plan(root, ONE, engines=[Late()]).steps) == AS_BEFORE
    finally:
        os.close(lock)
        os.close(state)


def test_a_plan_of_a_folder_that_cannot_be_indexed_says_why(tmp_path, root):
    with pytest.raises(FolderError, match="is not a folder"):
        plan(tmp_path / "nowhere", ONE, engines=[])
    (root / "ragnaroq.toml").write_text("[chunking\n", encoding="utf8")
    with pytest.raises(FolderError, match="ragnaroq.toml"):
        plan(root, ONE, engines=[])
    (root / "ragnaroq.toml").unlink()
    shutil.rmtree(root / STATE)
    (root / STATE).write_text("not a folder", encoding="utf8")
    with pytest.raises(FolderError, match="is not a folder"):
        plan(root, ONE, engines=[])


def test_a_step_says_how_long_it_took_and_which_pages_nobody_checked(root):
    (root / "register.pdf").write_bytes(register(3))
    (root / "second.pdf").write_bytes(register(2) + b"\n% no copy of what register.pdf was\n")
    heard = []
    report = run(
        root, ONE, engines=[Late(2, 3)], each=lambda entry, step: heard.append((entry.path, step.path, step))
    )
    steps = {step.path: step for step in report.steps}
    assert all((step.seconds > 0) == (step.action == "read") for step in report.steps)
    assert {path: step.unchecked_pages for path, step in steps.items()} == {
        ".hidden": 0,
        "empty.md": 0,
        "note.md": 0,
        "other.md": 0,
        "register.pdf": 2,
        "second.pdf": 1,
    }
    assert report.seconds >= max(step.seconds for step in report.steps)
    assert [entry_path for entry_path, _, _ in heard] == [step_path for _, step_path, _ in heard]
    assert {step.path: step for _, _, step in heard} == steps
