"""What a time or memory limit, or OCR that failed, left unread is tried again on the next run, and only once
more: `FileEntry.retry`, `.attempts` and `.ocr_limit`."""

import io
import json
import math
import shutil
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import FakeNamer, reply
from PIL import Image
from reportlab.pdfgen import canvas
from test_folder import an_interrupt_after_installing, changes, count_reads, entries, file_folder, run
from test_jobs import Bars, a_program, bars, expected

from ragnaroq import Config, convert, folder, isolation, native, read_bytes
from ragnaroq.cli import main
from ragnaroq.config import Policy
from ragnaroq.folder import STATE, FileEntry, Manifest
from ragnaroq.isolation import BudgetExceeded
from ragnaroq.ocr import EngineTimeout
from ragnaroq.ocr.tesseract import TesseractCli
from ragnaroq.pipeline import ConversionError

ONE = Config(jobs=1)
NOTHING = {"added": [], "changed": [], "removed": []}
NOTHING |= {"chunks_added": [], "chunks_changed": [], "chunks_removed": [], "reset": False}


def register(pages: int) -> bytes:
    """`bars` with a text layer: page n says "Page n of the register." and shows n black bars."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(300, 400), invariant=1)
    for number in range(1, pages + 1):
        page.setFont("Helvetica", 8)
        page.drawString(5, 388, f"Page {number} of the register.")
        for bar in range(number):
            page.rect(20, 370 - 12 * bar, 260, 5, stroke=0, fill=1)
        page.showPage()
    page.save()
    return out.getvalue()


class Late(Bars):
    """`Bars` that finds the line where `register` has it, and runs out of time on the pages in `late`, or fails
    on them with `error`. It stands for the Tesseract that the commands make."""

    by_setting = True

    def __init__(self, *late, error=None):
        self.late = set(late)
        self.error = error or EngineTimeout("it took longer than 120 seconds")
        super().__init__(self._wait, parallel=True)

    def _wait(self, number):
        if number in self.late:
            raise self.error

    def read(self, image, languages):
        (line,) = super().read(image, languages)
        return [replace(line, box=(20, 20, 300, 60))]


def a_root(tmp_path: Path, **files: bytes) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.md").write_text("# A note\n\nIt is never read again.\n", encoding="utf8")
    for name, data in files.items():
        (root / name.replace("_", ".")).write_bytes(data)
    return root


def tried(entry: FileEntry) -> tuple:
    return entry.status, entry.retry, entry.attempts, entry.ocr_limit


def rules(root: Path, entry: FileEntry) -> dict[int, set[str]]:
    """The rules of the flags of each page that has any."""
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    found = {page["number"]: {flag["rule"] for flag in page["flags"]} for page in document["pages"]}
    return {number: flags for number, flags in found.items() if flags}


def outputs(root: Path) -> dict[str, bytes]:
    """What the run wrote, apart from the times of the readings and how often a file was read."""
    found = {}
    for path in (root / STATE).rglob("*"):
        if path.is_file() and path.name not in ("changes.json", "lock"):
            data = path.read_bytes()
            if path.name == "document.json":
                data = json.dumps({**json.loads(data), "created_at": ""}).encode()
            if path.name in ("entry.json", "manifest.json"):
                data = b"\n".join(line for line in data.splitlines() if b'"attempts": ' not in line)
            found[path.relative_to(root).as_posix()] = data
    return found


# ---- a page that OCR did not read


@pytest.mark.parametrize("jobs", [1, 4])
def test_a_page_whose_ocr_timed_out_is_read_again_on_the_next_run(jobs, tmp_path, monkeypatch):
    root, config = a_root(tmp_path, register_pdf=register(9)), Config(jobs=jobs)
    engine = Late(2, 5, 6, 9)
    entry = entries(run(root, config, engines=[engine]))["register.pdf"]
    assert tried(entry) == ("review", "ocr", 1, 120) and entry.counts["accepted"] == 5
    assert rules(root, entry) == dict.fromkeys((2, 5, 6, 9), {"ocr.reader-failed"})

    engine.late.clear()
    reads = count_reads(monkeypatch)
    entry = entries(run(root, config, engines=[engine]))["register.pdf"]
    assert reads.paths == ["register.pdf"]
    assert tried(entry) == ("ok", "", 2, 0) and entry.counts["accepted"] == 9
    assert changes(root)["changed"] == [entry.file_id]

    reads.paths.clear()
    assert run(root, config, engines=[engine]).notes == [] and reads.paths == []
    assert changes(root) == NOTHING
    # What is there now is what a run that met no limit writes.
    whole = tmp_path / "whole"
    shutil.copytree(root, whole, ignore=shutil.ignore_patterns(STATE))
    run(whole, config, engines=[Late()])
    assert outputs(root) == outputs(whole)


def test_it_is_left_alone_after_two_tries(tmp_path, monkeypatch):
    root, engine = a_root(tmp_path, register_pdf=register(3)), Late(2)
    first = run(root, ONE, engines=[engine])
    second = run(root, ONE, engines=[engine])
    assert tried(entries(second)["register.pdf"]) == ("review", "ocr", 2, 120)
    assert changes(root) == NOTHING  # it was read again, and nothing else came of it
    reads, before = count_reads(monkeypatch), outputs(root)
    for _ in range(2):
        third = run(root, ONE, engines=[engine])
        assert reads.paths == [] and entries(third) == entries(second) and third.notes == []
    assert outputs(root) == before and first.notes and second.notes
    # Until its bytes change, or the settings that its reading depends on.
    (root / "register.pdf").write_bytes(register(4))
    assert tried(entries(run(root, ONE, engines=[engine]))["register.pdf"]) == ("review", "ocr", 1, 120)
    assert reads.paths == ["register.pdf"]
    changed = replace(ONE, dpi=150)
    assert entries(run(root, changed, engines=[engine]))["register.pdf"].attempts == 1


def test_a_file_whose_ocr_always_fails_is_left_alone(tmp_path, monkeypatch):
    """A failure that is no time-out: there is no limit that would help."""
    root = a_root(tmp_path, register_pdf=register(3))
    engine = Late(1, 2, 3, error=RuntimeError("Tesseract failed: no data for eng"))
    for attempts in (1, 2):
        entry = entries(run(root, ONE, engines=[engine]))["register.pdf"]
        assert tried(entry) == ("review", "ocr", attempts, 0)
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    message = "ocr:bars could not read this page (RuntimeError: Tesseract failed: no data for eng)."
    assert document["pages"][0]["flags"][0]["message"] == message
    reads = count_reads(monkeypatch)
    run(root, replace(ONE, ocr_timeout_seconds=900), engines=[engine])
    assert reads.paths == []


def test_a_scanned_page_whose_first_engine_timed_out_is_read_again(tmp_path):
    root, engine = a_root(tmp_path, scan_pdf=bars(3)), Late(2)
    entry = entries(run(root, ONE, engines=[engine]))["scan.pdf"]
    assert tried(entry) == ("review", "ocr", 1, 120) and entry.counts["pages_failed"] == 1
    assert rules(root, entry) == {2: {"ocr.timeout"}}
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    (flag,) = document["pages"][1]["flags"]
    assert flag["severity"] == "blocking"
    assert flag["message"] == "ocr:bars did not read the page: it took longer than 120 seconds."
    engine.late.clear()
    entry = entries(run(root, ONE, engines=[engine]))["scan.pdf"]
    assert entry.counts["pages_failed"] == 0 and entry.counts["lines"] == 3 and entry.retry == ""


def test_a_scanned_page_whose_first_engine_failed_is_read_again(tmp_path):
    """Such as a Tesseract that was killed because the machine was out of memory."""
    root, engine = a_root(tmp_path, scan_pdf=bars(3)), Late(2, error=RuntimeError("it was killed"))
    report = run(root, ONE, engines=[engine])
    entry = entries(report)["scan.pdf"]
    assert tried(entry) == ("review", "ocr", 1, 0) and entry.counts["pages_failed"] == 1
    assert rules(root, entry) == {2: {"ocr.reader-failed"}}
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    (flag,) = document["pages"][1]["flags"]
    assert flag["severity"] == "blocking"
    assert flag["message"] == "ocr:bars could not read this page (RuntimeError: it was killed)."
    (note,) = report.notes
    assert note.startswith("scan.pdf: OCR failed on page 2 ") and "The next run tries again" in note
    engine.late.clear()
    entry = entries(run(root, ONE, engines=[engine]))["scan.pdf"]
    assert entry.counts["pages_failed"] == 0 and entry.counts["lines"] == 3 and entry.retry == ""


def test_a_longer_ocr_timeout_reads_a_review_file_again(tmp_path, monkeypatch):
    root, engine = a_root(tmp_path, register_pdf=register(3)), Late(2)
    for _ in range(2):
        run(root, ONE, engines=[engine])
    reads = count_reads(monkeypatch)
    for seconds in (120, 60):  # the same, or a shorter one, is no reason
        run(root, replace(ONE, ocr_timeout_seconds=seconds), engines=[engine])
        assert reads.paths == []
    longer = replace(ONE, ocr_timeout_seconds=300)
    for attempts in (1, 2):  # and its tries start again
        entry = entries(run(root, longer, engines=[engine]))["register.pdf"]
        assert tried(entry) == ("review", "ocr", attempts, 300)
    run(root, longer, engines=[engine])
    assert reads.paths == ["register.pdf"] * 2


def test_a_limit_nothing_ran_into_is_in_no_entry_and_no_key(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(3), scan_pdf=bars(1))
    report = run(root, ONE, engines=[Late()])
    text = (root / STATE / "manifest.json").read_text(encoding="utf8")
    assert '"retry"' not in text and '"ocr_limit"' not in text
    for entry in report.manifest.files:
        assert (entry.retry, entry.attempts, entry.limit, entry.ocr_limit) == ("", 0, 0, 0)
        assert (file_folder(root, entry) / "entry.json").read_text("utf8") == entry.model_dump_json(indent=2)
    reads = count_reads(monkeypatch)
    run(root, replace(ONE, ocr_timeout_seconds=1), engines=[Late()])
    run(root, replace(ONE, ocr_timeout_seconds=9000), engines=[Late()])
    assert reads.paths == [] and changes(root) == NOTHING


# ---- other limits


def test_a_page_that_broke_a_limit_is_tried_once_more(tmp_path, monkeypatch):
    root, slow, real = a_root(tmp_path, scan_pdf=bars(3)), {3: "budget.page-time"}, isolation.PageReader.read

    def read(self, number, crosscheck):
        if number in slow:
            raise BudgetExceeded(slow[number], "It was stopped.")
        return real(self, number, crosscheck)

    monkeypatch.setattr(isolation.PageReader, "read", read)
    reads = count_reads(monkeypatch)
    for attempts in (1, 2, 2):
        entry = entries(run(root, ONE, engines=[Late(1)]))["scan.pdf"]
        assert tried(entry) == ("review", "page", attempts, 120)  # a page wins over OCR
    assert reads.paths == ["note.md", "scan.pdf", "scan.pdf"]
    for rule, retry in {
        "budget.open-time": "page",
        "budget.open-memory": "page",
        "budget.page-memory": "page",
        "budget.page-glyphs": "",  # these are the page's own: it would break the limit again
        "page.crashed": "",
    }.items():
        slow[3] = rule
        entry = entries(run(root, ONE, engines=[Late()], fresh=True))["scan.pdf"]
        assert (entry.retry, entry.counts["pages_failed"]) == (retry, 1), rule


def a_picture(place: Path, number: int) -> None:
    picture = Image.new("L", (300, 80), "white")
    for bar in range(number):
        picture.paste(0, (20, 10 + 12 * bar, 280, 15 + 12 * bar))
    picture.save(place)


def an_image(root: Path, name: str = "look.html") -> None:
    a_picture(root / "picture.png", 1)
    text = "<p>Look:</p><img src='picture.png'><img src='picture.png'>"
    (root / name).write_text(text, encoding="utf8")


def test_an_image_whose_ocr_timed_out_is_read_again(tmp_path, monkeypatch):
    root, engine = a_root(tmp_path), Late(1)
    an_image(root)
    report = run(root, ONE, engines=[engine])
    assert tried(entries(report)["look.html"]) == ("review", "ocr", 1, 120)
    assert report.notes[0].startswith(
        "look.html: OCR ran out of time on 2 images (--ocr-timeout is 120 seconds)"
    )
    engine.late.clear()
    entry = entries(run(root, ONE, engines=[engine]))["look.html"]
    assert (entry.retry, entry.ocr_limit) == ("", 0)
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    assert [figure["description"] for figure in document["pages"][0]["figures"]] == expected(1) * 2


# ---- a second try that goes worse than the first, as on a machine that is busier


@pytest.mark.parametrize(
    ("first", "second", "installed"),
    [
        pytest.param({3}, {1, 2, 3, 4}, False, id="nothing"),
        pytest.param({3}, {2}, False, id="another page"),
        pytest.param({2, 3}, {3}, True, id="more"),
        pytest.param({3}, {3}, True, id="the same"),
    ],
)
@pytest.mark.parametrize("scan", [True, False])
def test_a_try_that_loses_a_page_is_not_kept(scan, first, second, installed, tmp_path, monkeypatch):
    """The pages that the first run read, or checked, stay in the index."""
    root, engine = a_root(tmp_path, it_pdf=bars(4) if scan else register(4)), Late(*first)
    config = replace(ONE, jobs=2)
    before = entries(run(root, config, engines=[engine]))["it.pdf"]
    held, engine.late = outputs(root), set(second)
    report = run(root, config, engines=[engine])
    entry = entries(report)["it.pdf"]
    assert tried(entry) == ("review", "ocr", 2, 120)
    assert set(rules(root, entry)) == (second if installed else first) == {3}
    less = f"This try read less of {folder._places(second - first)}, so the earlier reading is kept. "
    assert report.notes == [
        "it.pdf: OCR ran out of time on page 3 (--ocr-timeout is 120 seconds). "
        f"{'' if installed else less}After 2 tries it is left as it is; only a longer --ocr-timeout or --fresh "
        "(it reads every file again) tries again."
    ]
    if not installed:
        assert entry == before.model_copy(update={"attempts": 2})
        assert outputs(root) == held and changes(root) == NOTHING
    engine.late.clear()
    reads = count_reads(monkeypatch)
    assert entries(run(root, config, engines=[engine]))["it.pdf"] == entry
    assert reads.paths == [] and changes(root) == NOTHING


def test_a_page_that_is_lost_is_worse_than_one_nobody_checked(tmp_path, monkeypatch):
    root, slow, real = a_root(tmp_path, register_pdf=register(3)), set(), isolation.PageReader.read

    def read(self, number, crosscheck):
        if number in slow:
            raise BudgetExceeded("budget.page-time", "It was stopped.")
        return real(self, number, crosscheck)

    monkeypatch.setattr(isolation.PageReader, "read", read)
    run(root, ONE, engines=[Late(2)])
    slow.add(2)
    entry = entries(run(root, ONE, engines=[Late()]))["register.pdf"]
    assert tried(entry) == ("review", "ocr", 2, 120) and rules(root, entry) == {2: {"ocr.reader-failed"}}


def test_a_try_that_fails_as_a_whole_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    root, engine = a_root(tmp_path), Late(1)
    an_image(root)
    before = entries(run(root, ONE, engines=[engine]))["look.html"]
    held, real = outputs(root), isolation.read_file

    def read_file(data, name, *args, **kwargs):
        if name == "look.html":
            raise BudgetExceeded(
                "file.timeout", "Reading the file took longer than 120 seconds; it was stopped."
            )
        return real(data, name, *args, **kwargs)

    monkeypatch.setattr(isolation, "read_file", read_file)
    report = run(root, ONE, engines=[engine])
    assert entries(report)["look.html"] == before.model_copy(update={"attempts": 2}) and not report.failed
    assert outputs(root) == held and changes(root) == NOTHING
    assert report.notes == [
        "look.html: OCR ran out of time on 2 images (--ocr-timeout is 120 seconds). This try failed (Reading the "
        "file took longer than 120 seconds; it was stopped), so the earlier reading is kept. After 2 tries it is "
        "left as it is; only a longer --ocr-timeout or --fresh (it reads every file again) tries again."
    ]


def flag(rule: str) -> dict:
    return {"rule": rule, "severity": "review", "message": "It was not."}


def without_a_reading(page: dict) -> None:
    line = next(line for line in page["lines"] if len(line["readings"]) == 3)
    line["readings"].pop()


@pytest.mark.parametrize(
    ("where", "edit", "lost"),
    [
        (
            "scan.pdf",
            lambda pages: pages[1].update(kind="failed", lines=[], flags=[flag("page.crashed")]),
            [2],
        ),
        ("scan.pdf", lambda pages: pages.pop(), [2]),  # it could not be opened in time: one failed page
        ("scan.pdf", lambda pages: pages[0]["flags"].append(flag("ocr.reader-failed")), [1]),
        ("scan.pdf", lambda pages: without_a_reading(pages[1]), [2]),  # of the third reader
        ("scan.pdf", lambda pages: pages[0]["flags"].append(flag("render.reduced")), []),
        ("look.html", lambda pages: pages[0]["figures"][0].update(flags=[flag("ocr.timeout")]), [0]),
        ("look.html", lambda pages: pages[0]["figures"][1].update(flags=[flag("image.ocr-skipped")]), [0]),
        ("look.html", lambda pages: pages[0]["figures"][0].update(model_description=None), [0]),
        ("look.html", lambda pages: pages[0]["figures"][0].update(description="Another."), []),
    ],
)
def test_what_a_reading_has_less_of(where, edit, lost):
    """By page and by picture: what failed, the engines that did not read it, and what the models added."""
    if where == "scan.pdf":
        whole = json.loads(convert(bars(2), engines=[Late()]).model_dump_json())
        for page in whole["pages"]:
            readings = page["lines"][0]["readings"]
            readings += [{"source": "ocr:other", "text": "Page"}, {"source": "vlm:third", "text": "Page 1"}]
    else:
        text = b"<p>Look:</p><img alt='A map' src='map.png'><img alt='A berth' src='berth.png'>"
        whole = json.loads(read_bytes(text, "look.html", Config()).document.model_dump_json())
        for figure in whole["pages"][0]["figures"]:
            figure["model_description"] = "A map of a harbour."
    less = json.loads(json.dumps(whole))
    edit(less["pages"])
    whole, less = folder.Document.model_validate(whole), folder.Document.model_validate(less)
    assert folder._lost(whole, less) == lost and folder._lost(less, whole) == []


def test_a_kept_reading_is_cut_again_when_the_chunk_size_changed(tmp_path):
    """Its images go with it."""
    root, engine = a_root(tmp_path), Late(2)
    berths = "".join(f"<p>Berth {number} is closed for repairs until June.</p>" for number in range(60))
    pictures = "".join(f"<img src='{number}.png'>" for number in (1, 2, 3))
    (root / "look.html").write_text(f"<h1>Notice</h1>{berths}{pictures}", encoding="utf8")
    for number in (1, 2, 3):
        a_picture(root / f"{number}.png", number)
    before = entries(run(root, ONE, engines=[engine]))["look.html"]
    smaller, whole = replace(ONE, chunk_chars=300), tmp_path / "whole"
    shutil.copytree(root, whole, ignore=shutil.ignore_patterns(STATE))
    want = entries(run(whole, smaller, engines=[engine]))["look.html"]
    engine.late = {1, 2, 3}
    report = run(root, smaller, engines=[engine])
    entry = entries(report)["look.html"]
    assert entry == want.model_copy(update={"attempts": 2}) and len(entry.chunk_ids) > len(before.chunk_ids)
    assert "This try read less of 2 images, so the earlier reading is kept." in report.notes[0]
    wanted = {name: data for name, data in outputs(whole).items() if not name.endswith("document.json")}
    assert {name: outputs(root)[name] for name in wanted} == wanted
    assert sum("/images/" in name for name in wanted) == 3


def test_a_kept_reading_of_0_6_1_gets_this_releases_key(tmp_path, monkeypatch):
    """An upgrade gives such a file its one more try, and may do so on a busy machine."""
    root, engine = a_root(tmp_path, scan_pdf=bars(4)), Late(3)
    namer = FakeNamer(reply())
    as_0_6_1(root, run(root, ONE, engines=[engine], namer=namer))
    asked, engine.late = len(namer.calls), {1, 2, 3, 4}
    entry = entries(run(root, ONE, engines=[engine], namer=namer))["scan.pdf"]
    assert tried(entry) == ("review", "ocr", 2, 120) and set(rules(root, entry)) == {3}
    assert entry.settings == folder._hash(folder._settings(ONE, [engine], None), "pdf")
    assert changes(root) == NOTHING and len(namer.calls) == asked
    reads = count_reads(monkeypatch)
    assert entries(run(root, ONE, engines=[engine], namer=namer))["scan.pdf"] == entry
    assert reads.paths == [] and changes(root) == NOTHING and len(namer.calls) == asked


def test_a_kept_reading_that_is_gone_is_replaced(tmp_path, monkeypatch):
    """What an earlier run read is lost while this one reads: then what this one read is all there is."""
    root, engine = a_root(tmp_path, scan_pdf=bars(4)), Late(3)
    first = entries(run(root, ONE, engines=[engine]))["scan.pdf"]
    engine.late, real = {2, 3}, folder._read_one

    def read_one(context, task, out):
        done = real(context, task, out)
        if task.found.path == "scan.pdf":
            (file_folder(root, first) / "document.json").unlink()
        return done

    monkeypatch.setattr(folder, "_read_one", read_one)
    entry = entries(run(root, ONE, engines=[engine]))["scan.pdf"]
    assert set(rules(root, entry)) == {2, 3} and entry.counts["lines"] == 2


def test_a_fresh_run_keeps_what_it_reads(tmp_path):
    root, engine = a_root(tmp_path, scan_pdf=bars(4)), Late(3)
    run(root, ONE, engines=[engine])
    engine.late = {2, 3}
    entry = entries(run(root, ONE, engines=[engine], fresh=True))["scan.pdf"]
    assert set(rules(root, entry)) == {2, 3} and changes(root)["changed"] == [entry.file_id]
    assert tried(entry) == ("review", "ocr", 2, 120)
    # Tries under another limit are counted from the start.
    entry = entries(run(root, replace(ONE, ocr_timeout_seconds=60), engines=[engine], fresh=True))["scan.pdf"]
    assert tried(entry) == ("review", "ocr", 1, 60)


def test_a_shorter_ocr_timeout_is_no_reason_to_try_again(tmp_path):
    """It could only read less. With two limits in turn the file was read in every run."""
    root, engine = a_root(tmp_path, scan_pdf=bars(4)), Late()
    needs, did = {1: 100, 2: 100, 3: 900, 4: 100}, []  # the seconds that OCR of each page takes
    for limit in (300, 60, 300, 60, 300):
        engine.late = {page for page, seconds in needs.items() if seconds > limit}
        report = run(root, replace(ONE, ocr_timeout_seconds=limit), engines=[engine])
        did.append(next(step.action for step in report.steps if step.path == "scan.pdf"))
        entry = entries(report)["scan.pdf"]
        assert entry.counts["lines"] == 3 and entry.ocr_limit == 300
    assert did == ["read", "reused", "read", "reused", "reused"]


def test_a_longer_limit_that_helped_nothing_is_not_tried_for_ever(tmp_path):
    root, engine = a_root(tmp_path, scan_pdf=bars(4)), Late(3)
    run(root, ONE, engines=[engine])
    engine.late, longer = {1, 2, 3, 4}, replace(ONE, ocr_timeout_seconds=300)
    for attempts, action in ((1, "read"), (2, "read"), (2, "reused")):
        report = run(root, longer, engines=[engine])
        entry = entries(report)["scan.pdf"]
        assert tried(entry) == ("review", "ocr", attempts, 300) and entry.counts["lines"] == 3
        assert next(step.action for step in report.steps if step.path == "scan.pdf") == action


def test_a_shorter_file_timeout_is_no_reason_either(tmp_path, monkeypatch):
    root = a_root(tmp_path)

    def read_file(data, name, *args, **kwargs):
        raise BudgetExceeded("file.timeout", "It took too long.")

    monkeypatch.setattr(isolation, "read_file", read_file)
    did = []
    for limit in (300, 60, 300, 60, 300):
        report = run(root, replace(ONE, file_timeout_seconds=limit))
        did.append(report.steps[0].action)
    assert did == ["read", "reused", "read", "reused", "reused"]


# ---- what a run says


def test_the_report_names_the_file_and_its_pages(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(9), scan_pdf=bars(4))
    engine = Late(2, 3, 4, 9)
    first = run(root, replace(ONE, jobs=2), engines=[engine]).notes
    late = [
        "register.pdf: OCR ran out of time on pages 2-4 and 9",
        "scan.pdf: OCR ran out of time on pages 2-4",
    ]
    limit = " (--ocr-timeout is 120 seconds). "
    again = "The next run tries again; a longer --ocr-timeout or fewer --jobs can help."
    assert first == [file + limit + again for file in late]
    second = run(root, ONE, engines=[engine]).notes
    left = "After 2 tries it is left as it is; only a longer --ocr-timeout or --fresh (it reads every file again) "
    assert second == [file + limit + left + "tries again." for file in late]
    assert run(root, ONE, engines=[engine]).notes == []  # only what this run read


@pytest.mark.parametrize(
    ("rule", "said", "help_"),
    [
        ("budget.page-time", "ran out of time (--page-timeout is 60 seconds)", "a longer --page-timeout"),
        ("budget.open-time", "ran out of time (--page-timeout is 60 seconds)", "a longer --page-timeout"),
        ("budget.page-memory", "ran out of memory (--page-memory-mb is 2048)", "a larger --page-memory-mb"),
        ("budget.open-memory", "ran out of memory (--page-memory-mb is 2048)", "a larger --page-memory-mb"),
    ],
)
def test_each_limit_has_its_own_advice(rule, said, help_, tmp_path, monkeypatch):
    def read(self, number, crosscheck):
        raise BudgetExceeded(rule, "It was stopped.")

    monkeypatch.setattr(isolation.PageReader, "read", read)
    root = a_root(tmp_path, scan_pdf=bars(3))
    (first,) = run(root, ONE, engines=[Late()]).notes
    help_ += " (it reads every PDF again)"
    assert first == f"scan.pdf: pages 1-3 {said}. The next run tries again; {help_} can help."
    (second,) = run(root, replace(ONE, jobs=2), engines=[Late()]).notes
    left = (
        f"After 2 tries it is left as it is; only {help_} or --fresh (it reads every file again) tries again."
    )
    assert second == f"scan.pdf: pages 1-3 {said}. {left}"


def test_a_file_with_several_causes_gets_one_note(tmp_path, monkeypatch):
    real = isolation.PageReader.read

    def read(self, number, crosscheck):
        if number == 1:
            raise BudgetExceeded("budget.page-time", "It was stopped.")
        return real(self, number, crosscheck)

    class Mixed(Late):
        def _wait(self, number):
            self.error = RuntimeError("no") if number == 3 else EngineTimeout("it took too long")
            super()._wait(number)

    monkeypatch.setattr(isolation.PageReader, "read", read)
    root = a_root(tmp_path, register_pdf=register(4))
    (note,) = run(root, replace(ONE, jobs=2, page_timeout_seconds=1.5), engines=[Mixed(2, 3)]).notes
    assert note == (
        "register.pdf: page 1 ran out of time (--page-timeout is 1.5 seconds); OCR ran out of time on page 2 "
        "(--ocr-timeout is 120 seconds); OCR failed on page 3 (the flags in its document.json say why). The next "
        "run tries again; a longer --page-timeout (it reads every PDF again), a longer --ocr-timeout or fewer "
        "--jobs can help."
    )


@pytest.mark.parametrize(
    ("pages", "said"),
    [
        ([7], "page 7"),
        ([1, 2], "pages 1 and 2"),
        ([1, 2, 3, 7, 9, 10], "pages 1-3, 7, 9 and 10"),
        (list(range(1, 60, 2)), "pages 1, 3, 5, 7, 9, 11, 13, 15, 17, 19 and 20 more"),
        ([0], "1 image"),
        ([0, 0, 0], "3 images"),
    ],
)
def test_pages_are_named_shortly(pages, said):
    assert folder._places(pages) == said


# ---- what the changes say


class Stubborn(Late):
    """`Late` that also reads the last page wrong, always, so the file needs review whatever else happens."""

    def __init__(self, *late, wrong):
        super().__init__(*late)
        self.wrong = wrong

    def read(self, image, languages):
        (line,) = super().read(image, languages)
        wrong = line.text.startswith(f"Page {self.wrong} ")
        return [replace(line, text="Page 77 of the registry.") if wrong else line]


@pytest.mark.parametrize("fresh", [False, True])
def test_a_retry_that_changes_a_verdict_is_listed(fresh, tmp_path):
    """The file, its key, its status and its chunk ids are the same. What the chunks say is not."""
    root, engine = a_root(tmp_path, register_pdf=register(4)), Stubborn(2, wrong=4)
    first = entries(run(root, ONE, engines=[engine]))["register.pdf"]
    held = (root / STATE / "chunks.jsonl").read_bytes()
    engine.late.clear()
    second = entries(run(root, ONE, engines=[engine], fresh=fresh))["register.pdf"]
    assert (first.status, first.chunk_ids) == (second.status, second.chunk_ids)
    assert (root / STATE / "chunks.jsonl").read_bytes() != held
    listed = changes(root)
    assert listed["changed"] == [second.file_id] and listed["chunks_changed"] == sorted(second.chunk_ids)
    assert listed["chunks_added"] == listed["chunks_removed"] == []


def test_a_retry_that_an_interruption_ended_is_kept_and_listed(tmp_path, monkeypatch):
    """The page was read, and the run was stopped before the manifest was written: the next one does not read
    the file again, and says that it changed."""
    root, engine = a_root(tmp_path, register_pdf=register(4)), Stubborn(2, wrong=4)
    run(root, ONE, engines=[engine])
    engine.late.clear()
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=[engine])
    monkeypatch.setattr(folder, "_install", real)
    engine.late.update({1, 2, 3, 4})  # a second reading now would be a worse one
    reads = count_reads(monkeypatch)
    entry = entries(run(root, ONE, engines=[engine]))["register.pdf"]
    assert reads.paths == [] and tried(entry) == ("review", "", 2, 0) and entry.counts["accepted"] == 3
    assert changes(root)["changed"] == [entry.file_id]
    run(root, ONE, engines=[engine])
    assert reads.paths == [] and changes(root) == NOTHING


def test_a_fresh_run_after_an_interrupted_retry_says_what_changed(tmp_path, monkeypatch):
    """What is in the file's folder is what this run reads too. The last run that ended had written other chunks."""
    root, engine = a_root(tmp_path, register_pdf=register(4)), Stubborn(2, wrong=4)
    run(root, ONE, engines=[engine])
    engine.late.clear()
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=[engine])
    monkeypatch.setattr(folder, "_install", real)
    entry = entries(run(root, ONE, engines=[engine], fresh=True))["register.pdf"]
    assert entry.retry == "" and changes(root)["changed"] == [entry.file_id]


