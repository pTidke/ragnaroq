"""Doing several things at once: Tesseract's threads, the pages of a PDF and the files of a folder."""

import gc
import io
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import warnings
import weakref
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from folder_parts import inside, patch_inside
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ragnaroq import Config, convert, figures, folder, isolation, jobs
from ragnaroq.cli import main
from ragnaroq.jobs import Line, Slots, Stopped
from ragnaroq.ocr import EngineUnavailable, OcrLine, describe, paddle_vl
from ragnaroq.ocr.describe import SmolVlm
from ragnaroq.ocr.easyocr import EasyOcr
from ragnaroq.ocr.paddle_vl import PaddleOcrVl
from ragnaroq.ocr.tesseract import TesseractCli
from ragnaroq.threads import Helper

FOUR, ONE = replace(Config(), jobs=4), replace(Config(), jobs=1)


def a_program(folder, name: str, code: str) -> str:
    """An executable that runs `code` with this Python."""
    path = folder / name
    path.write_text(f"#!{sys.executable}\n{code}\n", encoding="utf8")
    path.chmod(0o755)
    return str(path)


def bars(pages: int, copy: object = "") -> bytes:
    """A scan whose page n shows n black bars and nothing else, for `Bars` to count. Files of a folder that are all
    to be read need a `copy` each, which makes their bytes differ: a run reads the same bytes once."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(300, 400), invariant=1)
    for number in range(1, pages + 1):
        image = Image.new("L", (300, 400), "white")
        for bar in range(number):
            ImageDraw.Draw(image).rectangle((20, 10 + 12 * bar, 280, 15 + 12 * bar), fill="black")
        page.drawImage(ImageReader(image), 0, 0, 300, 400)
        page.showPage()
    page.save()
    return out.getvalue() + (f"% {copy}\n".encode() if copy != "" else b"")


class Bars:
    """An engine that reads page n of `bars` as "Entry n of the register." `before` runs first, with n."""

    name = "bars"

    def __init__(self, before=lambda number: None, parallel: bool = False):
        self.before, self.inside, self.most, self.calls = before, 0, 0, 0
        self._lock, self.parallel = threading.Lock(), parallel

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
            return [OcrLine(f"Entry {number} of the register.", (10, 10, grey.width - 10, 40), 90.0)]
        finally:
            with self._lock:
                self.inside -= 1


class Meeting(Bars):
    """`Bars` that may be called several times at once. Its first call for a page after `after` waits for a
    second one."""

    def __init__(self, seconds: float = 0, after: int = 0):
        self.two, self.seconds, self.after, self.waiting = threading.Event(), seconds, after, 0
        super().__init__(self._meet, parallel=True)

    def _meet(self, number):
        if number > self.after:
            with self._lock:
                self.waiting += 1
            if self.waiting > 1:
                self.two.set()
            self.two.wait(30)
        time.sleep(self.seconds)


def texts(document) -> list[str]:
    return [line.text for page in document.pages for line in page.lines]


def expected(pages: int) -> list[str]:
    return [f"Entry {number} of the register." for number in range(1, pages + 1)]


def ours() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name.startswith("ragnaroq")]


def children() -> list[str]:
    """The processes this one started that still run."""
    ask = ["ps", "-A", "-ww", "-o", "ppid=", "-o", "stat=", "-o", "args="]  # -ww: whole lines, always
    lines = subprocess.run(ask, capture_output=True, check=True).stdout.decode(errors="replace").splitlines()
    found = [line.split(None, 2) for line in lines]
    mine = [each[1:] for each in found if each[0] == str(os.getpid()) and len(each) == 3]
    return [args for state, args in mine if "ragnaroq" in args and not state.startswith("Z")]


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


# ---- the memory that threads keep

ARENAS = """
import ctypes, sys, tempfile, threading
from pathlib import Path
from ragnaroq.cli import main

libc, seen, together = ctypes.CDLL(None), Path(sys.argv[1]), threading.Barrier(9)
main(sys.argv[2:])
threads = [threading.Thread(target=lambda: (bytes(90_000), together.wait())) for _ in range(9)]
[thread.start() for thread in threads], [thread.join() for thread in threads]
libc.fopen.restype = ctypes.c_void_p
file = ctypes.c_void_p(libc.fopen(str(seen).encode(), b"w"))
libc.malloc_info(0, file), libc.fclose(file)
"""


def heaps_after(command: str, folder: Path, own: dict[str, str]) -> int:
    """How many heaps ten threads have in a process in which this command has read a scan of two pages."""
    root = folder / "root"
    root.mkdir()
    (root / "a.pdf").write_bytes(bars(2))
    what = [root / "a.pdf", "--out", folder / "out", "--ocr", "none"] if command == "convert" else [root]
    environment = {name: v for name, v in os.environ.items() if not name.startswith(("MALLOC_", "GLIBC_"))}
    program = [sys.executable, "-c", ARENAS, folder / "seen.xml", command, *what]
    subprocess.run(program, env=environment | own, check=True, capture_output=True, timeout=60)
    return (folder / "seen.xml").read_text().count("<heap nr=")


EASYOCR = """
__version__ = "1.7"
class Reader:
    def __init__(self, languages, **options):
        pass
    def readtext(self, image, **options):
        return []
