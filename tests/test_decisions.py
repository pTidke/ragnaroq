"""What a person decided on a flagged item, in `ragnaroq-review.toml`: how the file is read, and what an entry does to
a document."""

import pytest

from ragnaroq.anchors import PdfAnchor
from ragnaroq.config import Policy
from ragnaroq.decisions import DecisionError, Decisions, load, says
from ragnaroq.model import (
    Box,
    Cell,
    Document,
    Engine,
    Figure,
    Flag,
    Line,
    Page,
    Reading,
    Source,
    Table,
)
from ragnaroq.policy import decide, needs_review, review_reasons, unchecked_pages
from ragnaroq.structure import scripts_of, title

SHA = "ab" * 32
OTHER = "cd" * 32
BOX = Box(x0=0, top=0, x1=90, bottom=9)


def line(number, text, *readings, **kw):
    kw = {"source": "native", "scripts": scripts_of(text), **kw}
    others = [Reading(source=f"ocr:{name}", text=read) for name, read in readings]
    return Line(
        id=f"p1-l{number}", page=1, order=number - 1, box=BOX, raw=text, text=text, readings=others, **kw
    )


def cells(*texts):
    return [Cell(row=row, column=0, text=text) for row, text in enumerate(texts)]


def a_table(*texts, **kw):
    return Table(id="p1-t1", page=1, rows=len(texts), columns=1, cells=cells(*texts), **kw)


def a_figure(**kw):
    return Figure(id="p1-f1", page=1, anchor=PdfAnchor(page=1, box=(0, 0, 9, 9)), **kw)


def doc(*lines, fmt="pdf", flags=(), page_flags=(), kind="native", tables=(), figures=()):
    page = Page(number=1, kind=kind if fmt == "pdf" else "body", lines=list(lines))
    page.tables, page.figures, page.flags = list(tables), list(figures), list(page_flags)
    return Document(
        source=Source(sha256=SHA, bytes=1, filename=f"f.{fmt}", pages=1, format=fmt),
        engine=Engine(name="t", version="0", policy_version="0.7", config_sha256="0", components={}),
        created_at="2026-01-01T00:00:00Z",
        pages=[page],
        flags=list(flags),
    )


def ruled(document):
    """The document as the rules alone judge it."""
    decide(document, Policy())
    return document


def entries(text, seen=""):
    return load(f'[["f.pdf"]]\nsha256 = "{SHA}"\n{seen}\n{text}').files[SHA]


def by_a_person(document, text, seen=""):
    """The document judged with these entries, and what is said of those that were not applied."""
    return decide(document, Policy(), entries(text, seen))


DISPUTED = ("OX2 0EL", ("tesseract", "OX2 OEL"))


# ---- the file


def test_the_file_gives_the_decisions_by_content():
    found = load(
        f"""
[["contracts/hosting.pdf"]]
sha256 = "{SHA}"
p1-l23 = {{ read = "OX2 0EL", page = "OX2 0EL" }}
p9-l2 = {{ read = "~|l", page = false }}
"p3:xlsx.hidden" = {{ read = "2 rows are hidden.", page = true }}
"docx.comments" = {{ read = "1 comment.", page = true }}

[["b.pdf"]]
sha256 = "{OTHER.upper()}"
seen = true
"""
    )
    first, second = found.files[SHA], found.files[OTHER]
    assert {key: (one.read, one.page) for key, one in first.items.items()} == {
        "p1-l23": ("OX2 0EL", "OX2 0EL"),
        "p9-l2": ("~|l", False),
        "p3:xlsx.hidden": ("2 rows are hidden.", True),
        "docx.comments": ("1 comment.", True),
    }
    assert [one.line for one in first.items.values()] == [4, 5, 6, 7]
    assert not first.seen and second.seen and second.items == {}
    assert [(b.path, b.sha256, b.line, b.decisions) for b in found.blocks] == [
        ("contracts/hosting.pdf", SHA, 2, 4),
        ("b.pdf", OTHER, 9, 1),
    ]


