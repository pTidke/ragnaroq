"""`evaluate --layout`: the reading order, the headings, the false tables and the furniture of a page, scored
against lines labelled in the order a person reads them. The scores need no PDF: a page of the reader and a
page of the truth are written out by hand, and each score is worked out beside it."""

import hashlib
import json
from pathlib import Path

import pdf_cases
import pytest

from ragnaroq import Config, layouteval
from ragnaroq.cli import main
from ragnaroq.layouteval import (
    LayoutReport,
    PageScore,
    Score,
    TrueLine,
    TruePage,
    letters,
    load_truth,
    run_layout,
    score_page,
    write_layout,
)
from ragnaroq.model import Box, Line, Page, Table

LEFT, RIGHT = 50, 310  # where the two columns of a page begin


def box(x, row, width=200):
    """The box of the line on `row` of a page whose lines are 14 points apart."""
    return (x, 100 + 14 * row, x + width, 110 + 14 * row)


def true(text, where, role="body", heading=False, level=0):
    return TrueLine(text=text, box=where, role=role, heading=heading, level=level)


def truth(*lines, **about):
    about = {"file": "a.pdf", "sha256": "0" * 64, "page": 1, "kind": "generated", "layout": "test"} | about
    return TruePage(**about, lines=lines)


def read(text, where, role="body", excluded=None):
    x0, top, x1, bottom = where
    return text, Box(x0=x0, top=top, x1=x1, bottom=bottom), role, excluded


def page(*lines, tables=0):
    """A page as the reader gives it, its lines in the order given."""
    return Page(
        number=1,
        width=595,
        height=842,
        kind="native",
        lines=[
            Line(
                id=f"p1-l{n}",
                page=1,
                order=n,
                box=where,
                raw=text,
                text=text,
                source="native",
                role=role,
                excluded=excluded,
            )
            for n, (text, where, role, excluded) in enumerate(lines)
        ],
        tables=[Table(id=f"p1-t{n}", page=1, rows=2, columns=2, cells=[]) for n in range(tables)],
    )


COLUMNS = (
    true("The clerk keeps a register", box(LEFT, 0)),
    true("of every vessel in the basin.", box(LEFT, 1)),
    true("Each entry names the owner.", box(LEFT, 2)),
    true("Repairs begin in the spring.", box(RIGHT, 0)),
    true("The north wall is closed", box(RIGHT, 1)),
    true("until the work is done.", box(RIGHT, 2)),
)


def as_read(lines):
    return [read(line.text, line.box) for line in lines]


# --- the order ----------------------------------------------------------------------------------------------


def test_a_page_in_the_right_order_scores_1():
    found = score_page(page(*as_read(COLUMNS)), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 5)
    assert found.score.order == 1 and found.broken == []


def test_two_level_columns_read_across_keep_no_pair():
    # three printed lines, each of a line of the left column and one of the right: none is a line of the truth
    across = [
        read(f"{COLUMNS[row].text} {COLUMNS[row + 3].text}", (LEFT, 100 + 14 * row, 510, 110 + 14 * row))
        for row in range(3)
    ]
    found = score_page(page(*across), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 0)
    assert found.score.order == 0
    assert found.broken[0] == ("The clerk keeps a register", "of every vessel in the basin.")
    assert len(found.broken) == 5


def test_two_offset_columns_read_in_turn_keep_no_pair():
    # every line is found, but its neighbour is always a line of the other column
    a1, a2, a3, b1, b2, b3 = as_read(COLUMNS)
    found = score_page(page(a1, b1, a2, b2, a3, b3), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 0)


def test_the_lines_below_a_shorter_column_keep_their_pairs():
    # the left column has four lines, the right two; the first two rows are read across, the others alone.
    # Of the pairs 1-2, 2-3, 3-4, 4-5 and 5-6 only the third is left
    left = [true(f"left line number {n}", box(LEFT, n)) for n in range(4)]
    right = [true(f"right line number {n}", box(RIGHT, n)) for n in range(2)]
    across = [
        read(f"{left[n].text} {right[n].text}", (LEFT, 100 + 14 * n, 510, 110 + 14 * n)) for n in range(2)
    ]
    found = score_page(page(*across, *as_read(left[2:])), truth(*left, *right))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 1)
    assert found.score.order == pytest.approx(1 / 5)