"""


@pytest.mark.skipif(platform.libc_ver()[0] != "glibc", reason="another allocator")
def test_the_threads_of_a_model_keep_heaps_of_their_own(tmp_path):
    """They ask for memory at the same time, all the time: in one heap EasyOCR takes a third longer for a page."""
    (tmp_path / "easyocr.py").write_text(EASYOCR)
    path = os.pathsep.join([str(tmp_path), *filter(None, [os.environ.get("PYTHONPATH")])])
    assert heaps_after("index", tmp_path, {"PYTHONPATH": path}) > 1


@pytest.mark.skipif(platform.libc_ver()[0] != "glibc", reason="another allocator")
@pytest.mark.parametrize(
    "command, own, arenas",
    [
        ("convert", {}, 1),
        ("index", {}, 1),
        ("index", {"MALLOC_ARENA_MAX": "5"}, 5),  # the user's own setting stays
        ("index", {"GLIBC_TUNABLES": "glibc.malloc.arena_max=5"}, 5),
        ("status", {}, 10),
    ],
)
def test_the_threads_of_a_command_that_reads_share_one_heap(command, own, arenas, tmp_path):
    """glibc gives each thread its own, and each keeps tens of megabytes of the pages that were drawn in it."""
    assert heaps_after(command, tmp_path, own) == arenas


# ---- how many


GB = 1024**3


def a_machine(monkeypatch, groups_folder, *, processors=16, memory=64 * GB, groups="0::/"):
    """A machine with so many processors, so much memory (None: it does not say) and these control groups."""
    said = {"SC_PHYS_PAGES": -1 if memory is None else memory // 4096, "SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(jobs.os, "sched_getaffinity", lambda pid: set(range(processors)), raising=False)
    monkeypatch.setattr(jobs.os, "sysconf", lambda name: said[name], raising=False)
    monkeypatch.setattr(jobs, "_CGROUP", groups_folder)
    monkeypatch.setattr(jobs, "_OWN_GROUPS", groups_folder / "own")
    (groups_folder / "own").write_bytes(os.fsencode(groups + "\n"))


def test_jobs_changes_neither_hash():
    for other in (ONE, FOUR):
        assert other.sha256() == Config().sha256()
        assert other.reading_sha256() == Config().reading_sha256()
        assert other.folder_reading_sha256() == Config().folder_reading_sha256()
        assert inside._settings(other, [], None) == inside._settings(Config(), [], None)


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
    a_machine(monkeypatch, tmp_path, processors=usable)
    if quota is not None:
        (tmp_path / "cpu.max").write_text(quota + "\n")
    assert jobs.count(replace(Config(), jobs=given)) == jobs_used


def test_the_older_kind_of_quota_counts_too(tmp_path, monkeypatch):
    a_machine(monkeypatch, tmp_path)
    (tmp_path / "cpu").mkdir()
    (tmp_path / "cpu" / "cpu.cfs_period_us").write_text("100000\n")
    for quota, used in (("200000\n", 2), ("-1\n", 4)):
        (tmp_path / "cpu" / "cpu.cfs_quota_us").write_text(quota)
        assert jobs.count(Config()) == used


@pytest.mark.parametrize(
    "memory, given, jobs_used",
    [
        (16 * GB, 0, 4),
        (2 * GB, 0, 4),
        (2 * GB - 4096, 0, 3),
        (GB, 0, 2),
        (GB // 4, 0, 1),
        (GB, 4, 4),  # who asks for four gets them
        (None, 0, 4),  # nothing says how much there is
    ],
)
def test_the_jobs_go_by_the_memory_of_the_machine(tmp_path, monkeypatch, memory, given, jobs_used):
    a_machine(monkeypatch, tmp_path, memory=memory)
    assert jobs.count(replace(Config(), jobs=given)) == jobs_used


@pytest.mark.parametrize(
    "own, limits, jobs_used",
    [
        ("0::/", {"memory.max": GB}, 2),  # a container
        ("0::/", {"memory.max": "max"}, 4),
        ("0::/", {"memory.max": 64 * GB}, 4),
        ("0::/", {"memory.max": "max", "memory.high": GB}, 2),
        ("0::/system.slice/night.service", {"system.slice/night.service/memory.max": GB}, 2),
        ("0::/system.slice/night.service", {"system.slice/memory.max": GB}, 2),
        ("0::/system.slice/night.service", {"system.slice/night.service/cpu.max": "200000 100000"}, 2),
        ("0::/system.slice/night.service", {"system.slice/other.service/memory.max": GB}, 4),
        ("0::/../../elsewhere", {"memory.max": GB}, 2),
        ("9:name=systemd:/\n4:memory:/docker/ab12", {"memory/memory.limit_in_bytes": GB}, 2),
        ("4:memory:/batch\n1:cpu:/", {"memory/batch/memory.limit_in_bytes": GB}, 2),
        ("4:memory:/batch\n1:cpu:/", {"memory/batch/memory.limit_in_bytes": 9223372036854771712}, 4),
        ("4:cpu,cpuacct:/a:b", {"cpu/a:b/cpu.cfs_quota_us": 200000, "cpu/a:b/cpu.cfs_period_us": 100000}, 2),
        ("", {"memory.max": GB}, 2),
        ("a line of another form\n0::/night", {"night/memory.max": GB}, 2),
        ("0::/\udcff", {"\udcff/memory.max": GB}, 2),  # a name that is not UTF-8
    ],
)
def test_the_jobs_go_by_the_limits_of_every_group_around_the_process(
    tmp_path, monkeypatch, own, limits, jobs_used
):
    a_machine(monkeypatch, tmp_path, groups=own)
    for name, limit in limits.items():
        try:
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pytest.skip("this file system takes only names in UTF-8")
        (tmp_path / name).write_text(f"{limit}\n")
    assert jobs.count(Config()) == jobs_used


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
    pool, gate, begun = jobs.Pool(3, "ragnaroq-test"), threading.Event(), threading.Barrier(4)
    for number in range(5):
        assert pool.submit(lambda n: n * 2, number).result(5) == number * 2
        time.sleep(0.02)
    assert len(ours()) == 1
    with pytest.raises(ZeroDivisionError):
        pool.submit(lambda: 1 / 0).result(5)
    held = [pool.submit(lambda: (begun.wait(5), gate.wait(5))) for _ in range(6)]
    assert len(ours()) == 3
    begun.wait(5)  # on a busy machine a thread that was started takes a while to take its work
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


def test_a_line_delivers_in_its_order_what_threads_finish_in_any(monkeypatch):
    here, finished, out = threading.current_thread(), [], []

    def finish(number):
        assert threading.current_thread() is here
        finished.append(number)
        return f"no. {number}"

    with Line(3, Slots(3), "ragnaroq-test", out.append) as line:
        for number in range(6):
            line.room()
            if number == 3:
                line.put("no work")
            else:
                line.add(lambda n=number: (time.sleep(0.4 if n == 0 else 0.02), n)[1], finish)
    assert out == ["no. 0", "no. 1", "no. 2", "no work", "no. 4", "no. 5"]
    assert finished[-1] == 0 and not ours()  # the slow one held back the others' lines, not their work


def test_a_line_with_one_job_does_each_piece_of_work_at_once(monkeypatch):
    monkeypatch.setattr(jobs, "Pool", None)  # it would fail
    out = []
    with Line(1, Slots(1), "ragnaroq-test", out.append) as line:
        line.add(lambda: 1, lambda made: made + 1)
        assert out == [2]
        line.put(3)
    assert out == [2, 3]


@pytest.mark.parametrize("where", ["work", "finish"])
def test_an_error_in_a_line_stops_the_run_and_drops_what_has_not_started(where):
    slots, started, out = Slots(2), [], []

    def work(number):
        started.append(number)
        if number == 0 and where == "work":
            raise KeyError("no")
        while number:  # until the run stops
            slots.check()
            time.sleep(0.01)

    def finish(made):
        raise KeyError("no")

    with pytest.raises(KeyError), Line(2, slots, "ragnaroq-test", out.append) as line:
        for number in range(4):
            line.add(lambda n=number: work(n), finish)
        line.room()
    assert set(started) <= {0, 1, 2} and out == [] and not ours()
    assert isinstance(slots.cause, KeyError)


def test_quiet_blocks_of_several_threads_leave_the_warning_filters_as_they_were():
    before, inside = list(warnings.filters), threading.Barrier(2)

    def first():
        with figures._QUIET:
            inside.wait(5)
            time.sleep(0.05)

    thread = threading.Thread(target=first)
    thread.start()
    inside.wait(5)
    with figures._QUIET:
        thread.join()  # the other block, which began first, is over
        assert warnings.filters[0][:3] == ("ignore", None, Warning)
    assert warnings.filters == before


# ---- the pages of a PDF


def test_pages_keep_their_order_with_four_jobs():
    third = threading.Event()  # the first page is not done before the third one is read
    engine = Bars(
        lambda number: third.wait(30) if number == 1 else number == 3 and third.set(), parallel=True
    )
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
    shy, bold = Bars(lambda number: time.sleep(0.03)), Meeting(0.2)
    document = convert(bars(8), config=FOUR, engines=[bold, shy])
    assert (shy.most, shy.calls) == (1, 8) and bold.most > 1
    assert texts(document) == expected(8) and all(
        [reading.source for reading in line.readings] == ["ocr:bars", "ocr:bars"]
        for page in document.pages
        for line in page.lines
    )


class Models:
    """What the models of a run share here: how many of them are being called, by which threads, and what other
    OCR runs meanwhile (`program`). The first call takes `first` seconds."""

    def __init__(self, first: float = 0.05):
        self.first = first
        self._lock, self.inside, self.most, self.beside = threading.Lock(), 0, 0, []
        self.callers, self.living = [], 0
        self.program = Bars(lambda number: (self.beside.append(self.inside), time.sleep(0.05)), parallel=True)

    def call(self) -> None:
        with self._lock:
            self.inside += 1
            self.most = max(self.most, self.inside)
            self.callers.append(threading.current_thread())
            self.living = max(self.living, len({thread for thread in self.callers if lives(thread)}))
            seconds = self.first if len(self.callers) == 1 else 0.05
        time.sleep(seconds)
        with self._lock:
            self.beside.append(self.program.inside)
            self.inside -= 1


def lives(thread) -> bool:
    return not thread.gone() if isinstance(thread, Helper) else thread.is_alive()


class Model(Bars):
    """`Bars` as a model in this process would be, such as EasyOCR. It misreads the pages in `wrong`."""

    name = "model"

    def __init__(self, models: Models, wrong=()):
        super().__init__(lambda number: models.call())
        self.wrong = wrong

    def read(self, image, languages):
        (line,) = super().read(image, languages)
        number = int(line.text.split()[1])
        return [replace(line, text=line.text.replace("Entry", "Retry 7")) if number in self.wrong else line]


class LineModel:
    """The third reader, or the image describer, as such a model."""

    name, parallel = "lines", False

    def __init__(self, models: Models):
        self.models, self.calls = models, 0

    def version(self) -> str:
        return "1"

    def prepare(self) -> None:
        pass

    def read_line(self, image, max_new_tokens, seconds):
        self.calls += 1
        self.models.call()
        return "Entry 2 of the register."

    def describe(self, image, seconds):
        self.calls += 1
        self.models.call()
        return "A bar on white paper."


def test_a_model_is_called_by_one_thread_which_then_ends():
    """OpenMP, on which such models compute, keeps threads for every thread that has called it, for as long as
    that lives. When they are more than the processors, EasyOCR takes 40 seconds for a page instead of 25."""
    models = Models()
    model, third = Model(models, wrong={2}), LineModel(models)
    document = convert(bars(8), config=FOUR, engines=[models.program, model], third_reader=third)
    assert texts(document) == expected(8) and (model.calls, third.calls) == (8, 1)
    assert models.living == 1 and not any(map(lives, models.callers)) and not ours()


def test_no_other_ocr_runs_beside_a_model():
    """Beside one Tesseract, EasyOCR takes more than twice as long. The time limits of the third reader and of
    the describer go by the clock, so they would do less in it."""
    models = Models(first=1)  # so the models of the next pages are waiting too, on a busy machine as well
    document = convert(bars(8), config=FOUR, engines=[models.program, Model(models)])
    assert texts(document) == expected(8) and models.beside == [0] * 16
    assert models.program.most > 1  # while no model reads, the programs of several pages still do


def test_turns_come_in_the_order_in_which_threads_ask():
    slots, order, go = Slots(2), [], threading.Event()

    def ask(name, what):
        with slots.turn(what):
            order.append(name)
            go.wait(5)

    program, model = Bars(parallel=True), Bars()
    asking = [("first", model), ("second", program), *[(f"later {n}", model) for n in range(6)]]
    threads = [threading.Thread(target=ask, args=one) for one in asking]
    for thread in threads:
        thread.start()
        time.sleep(0.05)
    go.set()
    for thread in threads:
        thread.join(10)
    assert order == [name for name, _ in asking]


@pytest.mark.parametrize("model", [EasyOcr, PaddleOcrVl, SmolVlm])
def test_a_model_is_loaded_by_a_thread_that_then_ends(model, tmp_path, monkeypatch):
    """Loading computes too, and what OpenMP keeps for the main thread would stay for the whole run."""
    callers = []

    def load(*args, **options):
        callers.append(threading.current_thread())
        raise OSError("a damaged file")

    kinds, cuda = SimpleNamespace(from_pretrained=load), SimpleNamespace(is_available=lambda: False)
    monkeypatch.setitem(sys.modules, "easyocr", SimpleNamespace(Reader=load))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(AutoProcessor=kinds))
    for module in (describe, paddle_vl):
        monkeypatch.setattr(module, "verify", lambda folder: None)
        for name in module.FILES:
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text("x")
    with pytest.raises(EngineUnavailable, match="could not (be )?load"):
        model(str(tmp_path)).prepare(*[("eng",)] * (model is EasyOcr))
    assert len(callers) == 1 and not lives(callers[0]) and not ours()


def test_no_more_images_are_held_than_jobs_and_one(monkeypatch):
    alive, most, guard, real = 0, 0, threading.Lock(), isolation.read_one
    full = threading.Event()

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
            if alive == 5:
                full.set()
        weakref.finalize(got.image, gone)
        return got

    monkeypatch.setattr(isolation, "read_one", counting)
    # No page is done before five are held, and then not at once, so that a sixth could be drawn.
    engine = Bars(lambda number: full.wait(20) and time.sleep(0.2), parallel=True)
    document = convert(bars(12), config=replace(FOUR, isolate_pages=False), engines=[engine])
    assert texts(document) == expected(12) and most == 5


def test_one_failing_page_does_not_lose_the_others_with_four_jobs():
    def fail(number):
        if number == 3:
            raise RuntimeError("no")

    document = convert(bars(6), config=FOUR, engines=[Bars(fail, parallel=True)])
    assert [page.kind for page in document.pages] == ["scanned"] * 2 + ["failed"] + ["scanned"] * 3
    assert texts(document) == [text for text in expected(6) if "3" not in text]
    (flag,) = document.pages[2].flags
    assert (flag.rule, flag.severity) == ("ocr.reader-failed", "blocking")


@pytest.mark.parametrize("parallel", [True, False], ids=["a program", "a model"])
def test_one_job_starts_no_thread(parallel, monkeypatch):
    here = threading.current_thread()
    engine = Bars(lambda number: seen.add(threading.current_thread()), parallel=parallel)
    seen = set()
    monkeypatch.setattr(jobs, "Pool", None)  # it would fail
    assert texts(convert(bars(3), config=ONE, engines=[engine])) == expected(3)
    assert seen == {here}


@pytest.mark.timing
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


SLOW_TESSERACT = """
import os, sys, time
if sys.argv[1].startswith("--"):  # asked for its version or its languages
    print("tesseract 5.0")
    sys.exit()
