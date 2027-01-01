"""A system that gives no more threads or processes, as under `ulimit -u` or the limit of a container: the work
goes on with those there are, and nothing waits for what never comes."""

import contextlib
import errno
import gc
import io
import json
import os
import pickle
import resource
import subprocess
import sys
import threading
import time
import tracemalloc
import zlib
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pypdf
import pytest
from folder_parts import inside, patch_inside
from PIL import Image, ImageFile
from pypdf.errors import PdfReadError
from reportlab.pdfgen import canvas
from test_jobs import (
    FOUR,
    ONE,
    SERVE,
    Bars,
    a_program,
    bars,
    children,
    expected,
    index,
    ours,
    pages_with_images,
    state,
    texts,
)
from test_safety import ended_by_macos, with_entry

from ragnaroq import Config, ConversionError, convert, folder, isolation, jobs, pipeline
from ragnaroq.isolation import FileReader, PageReader, Writer
from ragnaroq.jobs import Slots
from ragnaroq.ocr import EngineTimeout
from ragnaroq.ocr.tesseract import TesseractCli


def allow(patched, threads: int) -> None:
    """Let the system run only this many more threads at once."""
    real, before = threading.Thread.start, threading.active_count()

    def start(thread):
        if threading.active_count() - before >= threads:
            raise RuntimeError("can't start new thread")
        real(thread)

    patched.setattr(threading.Thread, "start", start)


@pytest.mark.timing
@pytest.mark.parametrize("threads", range(4))
def test_a_pool_does_all_its_work_with_the_threads_it_gets(threads, monkeypatch):
    allow(monkeypatch, threads)
    pool = jobs.Pool(4, "ragnaroq-test")
    done = [pool.submit(lambda number: number * 2, number) for number in range(9)]
    assert [one.result(5) for one in done] == [number * 2 for number in range(9)]
    with pytest.raises(ZeroDivisionError):
        pool.submit(lambda: 1 / 0).result(5)
    assert len(ours()) <= threads
    started = time.monotonic()
    pool.shutdown()
    assert time.monotonic() - started < 0.5 and not ours()  # no wait for a thread that never ran


@pytest.mark.parametrize("threads", range(4))
def test_a_worker_that_started_only_in_part_is_not_kept(threads, monkeypatch):
    """A process without the threads that carry its answers would be waited for, for ever by `Writer`."""
    reader, writer = isolation.FileReader(Config()), isolation.Writer()
    with monkeypatch.context() as patched:
        allow(patched, threads)
        if threads < 3:
            with pytest.raises(
                isolation.BudgetExceeded, match="The reader for md files could not be started"
            ):
                reader.read(b"# A note", "a.md")
            with pytest.raises(isolation.BudgetExceeded, match="The reader could not be started"):
                isolation.PageReader(bars(1), Config())
            assert not children()
        if threads < 2:
            with pytest.raises(isolation.WriterFailed, match="The writer could not be started"):
                writer.call(len, "abc")
            assert not children()
    with reader, writer_of(writer):
        assert [line.text for line in reader.read(b"# A note", "a.md").document.lines()] == ["A note"]
        assert writer.call(len, "abc") == 3
    assert not children()


class writer_of:
    """`writer` as a context that closes it."""

    def __init__(self, writer):
        self.writer = writer

    def __enter__(self):
        return self.writer

    def __exit__(self, *_):
        self.writer.close()


def free_places(slots: Slots) -> int:
    """How many more pages could be drawn now. A page that waits for a place that nobody gives back waits for
    ever, and with it every other file of the run."""
    return sum(slots._images.acquire(blocking=False) for _ in range(9))


def test_a_page_that_cannot_be_handed_on_gives_its_place_back_and_is_read_alone(monkeypatch):
    slots = Slots(4)

    def submit(*_):
        raise MemoryError

    monkeypatch.setattr(jobs.Pool, "submit", submit)
    document = convert(bars(7), config=FOUR, engines=[Bars()], slots=slots)
    assert texts(document) == expected(7) and free_places(slots) == 5


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four"])
def test_a_document_that_ends_in_the_middle_gives_all_its_places_back(config, monkeypatch):
    """Its first page raises what should not have come out, while the pages after it wait."""
    slots, real = Slots(config.jobs), pipeline._read_image

    def read(got, *args):
        if got.page.number == 1:
            time.sleep(0.3)
            raise RuntimeError("no")
        return real(got, *args)

    monkeypatch.setattr(pipeline, "_read_image", read)
    with pytest.raises(RuntimeError, match="no"):
        convert(bars(9), config=config, engines=[Bars(lambda number: time.sleep(0.3))], slots=slots)
    assert free_places(slots) == config.jobs + 1


@pytest.mark.parametrize("threads", range(3, 9))
def test_a_document_is_the_same_whatever_threads_its_pages_get(threads, monkeypatch):
    slow = Bars(lambda number: time.sleep(0.1), parallel=True)  # so that no thread is idle for the next page
    with monkeypatch.context() as patched:
        allow(patched, threads)
        few = convert(bars(6), config=FOUR, engines=[slow])
    assert texts(few) == texts(convert(bars(6), config=ONE, engines=[Bars()]))
    assert not ours() and not children()


SHORT = """
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[3])
from test_jobs import FOUR, index
from test_shortage import allow


class Patched:
    setattr = staticmethod(setattr)


root, threads = Path(sys.argv[1]), int(sys.argv[2])
allow(Patched, threads)
index(root, FOUR)
"""


@pytest.mark.parametrize("threads", [0, 1, 2, 3, 4, 6, 9, 14])
def test_a_run_ends_whatever_threads_it_gets(threads, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    for number in range(9):
        (root / f"{number}.pdf").write_bytes(bars(3, number))
        (root / f"{number}.md").write_text(f"# Note {number}\n\nThe harbour.\n", encoding="utf8")
    command = [sys.executable, "-c", SHORT, root, str(threads), Path(__file__).parent]
    ran = subprocess.run(command, capture_output=True, timeout=100)
    assert ran.returncode == 0, ran.stderr.decode()


def a_note_and_a_scan(root: Path) -> Path:
    root.mkdir()
    (root / "note.md").write_text("# Note\n\nThe harbour.\n", encoding="utf8")
    (root / "scan.pdf").write_bytes(bars(4))
    return root


def test_a_file_whose_reader_was_not_started_is_read_by_the_next_run(tmp_path, monkeypatch):
    """0.6.1 kept such a failure until the file or a setting changed, and called a PDF unreadable for it."""
    root, whole = a_note_and_a_scan(tmp_path / "root"), a_note_and_a_scan(tmp_path / "whole")
    with monkeypatch.context() as patched:
        allow(patched, 0)
        entries = index(root, ONE).manifest.files
    assert [(entry.status, entry.rule) for entry in entries] == [("failed", "reader.not-started")] * 2
    limit = "could not be started: a limit on processes, open files or memory was reached (can't start new thread)."
    assert all(limit in entry.error for entry in entries)
    assert index(root, ONE).failed == index(whole, ONE).failed == 0
    states = [{**state(one), ".ragnaroq/changes.json": b""} for one in (root, whole)]
    assert states[0] == states[1]


def test_a_page_whose_reader_was_not_started_again_is_tried_once_more(tmp_path, monkeypatch):
    """The reader breaks on page 2, and no other can be started for the pages after it."""
    root = a_note_and_a_scan(tmp_path / "root")
    breaks = "real = i.read_one; i.read_one = lambda pdf, number, *a: os._exit(3) if number == 2 else real(pdf, number, *a); "
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SERVE + breaks + "i._serve()")
    with monkeypatch.context() as patched:
        engine = Bars(lambda number: allow(patched, 0))
        entry = index(root, ONE, [engine]).manifest.files[1]
    pages = json.loads((root / f".ragnaroq/files/{entry.file_id}/document.json").read_bytes())["pages"]
    assert [[flag["rule"] for flag in page["flags"]] for page in pages[1:]] == [
        ["page.crashed"],
        ["reader.not-started"],
        ["reader.not-started"],
    ]
    assert (entry.retry, entry.attempts) == ("page", 1)
    entry = index(root, ONE, [Bars()]).manifest.files[1]
    assert (entry.retry, entry.counts["pages_failed"]) == ("", 1)


