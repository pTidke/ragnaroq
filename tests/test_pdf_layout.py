"""How PDFs with the layouts of real documents should read (the files are made by `pdf_cases.py`).

A case that does not read as it should yet is `later(...)`: it must fail, and names the package of
`docs/superpowers/plans/2026-12-10-audit-plan-of-action.md` that will fix it. The fix makes the test pass,
strict mode then reports that as a failure, and the marker is removed. So no fix goes unnoticed and no
marker outlives its fix.
"""

import io
import re
import shutil
from dataclasses import replace

import pdf_cases as cases
import pdfplumber
import pypdfium2
import pytest

from ragnaroq import Config, convert, native, structure
from ragnaroq.config import Policy
from ragnaroq.export.chunks import to_chunks
from ragnaroq.ocr.tesseract import TesseractCli
from ragnaroq.policy import needs_review

TRUST = replace(Config(), policy=Policy(accept_native_without_crosscheck=True))

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")


def later(package: str):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"package {package}")


def read(pdf: bytes, *engines, config: Config = TRUST):
    return convert(pdf, config=config, engines=list(engines))


def body(document) -> list[str]:
    """The lines that go into the exports, in order."""
    return [line.text for page in document.pages for line in page.lines if not line.excluded]


def chunk_texts(document) -> list[str]:
    return [chunk["text"] for chunk in to_chunks(document, TRUST)]


def words_read(document, texts) -> float:
    """The share of the words of `texts` that the document has."""
    said = re.findall(r"\w+", " ".join(body(document)).lower())
    wanted = re.findall(r"\w+", " ".join(texts).lower())
    return sum(word in said for word in wanted) / len(wanted)


def flags(document) -> set[str]:
    page_flags = {flag.rule for page in document.pages for flag in page.flags}
    return page_flags | {flag.rule for flag in document.flags}


# ---- columns


@pytest.mark.parametrize("kind", ["aligned", "offset", "wide_gutter"])
def test_two_columns_read_one_after_the_other(kind):
    assert body(read(cases.two_columns(kind))) == [*cases.LEFT, *cases.RIGHT]


@pytest.mark.parametrize("kind", ["aligned", "offset", "wide_gutter"])
def test_two_columns_are_not_a_table(kind):
    assert [page.tables for page in read(cases.two_columns(kind)).pages] == [[]]


def test_two_columns_above_a_table_read_in_order_and_the_table_is_one():
    document = read(cases.two_columns_with_table())
    assert [table.rows for table in document.pages[0].tables] == [3]
    assert body(document)[:12] == [*cases.LEFT, *cases.RIGHT]


def test_a_sidebar_is_not_woven_into_the_body():
    assert body(read(cases.sidebar())) == [*cases.LEFT, *cases.NOTES]


# ---- what repeats on every page


@pytest.mark.parametrize(
    "kind, stay",
    [
        ("same", []),  # the title of the first page has its words
        ("odd_even", ["Issued by the Harbour Council"]),
        ("chapter_titles", [f"Harbour Rules 2026: {name}" for name in cases.CHAPTERS]),
    ],
)
def test_running_headers_and_page_numbers_are_left_out_of_the_chunks(kind, stay):
    """All but the first one that says what no other line does. No heading says the names of the chapters."""
    document = read(cases.running_headers(kind))
    text = " ".join(chunk_texts(document))
    assert not re.search(r"Page \d of 4", text)
    assert text.count("Harbour Rules 2026") + text.count("Issued by the Harbour Council") == len(stay)
    assert all(text.count(header) == 1 for header in stay)
    left_out = [line.excluded for page in document.pages for line in page.lines if line.excluded]
    assert len(left_out) == 8 - len(stay) and all(why.startswith("furniture:") for why in left_out)


def test_a_paragraph_goes_on_over_a_page_break():
    text = " ".join(chunk_texts(read(cases.running_headers("same"))))
    assert text.count("keeps a register of every vessel that enters") == 3


