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
