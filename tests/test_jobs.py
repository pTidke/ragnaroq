"""Doing several things at once: Tesseract's threads, the pages of a PDF and the files of a folder."""

import io
import json
import os
import signal
import subprocess
import sys
import threading
import time
import weakref
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ragnaroq import Config, convert, folder, isolation, jobs
from ragnaroq.cli import main
from ragnaroq.jobs import Slots, Stopped
from ragnaroq.ocr import OcrLine
from ragnaroq.ocr.tesseract import TesseractCli

FOUR, ONE = replace(Config(), jobs=4), replace(Config(), jobs=1)


def a_program(folder, name: str, code: str) -> str:
    """An executable that runs `code` with this Python."""
    path = folder / name
    path.write_text(f"#!{sys.executable}\n{code}\n", encoding="utf8")
    path.chmod(0o755)
    return str(path)


def bars(pages: int) -> bytes:
    """A scan whose page n shows n black bars and nothing else, for `Bars` to count."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(300, 400), invariant=1)
    for number in range(1, pages + 1):
        image = Image.new("L", (300, 400), "white")
        for bar in range(number):
            ImageDraw.Draw(image).rectangle((20, 10 + 12 * bar, 280, 15 + 12 * bar), fill="black")
        page.drawImage(ImageReader(image), 0, 0, 300, 400)
        page.showPage()
    page.save()
    return out.getvalue()


class Bars:
    """An engine that reads page n of `bars` as "Page n of the register." `before` runs first, with n."""

    name = "bars"

    def __init__(self, before=lambda number: None, parallel: bool | None = None):
        self.before, self.inside, self.most, self.calls = before, 0, 0, 0
        self._lock = threading.Lock()
        if parallel is not None:
            self.parallel = parallel

    def version(self) -> str:
        return "1"

    def read(self, image, languages):
        with self._lock:
            self.inside, self.calls = self.inside + 1, self.calls + 1
            self.most = max(self.most, self.inside)
        try:
            grey = image.convert("L")
            column = [grey.getpixel((grey.width // 2, y)) < 128 for y in range(grey.height)]
            number = sum(now and not before for before, now in zip([False, *column], column, strict=False))
            self.before(number)
            return [OcrLine(f"Page {number} of the register.", (10, 10, grey.width - 10, 40), 90.0)]
        finally:
            with self._lock:
                self.inside -= 1


def texts(document) -> list[str]:
    return [line.text for page in document.pages for line in page.lines]


def expected(pages: int) -> list[str]:
    return [f"Page {number} of the register." for number in range(1, pages + 1)]


def ours() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name.startswith("ragnaroq")]


def children() -> list[str]:
    """The processes this one started that still run."""
    found = subprocess.run(["ps", "-o", "stat=,args=", "--ppid", str(os.getpid())], capture_output=True)
    lines = found.stdout.decode().splitlines()
    return [line for line in lines if "ragnaroq" in line and not line.startswith("Z")]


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


# ---- how many


def test_jobs_changes_neither_hash():
    for other in (ONE, FOUR):
        assert other.sha256() == Config().sha256()
        assert other.reading_sha256() == Config().reading_sha256()
        assert other.folder_reading_sha256() == Config().folder_reading_sha256()
        assert folder._settings(other, [], None) == folder._settings(Config(), [], None)


@pytest.mark.parametrize(
    "usable, quota, given, jobs_used",
    [
        (16, "max 100000", 0, 4),
        (3, "max 100000", 0, 3),
        (1, "max 100000", 0, 1),
        (16, "100000 100000", 0, 1),
        (16, "250000 100000", 0, 3),
        (16, "20000 100000", 0, 1),
        (2, "800000 100000", 0, 2),
        (16, None, 0, 4),
        (16, "nonsense", 0, 4),
        (1, "100000 100000", 6, 6),
    ],
)
def test_how_many_jobs_are_used(tmp_path, monkeypatch, usable, quota, given, jobs_used):
    monkeypatch.setattr(jobs, "_CGROUP", tmp_path)
    monkeypatch.setattr(jobs.os, "sched_getaffinity", lambda pid: set(range(usable)), raising=False)
    if quota is not None:
        (tmp_path / "cpu.max").write_text(quota + "\n")
    assert jobs.count(replace(Config(), jobs=given)) == jobs_used


def test_the_older_kind_of_quota_counts_too(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "_CGROUP", tmp_path)
    monkeypatch.setattr(jobs.os, "sched_getaffinity", lambda pid: set(range(16)), raising=False)
    (tmp_path / "cpu").mkdir()
    (tmp_path / "cpu" / "cpu.cfs_period_us").write_text("100000\n")
    for quota, used in (("200000\n", 2), ("-1\n", 4)):
        (tmp_path / "cpu" / "cpu.cfs_quota_us").write_text(quota)
        assert jobs.count(Config()) == used


def test_jobs_must_not_be_negative():
    with pytest.raises(ValueError, match="jobs must be 0 .* or more, not -1"):
        jobs.count(replace(Config(), jobs=-1))


@pytest.mark.parametrize("command", ["convert", "index", "evaluate"])
@pytest.mark.parametrize("value", ["-1", "two", "1.5", "²", ""])
def test_the_command_line_refuses_jobs_that_are_no_number(command, value, tmp_path, capsys):
    out = [] if command == "index" else ["--out", str(tmp_path / "out")]
    with pytest.raises(SystemExit) as stop:
        main([command, str(tmp_path), *out, f"--jobs={value}"])
    assert stop.value.code == 2 and "--jobs: must be a whole number, 0 or more" in capsys.readouterr().err
    assert not (tmp_path / "out").exists() and not (tmp_path / ".ragnaroq").exists()


def test_the_command_line_sets_the_jobs(tmp_path, monkeypatch):
    class Seen(Exception):
        pass

    used = []

    def see(*args, config=None, **others):
        used.append(config if config is not None else args[1])
        raise Seen

    monkeypatch.setattr("ragnaroq.cli.convert", see)
    monkeypatch.setattr(folder, "index", see)
    monkeypatch.setattr("ragnaroq.evaluate.run", see)
    pdf = tmp_path / "bars.pdf"
    pdf.write_bytes(bars(1))
    for given, expected_jobs in (([], 0), (["--jobs", "3"], 3)):
        for command in (
            ["convert", str(pdf), "--out", "o"],
            ["index", str(tmp_path)],
            ["evaluate", ".", "--out", "o"],
        ):
            with pytest.raises(Seen):
                main([*command, *given])
            assert used.pop().jobs == expected_jobs


# ---- turns


def test_a_wait_for_a_turn_ends_when_the_run_stops():
    slots, engine = Slots(2), Bars()
    ended = []

    def wait(take):
        try:
            with take():
                ended.append("got it")
        except Stopped:
            ended.append("stopped")

    with slots.turn(engine):
        waiting = [threading.Thread(target=wait, args=(lambda: slots.turn(engine),)) for _ in range(3)]
        for thread in waiting:
            thread.start()
        time.sleep(0.2)
        assert ended == []
        slots.stop()
        for thread in waiting:
            thread.join(5)
        assert ended == ["stopped"] * 3
    with pytest.raises(Stopped), slots.turn(Bars(parallel=True)):  # nothing new starts, free or not
        pass


def test_a_turn_says_how_long_it_waited():
    slots, engine = Slots(4), Bars()
    taken = threading.Event()

    def hold():
        with slots.turn(engine):
            taken.set()
            time.sleep(0.4)

    thread = threading.Thread(target=hold)
    thread.start()
    taken.wait(5)
    with slots.turn(engine) as waited:
        assert 0.2 < waited < 5
    thread.join()
    with slots.turn(engine) as waited:
        assert waited < 0.2


def test_a_pool_starts_a_thread_only_when_none_is_idle_and_waits_for_all():
    pool, gate = jobs.Pool(3, "ragnaroq-test"), threading.Event()
    for number in range(5):
        assert pool.submit(lambda n: n * 2, number).result(5) == number * 2
        time.sleep(0.02)
    assert len(ours()) == 1
    with pytest.raises(ZeroDivisionError):
        pool.submit(lambda: 1 / 0).result(5)
    held = [pool.submit(gate.wait, 5) for _ in range(6)]
    assert len(ours()) == 3
    threading.Timer(0.2, gate.set).start()
    pool.shutdown(cancel_futures=True)
    assert [one.cancelled() for one in held] == [False] * 3 + [True] * 3
    assert not ours()


def test_a_thread_that_ctrl_c_came_to_while_it_started_is_waited_for(monkeypatch):
    """The first page's thread interrupts the main one, which is still waiting to hear that it has started."""
    pool, ended = jobs.Pool(2, "ragnaroq-test"), []
    real = threading.Thread.start

    def interrupted(thread):
        real(thread)
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(threading.Thread, "start", interrupted)
        with pytest.raises(KeyboardInterrupt):
            pool.submit(lambda: (time.sleep(0.2), ended.append(True)))
    pool.shutdown()
    assert ended == [True]