def test_a_title_that_stands_on_one_page_is_kept():
    assert cases.TITLE in body(read(cases.running_headers("same")))


def test_a_slide_deck_saved_as_a_pdf_keeps_every_title():
    assert [line for line in body(read(cases.slides())) if line in cases.CHAPTERS] == list(cases.CHAPTERS)


# ---- words and marks


def test_a_word_broken_at_the_end_of_a_line_is_whole_in_the_chunk():
    text = " ".join(chunk_texts(read(cases.hyphenated())))
    assert "personal information about" in text and "The reconciliation of" in text
    assert "well-known duty" in text and "Non-refundable fees" in text


def test_a_footnote_mark_is_not_part_of_the_number():
    (page,) = read(cases.superscripts()).pages
    lines = page.lines
    assert [line.text for line in lines[:2]] == [
        "The fee was last changed in 2024⁴ by the council.",
        "It is now 1,250³ for each berth.",
    ]
    assert {line.status for line in lines[:2]} == {"accepted"}
    assert [line.text for line in lines[2:]] == [
        "3 Set by the council in 2025.",
        "4 At its meeting in March.",
    ]
    (flag,) = page.flags
    assert (flag.rule, flag.severity) == ("text.superscript", "review") and "2 raised digits" in flag.message


def test_a_footnote_mark_sends_no_document_to_a_person():
    document = read(cases.superscripts())
    assert not needs_review(document)


def test_a_footnote_mark_is_not_part_of_the_number_in_a_table():
    (page,) = read(cases.marked_amounts()).pages
    ruled, spaced = page.tables
    rows = [[cell.text for cell in ruled.cells if cell.row == row] for row in range(3)]
    assert rows == [["Basin", "Fee", "Depth"], ["North", "1,250³", "6 m"], ["South", "18", "4 m"]]
    assert [cell.text for cell in spaced.cells if cell.column == 1] == [
        "Fee²",
        "1,250",
        "940²",
        "1,610",
        "720",
    ]
    assert "North 1,250³ 6 m" in [line.text for line in page.lines]


def test_a_page_without_footnote_marks_says_nothing_of_them():
    assert read(cases.borderless_table()).pages[0].flags == []


# ---- headings


def headings_of(document) -> list[tuple[str, int]]:
    structure.levels(document)
    return [
        (line.text, line.level) for page in document.pages for line in page.lines if line.role == "heading"
    ]


@pytest.mark.parametrize(
    "kind, found",
    [
        pytest.param("bold_sentence", []),
        pytest.param("pull_quote", []),
        pytest.param("capitals", [*cases.CAPITALS]),
        pytest.param("numbered", [*cases.NUMBERED]),
    ],
)
def test_which_lines_are_headings(kind, found):
    assert [text for text, _ in headings_of(read(cases.headings(kind)))] == found


def test_a_numbered_heading_takes_its_level_from_its_number():
    levels = [level for _, level in headings_of(read(cases.headings("numbered")))]
    assert len(levels) == 3 and levels[0] == levels[1] == levels[2] - 1


# ---- a text layer that is not what the page shows


class Failing:
    """An OCR engine that cannot read any page."""

    name = "failing"

    def version(self) -> str:
        return "1"

    def read(self, image, languages):
        raise RuntimeError("no")


@pytest.mark.parametrize("engines", [pytest.param([], id="none"), pytest.param([Failing()], id="failing")])
def test_a_wrong_text_layer_is_flagged_when_no_ocr_read_the_page(engines):
    lines = read(cases.wrong_character_map(), *engines).pages[0].lines
    assert all("native.text-implausible" in {flag.rule for flag in line.flags} for line in lines)


@needs_tesseract
def test_trust_native_with_an_engine_still_cross_checks():
    lines = read(cases.wrong_character_map(), TesseractCli()).pages[0].lines
    assert len(lines) == 6 and {line.status for line in lines} == {"flagged"}