def test_columns_in_the_wrong_order_break_only_the_pair_between_them():
    # right column first: 1-2, 2-3, 4-5 and 5-6 are there; the last line of the left column and the first of
    # the right are not neighbours in this order
    lines = as_read(COLUMNS)
    found = score_page(page(*lines[3:], *lines[:3]), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 4)
    assert found.broken == [("Each entry names the owner.", "Repairs begin in the spring.")]


def test_neighbours_the_wrong_way_round_are_not_neighbours_in_order():
    lines = as_read(COLUMNS)
    found = score_page(page(*reversed(lines)), truth(*COLUMNS))
    assert found.score.pairs_kept == 0


def test_a_line_split_in_two_breaks_both_its_pairs():
    first, second, third = COLUMNS[:3]
    x0, top, x1, bottom = second.box
    halves = [read("of every vessel", (x0, top, 140, bottom)), read("in the basin.", (150, top, x1, bottom))]
    lines = [*as_read([first]), *halves, *as_read([third, COLUMNS[3]])]
    found = score_page(page(*lines), truth(*COLUMNS[:4]))
    # 1-2 and 2-3 are broken, 3-4 is kept
    assert (found.score.pairs, found.score.pairs_kept) == (3, 1)


def test_a_line_the_reader_missed_breaks_both_its_pairs():
    lines = as_read(COLUMNS)
    found = score_page(page(*lines[:1], *lines[2:]), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 3)


def test_text_that_is_no_line_of_the_truth_breaks_the_pair_it_stands_in():
    lines = as_read(COLUMNS)
    found = score_page(page(*lines[:2], read("SELUR", (18, 120, 23, 140)), *lines[2:]), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 4)


def test_spaces_punctuation_case_and_ligatures_do_not_matter_but_letters_and_digits_do():
    assert letters("The oﬃce, at 12 “Quay” St.") == letters("the office at 12 quay ST")
    assert letters("infor­mation") == "information"  # a soft hyphen
    assert letters("in 2024⁴") == letters("in 20244")
    assert letters("कर अधिनियम") != letters("कर अधनयम")  # vowel signs are letters of the word
    assert letters("* * *") == ""
    first, *others = COLUMNS
    said = read("THE  CLERK keeps; a register", first.box)
    assert score_page(page(said, *as_read(others)), truth(*COLUMNS)).score.order == 1
    wrong = read("The clerk keeps 1 register", first.box)
    assert score_page(page(wrong, *as_read(others)), truth(*COLUMNS)).score.pairs_kept == 4


def test_a_line_is_known_by_its_place_too():
    # "None." stands under two headings: each is the one whose box holds it
    lines = [true("Duties", box(LEFT, 0)), true("None.", box(LEFT, 1)), true("Fees", box(LEFT, 2))]
    lines.append(true("None.", box(LEFT, 3)))
    assert score_page(page(*as_read(lines)), truth(*lines)).score.order == 1
    elsewhere = read("Duties", box(RIGHT, 9))
    found = score_page(page(elsewhere, *as_read(lines[1:])), truth(*lines))
    assert found.score.pairs_kept == 2


def test_where_boxes_overlap_the_nearer_line_is_meant():
    # two rows that say the same, set so tight that the box of each reaches over the middle of the other
    lines = [true("ditto", (50, 100, 90, 116)), true("ditto", (50, 107, 90, 123)), true("end", box(LEFT, 3))]
    given = [read("ditto", (50, 103, 90, 114)), read("ditto", (50, 110, 90, 121)), read("end", box(LEFT, 3))]
    assert score_page(page(*given), truth(*lines)).score.order == 1


def test_a_line_without_letters_is_a_line_like_any_other():
    lines = [COLUMNS[0], true("* * * * *", box(LEFT, 1)), COLUMNS[2]]
    assert score_page(page(*as_read(lines)), truth(*lines)).score.order == 1
    assert score_page(page(*as_read([lines[0], lines[2]])), truth(*lines)).score.pairs_kept == 0


def test_a_page_with_one_line_or_none_has_no_order_to_score():
    for lines in ((), COLUMNS[:1]):
        found = score_page(page(*as_read(lines)), truth(*lines))
        assert found.score.pairs == 0 and found.score.order is None


