"""A system that gives no more threads or processes, as under `ulimit -u` or the limit of a container: the work
goes on with those there are, and nothing waits for what never comes."""

import errno
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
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

from ragnaroq import Config, convert, folder, isolation, jobs, pipeline
from ragnaroq.jobs import Slots
from ragnaroq.ocr.tesseract import TesseractCli


def allow(patched, threads: int) -> None:
    """Let the system run only this many more threads at once."""
    real, before = threading.Thread.start, threading.active_count()

    def start(thread):
        if threading.active_count() - before >= threads:
            raise RuntimeError("can't start new thread")
        real(thread)

    patched.setattr(threading.Thread, "start", start)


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


def test_a_page_that_cannot_be_handed_on_gives_its_place_back(monkeypatch):
    slots = Slots(4)

    def submit(*_):
        raise MemoryError

    monkeypatch.setattr(jobs.Pool, "submit", submit)
    with pytest.raises(MemoryError):
        convert(bars(2), config=FOUR, engines=[Bars()], slots=slots)
    assert free_places(slots) == 5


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
        (root / f"{number}.pdf").write_bytes(bars(3))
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


@pytest.mark.parametrize("rule", ["budget.open-time", "reader.killed"])
def test_a_pdf_that_could_not_be_opened_in_time_is_tried_once_more(rule, tmp_path, monkeypatch):
    """As any other file that ran out of time is; so is one whose reader the system killed."""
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
        (root / f"{number}.pdf").write_bytes(bars(3))
        (root / f"{number}.md").write_text(f"# Note {number}\n\nThe harbour.\n", encoding="utf8")
    pages_with_images(root, 2)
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


@pytest.mark.parametrize("error", NO_ROOM.values(), ids=NO_ROOM)
def test_pages_that_found_no_room_are_read_again_one_by_one(error):
    document = convert(bars(6), config=FOUR, engines=[Crowded(error)])
    assert texts(document) == expected(6)
    assert not [flag for page in document.pages for flag in page.flags]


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
            "memory was reached (BlockingIOError: [Errno 11] Resource temporarily unavailable)."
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
    assert state(root) == before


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
        (-1, 10, 40, 40),
    ],
)
def test_there_are_no_more_jobs_than_the_open_files_allow(limit, used, asked, given, monkeypatch):
    resource = pytest.importorskip("resource")
    monkeypatch.setattr(resource, "getrlimit", lambda what: (limit, limit))
    monkeypatch.setattr(jobs, "processors", lambda: 8)
    monkeypatch.setattr(jobs, "_open_now", lambda: used)
    assert jobs.count(replace(Config(), jobs=asked)) == given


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