# ---- scans


@needs_tesseract
def test_a_scan_with_one_line_of_real_text_is_read_as_a_scan():
    document = read(cases.stamped_scan(), TesseractCli())
    assert words_read(document, cases.LEFT) > 0.95
    assert sum("archive copy 0417" in line for line in body(document)) == 1


@later("R1")
@needs_tesseract
@pytest.mark.parametrize("name", ["sideways_scan", "upside_down_scan"])
def test_a_scan_that_lay_the_wrong_way_is_read(name):
    assert words_read(read(getattr(cases, name)(), TesseractCli()), cases.LEFT) > 0.95


@needs_tesseract
@pytest.mark.parametrize("degrees", [3, pytest.param(7, marks=later("R1"))])
def test_a_scan_that_went_in_at_an_angle_is_read(degrees):
    assert words_read(read(cases.skewed_scan(degrees), TesseractCli()), cases.LEFT) > 0.95


# ---- large pages


@needs_tesseract
def test_a_poster_is_read_and_cross_checked():
    document = read(cases.a0_page(), TesseractCli())
    assert body(document) == [*cases.LEFT, *cases.FULL]
    assert "render.reduced" in flags(document)
    assert all(line.readings[0].source == "ocr:tesseract" for line in document.pages[0].lines)
    assert document.summary["accepted"] == len(document.pages[0].lines)  # and the readings agree


@needs_tesseract
@pytest.mark.parametrize(("dpi", "drawn"), [(100, 287), (200, 200)])
def test_a_large_scan_is_read(dpi, drawn):
    document = read(cases.a3_scan(dpi), TesseractCli())
    assert document.pages[0].kind == "scanned" and words_read(document, cases.LEFT) > 0.95
    assert document.pages[0].metrics["render_dpi"] == drawn
    assert flags(document) == ({"render.reduced"} if drawn != 200 else set())


@needs_tesseract
def test_a_page_too_large_to_draw_keeps_its_text_layer():
    document = read(cases.huge_page("text"), TesseractCli())
    assert body(document) == [*cases.LEFT] and "render.too-large" in flags(document)
    assert not any(line.readings for line in document.pages[0].lines)


@needs_tesseract
def test_a_scan_too_large_to_draw_says_so():
    page = read(cases.huge_page("scan"), TesseractCli()).pages[0]
    (flag,) = [flag for flag in page.flags if flag.severity == "blocking"]
    assert flag.rule == "render.too-large"
    assert "200 × 200 inches" in flag.message and "16,000,000" in flag.message


# ---- forms and tables


def test_the_values_typed_into_a_form_follow_their_labels():
    assert body(read(cases.filled_form())) == [
        "Name of the vessel",
        "Grey Heron",
        "Length in metres",
        "11.4",
        "Insured",
        "☑",
    ]


def test_a_table_without_ruled_lines_is_a_table():
    (page,) = read(cases.borderless_table()).pages
    (table,) = page.tables
    assert (table.id, table.rows, table.columns, table.borderless) == ("p1-t1", 5, 3, True)
    assert [[cell.text for cell in table.cells if cell.row == row] for row in range(5)] == cases.FEES
    assert {flag.rule for flag in table.flags} == {"table.structure-unverified", "table.borderless"}
    assert {(line.role, line.table_id, line.status) for line in page.lines} == {("table", "p1-t1", "flagged")}


def table_rows(document) -> list[list[list[str]]]:
    found = []
    for table in (table for page in document.pages for table in page.tables):
        rows = [["" for _ in range(table.columns)] for _ in range(table.rows)]
        for cell in table.cells:
            rows[cell.row][cell.column] = cell.text or ""
        found.append(rows)
    return found


GASES = [["Gas", "2021", "2022"], ["CO", "12", "11"], ["Soot", "3", "4"], ["PM", "410", "395"]]


