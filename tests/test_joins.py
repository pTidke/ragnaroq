"""What is joined when a document is cut: a paragraph over a page, a word divided at the end of a line, a table
over several pages. The lines of the document never change. Every text is invented."""

import re
import time

import pytest

from ragnaroq import Config
from ragnaroq.export import units
from ragnaroq.export.chunks import to_chunks
from ragnaroq.export.markdown import to_markdown
from ragnaroq.headings import runs_on
from ragnaroq.model import Box, Cell, Document, Engine, Figure, Flag, Line, Page, Source, Table
from ragnaroq.semantic.describe import describe
from ragnaroq.semantic.paragraphs import locate, paragraphs
from ragnaroq.structure import apply


def made(*pages, form: str = "pdf") -> Document:
    """A document whose pages hold these lines, each a text or (text, the fields it has of its own). A page can
    be given as a kind instead ("blank", "failed", "scanned"): it has no line."""
    found = []
    for number, lines in enumerate(pages, 1):
        kind = lines if isinstance(lines, str) else "native"
        page = Page(number=number, width=595, height=842, kind=kind)
        for order, given in enumerate([] if isinstance(lines, str) else lines):
            text, own = (given, {}) if isinstance(given, str) else given
            top = 300 + 14 * order  # far from where a header stands
            fields = {
                "box": Box(x0=56, top=top, x1=56 + 5 * len(text), bottom=top + 10),
                "raw": text,
                "text": text,
                "source": "native",
                "font_size": 10.0,
                "status": "accepted",
            }
            page.lines.append(Line(id=f"p{number}-l{order + 1}", page=number, order=order, **(fields | own)))
        found.append(page)
    document = Document(
        source=Source(sha256="0", bytes=1, filename="rules.pdf", pages=len(pages), format=form),
        engine=Engine(name="t", version="0", policy_version="0", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=found,
    )
    apply(document, Config())
    return document


def texts(document: Document) -> list[str]:
    return [para.text for para in paragraphs(document)]


# ---- a paragraph over a page


@pytest.mark.parametrize(
    "before, after, on",
    [
        ("The harbour council keeps", "a register of every vessel", True),
        ("The harbour council keeps,", "in its office, a register", True),
        ("the harbour council –", "as it was then called", True),
        ("every vessel (as listed)", "that enters the port", True),
        ("The harbour council keeps a register.", "every vessel is in it", False),
        ("Who keeps the register?", "the clerk", False),
        ("The fees are:", "a deposit and a fee", False),
        ("a deposit;", "a fee", False),
        ("the “register of the port.”", "every vessel is in it", False),
        ("(it is kept by the clerk.)", "every vessel is in it", False),
        ("« Le registre du port. »", "chaque navire", False),
        ("The harbour council keeps", "A register of every vessel", False),
        ("The harbour council keeps", "12 registers", False),
        ("The harbour council keeps", "", False),
        ("  The harbour council keeps  ", "  a register", True),
        ("On the last day the owner pays", "ii. the fee of the berth", False),
        ("The owner pays a deposit and", "b) the fee of the berth", False),
        ("The owner pays the fees, that is,", "e.g. the fee of the berth", True),
        ("The berths are open to a class", "a)", False),
    ],
)
def test_whether_a_line_goes_on(before, after, on):
    assert runs_on(before, after) is on


OVER = (
    ["The clerk opens at eight.", "The harbour council keeps"],
    ["a register of every vessel that enters.", "The clerk signs it."],
)


def test_a_paragraph_over_a_page_is_one_with_the_page_it_begins_on():
    document = made(*OVER)
    (para,) = paragraphs(document)
    assert para.page == 1 and "The harbour council keeps a register of every vessel" in para.text
    assert [span.line.id for span in para.spans] == ["p1-l1", "p1-l2", "p2-l1", "p2-l2"]


def test_a_chunk_of_a_joined_paragraph_names_both_pages():
    (chunk,) = to_chunks(made(*OVER), Config())
    assert chunk["metadata"]["cite"] == "rules.pdf, pp. 1–2"
    assert (chunk["metadata"]["page_first"], chunk["metadata"]["page_last"]) == (1, 2)
    assert [anchor["page"] for anchor in chunk["anchors"]] == [1, 2]
    assert [anchor["line_ids"] for anchor in chunk["anchors"]] == [["p1-l1", "p1-l2"], ["p2-l1", "p2-l2"]]


def test_the_lines_of_a_joined_paragraph_are_found_by_their_characters():
    document = made(*OVER)
    (para,) = paragraphs(document)
    start = para.text.index("keeps a register")
    found = locate(para, start, start + len("keeps a register"))
    assert [(line.id, line.text[a:b]) for line, a, b in found] == [
        ("p1-l2", "keeps"),
        ("p2-l1", "a register"),
    ]


def test_a_paragraph_can_go_on_over_several_pages():
    document = made(["The harbour council"], ["keeps a register"], ["of every vessel."], ["It is open."])
    assert texts(document) == ["The harbour council keeps a register of every vessel.", "It is open."]
    assert [para.page for para in paragraphs(document)] == [1, 4]


@pytest.mark.parametrize("between", ["blank", ["बंदरगाह के नियम"]])
def test_a_page_with_no_text_does_not_end_a_paragraph(between):
    document = made(["The harbour council keeps"], between, ["a register."])
    for line in document.pages[1].lines:
        line.excluded = "script:Deva"  # as `--exclude-script Deva` leaves it out
    assert texts(document) == ["The harbour council keeps a register."]


@pytest.mark.parametrize("kind", ["failed", "scanned", "native"])
def test_a_page_that_was_not_read_ends_a_paragraph(kind):
    document = made(["The harbour council keeps"], kind, ["a register."])
    assert texts(document) == ["The harbour council keeps", "a register."]


@pytest.mark.parametrize(
    "own",
    [
        {"role": "heading"},
        {"role": "table", "table_id": "p2-t1"},
        {"font_size": 7.0},  # a note at the foot of the page before, or a caption after it
        {"status": "blocked"},  # it would take the page before out of the chunks as well
    ],
)
def test_what_does_not_go_on(own):
    document = made(["The harbour council keeps"], [("a register of every vessel", own)])
    assert len(list(units(document))) == 2


def test_two_blocked_halves_are_one_paragraph():
    blocked = {"status": "blocked"}
    document = made([("The harbour council keeps", blocked)], [("a register.", blocked)])
    assert len(list(units(document))) == 1


def test_only_the_paragraphs_of_a_pdf_go_on_over_a_page():
    """A slide and a sheet are pages too."""
    document = made(["The harbour council keeps"], ["a register."], form="pptx")
    assert texts(document) == ["The harbour council keeps", "a register."]


def test_a_line_with_no_letter_goes_on_too():
    assert texts(made(["1,250"], ["for each berth."])) == ["1,250 for each berth."]


def test_a_line_of_another_script_does_not_go_on():
    assert len(texts(made(["बंदरगाह का रजिस्टर"], ["a register."]))) == 2


def test_figures_keep_their_places_around_a_joined_paragraph():
    document = made(["The harbour council keeps"], ["a register.", ("Berths", {"role": "heading"})])
    for page, order in ((1, 1), (2, 0), (2, 1)):
        figure = Figure(
            id=f"f{page}{order}", page=page, order=order, anchor=document.pages[page - 1].lines[0].anchor
        )
        document.pages[page - 1].figures.append(figure)
    shown = [unit.figure.id if unit.figure else unit.text for unit in units(document)]
    assert shown == ["The harbour council keeps a register.", "f11", "f20", "f21", "Berths"]


def test_the_markdown_names_every_page_once():
    lines = ["The harbour council"], ["keeps a register"], ["of every vessel.", "It is open."], ["The end."]
    text = to_markdown(made(*lines))
    assert re.findall(r"<!-- page (\d) -->", text) == ["1", "2", "3", "4"]
    assert "The harbour council keeps a register of every vessel. It is open.\n\n<!-- page 2 -->" in text
    assert text.index("<!-- page 4 -->") < text.index("The end.")


def test_a_joined_paragraph_that_ends_a_document_leaves_the_marks_of_its_pages():
    text = to_markdown(made(["The harbour council keeps"], ["a register."]))
    assert re.findall(r"<!-- page (\d) -->", text) == ["1", "2"]


@pytest.mark.timing
def test_joining_takes_time_in_line_with_the_pages():
    def seconds(count: int) -> float:
        document = made(*[["the harbour council keeps", "a register of every vessel"]] * count)
        times = []
        for _ in range(3):
            start = time.perf_counter()
            assert len(list(units(document))) == 1
            times.append(time.perf_counter() - start)
        return min(times)

    assert seconds(4_000) < 24 * max(seconds(500), 0.01)


# ---- a word divided at the end of a line


def first(*pages) -> str:
    """The text of the first paragraph of a document whose pages hold these lines."""
    return texts(made(*pages))[0]


DIVIDES = ["The regis-", "ter of the coun-", "cil and its berths. The register is that of the council."]


@pytest.mark.parametrize(
    "lines, elsewhere, wanted",
    [
        (["It holds infor-", "mation on vessels."], ["The information is public."], "information"),
        (["It holds infor-", "mation on vessels."], ["Information is public."], "information"),
        (["INFOR-", "MATION on vessels."], ["The information is public."], "INFORMATION"),
        (["Every berth-", "holder pays."], ["A berth-holder pays the fee."], "berth-holder"),
        (["Every berth-", "holder pays."], ["Berth-holders pay. The BERTH-HOLDER pays."], "berth-holder"),
        (
            ["Every berth-", "holder pays."],
            ["A berthholder pays, a berth-holder and a berth-holder."],
            "berth-holder",
        ),
        (
            ["Every berth-", "holder pays."],
            ["A berth-holder pays, a berthholder and a berthholder."],
            "berthholder",
        ),
        (["The quay is re-", "opened."], ["It re\u2010opened in May."], "re-opened"),
        (["The clerk co-oper-", "ates."], ["Nobody co-operates."], "co-operates"),
        (["The owner’s re-", "ply is late."], ["A reply is due."], "reply"),
        (
            ["Fees for non-", "payment."],
            ["Each nonpayment is noted, and a well-kept register."],
            "nonpayment",
        ),
        (["It is open to the pub-", "lic. It closes at ten."], ["The public pays nothing."], "public. It"),
    ],
)
def test_the_words_of_the_document_say_whether_a_hyphen_stays(lines, elsewhere, wanted):
    assert wanted in first(lines, elsewhere)


def test_a_document_that_divides_no_words_keeps_the_hyphen_it_cannot_judge():
    assert first(["Each quay-", "side berth is open."]) == "Each quay-side berth is open."


def test_a_document_that_divides_words_leaves_out_the_hyphen_it_cannot_judge():
    assert first(["Each quay-", "side berth is open."], DIVIDES) == "Each quayside berth is open."


def test_a_document_whose_lines_often_end_in_a_hyphen_divides_words():
    """Too short to hold its words twice, as one page of a printed book is."""
    lines = ["A har-", "bour mas-", "ter reg-", "isters each vessel."]
    assert first(lines) == "A harbour master registers each vessel."
    assert first(lines[2:]) == "ter reg-isters each vessel."


@pytest.mark.parametrize("half", ["self", "Well", "non", "half", "two", "CROSS"])
def test_some_words_keep_their_hyphen_when_nothing_else_decides(half):
    after = "BERTHED" if half.isupper() else "berthed"
    assert first([f"A {half}-", f"{after} vessel."], DIVIDES) == f"A {half}-{after} vessel."


@pytest.mark.parametrize(
    "lines, wanted",
    [
        (["A non-", "Federal berth."], "A non-Federal berth."),
        (["An IP-", "based register."], "An IP-based register."),
        (["A 24-", "hour watch."], "A 24-hour watch."),
        (["It holds radium-", "226."], "It holds radium-226."),
        (["Due on 2026-12-", "31 at noon."], "Due on 2026-12-31 at noon."),
        (["Due on 2026-12-", "31. It is"], "Due on 2026-12-31. It is"),
    ],
)
def test_a_hyphen_before_a_number_or_a_capital_stays_and_the_space_goes(lines, wanted):
    assert first(lines, DIVIDES) == wanted


@pytest.mark.parametrize("pages", [[], [DIVIDES]])
@pytest.mark.parametrize(
    "lines, wanted",
    [
        (["Each medium-", "and long-term berth."], "Each medium- and long-term berth."),
        (["In mid-", "or late June."], "In mid- or late June."),
        (["A 10-", "to 12-foot boat."], "A 10- to 12-foot boat."),
        (["Die Ein-", "und Ausfahrt."], "Die Ein- und Ausfahrt."),
        (["La época pre-", "y posguerra."], "La época pre- y posguerra."),
    ],
)
def test_a_hyphen_that_stands_for_a_part_of_a_later_word_keeps_its_space(lines, wanted, pages):
    assert first(lines, *pages) == wanted


def test_a_word_that_ends_like_one_that_joins_is_put_together():
    """The document writes it elsewhere."""
    assert first(["Each pho-", "to is kept."], ["The photo is old."], DIVIDES) == "Each photo is kept."
    assert first(["Each isl-", "and is free."], ["The island is small."], DIVIDES) == "Each island is free."


@pytest.mark.parametrize(
    "lines, wanted",
    [
        (
            ["See www.harbour.example/annual-", "report for it."],
            "See www.harbour.example/annual-report for it.",
        ),
        (["Write to north-", "quay@harbour.example today."], "Write to north-quay@harbour.example today."),
        (["Fill in form AB-", "CD at the desk."], "Fill in form AB-CD at the desk."),
        (["The council's INFOR-", "MATION office"], "The council's INFORMATION office"),
    ],
)
def test_an_address_and_a_code_keep_their_hyphen(lines, wanted):
    assert first(lines, DIVIDES) == wanted


def test_an_address_is_divided_like_a_word_that_the_document_writes():
    lines = ["See www.harbour.example/coun-", "cil_register for it."]
    assert first(lines, DIVIDES) == "See www.harbour.example/council_register for it."


@pytest.mark.parametrize(
    "lines",
    [
        ["The clerk -", "as he is called - signs."],
        ["The clerk--", "as he is called--signs."],
        ["The clerk –", "as he is called – signs."],
        ["From 2024–", "2025 on."],
        ["Copies go to-", "(the clerk) and others."],
        ["Copies go to-", "1. the clerk"],
        ["Copies go to-", "a) the clerk"],
        ["Copies go to-", "ii. the clerk"],
        ["Copies go to-", "बंदरगाह का कार्यालय"],
        ["-", "as he is called."],
        ["(a)-", "as he is called."],
    ],
)
def test_other_lines_stand_apart(lines):
    assert first(lines, DIVIDES) == " ".join(lines)


def test_lines_that_do_not_belong_together_stay_apart():
    """Two columns that were read across: the end of a line on the right, and the start of the next on the left."""
    halves = "har-tion reg-bour vis-ister ves-itor own-sel mas-er coun-ter not-cil not-ice fish-ing berth-ice quay-ing"
    lines = ["The"]
    for left, right in (pair.split("-") for pair in halves.split()):
        lines[-1] += f" words of the {left}-"
        lines.append(f"{right} and more")
    text = first([*lines, "The notice is read by all."])
    assert "har- tion" in text and "vis- ister" in text and "quay- ing" in text
    assert "the notice and more" in text  # a word of the document all the same


def test_a_soft_hyphen_goes():
    assert first(["Each quay\u00ad", "side berth is open."]) == "Each quayside berth is open."


def test_a_soft_hyphen_that_the_file_uses_for_every_hyphen_is_one():
    """Some fonts name their hyphen so. It then stands inside the lines as well."""
    lines = ["Each quay\u00ad", "side berth is a well\u00adkept one."]
    assert first(lines) == "Each quay\u00adside berth is a well\u00adkept one."


def test_only_a_pdf_divides_words_at_the_end_of_a_line():
    document = made(["The infor-", "mation."], ["The information."], form="docx")
    assert texts(document)[0] == "The infor- mation."


def test_a_word_divided_by_the_end_of_a_page_is_whole():
    assert first(["The council keeps infor-"], ["mation on vessels.", "Information is public."]) == (
        "The council keeps information on vessels. Information is public."
    )


def test_every_character_of_a_joined_text_is_found_in_its_line():
    lines = ["  The infor-  ", "mation of the non-", "Federal berth", " is well-", "kept.", "Information."]
    (para,) = paragraphs(made(lines))
    assert para.text == "The information of the non-Federal berth is well-kept. Information."
    for k, letter in enumerate(para.text):
        found = [line.text[a:b] for line, a, b in locate(para, k, k + 1)]
        assert found == ([letter] if letter != " " or found else []), k
    for start in range(len(para.text)):
        for end in range(start + 1, len(para.text) + 1):
            held = "".join(line.text[a:b] for line, a, b in locate(para, start, end))
            assert held.replace(" ", "") == para.text[start:end].replace(" ", "")
    assert [para.text[k:].split()[0] for k in para.joins] == ["mation", "Federal", "kept."]


def test_no_sentence_begins_within_a_word():
    """A line that begins with a number, as the item of a list does, begins a sentence, but not in a date."""
    (para,) = paragraphs(made(["Due on 2026-12-", "31. It is the last day.", "2. The fee is due."]))
    assert para.breaks == (para.text.index("2. The fee"),)


def test_a_chunk_says_that_a_word_was_put_together():
    (chunk,) = to_chunks(made(["It holds infor-", "mation. Information is public."]), Config())
    assert chunk["text"] == "It holds information. Information is public."
    assert chunk["metadata"]["rules"] == "chunk.joined-word"
    (chunk,) = to_chunks(made(["It holds a self-", "service berth."]), Config())
    assert chunk["text"] == "It holds a self-service berth." and chunk["metadata"]["rules"] == ""


def test_only_the_chunk_that_holds_the_word_says_so():
    filler = [f"The berth of vessel number {n} is open to every owner who pays." for n in range(60)]
    document = made([*filler, "It holds infor-", "mation. Information is public.", *filler])
    chunks = to_chunks(document, Config())
    assert len(chunks) > 3 and any("It holds information." in chunk["text"] for chunk in chunks)
    for chunk in chunks:
        joined = "It holds information." in chunk["text"]
        assert ("chunk.joined-word" in chunk["metadata"]["rules"]) is joined


def test_a_line_that_lacks_only_its_hyphen_is_a_whole_line():
    """Its chunk is cited, and keeps its id, as the chunk of whole lines that it is."""
    (chunk,) = to_chunks(made(["It holds infor-", "mation. Information is public."]), Config())
    (anchor,) = chunk["anchors"]
    assert "chars" not in anchor and anchor["line_ids"] == ["p1-l1", "p1-l2"]


def test_the_markdown_joins_words_as_the_chunks_do():
    text = to_markdown(made(["It holds <infor-", "mation> and a non-", "Federal berth. Information."]))
    assert "It holds \\<information\\> and a non-Federal berth. Information." in text


def test_no_line_changes():
    document = made(["It holds infor-", "mation."], ["Information is public."])
    before = document.model_dump_json()
    to_chunks(document, Config()), to_markdown(document)
    assert document.model_dump_json() == before


@pytest.mark.timing
@pytest.mark.parametrize(
    "line", ["the infor-", "a-" * 20_000, "b" * 40_000 + "-", "-" * 40_000, "a’" * 20_000 + "-"]
)
def test_words_are_joined_in_time_in_line_with_the_text(line):
    def seconds(count: int) -> float:
        document = made([line] * count)
        times = []
        for _ in range(3):
            start = time.perf_counter()
            paragraphs(document)
            times.append(time.perf_counter() - start)
        return min(times)

    few, many = (500, 4_000) if len(line) < 100 else (5, 40)
    assert seconds(many) < 24 * max(seconds(few), 0.01)


# ---- a table over several pages

HEAD = ["Vessel", "Length", "Fee"]
EDGES = (56.0, 166.0, 276.0, 386.0)  # where the columns begin, and where the last one ends


def berths(first: int, last: int) -> list[list[str]]:
    return [[f"Vessel {n}", f"{n + 5}.0 m", f"{n * 110:,}"] for n in range(first, last + 1)]


def grid(page: Page, rows: list[list[str | None]], top: float, edges=EDGES) -> float:
    """Put a table on a page as the reader of PDFs does, a line for each row and a box for each cell. None is a cell
    that the one on its left spans. The height where it ends."""
    table = Table(id=f"p{page.number}-t{len(page.tables) + 1}", page=page.number, rows=0, columns=0, cells=[])
    table.rows, table.columns = len(rows), len(edges) - 1
    table.box = Box(x0=edges[0], top=top, x1=edges[-1], bottom=top + 20 * len(rows))
    for r, row in enumerate(rows):
        y = top + 20 * r
        for c, text in enumerate(row):
            box = Box(x0=edges[c], top=y, x1=edges[c + 1], bottom=y + 20)
            table.cells.append(Cell(row=r, column=c, text=text, box=None if text is None else box))
        text = " ".join(filter(None, row))
        if text:
            order, box = len(page.lines), Box(x0=edges[0] + 6, top=y + 5, x1=edges[-1] - 6, bottom=y + 15)
            page.lines.append(
                Line(
                    id=f"p{page.number}-l{order + 1}",
                    page=page.number,
                    order=order,
                    box=box,
                    raw=text,
                    text=text,
                    source="native",
                    font_size=9.0,
                    role="table",
                    table_id=table.id,
                )
            )
    page.tables.append(table)
    return top + 20 * len(rows)


def tabled(*pages, top: float = 100, edges=EDGES, form: str = "pdf") -> Document:
    """A document whose pages hold these tables (lists of rows) and lines, from `top` down. A number says how far down
    what follows it stands, and a tuple where the columns of the tables after it stand."""
    document = made(*([] if isinstance(page, list) else page for page in pages), form=form)
    for page, given in zip(document.pages, pages, strict=True):
        y, at = float(top), edges
        for one in given if isinstance(given, list) else []:
            if isinstance(one, tuple):
                at = one
            elif isinstance(one, int):
                y = float(one)
            elif isinstance(one, list):
                y = grid(page, one, y, at)
            else:
                order = len(page.lines)
                page.lines.append(
                    Line(
                        id=f"p{page.number}-l{order + 1}",
                        page=page.number,
                        order=order,
                        box=Box(x0=56, top=y + 5, x1=56 + 5 * len(one), bottom=y + 15),
                        raw=one,
                        text=one,
                        source="native",
                        font_size=10.0,
                    )
                )
                y += 20
    apply(document, Config())
    return document


def without_lines(document: Document) -> Document:
    """The document with tables that have no ruled lines: each cell is as large as its words. The first column
    begins at its left edge, and the others end at their right one."""
    for table in (table for page in document.pages for table in page.tables):
        for cell in table.cells:
            box, width = cell.box, 5 * len(cell.text)
            box.top, box.bottom = box.top + 5, box.bottom - 5
            if cell.column:
                box.x0 = box.x1 - width
            else:
                box.x1 = box.x0 + width
        boxes = [cell.box for cell in table.cells]
        table.box = Box(
            x0=min(box.x0 for box in boxes),
            top=min(box.top for box in boxes),
            x1=max(box.x1 for box in boxes),
            bottom=max(box.bottom for box in boxes),
        )
    apply(document, Config())
    return document


def continued(document: Document) -> list[str | None]:
    return [table.continues for page in document.pages for table in page.tables]


def tables_of(document: Document) -> list[Table]:
    return [unit.table for unit in units(document) if unit.table]


FULL = [HEAD, *berths(1, 30)]  # from 100 to 720 of a page of 842
WHOLE = "The clerk keeps the register of the port, and every owner may read it there."


def test_a_table_goes_on_from_the_page_before():
    document = tabled([FULL], [berths(31, 60)], [berths(61, 64)])
    assert continued(document) == [None, "p1-t1", "p2-t1"]
    (table,) = tables_of(document)
    assert (table.id, table.page, table.rows, table.columns) == ("p1-t1", 1, 65, 3)


@pytest.mark.parametrize(
    "pages",
    [
        ([FULL, "Fees are due in May."], [berths(31, 40)]),
        ([FULL], ["Fees of small vessels", berths(31, 40)]),
        ([FULL], [WHOLE], [berths(31, 40)]),
        ([FULL], "failed", [berths(31, 40)]),
        ([FULL], [EDGES[:-1], [row[:2] for row in berths(31, 40)]]),
        ([FULL], [(56.0, 166.0, 280.0, 386.0), berths(31, 40)]),
        ([FULL], [(56.0, 166.0, 276.0, 390.0), berths(31, 40)]),
        ([FULL], [(60.0, 170.0, 280.0, 390.0), berths(31, 40)]),
    ],
)
def test_another_table_is_a_table_of_its_own(pages):
    """A line between them, a page that says something else or cannot be read, other columns."""
    document = tabled(*pages)
    assert not any(continued(document)) and len(tables_of(document)) == 2


@pytest.mark.parametrize(
    "pages",
    [
        ([FULL], "blank", [berths(31, 40)]),
        ([FULL], [(58.9, 163.1, 279.0, 386.0), berths(31, 40)]),
        ([[*FULL, ["", "", ""]]], [berths(31, 40)]),
    ],
)
def test_a_table_goes_on_all_the_same(pages):
    """Over a page with nothing on it, with columns that stand within three points, after an empty row."""
    assert continued(tabled(*pages)) == [None, "p1-t1"]


def test_running_headers_do_not_end_a_table():
    def page(number: int, *held):
        return [20, "Rules for the use of the harbour", 100, *held, 800, f"Page {number}"]

    document = tabled(page(1, FULL), page(2, berths(31, 60)), page(3, berths(61, 64)))
    assert continued(document) == [None, "p1-t1", "p2-t1"]
    document = tabled(page(1, FULL), page(2, berths(31, 60)))
    apply(document, Config(drop_furniture=False))
    assert continued(document) == [None, None]


@pytest.mark.parametrize("ruled", [True, False])
@pytest.mark.parametrize(
    "ends, begins, on",
    [
        (700, 100, True),  # as far down as the text of the other pages
        (640, 100, False),  # there was room for more rows, so the table ended there
        (300, 100, False),
        (700, 120, True),
        (700, 400, False),  # below a picture, or in the middle of its page
    ],
)
def test_the_page_must_be_what_cuts_a_table_without_a_header_on_each_page(ends, begins, on, ruled):
    """Word makes every table as wide as the text, so two that follow each other can have the same columns."""
    text = [WHOLE for _ in range(31)]
    rows = (ends - 100) // 20
    document = tabled(text, text, [berths(1, rows)], [begins, berths(rows + 1, rows + 9)], text)
    if not ruled:
        without_lines(document)
    assert continued(document) == [None, "p3-t1" if on else None]


@pytest.mark.parametrize(
    "edges, on",
    [
        (EDGES, True),
        ((58.0, 163.5, 278.5, 384.0), True),
        ((56.0, 166.0, 286.0, 386.0), False),  # the second column stands elsewhere
        ((60.0, 166.0, 276.0, 386.0), False),  # and here the first begins elsewhere
    ],
)
def test_columns_without_lines_are_the_same_when_their_words_stand_under_each_other(edges, on):
    """A fee of six signs begins further left than one of five, and ends where that does."""
    document = without_lines(tabled([FULL], [edges, berths(91, 120)]))
    assert continued(document) == [None, "p1-t1" if on else None]


def test_the_names_of_rows_may_be_set_in():
    """Most rows of the second page are parts of one above them."""
    document = without_lines(tabled([FULL], [berths(91, 120)]))
    for cell in document.pages[1].tables[0].cells:
        if cell.column == 0 and cell.row % 3:
            cell.box.x0, cell.box.x1 = cell.box.x0 + 12, cell.box.x1 + 12
    apply(document, Config())
    assert continued(document) == [None, "p1-t1"]


def test_columns_without_lines_may_be_centred():
    document = without_lines(tabled([FULL], [berths(91, 120)]))
    for page in document.pages:
        for cell in page.tables[0].cells:
            if cell.column == 2:
                cell.box.x0, cell.box.x1 = 331 - 2.5 * len(cell.text), 331 + 2.5 * len(cell.text)
    apply(document, Config())
    assert continued(document) == [None, "p1-t1"]


def test_a_table_that_ends_in_the_middle_of_its_page_was_not_cut_there():
    """Also where no page is full, and nothing shows how far down the text of one goes."""
    assert continued(tabled([berths(1, 9)], [berths(10, 12)])) == [None, None]
    assert continued(tabled([berths(1, 28)], [berths(29, 31)])) == [None, "p1-t1"]


def test_pages_that_end_early_do_not_say_how_much_room_a_page_has():
    """Most pages of a paper are not full when each of its parts begins on a page of its own."""
    full, short = [WHOLE for _ in range(31)], [WHOLE for _ in range(27)]
    document = tabled(full, full, short, short, short, [berths(1, 27)], [berths(28, 36)])
    assert continued(document) == [None, None]


def test_a_row_that_had_no_room_goes_to_the_next_page():
    """The row is so high that the page before ends far above the others."""
    text = [WHOLE for _ in range(31)]
    document = tabled(text, text, [berths(1, 10)], [berths(11, 12)], text)
    assert continued(document) == [None, None]
    for cell in document.pages[3].tables[0].cells:
        cell.box.top += 500 if cell.row else 0
        cell.box.bottom += 500
    apply(document, Config())
    assert continued(document) == [None, "p3-t1"]


def test_a_header_that_stands_there_again_says_that_a_table_goes_on():
    """Wherever the page before ended: under one header, or under two that say the same, the rows mean the same."""
    text = [WHOLE for _ in range(31)]
    document = tabled(text, text, [[HEAD, *berths(1, 5)]], [[HEAD, *berths(6, 9)]], text)
    assert continued(document) == [None, "p3-t1"]
    empty = ["", "", ""]
    document = tabled(text, text, [[empty, *berths(1, 5)]], [[empty, *berths(6, 9)]], text)
    assert continued(document) == [None, None]


def test_a_page_is_compared_with_the_pages_of_its_size():
    """A table on two pages that lie on their side, in a paper whose other pages stand: their text ends elsewhere."""
    text = [WHOLE for _ in range(33)]
    document = tabled(text, text, text, [berths(1, 19)], [berths(20, 30)])
    assert continued(document) == [None, None]
    for page in document.pages[3:]:
        page.width, page.height = 842, 595
    apply(document, Config())
    assert continued(document) == [None, "p4-t1"]


def test_only_a_pdf_has_tables_that_go_on():
    document = tabled([FULL], [berths(31, 40)], form="docx")
    assert not any(continued(document)) and len(tables_of(document)) == 2


def test_joining_tables_again_gives_the_same():
    document = tabled([FULL], [berths(31, 60)], [WHOLE, berths(61, 64)])
    once = document.model_dump_json()
    document.pages[2].tables[0].continues = "p9-t9"
    apply(document, Config())
    assert document.model_dump_json() == once


@pytest.mark.parametrize("header", [True, False])
def test_the_rows_of_every_page_stand_under_one_header(header):
    more = [[" Vessel", "Length ", "Fee"]] if header else []
    document = tabled([FULL], [[*more, *berths(31, 60)]], [[*more, *berths(61, 64)]])
    (unit,) = [unit for unit in units(document) if unit.table]
    rows: dict[int, list] = {}
    for cell in unit.table.cells:
        rows.setdefault(cell.row, []).append(cell)
    assert [[cell.text for cell in rows[row]] for row in sorted(rows)] == [HEAD, *berths(1, 64)]
    assert unit.table.rows == 65 and unit.table.continues is None
    # each cell and each line keeps the page it stands on, the line of a repeated header too
    pages = [{cell.anchor.page for cell in rows[row]} for row in (0, 1, 30, 31, 60, 61)]
    assert pages == [{1}, {1}, {1}, {2}, {2}, {3}]
    assert all(
        cell.anchor.box == (cell.box.x0, cell.box.top, cell.box.x1, cell.box.bottom) for cell in rows[31]
    )
    assert [line.id for line in unit.lines] == [line.id for line in document.lines()]


def test_a_row_like_the_header_is_dropped_only_where_a_page_begins():
    document = tabled([FULL], [[*berths(31, 32), HEAD, *berths(33, 34)]])
    (table,) = tables_of(document)
    assert table.rows == 36 and [cell.text for cell in table.cells if cell.row == 33] == HEAD


def test_the_document_keeps_its_tables_as_they_were_read():
    document = tabled([FULL], [[HEAD, *berths(31, 40)]])
    before = document.model_dump_json()
    list(units(document)), describe(document), to_chunks(document, Config()), to_markdown(document)
    assert document.model_dump_json() == before


def test_a_table_over_two_pages_is_one_chunk_with_one_summary():
    # with text enough around it that the document is not one chunk
    text = [WHOLE for _ in range(24)]
    document = tabled([*text, [HEAD, *berths(1, 6)]], [berths(7, 9), *text])
    chunks = to_chunks(document, Config())
    table, summary = (chunk for chunk in chunks if chunk["metadata"]["kind"] != "text")
    assert (table["metadata"]["kind"], summary["metadata"]["kind"]) == ("table", "summary")
    assert table["text"].count("\n") == 10 and "| Vessel 9 | 14.0 m | 990 |" in table["text"]
    assert "Length: 14.0 m; " in table["embedding_text"] and "Fee: 990" in table["embedding_text"]
    assert ": 9 rows; columns Vessel, Length, Fee; range pp. 1–2" in summary["text"]
    for chunk in (table, summary):
        assert chunk["metadata"]["cite"] == "rules.pdf, pp. 1–2"
        assert (chunk["metadata"]["page_first"], chunk["metadata"]["page_last"]) == (1, 2)
        assert [(anchor["page"], len(anchor["line_ids"])) for anchor in chunk["anchors"]] == [(1, 7), (2, 3)]


@pytest.mark.parametrize("header", [True, False])
def test_a_table_longer_than_a_chunk_is_cut_at_its_pages(header):
    more = [HEAD] if header else []
    document = tabled([FULL], [[*more, *berths(31, 60)]], [[*more, *berths(61, 64)]])
    document.pages[0].lines[0].flags = [Flag(rule="crosscheck.disagree", severity="review", message="")]
    *tables, summary = to_chunks(document, Config())
    assert [chunk["metadata"]["cite"] for chunk in tables] == [f"rules.pdf, p. {page}" for page in (1, 2, 3)]
    assert [chunk["text"].splitlines()[0] for chunk in tables] == ["| Vessel | Length | Fee |"] * 3
    assert [chunk["text"].count("| Vessel ") for chunk in tables] == [31, 31, 5]
    assert (
        "Vessel: Vessel 61; " in tables[2]["embedding_text"] and "Fee: 6,710" in tables[2]["embedding_text"]
    )
    # each holds the lines of its own page, and says what is wrong with the header that it shows
    for page, chunk in zip(document.pages, tables, strict=True):
        (anchor,) = chunk["anchors"]
        assert anchor["page"] == page.number and anchor["line_ids"] == [line.id for line in page.lines]
        assert chunk["metadata"]["rules"] == "crosscheck.disagree"
    assert "64 rows; columns Vessel, Length, Fee; range pp. 1–3" in summary["text"]
    assert len({chunk["metadata"]["parent_id"] for chunk in tables}) == 1


@pytest.mark.parametrize("header", [True, False])
def test_a_header_alone_on_its_page_goes_with_the_rows_of_the_next(header):
    more = [HEAD] if header else []
    document = tabled(
        [*(WHOLE for _ in range(30)), [HEAD]], [[*more, *berths(1, 31)]], [[*more, *berths(32, 60)]]
    )
    tables = [chunk for chunk in to_chunks(document, Config()) if chunk["metadata"]["kind"] == "table"]
    assert [chunk["metadata"]["cite"] for chunk in tables] == ["rules.pdf, pp. 1–2", "rules.pdf, p. 3"]
    assert [chunk["text"].count("| Vessel ") for chunk in tables] == [32, 30]
    assert [anchor["page"] for chunk in tables for anchor in chunk["anchors"]] == [1, 2, 3]


def test_a_page_with_nothing_but_the_header_again_is_no_chunk():
    document = tabled([FULL], [[HEAD, *berths(31, 60)]], [[HEAD]])
    tables = [chunk for chunk in to_chunks(document, Config()) if chunk["metadata"]["kind"] == "table"]
    assert [chunk["metadata"]["cite"] for chunk in tables] == ["rules.pdf, p. 1", "rules.pdf, pp. 2–3"]
    assert [chunk["text"].count("| Vessel ") for chunk in tables] == [31, 31]


def test_the_markdown_shows_the_table_once_and_every_page():
    document = tabled([[HEAD, *berths(1, 4)]], [[HEAD, *berths(5, 6)], "The clerk collects the fees."])
    shown = to_markdown(document)
    assert shown.count("| Vessel | Length | Fee |") == 1 and shown.count("\n| ---") == 1
    order = ["<!-- page 1 -->", "| Vessel 1 |", "| Vessel 6 |", "<!-- page 2 -->", "The clerk collects"]
    assert [shown.index(one) for one in order] == sorted(shown.index(one) for one in order)
    assert all(shown.count(one) == 1 for one in order)


def test_the_metadata_counts_the_table_once_and_finds_what_it_says():
    dated = [["Vessel 31", "36.0 m", "4 May 2026"]]
    found = describe(tabled([FULL], [[*dated, *berths(32, 40)]]))
    assert found.structure.tables == 1
    (date,) = found.dates
    assert date.value == "2026-05-04" and date.line_ids == ["p2-l1"] and date.cite == "p. 2"


def test_a_part_with_a_blocked_line_stands_alone():
    """As one table, the line would take the rows of every page out of the chunks."""
    text = [WHOLE for _ in range(20)]
    document = tabled(
        [*text, [HEAD, *berths(1, 9)]], [[HEAD, *berths(10, 39)]], [[HEAD, *berths(40, 41)], *text]
    )
    document.pages[1].lines[1].status = "blocked"
    assert continued(document) == [None, "p1-t1", "p2-t1"]
    assert [table.id for table in tables_of(document)] == ["p1-t1", "p2-t1", "p3-t1"]
    tables = [chunk for chunk in to_chunks(document, Config()) if chunk["metadata"]["kind"] == "table"]
    assert [chunk["metadata"]["cite"] for chunk in tables] == ["rules.pdf, p. 1", "rules.pdf, p. 3"]


@pytest.mark.parametrize(
    "said",
    [
        {"p1-t1": "p1-t1"},
        {"p1-t1": "p2-t1", "p2-t1": "p1-t1"},
        {"p1-t1": "p3-t1"},
        {"p2-t1": "p9-t9"},
        {"p2-t1": "p1-t1", "p3-t1": "p1-t1"},
    ],
)
def test_a_damaged_document_still_shows_every_row_once(said):
    document = tabled([[HEAD, *berths(1, 4)]], [berths(5, 6), WHOLE], [WHOLE, berths(7, 8)])
    for page in document.pages:
        for table in page.tables:
            table.continues = said.get(table.id)
    shown = to_markdown(document) + "".join(chunk["text"] for chunk in to_chunks(document, Config()))
    assert [len(re.findall(rf"\| Vessel {n} \|", shown)) for n in range(1, 9)] == [2] * 8
    assert describe(document).structure.tables


@pytest.mark.timing
@pytest.mark.parametrize("head", [["Vessel", "Length"], ["Term", "Definition"]])
def test_a_table_over_many_pages_takes_time_in_line_with_its_rows(head):
    """Its cells hold two lines, so that none is a line of the page, or of the Markdown."""

    def seconds(pages: int) -> float:
        rows = [[f"Vessel\n{n}", f"it is\n{n} m long"] for n in range(30 * pages)]
        rows[0] = head
        document = tabled(*([EDGES[:-1], rows[30 * page : 30 * page + 30]] for page in range(pages)))
        assert len(tables_of(document)) == 1
        times = []
        for _ in range(3):
            start = time.perf_counter()
            apply(document, Config())
            describe(document), to_chunks(document, Config()), to_markdown(document)
            times.append(time.perf_counter() - start)
        return min(times)

    assert seconds(120) < 24 * max(seconds(15), 0.01)
