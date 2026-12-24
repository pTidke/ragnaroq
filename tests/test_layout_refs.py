"""Checks on the layout reference sets in references/layout/. They never run the scorer.

Of the held-out half they take names, counts and hashes, and nothing of what its pages say.
"""

import hashlib
import importlib
import json
import sys
from collections import Counter
from pathlib import Path

import pdfplumber
import pytest
from pypdf import PdfReader

from ragnaroq import layouteval

LAYOUT = Path(__file__).resolve().parent.parent / "references" / "layout"
HALVES = ("tuning", "heldout")
# What the held-out half holds besides its pages: all that says more about them, and two files that keep
# searches and diffs out.
CLOSED = {"SOURCES.md", "fetch.py", "make.py", ".gitattributes", ".ignore"}
HELDOUT_LABELS = "414bca0b0d9e35f107af808403c0dacb8f06a8fc048224bce252f888b5a9fc87"


@pytest.fixture
def scripts(monkeypatch):
    """Import a script of references/layout by its name."""
    monkeypatch.syspath_prepend(str(LAYOUT))
    yield importlib.import_module
    for name in ("labels", "drawing", "look", "make_generated", "publisher", "fetch_real"):
        sys.modules.pop(name, None)


def pages_of(half):
    """The labelled pages of a half as (file, sha256, page, kind), so that no failure can print a line."""
    folder = LAYOUT / half
    if half == "heldout" and not folder.exists():
        pytest.skip("the held-out half is left out of this checkout")
    return [(page.file, page.sha256, page.page, page.kind) for page in layouteval.load_truth(folder)]


def sizes_of(half):
    """How many PDFs, lines and headings a half holds, as numbers alone."""
    pages = layouteval.load_truth(LAYOUT / half)
    marks = [line.heading for page in pages for line in page.lines]
    return len({page.file for page in pages}), len(marks), marks.count(True)


@pytest.mark.parametrize("half", HALVES)
def test_each_half_holds_the_files_that_are_labelled_and_no_other(half):
    pages = pages_of(half)
    folder = LAYOUT / half
    hashes = {file: sha256 for file, sha256, _, _ in pages}
    names = {path.name for path in folder.iterdir()} - (CLOSED if half == "heldout" else set())
    assert sorted(names) == sorted([*hashes, "labels.jsonl"])
    for file, sha256 in hashes.items():
        assert hashlib.sha256((folder / file).read_bytes()).hexdigest() == sha256, file
        count = len(PdfReader(folder / file).pages)
        assert count <= 3, file
        assert sorted(page for name, _, page, _ in pages if name == file) == list(range(1, count + 1)), file


def test_no_file_is_in_both_halves():
    tuning, heldout = pages_of("tuning"), pages_of("heldout")
    assert not {page[1] for page in tuning} & {page[1] for page in heldout}


def test_the_tuning_half_has_its_sizes():
    assert Counter(kind for *_, kind in pages_of("tuning")) == {"generated": 15, "real": 10}
    sources = [page.source for page in layouteval.load_truth(LAYOUT / "tuning") if page.kind == "real"]
    assert all(source.startswith(("https://www.govinfo.gov/", "https://www.irs.gov/")) for source in sources)
    assert sum(path.stat().st_size for path in (LAYOUT / "tuning").iterdir()) < 3_000_000


def test_the_heldout_half_is_the_one_the_readme_names():
    """Its labels hold the hash of each PDF, so one hash pins all of it."""
    folder = LAYOUT / "heldout"
    assert Counter(kind for *_, kind in pages_of("heldout")) == {"generated": 15, "real": 11}
    assert sizes_of("heldout") == (20, 1788, 138)
    assert hashlib.sha256((folder / "labels.jsonl").read_bytes()).hexdigest() == HELDOUT_LABELS
    assert sum(path.stat().st_size for path in folder.iterdir()) < 3_000_000
    readme = (LAYOUT / "README.md").read_text(encoding="utf8")
    assert "| `heldout/` | 15 generated pages and 11 real ones, in 20 PDFs |" in readme
    assert "1,788 labelled lines, 138 of them headings" in readme and f"`{HELDOUT_LABELS}`" in readme