def test_a_page_that_was_not_read_keeps_no_pair():
    found = score_page(page(), truth(*COLUMNS))
    assert (found.score.pairs, found.score.pairs_kept) == (5, 0)


# --- furniture ----------------------------------------------------------------------------------------------

HEADER = true("Harbour Rules 2026", (50, 40, 200, 50), role="furniture")
FOOTER = true("Page 4", (290, 800, 320, 810), role="furniture")


def test_excluded_furniture_breaks_nothing_and_counts_as_left_out():
    first, second, *others = as_read(COLUMNS)
    header = read(HEADER.text, HEADER.box, excluded="furniture:header")
    footer = read(FOOTER.text, FOOTER.box, excluded="furniture:footer")
    found = score_page(
        page(header, first, footer, second, *others), truth(HEADER, *COLUMNS, FOOTER)
    )  # wherever it stands
    assert (found.score.pairs, found.score.pairs_kept) == (5, 5)
    assert (found.score.furniture, found.score.furniture_left_out, found.score.body_left_out) == (2, 2, 0)


def test_furniture_that_was_kept_breaks_nothing_and_is_not_left_out():
    first, second, *others = as_read(COLUMNS)
    found = score_page(
        page(read(HEADER.text, HEADER.box), first, read(FOOTER.text, FOOTER.box), second, *others),
        truth(HEADER, *COLUMNS, FOOTER),
    )
    assert found.score.order == 1
    assert (found.score.furniture, found.score.furniture_left_out) == (2, 0)


def test_furniture_read_in_pieces_is_left_out_when_every_piece_is():
    # a production mark set sideways in the margin: each word is read backwards, as a line of its own
    mark = true("clerk on PRESS7 with RULES", (18, 600, 23, 720), role="furniture")
    pieces = [("SELUR", 605), ("htiw", 640), ("7SSERP", 660), ("no", 690), ("krelc", 700)]
    out = [read(text, (18, top, 23, top + 9), excluded="furniture:mark") for text, top in pieces]
    found = score_page(page(*as_read(COLUMNS), *out), truth(*COLUMNS, mark))
    assert (found.score.furniture_left_out, found.score.body_left_out) == (1, 0)
    kept = [read(text, (18, top, 23, top + 9)) for text, top in pieces[:1]]
    found = score_page(page(*as_read(COLUMNS), *kept, *out[1:]), truth(*COLUMNS, mark))
    assert found.score.furniture_left_out == 0


def test_furniture_the_reader_did_not_read_is_not_furniture_it_left_out():
    found = score_page(page(*as_read(COLUMNS)), truth(HEADER, *COLUMNS))
    assert (found.score.furniture, found.score.furniture_left_out) == (1, 0)


def test_a_body_line_excluded_by_mistake_is_counted_and_breaks_its_pairs():
    lines = as_read(COLUMNS)
    lines[1] = read(COLUMNS[1].text, COLUMNS[1].box, excluded="furniture:header")
    found = score_page(page(*lines), truth(HEADER, *COLUMNS))
    assert found.score.body_left_out == 1
    assert (found.score.pairs, found.score.pairs_kept) == (5, 3)


# --- headings and tables ------------------------------------------------------------------------------------


def test_headings_found_and_headings_right():
    lines = (
        true("Berths", box(LEFT, 0), heading=True, level=1),
        COLUMNS[1],
        true("Fees", box(LEFT, 2), heading=True, level=1),
        true("Every owner must sign.", box(LEFT, 3)),
        true("Ada Finch", box(LEFT, 4)),
    )
    given = [
        read("Berths", box(LEFT, 0), role="heading"),
        read(COLUMNS[1].text, box(LEFT, 1)),
        read("Fees", box(LEFT, 2)),  # missed
        read("Every owner must sign.", box(LEFT, 3), role="heading"),  # a bold sentence
        read("Ada Finch", box(LEFT, 4), role="heading"),  # a name in bold
    ]
    score = score_page(page(*given), truth(*lines)).score
    assert (score.headings, score.headings_found) == (2, 1)
    assert (score.called, score.called_right) == (3, 1)
    assert score.found == 1 / 2 and score.right == 1 / 3