def test_an_empty_file_holds_no_decisions():
    assert load("").files == {} and load("# nothing yet\n").blocks == []


def test_a_block_without_a_decision_decides_nothing():
    found = load(f'[["f.pdf"]]\nsha256 = "{SHA}"\n# p1-l1 = {{ read = "a", page = "a" }}\n')
    assert found.files == {} and found.blocks[0].decisions == 0


def test_a_later_entry_takes_the_place_of_an_earlier_one():
    found = load(
        f"""
[["f.pdf"]]
sha256 = "{SHA}"
seen = true
p1-l1 = {{ read = "a", page = "a" }}
p1-l2 = {{ read = "b", page = "b" }}
[["moved.pdf"]]
sha256 = "{SHA}"
p1-l1 = {{ read = "a", page = "A" }}
[["f.pdf"]]
sha256 = "{SHA}"
p1-l2 = {{ read = "b", page = false }}
"""
    ).files[SHA]
    assert found.seen and {key: (one.page, one.line) for key, one in found.items.items()} == {
        "p1-l1": ("A", 9),
        "p1-l2": (False, 12),
    }
    assert not load(f'[["f"]]\nsha256="{SHA}"\nseen=true\n[["f"]]\nsha256="{SHA}"\nseen=false').files


@pytest.mark.parametrize(
    ("text", "number", "said"),
    [
        ("[[", None, "TOML"),
        ("seen = true", 1, "header"),
        (f'["f.pdf"]\nsha256 = "{SHA}"', 1, '[["f.pdf"]]'),
        (f'[f.pdf]\nsha256 = "{SHA}"', 1, "[["),
        ('\n[["f.pdf"]]\nseen = true', 2, "sha256"),
        ('[["f.pdf"]]\nsha256 = "ab12"', 2, "sha256"),
        ('[["f.pdf"]]\nsha256 = "SHA"\nseen = "yes"', 3, "seen"),
        ('[["f.pdf"]]\nsha256 = "SHA"\n\np1-23 = { read = "a", page = "a" }', 4, "p1-23"),
        ('[["f.pdf"]]\nsha256 = "SHA"\nl1 = { read = "a", page = "a" }', 3, "l1"),
        ('[["f.pdf"]]\nsha256 = "SHA"\ndocx.comments = { read = "a", page = true }', 3, '"docx.comments"'),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = "a"', 3, "read"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = "a" }', 3, "page"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { page = "a" }', 3, "read"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = 1, page = "a" }', 3, "read"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = "a", page = 1 }', 3, "page"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = "a", page = " " }', 3, "false"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = "a", page = "a\\nb" }', 3, "one line"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-l1 = { read = "a", page = "a", who = "me" }', 3, "who"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-t1 = { read = "a", page = "a" }', 3, "true or false"),
        ('[["f.pdf"]]\nsha256 = "SHA"\np1-f1 = { read = "a", page = "a" }', 3, "true or false"),
        ('[["f.pdf"]]\nsha256 = "SHA"\n"docx.comments" = { read = "a", page = false }', 3, "true"),
    ],
)
def test_a_mistake_in_the_file_names_its_line(text, number, said):
    with pytest.raises(DecisionError) as error:
        load(text.replace("SHA", SHA))
    assert said in str(error.value)
    if number:
        assert str(error.value).startswith(f"line {number}: ")


def test_a_line_break_that_the_line_has_itself_may_stay():
    assert entries('p1-l1 = { read = "a\\nb", page = "a\\nb" }').items["p1-l1"].page == "a\nb"


def test_the_key_of_the_decisions_says_what_was_decided_and_not_where_it_stands():
    one = 'p1-l1 = { read = "a", page = "b" }'
    two = 'p1-l2 = { read = "c", page = "d" }'
    key = entries(f"{one}\n{two}").key()
    assert entries(f"# a remark\n\n{two}\n{one}").key() == key
    others = [
        entries(one),
        entries(f"{one}\n{two}", "seen = true"),
        entries(f"{one}\n{two.replace('"d"', '"e"')}"),
    ]
    assert len({key, *(other.key() for other in others)}) == 4