@pytest.mark.parametrize("rule", ["budget.open-time", "budget.open-memory", "reader.killed"])
def test_a_pdf_that_could_not_be_opened_in_time_is_tried_once_more(rule, tmp_path, monkeypatch):
    """As any other file that ran out of time is; so is one that ran out of memory, or whose reader the system
    killed."""
    root, reads = a_note_and_a_scan(tmp_path / "root"), []

    def start(reader):
        reads.append(1)
        raise isolation.BudgetExceeded(rule, "No.")

    monkeypatch.setattr(isolation.PageReader, "_start", start)
    entries = [index(root, ONE).manifest.files[1] for _ in range(3)]
    assert [(entry.status, entry.rule, entry.attempts) for entry in entries] == [
        ("failed", rule, 1),
        ("failed", rule, 2),
        ("failed", rule, 2),
    ]
    assert len(reads) == 2


@pytest.mark.parametrize("jobs", [ONE, FOUR], ids=["one job", "four"])
def test_what_the_system_killed_is_not_called_a_crash(jobs, tmp_path, monkeypatch):
    """It kills what takes too much memory, or what stands beside it. So it is tried once more."""
    root = a_note_and_a_scan(tmp_path / "root")
    dies = "os.kill(os.getpid(), 9)"
    one = f"real = i.read_one; i.read_one = lambda pdf, n, *a: {dies} if n == 2 else real(pdf, n, *a); "
    with monkeypatch.context() as patched:
        patched.setattr(isolation, "_BOOTSTRAP", SERVE + one + "i._serve()")
        patched.setattr(
            isolation,
            "_FILES_BOOTSTRAP",
            SERVE + f"i._read_file = lambda *a: {dies}; i._serve(i._answer_files)",
        )
        note, scan = index(root, jobs).manifest.files
    assert (note.status, note.rule, note.attempts) == ("failed", "reader.killed", 1)
    assert "The reader for md files was killed by SIGKILL, perhaps for running out of memory" in note.error
    document = json.loads((root / f".ragnaroq/files/{scan.file_id}/document.json").read_bytes())
    assert [flag["rule"] for page in document["pages"] for flag in page["flags"]] == ["reader.killed"]
    assert (scan.retry, scan.attempts) == ("page", 1)
    report = index(root, jobs)
    assert [(step.action, step.why) for step in report.steps] == [
        ("read", folder.FAILED),
        ("read", folder.PARTLY),
    ]
    assert report.failed == 0 and report.manifest.files[1].counts["pages_failed"] == 0


@pytest.mark.parametrize("config, failed", [(ONE, 1), (FOUR, 0)], ids=["one job", "four"])
def test_an_answer_that_finds_no_memory_is_not_called_a_crash(config, failed, monkeypatch):
    real, full = isolation._receive, iter([True])

    def receive(stream):
        reply = real(stream)
        if reply[0] == "ok" and next(full, False):
            raise MemoryError
        return reply

    monkeypatch.setattr(isolation, "_receive", receive)
    pages = convert(bars(3), config=config, engines=[]).pages
    flags = [flag for page in pages for flag in page.flags if flag.rule.startswith(("page.", "reader."))]
    assert [flag.rule for flag in flags] == ["reader.killed"] * failed
    assert all(flag.message.endswith("no memory was left to take its answer.") for flag in flags)


@pytest.mark.parametrize("config, rules", [(ONE, ["reader.killed"]), (FOUR, [])], ids=["one job", "four"])
def test_a_page_for_which_no_memory_is_left_here_is_no_broken_page(config, rules, monkeypatch):
    """This process ran out of it while it waited for the page. Filed as broken, it would never be read again."""
    real, asked = isolation._Worker._reply, []

    def reply(worker, seconds):
        asked.append(1)
        if len(asked) == 3:  # the first is that to the opening of the file
            raise MemoryError
        return real(worker, seconds)

    monkeypatch.setattr(isolation._Worker, "_reply", reply)
    document = convert(bars(3), config=config, engines=[Bars(parallel=True)])
    flags = [flag for page in document.pages for flag in page.flags]
    assert [flag.rule for flag in flags] == rules
    assert all(flag.message == "No memory was left to read this page." for flag in flags)
    if not rules:
        assert texts(document) == expected(3)


# ---- a run whose jobs find no room beside each other


def allow_programs(patched, most: int) -> None:
    """Let the system run only this many programs at once."""
    real, lock, alive = subprocess.Popen, threading.Lock(), []

    class Limited(real):
        def __init__(self, *args, **named):
            with lock:
                alive[:] = [one for one in alive if one.returncode is None]
                if len(alive) >= most:
                    raise BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")
                super().__init__(*args, **named)
                alive.append(self)

    patched.setattr(subprocess, "Popen", Limited)


def a_mixed_folder(root: Path) -> Path:
    root.mkdir()
    for number in range(6):
        (root / f"{number}.pdf").write_bytes(bars(3, number))
        (root / f"{number}.md").write_text(f"# Note {number}\n\nThe harbour.\n", encoding="utf8")
    pages_with_images(root, 2)
    return root


def with_moves(root: Path, *engines) -> Path:
    """An indexed folder in which files have moved, and have copies, since."""
    index(a_mixed_folder(root), ONE, engines)
    (root / "sub").mkdir()
    for old, new in (("0.pdf", "sub/0.pdf"), ("1.md", "sub/1.md"), ("2.pdf", "z.pdf")):
        (root / old).rename(root / new)
    (root / "2.pdf").write_bytes(bars(2))
    for old, new in (("3.pdf", "sub/3.pdf"), ("2.pdf", "sub/2.pdf")):
        (root / new).write_bytes((root / old).read_bytes())
    return root


def a_program_engine() -> Bars:
    """Reads each page with a program of its own, as Tesseract does."""
    return Bars(lambda number: subprocess.run(["sleep", "0.05"], check=True), parallel=True)


@pytest.mark.parametrize(
    "threads, programs",
    [(6, 99), (8, 99), (12, 99), (20, 99), (99, 3), (99, 4), (99, 6), (99, 9), (99, 13), (9, 5)],
)
def test_a_run_reads_everything_where_one_job_has_room(threads, programs, tmp_path, monkeypatch):
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    index(whole, ONE, [a_program_engine()])
    with monkeypatch.context() as patched:
        allow(patched, threads)
        allow_programs(patched, programs)
        report = index(root, FOUR, [a_program_engine()])
    assert report.failed == 0
    assert state(root) == state(whole)
    assert not ours() and not children()


def test_a_run_says_that_it_went_on_with_fewer_jobs(tmp_path, monkeypatch):
    root = a_mixed_folder(tmp_path / "root")
    with monkeypatch.context() as patched:
        allow_programs(patched, 3)
        few = index(root, FOUR, [a_program_engine()])
    (note,) = few.notes
    assert note.startswith("The system had no room for 4 jobs at once (")
    assert "Resource temporarily unavailable" in note
    assert note.endswith("The run went on with 1, which gives the same result, only later.")
    assert index(root, replace(FOUR, chunk_chars=500), [a_program_engine()]).notes == []


class Crowded(Bars):
    """An engine for which the system has room only when nothing else is in it."""

    def __init__(self, error):
        super().__init__(self._read, parallel=True)
        self.error = error

    def _read(self, number):
        time.sleep(0.05)
        if self.inside > 1:
            raise self.error


NO_ROOM = {
    "processes": BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable"),
    "open files": OSError(errno.EMFILE, "Too many open files"),
    "memory": MemoryError(),
    "threads": RuntimeError("can't start new thread"),
}


class error(Exception):
    """As `cv2.error`."""


# What libraries that do not raise a MemoryError say of it, word for word.
IN_LIBRARIES = {
    "torch": RuntimeError(
        "[enforce fail at alloc_cpu.cpp:127] err == 0. DefaultCPUAllocator: can't allocate memory: you tried "
        "to allocate 324000000 bytes. Error code 12 (Cannot allocate memory)"
    ),
    "OpenCV": error(
        "OpenCV(5.1.0) /io/opencv/modules/core/src/alloc.cpp:73: error: (-4:Insufficient memory) Failed to "
        "allocate 432000000 bytes in function 'OutOfMemoryError'\n"
    ),
}
# What Python itself raises in place of a MemoryError: it found no memory for that one either, or none to load a
# library. Of that, newer Linux systems do not say why.
IN_OTHER_WORDS = {
    "ended": SystemError("error return without exception set"),
    "returned": SystemError("<function f at 0x7f> returned NULL without setting an exception"),
    "import": ImportError("_rust.abi3.so: failed to map segment from shared object"),
    "import on an older system": ImportError(
        "libzstd.so.1: failed to map segment from shared object: Cannot allocate memory"
    ),
    "ctypes": OSError("libpdfium.so: failed to map segment from shared object"),
    "the system": OSError(errno.ENOMEM, "Cannot allocate memory"),
}