def drawn(rows, step=16, before=lambda page: None):
    def draw(page):
        before(page)
        page.setFont("Helvetica", 10)
        for n, row in enumerate(rows):
            for x, cell in zip((60, 200, 300, 400), row, strict=False):
                page.drawString(x, 760 - step * n, cell)

    return draw


def test_what_hangs_below_a_line_of_a_table_is_in_its_cell():
    def small(page):
        page.setFont("Helvetica", 6.5)
        page.drawString(74.5, 760 - 16 - 3, "2")
        page.drawString(75, 760 - 48 - 3, "10")

    document = read(cases._made(drawn(GASES, before=small)))
    rows = [GASES[0], ["CO2", *GASES[1][1:]], GASES[2], ["PM10", *GASES[3][1:]]]
    assert table_rows(document) == [rows]
    assert "| PM10 | 410 | 395 |" in chunk_texts(document)[0]


def test_a_line_that_is_in_no_cell_of_a_table_stays_in_the_text():
    """Such as one set upright beside the numbers: it stands in the box of the table."""

    def upright(page):
        page.saveState()
        page.translate(260, 722)
        page.rotate(90)
        page.setFont("Helvetica", 7)
        page.drawString(0, 0, "in tonnes")
        page.restoreState()

    document = read(cases._made(drawn(GASES, before=upright)))
    assert table_rows(document) == [GASES]
    (line,) = [line for line in document.lines() if "tonnes" in line.text or "sennot" in line.text]
    assert line.role != "table" and line.table_id is None
    assert any(line.text in text for text in chunk_texts(document))


def test_rows_on_grey_fields_are_in_the_chunks():
    """The fields of a row are a ruled table, which stands between the rows of one without lines."""
    rows = [
        ["Port", "2021", "2022", "2023"],
        *([port, "10", "20", "30"] for port in ("North", "South", "East")),
    ]

    def fields(page):
        page.setFillGray(0.9)
        for n in (1, 3):
            for x, width in ((55, 140), (195, 100), (295, 100), (395, 100)):
                page.rect(x, 760 - 14 * n - 4, width, 14, stroke=0, fill=1)
        page.setFillGray(0)

    text = " ".join(chunk_texts(read(cases._made(drawn(rows, 14, fields)))))
    assert text.index("Port") < text.index("North") < text.index("South") < text.index("East")


def test_a_ruled_table_is_not_said_to_be_without_lines():
    (table,) = read(cases.two_columns_with_table()).pages[0].tables
    assert not table.borderless and {flag.rule for flag in table.flags} == {"table.structure-unverified"}


def test_a_table_without_ruled_lines_is_not_read_column_by_column():
    assert body(read(cases.borderless_table())) == [" ".join(row) for row in cases.FEES]


@pytest.mark.parametrize("repeat_header", [True, False])
def test_a_table_over_two_pages_is_one_table(repeat_header):
    chunks = to_chunks(read(cases.table_over_two_pages(repeat_header)), TRUST)
    summaries = [chunk["text"] for chunk in chunks if chunk["metadata"]["kind"] == "summary"]
    assert len(summaries) == 1 and "40 rows; columns Vessel, Length, Fee; " in summaries[0]


# ---- what stands off the page


@pytest.mark.parametrize("x, y", [(640, 400), (-90, 400), (56, 900), (56, -40)])
def test_a_line_off_the_page_has_a_box_of_no_size_on_its_edge(x, y):
    """A printer's note beside the page. The other lines are read as if it were not there."""

    def draw(page):
        for k, line in enumerate(cases.LEFT):
            page.drawString(56, 700 - 14 * k, line)
        page.drawString(x, y, "Proof 3")

    document = read(cases._made(draw))
    (page,) = document.pages
    assert set(cases.LEFT) <= set(body(document))
    assert "geometry.out-of-bounds" in {flag.rule for flag in page.flags}
    for line in page.lines:
        assert (
            0 <= line.box.x0 <= line.box.x1 <= page.width
            and 0 <= line.box.top <= line.box.bottom <= page.height
        )