def test_the_generated_pages_are_made_again_byte_for_byte(scripts, tmp_path):
    scripts("make_generated").make(tmp_path)
    made = sorted(path.name for path in tmp_path.glob("*.pdf"))
    assert made == sorted({file for file, _, _, kind in pages_of("tuning") if kind == "generated"})
    for name in made:
        assert (tmp_path / name).read_bytes() == (LAYOUT / "tuning" / name).read_bytes(), name
    committed = scripts("labels").load(LAYOUT / "tuning")
    assert scripts("labels").load(tmp_path) == [row for row in committed if row["kind"] == "generated"]


def test_spare_spaces_in_a_text_to_draw_are_no_words(scripts):
    words_of = scripts("drawing").words_of
    assert words_of(" two  *bold  words* ") == words_of("two *bold words*")


def test_every_labelled_line_of_the_tuning_half_is_what_is_printed_in_its_box():
    for page in layouteval.load_truth(LAYOUT / "tuning"):
        with pdfplumber.open(LAYOUT / "tuning" / page.file) as pdf:
            chars = pdf.pages[page.page - 1].chars
        for line in page.lines:
            x0, top, x1, bottom = line.box
            inside = "".join(
                char["text"]
                for char in chars
                if x0 <= (char["x0"] + char["x1"]) / 2 <= x1
                and top <= (char["top"] + char["bottom"]) / 2 <= bottom
            )
            printed, said = Counter(layouteval.letters(inside)), Counter(layouteval.letters(line.text))
            # the marks for the proofs, above the page, have boxes that reach down to it and overlap
            assert printed == said or (line.role == "furniture" and printed >= said), (page.file, line.text)


def test_the_example_in_the_readme_is_a_line_of_the_set():
    readme = (LAYOUT / "README.md").read_text(encoding="utf8")
    (example,) = [json.loads(line) for line in readme.splitlines() if line.startswith('{"file"')]
    rows = (LAYOUT / "tuning" / "labels.jsonl").read_text(encoding="utf8").splitlines()
    (row,) = [row for row in map(json.loads, rows) if (row["file"], row["page"]) == (example["file"], 1)]
    assert all(line in row["lines"] for line in example["lines"])
    shortened = {"sha256", "lines"}
    assert {name: row[name] for name in row if name not in shortened} == {
        name: example[name] for name in example if name not in shortened
    }


def test_the_readme_has_every_source_and_every_page(scripts):
    readme = (LAYOUT / "README.md").read_text(encoding="utf8")
    pages, documents = layouteval.load_truth(LAYOUT / "tuning"), scripts("fetch_real").DOCUMENTS
    for document in documents:
        assert f"| `{document.file}` | {document.pdf} | `{document.sha256}` |" in readme
    assert {page.file for page in pages if page.kind == "real"} == {document.file for document in documents}
    said, file = {}, ""
    for line in readme.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) > 3 and cells[1].isdigit():
            file = cells[0].strip("`") or file  # only the first page of a file names it
            said[file, int(cells[1])] = cells[2:]
    assert set(said) == {(page.file, page.page) for page in pages}
    for page in pages:
        cells = said[page.file, page.page]
        assert page.layout == cells[0] if page.kind == "generated" else str(len(page.lines)) == cells[1]


def test_the_guide_gives_the_scores_of_the_reports():
    """Its table has a row for each half and version: the totals that the two reports begin with."""
    root = LAYOUT.parent.parent
    before, after = (
        [
            line.split(" | ", 2)[2]
            for line in (root / f"references/results/2026-12-layout-{when}.md").read_text("utf8").splitlines()
            if line.startswith("| all |")
        ]
        for when in ("before", "after")
    )
    guide = (root / "docs/evaluating.md").read_text(encoding="utf8")
    rows = ("Held-out, 0.7.0", "Held-out, 0.6.2", "Tuning, 0.7.0", "Tuning, 0.6.2")
    for name, scores in zip(rows, [*after, *before], strict=True):
        assert f"| {name} | {scores}\n" in guide


# --- how a real page is checked against its publisher's text ------------------------------------------------


def frame(labels, *texts, role="body"):
    return [labels.line(text, (0, 10 * n, 100, 10 * n + 9), role) for n, text in enumerate(texts)]