@pytest.mark.parametrize("error", [*NO_ROOM.values(), *IN_LIBRARIES.values()], ids=[*NO_ROOM, *IN_LIBRARIES])
def test_pages_that_found_no_room_are_read_again_one_by_one(error):
    document = convert(bars(6), config=FOUR, engines=[Crowded(error)])
    assert texts(document) == expected(6)
    assert not [flag for page in document.pages for flag in page.flags]


@pytest.mark.parametrize("rule", ["budget.page-time", "reader.killed", "page.crashed"])
def test_a_second_reading_of_a_page_takes_nothing_away(rule, monkeypatch):
    """The first one had its lines, and no room for the engine that checks them."""
    real, reads, full = PageReader.read, [], iter([NO_ROOM["processes"]])

    def check(number):
        if number == 2 and (none_left := next(full, None)):
            raise none_left

    def read(reader, number, crosscheck):
        reads.append(number)
        if reads.count(number) == 2:
            raise isolation.BudgetExceeded(rule, "It was stopped.")
        return real(reader, number, crosscheck)

    checking = Bars(check, parallel=True)
    checking.name = "checking"
    monkeypatch.setattr(PageReader, "read", read)
    document = convert(bars(3), config=FOUR, engines=[Bars(parallel=True), checking])
    assert reads == [1, 2, 3, 2] and texts(document) == expected(3)
    assert [flag.rule for page in document.pages for flag in page.flags] == ["ocr.no-room"]


def test_another_error_of_an_engine_is_no_want_of_room():
    def fails(number):
        raise OSError(errno.ENOSPC, "No space left on device")

    engine = Bars(fails, parallel=True)
    pages = convert(bars(6), config=FOUR, engines=[engine]).pages
    assert {flag.rule for page in pages for flag in page.flags} == {"ocr.reader-failed"}
    assert engine.calls == 6  # one for each page


def test_a_page_with_no_room_at_all_says_so():
    def full(number):
        if number == 2:
            raise NO_ROOM["processes"]

    for config in (ONE, FOUR):
        pages = convert(bars(3), config=config, engines=[Bars(full, parallel=True)]).pages
        (flag,) = pages[1].flags
        assert (pages[1].kind, flag.rule) == ("failed", "ocr.no-room")
        assert flag.message == (
            "The system had no room for ocr:bars to read this page: a limit on processes, open files or "
            f"memory was reached (BlockingIOError: [Errno {errno.EAGAIN}] Resource temporarily unavailable)."
        )


def test_a_tesseract_that_the_system_killed_found_no_room(tmp_path):
    killed = a_program(tmp_path, "tesseract", "import os; os.kill(os.getpid(), 9)")
    with pytest.raises(RuntimeError, match="Tesseract was killed by SIGKILL") as caught:
        TesseractCli(killed).read(Image.new("L", (20, 20)), ("eng",))
    assert isolation.no_room(caught.value)
    broken = a_program(tmp_path, "broken", "import os; os.kill(os.getpid(), 11)")
    with pytest.raises(RuntimeError, match="Tesseract was killed by SIGSEGV") as caught:
        TesseractCli(broken).read(Image.new("L", (20, 20)), ("eng",))
    assert not isolation.no_room(caught.value)


@pytest.mark.parametrize("config, rules", [(ONE, ["reader.killed"]), (FOUR, [])], ids=["one job", "four"])
def test_a_page_that_this_process_has_no_memory_to_read_is_no_broken_page(config, rules, monkeypatch):
    """Without isolation the pages are read in this process, beside the OCR of the pages before."""
    real, reads = isolation.read_one, []

    def read(pdf, number, *others):
        reads.append(number)
        if reads == [1, 2]:
            raise MemoryError
        return real(pdf, number, *others)

    monkeypatch.setattr(isolation, "read_one", read)
    config = replace(config, isolate_pages=False)
    document = convert(bars(3), config=config, engines=[Bars(parallel=True)])
    assert [flag.rule for page in document.pages for flag in page.flags] == rules
    assert reads == ([1, 2, 3, 2] if config.jobs > 1 else [1, 2, 3])
    if config.jobs > 1:
        assert texts(document) == expected(3)


class Misreads(Bars):
    """Reads each line another way than `Bars`, so that a third reader is asked for it."""

    name = "misreads"

    def read(self, image, languages):
        return [
            replace(line, text=line.text.replace("Entry", "Retry 7"))
            for line in super().read(image, languages)
        ]


class Third:
    """A third reader that agrees with `Bars` on page 1. It raises each of `errors` first."""

    name, parallel = "third", False

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), 0

    def version(self) -> str:
        return "1"

    def prepare(self) -> None:
        pass

    def read_line(self, image, max_new_tokens, seconds) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return expected(1)[0]


def no_second_page_reader(patched) -> list:
    """Let the system give no process for the second page reader that is started: the one that draws the page of
    a scan again for the third reader."""
    real, starts = subprocess.Popen, []

    class Popen(real):
        def __init__(self, args, *others, **named):
            if isolation._BOOTSTRAP in args:
                starts.append(args)
                if len(starts) == 2:
                    raise NO_ROOM["processes"]
            super().__init__(args, *others, **named)

    patched.setattr(subprocess, "Popen", Popen)
    return starts


def a_disputed_scan(root: Path) -> Path:
    root.mkdir()
    (root / "scan.pdf").write_bytes(bars(1))
    return root


WANTS_ROOM = ["to draw the page", *IN_LIBRARIES, "memory"]


def third_without(what: str, patched) -> Third:
    if what == "to draw the page":
        no_second_page_reader(patched)
        return Third()
    return Third({**NO_ROOM, **IN_LIBRARIES}[what])


@pytest.mark.parametrize("what", WANTS_ROOM)
def test_what_the_third_reader_had_no_room_for_beside_others_is_read_alone(what, tmp_path, monkeypatch):
    whole, root = a_disputed_scan(tmp_path / "whole"), a_disputed_scan(tmp_path / "root")
    engines = [Bars(parallel=True), Misreads(parallel=True)]
    index(whole, ONE, engines, third_reader=Third())
    with monkeypatch.context() as patched:
        report = index(root, FOUR, engines, third_reader=third_without(what, patched))
    assert "The system had no room for 4 jobs at once" in report.notes[0]
    assert state(root) == state(whole)


@pytest.mark.parametrize("what", WANTS_ROOM)
def test_what_the_third_reader_had_no_room_for_is_tried_by_the_next_run(what, tmp_path, monkeypatch):
    root, engines = a_disputed_scan(tmp_path / "root"), [Bars(), Misreads()]
    with monkeypatch.context() as patched:
        report = index(root, ONE, engines, third_reader=third_without(what, patched))
    (entry,), (note,) = report.manifest.files, report.notes
    assert (entry.retry, entry.attempts) == ("ocr", 1)
    assert "the system had no room for the OCR of page 1" in note and "The next run tries again" in note
    third = Third()
    (entry,) = index(root, ONE, engines, third_reader=third).manifest.files
    assert (entry.retry, entry.counts["accepted"], third.calls) == ("", 1, 1)


def test_an_image_that_was_not_described_is_counted_once(tmp_path):
    """However often its file was done."""

    class Silent:
        name, parallel, calls = "silent", False, 0

        def version(self):
            return "1"

        def describe(self, image, seconds):
            self.calls += 1
            raise RuntimeError("no")

    root, full, describer = tmp_path / "root", iter([NO_ROOM["processes"]]), Silent()
    root.mkdir()
    Image.effect_noise((200, 200), 90).save(root / "picture.png")
    (root / "note.html").write_text("<h1>Note</h1><p>The harbour.</p><img src='picture.png'>")

    def before(number):
        if none_left := next(full, None):
            raise none_left

    report = index(root, FOUR, [Bars(before, parallel=True)], describer=describer)
    assert "no room for 4 jobs" in report.notes[0] and describer.calls == 2
    assert report.notes[1:] == ["1 images could not be described by the model."]


def test_a_file_with_no_room_is_tried_once_more_by_the_next_run(tmp_path):
    root, engine = a_note_and_a_scan(tmp_path / "root"), Crowded(NO_ROOM["processes"])
    engine.before = lambda number: (_ for _ in ()).throw(engine.error)
    for attempts in (1, 2):
        report = index(root, FOUR, [engine])
        entry = report.manifest.files[1]
        assert (entry.retry, entry.attempts) == ("ocr", attempts)
    assert "the system had no room for the OCR of pages 1-4" in report.notes[0]
    engine.before = lambda number: None
    assert index(root, FOUR, [engine]).manifest.files[1].retry == "ocr"  # as after a time-out


