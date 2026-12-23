"""What the pages of a PDF repeat, and what only looks like it: `furniture.mark`.

A line of the text that is left out is worse than a header that stays, so half of these cases are lines that
must stay. Every text is invented.
"""

import time
from dataclasses import replace

import pdf_cases as cases
import pytest
from reportlab.lib.pagesizes import A4

from ragnaroq import Config, convert, structure
from ragnaroq.furniture import mark
from ragnaroq.model import Box, Document, Engine, Line, Page, Source

# It holds the words of most headers below, for a header with words that stand nowhere else stays once.
TEXT = (
    "The {} came in with the tides, by the lights of the harbour.",
    "Its owner, {}, has paid the fees and has read the rules.",
    "It lies in the north part of the section, at the berths beside the {}.",
    "Its master is {}, who signed the register and the notices on repairs.",
)


def made(*pages, size=A4) -> bytes:
    """A PDF whose pages hold lines, each given as (points from the top of the page, text) or as (points,
    text, type size)."""

    def draw(page):
        for lines in pages:
            for top, text, *type_size in lines:
                page.setFont("Helvetica", type_size[0] if type_size else 10)
                page.drawString(56, size[1] - top, text)
            page.showPage()

    return cases._made(draw, size)


def name(number: int) -> str:
    """An invented name, another one for each number."""
    first, second, third = "BDFGKLMNPRSTVW"[number % 14], "aeiou"[number % 5], "dgklmnprst"[number // 14 % 10]
    return f"{first}{second}{third}{'aeiou'[number // 5 % 5]}n"


def text(number: int, top: float = 120, step: float = 14) -> list[tuple]:
    """The text of page `number`: four lines that no other page has."""
    return [(top + step * k, line.format(name(4 * number + k))) for k, line in enumerate(TEXT)]


def read(data: bytes, **settings) -> Document:
    return convert(data, config=replace(Config(jobs=1), **settings), engines=[])


def left_out(document: Document) -> list[tuple[int, str, str]]:
    """The page, the text and the reason of every line that is left out."""
    return [
        (line.page, line.text, line.excluded.removeprefix("furniture:"))
        for line in document.lines()
        if line.excluded
    ]


# ---- headers and footers


def test_a_line_on_three_pages_in_a_row_is_a_header():
    pages = [[*([(40, "Part 2: Berths")] if 4 <= n <= 6 else []), *text(n)] for n in range(1, 11)]
    assert left_out(read(made(*pages))) == [(n, "Part 2: Berths", "header") for n in (4, 5, 6)]


def test_two_pages_of_a_longer_document_are_not_enough():
    pages = [[*([(40, "Part 2: Berths")] if n in (4, 5) else []), *text(n)] for n in range(1, 11)]
    assert left_out(read(made(*pages))) == []


@pytest.mark.parametrize("count, on, found", [(2, (1, 2), 2), (3, (1, 2), 2), (4, (2, 3), 2), (5, (1, 2), 0)])
def test_in_a_short_document_half_of_the_pages_are_enough(count, on, found):
    pages = [[*text(n), *([(810, "Harbour Rules")] if n in on else [])] for n in range(1, count + 1)]
    assert [why for _, _, why in left_out(read(made(*pages)))] == ["footer"] * found


def test_a_line_that_comes_back_on_scattered_pages_is_text():
    pages = [[*([(60, "Agreement.")] if n in (2, 9, 17) else []), *text(n)] for n in range(1, 21)]
    assert left_out(read(made(*pages))) == []


def test_a_line_that_every_page_repeats_in_its_middle_is_text():
    pages = [[*text(n), (400, "The owner signs here.")] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


def test_a_line_that_repeats_at_changing_heights_is_text():
    pages = [[(30 + 9 * n, "Not used."), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


def test_a_header_that_names_the_chapter_is_found_beside_one_that_does_not():
    """A book: its title on the left pages, on the right ones the chapter's, which only two pages have."""
    chapters = {1: "On berths", 3: "On berths", 5: "On fees", 7: "On fees", 9: "On repairs", 11: "On repairs"}
    pages = [[(40, chapters.get(n, "The Harbour Rules")), *text(n)] for n in range(1, 13)]
    assert len(left_out(read(made(*pages)))) == 12


def test_a_header_of_which_only_the_end_changes_is_found():
    names = ("Berths", "Fees", "Repairs", "Notices", "Tides", "Lights")
    pages = [[(40, f"Rules of the harbour: {name}"), *text(n)] for n, name in enumerate(names, 1)]
    assert len(left_out(read(made(*pages)))) == 6


def test_what_differs_in_the_same_sentence_of_every_page_is_text():
    """Letters or certificates made from one text, a page for each person."""
    pages = [
        [(60, f"This paper is given to {name(n)}, who may enter the port."), *text(n)] for n in range(1, 7)
    ]
    assert left_out(read(made(*pages))) == []


def test_lines_at_one_height_that_share_little_are_text():
    names = ("Berths and their owners", "Fees and what they pay for", "Repairs to the quay", "Notices")
    pages = [[(60, name), *text(n)] for n, name in enumerate(names, 1)]
    assert left_out(read(made(*pages))) == []


def test_first_lines_of_the_text_that_begin_alike_are_text():
    ends = ("keep the quay clean", "pay the fee", "insure the vessel", "sign the register")
    first = [f"The owner of a vessel shall at all times {end} and shall not" for end in ends]
    pages = [[(60, line), *text(n, top=72, step=12)] for n, line in enumerate(first, 1)]
    assert left_out(read(made(*pages))) == []


# ---- what only looks like a header


def test_slide_titles_that_come_back_are_text():
    titles = ("Aims", "Results", "Results", "Results", "Fees", "Berths", "Notices", "Thanks")
    pages = [[(60, title, 28), (150, cases.LEFT[n % 6], 18)] for n, title in enumerate(titles)]
    assert left_out(read(made(*pages))) == []


def test_a_large_line_on_every_page_is_a_header_after_the_first():
    pages = [[(50, "HARBOUR COUNCIL", 18), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == [(n, "HARBOUR COUNCIL", "header") for n in range(2, 7)]


@pytest.mark.parametrize("name", ["Schedule {}", "Question {}", "ARTICLE {}.", "Table {} (continued)"])
def test_numbered_headings_at_the_top_of_their_pages_are_text(name):
    pages = [[(60, name.format(n)), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


@pytest.mark.parametrize("name", ["Invoice No. {}", "Harbour Council, receipt no {}", "Harbour Council #{}"])
def test_the_number_of_a_paper_is_text(name):
    pages = [[(40, name.format(4710 + n)), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


def test_a_number_that_stands_nowhere_else_stays_once():
    """Statements of three accounts in one file: each keeps the first of its headers."""
    accounts = (471_100, 471_100, 471_100, 530_212, 530_212, 611_934)
    pages = [[(40, f"Statement of the account {number}"), *text(n)] for n, number in enumerate(accounts, 1)]
    assert [page for page, _, _ in left_out(read(made(*pages)))] == [2, 3, 5]


def test_a_date_that_changes_is_text():
    pages = [
        [(40, f"Minutes of the council, {day} March 2026"), *text(n)]
        for n, day in enumerate((3, 9, 17, 24), 1)
    ]
    assert left_out(read(made(*pages))) == []


def test_a_header_with_the_number_of_a_section_of_its_page_is_left_out():
    pages = [
        [
            (40, f"Rules of the harbour, section 200.{300 + 7 * n}"),
            *text(n),
            (200, f"200.{300 + 7 * n} Berths."),
        ]
        for n in range(1, 7)
    ]
    assert len(left_out(read(made(*pages)))) == 6


def test_the_first_row_of_a_table_without_rules_is_text():
    rows = [(74 + 12 * k, f"Berth {k}      {k * 11}      {k * 97}") for k in range(1, 40)]
    pages = [[(30, "Harbour Rules"), (74, "Berth      Length      Fee"), *rows] for _ in range(4)]
    assert {text for _, text, _ in left_out(read(made(*pages)))} == {"Harbour Rules"}


def test_a_first_line_with_only_the_next_line_of_its_text_after_it_is_text():
    pages = [[(60, "The owner of a vessel shall"), (72, f"pay the fee of {name(n)}.")] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


def test_a_title_with_the_words_of_the_header_is_text():
    pages = [
        [(70, "Rules of the harbour"), *text(1)],
        *([(40, "Rules of the Harbour"), *text(n)] for n in (2, 3, 4)),
    ]
    assert left_out(read(made(*pages))) == [(n, "Rules of the Harbour", "header") for n in (2, 3, 4)]


def test_a_letterhead_stays_on_the_first_page():
    head = [(30, "Harbour Council"), (42, "12 Quay Street, Port Example")]
    document = read(made(*[[*head, *text(n)] for n in range(1, 4)]))
    assert [page for page, _, _ in left_out(document)] == [2, 2, 3, 3]


def test_a_number_that_only_the_header_has_stays_on_the_first_page():
    document = read(made(*[[(30, f"Case 20-01234, page {n} of 4"), *text(n)] for n in range(1, 5)]))
    assert [page for page, _, _ in left_out(document)] == [2, 3, 4]


def test_a_header_whose_words_stand_nowhere_else_stays_once():
    """The name of a paper, and what it is filed under, are often in its header only."""
    head, foot = (40, "SOP-12 Cleaning of vessels"), (810, "Kept by the port office")
    document = read(made(*[[head, *text(n), foot] for n in range(1, 5)]))
    assert left_out(document) == [
        (1, foot[1], "footer"),
        *(found for n in (2, 3) for found in ((n, head[1], "header"), (n, foot[1], "footer"))),
        (4, head[1], "header"),
    ]


def test_a_header_that_stays_once_is_no_heading():
    """It says nothing of the text below it, and would name every chunk of the document."""
    pages = [[(40, "EXHIBIT 10-B", 12), *text(n)] for n in range(1, 4)]
    pages[0][1:1] = [(90, "Rules of the harbour", 16)]
    document = read(made(*pages))
    assert [page for page, _, _ in left_out(document)] == [2, 3]
    assert [line.text for line in document.lines() if line.role == "heading"] == ["Rules of the harbour"]
    assert document.title == "Rules of the harbour"


@pytest.mark.parametrize("said", ["Cleaning the vessels, SOP-12", "SOP-12: CLEANING (of vessels)"])
def test_a_header_whose_words_the_text_has_stays_nowhere(said):
    pages = [[(40, f"SOP-12 Cleaning of vessels, page {n} of 4"), *text(n)] for n in range(1, 5)]
    pages[2].append((300, said))
    assert [page for page, _, _ in left_out(read(made(*pages)))] == [1, 2, 3, 4]


# ---- the number of the page


@pytest.mark.parametrize(
    "form",
    [
        "{}",
        "- {} -",
        "– {} –",
        "[{}]",
        "Page {}",
        "Page {} of 6",
        "{} of 6",
        "{}/6",
        "Page | {}",
        "{} | P a g e",
        "p. {}",
        "A-{}",
    ],
)
def test_the_number_of_the_page_is_left_out(form):
    pages = [[*text(n), (800, form.format(n))] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == [(n, form.format(n), "page-number") for n in range(1, 7)]


def test_roman_page_numbers_are_left_out():
    numbers = ("i", "ii", "iii", "iv", "1", "2", "3")
    pages = [[*text(n), (800, number)] for n, number in enumerate(numbers, 1)]
    assert [text for _, text, _ in left_out(read(made(*pages)))] == list(numbers)


def test_page_numbers_that_change_sides_and_start_late_are_left_out():
    pages = [[*text(n), *([(800, str(n + 14))] if n != 1 else [])] for n in range(1, 7)]
    assert [text for _, text, _ in left_out(read(made(*pages)))] == ["16", "17", "18", "19", "20"]


@pytest.mark.parametrize("numbers", [("2024", "1998", "2026"), ("12", "940", "7"), ("5", "5", "5")])
def test_a_number_that_does_not_go_up_with_the_pages_is_text(numbers):
    pages = [[*text(n, top=700, step=24), (800, number)] for n, number in enumerate(numbers, 1)]
    document = read(made(*pages))
    assert left_out(document) == []


@pytest.mark.parametrize("last", ["2026", "1250", "c", "12"])
def test_a_number_at_the_end_of_a_single_page_is_text(last):
    assert left_out(read(made([*text(1), (800, last)]))) == []


@pytest.mark.parametrize("last", ["1", "Page 1", "Page 1 of 1", "- 3 -"])
def test_the_page_number_of_a_single_page_is_left_out(last):
    assert left_out(read(made([*text(1), (800, last)]))) == [(1, last, "page-number")]


def test_the_number_that_only_the_last_page_has_is_left_out():
    """An IRS notice: only its last page has a number, which is that of the page."""
    pages = [[*([(50, "6")] if n == 6 else []), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == [(6, "6", "page-number")]
    pages = [[*([(50, "7")] if n == 6 else []), *text(n)] for n in range(1, 7)]
    assert left_out(read(made(*pages))) == []


def test_the_number_of_a_heading_that_stands_beside_it_is_text():
    """ "1", a wide space and "Introduction": two lines at one height, when the page is read in blocks."""
    document = read(made([(50, "1"), (64, "Introduction"), *text(1)], text(2)))
    number, heading = document.pages[0].lines[:2]
    heading.box = Box(x0=200, x1=260, top=number.box.top, bottom=number.box.bottom)
    mark(document, Config())
    assert left_out(document) == []


def test_a_number_above_text_is_text():
    pages = [[*text(n), (780, str(n)), (800, f"{name(n)} and {name(n + 40)} lie there")] for n in range(1, 5)]
    assert left_out(read(made(*pages))) == []


def test_a_page_number_under_a_short_text_is_left_out_with_the_footer_below_it():
    """Filings made into PDFs: the text ends wherever its page did, and the converter adds a line of its own."""
    source = "Source: HARBOUR COUNCIL, S-1, 2/11/2020"
    pages = [[*text(n), (250 + 9 * n, str(n + 11)), (800, source)] for n in range(1, 5)]
    found = left_out(read(made(*pages)))
    assert [text for _, text, why in found if why == "page-number"] == ["12", "13", "14", "15"]
    assert [page for page, _, why in found if why == "footer"] == [1, 2, 3]  # the last page keeps the date


def test_a_header_below_a_wide_margin_is_found():
    """The Code of Federal Regulations: pages of a smaller book, printed in the middle of a larger sheet."""
    pages = [
        [(165, "The Harbour Rules" if n % 2 else "Notices on repairs"), *text(n, top=190), (720, str(n))]
        for n in range(1, 9)
    ]
    assert len(left_out(read(made(*pages)))) == 16


# ---- scans


def scanned(*pages) -> Document:
    """A document of scanned pages, each a list of (points from the top, text) as an engine read them."""
    made_pages = []
    for number, lines in enumerate(pages, 1):
        page = Page(number=number, width=595, height=842, kind="scanned")
        for order, (top, words) in enumerate(lines):
            page.lines.append(
                Line(
                    id=f"p{number}-l{order + 1}",
                    page=number,
                    order=order,
                    box=Box(x0=56, top=top, x1=56 + 5 * len(words), bottom=top + 10),
                    raw=words,
                    text=words,
                    source="ocr:tesseract",
                )
            )
        made_pages.append(page)
    return Document(
        source=Source(sha256="0", bytes=1, filename="scan.pdf", pages=len(pages)),
        engine=Engine(name="t", version="0", policy_version="0", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=made_pages,
    )


def test_a_header_that_ocr_misread_is_found():
    headers = (
        "The Harbour Rules 2026",
        "The Harbonr Rules 2026",
        "The Harbour Rules 2026",
        "The Harbour Ru1es 2026",
    )
    document = scanned(*[[(30 + 2 * n, header), *text(n)] for n, header in enumerate(headers, 1)])
    mark(document, Config())
    assert [words for _, words, _ in left_out(document)] == list(headers)


def test_a_misread_header_with_a_text_layer_is_not_forgiven():
    headers = ("The Harbour Rules 2026", "The Harbonr Rules 2026", "The Harbour Ru1es 2026")
    pages = [[(40, header), *text(n)] for n, header in enumerate(headers, 1)]
    assert left_out(read(made(*pages))) == []


def test_other_words_on_a_scan_are_not_a_misreading():
    names = ("Berths", "Tides", "Fees", "Lights", "Repairs")
    document = scanned(*[[(30, f"On {name}"), *text(n)] for n, name in enumerate(names, 1)])
    mark(document, Config())
    assert left_out(document) == []


# ---- the setting, the flag, and marking again


HEADED = made(*[[(40, "The Harbour Rules"), *text(n), (800, str(n))] for n in range(1, 5)])


def test_the_document_says_how_many_lines_were_left_out():
    document = read(HEADED)
    (flag,) = [flag for flag in document.flags if flag.rule == "pdf.headers-footers"]
    assert flag.severity == "review" and "8 lines" in flag.message
    assert document.summary["excluded"] == 8
    assert [flag.rule for flag in read(made(text(1), text(2))).flags] == []


def test_keep_furniture_leaves_every_line_in():
    document = read(HEADED, drop_furniture=False)
    assert left_out(document) == [] and document.flags == []


def test_marking_twice_gives_the_same():
    document = read(HEADED)
    first = document.model_dump()
    mark(document, Config())
    assert document.model_dump() == first
    mark(document, Config(drop_furniture=False))
    assert left_out(document) == [] and document.flags == []


def test_a_line_left_out_keeps_its_place_and_its_text():
    before, after = read(HEADED, drop_furniture=False), read(HEADED)
    assert [(line.id, line.raw, line.text, line.box, line.anchor) for line in before.lines()] == [
        (line.id, line.raw, line.text, line.box, line.anchor) for line in after.lines()
    ]


def test_only_a_pdf_is_marked():
    document = read(HEADED, drop_furniture=False)
    document.source.format = "docx"
    mark(document, Config())
    assert left_out(document) == []


# ---- what the marks do to the structure


def test_a_left_out_line_is_no_heading_and_does_not_count_in_the_size_of_the_text():
    header = "The Harbour Rules, as agreed by the council of the port and the owners of its vessels"
    pages = [
        [(40, header, 14), (120, f"On the {name(n)}", 11), (140, "It pays.", 8), (152, "It leaves.", 8)]
        for n in range(1, 7)
    ]
    document = read(made(*pages))
    assert [page for page, _, _ in left_out(document)] == [2, 3, 4, 5, 6]
    headings = [line.text for line in document.lines() if line.role == "heading"]
    assert headings == [header, *(f"On the {name(n)}" for n in range(1, 7))]


def test_a_left_out_line_between_two_lines_of_a_paragraph_does_not_cut_it():
    def page(number: int) -> Page:
        lines = ("The clerk writes to every", "PROD WITH RULES", "owner of a vessel, and")
        return Page(
            number=number,
            width=595,
            height=842,
            kind="native",
            lines=[
                Line(
                    id=f"p{number}-l{order}",
                    page=number,
                    order=order,
                    box=Box(x0=56, top=780 + 12 * order, x1=200, bottom=790 + 12 * order),
                    raw=words if order == 1 else f"{words} {number}",
                    text=words if order == 1 else f"{words} {number}",
                    source="native",
                    excluded="furniture:footer" if order == 1 else None,
                )
                for order, words in enumerate(lines)
            ],
        )

    document = scanned([])
    document.pages = [page(1)]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(structure.furniture, "mark", lambda document, config: set())
        structure.apply(document, Config())
    first, _, last = document.pages[0].lines
    assert first.paragraph == last.paragraph


# ---- size


@pytest.mark.parametrize("kind", ["one form", "forms", "one page", "alike"])
def test_marking_takes_time_in_line_with_the_pages(kind):
    """A file is not chosen by us: many lines in the bands of every page, or on one page, cost no more each."""

    def document(pages: int, lines: int) -> Document:
        def words(page: int, k: int) -> str:
            return {
                "one form": "Harbour Rules",
                "forms": f"Harbour {'abcdefghij'[page % 10]}{'klmnopqrst'[k % 10]} {page * k}",
                "one page": f"{k}",
                "alike": f"Rules of the harbour {'x' * (k % 7)}{page}",
            }[kind]

        return scanned(*[[(20 + k * 60 / lines, words(p, k)) for k in range(lines)] for p in range(pages)])

    def seconds(pages: int, lines: int) -> float:
        found, times = document(pages, lines), []
        for _ in range(3):  # the fastest of three: other programs run as well
            start = time.perf_counter()
            mark(found, Config())
            times.append(time.perf_counter() - start)
        return min(times)

    small, large = ((1, 4_000), (1, 32_000)) if kind == "one page" else ((40, 50), (320, 50))
    assert seconds(*large) < 24 * max(seconds(*small), 0.01)


# ---- forms


def typed(*pages: list[tuple]) -> Document:
    """Pages of text, given as for `made`, with form values among them: (points from the top, text, "typed")."""
    document = Document(
        source=Source(sha256="0", bytes=1, filename="form.pdf", pages=len(pages), format="pdf"),
        engine=Engine(name="t", version="0", policy_version="0", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[Page(number=n, width=595, height=842, kind="native") for n in range(1, len(pages) + 1)],
    )
    for page, lines in zip(document.pages, pages, strict=True):
        for order, (top, words, *kind) in enumerate(lines):
            page.lines.append(
                Line(
                    id=f"p{page.number}-l{order + 1}",
                    page=page.number,
                    order=order,
                    box=Box(x0=56, top=top, x1=56 + 5 * len(words), bottom=top + 10),
                    raw=words,
                    text=words,
                    source="pdf-form" if kind else "native",
                    font_size=None if kind else 10.0,
                )
            )
    mark(document, Config())
    return document


@pytest.mark.parametrize("entry", ["Nora Quayle", "17"])
def test_what_is_typed_into_a_form_is_never_left_out(entry):
    """A form asks for the same name at the top of every page, and that is still what somebody entered."""
    heading = "Register of berths"
    pages = [[(30, heading), (44, entry, "typed"), *text(n), (800, entry, "typed")] for n in range(1, 7)]
    assert left_out(typed(*pages)) == [(n, heading, "header") for n in range(1, 7)]


def test_a_number_typed_at_the_foot_of_a_page_is_no_page_number():
    pages = [[*text(n), (800, str(n), "typed")] for n in range(1, 7)]
    assert left_out(typed(*pages)) == []