sys.stdin.buffer.read()
open(os.path.join(os.path.dirname(__file__), f"{os.getpid()}.started"), "w").close()
time.sleep(60)
"""


@pytest.mark.timing
@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four jobs"])
@pytest.mark.parametrize("what", ["convert", "index"])
def test_an_interrupt_does_not_wait_for_tesseract(what, config, tmp_path):
    """Ctrl-C in a terminal reaches the programs too. The stop button of a notebook reaches only this process, so
    the run ends what it started."""
    engine, root = TesseractCli(a_program(tmp_path, "tesseract", SLOW_TESSERACT)), tmp_path / "root"
    root.mkdir()
    (root / "a.pdf").write_bytes(bars(3, "a"))
    (root / "b.pdf").write_bytes(bars(3, "b"))

    def press():
        while len(list(tmp_path.glob("*.started"))) < min(config.jobs, 3 if what == "convert" else 6):
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGINT)

    presses = threading.Thread(target=press, daemon=True)
    presses.start()
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        if what == "convert":
            convert(bars(3), config=config, engines=[engine])
        else:
            index(root, config, [engine])
    assert time.monotonic() - started < 30
    alive = subprocess.run(["ps", "-ww", "-A", "-o", "args="], capture_output=True, text=True).stdout
    assert not ours() and not children() and str(tmp_path) not in alive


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
            return "Entry 1 of the register."

    class Other(Bars):
        name = "other"

        def read(self, image, languages):  # disagrees with the first engine, so the third reader is asked
            (line,) = super().read(image, languages)
            return [replace(line, text=line.text.replace("Entry", "Retry 7"))]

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


# ---- the files of a folder

REFERENCES = Path(__file__).parents[1] / "references"


def a_folder(root: Path) -> Path:
    """The demo folder, the files made for the chunking tests, scans of several lengths and pages with images."""
    shutil.copytree(REFERENCES / "demo", root)
    shutil.copytree(REFERENCES / "chunking" / "generated", root / "generated")
    for name, pages in {"a.pdf": 3, "generated/b.pdf": 1, "z.pdf": 5}.items():
        (root / name).write_bytes(bars(pages))
    pages_with_images(root, 3)
    return root


def pages_with_images(root: Path, count: int) -> None:
    root.mkdir(exist_ok=True)
    for number in range(1, count + 1):
        picture = Image.new("L", (300, 60 + number), "white")  # no two are the same image
        ImageDraw.Draw(picture).rectangle((20, 10, 280, 15), fill="black")
        picture.save(root / f"picture-{number}.png")
        (root / f"with-{number}.html").write_text(f'<p>Look:</p><img src="picture-{number}.png">', "utf8")


def index(root: Path, config: Config, engines=None, **more):
    return folder.index(root, config, engines=[Bars(parallel=True)] if engines is None else engines, **more)


def state(root: Path) -> dict[str, bytes]:
    """Every file that a run wrote, apart from the time it was made."""
    files = [path for path in (root / folder.STATE).rglob("*") if path.is_file()]
    when = re.compile(rb'"created_at": "[^"]*"')
    return {path.relative_to(root).as_posix(): when.sub(b"", path.read_bytes()) for path in files}


@pytest.fixture
def temporary(tmp_path, monkeypatch) -> Path:
    """The system's folder for temporary files, for this test alone."""
    made = tmp_path / "temporary"
    made.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(made))
    return made