def test_what_is_said_of_a_file_is_what_its_last_reading_says(tmp_path, monkeypatch):
    """Of a first one, whose output found no room, nothing is left."""
    root, late = tmp_path / "root", [1]
    root.mkdir()
    (root / "scan.pdf").write_bytes(bars(4))

    def before(number):
        if number == 2 and late:
            late.pop()
            raise EngineTimeout("it took longer than 120 seconds")

    left = short_of(monkeypatch, "_install", NO_ROOM["open files"])
    report = index(root, FOUR, [Bars(before, parallel=True)])
    [entry] = report.manifest.files
    assert not left and not late and (entry.retry, entry.counts["pages_failed"]) == ("", 0)
    [note] = report.notes
    assert note.startswith("The system had no room for 4 jobs at once")


@pytest.mark.parametrize("what", ["the version of the engine", "the output"])
@pytest.mark.parametrize("error", NO_ROOM.values(), ids=NO_ROOM)
def test_a_file_that_was_read_is_not_lost_for_want_of_room(error, what, tmp_path, monkeypatch):
    """What asks Tesseract for its version is a program too, started when the pages are read."""

    class Asked(Bars):
        asked = 0

        def version(self):
            self.asked += 1  # first by the run, for the reading keys
            if what == "the version of the engine" and self.asked == 2:
                raise error
            return "1"

    whole, root, one = (a_note_and_a_scan(tmp_path / name) for name in ("whole", "root", "one"))
    index(whole, ONE, [Bars(parallel=True)])
    for folder_, config in ((root, FOUR), (one, ONE)):
        with monkeypatch.context() as patched:
            left = [] if what != "the output" else short_of(patched, "_write_document", error)
            report = index(folder_, config, [Asked(parallel=True)])
        assert not left
        if config is FOUR:  # done once more, by itself
            assert report.failed == 0 and "The system had no room for 4 jobs at once" in report.notes[0]
        else:
            (failed,) = [entry for entry in report.manifest.files if entry.status == "failed"]
            assert failed.rule in ("reader.not-started", "reader.killed")
            index(one, replace(ONE, page_memory_mb=4096), [Bars(parallel=True)])
        assert state(folder_).keys() == state(whole).keys()
    assert state(root) == state(whole)


@pytest.mark.parametrize("error", NO_ROOM.values(), ids=NO_ROOM)
def test_a_run_that_cannot_ask_an_engine_for_its_version_reads_nothing(error, tmp_path):
    """Taken for another version, every file would be read again."""

    class Unasked(Bars):
        def version(self):
            raise error

    root = a_note_and_a_scan(tmp_path / "root")
    index(root, ONE, [Bars()])
    before = state(root)
    for run in (index, lambda *given: folder.plan(given[0], given[1], engines=given[2])):
        with pytest.raises(type(error)):
            run(root, ONE, [Unasked()])
    assert state(root) == before


def test_a_file_for_which_memory_ran_out_beside_others_is_read_alone(tmp_path, monkeypatch):
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    index(whole, ONE)
    real, inside = isolation.read_file, []

    def read(*args, **named):
        inside.append(1)
        try:
            time.sleep(0.1)
            if len(inside) > 1:
                raise MemoryError
            return real(*args, **named)
        finally:
            inside.pop()

    monkeypatch.setattr(isolation, "read_file", read)
    assert index(root, FOUR).failed == 0
    assert state(root) == state(whole)


def test_a_file_that_this_process_had_no_memory_for_is_tried_once_more(tmp_path, monkeypatch):
    """Up to 0.6.1 it stayed as it was until it changed."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.md").write_text("# Note\n\nThe harbour.\n", encoding="utf8")

    def tries(times: int) -> list[tuple]:
        """What becomes of the file in that many runs, of which the first two would have no memory for it."""
        full, found = [1, 1], []

        def read(*args, **named):
            if full:
                full.pop()
                raise MemoryError
            return real(*args, **named)

        with monkeypatch.context() as patched:
            patched.setattr(isolation, "read_file", read)
            for run in range(times):
                report = index(root, ONE, fresh=not run)
                [entry], [step] = report.manifest.files, report.steps
                found.append((step.action, entry.status, entry.rule, entry.attempts))
        return found

    real = isolation.read_file
    assert tries(3) == [
        ("read", "failed", "reader.killed", 1),
        ("read", "failed", "reader.killed", 2),
        ("reused", "failed", "reader.killed", 2),
    ]
    index(root, ONE, fresh=True)
    assert tries(1) == [("read", "failed", "reader.killed", 1)]
    [entry] = index(root, ONE).manifest.files
    assert (entry.status, entry.error, len(entry.chunk_ids)) == ("ok", "", 1)


@pytest.mark.parametrize("error", [*NO_ROOM.values(), *IN_LIBRARIES.values()], ids=[*NO_ROOM, *IN_LIBRARIES])
def test_a_pdf_that_found_no_room_to_be_opened_is_not_called_damaged(error, monkeypatch):
    def reader(stream):
        raise error

    monkeypatch.setattr(pypdf, "PdfReader", reader)
    with pytest.raises(type(error)) as caught:
        convert(bars(1), engines=[])
    assert caught.value is error


@pytest.mark.parametrize("error", IN_OTHER_WORDS.values(), ids=IN_OTHER_WORDS)
def test_a_pdf_for_which_no_memory_was_left_is_not_called_damaged_in_other_words(error, monkeypatch):
    def reader(stream):
        raise error

    monkeypatch.setattr(pypdf, "PdfReader", reader)
    with pytest.raises(MemoryError):
        convert(bars(1), engines=[])


def of_pypdf(cause: Exception) -> PdfReadError:
    """An error of pypdf's own with another inside it."""
    error = PdfReadError("Error reading PDF file.")
    error.__cause__ = cause
    return error


@pytest.mark.parametrize(
    "error", [of_pypdf(MemoryError()), of_pypdf(of_pypdf(MemoryError()))], ids=["once", "twice"]
)
def test_a_pdf_for_which_pypdf_had_no_memory_is_read_by_the_next_run(error, tmp_path, monkeypatch):
    """pypdf wraps a MemoryError in one error of its own, or in two. 0.6.2 took it for a damaged file."""

    def reader(stream):
        raise error

    root = a_note_and_a_scan(tmp_path / "root")
    with monkeypatch.context() as patched:
        patched.setattr(pypdf, "PdfReader", reader)
        entry = index(root, ONE).manifest.files[1]
    assert (entry.status, entry.rule) == ("failed", "reader.killed")
    assert entry.error == "Reading the file ran out of memory."
    assert index(root, ONE).failed == 0


@pytest.mark.parametrize("error", [MemoryError(), of_pypdf(MemoryError())], ids=["as it is", "wrapped"])
@pytest.mark.parametrize("entry", ["/OpenAction 9 0 R", "/AcroForm 9 0 R"], ids=["action", "form"])
def test_an_object_that_pypdf_had_no_memory_to_look_up_is_not_taken_for_damage(entry, error, monkeypatch):
    data = with_entry(entry)  # it has no object 9, and so no action and no form
    real = pypdf.PdfReader.get_object

    def look_up(reader, reference):
        if getattr(reference, "idnum", reference) == 9:
            raise error
        return real(reader, reference)

    with monkeypatch.context() as patched:
        patched.setattr(pypdf.PdfReader, "get_object", look_up)
        with pytest.raises(MemoryError):
            convert(data, engines=[])
    assert convert(data, engines=[]).flags == []


IN_THIS_PROCESS = replace(ONE, isolate_pages=False)
# What pdfplumber raises itself comes out as it is, and what pdfminer raises in an error of pdfplumber's.
OPENING = {"pdfplumber": "pdfplumber.open", "pdfminer": "pdfminer.pdfdocument.PDFDocument.get_page_labels"}


def short_of_room(patched, function: str, error: Exception) -> None:
    """Let a function that opens PDFs find no room, in this process and in the worker."""

    def short(*args, **named):
        raise error

    patched.setattr(function, short)
    raises = f"pickle.loads({pickle.dumps(error)!r})"
    modules = "pickle, pdfplumber, pdfminer, ragnaroq"
    there = f"import {modules}; {function} = lambda *a: (_ for _ in ()).throw({raises}); "
    patched.setattr(isolation, "_BOOTSTRAP", SERVE + there + "i._serve()")


