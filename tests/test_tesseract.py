"""How a page is handed to the Tesseract program: as raw pixels, and in grey only when it has no colour, so that
what Tesseract reads is what it would read of the same page as a PNG. And which data it reads with."""

import errno
import hashlib
import io
import math
import os
import re
import shutil
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from test_jobs import a_program

from ragnaroq.ocr import available, tesseract
from ragnaroq.ocr.tesseract import TesseractCli

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")


def a_page(ink=(0, 0, 0), ground=(255, 255, 255)) -> Image.Image:
    """Two lines of text in RGB, as every page of a PDF is drawn."""
    page = Image.new("RGB", (900, 300), ground)
    draw, font = ImageDraw.Draw(page), ImageFont.load_default(40)
    draw.text((40, 60), "The harbour master keeps", font=font, fill=ink)
    draw.text((40, 160), "a register of 1,250 vessels.", font=font, fill=ink)
    page.info["dpi"] = (200, 200)
    return page


GREY, COLOUR, PNG = b"P5\n900 300\n255\n", b"P6\n900 300\n255\n", b"\x89PNG\r\n"


@pytest.mark.parametrize(
    ("page", "start"),
    [
        pytest.param(a_page(), GREY, id="no colour"),
        pytest.param(a_page().convert("L"), GREY, id="grey"),
        pytest.param(a_page((0, 0, 128)), COLOUR, id="blue ink"),
        pytest.param(a_page(ground=(255, 255, 254)), COLOUR, id="a trace of yellow"),
        pytest.param(a_page(ground=(254, 255, 255)), COLOUR, id="a trace of cyan"),
        pytest.param(a_page().convert("RGBA"), PNG, id="transparent"),
        pytest.param(a_page().convert("P"), PNG, id="with a palette"),
        pytest.param(a_page().convert("1"), PNG, id="black and white"),
    ],
)
def test_a_page_is_sent_as_its_own_pixels(tmp_path, page, start):
    seen = tmp_path / "seen"
    keep = f"import sys; open({str(seen)!r}, 'wb').write(sys.stdin.buffer.read())"
    TesseractCli(a_program(tmp_path, "tesseract", keep)).read(page, ("eng",))
    assert seen.read_bytes().startswith(start)
    with Image.open(seen) as got:
        assert got.convert(page.mode).tobytes() == page.tobytes()


@pytest.mark.parametrize("seconds", [9_999_999, math.inf, None])
def test_a_time_limit_longer_than_the_system_can_wait_is_no_limit(tmp_path, seconds):
    """poll() counts milliseconds in an int, so nothing waits longer than some 24 days."""
    nothing = "import sys; sys.stdin.buffer.read()"
    assert (
        TesseractCli(a_program(tmp_path, "tesseract", nothing), timeout=seconds).read(a_page(), ("eng",))
        == []
    )


@needs_tesseract
def test_only_the_tesseract_that_the_commands_make_has_the_time_of_the_setting():
    (made, *_), own = available(timeout=60), TesseractCli(timeout=60)
    assert (made.timeout, made.by_setting, own.by_setting) == (60, True, False)


@needs_tesseract
@pytest.mark.parametrize(
    ("ink", "ground"),
    [
        pytest.param((0, 0, 0), (255, 255, 255), id="black on white"),
        pytest.param((90, 90, 90), (230, 230, 230), id="grey on grey"),
        pytest.param((200, 30, 30), (30, 60, 200), id="red on blue"),
    ],
)
def test_what_is_read_does_not_depend_on_how_the_page_is_sent(monkeypatch, ink, ground):
    """Red on blue is what goes wrong when a coloured page is made grey: Tesseract looks for ink in each colour
    by itself, and grey has only one."""
    page = a_page(ink, ground)
    got = TesseractCli().read(page, ("eng",))

    def as_a_png(image):
        out = io.BytesIO()
        image.save(out, format="PNG")
        return out.getvalue()

    monkeypatch.setattr(tesseract, "_encoded", as_a_png)
    assert got and TesseractCli().read(page, ("eng",)) == got


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("import sys; sys.exit('no data for eng')", "Tesseract failed: no data for eng"),
        ("import sys; sys.exit(3)", "Tesseract exited with code 3"),
        (
            "import os; os.kill(os.getpid(), 9)",
            "Tesseract was killed by SIGKILL, perhaps for running out of memory or by a fault in it",
        ),
    ],
    ids=["with a word", "without one", "killed"],
)
def test_a_failure_says_how_it_ended(tmp_path, code, message):
    with pytest.raises(RuntimeError) as failed:
        TesseractCli(a_program(tmp_path, "tesseract", code)).read(a_page(), ("eng",))
    assert str(failed.value) == message


def test_a_failure_says_how_it_ended_on_windows_too(tmp_path, monkeypatch):
    monkeypatch.delattr(signal, "SIGKILL")  # Windows has no such signal
    with pytest.raises(RuntimeError, match="^Tesseract failed: no data for eng$"):
        TesseractCli(a_program(tmp_path, "tesseract", "import sys; sys.exit('no data for eng')")).read(
            a_page(), ("eng",)
        )


# ---- the data it reads with


TSV = "level\n5\t1\t1\t1\t1\t1\t10\t10\t200\t30\t96\tBerths"
LISTING = 'List of available languages in "{data}/" (2):\neng\nhin'


STAND_IN = """
import sys
with open({log!r}, "a") as log:
    log.write(sys.argv[1] + "\\n")
said = {said!r}.get(sys.argv[1])
if said is None:
    sys.stdin.buffer.read()
print({tsv!r} if said is None else said)
"""