def untimed(report):
    """The report of a run, without the seconds that it and each file took."""
    steps = [step.model_copy(update={"seconds": 0}) for step in report.steps]
    return report.model_copy(update={"seconds": 0, "steps": steps})


def test_four_jobs_write_the_same_state_as_one(tmp_path, temporary):
    one, four = a_folder(tmp_path / "one"), a_folder(tmp_path / "four")
    for change in ({}, {"chunk_chars": 500}):  # read, then cut again
        reports = [index(one, replace(ONE, **change)), index(four, replace(FOUR, **change))]
        assert untimed(reports[0]) == untimed(reports[1]) and len(reports[0].manifest.files) > 25
        assert state(one) == state(four)
    before = state(four)
    assert (
        index(four, replace(ONE, chunk_chars=500)).changes.changed == []
    )  # and neither reads after the other
    assert {name: data for name, data in state(four).items() if "changes" not in name} == {
        name: data for name, data in before.items() if "changes" not in name
    }
    assert not list(temporary.iterdir())


def test_progress_lines_keep_the_walk_order(tmp_path, monkeypatch):
    root, installed, lines = a_folder(tmp_path / "root"), [], []
    real = inside._install

    def install(held, out, entry):
        installed.append(entry.path)
        real(held, out, entry)

    patch_inside(monkeypatch, "_install", install)
    slow = Bars(lambda number: time.sleep(1.5 if number == 3 else 0), parallel=True)
    index(root, ONE, [], progress=lambda path, status: lines.append(path))
    walked = lines[:]
    lines.clear()
    installed.clear()
    report = index(root, FOUR, [slow], progress=lambda path, status: lines.append(path), fresh=True)
    assert lines == walked and set(lines) == {entry.path for entry in report.manifest.files}
    assert installed.index("a.pdf") > 3  # the files after it did not wait for it