@pytest.mark.parametrize("function", OPENING.values(), ids=OPENING)
@pytest.mark.parametrize("error", [*NO_ROOM.values(), *IN_LIBRARIES.values()], ids=[*NO_ROOM, *IN_LIBRARIES])
def test_a_pdf_for_which_pdfplumber_found_no_room_is_not_called_damaged(error, function, monkeypatch):
    short_of_room(monkeypatch, function, error)
    with pytest.raises(type(error)) as caught:
        convert(bars(1), engines=[], config=IN_THIS_PROCESS)
    assert caught.value is error
    with pytest.raises(ConversionError) as raised:
        convert(bars(1), engines=[], config=ONE)
    memory = isinstance(error, MemoryError)
    assert raised.value.rule == ("budget.open-memory" if memory else "reader.not-started")
    limit = f"a limit on processes, open files or memory was reached ({isolation.say(error)})"
    assert memory or str(raised.value) == f"The PDF could not be opened: {limit}."


@pytest.mark.parametrize(
    "config, failure",
    [
        (ONE, ("budget.open-memory", "Opening the PDF needed more than 2,048 MB; it was stopped.")),
        (IN_THIS_PROCESS, ("reader.killed", "Reading the file ran out of memory.")),
    ],
    ids=["isolated", "in this process"],
)
def test_a_pdf_for_which_pdfplumber_had_no_memory_is_read_by_the_next_run(
    config, failure, tmp_path, monkeypatch
):
    root = a_note_and_a_scan(tmp_path / "root")
    with monkeypatch.context() as patched:
        short_of_room(patched, OPENING["pdfminer"], MemoryError())
        entry = index(root, config).manifest.files[1]
    assert (entry.status, entry.rule, entry.error) == ("failed", *failure)
    assert index(root, config).failed == 0


def test_a_pdf_too_heavy_for_its_reader_takes_no_jobs_from_the_others(tmp_path, monkeypatch):
    """It reached the memory that a reader may take. It would do so with nothing beside it too."""
    root, opened, real = a_note_and_a_scan(tmp_path / "root"), [], PageReader._start
    monkeypatch.setattr(PageReader, "_start", lambda reader: (opened.append(1), real(reader)))
    short_of_room(monkeypatch, OPENING["pdfminer"], MemoryError())
    report = index(root, FOUR)
    assert (report.failed, report.notes, len(opened)) == (1, [], 1)


FILLS_ITS_MEMORY = """
import pdfplumber

def fills(*args):
    held = [None, None]
    held[0] = held  # it holds itself, as a PDF and its pages hold each other
    for size in (10**6, 10**4, *range(512, 0, -16)):  # to the last gap
        try:
            while True:
                held[1] = held[1], bytes(size)
        except MemoryError:
            pass
    raise MemoryError

"""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
def test_a_reader_that_filled_all_its_memory_with_a_pdf_can_still_say_so(monkeypatch, capsys):
    monkeypatch.setattr(
        isolation, "_BOOTSTRAP", SERVE + FILLS_ITS_MEMORY + "pdfplumber.open = fills; i._serve()"
    )
    with pytest.raises(ConversionError) as raised:
        convert(bars(1), engines=[], config=replace(ONE, page_memory_mb=256))
    rule = raised.value.rule
    assert rule == "budget.open-memory" or ended_by_macos(rule, str(raised.value))
    assert "Traceback" not in capsys.readouterr().err


# ---- a page for which no room is left while it is read

READING = "pdfminer.pdfinterp.PDFPageInterpreter.process_page"  # pdfplumber wraps what it raises
DRAWING = "ragnaroq.native.render"  # it loads PDFium, for the first page that is drawn
IN_BOTH_MODES = pytest.mark.parametrize(
    "config, short",
    [
        (ONE, ("budget.page-memory", "Reading the page needed more than 2,048 MB; it was stopped.")),
        (IN_THIS_PROCESS, ("reader.killed", "No memory was left to read this page.")),
    ],
    ids=["isolated", "in this process"],
)


def failures(document) -> list[tuple[int, str, str]]:
    """The pages that could not be read, with the reasons."""
    failed = [page for page in document.pages if page.kind == "failed"]
    return [(page.number, flag.rule, flag.message) for page in failed for flag in page.flags]


@IN_BOTH_MODES
@pytest.mark.parametrize("error", [*NO_ROOM.values(), *IN_LIBRARIES.values()], ids=[*NO_ROOM, *IN_LIBRARIES])
def test_a_page_for_which_pdfminer_found_no_room_is_no_broken_page(error, config, short, monkeypatch):
    short_of_room(monkeypatch, READING, error)
    if not isinstance(error, MemoryError):
        limit = f"a limit on processes, open files or memory was reached ({isolation.say(error)})"
        short = ("reader.not-started", f"The page could not be read: {limit}.")
    assert failures(convert(bars(1), engines=[], config=config)) == [(1, *short)]


@IN_BOTH_MODES
@pytest.mark.parametrize("error", IN_OTHER_WORDS.values(), ids=IN_OTHER_WORDS)
def test_a_page_for_which_no_memory_was_left_is_no_broken_page_in_other_words(
    error, config, short, monkeypatch
):
    for function in (READING, DRAWING):
        with monkeypatch.context() as patched:
            short_of_room(patched, function, error)
            assert failures(convert(bars(1), engines=[], config=config)) == [(1, *short)]
    with monkeypatch.context() as patched:
        short_of_room(patched, OPENING["pdfminer"], error)
        with pytest.raises(ConversionError if config.isolate_pages else MemoryError) as raised:
            convert(bars(1), engines=[], config=config)
    assert getattr(raised.value, "rule", "budget.open-memory") == "budget.open-memory"


@pytest.mark.parametrize(
    "error",
    [
        SystemError("unknown opcode"),
        OSError("libpdfium.so: cannot open shared object file: No such file or directory"),
        OSError("libpdfium.so: failed to map segment from shared object: Operation not permitted"),
    ],
    ids=["a defect", "a library that is missing", "a library that is not allowed"],
)
def test_other_errors_of_these_kinds_are_not_taken_for_full_memory(error, monkeypatch):
    short_of_room(monkeypatch, READING, error)
    [(_, rule, message)] = failures(convert(bars(1), engines=[], config=IN_THIS_PROCESS))
    assert rule == "page.failed" and message.endswith(f" while reading: {error}")


@IN_BOTH_MODES
def test_a_page_for_which_pdfminer_had_no_memory_is_read_by_the_next_run(
    config, short, tmp_path, monkeypatch
):
    """0.6.2 took it for a broken page, which stayed unread until the file or a setting changed."""
    root, whole = a_note_and_a_scan(tmp_path / "root"), a_note_and_a_scan(tmp_path / "whole")
    index(whole, config)
    with monkeypatch.context() as patched:
        short_of_room(patched, READING, MemoryError())
        entry = index(root, config).manifest.files[1]
    assert (entry.retry, entry.attempts, entry.counts["pages_failed"]) == ("page", 1, 4)
    entry = index(root, config).manifest.files[1]
    assert (entry.retry, entry.counts["pages_failed"]) == ("", 0)
    document = Path(folder.STATE, "files", entry.file_id, "document.json").as_posix()
    assert state(root)[document] == state(whole)[document]


TWO_PAGES = b"""%%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 /MediaBox [0 0 200 200] >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /Contents 5 0 R >> endobj
4 0 obj << /Type /Page /Parent 2 0 R >> endobj
5 0 obj << /Length %d /Filter /FlateDecode >> stream
%s
endstream endobj
trailer << /Root 1 0 R >>
startxref
0
%%%%EOF
"""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
def test_a_page_that_takes_too_much_memory_is_not_called_broken_and_costs_no_other():
    """The first of two is 300 MB of blanks, which take 1.3 MB of the file."""
    packing = zlib.compressobj(1)
    blanks = b"".join(packing.compress(b" " * 10**6) for _ in range(300)) + packing.flush()
    data = TWO_PAGES % (len(blanks), blanks)
    document = convert(data, engines=[], config=replace(ONE, page_memory_mb=256))
    why = "Reading the page needed more than 256 MB; it was stopped."
    assert failures(document) == [(1, "budget.page-memory", why)]
    assert document.pages[1].kind == "blank"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
def test_a_reader_that_filled_all_its_memory_with_a_page_can_still_say_so(monkeypatch, capsys):
    one = "real = i.read_one; i.read_one = lambda pdf, n, *a: fills() if n == 1 else real(pdf, n, *a); "
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SERVE + FILLS_ITS_MEMORY + one + "i._serve()")
    document = convert(bars(3), engines=[], config=replace(ONE, page_memory_mb=256))
    why = "Reading the page needed more than 256 MB; it was stopped."
    [(page, rule, said)] = failures(document)
    assert page == 1 and ((rule, said) == ("budget.page-memory", why) or ended_by_macos(rule, said))
    assert "Traceback" not in capsys.readouterr().err