def test_a_heading_that_could_be_either_does_not_count():
    lines = (
        true("Berths", box(LEFT, 0), heading=True),
        true("For more information", box(LEFT, 1), heading=None),
        true("Notes for owners", box(LEFT, 2), heading=None),
    )
    as_headings = [read(line.text, line.box, role="heading") for line in lines]
    for given in (as_headings, [as_headings[0], *as_read(lines[1:])]):
        score = score_page(page(*given), truth(*lines)).score
        assert (score.headings, score.headings_found, score.called, score.called_right) == (1, 1, 1, 1)


def test_a_heading_that_is_no_line_of_the_truth_or_is_furniture_is_not_counted_as_right_or_wrong():
    given = [
        read("Berths and more text beside", (50, 100, 510, 110), role="heading"),
        read(HEADER.text, HEADER.box, role="heading"),
    ]
    score = score_page(page(*given), truth(HEADER, true("Berths", box(LEFT, 0), heading=True))).score
    assert (score.headings, score.headings_found, score.called) == (1, 0, 0)
    assert score.found == 0 and score.right is None


def test_a_heading_that_was_excluded_is_not_found():
    given = read("Berths", box(LEFT, 0), role="heading", excluded="script:Latn")
    score = score_page(page(given), truth(true("Berths", box(LEFT, 0), heading=True))).score
    assert (score.headings, score.headings_found, score.body_left_out) == (1, 0, 1)


def test_a_table_is_false_only_on_a_page_that_has_none():
    lines = as_read(COLUMNS)
    assert score_page(page(*lines, tables=2), truth(*COLUMNS)).score.false_tables == 2
    row = true("North 42 6 m", box(LEFT, 9), role="table")
    assert score_page(page(*lines, tables=2), truth(*COLUMNS, row)).score.false_tables == 0
    assert score_page(page(*lines), truth(*COLUMNS)).score.false_tables == 0


# --- the sums -----------------------------------------------------------------------------------------------


def test_scores_add_up_line_by_line_not_page_by_page():
    total = Score(pairs=9, pairs_kept=9, headings=1, headings_found=1) + Score(pairs=1, false_tables=2)
    assert (total.pairs, total.pairs_kept, total.false_tables) == (10, 9, 2)
    assert total.order == 0.9 and total.found == 1 and total.right is None


def report_of(*pages):
    return LayoutReport(pages=list(pages))


def test_the_report_sums_all_pages_and_each_kind():
    made = PageScore("a.pdf", 1, "generated", "two columns", Score(pairs=4, pairs_kept=1), [("x", "y")] * 3)
    real = PageScore("b.pdf", 2, "real", "three columns", Score(pairs=6, pairs_kept=6), [])
    totals = report_of(made, real).totals()
    assert list(totals) == ["all", "generated", "real"]
    assert totals["all"].order == 0.7 and totals["generated"].order == 0.25 and totals["real"].order == 1
    assert list(report_of(made).totals()) == ["all", "generated"]


# --- the labels ---------------------------------------------------------------------------------------------

LINE = {"text": "Berths", "box": [50, 100, 90, 110], "role": "body", "heading": True, "level": 1}
ROW = {
    "file": "a.pdf",
    "sha256": "0" * 64,
    "page": 1,
    "kind": "real",
    "layout": "one column",
    "source": "https://example.org/a.pdf, page 7",
    "lines": [LINE],
}