def test_files_share_the_ocr_slots_and_the_engines(tmp_path, native_pdf):
    root, scans = tmp_path / "root", {"a.pdf": 3, "b.pdf": 1, "z.pdf": 5}
    pages_with_images(root, 3)
    for name, pages in scans.items():
        (root / name).write_bytes(bars(pages))
    shutil.copy(native_pdf, root / "text.pdf")
    # The images show one bar. While one is read, both engines are taken, so only pages of PDFs can meet.
    bold, shy = Meeting(0.05, after=1), Bars(lambda number: time.sleep(0.01))
    index(root, FOUR, [bold, shy])
    assert 1 < bold.most <= 4 and shy.most == 1
    assert bold.calls > shy.calls == sum(scans.values()) + 3  # only the first engine checks a text layer


def test_the_models_of_a_run_are_never_called_at_once(tmp_path):
    """One for the pages of a file, one for a disputed line of another and one for the pictures of a third."""
    root, models = tmp_path / "root", Models()
    pages_with_images(root, 4)
    for name, pages in {"a.pdf": 3, "b.pdf": 2, "z.pdf": 5}.items():
        (root / name).write_bytes(bars(pages))
    model, third, describer = Model(models, wrong={2}), LineModel(models), LineModel(models)
    index(root, FOUR, [models.program, model], third_reader=third, describer=describer)
    assert (model.calls, third.calls, describer.calls) == (14, 3, 4)
    assert (models.most, models.living) == (1, 1) and set(models.beside) == {0} and not ours()


