"""OCR engines that a user wrote against the protocol of 0.6.1, when pages and files are read at once. One that
says nothing of threads is called as it was: page after page, in the thread that asked for the document."""

import random
import sqlite3
import threading
import time

import pytest
from test_jobs import FOUR, ONE, Bars, bars, expected, index, texts

from ragnaroq import convert, jobs
from ragnaroq.jobs import Slots
from ragnaroq.ocr import OcrLine
from ragnaroq.ocr.describe import SmolVlm
from ragnaroq.ocr.easyocr import EasyOcr
from ragnaroq.ocr.paddle_vl import PaddleOcrVl
from ragnaroq.ocr.tesseract import TesseractCli


class Counting:
    """Hands out what was read beforehand, page after page: `read` gets an image and no number. What it knows is
    in a connection that only the thread which made it may use."""

    name = "counting"

    def __init__(self):
        self.calls, self.store = 0, sqlite3.connect(":memory:")

    def version(self) -> str:
        return "1"

    def read(self, image, languages):
        self.calls += 1
        number = self.store.execute("select ?", (self.calls,)).fetchone()[0]
        time.sleep(random.choice((0.001, 0.05)))
        return [OcrLine(f"Entry {number} of the register.", (10, 10, 200, 40), 90.0)]


def test_an_engine_that_says_nothing_of_threads_is_called_as_before(tmp_path):
    assert texts(convert(bars(9), config=FOUR, engines=[Counting()])) == expected(9)
    root = tmp_path / "root"
    root.mkdir()
    for name in "abcd":
        (root / f"{name}.pdf").write_bytes(bars(3, name))
        (root / f"{name}.md").write_text(f"# Note {name}\n", encoding="utf8")
    entries = index(root, FOUR, [Counting()]).manifest.files
    read = [
        (root / f".ragnaroq/files/{entry.file_id}/document.md").read_text("utf8")
        for entry in entries
        if entry.format == "pdf"
    ]
    assert ["".join(expected(12)[at : at + 3]) for at in range(0, 12, 3)] == [
        "".join(line for line in text.splitlines() if line.startswith("Entry")) for text in read
    ]


class Tuned(TesseractCli):
    def __init__(self):
        super().__init__(psm=6)


class Rewritten(TesseractCli):
    def read(self, image, languages):
        return super().read(image, languages)


class Declared(Rewritten):
    parallel = True


class Handed:
    """Hands on whatever it is asked to the engine it wraps."""

    def __init__(self, engine):
        self.engine = engine

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def read(self, image, languages):
        return self.engine.read(image, languages)


def patched(engine, **own):
    engine.__dict__.update(own)
    return engine


@pytest.mark.parametrize(
    ("engine", "said"),
    [
        (TesseractCli(), True),
        (Tuned(), True),
        (Rewritten(), None),
        (Declared(), True),
        (Handed(TesseractCli()), None),
        (patched(TesseractCli(), parallel=False), False),
        (patched(TesseractCli(), read=lambda image, languages: []), None),
        (EasyOcr(), False),
        (PaddleOcrVl(), False),
        (SmolVlm(), False),
        (Counting(), None),
        (Bars(parallel=False), False),
    ],
    ids=lambda value: type(value).__name__,
)
def test_what_a_parent_says_of_its_read_does_not_count_for_another(engine, said):
    assert jobs.says_parallel(engine) is said
    assert jobs.count(FOUR, [Bars(parallel=True), engine]) == (1 if said is None else 4)


class Helper(Bars):
    """Asks one helper program for everything, one thing at a time."""

    def __init__(self):
        super().__init__(self._ask, parallel=False)
        self.asked, self.busy, self.mixed = 0, threading.Lock(), 0

    def _ask(self, number=0):
        if not self.busy.acquire(blocking=False):
            self.mixed += 1
            return
        time.sleep(0.02)
        self.busy.release()

    def version(self) -> str:
        self.asked += 1
        self._ask()
        return "2"


def test_an_engine_is_not_asked_for_its_version_while_it_reads():
    engine, slots, made = Helper(), Slots(4), []

    def one():
        made.append(convert(bars(3), config=FOUR, engines=[engine], slots=slots))

    threads = [threading.Thread(target=one) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert [texts(document) for document in made] == [expected(3)] * 4
    assert {document.engine.components["ocr:bars"] for document in made} == {"2"}
    assert engine.mixed == 0


def test_lines_that_an_engine_yields_are_made_in_its_turn():
    class Yielding(Bars):
        def read(self, image, languages):
            yield from super().read(image, languages)

    engine = Yielding(lambda number: time.sleep(0.15), parallel=False)
    assert texts(convert(bars(8), config=FOUR, engines=[engine])) == expected(8)
    assert engine.most == 1


class ServiceError(Exception):
    def __str__(self):
        return self.args[0]["answer"]  # there was none


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["one job", "four"])
def test_an_error_that_cannot_say_what_it_is_costs_one_page(config):
    def fail(number):
        if number == 2:
            raise ServiceError({})

    document = convert(bars(8), config=config, engines=[Bars(fail, parallel=True)])
    assert [page.kind for page in document.pages] == ["scanned", "failed", *["scanned"] * 6]
    assert "could not read this page (ServiceError)" in document.pages[1].flags[0].message
