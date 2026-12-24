"""A scanned page on which a program has put a little real text: a stamp, a page number, a filing header."""

from dataclasses import replace

import pdf_cases as cases
import pytest
from conftest import FakeEngine
from PIL import Image

from ragnaroq import Config, convert
from ragnaroq.config import Policy
from ragnaroq.policy import needs_review

STAMP = "Received 12 March 2026, archive copy 0417"
BODY = (
    "The harbour master keeps a register of all the vessels that lie in the basin.",
    "Each owner pays the fee for the berth before the end of the month of March.",
    "A vessel of more than 14 metres needs a permit of the council to stay longer.",
    "The council may change the fees once a year, in the spring, by a public notice.",
)


def at(x: float, y: float, text: str, dpi: int = 200) -> tuple[str, tuple]:
    """A line of an engine: `x` and `y` are the left end of its baseline, as a PDF counts."""
    scale, top = dpi / 72, 841.89 - y - 9
    return text, tuple(scale * v for v in (x, top, x + 4.5 * len(text), top + 11))


SCAN = [at(72, 750 - 20 * n, text) for n, text in enumerate(BODY)]
ON_STAMP = at(405, 20, STAMP)


def stamped(dpi: int = 200) -> bytes:
    return cases._of_images([(cases.scan_image(BODY, dpi=dpi), cases.A4)], stamp=STAMP)


class Counting(FakeEngine):
    parallel, calls = True, 0

    def read(self, image, languages):
        self.calls += 1
        self.width = image.width
        return super().read(image, languages)


def rules(page) -> list[str]:
    return [flag.rule for flag in page.flags]


def test_the_body_of_a_stamped_scan_is_read():
    engine = Counting("one", [*SCAN, ON_STAMP])
    document = convert(stamped(), engines=[engine])
    (page,) = document.pages
    assert [line.text for line in page.lines] == [*BODY, STAMP]
    assert [line.source for line in page.lines] == ["ocr:one"] * 4 + ["native"]
    assert [line.id for line in page.lines] == [f"p1-l{n}" for n in range(1, 6)]
    assert [line.order for line in page.lines] == [0, 1, 2, 3, 4]
    assert (page.kind, document.summary["pages_scanned"], engine.calls) == ("scanned", 1, 1)
    assert rules(page) == ["native.image-backed", "native.partial-text-layer"]


def test_its_lines_are_judged_like_those_of_any_scan():
    """The body has one reader, the stamp two that agree. A second engine confirms the body."""
    one, two = Counting("one", [*SCAN, ON_STAMP]), Counting("two", [*SCAN, ON_STAMP])
    alone = convert(stamped(), engines=[one])
    assert [line.status for line in alone.pages[0].lines] == ["flagged"] * 4 + ["accepted"]
    assert {flag.rule for line in alone.pages[0].lines for flag in line.flags} == {"ocr.single-reading"}
    assert needs_review(alone)
    both = convert(stamped(), engines=[one, two])
    assert {line.status for line in both.pages[0].lines} == {"accepted"}
    assert [[r.source for r in line.readings] for line in both.pages[0].lines] == [["ocr:one", "ocr:two"]] * 5
    assert two.calls == 1


def test_no_engine_reads_the_page_twice():
    one, two = Counting("one", [*SCAN, ON_STAMP]), Counting("two", [*SCAN, ON_STAMP])
    document = convert(stamped(), config=Config(native_crosscheck_engines=2), engines=[one, two])
    assert (one.calls, two.calls) == (1, 1) and {line.status for line in document.pages[0].lines} == {
        "accepted"
    }


def test_text_that_ocr_does_not_find_stays():
    """Such as a stamp too pale to be read. It is flagged: nothing confirmed it."""
    (page,) = convert(stamped(), engines=[Counting("one", SCAN)]).pages
    assert [line.text for line in page.lines] == [*BODY, STAMP]
    assert (page.lines[-1].source, page.lines[-1].status) == ("native", "flagged")


def test_a_stamp_that_ocr_reads_in_two_parts_is_there_once():
    parts = [at(405, 20, "Received 12 March 2026,"), at(512, 20, "archive copy 0417")]
    (page,) = convert(stamped(), engines=[Counting("one", [*SCAN, *parts])]).pages
    assert [line.text for line in page.lines] == [*BODY, STAMP] and page.lines[-1].status == "accepted"


def test_a_line_of_real_text_between_the_scanned_ones_keeps_its_place():
    pdf = cases._of_images([(cases.scan_image(BODY), cases.A4)])
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    line = cases._made(lambda page: page.drawString(72, 738, "Approved by the archive on 3 April 2026"))
    writer = PdfWriter(clone_from=PdfReader(BytesIO(pdf)))
    writer.pages[0].merge_page(PdfReader(BytesIO(line)).pages[0])
    out = BytesIO()
    writer.write(out)
    (page,) = convert(out.getvalue(), engines=[Counting("one", SCAN)]).pages
    assert [line.text for line in page.lines] == [
        BODY[0],
        "Approved by the archive on 3 April 2026",
        *BODY[1:],
    ]