# ---- the generators


@pytest.mark.parametrize("name", ["two_columns", "wrong_character_map", "stamped_scan", "filled_form"])
def test_a_case_is_the_same_file_every_time(name):
    assert getattr(cases, name)() == getattr(cases, name)()


# ---- the part of the sheet that is shown


@pytest.mark.parametrize("inherited", [False, True], ids=["own", "inherited"])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_all_that_a_cropped_page_shows_is_read_where_it_is_shown(rotation, inherited):
    """The crop differs on all four sides, so it is another one when it is not turned with the page."""
    shown = {"northern harbour": (60, 800), "east": (500, 770), "11.4": (110, 607), "3.2": (210, 607)}
    hidden = {"south": (60, 60), "far": (570, 700), "west": (5, 700), "top": (300, 834)}
    words = [(x, y, text) for text, (x, y) in {**shown, **hidden}.items()]
    grid = [(100, y, 300, y) for y in (580, 600, 620)] + [(x, 580, x, 620) for x in (100, 200, 300)]
    page = cases.with_fields(cases.words_at(*words, rules=grid), [cases.text_field("Grey Heron", 300, 400)])
    pdf = cases.cropped(page, (40, 100, 560, 830), rotation, inherited=inherited)
    said = read(pdf).pages[0]
    assert {char for line in said.lines for char in line.text} == set(
        "northern harbour east 11.4 3.2 Grey Heron"
    )
    assert [flag.message[:17] for flag in said.flags] == ["15 characters lie"]

    drawing = pypdfium2.PdfDocument(pdf)[0]
    assert (said.width, said.height) == pytest.approx(drawing.get_size(), abs=0.01)
    seen = drawing.render(scale=2).to_pil().convert("L")
    with pdfplumber.open(io.BytesIO(pdf)) as opened:
        drawn = native.render(native.visible(opened.pages[0])[0], 144, 10**8).convert("L")
    assert drawn.size == seen.size
    (table,) = said.tables
    for box in [*(line.box for line in said.lines if line.source == "native"), table.box]:
        place = [round(2 * v) for v in (box.x0, box.top, box.x1, box.bottom)]
        assert seen.crop(place).getextrema()[0] < 128 and drawn.crop(place).getextrema()[0] < 128
    (field,) = [line.box for line in said.lines if line.source == "pdf-form"]
    turned = {
        0: (260, 410, 460, 430),
        90: (300, 260, 320, 460),
        180: (60, 300, 260, 320),
        270: (410, 60, 430, 260),
    }
    assert (field.x0, field.top, field.x1, field.bottom) == pytest.approx(turned[rotation], abs=0.01)


@pytest.mark.parametrize(
    ("sheet", "crop", "size", "x0"),
    [
        ((0, 0, 595, 842), (-50, 400, 900, 2000), (595, 442), 56),  # cut to the sheet
        ((0, 0, 595, 842), (595, 842, 0, 400), (595, 442), 56),  # any two corners
        ((595, 842, 0, 0), (0, 400, 595, 842), (595, 442), 56),
        ((-10, -20, 595, 842), (20, 400, 595, 842), (575, 442), 36),
        ((0, 0, 595, 842), (0, 0, 0, 0), (595, 842), 56),
    ],
    ids=["larger", "turned-round", "sheet-turned-round", "sheet-not-from-zero", "no-size"],
)
def test_the_part_that_is_shown_lies_on_the_sheet(sheet, crop, size, x0):
    line = "The register of the harbour office"
    page = read(cases.cropped(cases.labels(line), crop, sheet=sheet)).pages[0]
    assert [found.text for found in page.lines] == [line] and (page.width, page.height) == size
    assert page.lines[0].box.x0 == pytest.approx(x0, abs=1)