def test_ctrl_c_while_the_reader_starts_leaves_no_process(monkeypatch):
    def interrupted(worker, *_):
        assert children()
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(isolation.PageReader, "_wait", interrupted)
        with pytest.raises(KeyboardInterrupt):
            convert(bars(1), config=FOUR, engines=[])
    assert not children()


# ---- the pages of a PDF


def test_pages_keep_their_order_with_four_jobs():
    engine = Bars(lambda number: time.sleep(0.5 if number == 1 else 0.01), parallel=True)
    document = convert(bars(9), config=FOUR, engines=[engine])
    assert [page.number for page in document.pages] == list(range(1, 10))
    assert texts(document) == expected(9) and engine.most > 1


def test_the_document_is_the_same_for_one_job_and_four(native_pdf):
    for pdf in (bars(6), native_pdf.read_bytes()):
        both = [convert(pdf, config=c, engines=[Bars(parallel=True), Bars()]) for c in (ONE, FOUR)]
        for document in both:
            document.created_at = ""
        assert both[0].model_dump_json() == both[1].model_dump_json()


def test_a_parallel_engine_is_called_by_as_many_as_there_are_jobs():
    together = threading.Barrier(4)  # nobody passes until four pages are being read at once
    engine = Bars(lambda number: together.wait(20), parallel=True)
    document = convert(bars(8), config=FOUR, engines=[engine])
    assert texts(document) == expected(8) and engine.most == 4