@pytest.mark.parametrize(
    "found, scanned",
    [
        (SCAN, True),
        (SCAN[:2], False),  # 153 characters: a picture can seem to have as many
        ([], False),
        ([at(72, 750, "x" * 199)], False),
        ([at(72, 750, "x" * 200)], True),
        ([at(72, 750, " " * 9 + "x" * 199 + " " * 9)], False),
    ],
)
def test_it_takes_200_characters_that_the_text_layer_does_not_have(found, scanned):
    (page,) = convert(stamped(), engines=[Counting("one", [*found, ON_STAMP])]).pages
    assert (page.kind == "scanned") == scanned == ("native.partial-text-layer" in rules(page))
    if not scanned:
        assert [line.text for line in page.lines] == [STAMP]


def over_a_picture(texts, dpi: int = 200) -> bytes:
    """A page of real text over a picture that covers all of it."""
    import io

    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=cases.A4, invariant=1)
    page.drawImage(
        cases._reader(Image.new("RGB", (round(8.27 * dpi), round(11.69 * dpi)), (225, 235, 245))),
        0,
        0,
        *cases.A4,
    )
    cases._lines(page, texts, 72, 750, step=20)
    page.save()
    return out.getvalue()


def test_real_text_over_a_large_picture_is_unchanged():
    engine = Counting("one", SCAN)
    (page,) = convert(over_a_picture(BODY), engines=[engine]).pages
    assert (page.kind, rules(page)) == ("native", ["native.image-backed"])
    assert [(line.source, line.status) for line in page.lines] == [("native", "accepted")] * 4


def test_real_text_over_a_coarse_picture_takes_no_longer():
    """As on slides. Only a text layer as short as a stamp makes a page worth the larger image."""
    long, short = Counting("one", SCAN), Counting("one", SCAN)
    convert(over_a_picture(BODY, dpi=48), engines=[long])
    convert(over_a_picture(BODY[:2], dpi=48), engines=[short])
    assert long.width == pytest.approx(200 * 595.28 / 72, abs=2)
    assert short.width == pytest.approx(300 * 595.28 / 72, abs=2)


def test_text_in_the_picture_must_outweigh_the_real_text_three_times():
    """OCR finds 305 characters below the 156 of the page's own: the page stays a page of text."""
    below = [at(72, 500 - 20 * n, text) for n, text in enumerate(BODY)]
    (page,) = convert(over_a_picture(BODY[:2]), engines=[Counting("one", [*SCAN[:2], *below])]).pages
    assert (page.kind, rules(page), len(page.lines)) == ("native", ["native.image-backed"], 2)


def test_without_the_first_engine_nothing_is_known_of_the_scan():
    class Broken(FakeEngine):
        def read(self, image, languages):
            raise RuntimeError("model crashed")

    config = Config(native_crosscheck_engines=2)
    (page,) = convert(stamped(), config=config, engines=[Broken("one", []), Counting("two", SCAN)]).pages
    assert (page.kind, [line.text for line in page.lines]) == ("native", [STAMP])
    assert rules(page) == ["native.image-backed", "ocr.reader-failed"]


def test_a_coarse_scan_is_drawn_larger_with_a_stamp_as_without_one():
    """`Config.low_res_render_dpi`: a scan of few dots is read at 300 dots per inch."""
    plain, marked = Counting("one", SCAN), Counting("one", SCAN)
    convert(cases._of_images([(cases.scan_image(BODY, dpi=110), cases.A4)]), engines=[plain])
    (page,) = convert(stamped(110), engines=[marked]).pages
    assert marked.width == plain.width == pytest.approx(300 * 595.28 / 72, abs=2)
    assert page.metrics["source_dpi"] == pytest.approx(110, abs=1)


def test_trusting_the_text_layer_does_not_lose_the_body():
    trust = replace(Config(), policy=Policy(accept_native_without_crosscheck=True))
    (page,) = convert(stamped(), config=trust, engines=[Counting("one", [*SCAN, ON_STAMP])]).pages
    assert [line.text for line in page.lines] == [*BODY, STAMP] and page.lines[0].status == "flagged"


@pytest.mark.parametrize("size, turned", [(60, 0), (90, 50)])
def test_a_watermark_hides_no_line_of_the_scan(size, turned):
    """Its box, in large or turned type, holds many lines. They are lines of the page, and no readings of it."""
    import io

    from pypdf import PdfReader, PdfWriter

    def draw(page):
        page.translate(100, 560 if turned else 700)
        page.rotate(turned)
        page.setFont("Helvetica-Bold", size)
        page.drawString(0, 0, "DRAFT COPY")

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(stamped())))
    writer.pages[0].merge_page(PdfReader(io.BytesIO(cases._made(draw))).pages[0])
    out = io.BytesIO()
    writer.write(out)
    (page,) = convert(out.getvalue(), engines=[Counting("one", [*SCAN, ON_STAMP])]).pages
    assert [line.text for line in page.lines if line.source == "ocr:one"] == list(BODY)
    marks = [line for line in page.lines if line.source == "native" and line.text != STAMP]
    assert sorted("".join(line.text for line in marks).replace(" ", "")) == sorted("DRAFTCOPY")
    assert {reading.text for line in marks for reading in line.readings} == {""}
    assert page.lines[-1].text == STAMP and page.lines[-1].status == "accepted"