def with_data(folder: Path, listing: str = LISTING, **files: bytes) -> TesseractCli:
    """A stand-in for Tesseract, which reads "Berths" in every image. Its data are `files`, by language, in a
    folder with a space in its name. What it is asked for is in the file `asked`."""
    data = folder / "my data"
    data.mkdir(parents=True, exist_ok=True)
    for language, content in files.items():
        (data / f"{language}.traineddata").write_bytes(content)
    said = {"--version": "tesseract 5.3.4", "--list-langs": listing.format(data=data)}
    code = STAND_IN.format(log=str(folder / "asked"), said=said, tsv=TSV)
    return TesseractCli(a_program(folder, "tesseract", code))


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_tesseract_says_which_data_it_reads_each_language_with(tmp_path):
    engine = with_data(tmp_path, eng=b"fast", hin=b"best")
    assert engine.data(("eng", "hin", "fra")) == {"eng": sha(b"fast"), "hin": sha(b"best"), "fra": ""}
    assert engine.data(("eng+hin", "")) == {"eng": sha(b"fast"), "hin": sha(b"best")}  # as `read` joins them
    (tmp_path / "my data" / "eng.traineddata").write_bytes(b"another")
    assert engine.data(("eng",)) == {"eng": sha(b"another")}


def test_a_data_file_is_hashed_once_as_long_as_it_stays_as_it_is(tmp_path, monkeypatch):
    engine, hashed, real = with_data(tmp_path, eng=b"fast"), [], hashlib.file_digest

    def digest(file, *args):
        hashed.append(file.name)
        time.sleep(0.1)
        return real(file, *args)

    monkeypatch.setattr(hashlib, "file_digest", digest)
    with ThreadPoolExecutor(4) as threads:
        said = list(threads.map(lambda _: engine.data(("eng",)), range(8)))
    assert said == [{"eng": sha(b"fast")}] * 8 and len(hashed) == 1
    os.utime(hashed[0], (1, 1))
    assert engine.data(("eng",)) == {"eng": sha(b"fast")} and len(hashed) == 2


def test_tesseract_4_does_not_say_where_its_data_is(tmp_path, monkeypatch):
    """Its list has no folder in it. The one it was built with is then unknown, but not the one it is given."""
    engine = with_data(tmp_path, "List of available languages (2):\neng\nhin", eng=b"fast")
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    assert engine.data(("eng",)) == {"eng": ""}
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path / "my data"))
    assert engine.data(("eng", "hin")) == {"eng": sha(b"fast"), "hin": ""}


@pytest.mark.parametrize(
    "code",
    [
        "import sys; sys.exit(3)",
        "import os; os.kill(os.getpid(), 11)",
        "print('List of available languages in \"/nowhere/at all/\" (0):')",
        "print('List of available languages in \"/no\\0where/\" (0):')",
        None,
    ],
    ids=["fails", "crashes", "no such folder", "no folder's name", "not installed"],
)
def test_data_that_cannot_be_found_is_no_failure(code, tmp_path, monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    program = a_program(tmp_path, "tesseract", code) if code else str(tmp_path / "tesseract")
    assert TesseractCli(program).data(("eng", "a\0b")) == {"eng": "", "a\0b": ""}


@pytest.mark.parametrize("asked", ["version", "data"])
def test_a_tesseract_that_does_not_answer_in_time_is_an_error(asked, tmp_path, monkeypatch):
    """The computer is too busy now. Taken for unknown, it would be another reading key: every file would be read
    again, twice."""
    engine = with_data(tmp_path, eng=b"fast")

    def late(command, **given):
        raise subprocess.TimeoutExpired(command, given["timeout"])

    monkeypatch.setattr(subprocess, "run", late)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path / "my data"))
    with pytest.raises(TimeoutError, match="^Tesseract did not answer within 20 seconds"):
        engine.version() if asked == "version" else engine.data(("eng",))


@pytest.mark.parametrize("what", ["the program", "the file"])
def test_no_room_to_look_for_the_data_is_said(what, tmp_path, monkeypatch):
    """Taken for unknown, it would be another reading key: every file would be read again, twice."""
    engine = with_data(tmp_path, eng=what.encode())

    def full(*args, **named):
        raise OSError(errno.EMFILE, "Too many open files")

    monkeypatch.setattr(*((subprocess, "run") if what == "the program" else (hashlib, "file_digest")), full)
    with pytest.raises(OSError, match="Too many open files"):
        engine.data(("eng",))


@needs_tesseract
def test_the_data_that_tesseract_names_is_what_it_reads_with(tmp_path, monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    engine, page = TesseractCli(), a_page()
    listed = subprocess.run([engine.binary, "--list-langs"], capture_output=True, text=True).stdout
    installed = Path(re.search('"(.+)"', listed)[1])
    said = engine.data(("eng",))
    assert said == {"eng": sha((installed / "eng.traineddata").read_bytes())}
    lines = engine.read(page, ("eng",))

    mine = tmp_path / "my data"
    mine.mkdir()
    monkeypatch.setenv("TESSDATA_PREFIX", str(mine))
    assert engine.data(("eng",)) == {"eng": ""}
    with pytest.raises(RuntimeError, match="Error opening data file"):
        engine.read(page, ("eng",))
    # Nothing but the data, as when somebody downloads another set of it: the settings files that the program
    # has beside its own, `configs`, are not there. Asked to print a table by the name of such a file, it says so
    # on stderr alone and prints plain text, in which nothing was found.
    shutil.copy(installed / "eng.traineddata", mine)
    assert engine.data(("eng",)) == said and engine.read(page, ("eng",)) == lines != []