DEEP_WHEN_FULL = """
deep = ()
for _ in range(30_000):
    deep = (deep,)

def goes_deep():
    try:
        fills()
    except MemoryError:
        hash(deep)  # takes a few MB of the stack, and no other memory
        raise

def goes_deep_and_lets_go(*args, **named):
    try:
        goes_deep()
    except MemoryError:
        pass
    i.gc.collect()  # not before the error is gone, which holds what filled the memory
    raise MemoryError

"""


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no limit of memory")
def test_a_reader_with_no_memory_left_can_still_use_its_stack(monkeypatch, capsys):
    """Linux counts the stack in the limit and lets it grow as it is used. Where it cannot, the system ends the
    process, with no error that could be caught. Python 3.14 goes deep to free what is nested."""
    one = "real = i.read_one; i.read_one = lambda pdf, n, *a: goes_deep() if n == 1 else real(pdf, n, *a); "
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SERVE + FILLS_ITS_MEMORY + DEEP_WHEN_FULL + one + "i._serve()")
    document = convert(bars(3), engines=[], config=replace(ONE, page_memory_mb=256))
    why = "Reading the page needed more than 256 MB; it was stopped."
    [(page, rule, said)] = failures(document)
    assert page == 1 and ((rule, said) == ("budget.page-memory", why) or ended_by_macos(rule, said))
    # and so can the one that reads the other files
    file = "from ragnaroq import readers; readers.read_bytes = goes_deep_and_lets_go; "
    code = SERVE + FILLS_ITS_MEMORY + DEEP_WHEN_FULL + file + "i._serve(i._answer_files)"
    monkeypatch.setattr(isolation, "_FILES_BOOTSTRAP", code)
    with isolation.FileReader(replace(ONE, page_memory_mb=256)) as reader:
        with pytest.raises(isolation.BudgetExceeded) as raised:
            reader.read(b"# Order", "order.md")
    assert raised.value.rule == "file.memory" or ended_by_macos(raised.value.rule, raised.value.message)
    assert "Traceback" not in capsys.readouterr().err


NO_ROOM_FOR_THE_ANSWER = """
real, i.pickle.dumps = i.pickle.dumps, lambda message, **named: answers(message, **named)

def answers(message, **named):
    if message[0] == "ok" and message[1].page.number == 2:
        raise MemoryError
    return real(message, **named)

i._serve()
"""


def test_a_page_whose_answer_finds_no_memory_is_not_called_a_crash(monkeypatch, capsys):
    """It holds the page drawn for OCR, which is written out in full before it is sent."""
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SERVE + NO_ROOM_FOR_THE_ANSWER)
    document = convert(bars(3), engines=[Bars(parallel=True)], config=ONE)
    why = "Reading the page needed more than 2,048 MB; it was stopped."
    assert failures(document) == [(2, "budget.page-memory", why)]
    assert "Traceback" not in capsys.readouterr().err


STAYS_FULL = """
real, full = i.read_one, []

def read_one(pdf, number, *others):
    if number == 2:
        full.append(number)
    if full:
        raise MemoryError
    return real(pdf, number, *others)

i.read_one = read_one
i._serve()
"""


def test_a_page_that_filled_its_reader_leaves_a_new_one_to_the_pages_after_it(monkeypatch):
    """Python need not give back what it was given. The next page failed then as well, whatever was in it."""
    monkeypatch.setattr(isolation, "_BOOTSTRAP", SERVE + STAYS_FULL)
    document = convert(bars(4), engines=[Bars(parallel=True)], config=ONE)
    assert [(number, rule) for number, rule, _ in failures(document)] == [(2, "budget.page-memory")]
    assert texts(document) == [*expected(4)[:1], *expected(4)[2:]]