@pytest.mark.parametrize("copies", [False, True])
def test_no_more_files_are_held_than_there_are_jobs(tmp_path, monkeypatch, copies):
    root, held, most = tmp_path / "root", weakref.WeakSet(), []
    root.mkdir()
    for number in range(12):
        text = f"# Note {0 if copies else number}\n\nWords.\n"
        (root / f"{number}.md").write_text(text, encoding="utf8")
    real = inside._read_file

    def reading(*args):
        read = real(*args)
        held.add(read)
        gc.collect()
        most.append(len(held))
        return read

    patch_inside(monkeypatch, "_read_file", reading)
    monkeypatch.setattr(inside.Read, "__hash__", object.__hash__)
    index(root, FOUR)
    # A copy is let go when it is known to be one, and is opened again when its turn comes.
    assert len(most) == (12 + 11 if copies else 12) and max(most) <= 4


def test_a_file_that_waits_for_a_turn_keeps_its_images(tmp_path, monkeypatch):
    """Each file has 60 seconds, by a clock that only the engine moves here, and the last one waits longer than
    that for the images of the others."""
    clock, asked, turn = [0.0], [], Slots.turn

    def read(number):
        until = time.perf_counter() + 30
        while len(asked) < 4 and time.perf_counter() < until:  # until all four want to be read
            time.sleep(0.01)
        clock[0] += 25

    pages_with_images(tmp_path / "root", 4)
    engine = Bars(read)
    monkeypatch.setattr(Slots, "turn", lambda self, *things: asked.append(things) or turn(self, *things))
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    index(tmp_path / "root", replace(FOUR, file_timeout_seconds=60.0), [engine])
    assert engine.calls == 4 and engine.most == 1
    written = (tmp_path / "root" / folder.STATE).glob("files/*/document.json")
    found = [json.loads(path.read_bytes())["pages"][0]["figures"] for path in written]
    assert [figure["description"] for figures in found for figure in figures] == expected(1) * 4