def write_labels(folder, *rows):
    (folder / "labels.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
    return folder


def test_the_labels_are_read_page_by_page(tmp_path):
    maybe = LINE | {"heading": None, "level": 0, "role": "note"}
    (first, second) = load_truth(write_labels(tmp_path, ROW | {"lines": [LINE, maybe]}, ROW | {"page": 2}))
    assert first.file == "a.pdf" and first.kind == "real" and second.page == 2
    assert first.source == "https://example.org/a.pdf, page 7"
    assert first.lines[0] == TrueLine("Berths", (50, 100, 90, 110), "body", True, 1)
    assert first.lines[1].heading is None and first.lines[1].role == "note"


def test_a_generated_page_needs_no_source_and_a_line_no_level(tmp_path):
    line = {key: value for key, value in LINE.items() if key != "level"}
    row = {key: value for key, value in ROW.items() if key != "source"}
    (only,) = load_truth(write_labels(tmp_path, row | {"kind": "generated", "lines": [line]}))
    assert only.source == "" and only.lines[0].level == 0


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"file": ""}, "file must be a name"),
        ({"file": "../a.pdf"}, "file must be a name"),
        ({"sha256": 7}, "sha256 must be a string"),
        ({"page": 0}, "page must be a whole number"),
        ({"page": True}, "page must be a whole number"),
        ({"kind": "drawn"}, "kind must be generated or real"),
        ({"layout": None}, "layout must be a string"),
        ({"source": ""}, "a real page names its source"),
        ({"lines": {}}, "lines must be a list"),
        ({"lines": ["Berths"]}, "each of the lines must be an object"),
        ({"lines": [LINE | {"text": None}]}, "text must be a string"),
        ({"lines": [LINE | {"box": [1, 2, 3]}]}, "box must be four numbers"),
        ({"lines": [LINE | {"box": [90, 100, 50, 110]}]}, "box must be four numbers"),
        ({"lines": [LINE | {"role": "heading"}]}, "role must be body, table, note or furniture"),
        ({"lines": [LINE | {"heading": "yes"}]}, "heading must be true, false or null"),
        ({"lines": [LINE | {"level": -1}]}, "level must be a whole number"),
        ({"lines": [LINE | {"role": "furniture"}]}, "furniture is no heading"),
    ],
)
def test_a_mistake_in_the_labels_names_its_line(tmp_path, change, said):
    with pytest.raises(ValueError, match=f"^line 2: .*{said}"):
        load_truth(write_labels(tmp_path, ROW | {"page": 9}, ROW | change))


@pytest.mark.parametrize("field", ["file", "sha256", "page", "kind", "layout", "lines"])
def test_a_missing_field_names_its_line(tmp_path, field):
    row = {key: value for key, value in ROW.items() if key != field}
    with pytest.raises(ValueError, match=f"^line 1: missing field '{field}'"):
        load_truth(write_labels(tmp_path, row))
    if field == "lines":
        line = {key: value for key, value in LINE.items() if key != "heading"}
        with pytest.raises(ValueError, match="^line 1: text line 1: missing field 'heading'"):
            load_truth(write_labels(tmp_path, ROW | {"lines": [line]}))


def test_a_page_labelled_twice_and_a_file_of_two_hashes_are_refused(tmp_path):
    with pytest.raises(ValueError, match="^line 2: a.pdf, page 1 is already labelled on line 1"):
        load_truth(write_labels(tmp_path, ROW, ROW))
    with pytest.raises(ValueError, match="^line 2: a.pdf has another sha256 on line 1"):
        load_truth(write_labels(tmp_path, ROW, ROW | {"page": 2, "sha256": "1" * 64}))


def test_labels_that_hold_no_page_are_refused(tmp_path):
    with pytest.raises(ValueError, match="no page"):
        load_truth(write_labels(tmp_path))


def test_the_labels_that_the_guide_shows_are_labels_the_command_reads(tmp_path):
    guide = Path(__file__).resolve().parent.parent / "docs" / "evaluating.md"
    lines = guide.read_text(encoding="utf8").splitlines()
    (example,) = [json.loads(line) for line in lines if line.startswith('{"file"')]
    (page,) = load_truth(write_labels(tmp_path, example))
    assert page.lines and page.kind == "generated"


# --- a folder of PDFs ---------------------------------------------------------------------------------------


def drawn(texts, x, size=10, top=842 - 760):
    """The truth of lines that `pdf_cases` draws from (x, 760) downwards, 14 points apart, on A4."""
    return [
        {
            "text": text,
            "box": [x, top - size + 14 * n, x + 240, top + 3 + 14 * n],
            "role": "body",
            "heading": False,
            "level": 0,
        }
        for n, text in enumerate(texts)
    ]