# ---- a line


def test_a_line_that_is_right_as_it_was_read_is_accepted():
    document = ruled(doc(line(1, *DISPUTED), line(2, "Fine.", ("tesseract", "Fine."))))
    assert needs_review(document)
    assert by_a_person(document, 'p1-l1 = { read = "OX2 0EL", page = "OX2 0EL" }') == []
    settled = document.pages[0].lines[0]
    assert (settled.status, settled.flags, settled.text, settled.raw) == (
        "accepted",
        [],
        "OX2 0EL",
        "OX2 0EL",
    )
    assert settled.readings[-1] == Reading(source="person", text="OX2 0EL")
    assert settled.resolution.rule == "person.read" and settled.resolution.text_from == "person"
    assert settled.resolution.agreed == ["native", "person"]
    assert not needs_review(document) and document.summary["accepted"] == 2


def test_a_line_takes_the_text_that_a_person_read():
    document = ruled(doc(line(1, *DISPUTED)))
    by_a_person(document, 'p1-l1 = { read = "OX2 0EL", page = "OX2 OEL" }')
    settled = document.pages[0].lines[0]
    assert (settled.status, settled.text, settled.raw) == ("accepted", "OX2 OEL", "OX2 0EL")
    assert settled.resolution.agreed == ["ocr:tesseract", "person"]
    by_a_person(document, 'p1-l1 = { read = "OX2 0EL", page = "Cafe\u0301" }')
    assert settled.text == "Café" and settled.resolution.agreed == ["person"]
    assert [reading.source for reading in settled.readings] == ["ocr:tesseract", "person"]


def test_true_says_that_what_was_read_is_right():
    document = ruled(doc(line(1, *DISPUTED)))
    assert by_a_person(document, 'p1-l1 = { read = "OX2 OEL", page = true }') == []
    assert document.pages[0].lines[0].text == "OX2 OEL"


def test_a_line_that_nobody_can_read_is_left_out():
    document = ruled(doc(line(1, *DISPUTED), line(2, "Fine.", ("tesseract", "Fine."))))
    assert by_a_person(document, 'p1-l1 = { read = "OX2 0EL", page = false }') == []
    left = document.pages[0].lines[0]
    assert (left.excluded, left.status, left.text) == ("person.unreadable", "accepted", "OX2 0EL")
    assert not needs_review(document)
    assert (document.summary["lines"], document.summary["excluded"]) == (1, 1)


def test_the_text_of_a_person_brings_its_script():
    document = ruled(doc(line(1, "fgUnh", ("tesseract", "fgUn"))))
    by_a_person(document, 'p1-l1 = { read = "fgUnh", page = "हिन्दी" }')
    assert document.pages[0].lines[0].scripts == ["Deva"]
    assert ruled(document).pages[0].lines[0].scripts == ["Latn"]


def test_a_flag_that_a_reader_set_stays_on_a_line_that_is_accepted():
    flag = Flag(rule="docx.symbol", severity="review", message="A sign of a symbol font.")
    document = ruled(doc(line(1, "a \ufffd b", source="docx", flags=[flag]), fmt="docx"))
    before = document.model_dump_json()
    by_a_person(document, 'p1-l1 = { read = "a \ufffd b", page = "a ≤ b" }')
    settled = document.pages[0].lines[0]
    assert (settled.status, settled.text, settled.flags) == ("accepted", "a ≤ b", [flag])
    assert not needs_review(document)
    assert ruled(document).model_dump_json() == before


def test_a_heading_that_nobody_can_read_is_no_title():
    document = ruled(
        doc(line(1, "~|l", role="heading"), line(2, "Circular No. 7", role="heading", paragraph=1))
    )
    by_a_person(document, 'p1-l1 = { read = "~|l", page = false }')
    assert title(document) == "Circular No. 7"
    by_a_person(document, 'p1-l1 = { read = "~|l", page = "Circulars" }')
    assert title(document) == "Circulars"


