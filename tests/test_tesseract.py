"""How a page is handed to the Tesseract program: as raw pixels, and in grey only when it has no colour, so that
what Tesseract reads is what it would read of the same page as a PNG."""

import io
import math
import shutil
import signal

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