def test_a_retry_that_only_repeats_lists_no_chunk_though_the_chunks_carry_names(tmp_path):
    """The chunks a file is given when it is read have no issuer yet. That alone is no change."""
    root, engine = a_root(tmp_path), Late(1)
    an_image(root)
    text = "<h1>Circular</h1><p>Issued by the Central Board of Direct Taxes.</p>"
    (root / "look.html").write_text(text + (root / "look.html").read_text("utf8"), encoding="utf8")
    namer = FakeNamer(reply(issuer=["Central Board of Direct Taxes"]))
    for attempts in (1, 2):
        entry = entries(run(root, ONE, engines=[engine], namer=namer))["look.html"]
        assert entry.attempts == attempts and entry.labels
    assert changes(root) == NOTHING


def test_the_limit_of_an_engine_that_the_caller_gives_is_the_one_that_counts(tmp_path):
    """`TesseractCli(timeout=5)` stops after 5 seconds, whatever the setting says."""
    root, engine = a_root(tmp_path, scan_pdf=bars(2)), Late(1)
    engine.timeout = 5
    for attempts, then in ((1, "The next run tries again"), (2, "After 2 tries it is left as it is")):
        report = run(root, ONE, engines=[engine])
        assert tried(entries(report)["scan.pdf"]) == ("review", "ocr", attempts, 5)
        assert "OCR ran out of time on page 1 (--ocr-timeout is 5 seconds)" in report.notes[0]
        assert then in report.notes[0]
    plan = folder.plan(root, ONE, engines=[engine])
    assert [step.action for step in plan.steps if step.path == "scan.pdf"] == ["reused"]
    engine.timeout, engine.late = 60, set()
    plan = folder.plan(root, ONE, engines=[engine])
    assert [step.action for step in plan.steps if step.path == "scan.pdf"] == ["read"]
    assert tried(entries(run(root, ONE, engines=[engine]))["scan.pdf"]) == ("review", "", 1, 0)