@pytest.fixture
def paper(scripts):
    """The publisher's text of a small page, and its two columns as they are printed."""
    labels, publisher = scripts("labels"), scripts("publisher")
    said = publisher.Passage
    text = [
        said("Rules for the care of old maps", "heading", 1),
        said("\n"),
        said("SUMMARY:", "either"),
        said(" These rules say how maps are kept, and who may lend them.1 "),
        said("1 The first rules are of 1950.", "note"),
        said("How to ask.", "either"),
        said(" "),
        said("Write to the "),
        said("map room"),
        said(" a week before."),
        said("Room Days North Monday South Friday", "table"),
    ]
    left = frame(
        labels, "Rules for the care of", "old maps", "SUMMARY: These rules say how maps are", "kept,"
    )
    right = frame(
        labels, "and who may lend them.¹", "How to ask.", "Write to the map room a week be-", "fore."
    )
    note = frame(labels, "¹ The first rules are", "of 1950.", role="note")
    table = frame(labels, "Room Days", "South Friday", "North Monday", role="table")
    return publisher.check, text, [left, note, right, table]


def test_a_page_that_follows_its_publisher_is_accepted_and_its_headings_are_marked(paper):
    check, text, (left, note, right, table) = paper
    assert check([left, note, right, table], text) == 31 + 7 + 6  # words of the text, the note, the table
    assert [line["heading"] for line in left] == [True, True, False, False]
    assert [line["level"] for line in left] == [1, 1, 0, 0]
    # a label that begins a line is no heading of its own; with the line to itself it could be either
    assert [line["heading"] for line in right] == [False, None, False, False]


def test_columns_in_the_wrong_order_are_refused(paper):
    check, text, (left, _, right, _) = paper
    with pytest.raises(ValueError, match="the page goes on 'rulesforthecare"):
        check([right, left], text)


def test_a_line_that_is_missing_or_read_twice_is_refused(paper):
    check, text, (left, _, right, _) = paper
    with pytest.raises(ValueError, match="the page goes on 'howtoask"):
        check([left, right[1:]], text)
    with pytest.raises(ValueError, match="the page goes on 'fore"):
        check([left, [*right, right[-1]]], text)


def test_other_letters_and_other_spaces_are_refused(paper):
    check, text, (left, _, right, _) = paper
    left[1]["text"] = "o1d maps"
    with pytest.raises(ValueError, match="the page goes on '1dmaps"):
        check([left, right], text)
    left[1]["text"] = "oldmaps"
    with pytest.raises(ValueError, match="other spaces in 'oldmaps'"):
        check([left, right], text)


def test_a_heading_that_ends_within_a_line_is_left_to_a_person(paper):
    check, text, (left, _, right, _) = paper
    left[1:3] = [left[1] | {"text": "old maps SUMMARY: These rules say how maps are"}]
    with pytest.raises(
        ValueError, match="'Rules for the care of old maps' ends within the line 'old maps SUMMARY"
    ):
        check([left, right], text)


def test_a_page_that_the_publisher_says_twice_is_refused(paper):
    check, text, (_, _, right, _) = paper
    with pytest.raises(ValueError, match="holds this twice"):
        check([right[-1:]], [*text, text[-2]])


def test_a_table_is_compared_as_a_heap_and_a_missing_row_is_refused(paper):
    check, text, (left, _, right, table) = paper
    assert check([table], text) == 6  # its rows stand in another order in the publisher's text
    with pytest.raises(ValueError, match="no table of the publisher's"):
        check([left, right, table[:-1]], text)


def test_the_marks_of_a_note_are_checked_with_its_text(paper):
    check, text, (left, note, right, _) = paper
    note[0]["text"] = "² The first rules are"
    with pytest.raises(ValueError, match="the page goes on '2thefirst"):
        check([left, note, right], text)


def test_the_lines_of_a_drawn_page_are_those_its_drawing_recorded(scripts):
    """The lines of the real pages come from `printed`. On a generated page the truth is known without it."""
    publisher = scripts("publisher")
    rows = scripts("labels").load(LAYOUT / "tuning")
    row = next(row for row in rows if row["layout"] == "two columns, level")
    with pdfplumber.open(LAYOUT / "tuning" / row["file"]) as pdf:
        page = pdf.pages[row["page"] - 1]
        middle = float(page.width) / 2
        body = [line for line in row["lines"] if line["role"] != "furniture"]
        top, bottom = min(line["box"][1] for line in body), max(line["box"][3] for line in body)
        columns = (0, top, middle, bottom), (middle, top, page.width, bottom)
        lines = [line for x in columns for line in publisher.printed(page, publisher.Frame(*x))]
    assert [line["text"] for line in lines] == [line["text"] for line in body]