@pytest.fixture
def half(tmp_path):
    """A folder of two PDFs: a page of two columns, and four pages of which the first two are labelled."""
    folder = tmp_path / "half"
    folder.mkdir()
    rows = []
    columns = pdf_cases.two_columns()
    lines = drawn(pdf_cases.LEFT, 56) + drawn(pdf_cases.RIGHT, 310)
    rows.append((columns, {"file": "columns.pdf", "page": 1, "layout": "two columns", "lines": lines}))
    slides = pdf_cases.slides()
    for number in (1, 2):
        name, said = pdf_cases.CHAPTERS[number - 1], pdf_cases.RIGHT[number - 1]
        lines = [
            LINE | {"text": name, "box": [56, 85, 300, 125]},
            LINE | {"text": said, "box": [56, 175, 500, 205], "heading": False, "level": 0},
        ]
        rows.append((slides, {"file": "slides.pdf", "page": number, "layout": "slides", "lines": lines}))
    for data, row in rows:
        (folder / row["file"]).write_bytes(data)
        row |= {"kind": "generated", "sha256": hashlib.sha256(data).hexdigest()}
    return write_labels(folder, *(row for _, row in rows))


def test_a_folder_is_converted_once_a_file_and_scored_a_page(half, monkeypatch):
    calls = []

    def once(source, **options):
        calls.append((options["filename"], options["engines"], options["config"].policy))
        return convert(source, **options)

    convert = layouteval.convert
    monkeypatch.setattr(layouteval, "convert", once)
    report = run_layout(half, Config())
    assert [name for name, _, _ in calls] == ["columns.pdf", "slides.pdf"]
    # the text layer only, its clean lines accepted
    assert all(engines == [] and policy.accept_native_without_crosscheck for _, engines, policy in calls)
    assert [(p.file, p.page) for p in report.pages] == [
        ("columns.pdf", 1),
        ("slides.pdf", 1),
        ("slides.pdf", 2),
    ]
    columns, first, second = (p.score for p in report.pages)
    assert columns.pairs == 11
    assert (first.pairs, first.pairs_kept, first.headings_found) == (1, 1, 1)
    assert second.order == 1


def test_a_pdf_that_changed_or_is_missing_or_has_too_few_pages_stops_the_run(half):
    (half / "slides.pdf").write_bytes(pdf_cases.two_columns())
    with pytest.raises(ValueError, match="slides.pdf is not the file that was labelled"):
        run_layout(half, Config())
    (half / "slides.pdf").unlink()
    with pytest.raises(OSError, match="slides.pdf"):
        run_layout(half, Config())
    data = (half / "columns.pdf").read_bytes()
    write_labels(half, ROW | {"file": "columns.pdf", "sha256": hashlib.sha256(data).hexdigest(), "page": 2})
    with pytest.raises(ValueError, match="columns.pdf has no page 2"):
        run_layout(half, Config())


def test_a_folder_that_is_not_there_is_refused(tmp_path):
    with pytest.raises(ValueError, match="is not a folder"):
        run_layout(tmp_path / "nowhere", Config())


# --- the report ---------------------------------------------------------------------------------------------


def test_the_report_gives_the_totals_each_page_and_the_first_pairs_that_broke(tmp_path):
    broken = [(f"line {n} | of the page", f"line {n + 1}") for n in range(9)]
    low = PageScore(
        "low.pdf",
        1,
        "generated",
        "two columns",
        Score(pairs=10, pairs_kept=1, headings=2, headings_found=1, called=4, called_right=1, false_tables=1),
        broken,
    )
    high = PageScore(
        "high.pdf",
        2,
        "real",
        "one column",
        Score(pairs=100, pairs_kept=99, furniture=2, furniture_left_out=1, body_left_out=3),
        [("one", "two")],
    )
    files = write_layout(report_of(low, high), tmp_path / "out")
    assert files == {"json": tmp_path / "out" / "layout.json", "markdown": tmp_path / "out" / "layout.md"}
    data = json.loads(files["json"].read_text(encoding="utf8"))
    assert data["totals"]["all"] == {
        "order": pytest.approx(100 / 110),
        "headings_found_share": 0.5,
        "headings_right_share": 0.25,
        "furniture_left_out_share": 0.5,
        "pairs": 110,
        "pairs_kept": 100,
        "headings": 2,
        "headings_found": 1,
        "called": 4,
        "called_right": 1,
        "false_tables": 1,
        "furniture": 2,
        "furniture_left_out": 1,
        "body_left_out": 3,
    }
    assert data["totals"]["real"]["headings_found_share"] is None
    assert data["pages"][0]["file"] == "low.pdf" and len(data["pages"][0]["broken"]) == 9
    text = files["markdown"].read_text(encoding="utf8")
    assert "2 pages of 2 PDFs" in text
    assert (
        "| all | 2 | 90.9% (100 of 110) | 50.0% (1 of 2) | 25.0% (1 of 4) | 1 | 50.0% (1 of 2) | 3 |" in text
    )
    assert "| low.pdf | 1 | two columns | 10.0% (1 of 10) |" in text
    assert "| high.pdf | 2 | one column | 99.0% (99 of 100) | none | none | 0 | 50.0% (1 of 2) | 3 |" in text
    below = text.split("## Pairs that broke")[1]
    assert "low.pdf, page 1" in below and "high.pdf" not in below  # a page above 98% is not a low one
    assert below.count("\n- ") == 5 and "and 4 more" in below