def test_an_accepted_line_can_be_corrected_too():
    document = ruled(doc(line(1, "Teh end.", ("tesseract", "Teh end."))))
    by_a_person(document, 'p1-l1 = { read = "Teh end.", page = "The end." }')
    assert document.pages[0].lines[0].text == "The end."


# ---- a table, a picture, a note


def with_a_table():
    held = [
        line(1, "Class", table_id="p1-t1", role="table"),
        line(2, "Limit", table_id="p1-t1", role="table"),
    ]
    return ruled(doc(*held, tables=[a_table("Class", "Limit", borderless=True)]))


def read_of(document, key):
    (only,) = says(document, key)
    return only


def test_a_table_is_settled_with_its_lines():
    document = with_a_table()
    before = document.model_dump_json()
    read = read_of(document, "p1-t1")
    assert read.startswith("2 rows, 1 column, ")
    assert by_a_person(document, f'p1-t1 = {{ read = "{read}", page = true }}') == []
    table = document.pages[0].tables[0]
    assert (table.status, table.flags) == ("accepted", [])
    assert {(one.status, len(one.flags)) for one in document.lines()} == {("accepted", 0)}
    assert [flag.rule for flag in document.flags] == ["person.checked:p1-t1"]
    assert not needs_review(document)
    assert ruled(document).model_dump_json() == before


def test_a_table_that_nobody_can_read_is_blocked():
    document = with_a_table()
    by_a_person(document, f'p1-t1 = {{ read = "{read_of(document, "p1-t1")}", page = false }}')
    table = document.pages[0].tables[0]
    assert table.status == "blocked" and [flag.rule for flag in table.flags] == ["person.unreadable"]
    assert {one.status for one in document.lines()} == {"blocked"}
    assert not needs_review(document) and document.summary["blocked"] == 2


def test_other_cells_are_another_table():
    one, two = with_a_table(), with_a_table()
    two.pages[0].tables[0].cells[1].text = "Limits"
    assert read_of(one, "p1-t1") != read_of(two, "p1-t1")
    assert by_a_person(two, f'p1-t1 = {{ read = "{read_of(one, "p1-t1")}", page = true }}') != []
    assert two.pages[0].tables[0].status == "flagged"


def test_a_line_of_a_table_is_settled_with_the_table():
    document = with_a_table()
    (said,) = by_a_person(document, 'p1-l1 = { read = "Class", page = "Klass" }')
    assert said.startswith("line 4: p1-l1 ") and "p1-t1" in said
    assert document.pages[0].lines[0].text == "Class" and needs_review(document)


def test_a_picture_is_accepted_or_blocked():
    document = ruled(doc(figures=[a_figure()]))
    before = document.model_dump_json()
    assert by_a_person(document, 'p1-f1 = { read = "", page = true }') == []
    figure = document.pages[0].figures[0]
    assert (figure.status, figure.flags) == ("accepted", []) and not needs_review(document)
    assert [flag.rule for flag in document.flags] == ["person.checked:p1-f1"]
    by_a_person(document, 'p1-f1 = { read = "", page = false }')
    assert figure.status == "blocked" and [flag.rule for flag in figure.flags] == ["person.unreadable"]
    assert not needs_review(document)
    assert ruled(document).model_dump_json() == before


COMMENTS = Flag(rule="docx.comments", severity="review", message="The document has 2 comments.")
HIDDEN = Flag(rule="xlsx.hidden", severity="review", message="2 rows are hidden.")


def test_a_note_of_the_file_and_one_of_a_page_are_closed():
    document = ruled(doc(line(1, "Fine.", source="docx"), fmt="docx", flags=[COMMENTS], page_flags=[HIDDEN]))
    assert set(review_reasons(document)) == {"docx.comments", "xlsx.hidden"}
    one = '"docx.comments" = { read = "The document has 2 comments.", page = true }'
    two = '"p1:xlsx.hidden" = { read = "2 rows are hidden.", page = true }'
    assert by_a_person(document, one) == []
    assert set(review_reasons(document)) == {"xlsx.hidden"}
    assert by_a_person(document, f"{one}\n{two}") == []
    assert not needs_review(document)
    assert document.flags[0] == COMMENTS and document.pages[0].flags == [HIDDEN]  # both stay to be read