@pytest.mark.parametrize("crop", [None, (20, 20, 580, 820)], ids=["whole", "cropped"])
def test_a_page_is_let_go_once_it_is_read(crop):
    """pdfplumber keeps all it found on a page until the PDF is closed, some 10 MB for a page full of text. The first
    pages of a long PDF filled the memory of its reader, and all pages after them were lost."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(595, 842))
    for number in range(6):
        for line in range(50):
            page.drawString(
                40, 790 - 15 * line, f"{number}.{line} " + "The harbour is open to all ships. " * 3
            )
        if crop:
            page.setCropBox(crop)
        page.showPage()
    page.save()
    pdf, count = isolation._open(out.getvalue())
    with pdf:
        tracemalloc.start()
        try:
            isolation.read_one(pdf, 1, Config(), False)
            _, one = tracemalloc.get_traced_memory()
            for number in range(2, count + 1):
                isolation.read_one(pdf, number, Config(), False)
            gc.collect()
            held, _ = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    assert held < one  # after all of them it holds less than a single one takes


@pytest.mark.parametrize(
    "form, step",  # a PNG is kept as it is, and a BMP is converted
    [("png", "__init__"), ("png", "load"), ("bmp", "__init__"), ("bmp", "seek"), ("bmp", "load")],
)
def test_an_image_for_which_memory_ran_out_beside_others_is_read_alone(form, step, tmp_path, monkeypatch):
    """The threads that read files side by side get no memory for a picture; this thread, which reads a file alone,
    does."""
    whole, root = tmp_path / "whole", tmp_path / "root"
    for one in (whole, root):
        pages_with_images(one, 3)
        for picture in one.glob("*.png"):
            Image.open(picture).save(picture, format=form)  # its name says nothing
    index(whole, ONE)
    real = getattr(ImageFile.ImageFile, step)

    def short(*args, **named):
        if threading.current_thread().name.startswith("ragnaroq-file"):
            raise MemoryError
        return real(*args, **named)

    monkeypatch.setattr(ImageFile.ImageFile, step, short)
    report = index(root, FOUR)
    assert state(root) == state(whole)
    assert "The system had no room for 4 jobs at once" in report.notes[-1]


@pytest.mark.parametrize("engines", [[], [Bars()]], ids=["no engine", "an engine"])
@pytest.mark.parametrize("form", ["png", "bmp"])
def test_an_image_for_which_there_is_no_memory_is_not_called_broken(form, engines, tmp_path, monkeypatch):
    root = tmp_path / "root"
    pages_with_images(root, 1)
    Image.open(root / "picture-1.png").save(root / "picture-1.png", format=form)

    def short(image):
        raise MemoryError

    with monkeypatch.context() as patched:
        patched.setattr(ImageFile.ImageFile, "load", short)
        report = index(root, ONE, engines)
    [entry] = [entry for entry in report.manifest.files if entry.path == "with-1.html"]
    folder_of = root / folder.STATE / "files" / entry.file_id
    [figure] = json.loads((folder_of / "document.json").read_text())["pages"][0]["figures"]
    assert [flag["rule"] for flag in figure["flags"]] == ["ocr.no-room", "image.no-description"]
    assert (figure["width"], figure["height"], entry.status, entry.retry) == (300, 61, "review", "ocr")
    assert (folder_of / figure["path"]).read_bytes() == (root / "picture-1.png").read_bytes()
    index(root, ONE, engines)  # there is memory again
    after = state(root)
    index(root, ONE, engines, fresh=True)
    assert {name for name, data in state(root).items() if after.get(name) != data} <= {
        ".ragnaroq/manifest.json",  # the times that each file was tried
        ".ragnaroq/changes.json",
        f".ragnaroq/files/{entry.file_id}/entry.json",
    }


def test_a_file_that_cannot_be_opened_for_want_of_descriptors_is_not_left_out(tmp_path, monkeypatch):
    """The main thread opens it, while the jobs hold the pipes of their processes."""
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    index(whole, ONE)
    real, full = os.open, {"3.md": 1, "4.pdf": 1}

    def open_(name, *args, **named):
        if full.get(name):
            full[name] -= 1
            raise OSError(errno.EMFILE, "Too many open files")
        return real(name, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    report = index(root, FOUR)
    assert not any(full.values())
    assert [step.action for step in report.steps if step.path in ("3.md", "4.pdf")] == ["read", "read"]
    assert state(root) == state(whole)


STORED = [
    "manifest.json",
    "",
    "entry.json",
    "document.json",
    "chunks.jsonl",
    "metadata.json",
    "mentions.json",
]


@pytest.mark.parametrize("name", STORED, ids=lambda name: name or "the folder of a file")
def test_what_is_stored_is_not_lost_for_want_of_descriptors(name, tmp_path, monkeypatch):
    """Taken for damaged, its file would be read again. Where there is no room for a reader either, that fails,
    and its chunks leave the index."""
    root, full = a_mixed_folder(tmp_path / "root"), []
    index(root, ONE)
    index(root, ONE)
    before, name, real = state(root), name or folder.file_id("3.md"), os.open

    def open_(path, *args, **named):
        if path == name and full:
            full.pop()
            raise OSError(errno.EMFILE, "Too many open files")
        return real(path, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    full[:] = [1]
    with pytest.raises(OSError, match="Too many open files"):
        index(root, ONE)
    assert state(root) == before
    full[:] = [] if name == "manifest.json" else [1]  # it is read before there are jobs
    report = index(root, FOUR)
    assert not full and {step.action for step in report.steps} == {"reused", "skipped"}
    after, path = state(root), f"{folder.STATE}/changes.json"
    first, second = json.loads(before.pop(path)), json.loads(after.pop(path))
    assert after == before and second == {**first, "run": first["run"] + 1}


@pytest.mark.timing
@pytest.mark.parametrize("threads, programs", [(8, 99), (99, 3), (99, 6)])
def test_files_that_moved_and_copies_where_there_is_little_room(threads, programs, tmp_path, monkeypatch):
    whole, root = (with_moves(tmp_path / name, a_program_engine()) for name in ("whole", "root"))
    wanted = [(step.path, step.action, step.source) for step in index(whole, ONE, [a_program_engine()]).steps]
    assert Counter(action for _, action, _ in wanted)["moved"] == 3
    with monkeypatch.context() as patched:
        allow(patched, threads)
        allow_programs(patched, programs)
        report = index(root, FOUR, [a_program_engine()])
    assert [(step.path, step.action, step.source) for step in report.steps] == wanted
    assert state(root) == state(whole)


@pytest.mark.parametrize("time", [1, 2], ids=["in the walk", "when their turn comes"])
def test_the_folder_of_files_that_moved_is_not_taken_for_gone_for_want_of_descriptors(
    time, tmp_path, monkeypatch
):
    """The folder is opened once more for a file that waited until the walk was over, beside the other jobs."""
    whole, root = with_moves(tmp_path / "whole"), with_moves(tmp_path / "root")
    wanted = [(step.path, step.action, step.source) for step in index(whole, ONE).steps]
    real, opened = os.open, []

    def open_(name, *args, **named):
        if name == "sub":
            opened.append(name)
            if len(opened) == time:
                raise OSError(errno.EMFILE, "Too many open files")
        return real(name, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    report = index(root, FOUR)
    assert "The system had no room for 4 jobs" in report.notes[0]
    assert [(step.path, step.action, step.source) for step in report.steps] == wanted
    assert state(root) == state(whole)


def short_of(patched, name: str, error: Exception) -> list:
    """Have the function `name` of the folder package find no room when it is called next. What it returns is then empty."""
    real, left = getattr(inside, name), [error]

    def call(*args, **named):
        if left:
            raise left.pop()
        return real(*args, **named)

    patch_inside(patched, name, call)
    return left


NO_FILES, NO_DISK = (
    OSError(errno.EMFILE, "Too many open files"),
    OSError(errno.ENOSPC, "No space left on device"),
)


@pytest.mark.parametrize("error", [NO_FILES, MemoryError("full")], ids=["files", "memory"])
@pytest.mark.parametrize("name", ["_copy_stored", "_from_stored", "_install", "_load_outputs"])
def test_what_is_only_cut_again_is_not_read_for_want_of_room(name, error, tmp_path, monkeypatch):
    """Its stored output was taken for damaged, and OCR did its work again."""
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    for one, config in ((whole, ONE), (whole, replace(ONE, chunk_chars=500)), (root, ONE)):
        index(one, config)
    with monkeypatch.context() as patched:
        left = short_of(patched, name, error)
        report = index(root, replace(FOUR, chunk_chars=500))
    assert not left and {step.action for step in report.steps} == {"cut", "skipped"}
    assert state(root) == state(whole)


@pytest.mark.parametrize("error", [NO_FILES, MemoryError("full")], ids=["files", "memory"])
@pytest.mark.parametrize("name", ["_copy_stored", "_from_stored"])
def test_a_run_with_no_room_to_cut_a_file_loses_nothing(name, error, tmp_path, monkeypatch):
    """Read again instead, the file would find no room either, and its chunks would leave the index."""
    root = a_note_and_a_scan(tmp_path / "root")
    index(root, ONE)
    before = state(root)
    with monkeypatch.context() as patched:
        short_of(patched, name, error)
        with pytest.raises(type(error)):
            index(root, replace(ONE, chunk_chars=500))
    assert state(root) == before


def test_a_file_that_is_read_for_what_was_just_cut_may_find_no_room(tmp_path, monkeypatch):
    """Two things go wrong with it, one after the other: what was cut cannot be read back, and no memory is left
    to read the file instead."""
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    again = replace(FOUR, chunk_chars=500)
    for one, config in ((whole, ONE), (whole, replace(ONE, chunk_chars=500)), (root, ONE)):
        index(one, config)
    load, cut, lost = inside._load_outputs, inside._make_again, []

    def cut_one(*args):
        lost.append(1)
        return cut(*args)

    def load_outputs(*args):
        return None if lost and lost.pop() and not short else load(*args)

    patch_inside(monkeypatch, "_make_again", cut_one)
    patch_inside(monkeypatch, "_load_outputs", load_outputs)
    short = []
    real = inside._make

    def make(*args, **named):
        if not short:
            short.append(1)
            raise MemoryError
        return real(*args, **named)

    patch_inside(monkeypatch, "_make", make)
    report = index(root, again)
    assert short and report.failed == 0 and "The system had no room for 4 jobs" in report.notes[0]
    assert state(root) == state(whole)


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four"])
@pytest.mark.parametrize("error", [NO_FILES, MemoryError("full"), NO_DISK], ids=["files", "memory", "disk"])
@pytest.mark.parametrize("name", ["_copy_stored", "_from_stored"])
def test_a_second_try_takes_nothing_away_for_want_of_room(name, error, config, tmp_path, monkeypatch):
    """It reads less than the first, whose reading cannot be taken back at that moment."""
    root, late = a_note_and_a_scan(tmp_path / "root"), {2}

    def before(number):
        if number in late:
            raise EngineTimeout("it took longer than 120 seconds")

    def read():
        document = json.loads((root / f".ragnaroq/files/{scan}/document.json").read_bytes())
        return [page["number"] for page in document["pages"] if page["kind"] != "failed"]

    engine = Bars(before, parallel=True)
    scan = index(root, ONE, [engine]).manifest.files[1].file_id
    assert read() == [1, 3, 4]
    late.update({1, 3, 4})
    with monkeypatch.context() as patched:
        left = short_of(patched, name, error)
        if config is FOUR and error is not NO_DISK:  # done once more, by itself
            assert index(root, config, [engine]).manifest.files[1].attempts == 2
        else:
            with pytest.raises(type(error)):
                index(root, config, [engine])
    assert not left and read() == [1, 3, 4]
    assert index(root, config, [engine]).manifest.files[1].attempts == 2 and read() == [1, 3, 4]


class no_more_files:
    """Within it this process can open no file, unless it closes one first."""

    def __enter__(self):
        self.limits = resource.getrlimit(resource.RLIMIT_NOFILE)
        lowest = os.dup(0)
        os.close(lowest)
        resource.setrlimit(resource.RLIMIT_NOFILE, (lowest, self.limits[1]))

    def __exit__(self, *_):
        resource.setrlimit(resource.RLIMIT_NOFILE, self.limits)


def test_a_private_folder_that_cannot_be_removed_at_once_is_removed_at_the_end():
    """To remove it takes an open file. It holds what a document says."""
    with inside._Private() as private:
        out = private.new()
        out.mkdir()
        (out / "document.md").write_text("The harbour.")
        with no_more_files():
            private.drop(out)
        assert out.parent.exists()
    assert not out.parent.exists()


def test_private_folders_are_removed_when_the_rest_of_the_program_lets_go_of_a_file():
    limit = no_more_files()
    with inside._Private() as private:
        out = private.new()
        out.mkdir()
        limit.__enter__()
        soon = threading.Timer(0.3, limit.__exit__)
        soon.start()
    soon.join()
    assert not out.parent.exists()


def test_a_folder_that_cannot_be_listed_beside_the_other_jobs_is_listed_when_they_are_done(
    tmp_path, monkeypatch
):
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    for one in (whole, root):
        for name in ("a", "b", "b/c"):
            (one / name).mkdir()
            (one / name / "note.md").write_text(f"# Below {name}", encoding="utf8")
        for name in (b"twin\xff\xfe.md", b"twin\\xff\xfe.md"):  # both are skipped, and shown as one path
            with contextlib.suppress(OSError):  # where the system takes no such name
                (one / os.fsdecode(name)).write_bytes(b"# A twin")
    wanted = [(step.path, step.action, step.why) for step in index(whole, ONE).steps]
    real, full = os.open, ["b"]

    def open_(name, *args, **named):
        if full and name == full[0]:
            full.pop()
            raise OSError(errno.EMFILE, "Too many open files")
        return real(name, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    report = index(root, FOUR)
    assert not full and "The system had no room for 4 jobs" in report.notes[0]
    assert state(root) == state(whole)
    assert [(step.path, step.action, step.why) for step in report.steps] == wanted


def test_a_folder_that_cannot_be_listed_for_want_of_descriptors_stops_the_run(tmp_path, monkeypatch):
    """Left out, all its chunks would leave the index."""
    root = a_mixed_folder(tmp_path / "root")
    (root / "sub").mkdir()
    (root / "sub" / "note.md").write_text("# Below", encoding="utf8")
    index(root, FOUR)
    before, real = state(root), os.open

    def open_(name, *args, **named):
        if name == "sub":
            raise OSError(errno.EMFILE, "Too many open files")
        return real(name, *args, **named)

    with monkeypatch.context() as patched:
        patched.setattr(os, "open", open_)
        with pytest.raises(OSError, match="Too many open files"):
            index(root, FOUR)
    assert state(root) == before


@pytest.mark.parametrize(
    "limit, used, asked, given",
    [
        (1024, 10, 0, 4),
        (1024, 10, 40, 40),
        (256, 10, 40, 11),
        (70, 5, 8, 2),
        (40, 5, 4, 1),
        (20, 19, 4, 1),
        (None, 10, 40, 40),
    ],
)
def test_there_are_no_more_jobs_than_the_open_files_allow(limit, used, asked, given, monkeypatch):
    limits_of_the_shell(monkeypatch, RLIMIT_NOFILE=limit)
    monkeypatch.setattr(jobs, "_open_now", lambda: used)
    assert jobs.count(replace(Config(), jobs=asked)) == given


def limits_of_the_shell(monkeypatch, **limits):
    """The limits of this process, by their names in `resource`: these, and no other. None is no limit, for which
    each version of Python has a number of its own."""
    resource = pytest.importorskip("resource")
    given = {getattr(resource, name): limit for name, limit in limits.items() if limit is not None}
    monkeypatch.setattr(resource, "getrlimit", lambda what: (given.get(what, resource.RLIM_INFINITY),) * 2)
    monkeypatch.setattr(jobs, "processors", lambda: 8)
    monkeypatch.setattr(jobs, "_memory", lambda: None)


@pytest.mark.parametrize("name", ["RLIMIT_AS", "RLIMIT_DATA"])
@pytest.mark.parametrize(
    "megabytes, asked, given", [(4096, 0, 4), (4096, 8, 8), (1024, 0, 2), (1024, 8, 2), (300, 4, 1)]
)
def test_there_are_no_more_jobs_than_the_memory_of_a_process_allows(
    name, megabytes, asked, given, monkeypatch
):
    """Above such a limit (`ulimit -v`, `ulimit -d`) this process gets no memory, whatever the machine has."""
    limits_of_the_shell(monkeypatch, **{name: megabytes * 1024**2})
    assert jobs.count(replace(Config(), jobs=asked)) == given


FIRST_TO_GO = Path("/proc/self/oom_score_adj")
LISTENS = """
import sys, time
from pathlib import Path