def test_an_engine_that_is_not_parallel_is_never_called_twice_at_once():
    shy, bold = Bars(lambda number: time.sleep(0.03)), Bars(lambda number: time.sleep(0.4), parallel=True)
    document = convert(bars(8), config=FOUR, engines=[bold, shy])
    assert (shy.most, shy.calls) == (1, 8) and bold.most > 1
    assert texts(document) == expected(8) and all(
        [reading.source for reading in line.readings] == ["ocr:bars", "ocr:bars"]
        for page in document.pages
        for line in page.lines
    )


def test_no_more_images_are_held_than_jobs_and_one(monkeypatch):
    alive, most, guard, real = 0, 0, threading.Lock(), isolation.read_one

    def gone():
        nonlocal alive
        with guard:
            alive -= 1

    def counting(*args):
        nonlocal alive, most
        got = real(*args)
        with guard:
            alive += 1
            most = max(most, alive)
        weakref.finalize(got.image, gone)
        return got

    monkeypatch.setattr(isolation, "read_one", counting)
    engine = Bars(lambda number: time.sleep(0.3), parallel=True)  # slower than a page is read
    document = convert(bars(12), config=replace(FOUR, isolate_pages=False), engines=[engine])
    assert texts(document) == expected(12) and 4 <= most <= 5


def test_one_failing_page_does_not_lose_the_others_with_four_jobs():
    def fail(number):
        if number == 3:
            raise RuntimeError("no")

    document = convert(bars(6), config=FOUR, engines=[Bars(fail, parallel=True)])
    assert [page.kind for page in document.pages] == ["scanned"] * 2 + ["failed"] + ["scanned"] * 3
    assert texts(document) == [text for text in expected(6) if "3" not in text]
    (flag,) = document.pages[2].flags
    assert (flag.rule, flag.severity) == ("page.failed", "blocking")


def test_one_job_starts_no_thread(monkeypatch):
    here = threading.current_thread()
    engine = Bars(lambda number: seen.add(threading.current_thread()), parallel=True)
    seen = set()
    monkeypatch.setattr(jobs, "Pool", None)  # it would fail
    assert texts(convert(bars(3), config=ONE, engines=[engine])) == expected(3)
    assert seen == {here}


def test_an_interrupt_ends_a_conversion_and_its_jobs():
    def interrupt(number):
        if number == 2:
            os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.2)

    engine = Bars(interrupt, parallel=True)
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        convert(bars(40), config=FOUR, engines=[engine])
    assert time.monotonic() - started < 10 and engine.calls < 12
    assert not ours() and not children()


def test_the_third_reader_reads_one_document_at_a_time():
    class Third:
        name = "third"

        def __init__(self):
            self.inside, self.most, self.calls = 0, 0, 0

        def version(self):
            return "1"

        def prepare(self):
            pass

        def read_line(self, image, max_new_tokens, seconds):
            self.inside, self.calls = self.inside + 1, self.calls + 1
            self.most = max(self.most, self.inside)
            time.sleep(0.05)
            self.inside -= 1
            return "Page 1 of the register."

    class Other(Bars):
        name = "other"

        def read(self, image, languages):  # disagrees with the first engine, so the third reader is asked
            (line,) = super().read(image, languages)
            return [replace(line, text=line.text.replace("Page", "Rage 7"))]

    third, slots = Third(), Slots(4)
    engines, made = [Bars(parallel=True), Other(parallel=True)], []

    def one():
        made.append(convert(bars(2), config=FOUR, engines=engines, third_reader=third, slots=slots))

    threads = [threading.Thread(target=one) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert len(made) == 4 and third.calls == 8 and third.most == 1
