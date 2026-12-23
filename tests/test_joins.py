"""What is joined when a document is cut: a paragraph over a page, a word divided at the end of a line, a table
over several pages. The lines of the document never change. Every text is invented."""

import re
import time

import pytest

from ragnaroq import Config
from ragnaroq.export import units
from ragnaroq.export.chunks import to_chunks
from ragnaroq.export.markdown import to_markdown
from ragnaroq.model import Box, Document, Engine, Figure, Line, Page, Source
from ragnaroq.semantic.paragraphs import locate, paragraphs
from ragnaroq.structure import apply, runs_on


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