def test_without_isolation_files_are_read_one_at_a_time(tmp_path, monkeypatch):
    root, open_, most, real = a_folder(tmp_path / "root"), [], [], inside._make

    def making(context, found, *args):
        open_.append(found.path)
        most.append(len(open_))
        try:
            return real(context, found, *args)
        finally:
            open_.remove(found.path)

    patch_inside(monkeypatch, "_make", making)
    engine = Meeting()
    index(root, replace(FOUR, isolate_pages=False), [engine])  # PDFium, in this process, is not for threads
    assert max(most) == 1 and engine.most > 1  # the pages of a PDF are still read at once


def test_one_job_starts_no_thread_and_no_writer(tmp_path, monkeypatch):
    root = a_folder(tmp_path / "root")
    monkeypatch.setattr(jobs, "Pool", None)  # both would fail
    patch_inside(monkeypatch, "Writer", None)
    assert index(root, ONE).failed == 1  # bomb.xml


# ---- when something goes wrong

SERVE = "import json, sys; sys.path[:] = json.loads(sys.argv[1]); import os, ragnaroq.isolation as i; "


@pytest.mark.parametrize(
    "program",
    [
        "import os; os._exit(3)",
        SERVE + "i._serve(lambda requests, replies: (i._receive(requests), os._exit(3)))",
        SERVE
        + "i._serve(lambda a, b: [i._send(b, ('error', 'KeyError')) for _ in iter(lambda: i._receive(a), 0)])",
    ],
    ids=["it does not start", "it dies at its work", "it raises"],
)
def test_a_writer_that_fails_costs_nothing(program, tmp_path, monkeypatch):
    one, four = a_folder(tmp_path / "one"), a_folder(tmp_path / "four")
    index(one, ONE)
    monkeypatch.setattr(isolation, "_CALLS_BOOTSTRAP", program)
    called, real = [], isolation.Writer.call

    def call(writer, *args):
        called.append(args)
        return real(writer, *args)

    monkeypatch.setattr(isolation.Writer, "call", call)
    index(four, FOUR)
    assert len(called) > 5 and state(one) == state(four)


def test_a_file_that_cannot_be_written_fails_alone_with_the_error_it_gives_here(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "_CALLS_BOOTSTRAP", "")  # so every document is written in this process
    root, real = a_folder(tmp_path / "root"), inside.write

    def write(document, *args, **kwargs):
        if kwargs["path"] == "generated/rates.xlsx" and list(
            document.lines()
        ):  # not the one that says it failed
            raise RuntimeError("no")
        return real(document, *args, **kwargs)

    patch_inside(monkeypatch, "write", write)
    failed = {
        entry.path: entry.error for entry in index(root, FOUR).manifest.files if entry.status == "failed"
    }
    assert failed.pop("generated/rates.xlsx") == "RuntimeError while reading the file."
    assert list(failed) == ["bomb.xml"]


def test_a_document_of_many_lines_is_written_in_a_process_even_if_it_is_the_first(tmp_path, monkeypatch):
    root, called, real = tmp_path / "root", [], isolation.Writer.call
    root.mkdir()
    (root / "short.csv").write_text("a,b\n1,2\n", encoding="utf8")
    monkeypatch.setattr(
        isolation.Writer, "call", lambda self, *args: called.append(args) or real(self, *args)
    )
    index(root, FOUR)
    assert called == []
    (root / "long.csv").write_text("a,b\n" + "1,2\n" * inside.WRITER_LINES, encoding="utf8")
    index(root, FOUR)
    assert len(called) == 1


KILLED = """
import os, signal, sys
from ragnaroq import Config, folder
from ragnaroq.folder import run

real, left = run._install, [4]


def install(held, out, entry):
    real(held, out, entry)
    left[0] -= 1
    if not left[0]:
        os.kill(os.getpid(), signal.SIGKILL)


run._install = install
folder.index(sys.argv[1], Config(jobs=4, chunk_chars=int(sys.argv[2])), engines=[])
"""