@pytest.mark.parametrize("limit", [math.inf, math.nan, 10**400], ids=["none", "no number", "a huge one"])
def test_an_engine_without_a_time_limit_leaves_an_index_that_can_be_read(limit, tmp_path):
    """JSON has no infinity. The next run found no manifest that it could read, and read every file again."""
    root, engine = a_root(tmp_path, scan_pdf=bars(2)), Late(1)
    engine.timeout = limit
    for attempts in (1, 2):
        report = run(root, ONE, engines=[engine])
        assert not any("could not be read" in note for note in report.notes)
        assert tried(entries(report)["scan.pdf"]) == ("review", "ocr", attempts, 120)
    assert run(root, ONE, engines=[engine]).notes == []


# ---- an index that 0.6.1 made


def as_0_6_1(root: Path, report, edit=lambda document: None, engines=None) -> None:
    """Give the index the keys 0.6.1 gave it, and its documents what `edit` says."""
    engines = [Late()] if engines is None else engines
    old = []
    for entry in report.manifest.files:
        if entry.status == "skipped":
            old.append(entry)
            continue
        was = entry.model_copy(update={"retry": "", "attempts": 0, "ocr_limit": 0})
        was.settings = folder._key_0_6_1(folder._settings(Config(jobs=1), engines, None), entry.format)
        place = file_folder(root, entry)
        document = json.loads((place / "document.json").read_bytes())
        edit(document)
        (place / "document.json").write_text(json.dumps(document), encoding="utf8")
        (place / "entry.json").write_text(was.model_dump_json(indent=2), encoding="utf8")
        old.append(was)
    manifest = Manifest(files=old, ragnaroq="0.6.1")
    (root / STATE / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf8")


def test_a_file_whose_stored_output_turns_out_unusable_is_in_no_list_of_those_kept(tmp_path, monkeypatch):
    """Its old metadata would stay in the folder's although it fails now."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.md").write_text("# Harbour rules", encoding="utf8")
    as_0_6_1(root, run(root, ONE, engines=[Late()]))

    def broken(*args):
        raise ValueError("no such entry")

    def crashed(*args):
        raise BudgetExceeded("file.crashed", "The reader for md files crashed.")

    monkeypatch.setattr(folder, "_rekey", broken)
    monkeypatch.setattr(isolation.FileReader, "read", crashed)
    report = run(root, ONE, engines=[Late()])
    assert [(step.action, step.why) for step in report.steps] == [
        ("read", folder.LOST)
    ] and report.failed == 1
    assert "Harbour rules" not in (root / STATE / "metadata.json").read_text(encoding="utf8")


def test_a_0_6_1_entry_with_ocr_reader_failed_gets_one_more_try(tmp_path, monkeypatch):
    root = a_root(tmp_path, bad_pdf=register(3), good_pdf=register(2))
    an_image(root)
    engine = Late(1, 3)
    as_0_6_1(root, run(root, ONE, engines=[engine]))
    reads = count_reads(monkeypatch)
    found = entries(run(root, ONE, engines=[engine]))
    assert sorted(reads.paths) == ["bad.pdf", "good.pdf", "look.html"]
    assert {path: entry.attempts for path, entry in found.items()} == {
        "bad.pdf": 2,  # its reading by 0.6.1 was the first
        "good.pdf": 2,
        "look.html": 2,
        "note.md": 0,
        "picture.png": 0,
    }
    assert changes(root)["changed"] == []
    reads.paths.clear()
    run(root, ONE, engines=[engine])
    assert reads.paths == []


@pytest.mark.parametrize(
    ("setting", "seconds", "commands"),
    [
        (120, (5,), False),
        (5, (5,), False),
        (120, (120,), False),
        (120, (300,), False),
        (300, (300,), False),
        (60, (None,), False),  # an engine that does not say when it stops
        (300, (None,), False),
        (120, (120, 60), True),  # beside the Tesseract of the commands
        (120, (120, 300), True),
    ],
)
def test_a_0_6_1_entry_gets_one_more_try_whatever_its_engines_allow(
    setting, seconds, commands, tmp_path, monkeypatch
):
    """0.6.1 did not store how long an engine had. An engine of the caller's own had what it has now, whether the
    caller has told the setting or not. Taken for the 120 seconds of the commands' Tesseract, less than that seemed
    to be less than was not enough, and more seemed to be a new limit, with two more tries."""
    engines = [Late(2) for _ in seconds]
    for number, (engine, own) in enumerate(zip(engines, seconds, strict=True)):
        engine.name, engine.by_setting = f"bars {number}", commands and not number
        if own:
            engine.timeout = own
    root, config = a_root(tmp_path, bad_pdf=register(3)), replace(ONE, ocr_timeout_seconds=setting)
    as_0_6_1(root, run(root, ONE, engines=engines), engines=engines)
    reads = count_reads(monkeypatch)
    assert tried(entries(run(root, config, engines=engines))["bad.pdf"])[1:3] == ("ocr", 2)
    run(root, config, engines=engines)
    assert reads.paths == ["bad.pdf"]


def test_a_0_6_1_entry_that_read_everything_is_not_read_again(tmp_path, monkeypatch):
    root = a_root(tmp_path, good_pdf=register(2), scan_pdf=bars(2))
    an_image(root)
    (root / "about.md").write_text("The flag `ocr.reader-failed` or page.failed is set.\n", encoding="utf8")
    as_0_6_1(root, run(root, ONE, engines=[Late()]))
    reads = count_reads(monkeypatch)
    run(root, ONE, engines=[Late()])
    assert reads.paths == [] and changes(root) == NOTHING


KILLED_IN_0_6_1 = "was killed by {}, perhaps for running out of memory or by a fault in the PDF parser"


@pytest.mark.parametrize(
    ("rule", "said", "again"),
    [
        ("page.failed", "TimeoutExpired", True),
        ("budget.page-time", "The page took too long", True),
        ("budget.open-time", "The file took too long", True),
        ("budget.page-memory", "The page needed too much", True),
        ("budget.page-glyphs", "The page holds too much", False),
        ("budget.page-limit", "The file has too many pages", False),
        ("page.crashed", "The page reader exited with code 7", False),
        ("page.crashed", f"The page reader {KILLED_IN_0_6_1.format('SIGSEGV')}", False),
        ("page.crashed", f"The page reader {KILLED_IN_0_6_1.format('SIGKILL')}", True),  # by the system
        ("pdf.open-failed", "The reader could not be started ([Errno 12] Cannot allocate memory)", True),
        ("pdf.open-failed", "The PDF could not be opened (PDFSyntaxError)", False),
    ],
)
def test_a_page_that_failed_in_0_6_1_gets_one_more_try(rule, said, again, tmp_path, monkeypatch):
    root = a_root(tmp_path, scan_pdf=bars(2))

    def fail(document):
        if document["source"]["format"] == "pdf":
            flag = {"rule": rule, "severity": "blocking", "message": f"{said} while reading."}
            document["pages"][1].update(kind="failed", lines=[], flags=[flag])

    as_0_6_1(root, run(root, ONE, engines=[Late()]), fail)
    reads = count_reads(monkeypatch)
    for _ in range(2):
        entry = entries(run(root, ONE, engines=[Late()]))["scan.pdf"]
    assert reads.paths == (["scan.pdf"] if again else []) and entry.retry == ""


@pytest.mark.parametrize(
    ("path", "error", "again"),
    [
        (
            "note.md",
            f"The reader for md files {KILLED_IN_0_6_1.format('SIGSEGV')} while reading this file.",
            False,
        ),
        (
            "note.md",
            f"The reader for md files {KILLED_IN_0_6_1.format('SIGKILL')} while reading this file.",
            True,
        ),
        ("note.md", "The reader could not be started ([Errno 12] Cannot allocate memory).", True),
        ("note.md", "Reading the file ran out of memory.", True),  # of the run's own process
        ("note.md", "Reading the file needed more than 2,048 MB; it was stopped.", False),
        ("good.pdf", f"The reader {KILLED_IN_0_6_1.format('SIGKILL')} before it could open the PDF.", True),
        ("good.pdf", "The reader could not be started ([Errno 11] Resource temporarily unavailable).", True),
        ("good.pdf", "The PDF could not be opened within the time limit.", True),
        ("good.pdf", "The PDF could not be opened (PDFSyntaxError).", False),
        ("good.pdf", "The PDF is encrypted.", False),
    ],
)
def test_a_file_that_the_system_kept_0_6_1_from_reading_gets_one_more_try(
    path, error, again, tmp_path, monkeypatch
):
    """0.6.1 filed it as a crash or as a broken PDF, which would come again."""
    root = a_root(tmp_path, good_pdf=register(2))
    memory = error.startswith("Reading the file ")
    rule = "file.memory" if memory else "file.crashed" if path == "note.md" else "pdf.unreadable"

    def fail(*args, **named):
        raise ConversionError(error) if rule == "pdf.unreadable" else BudgetExceeded(rule, error)

    with monkeypatch.context() as as_in_0_6_1:
        if path == "note.md":
            as_in_0_6_1.setattr(isolation, "read_file", fail)
        else:
            as_in_0_6_1.setattr(folder, "convert", fail)
        report = run(root, ONE, engines=[Late()])
    assert (entries(report)[path].rule, tried(entries(report)[path])) == (rule, ("failed", "", 0, 0))
    as_0_6_1(root, report)
    reads = count_reads(monkeypatch)
    entry = entries(run(root, ONE, engines=[Late()]))[path]
    assert reads.paths == ([path] if again else [])
    assert (entry.status == "failed") is not again
    assert changes(root)["changed"] == ([entry.file_id] if again else [])


def test_an_upgrade_under_a_shorter_limit_lists_no_file_that_it_leaves_alone(tmp_path, monkeypatch):
    """0.6.1 did not note that OCR ran out of time on a page. This run does, and does not take the file for one
    that an interrupted run has read."""
    root, shorter = a_root(tmp_path, good_pdf=register(2)), replace(ONE, ocr_timeout_seconds=60)
    as_0_6_1(root, run(root, ONE, engines=[Late()]), as_it_was_flagged("TimeoutExpired"))
    reads = count_reads(monkeypatch)
    entry = entries(run(root, shorter, engines=[Late()]))["good.pdf"]
    assert tried(entry)[1:] == ("ocr", 1, 120) and entry.chunk_ids
    assert reads.paths == [] and changes(root) == NOTHING


def as_it_was_flagged(why: str) -> Callable[[dict], None]:
    """What 0.6.1 made of page 2 of a PDF whose OCR failed for `why`: the name of an error, and no more."""

    def edit(document):
        if document["source"]["format"] == "pdf":
            page, flag = document["pages"][1], {"rule": "ocr.reader-failed", "severity": "review"}
            flag["message"] = f"ocr:bars could not read this page ({why})."
            if page["kind"] == "scanned":
                page.update(kind="failed", lines=[])
                flag = {"rule": "page.failed", "severity": "blocking", "message": f"{why} while reading."}
            page["flags"] = [flag]

    return edit


@pytest.mark.parametrize("make", [register, bars])
def test_a_time_out_of_0_6_1_counts_with_the_limit_it_had(make, tmp_path):
    """120 seconds: a shorter one reads nothing again, and a longer one starts the tries again."""
    root, engine, did = a_root(tmp_path, it_pdf=make(3)), Late(2), []
    as_0_6_1(root, run(root, ONE, engines=[Late()]), as_it_was_flagged("TimeoutExpired"))
    for limit in (60, 120, 120, 300, 300, 300, 120):
        report = run(root, replace(ONE, ocr_timeout_seconds=limit), engines=[engine])
        step = next(step for step in report.steps if step.path == "it.pdf")
        did.append((limit, step.action, *tried(entries(report)["it.pdf"])[1:]))
    assert did == [
        (60, "reused", "ocr", 1, 120),
        (120, "read", "ocr", 2, 120),
        (120, "reused", "ocr", 2, 120),
        (300, "read", "ocr", 1, 300),
        (300, "read", "ocr", 2, 300),
        (300, "reused", "ocr", 2, 300),
        (120, "reused", "ocr", 2, 300),
    ]


def test_a_page_that_failed_twice_does_not_keep_out_one_that_was_read(tmp_path):
    """0.6.1 flagged a page that OCR did not read in time by another rule. There is nothing of it either way."""
    root = a_root(tmp_path, scan_pdf=bars(4))
    late = as_it_was_flagged("TimeoutExpired")

    def both(document):
        late(document)
        if document["source"]["format"] == "pdf":
            document["pages"][2] = {**document["pages"][1], "number": 3}

    as_0_6_1(root, run(root, ONE, engines=[Late()]), both)
    entry = entries(run(root, ONE, engines=[Late(2)]))["scan.pdf"]
    assert rules(root, entry) == {2: {"ocr.timeout"}} and entry.counts["lines"] == 3


@pytest.mark.parametrize(
    ("why", "said"),
    [
        ("TimeoutExpired", "OCR ran out of time on page 2 (--ocr-timeout was 120 seconds)"),
        ("RuntimeError", "page 2 failed (the flags in its document.json say why)"),
    ],
)
def test_a_reading_of_0_6_1_that_is_kept_says_what_it_leaves_unread(why, said, tmp_path):
    root = a_root(tmp_path, scan_pdf=bars(3))
    as_0_6_1(root, run(root, ONE, engines=[Late()]), as_it_was_flagged(why))
    longer = replace(ONE, ocr_timeout_seconds=300)
    (note,) = run(root, longer, engines=[Late(2, 3)]).notes
    assert note.startswith(
        f"scan.pdf: {said}. This try read less of page 3, so the earlier reading is kept. "
    )


@pytest.mark.parametrize("wrong", [4, 2])
def test_an_upgrade_stopped_after_its_extra_try_says_what_changed(wrong, tmp_path, monkeypatch):
    """With 2, the page that nothing checked is now read otherwise: its line is flagged as before, for another
    reason, so no count tells the two readings apart."""
    root, engine = a_root(tmp_path, register_pdf=register(4)), Stubborn(2, wrong=wrong)
    as_0_6_1(root, run(root, ONE, engines=[engine]))
    engine.late.clear()
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=[engine])
    monkeypatch.setattr(folder, "_install", real)
    reads = count_reads(monkeypatch)
    entry = entries(run(root, ONE, engines=[engine]))["register.pdf"]
    assert reads.paths == [] and changes(root)["changed"] == [entry.file_id]


# ---- the limit itself


def test_tesseract_says_when_it_ran_out_of_time(tmp_path):
    slow = a_program(tmp_path, "tesseract", "import time; time.sleep(30)")
    started = time.monotonic()
    with pytest.raises(EngineTimeout, match=r"^it took longer than 0.3 seconds$"):
        TesseractCli(slow, timeout=0.3).read(Image.new("L", (20, 20)), ("eng",))
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("command", ["convert", "index"])
def test_the_ocr_timeout_option_reaches_tesseract(command, tmp_path, monkeypatch, capsys):
    code = "import sys, time; print('tesseract 5.0') if '--version' in sys.argv else time.sleep(30)"
    a_program(tmp_path, "tesseract", code)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    root = a_root(tmp_path, scan_pdf=bars(1))
    where = [str(root / "scan.pdf"), "--out", str(tmp_path / "out")] if command == "convert" else [str(root)]
    assert main([command, *where, "--ocr-timeout", "0.4", "--jobs", "1"]) == 2
    (stored,) = [
        path
        for path in tmp_path.rglob("document.json")
        if json.loads(path.read_bytes())["source"]["format"] == "pdf"
    ]
    (flag,) = json.loads(stored.read_bytes())["pages"][0]["flags"]
    assert (flag["rule"], flag["message"]) == (
        "ocr.timeout",
        "ocr:tesseract did not read the page: it took longer than 0.4 seconds.",
    )
    said = capsys.readouterr().err
    assert (
        command == "convert"
        or "scan.pdf: OCR ran out of time on page 1 (--ocr-timeout is 0.4 seconds)" in said
    )


def test_convert_gives_the_engines_it_finds_the_limit_of_its_settings(tmp_path, monkeypatch):
    code = "import sys, time; print('tesseract 5.0') if '--version' in sys.argv else time.sleep(30)"
    a_program(tmp_path, "tesseract", code)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    page = convert(bars(1), config=Config(ocr_timeout_seconds=0.4)).pages[0]
    assert "longer than 0.4 seconds" in page.flags[0].message


def test_a_trusted_text_layer_whose_check_timed_out_is_tried_again_too(tmp_path, monkeypatch):
    """Its lines are accepted without the check, so the file is `ok`. The page still says it was not run."""
    config = replace(ONE, policy=Policy(accept_native_without_crosscheck=True))
    root = a_root(tmp_path, register_pdf=register(2))
    entry = entries(run(root, config, engines=[Late(2)]))["register.pdf"]
    assert tried(entry) == ("ok", "ocr", 1, 120)
    reads = count_reads(monkeypatch)
    entry = entries(run(root, config, engines=[Late()]))["register.pdf"]
    assert reads.paths == ["register.pdf"] and tried(entry) == ("ok", "", 2, 0)


def test_a_page_too_large_to_draw_is_not_tried_again(tmp_path, monkeypatch):
    root = a_root(tmp_path, scan_pdf=bars(1))
    monkeypatch.setattr(native, "fitting_dpi", lambda *args: 20)
    config = replace(ONE, isolate_pages=False)
    entry = entries(run(root, config, engines=[Late()]))["scan.pdf"]
    assert rules(root, entry) == {1: {"render.too-large"}} and entry.retry == ""