sys.stdin.buffer.read()
until = time.monotonic() + 10
while Path("/proc/self/oom_score_adj").read_text().strip() != "1000":
    if time.monotonic() > until:
        sys.exit("The run would be ended before me.")
    time.sleep(0.01)
"""


@pytest.mark.skipif(not FIRST_TO_GO.exists(), reason="Linux only")
def test_the_system_ends_a_program_of_the_run_before_the_run(tmp_path):
    """When memory runs out, Linux ends the process that has most of it, and this file adds to what it has. A
    program that is ended costs a page or a file, which the run reads again. The run itself would be lost."""
    before, config = FIRST_TO_GO.read_text(), Config()
    with PageReader(bars(1), config) as pages, FileReader(config) as files, closing(Writer()) as writer:
        pages.read(1, False)
        files.read(b"# A\n", "a.md")
        writer.call(len, "ab")
        for worker in (pages, files, writer):
            assert Path(f"/proc/{worker._process.pid}/oom_score_adj").read_text() == "1000\n"
    engine = TesseractCli(a_program(tmp_path, "tesseract", LISTENS))
    assert engine.read(Image.new("L", (20, 20)), ("eng",)) == []
    assert FIRST_TO_GO.read_text() == before


FEW_FILES = """
import resource, sys
from pathlib import Path

sys.path.insert(0, sys.argv[3])
from test_jobs import index
from test_shortage import a_program_engine
from ragnaroq import Config

resource.setrlimit(resource.RLIMIT_NOFILE, (int(sys.argv[2]), int(sys.argv[2])))
index(Path(sys.argv[1]), Config(jobs=8), [a_program_engine()])
"""


@pytest.mark.parametrize("limit", [40, 70, 110])
def test_a_low_limit_on_open_files_changes_nothing(limit, tmp_path):
    whole, root = a_mixed_folder(tmp_path / "whole"), a_mixed_folder(tmp_path / "root")
    index(whole, ONE, [a_program_engine()])
    command = [sys.executable, "-c", FEW_FILES, root, str(limit), Path(__file__).parent]
    ran = subprocess.run(command, capture_output=True, timeout=100)
    assert ran.returncode == 0, ran.stderr.decode()
    assert state(root) == state(whole)


HARDLY_ANY = """
import os, resource, sys
from pathlib import Path
from ragnaroq import Config, folder

def everything():
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

root, config = Path(sys.argv[1]), Config(jobs=1)
folder.index(root, config, engines=[])
before = everything()
limit = len(os.listdir("/dev/fd")) + 12
resource.setrlimit(resource.RLIMIT_NOFILE, (limit, limit))
for run in (folder.index, folder.plan):
    try:
        print(run(root, config, engines=[]).steps)
    except folder.FolderError as error:
        print(error)
print(everything() == before)
"""


def test_a_run_that_can_open_hardly_any_files_judges_none(tmp_path):
    """Its reader libraries would seem to be missing, so it would read every file again, and fail on each for want
    of a pipe to its reader: the index would be empty."""
    (tmp_path / "a.md").write_text("# A\n\nThe harbour was closed.\n")
    ran = subprocess.run([sys.executable, "-c", HARDLY_ANY, tmp_path], capture_output=True, timeout=60)
    first, second, unchanged = ran.stdout.decode().splitlines()
    assert first == second and "(ulimit -n)" in first, ran.stderr.decode()
    assert unchanged == "True"


def test_a_file_takes_the_memory_of_its_size_and_not_of_the_largest_that_is_read(tmp_path):
    (tmp_path / "a.md").write_text("# A\n\nThe harbour was closed.\n")
    root = os.open(tmp_path, os.O_RDONLY)
    tracemalloc.start()
    try:
        [read] = [inside._read_file(found, root, str(tmp_path), Config()) for found in inside.walk(root)]
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        os.close(root)
    assert read.data == (tmp_path / "a.md").read_bytes() and most < 1_000_000


SECOND_RUN = """
import resource, sys
from pathlib import Path
from ragnaroq import Config, folder

root, config = Path(sys.argv[1]), Config(jobs=1)
folder.index(root, config, engines=[])
used = int(Path("/proc/self/statm").read_text().split()[0]) * resource.getpagesize()
resource.setrlimit(resource.RLIMIT_AS, (used + 300_000_000, used + 300_000_000))
(root / "b.md").write_text("# B\\n\\nThe harbour was open again.\\n")
print(len(folder.index(root, config, engines=[]).manifest.files))
"""


@pytest.mark.skipif(not Path("/proc/self/statm").exists(), reason="another system")
def test_a_stored_file_takes_the_memory_of_its_size_and_not_of_its_limit(tmp_path):
    (tmp_path / "a.md").write_text("# A\n\nThe harbour was closed.\n")
    ran = subprocess.run([sys.executable, "-c", SECOND_RUN, tmp_path], capture_output=True, timeout=60)
    assert ran.stdout.split() == [b"2"], ran.stderr.decode()