def test_several_notes_of_one_rule_are_closed_together():
    more = COMMENTS.model_copy(update={"message": "The notes have 1 comment."})
    document = ruled(doc(fmt="docx", flags=[COMMENTS, more]))
    assert by_a_person(document, '"docx.comments" = { read = "The document has 2 comments.", page = true }')
    read = read_of(document, "docx.comments")
    assert by_a_person(document, f'"docx.comments" = {{ read = "{read}", page = true }}') == []
    assert not needs_review(document)


def test_what_was_not_read_cannot_be_called_right():
    lost = Flag(rule="ocr.unavailable", severity="blocking", message="No OCR engine.")
    document = ruled(doc(page_flags=[lost], kind="scanned"))
    (said,) = by_a_person(document, '"p1:ocr.unavailable" = { read = "No OCR engine.", page = true }')
    assert "seen = true" in said and needs_review(document)
    assert by_a_person(document, "", "seen = true") == []
    assert not needs_review(document)


# ---- a whole file, and entries that do not hold


def test_a_file_that_was_seen_asks_no_more_and_keeps_its_marks():
    document = ruled(doc(line(1, *DISPUTED), flags=[COMMENTS]))
    before = document.pages[0].model_dump_json()
    assert by_a_person(document, "", "seen = true") == []
    assert not needs_review(document) and not review_reasons(document)
    assert document.pages[0].model_dump_json() == before
    assert document.flags[-1].rule == "person.seen" and document.summary["flagged"] == 1


def test_an_entry_for_another_text_is_not_applied():
    document = ruled(doc(line(1, *DISPUTED)))
    before = document.model_dump_json()
    said = by_a_person(
        document, 'p1-l1 = { read = "OX2 0E1", page = "OX2 0EL" }\np1-l7 = { read = "a", page = "b" }'
    )
    assert [one.partition(" ")[2].partition(":")[0] for one in said] == ["4", "5"]
    assert "OX2 0EL" in said[0] and "p1-l7" in said[1]
    assert document.model_dump_json() == before


def test_an_entry_for_a_line_that_is_left_out_is_not_applied():
    document = ruled(doc(line(1, "Page 1", excluded="furniture: a page number")))
    (said,) = by_a_person(document, 'p1-l1 = { read = "Page 1", page = "Page 2" }')
    assert "furniture: a page number" in said and document.pages[0].lines[0].text == "Page 1"


def test_a_decision_that_is_taken_back_leaves_nothing_behind():
    document = ruled(
        doc(line(1, *DISPUTED), line(2, "~|l", ("tesseract", "|")), figures=[a_figure()], flags=[COMMENTS])
    )
    before = document.model_dump_json()
    decided = """p1-l1 = { read = "OX2 0EL", page = "OX2 OEL" }
p1-l2 = { read = "~|l", page = false }
p1-f1 = { read = "", page = false }"""
    assert by_a_person(document, decided, "seen = true") == []
    after = document.model_dump_json()
    assert by_a_person(document, decided, "seen = true") == []  # a stored document is judged again
    assert document.model_dump_json() == after != before
    assert ruled(document).model_dump_json() == before


def test_no_decisions_change_nothing():
    document = ruled(doc(line(1, *DISPUTED)))
    before = document.model_dump_json()
    assert decide(document, Policy(), Decisions(SHA)) == []
    assert document.model_dump_json() == before


def test_a_person_is_no_second_reader_of_a_page():
    document = ruled(doc(line(1, "OX2 0EL"), line(2, "Oxford")))
    assert unchecked_pages(document) == 1
    assert by_a_person(document, 'p1-l1 = { read = "OX2 0EL", page = true }') == []
    assert unchecked_pages(document) == 1  # nobody has read the other line