def test_the_same_run_writes_the_same_report(half, tmp_path):
    first = write_layout(run_layout(half, Config()), tmp_path / "one")
    second = write_layout(run_layout(half, Config(jobs=1)), tmp_path / "two")
    for name in ("json", "markdown"):
        assert first[name].read_bytes() == second[name].read_bytes()


# --- the command --------------------------------------------------------------------------------------------


def test_the_evaluate_command_scores_a_layout_set(half, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["evaluate", "--layout", str(half), "--out", str(out)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["files"] == {"json": str(out / "layout.json"), "markdown": str(out / "layout.md")}
    assert shown["pages"] == 3
    assert set(shown["totals"]) == {"all", "generated"}
    assert shown["totals"]["all"]["pairs"] == 13
    assert (out / "layout.md").is_file()
    # it judges nothing: a low score is no error


def test_the_evaluate_command_exits_1_when_the_set_cannot_be_scored(half, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["evaluate", "--layout", str(tmp_path / "nowhere"), "--out", str(out)]) == 1
    assert "is not a folder" in json.loads(capsys.readouterr().err)["error"]
    (half / "labels.jsonl").write_text("{}\n", encoding="utf8")
    assert main(["evaluate", "--layout", str(half), "--out", str(out)]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "line 1: missing field 'file'"
    (half / "labels.jsonl").unlink()
    assert main(["evaluate", "--layout", str(half), "--out", str(out)]) == 1
    assert "labels.jsonl" in json.loads(capsys.readouterr().err)["error"]
    assert not out.exists()


def test_a_pdf_of_the_set_that_cannot_be_read_exits_1(half, tmp_path, capsys):
    data = b"not a PDF"
    (half / "columns.pdf").write_bytes(data)
    write_labels(half, ROW | {"file": "columns.pdf", "sha256": hashlib.sha256(data).hexdigest()})
    assert main(["evaluate", "--layout", str(half), "--out", str(tmp_path / "out")]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "columns.pdf: The file is not a PDF."


@pytest.mark.parametrize("given", [[], ["refs", "--layout", "layout"]])
def test_evaluate_takes_a_folder_of_references_or_a_layout_set(given, tmp_path, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["evaluate", *given, "--out", str(tmp_path / "out")])
    assert stopped.value.code == 2
    assert "FOLDER or --layout" in capsys.readouterr().err


@pytest.mark.parametrize("option", ["--names", "--chunking"])
def test_a_layout_set_is_scored_alone(option, tmp_path, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["evaluate", "--layout", "layout", option, "rows.jsonl", "--out", str(tmp_path / "out")])
    assert stopped.value.code == 2
    assert option in capsys.readouterr().err


def test_a_folder_of_references_may_still_come_after_the_options(tmp_path, capsys):
    assert main(["evaluate", "--out", str(tmp_path / "out"), str(tmp_path / "nowhere")]) == 1
    assert main(["evaluate", "--out", str(tmp_path), str(tmp_path / "nowhere"), "--fresh"]) == 1
    assert "FOLDER" not in capsys.readouterr().err


def test_the_layout_switch_is_in_the_help_of_evaluate_and_the_docstring_has_the_exit_code(capsys):
    import ragnaroq.cli as cli

    with pytest.raises(SystemExit):
        main(["evaluate", "--help"])
    assert "--layout" in capsys.readouterr().out
    assert "--layout" in cli.__doc__
