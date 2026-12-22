"""A system that gives no more threads or processes, as under `ulimit -u` or the limit of a container: the work
goes on with those there are, and nothing waits for what never comes."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_jobs import FOUR, ONE, SERVE, Bars, bars, children, index, ours, state, texts

from ragnaroq import Config, convert, folder, isolation, jobs, pipeline
from ragnaroq.jobs import Slots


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
    assert all("could not be started (can't start new thread)" in entry.error for entry in entries)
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