@pytest.mark.parametrize("change", ["words", "settings"])
def test_a_run_killed_with_four_jobs_resumes(change, tmp_path, monkeypatch):
    """Four files of a dozen are in place when the run is killed. The next one ends where one that nobody
    killed ends, and reads none of the four again."""
    roots, config = [tmp_path / "killed", tmp_path / "whole"], replace(FOUR, chunk_chars=300)
    text = "# Note {0}\n\n" + "\n\n".join(
        f"Part {part} of note {{0}} is about {{1}}." * 4 for part in range(9)
    )
    for root in roots:
        root.mkdir()
        for number in range(12):
            (root / f"{number}.md").write_text(text.format(number, "ships"), encoding="utf8")
        index(root, replace(FOUR, chunk_chars=300 if change == "words" else 900), [])
        for number in range(12 if change == "words" else 0):
            (root / f"{number}.md").write_text(text.format(number, "harbours"), encoding="utf8")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    killed = subprocess.run([sys.executable, "-c", KILLED, roots[0], "300"], capture_output=True, timeout=60)
    assert killed.returncode == -signal.SIGKILL
    reads, real = [], inside._make
    patch_inside(monkeypatch, "_make", lambda *args: reads.append(args[1].path) or real(*args))
    for root in roots:
        index(root, config, [])
    assert state(roots[0]) == state(roots[1])
    # The run that was killed had read four of the changed files: eight are left for the next, and twelve for the
    # run that nobody killed. What is only cut again is never read again.
    assert len(reads) == (8 + 12 if change == "words" else 0)


@pytest.mark.timing
def test_an_interrupt_ends_the_run_and_its_jobs(tmp_path, temporary):
    root = tmp_path / "root"
    pages_with_images(root, 2)
    for number in range(6):
        (root / f"{number}.pdf").write_bytes(bars(9, number))
    engine = Bars(
        lambda number: (number == 2 and os.kill(os.getpid(), signal.SIGINT), time.sleep(0.2)), parallel=True
    )
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        index(root, FOUR, [engine])
    assert time.monotonic() - started < 10 and engine.calls < 20
    assert not ours() and not children() and not list(temporary.iterdir())
    assert not (root / folder.STATE / "manifest.json").exists()
    assert index(root, FOUR).failed == 0  # the lock is free


def twice(gap: float) -> None:
    """Ctrl-C, and again `gap` seconds later."""

    def press():
        os.kill(os.getpid(), signal.SIGINT)
        time.sleep(gap)
        os.kill(os.getpid(), signal.SIGINT)

    threading.Thread(target=press, daemon=True).start()


def all_ended(seconds: float) -> bool:
    """Whether the threads of a run end within `seconds`, after the run left them behind."""
    until = time.monotonic() + seconds
    while ours() and time.monotonic() < until:
        time.sleep(0.05)
    return not ours()


@pytest.mark.timing
@pytest.mark.parametrize("gap", [0.05, 0.3])
def test_a_second_interrupt_leaves_no_document_behind(gap, tmp_path, temporary, monkeypatch):
    """The jobs are writing when it comes. What they write is private, and is removed with the run."""
    root, writing, real = tmp_path / "root", threading.Event(), inside.write
    root.mkdir()
    for number in range(8):
        (root / f"{number}.pdf").write_bytes(bars(2))

    def write(*args, **named):
        if not writing.is_set():
            writing.set()
            twice(gap)
        time.sleep(0.6)
        return real(*args, **named)

    patch_inside(monkeypatch, "write", write)
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        index(root, FOUR)
    assert time.monotonic() - started < 8
    assert not list(temporary.iterdir())
    assert all_ended(5) and not list(temporary.iterdir()) and not children()


def test_a_job_that_outlives_its_run_writes_nothing(tmp_path, temporary, monkeypatch):
    """One that is still writing when the run no longer waits, and one that comes back from a slow page."""
    monkeypatch.setattr(jobs, "PATIENCE", 0.2)
    root, writing, real, wrote = tmp_path / "root", threading.Event(), inside.write, []
    root.mkdir()
    for number in range(8):
        (root / f"{number}.pdf").write_bytes(bars(2))

    def write(document, out, *args, **named):
        if not writing.is_set():
            writing.set()
            twice(0.1)
        time.sleep(1.5)
        wrote.append(out)
        return real(document, out, *args, **named)

    patch_inside(monkeypatch, "write", write)
    with pytest.raises(KeyboardInterrupt):
        index(root, FOUR, [Bars(lambda number: writing.is_set() and time.sleep(1), parallel=True)])
    assert ours() and not list(temporary.iterdir())
    assert all_ended(10) and wrote
    assert not list(temporary.iterdir()) and not children()


def test_a_worker_killed_while_it_starts_does_not_go_on():
    """`stop` may come between a job's look at whether the run stops and the start of its process."""
    reader, writer = isolation.FileReader(Config()), isolation.Writer()
    for worker in (reader, writer):
        worker.kill()
    with pytest.raises(isolation.BudgetExceeded):
        reader.read(b"# A note", "a.md")
    with pytest.raises(isolation.WriterFailed):
        writer.call(len, "abc")
    assert not children()


def test_what_ends_a_program_in_an_engine_ends_the_run(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    for number in range(4):
        (root / f"{number}.pdf").write_bytes(bars(4))

    def leave(number):
        if number == 2:
            raise SystemExit(5)

    with pytest.raises(SystemExit) as left:  # and not `Stopped`, which the other files get
        index(root, FOUR, [Bars(leave, parallel=True)])
    assert left.value.code == 5 and not ours() and not children()
