"""Which lines of a PDF are headings (`headings.mark`), the paragraphs and the title that come of it
(`structure.apply`), and their levels (`structure.levels`). The pages are built line by line."""

import time
from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from ragnaroq import native, structure
from ragnaroq.config import Config
from ragnaroq.model import Box, Document, Engine, Line, Page, Source, Table
from ragnaroq.pipeline import convert
from ragnaroq.semantic.paragraphs import paragraphs

STEP = 12.0  # from one line of the text to the next, for lines that are 10 points high

TEXT = [
    "The harbour master keeps a list of every vessel that enters the basin",
    "and of the berth it was given. A fee is due on the first day of a month.",
]


def line(text: str, **look) -> dict:
    return {"text": text, "size": 10.0, "gap": 0.0, "x": 50.0} | look


def text(*texts: str, gap: float = 8.0, **look) -> list[dict]:
    """A paragraph, with a gap above it."""
    return [line(one, gap=0.0 if n else gap, **look) for n, one in enumerate(texts or TEXT)]


def page_of(rows: list[dict], number: int = 1, step: float = STEP) -> Page:
    lines, y = [], 60.0
    for n, row in enumerate(rows):
        y = row.get("y", y + step + row["gap"]) if n else row.get("y", y)
        size, x = row["size"], row["x"]
        lines.append(
            Line(
                id=f"p{number}-l{n + 1}",
                page=number,
                order=n,
                box=Box(
                    x0=x,
                    top=y,
                    x1=row.get("x1", x + 0.5 * (size or 10) * len(row["text"])),
                    bottom=y + (size or 10),
                ),
                raw=row["text"],
                text=row["text"],
                source=row.get("source", "native"),
                font_size=size,
                bold=row.get("bold", False),
                italic=row.get("italic", False),
                role="table" if row.get("table") else "body",
                table_id=row.get("table"),
            )
        )
    tables = [
        Table(id=name, page=number, rows=1, columns=1, cells=[])
        for name in {r["table"] for r in rows if r.get("table")}
    ]
    return Page(number=number, width=612, height=792, rotation=0, kind="native", lines=lines, tables=tables)


def document_of(*pages: list[dict], step: float = STEP) -> Document:
    document = Document(
        source=Source(filename="a.pdf", sha256="0" * 64, bytes=1, pages=len(pages), format="pdf"),
        engine=Engine(name="t", version="0", policy_version="0", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[page_of(rows, n, step) for n, rows in enumerate(pages, start=1)],
    )
    structure.apply(document, Config())
    structure.levels(document)
    return document


def headings(*pages: list[dict], step: float = STEP) -> list[str]:
    """The headings, each whole: its lines are joined by a slash."""
    found: list[str] = []
    before = None
    for one in document_of(*pages, step=step).lines():
        if one.role == "heading":
            if (
                before
                and before.role == "heading"
                and (before.page, before.paragraph) == (one.page, one.paragraph)
            ):
                found[-1] += " / " + one.text
            else:
                found.append(one.text)
        before = one
    return found


# ---- larger, bold, italic, capitals, a number


@pytest.mark.parametrize(
    "row",
    [
        line("Fees for a berth", size=14.0),
        line("Fees for a berth", bold=True),
        line("Fees for a berth", italic=True),
        line("FEES FOR A BERTH"),
        line("CHARGES"),
        line("2.1 Fees for a berth"),
        line("3. Fees"),
        line("SCHEDULE 2 to the harbour rules"),
        line("Who pays for a berth?", bold=True),
        line("4. Fees for a berth:", bold=True),
        line("Bank Wire Transfer Information", bold=True),
        line(
            "Section 530. Disputes about whether the owner of a vessel is a member of the board.", bold=True
        ),
    ],
    ids=lambda row: row["text"],
)
def test_a_line_that_stands_alone_above_a_text(row):
    assert headings([*text(), row | {"gap": 8.0}, *text(gap=2.0)]) == [row["text"]]


@pytest.mark.parametrize(
    "row",
    [
        line("Fees for a berth"),
        line("Every owner must sign the register.", bold=True),
        line("the berth it was given", italic=True),
        line("See the list at the office.", italic=True),
        line("UK"),
        line("AND"),
        line("OX2 0EL"),
        line("[GRAPHIC OMITTED]"),
        line("[REMAINDER OF PAGE LEFT BLANK]", bold=True),
        line("THE COUNCIL OF PORT ELM", size=5.0),
        line("***", bold=True),
        line("!", size=20.0),
        line("12 March 1998"),
        line("2.1 The owner pays the fee."),
        line("“We had no idea how much one small boat can carry.”", size=15.0),
        line("Fees for a berth", bold=True, source="pdf-form"),
        line("NORA QUAYLE", source="pdf-form"),
        line("BETWEEN:"),
        line("WHEREAS:", bold=True),
        line("BY AND BETWEEN"),
        line("STATION NAME: STATION OWNER:"),
        line("DATE: 8/4/10 DATE: 7-29-10"),
        line("CLUB: SPONSOR:", bold=True),
        line("WITNESS: TOWN OF PORT ELM"),
        line("SIGNATURE"),
        line("/s/ Nora Quayle", italic=True),
        line("Witness Signature ____________", bold=True),
        line("435 North Quay Avenue"),
        line("7.2 The owner of a vessel shall pay to the"),
        line("DATED 15TH DECEMBER 2001"),
    ],
    ids=lambda row: f"{row['text']} {row.get('source', '')}".strip(),
)
def test_a_line_that_is_no_heading(row):
    assert headings([*text(), row | {"gap": 8.0}, *text()]) == []


def test_capitals_and_numbers_need_a_gap_or_the_end_of_a_sentence_before_them():
    """An address or a list in plain type runs on from line to line."""
    page = [
        *text(),
        line("Harbour Board of Port Elm", gap=8.0),
        line("PORT ELM NORTHLAND"),
        line("4 Quay Street"),
    ]
    assert headings([*page, *text()]) == []


def test_capitals_in_a_text_set_with_wide_lines():
    """In a text of double spacing no gap marks a heading. What comes before it is complete."""
    rows = [*text(gap=0.0), line("DRAFTING INFORMATION"), *text(gap=0.0)] * 2
    assert headings(rows, step=28.0) == ["DRAFTING INFORMATION"] * 2


# ---- a heading is judged as a whole


def test_a_heading_of_two_lines_is_one():
    rows = [
        *text(),
        line("Repairs to the upper main, and days", bold=True, gap=8.0),
        line("without water", bold=True),
        *text(gap=2.0),
    ]
    assert headings(rows) == ["Repairs to the upper main, and days / without water"]
    document = document_of(rows)
    assert document.title == "Repairs to the upper main, and days without water"


def test_a_section_in_a_text_set_with_wide_lines():
    """What stands before it is a title, or a sentence that ends in the mark of a footnote."""
    rows = [
        line("Rev. Proc. 2025-6"),
        line("SECTION 1. PURPOSE"),
        *text(TEXT[0], TEXT[1] + "⁵", gap=0.0),
        line("SECTION 2. SCOPE"),
        *text(TEXT[0], TEXT[1] + "⁶", gap=0.0),
        line("DRAFTING INFORMATION"),
        *text(gap=0.0),
    ]
    assert headings(rows, step=28.0) == ["SECTION 1. PURPOSE", "SECTION 2. SCOPE", "DRAFTING INFORMATION"]


def test_headings_among_paragraphs_of_one_line():
    """Most gaps of the page are gaps between paragraphs."""
    parties = [
        line("Exhibit 10.10", bold=True, x=480.0),
        line("Road Transport Agreement", bold=True, gap=12.0, x=240.0),
        line("Party A (Shipper): Lind and Daughters Co., Ltd.", bold=True, gap=12.0),
        line("Address: Building 1, 4 Quay Street, Port Elm"),
        line("Party B (Carrier): Tern Road Haulage Ltd.", bold=True, gap=12.0),
        line("Address: Building 7, 9 Quay Street, Port Elm"),
    ]
    items = [
        line(f"{n}. The carrier shall do what the shipper asks in point {n}.", gap=12.0) for n in range(1, 8)
    ]
    found = headings([*parties, *items, *text(gap=12.0), *text(gap=12.0)])
    assert found == ["Exhibit 10.10 / Road Transport Agreement"]


def test_a_heading_of_two_lines_in_a_text_set_with_wide_lines():
    rows = [
        *text(gap=0.0),
        line("SECTION 3. INFORMAL CONSULTATIONS WITH THE OFFICE OF THE"),
        line("HARBOUR MASTER"),
        *text(gap=0.0),
    ]
    assert headings(rows, step=28.0) == [
        "SECTION 3. INFORMAL CONSULTATIONS WITH THE OFFICE OF THE / HARBOUR MASTER"
    ]


@pytest.mark.parametrize("word", ["SEC. 121.", "SECTION 121."])
def test_the_heading_of_a_section_of_a_law_may_end_in_a_full_stop(word):
    rows = [
        line(
            f"{word} AUTHORITY FOR THE RULES OF THE HARBOUR IN THE YEAR",
            bold=True,
            size=8.0,
            gap=8.0,
            x1=400.0,
        ),
        line("THAT FOLLOWS THE VOTE OF THE BOARD.", bold=True, size=8.0),
    ]
    found = headings([*text(), *rows, *text()])
    assert found == [
        f"{word} AUTHORITY FOR THE RULES OF THE HARBOUR IN THE YEAR / THAT FOLLOWS THE VOTE OF THE BOARD."
    ]


def test_a_part_and_its_name_are_one_heading():
    rows = [
        *text(),
        line("ARTICLE 1.", bold=True, gap=8.0),
        line("BACKGROUND", bold=True, gap=8.0, x=150.0),
        *text(gap=8.0),
        line("EXHIBIT A", gap=20.0),
        line("ESCROW SERVICES", gap=8.0),
        *text(gap=8.0),
        line("EXHIBIT B", gap=20.0),
        line("1. SERVICES", gap=8.0),
        *text(gap=8.0),
    ]
    assert headings(rows) == [
        "ARTICLE 1. / BACKGROUND",
        "EXHIBIT A / ESCROW SERVICES",
        "EXHIBIT B",
        "1. SERVICES",
    ]


def test_the_title_of_a_contract_is_one_heading_with_its_parties():
    title = [
        "AMENDMENT",
        "TO THE",
        "BERTH AGREEMENT",
        "BETWEEN",
        "HARBOUR BOARD",
        "AND",
        "LIND AND DAUGHTERS",
    ]
    rows = [line(one, gap=14.0, x=300 - 2.5 * len(one)) for one in title]
    assert headings([*rows, *text(gap=20.0), *text(), *text()]) == [" / ".join(title)]


def test_a_title_right_below_a_notice_in_the_same_type():
    """It is set to the left, and the notice in the middle. No word was moved down for want of room."""
    words = [
        "THE SIGN “[***]” DENOTES PLACES WHERE CERTAIN WORDS HAVE",
        "BEEN LEFT OUT OF THE EXHIBIT BECAUSE THEY ARE BOTH (i) NOT",
        "MATERIAL AND (ii) WOULD CAUSE HARM TO THE BOARD, WHICH",
        "KEEPS THEM SECRET",
    ]
    notice = [line(one, bold=True, x=250 - 2.5 * len(one)) for one in words]
    title = line("JOINT SUPPLY AND MARKETING AGREEMENT", bold=True, gap=1.0)
    assert headings([*notice, title, *text(gap=1.0), *text(), *text()]) == [
        "JOINT SUPPLY AND MARKETING AGREEMENT"
    ]
    closed = [
        line("SOME WORDS HAVE BEEN LEFT OUT OF THIS EXHIBIT.", bold=True),
        title | {"x": 75.0, "gap": 0.0},
    ]
    assert headings([*closed, *text(gap=1.0), *text(), *text()]) == ["JOINT SUPPLY AND MARKETING AGREEMENT"]


def test_a_schedule_is_named_by_a_letter():
    rows = [
        line("SCHEDULE A", bold=True, gap=8.0),
        *text(),
        line("Article VIII. Duties of Party A", bold=True, gap=8.0),
    ]
    assert headings([*rows, *text()]) == ["SCHEDULE A", "Article VIII. Duties of Party A"]


def test_a_title_wider_than_the_lines_below_it():
    """The widest line near it says nothing of how wide the page is."""
    rows = [
        line("BERTH AGREEMENT", x=200.0, x1=275.0),
        line("THIS AGREEMENT is made on the 15th of May", x1=235.0),
        line("with the owner of the Grey Heron", x1=210.0),
        line("who lives at 4 Quay Street,", x1=190.0),
        line("Port Elm.", x1=110.0),
    ]
    assert headings([*rows, *text(), *text(), *text()]) == ["BERTH AGREEMENT"]


def test_numbered_lines_in_a_text_without_gaps():
    """What follows shows what a numbered line is: a text, a part of it, or the next item of a list."""
    rows = [
        *text(),
        line(".02 Notice by electronic mail"),
        *text(gap=0.0),
        line("6 Release of a berth"),
        line("6.1 Subject to the rules of the harbour, a berth is released on the"),
        line("first day of a month."),
        line("Bring with you"),
        line("7 Ropes"),
        line("8 Blankets"),
        line("9.1 Gloves"),
        *text(gap=0.0),
    ]
    assert headings(rows) == [".02 Notice by electronic mail", "6 Release of a berth"]


def test_the_number_of_a_house_is_no_number_of_a_section():
    rows = [
        line("The notice goes to Port Elm Council.", gap=8.0),
        line("4 Quay Street"),
        line("Port Elm"),
        *text(),
        line("4 Quay Street", gap=8.0),
        line("The berth at the old customs house is for the boats of the council."),
    ]
    assert headings([*text(), *rows, *text()]) == ["4 Quay Street"]


def test_italic_headings_that_follow_each_other():
    rows = [
        line("(b) Reduced fees.", italic=True, gap=8.0),
        line("(i) Small boats.", italic=True, gap=8.0),
        *text(),
        line("The harbour master", italic=True, gap=8.0),
        line("Port Elm", italic=True, gap=8.0),
        *text(),
    ]
    assert headings([*text(), *rows]) == ["(b) Reduced fees.", "(i) Small boats.", "Port Elm"]


def test_a_title_underlined_with_dashes():
    rows = [
        line("AGREEMENT ON THE USE OF A BERTH", x=170.0),
        line("-------------------------------", x=170.0),
        *text(),
        line("OWNER OF THE BOAT", gap=8.0),
        line("--------------------------------------------------"),
        line("Name and address"),
    ]
    assert headings([*rows, *text()]) == ["AGREEMENT ON THE USE OF A BERTH"]


def test_a_heading_with_dashes_between_its_lines_is_one():
    rows = [
        line("BERTH AGREEMENT", x=170.0),
        *text(),
        line("ARTICLE 1", gap=8.0, x=180.0),
        line("---------", x=180.0),
        line("FEES", x=190.0),
        *text(gap=8.0),
        line("ARTICLE 2", gap=8.0, x=180.0),
        line("---------", x=180.0),
        line("NOTICES", x=185.0),
        line("-------", x=185.0),
        *text(gap=8.0),
    ]
    document = document_of(rows)
    found: dict[int, list[str]] = {}
    for one in document.lines():
        found.setdefault(one.paragraph, []).append(one.text)
    assert list(found.values()) == [
        ["BERTH AGREEMENT"],
        TEXT,
        ["ARTICLE 1", "---------", "FEES"],
        TEXT,
        ["ARTICLE 2", "---------", "NOTICES"],
        ["-------"],
        TEXT,
    ]
    paths = {one.heading_path[-1] for one in paragraphs(document) if one.kind == "body"}
    assert all("FEES" in path or "NOTICES" in path for path in paths - {"BERTH AGREEMENT"})


def test_a_title_above_the_names_of_the_parties():
    rows = [
        line("BERTH AGREEMENT", x=200.0),
        line("by and between", x=205.0, gap=8.0),
        line("GREY HERON LIMITED", x=190.0, gap=8.0),
        line("and", x=230.0, gap=8.0),
        line("PORT ELM COUNCIL", x=195.0, gap=8.0),
    ]
    assert headings([*rows, *text()]) == ["BERTH AGREEMENT"]


def test_a_title_centred_with_blanks():
    """That is exact to the width of a character."""
    rows = [
        line("FISHING BERTH LICENCE AGREEMENT", x=192.0, x1=318.0),
        line("SUPPLEMENT TO THE EXCLUSIVE BERTH AGREEMENT", x=126.0, x1=378.0),
    ]
    assert headings([*rows, *text()]) == [" / ".join(row["text"] for row in rows)]


def test_a_label_right_below_a_heading_is_not_part_of_it():
    rows = [
        line("SCHEDULE A – The Products at the Start", bold=True),
        line("Product names:", bold=True),
        line("Net 1, two metres wide"),
        line("Net 2, three metres wide"),
    ]
    assert headings([*text(), *rows, *text()]) == ["SCHEDULE A – The Products at the Start"]


def test_a_heading_above_a_bold_sentence_on_a_page_of_few_lines():
    """The sentence shows how far the lines go. Nothing else on the page does."""
    rows = [
        line("SCHEDULE C - THE TERRITORIES", bold=True, x1=176),
        line("The territories are made up of the following countries:", bold=True, x1=235),
        line("Global - all countries", x1=123),
        line("ODM Supply Agreement 13", x=256),
    ]
    assert headings(text(*TEXT * 6), rows) == ["SCHEDULE C - THE TERRITORIES"]


def test_bold_words_at_the_start_of_a_line_that_end_a_sentence_are_no_heading():
    rows = [
        line("This agreement is made on the 4th day of May 2026 (the first day, or the"),
        line("“Date”).", bold=True),
        line("RECITALS", bold=True),
        *text(gap=0.0),
    ]
    assert headings([*text(), *rows]) == ["RECITALS"]


def test_a_long_block_at_the_foot_of_a_page_is_no_heading():
    rows = [
        line("THE BOARD SHALL DEFEND THE OWNER AND THE MEMBERS OF THE OWNER’S", bold=True, gap=8.0, x1=400.0),
        line("FAMILY AGAINST ALL CLAIMS THAT A GUEST MAY MAKE", bold=True),
    ]
    assert headings([*text(), *text(), *rows], [*text(), *text()]) == []


def test_two_headings_that_follow_each_other_are_two():
    rows = [
        line("3. Fees", bold=True),
        line("3.1 Fees for a berth", bold=True),
        *text(gap=2.0),
        line("Part of the harbour", bold=True, gap=8.0),
        line("The north basin", bold=True, gap=8.0),
        *text(gap=2.0),
    ]
    assert headings(rows) == ["3. Fees", "3.1 Fees for a berth", "Part of the harbour", "The north basin"]


def test_a_paragraph_in_bold_is_no_heading():
    rows = [
        *text(),
        line("Every owner must sign the register before the vessel is moored", bold=True),
        line("and must show its papers to the harbour master.", bold=True),
        *text(),
    ]
    assert headings(rows) == []


def test_a_paragraph_in_capitals_is_no_heading():
    rows = [
        *text(),
        line("THE BOARD GIVES NO WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, FOR THE", gap=8.0),
        line("DEPTH OF THE WATER, THE STATE OF THE PONTOONS OR THE SUPPLY OF POWER,"),
        line("SECTION 4 OF THE HARBOUR RULES INCLUDED, AND NONE FOR ANY LOSS THAT"),
        line("AN OWNER MAY HAVE BECAUSE OF THEM."),
        *text(),
    ]
    assert headings(rows) == []


def test_a_look_that_most_of_the_text_has_marks_no_heading():
    """A document set in a bold font from its first line to its last."""
    rows = [*text(bold=True), line("Nets are dried on the wall", bold=True, gap=8.0), *text(bold=True)] * 3
    assert headings(rows) == []


def test_the_name_of_a_section_inside_a_sentence_is_no_heading():
    rows = [
        line("The owner pays the fee of a month in advance, as the table in the"),
        line("SCHEDULE says, and a further fee for each day after the last."),
    ]
    assert headings([*text(), *rows, *text()]) == []


# ---- what stands around it


def test_large_words_inside_a_sentence_are_no_heading():
    """Words of the text, repeated large in the middle of it."""
    rows = [
        line("The harbour master keeps a list of every vessel that enters"),
        line("Fees fall due on the last day", size=16.0, italic=True, gap=14.0),
        line("the basin, and of the berth it was given by the office.", gap=14.0),
    ]
    assert headings([*text(), *rows, *text()]) == []


def test_words_of_the_text_repeated_large_are_no_heading():
    quote = line("A fee is due on the first day", size=16.0, gap=8.0)
    assert headings([*text(), quote, *text("Nobody may moor without a berth.")]) == []
    named = line("When a fee is due", size=16.0, gap=8.0)
    rows = text("The day is given under When a fee is due, below.", "When a fee is due: see the list.")
    assert headings([*rows, named, *text()]) == ["When a fee is due"]


@pytest.mark.parametrize("mark", ["• ", "- ", "\uf0b7 ", "– "])
@pytest.mark.parametrize(
    "look", [{"size": 15.0, "bold": True}, {"bold": True}, {}], ids=["large", "bold", "plain"]
)
def test_a_heading_between_two_lists_in_lower_case(mark, look):
    """The items have no full stop, but one that begins with a mark goes on with no sentence."""
    rows = [
        line("What you do", bold=True, size=15.0),
        line(f"{mark}keep the register of all vessels"),
        line(f"{mark}answer the letters of the owners"),
        line("YOUR SKILLS", gap=8.0, **look),
        line(f"{mark}good knowledge of the port and its rules", gap=8.0),
        line(f"{mark}years of work in a public office"),
    ]
    assert headings([*rows, *text(), *text()]) == ["What you do", "YOUR SKILLS"]


def test_a_sentence_that_goes_on_in_brackets_or_quotes_goes_on():
    large = line("Fees fall due on the last day", size=16.0, gap=14.0)
    for start in ("(and every owner of a vessel) that enters", "“small boats” that enter the basin"):
        rows = [line("The harbour master keeps a list of every vessel"), large, line(start, gap=14.0)]
        assert headings([*text(), *rows, *text()]) == []


@pytest.mark.parametrize("name", ["The duties of the clerk", "What a member of the council pays for"])
def test_a_large_heading_whose_words_begin_the_text_below_it(name):
    rows = [
        line("Rules of the harbour", size=20.0),
        *text(),
        line(name, size=15.0, gap=14.0),
        *text(f"{name} is set out in the list of the board.", TEXT[1]),
    ]
    assert headings(rows) == ["Rules of the harbour", name]
    # A sentence further down may begin so too.
    assert headings([*rows, *text(f"{name} is told to all.")]) == ["Rules of the harbour", name]
    rows[3]["italic"] = True
    assert headings(rows) == ["Rules of the harbour"]


def test_a_name_under_a_letter_is_no_heading():
    letter = [*text(), line("Yours sincerely,", gap=8.0), line("Nora Quayle", bold=True, gap=30.0)]
    assert headings([*letter, line("Harbour clerk"), line("Harbour Board of Port Elm")]) == []


@pytest.mark.parametrize(
    "above", ["Yours sincerely,", "By: /s/ N. Quayle", "____________________", "Please write to:"]
)
@pytest.mark.parametrize(
    "name", [line("NORA QUAYLE"), line("NORA QUAYLE", bold=True), line("Nora Quayle", bold=True)]
)
def test_a_name_near_a_signature_is_no_heading_and_no_title(above, name):
    rows = [*text(), line(above, gap=8.0), name | {"gap": 30.0}, line("Harbour Master")]
    document = document_of([*rows, *text(gap=20.0), *text()])
    assert document.title is None
    assert document_of(rows).title is None


@pytest.mark.parametrize("subject", [line("BERTH LICENCE"), line("Berth Licence", bold=True)])
def test_the_subject_of_a_letter_is_a_heading(subject):
    rows = [line("Dear Ms Quayle,"), subject | {"gap": 8.0}, *text(), line("Yours sincerely,", gap=8.0)]
    assert headings([*rows, line("NORA QUAYLE", gap=30.0)]) == [subject["text"]]


def test_a_name_with_its_office_at_the_foot_of_the_text_is_no_heading():
    names = [
        *(line("Nora Quayle", bold=True, gap=30.0), line("Harbour Master")),
        *(line("Ravi Menon", bold=True, gap=30.0), line("Clerk to the Board")),
    ]
    annex = [line("SCHEDULE 1", bold=True), *text()]
    assert headings([*text(), *text(), *names]) == []
    assert headings([*text(), *text(), *names], annex) == ["SCHEDULE 1"]


def test_a_short_heading_above_a_short_line_is_a_heading():
    terms = {
        "Security Deposit": "Two months of rent",
        "Permitted Use": "Storage of boats only",
        "Governing Law": "England and Wales",
        "Late Payment": "Five percent per year",
    }
    rows = [row for name, term in terms.items() for row in (line(name, bold=True, gap=12.0), line(term))]
    after = [line("Notices", bold=True, gap=12.0), *text(gap=2.0)]
    page = [line("Lease", size=16.0), *text(), *rows]
    assert headings([*page, *after]) == ["Lease", *terms, "Notices"]
    assert headings(page, after) == ["Lease", *terms, "Notices"]
    # Under a title too: only the names of several people stand there.
    assert headings([line("Lease", size=16.0), *rows, *after]) == ["Lease", *terms, "Notices"]
    # And with a text below the short line.
    row = [line("Work Experience", bold=True, gap=12.0), line("Harbour Office, 2019 to 2022"), *text()]
    assert headings([*text(), *row, *text()]) == ["Work Experience"]


def test_a_name_with_its_office_is_no_heading():
    rows = [line("Silt in small harbours", size=17.0), line("Ada Finch and Ravi Menon", bold=True, gap=8.0)]
    page = [
        *rows,
        line("Institute for Coastal Works, Port Elm"),
        line("Abstract", bold=True, gap=14.0),
        *text(gap=2.0),
    ]
    assert headings(page) == ["Silt in small harbours", "Abstract"]


def test_a_heading_may_have_short_lines_below_it():
    rows = [
        line("Opening Hours", bold=True, gap=8.0),
        line("Monday to Friday"),
        line("8 am to 6 pm"),
        line("Closed on Sunday"),
        line("Who to ask", bold=True, gap=8.0),
        line("Iris Holm, plots"),
        line("Bring with you", bold=True, gap=8.0),
        line("four long ropes"),
        line("old blankets"),
    ]
    assert headings([*text(), *rows, *text()]) == ["Opening Hours", "Who to ask", "Bring with you"]
    assert headings(rows) == ["Opening Hours", "Who to ask", "Bring with you"]


def test_a_party_that_signs_is_no_heading():
    rows = [
        line("IN WITNESS WHEREOF the parties have signed on the date above.", gap=8.0),
        line("HARBOUR BOARD OF PORT ELM", gap=20.0),
        line("By: /s/ Nora Quayle"),
        line("LIND AND DAUGHTERS", bold=True, gap=20.0),
        line("By:"),
    ]
    assert headings([*text(), *rows]) == []


@pytest.mark.parametrize("mark", [("TIP", 12.0, 140.0), ("CAUTION", 5.0, 146.0)])
def test_the_word_in_a_picture_beside_a_paragraph_is_no_heading(mark):
    word, size, y = mark
    rows = [
        line("Each boat pays by itself.", gap=8.0),
        line(word, size=size, x=55.0, y=y, bold=True),
        line("If you and your neighbour each keep a boat here, you may", x=90.0, y=126.0),
        line("want to pay both fees at one time.", x=90.0),
    ]
    assert headings([*text(), *rows]) == []


# ---- lists


def test_the_entries_of_a_contents_list_are_no_headings():
    entries = [
        line("1 Before you sail 3", bold=True, gap=8.0, x1=540.0),
        line("1.1 The papers 4", x1=540.0),
        line("LOADING", gap=8.0),
        line("2 Loading the deck 8", bold=True, x1=540.0),
        line("2.1 Cars and lorries 9", x1=540.0),
        line("3 Under way 15", bold=True, gap=8.0, x1=540.0),
    ]
    page = [line("CONTENTS", size=15.0), line("THE HARBOUR", gap=8.0), *entries]
    after = [line("1 Before you sail", bold=True), *text(gap=2.0)]
    assert headings(page, after) == ["CONTENTS", "1 Before you sail"]


def test_a_contents_list_without_page_numbers():
    """Its entries are the headings that come later."""
    entries = [
        line("SECTION 1. PURPOSE", gap=8.0),
        line("SECTION 2. FEES"),
        line("SECTION 3. RULES", gap=20.0),
    ]
    first = [line("Table of Contents"), *entries, line("SECTION 1. PURPOSE", gap=30.0), *text()]
    after = [line("SECTION 2. FEES"), *text(), line("SECTION 3. RULES", gap=8.0), *text()]
    assert headings(first, after) == ["SECTION 1. PURPOSE", "SECTION 2. FEES", "SECTION 3. RULES"]


@pytest.mark.parametrize("leader", [" ", " . . . . . . ", "........"])
def test_a_list_of_prices_is_no_contents_list(leader):
    """The cents end at one place and never go down."""
    groups = {"Ropes": ("4.50", "12.50"), "Nets": ("9.50", "7.50"), "Lamps": ("380.00", "1,100.00")}
    rows = []
    for name, prices in groups.items():
        rows.append(line(name, size=13.0, gap=8.0))
        rows += [
            line(f"The {n}. of the {name.lower()}{leader}{price}", x1=500.0) for n, price in enumerate(prices)
        ]
    assert headings([*text(), *text(), *rows, *text()]) == list(groups)


@pytest.mark.parametrize("leader", [" ", ".....", " . . . . "])
def test_a_contents_list_with_leaders(leader):
    names = ["Fees in 2025", "Berths", "Rules"]
    rows = [line(f"{name}{leader}{n}", bold=True, x1=500.0) for n, name in enumerate(names, start=3)]
    assert headings([*rows, *text(), *text()]) == []


def test_lines_of_a_text_that_end_in_numbers_are_no_contents_list():
    rows = [
        line("The register gives the length, the owner and the berth, as in table 3", x1=400.0),
        line("and names each vessel once.", x1=250.0),
        *text(),
        line("The fee is set by the board each year, and the list is on page 12", x1=400.0),
        *text(),
        line("Fees for a berth", bold=True, gap=8.0),
        *text(gap=2.0),
        line("A vessel longer than the pontoon pays for two berths, as said on page 14", x1=400.0),
    ]
    assert headings([*rows, *text()]) == ["Fees for a berth"]


@pytest.mark.parametrize("look", [{}, {"italic": True}], ids=["plain", "italic"])
def test_the_first_line_of_a_paragraph_is_no_heading(look):
    """It goes on in the next line, which starts with a word that had no room."""
    first = line("4. You are moored under the terms of an old agreement", gap=8.0, x1=400.0, **look)
    second = line("(not one of this year) and pay the fee of that year.")
    assert headings([*text(), first, second, *text()]) == []
    alone = line("4. Berths under an old agreement", gap=8.0, **look)
    assert headings([*text(), alone, *text(gap=0.0), *text()]) == ["4. Berths under an old agreement"]


def test_the_items_of_a_list_are_no_headings():
    rows = [line(f"{n}. {what}", gap=8.0) for n, what in enumerate(["Ropes", "Blankets", "Gloves"], start=1)]
    assert headings([*text(), *rows, *text()]) == []


def test_a_list_of_the_parts_is_no_heading():
    rows = [
        line(f"SCHEDULE {n} – {what}") for n, what in zip("ABC", ["Berths", "Fees", "Rules"], strict=True)
    ]
    after = [line("SCHEDULE A – Berths"), *text(gap=8.0), line("SCHEDULE B – Fees", gap=8.0), *text(gap=8.0)]
    assert headings([*text(), *rows], after) == ["SCHEDULE A – Berths", "SCHEDULE B – Fees"]


@pytest.mark.parametrize("look", [{"bold": True}, {}], ids=["bold", "capitals"])
def test_a_part_its_first_chapter_and_its_first_section_are_no_list(look):
    names = ["PART I", "CHAPTER 1", "SECTION 1 SHORT TITLE"], ["PART II", "CHAPTER 2", "SECTION 2 FEES"]
    rows = [[*(line(name, gap=8.0, **look) for name in part), *text()] for part in names]
    assert headings([*text(), *rows[0], *rows[1]]) == [*names[0], *names[1]]


def test_a_list_of_parts_with_their_chapters_is_no_heading():
    names = [
        "PART I – Fees",
        "CHAPTER 1 – Berths",
        "CHAPTER 2 – Boats",
        "PART II – Rules",
        "CHAPTER 3 – Noise",
    ]
    assert headings([*text(), *(line(name) for name in names), *text()]) == []


# ---- levels, paragraphs and the title


def levels(*pages: list[dict]) -> list[int]:
    return [one.level for one in document_of(*pages).lines() if one.role == "heading"]


def test_a_numbered_heading_takes_its_level_from_its_number():
    rows = [
        line("Rules of the harbour", size=16.0),
        line("1. Fees", bold=True, gap=8.0),
        *text(gap=2.0),
        line("1.1 Fees for a berth", bold=True, gap=8.0),
        *text(gap=2.0),
        line("1.1.1 Fees in winter", bold=True, gap=8.0),
        *text(gap=2.0),
        line("2. Rules", bold=True, gap=8.0),
        *text(gap=2.0),
    ]
    assert levels(rows) == [1, 2, 3, 4, 2]


@pytest.mark.parametrize(
    "section, below",
    [
        ("SECTION 1. PURPOSE", ".01 In general."),
        ("ARTICLE 5. DELIVERY", "5.1 Place of delivery"),
        ("ARTICLE V – DELIVERY", "5.1 Place of delivery"),
    ],
)
def test_a_section_is_one_level_above_its_numbers(section, below):
    rows = [
        line("Rules of the harbour", size=16.0),
        line(section, bold=True, gap=8.0),
        line(below, bold=True, gap=8.0),
        *text(gap=2.0),
    ]
    assert levels(rows) == [1, 2, 3]


def test_a_number_in_a_title_is_no_number_of_a_section():
    rows = [
        line("2 CFR Part 182", size=16.0),
        line("1 Fees", bold=True, gap=8.0),
        *text(gap=2.0),
        line("2 Rules", bold=True, gap=8.0),
        *text(gap=2.0),
        line("30 Days in May", bold=True, gap=8.0),
        *text(gap=2.0),
    ]
    assert levels(rows) == [1, 2, 2, 2]


def outline(*pages: list[str | dict]) -> list[tuple[int, str]]:
    """The level of each heading of pages that are given by their headings, with a text under each."""
    rows = [
        [
            row
            for one in page
            for row in (one if isinstance(one, dict) else line(one, bold=True, gap=8.0), *text(gap=8.0))
        ]
        for page in pages
    ]
    return [(one.level, one.text) for one in document_of(*rows).lines() if one.role == "heading"]


TITLE = line("Rules of the harbour", size=16.0)


@pytest.mark.parametrize("size", [10.0, 12.0])
def test_a_kind_of_heading_that_there_are_fewer_of_is_above_the_others(size):
    found = [
        (1, TITLE["text"]),
        (2, "ARTICLE I. MEMBERS"),
        (3, "Section 1. Admission"),
        (3, "Section 2. Fees"),
        (2, "ARTICLE II. MEETINGS"),
        (3, "Section 1. Annual meeting"),
        (2, "ANNEX A Service levels"),
        (3, "1. Hours"),
        (3, "2. Credits"),
    ]
    rows = [line(name, bold=True, gap=8.0, size=size if level == 2 else 10.0) for level, name in found[1:]]
    assert outline([TITLE, *rows]) == found


def test_parts_chapters_and_sections_have_levels_of_their_own():
    found = [
        (1, TITLE["text"]),
        (2, "1. Before you read"),
        (2, "PART I Berths"),
        (3, "CHAPTER 1 Fees"),
        (4, "2. Fees of a month"),
        (5, "2.1 Fees in winter"),
        (4, "3. Late payment"),
        (3, "CHAPTER 2 Repairs"),
        (4, "4. Who repairs"),
        (2, "PART II Boats"),
        (3, "CHAPTER 3 Names"),
        (4, "5. The register"),
        (2, "SCHEDULE 1 Forms"),
        (3, "PART I The register"),
        (2, "SCHEDULE 2 Lists"),
    ]
    assert outline([TITLE, *(name for _, name in found[1:])]) == found


def test_a_subtitle_of_a_law_stands_between_its_title_and_its_sections():
    names = [
        *("TITLE I—HARBOURS", "Subtitle A—Fees", "SEC. 101. FEES OF THE PORT", "SEC. 102. BERTHS"),
        *("Subtitle B—Rules", "SEC. 103. NOISE", "TITLE II—BOATS", "Subtitle A—Owners", "SEC. 201. REGISTER"),
    ]
    assert [level for level, _ in outline([TITLE, *names])] == [1, 2, 3, 4, 4, 3, 4, 2, 3, 4]


def test_as_many_of_two_kinds_have_the_order_of_the_document():
    names = [
        "ARTICLE I. MEMBERS",
        "Section 1. Admission",
        "ARTICLE II. MEETINGS",
        "Section 1. Annual meeting",
    ]
    assert outline([TITLE, *names]) == [(1, TITLE["text"]), *zip([2, 3, 2, 3], names, strict=True)]


def test_a_list_inside_one_article_is_not_above_the_articles():
    before = [f"ARTICLE {n}. Rule {n}" for n in (1, 2, 3)]
    after = [f"ARTICLE {n}. Rule {n}" for n in (4, 5)]
    found = outline([TITLE, *before, "1. Ropes", "2. Nets", *after])
    assert [name for level, name in found if level == 2] == [*before, *after]


@pytest.mark.parametrize(
    "names",
    [
        ["ARTICLEIV FEES", "ARTICLEV RULES"],
        ["SECTIONII", "1. Fees", "2. Rules"],
        ["1. Fees", "ARTICLEIV", "2. Rules"],
    ],
)
def test_the_name_of_a_part_that_is_run_into_its_number_stops_no_file(names):
    """Fault E15: such a heading has the depth of a number and begins with none. A `TypeError` kept the file
    from being cut."""
    assert [name for _, name in outline([TITLE, *names])] == [TITLE["text"], *names]


def test_the_label_of_a_contract_that_is_an_exhibit_moves_no_level():
    names = ["Exhibit 10.1", "RECITALS", "1. Fees", "2. Rules"]
    after = [(1, "EXHIBIT A"), (2, "1. Hours"), (2, "2. Credits")]
    assert outline(names, [name for _, name in after]) == [*((1, name) for name in names), *after]


def test_a_part_that_is_set_larger_is_not_below_its_size():
    size = {"size": 14.0, "gap": 8.0}
    rows = [TITLE, "1. Fees", "2. Rules", line("SCHEDULE 1 Lists", **size), line("Boats", size=12.0, gap=8.0)]
    assert [level for level, _ in outline(rows)] == [1, 4, 4, 2, 3]


def test_sizes_that_are_nearly_the_same_have_one_level():
    sizes = {"Fees": 13.0, "Rules": 12.99, "Boats": 12.6, "Lists": 11.6}
    rows = [line(name, size=size, gap=8.0) for name, size in sizes.items()]
    assert [level for level, _ in outline([TITLE, *rows])] == [1, 2, 2, 2, 3]


def test_the_path_of_a_section_names_its_article():
    names = [
        "ARTICLE I. MEMBERS",
        "Section 1. Admission",
        "ARTICLE II. MEETINGS",
        "Section 1. Annual meeting",
    ]
    rows = [row for name in names for row in (line(name, bold=True, gap=8.0), *text(gap=8.0))]
    paths = [one.heading_path for one in paragraphs(document_of([TITLE, *rows]))]
    assert paths[-1] == (TITLE["text"], "ARTICLE II. MEETINGS", "Section 1. Annual meeting")


def test_without_numbers_the_size_gives_the_level():
    rows = [
        line("Rules of the harbour", size=16.0),
        line("Fees", size=13.0, gap=8.0),
        *text(gap=2.0),
        line("Fees in winter", bold=True, gap=8.0),
        *text(gap=2.0),
    ]
    assert levels(rows) == [1, 2, 3]


def test_both_lines_of_a_heading_have_its_level():
    rows = [
        line("1. Fees", bold=True),
        *text(gap=2.0),
        line("1.1 Fees for a berth in the north basin and", bold=True, gap=8.0),
        line("in the south basin", bold=True),
        *text(gap=2.0),
    ]
    assert levels(rows) == [1, 2, 2]


def test_a_new_column_starts_a_paragraph_unless_the_sentence_goes_on():
    left = [*text(), line("Boats leave the basin through the gate at"), line("high water", y=60.0, x=330.0)]
    paragraphs = [one.paragraph for one in document_of(left).lines()]
    assert paragraphs[-1] == paragraphs[-2]
    closed = [
        *text(),
        line("Boats leave the basin at high water."),
        line("The gate is narrow", y=60.0, x=330.0),
    ]
    paragraphs = [one.paragraph for one in document_of(closed).lines()]
    assert paragraphs[-1] == paragraphs[-2] + 1


def test_a_table_does_not_run_into_a_heading():
    rows = [*text(), line("Grey Heron 1,250", table="p1-t1", gap=8.0), line("LATE PAYMENT"), *text(gap=2.0)]
    assert headings(rows) == ["LATE PAYMENT"]


def tables(names: list[str], cells: float, **look) -> list[dict]:
    """A table under each name."""
    rows = []
    for n, name in enumerate(names):
        rows.append(line(name, gap=12.0, **look))
        rows += [
            line(
                f"{k} Rope of cotton, white, {k} metres", table=f"p1-t{n}", size=cells, gap=0.0 if k else 8.0
            )
            for k in range(6)
        ]
    return rows


GOODS = [f"Goods of the {n}. store" for n in range(1, 13)]


@pytest.mark.parametrize("look", [{"size": 14.0, "bold": True}, {"size": 14.0}, {"bold": True}])
def test_headings_above_tables_that_hold_nearly_all_of_the_text(look):
    title = line("Catalogue of ropes", size=18.0)
    assert headings([title, *tables(GOODS, 10.0, **look)]) == [title["text"], *GOODS]
    first = text("All prices hold until the last day of the year that is on the cover.", "Ask us for more.")
    assert headings([title, *first, *tables(GOODS, 10.0, **look)]) == [title["text"], *GOODS]


def test_a_text_that_is_larger_than_its_many_tables_is_no_heading():
    title = line("Report of the harbour board", size=16.0)
    small = tables(GOODS, 8.0, bold=True)
    note = [line("Boats of the council are left out", gap=8.0), line("All sums are in pounds.", gap=8.0)]
    assert headings([title, *text(), *small, *note, *text()]) == [title["text"], *GOODS]


def test_a_page_without_text_and_one_where_all_is_large():
    assert headings([]) == []
    assert headings([line("RULES OF THE HARBOUR", size=20.0)], [line("Fees", size=20.0)]) == [
        "RULES OF THE HARBOUR"
    ]


# ---- what the reader says of a line's type


def drawn(*rows: list[tuple[str, str]]) -> list[Line]:
    """The lines of a page on which each row is drawn as parts, each a text and the name of its font."""
    out = BytesIO()
    page = canvas.Canvas(out, pagesize=(612, 792))
    for n, row in enumerate(rows):
        x = 56.0
        for words, font in row:
            page.setFont(font, 10)
            page.drawString(x, 700 - 12 * n, words)
            x += page.stringWidth(words, font, 10)
    page.save()
    return convert(out.getvalue(), engines=[]).pages[0].lines


ROMAN, BOLD, ITALIC, BOTH = "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"
BODY = [("The harbour master keeps a list of every vessel that enters the basin,", ROMAN)]


def test_a_line_is_bold_or_italic_when_all_of_it_is():
    found = drawn(
        [("Fees for a berth", BOLD)],
        [("Fees in winter", ITALIC)],
        [("Fees in summer", BOTH)],
        [("3. ", ROMAN), ("Fees for a guest", BOLD)],
        [("Late payment. ", BOLD), ("A bill", ROMAN)],
        [("12, 14 and ", ROMAN), ("15", BOLD)],
        BODY,
        [("C. ", ROMAN), ("General", BOLD)],
        [("(ii) ", ROMAN), ("Fees in winter", ITALIC)],
        [("A ", ROMAN), ("guest", BOLD)],
        [("Paymen", BOLD), ("t", ROMAN), (" terms", BOLD)],
    )
    assert [(one.bold, one.italic) for one in found] == [
        (True, False),
        (False, True),
        (True, True),
        (True, False),
        (False, False),
        (False, False),
        (False, False),
        (True, False),
        (False, True),
        (False, False),
        (True, False),
    ]


@pytest.mark.parametrize("font", [BOLD, ITALIC])
def test_a_label_that_ends_in_the_next_line_is_no_line_of_its_own(font):
    found = drawn(
        BODY,
        [("What the owner of a vessel pays for a berth in the north or the south basin in", font)],
        [("winter. ", font), ("The fee is that of the table.", ROMAN)],
        BODY,
    )
    assert not any(one.bold or one.italic for one in found)


def test_the_type_size_of_small_capitals_is_that_of_the_large_ones():
    def chars(*words: tuple[str, float]) -> list[dict]:
        found, x = [], 50.0
        for word, size in words:
            x += 4 if size == 10 else 0  # a new word starts with a large one
            for letter in word:
                if letter != " ":
                    found.append({"text": letter, "size": size, "x0": x, "x1": x + 5})
                x += 5
        return found

    small = chars(("L", 10), ("ATE", 8), ("P", 10), ("AYMENT", 8))
    assert native._type_size(small) == 10
    assert native._type_size(chars(("LATE", 8), ("PAYMENT", 8))) == 8
    assert native._type_size(chars(("L", 10), ("ate", 8), ("P", 10), ("ayment", 8))) == 8  # no capitals
    assert native._type_size(chars(("T", 30), ("HE", 8), ("HARBOUR", 8))) == 8  # a large first letter
    assert native._type_size(chars(("T", 10), ("HE HARBOUR BOARD PAYS", 8))) == 8  # only the first is raised
    assert native._type_size(chars(("F", 10), ("EES", 8))) == 10
    assert native._type_size([{"text": "a"}]) is None


@pytest.mark.parametrize("label", ["Late payment. ", "3.1 Late payment. "])
def test_a_heading_above_a_text_that_starts_with_a_label_is_a_line_of_its_own(label):
    found = drawn(
        [("Fees for a berth", BOLD)], [(label, BOLD), ("The fee is that of the table.", ROMAN)], BODY
    )
    assert [one.bold for one in found] == [True, False, False]


@pytest.mark.parametrize(
    "font, bold, italic",
    [
        ("ABCDEF+NewCenturySchlbk-Bold", True, False),
        ("AvantGarde-Demi", True, False),
        ("HelveticaLTStd-Blk", True, False),
        ("HelveticaNeueLTStd-Bd", True, False),
        ("HelveticaNeueLTStd-BdIt", True, True),
        ("Arial,BoldItalic", True, True),
        ("Helvetica-Oblique", False, True),
        ("HelveticaNeueLTStd-It", False, True),
        ("TimesNewRomanPS-ItalicMT", False, True),
        ("TimesNewRomanPSMT", False, False),
        ("Digital-Roman", False, False),
        ("CMR10", False, False),
        ("", False, False),
    ],
)
def test_the_name_of_a_font_tells_its_look(font, bold, italic):
    char = {"text": "a", "fontname": font}
    assert (native.is_set_in(native.BOLD, [char]), native.is_set_in(native.ITALIC, [char])) == (bold, italic)


# ---- headings in the margin, bylines, small capitals, two sizes of text


def in_margin(*names: str, **look) -> list[dict]:
    """A page with each name on the left of a text of its own, level with its first line."""
    rows, y = [], 60.0
    for name in names:
        rows.append(line(name, x=50.0, y=y, **look))
        rows += [line(one, x=170.0, y=y + STEP * n) for n, one in enumerate(TEXT)]
        y += STEP * len(TEXT) + 10
    return rows


@pytest.mark.parametrize("look", [{"bold": True}, {"size": 14.0}, {}])
def test_headings_in_the_margin(look):
    names = ["PROFILE", "EMPLOYMENT", "SCHOOLS"]
    assert headings(in_margin(*names, **look)) == names


@pytest.mark.parametrize(
    "names",
    [
        ["TIP", "NOTE", "WARNING"],  # what stands in pictures beside a text
        ["HINWEIS", "ACHTUNG!"],
        ["Nota", "Atención"],
        ["BERTH", "BERTH", "BERTH"],  # the same each time
        ["PROFILE"],  # one alone may be such a mark
    ],
)
def test_marks_beside_paragraphs_are_no_headings(names):
    assert headings(in_margin(*names, bold=True)) == []


def test_the_labels_of_a_scanned_form_are_no_headings_in_a_margin():
    """On a scan nothing says how a margin is set, and each row of a form begins at one place."""
    rows = [row | {"size": None} for row in text()]
    for name, value in (("SURNAME", "Marsh"), ("DATE OF BIRTH", "12 March 1984"), ("BERTH", "North 4")):
        rows += [line(name, size=None, gap=10.0), line(value, size=None, x=300.0, gap=-STEP)]
    assert headings(rows) == []


@pytest.mark.parametrize("gap", [0.0, 8.0])
def test_who_wrote_a_text_is_no_heading(gap):
    title = line("The harbour after the storm", size=16.0)
    byline = line("By Alex Marsh", bold=True, gap=gap)
    assert headings([title, byline, *text(), *text()]) == [title["text"]]


def test_who_wrote_an_article_is_no_heading_where_the_small_headings_look_alike():
    title = line("The harbour after the storm", size=26.0)
    byline, small = line("By Alex Marsh", bold=True), line("Who pays", bold=True, gap=8.0)
    assert headings([title, byline, *text(), small, *text()]) == [title["text"], small["text"]]


@pytest.mark.parametrize(
    "names",
    [
        ["By Phone", "By Post"],
        ["By Mutual Agreement", "For Cause"],
        ["By Bank Transfer", "By Direct Debit"],  # each could be a name; the second stands below a text
    ],
)
def test_a_heading_that_begins_with_by(names):
    rows = [line("How to pay", size=14.0)]
    for name in names:
        rows += [line(name, bold=True, gap=8.0), *text(gap=2.0)]
    assert headings(rows) == ["How to pay", *names]


@pytest.mark.parametrize("size", [12.0, 26.0])
@pytest.mark.parametrize(
    "name",
    [
        "Annual Report and Financial Statements",
        "Fire Safety & Emergency Procedures",
        "Balance Sheet, Income Statement and Cash Flow",
        "Risk Management and Internal Control¹",
    ],
)
def test_a_heading_of_pairs_of_words_below_another_is_no_list_of_authors(name, size):
    title = line("Harbour Holdings Limited", bold=True, size=14.0)
    rows = [title, line(name, size=size, gap=8.0), *text(), *text()]
    assert headings(rows) == [title["text"], name]


def test_the_names_of_the_authors_below_a_title_are_no_heading():
    title = line("The harbour after the storm", size=16.0)
    names = line("Alex Marsh¹, Kim Heron² and Sam de Vries¹", size=12.0, gap=8.0)
    assert headings([title, names, *text(), *text()]) == [title["text"]]
    # Where no names stand, a second line in larger type is a heading.
    other = line("What the council paid for", size=12.0, gap=8.0)
    assert headings([title, other, *text(), *text()]) == [title["text"], other["text"]]


def test_a_line_in_italics_that_closes_a_paragraph_is_no_heading():
    details = line("Long quay, free", italic=True)
    rows = [*text(), details, *text(), details, *text()]
    assert headings(rows) == []
    # With white above it, it belongs to what follows.
    assert headings([*text(), details | {"gap": 8.0}, *text(gap=0.0)]) == [details["text"]]


ANSWERS = [
    [
        "Sign in to your account and choose details",
        "or ring our customer service centre between",
        "nine and five.",
    ],
    ["Yes, you can."],
]


@pytest.mark.parametrize("answer", ANSWERS)
def test_questions_in_larger_type_are_no_text_of_their_page(answer):
    """There may be more lines of them than lines of an answer that are as long."""
    rows = []
    for n in range(12):
        rows += [line(f"How do I change berth {n}?", size=14.0, gap=8.0), *[line(one) for one in answer]]
    assert len(headings(rows)) == 12


def test_the_text_of_a_page_is_no_heading_where_the_rest_is_set_smaller():
    """A list of books, and more lines of an index in smaller type on the next page."""
    books = [line(f"Marsh, Alex. Fees for a Berth. Port Elm, {1960 + n}.", gap=8.0) for n in range(12)]
    index = [line(f"berths in the north basin, fees for, {n}", size=8.0) for n in range(40)]
    assert headings([line("Books", size=14.0), *books], index) == ["Books"]


NAMES = ["Fees for a berth", "Quiet hours", "Repairs on deck"]
LISTED = [line(name, bold=True, gap=20.0) for name in NAMES]
PARTS = [row for name in NAMES for row in (line(name, bold=True, gap=20.0), *text())]


@pytest.mark.parametrize("name", ["Article", "Step", "ANNEX"])
def test_headings_that_are_counted_are_no_contents_list(name):
    """Each ends in a number that goes up, all at one place, as the entries of a list do."""
    parts = [f"{name} {k}" for k in (1, 2, 3, 4)]
    assert headings([row for part in parts for row in (line(part, bold=True, gap=20.0), *text())]) == parts


def test_the_entries_below_a_second_title_of_the_contents_are_none():
    """A cover sheet can name the list as well."""
    cover = [*text(), line("Contents", bold=True, gap=20.0)]
    contents = [line("Contents", bold=True), *LISTED]
    assert headings(cover, contents, PARTS) == ["Contents", "Contents", *NAMES]


def test_a_contents_list_whose_title_runs_over_its_pages():
    """The title is a running header then, and stays once. What stands below it on each page is still the list."""
    contents = [line("Contents", bold=True), *LISTED]
    more = [line("Contents", bold=True), *(line(f"Annex {k}", bold=True, gap=20.0) for k in (1, 2, 3))]
    annexes = [row for k in (1, 2, 3) for row in (line(f"Annex {k}", bold=True, gap=20.0), *text())]
    assert headings(contents, more, PARTS, annexes) == ["Contents", *NAMES, "Annex 1", "Annex 2", "Annex 3"]
    titled = [line("Contents", bold=True), line("TABLE OF CONTENTS", bold=True, gap=20.0), *LISTED]
    shown = headings(titled, more, PARTS, annexes)
    titles = ["Contents", "TABLE OF CONTENTS", "Contents"]
    assert shown == [*titles, *NAMES, "Annex 1", "Annex 2", "Annex 3"]


@pytest.mark.parametrize(
    "label",
    [line("4. Name of the vessel"), line("NAME OF THE VESSEL"), line("Name of the vessel", italic=True)],
)
def test_the_label_of_a_form_field_is_no_heading(label):
    """What is typed below it is an answer, and no text of its own."""
    typed = line("Grey Heron", source="pdf-form", size=None)
    assert headings(text() + [label | {"gap": 20.0}, line("It is sent to the office.")] + text()) != []
    assert headings(text() + [label | {"gap": 20.0}, typed] + text()) == []


def test_the_title_of_a_part_of_a_form_is_a_heading():
    typed = line("Grey Heron", source="pdf-form", size=None)
    part = line("Part II. The vessel", bold=True, gap=20.0)
    assert headings(text() + [part, typed] + text()) == ["Part II. The vessel"]


# ---- time


def mixed(count: int, *rows: dict) -> list[dict]:
    return [dict(row) for _ in range(count) for row in rows]


LARGE = {"size": 20.0}
SLOW = {
    "one long line": lambda n: mixed(n // 100, line("a-" * 20_000)),
    "long capitals": lambda n: mixed(n // 100, line("A " * 20_000)),
    "a number before blanks": lambda n: mixed(
        n // 100, line("3. Fees", gap=20.0), line("1." + " " * 40_000 + "!")
    ),
    "one title": lambda n: mixed(n, line("The register of berths,", **LARGE)),
    "many titles": lambda n: mixed(n, line("The register of all berths", **LARGE), line("It is kept.")),
    "one part": lambda n: mixed(n, line("ARTICLE 1", gap=20.0), line("FEES")),
    "contents lists": lambda n: mixed(n, line("CONTENTS", gap=20.0), line("FEES FOR ALL", gap=20.0)),
    "a few wide lines": lambda n: mixed(n, *mixed(6, line("A berth", x1=200)), line("A berth", x1=500)),
    "short lists": lambda n: mixed(n, *(line(f"Berth {k} .... {k}") for k in (1, 2, 3)), line("Berth 9 . 1")),
}


def seconds(rows: list[dict]) -> float:
    """The fastest of three passes over a page, in the time of the processor: it does not matter what else runs."""
    document = document_of(rows)
    times = []
    for _ in range(3):
        for one in document.lines():
            one.role = "body"
        start = time.process_time()
        structure.apply(document, Config())
        structure.levels(document)
        times.append(time.process_time() - start)
    return min(times)


@pytest.mark.timing
@pytest.mark.parametrize("shape", SLOW)
def test_the_time_grows_with_the_text(shape):
    """Nothing limits the time of this step, so no file may be made to take hours. Eight times the text takes
    8 to 11 times as long."""
    assert seconds(SLOW[shape](4_000)) < 24 * max(seconds(SLOW[shape](500)), 0.01)


def beside(count: int) -> list[dict]:
    """Headings in a margin, each beside its text and each at a place of its own."""
    rows = []
    for n in range(count // 2):
        x, y = 50.0 + 3 * n, 60.0 + 30 * n
        rows += [line(f"PART {n}", x=x, y=y, bold=True), line("It is kept in the office.", x=x + 120, y=y)]
    return rows


def sized(count: int, *rows: dict, step: float = 0.6) -> list[dict]:
    """The rows again and again, those in large or bold type in a size of their own each time."""
    return [
        row | {"size": row["size"] + step * n} if row["size"] > 10 or row.get("bold") else dict(row)
        for n in range(count // len(rows))
        for row in rows
    ]


BY = line("By Alex Marsh", bold=True)
LOOKS = {
    "margins at many places": beside,
    "bylines of many sizes": lambda n: sized(n, BY, line("It is kept.")),
    "titles of many sizes": lambda n: sized(
        n, line("The register of all berths", **LARGE), line("It is kept.")
    ),
    "bylines under titles": lambda n: sized(n, line("The register", size=9000.0), BY, line("It is kept.")),
}


@pytest.mark.timing
@pytest.mark.parametrize("shape", LOOKS)
def test_the_time_grows_with_the_looks(shape):
    """Fault E16: a file may give every line a look or a place of its own. Each was compared with every other, so
    32,000 of them took three minutes. Eight times the lines take 8 times as long."""
    # Eight times the lines took 9 to 17 times as long in 24 runs, and takes 64 times as long when each line is
    # held against every other.
    assert seconds(LOOKS[shape](16_000)) < 32 * max(seconds(LOOKS[shape](2_000)), 0.01)
