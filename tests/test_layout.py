"""Which parts of a page are read one after the other (`layout.regions`), and which places hold a table that has
no ruled lines (`layout.grids`). The pages are lists of characters, as pdfplumber gives them."""

import random
import time

import pytest

from ragnaroq import layout

WIDTH = 0.5  # of the type size: every letter is as wide as this


def put(x: float, y: float, text: str, size: float = 10, upright: bool = True) -> list[dict]:
    """The characters of `text`, with its left end at `x` and its foot at `y`."""
    wide = WIDTH * size
    return [
        {
            "text": letter,
            "x0": x + wide * n,
            "x1": x + wide * (n + 1),
            "top": y - size,
            "bottom": y,
            "size": size,
            "upright": upright,
        }
        for n, letter in enumerate(text)
    ]


def column(x: float, y: float, texts, step: float = 12, size: float = 10) -> list[dict]:
    return [char for n, text in enumerate(texts) for char in put(x, y + step * n, text, size)]


def read(regions) -> list[list[str]]:
    """The lines of each region, as text."""
    found = []
    for region in regions:
        rows: dict[float, list[dict]] = {}
        for char in region.chars:
            rows.setdefault(char["bottom"], []).append(char)
        lines = [sorted(row, key=lambda c: c["x0"]) for _, row in sorted(rows.items())]
        found.append(["".join(c["text"] for c in row) for row in lines])
    return found


LEFT = [
    "the harbour master keeps a list",  # 31 letters: 155 points at size 10
    "of every vessel that enters it,",
    "with the name of its owner and",
    "the berth it was given. Fees are",
    "due on the last day of a month",
]
RIGHT = [
    "and a vessel that leaves early",
    "pays them in full. The council",
    "may lower a fee for a boat that",
    "is under repair, when its owner",
    "asks for it before it is due.",
]


@pytest.mark.parametrize("shift", [0, 5, 7.5])
def test_two_columns_are_read_one_after_the_other(shift):
    page = column(50, 100, LEFT) + column(230, 100 + shift, RIGHT)
    assert read(layout.regions(page)) == [LEFT, RIGHT]


def test_the_order_in_the_file_does_not_matter():
    page = column(50, 100, LEFT) + column(230, 100, RIGHT)
    assert read(layout.regions(page[::-1])) == [LEFT, RIGHT]


def test_a_title_over_both_columns_comes_first_and_a_note_below_them_last():
    title, note = (
        "Rules for the use of the harbour and its three basins",
        "Adopted by the council in the spring",
    )
    page = put(60, 60, title, 14) + column(50, 100, LEFT) + column(230, 100, RIGHT) + put(120, 190, note)
    assert read(layout.regions(page)) == [[title], LEFT, RIGHT, [note]]


def test_three_columns():
    third = [line.replace("the", "one") for line in LEFT]
    page = column(50, 100, LEFT) + column(230, 104, RIGHT) + column(410, 100, third)
    assert read(layout.regions(page)) == [LEFT, RIGHT, third]


def test_columns_above_and_below_a_table_as_wide_as_both():
    page = column(50, 100, LEFT) + column(230, 100, RIGHT)
    page += put(60, 180, "North") + put(300, 180, "42") + put(60, 192, "South") + put(300, 192, "18")
    page += column(50, 220, RIGHT) + column(230, 220, LEFT)
    regions = read(layout.regions(page, tables=[(50, 165, 390, 197)]))
    assert regions == [LEFT, RIGHT, ["North42", "South18"], RIGHT, LEFT]


def test_a_few_lines_under_a_gutter_that_divides_the_page_elsewhere_are_columns_too():
    title = "What the fees of the harbour were in each of the last ten years"
    page = column(50, 100, LEFT) + column(230, 100, RIGHT)
    page += column(50, 180, LEFT[:3]) + column(230, 180, RIGHT[:2]) + put(50, 230, title)
    assert read(layout.regions(page)) == [LEFT + LEFT[:3], RIGHT + RIGHT[:2], [title]]
    between = "One line that is as wide as both of the columns, and divides them"
    page += put(50, 166, between)
    assert read(layout.regions(page)) == [LEFT, RIGHT, [between], LEFT[:3], RIGHT[:2], [title]]


def test_a_table_without_lines_ends_the_columns_like_a_ruled_one():
    """Its cells leave the gutter free, so the white band goes on through it and into the text below."""
    rows = [
        ["Basin", "Side", "Depth", "Fee"],
        ["North", "West quay", "6 m", "1,250"],
        ["South", "Pontoon", "4 m", "940"],
    ]
    grid = table(rows * 2, y=190, places=(0, 100, 190, 270))
    page = column(50, 100, LEFT) + column(230, 100, RIGHT) + grid
    page += column(50, 300, LEFT) + column(230, 300, RIGHT[:3])
    left, right, middle, lower_left, lower_right = layout.regions(page)
    assert read([left, right, lower_left, lower_right]) == [LEFT, RIGHT, LEFT, RIGHT[:3]]
    assert ["".join(row) for row in rows * 2] == read([middle])[0] and len(layout.grids(middle)) == 1


def test_a_drawn_line_across_the_page_ends_the_columns_above_it():
    page = column(50, 100, LEFT) + column(230, 100, RIGHT) + column(50, 172, LEFT) + column(230, 172, RIGHT)
    assert read(layout.regions(page)) == [LEFT * 2, RIGHT * 2]
    assert read(layout.regions(page, rules=[(50, 155, 390, 155)])) == [LEFT, RIGHT, LEFT, RIGHT]
    # A short one, such as the line above footnotes, does not.
    assert read(layout.regions(page, rules=[(200, 155, 230, 155)])) == [LEFT * 2, RIGHT * 2]


def test_a_line_a_little_longer_than_its_column_does_not_end_the_gutter():
    """An address or a formula that sticks out into the white between two columns, as LaTeX lets it."""
    long = "a list on harbour.example/rules/19"  # 7 points short of the right column
    page = column(50, 100, [*LEFT, long, *LEFT]) + column(227, 100, [*RIGHT, RIGHT[0], *RIGHT])
    assert read(layout.regions(page)) == [[*LEFT, long, *LEFT], [*RIGHT, RIGHT[0], *RIGHT]]


# ---- text beside the text


NOTES = ["The office opens at", "eight. It is shut", "on every Sunday."]


def test_a_sidebar_on_other_heights_is_a_text_of_its_own():
    page = column(50, 100, LEFT) + column(230, 97, NOTES, step=16)
    assert read(layout.regions(page)) == [LEFT, NOTES]


@pytest.mark.parametrize("x, first", [(220, 0), (4, 1)])
def test_a_note_in_the_margin_in_smaller_type_is_a_text_of_its_own(x, first):
    """Even a single word, level with a line of the text."""
    page = column(50, 100, LEFT + RIGHT) + put(x, 112, "Fees due.", 7)
    assert read(layout.regions(page))[first] == LEFT + RIGHT
    assert read(layout.regions(page))[1 - first] == ["Fees due."]


TITLE = ["Rules for", "Harbours", "and their", "Basins"]
CONTENTS = [
    "What is new",
    "Who must pay",
    "How to ask for a berth",
    "Fees",
    "When a berth is lost",
    "Where to write",
]


def test_a_title_beside_small_type_is_a_text_of_its_own():
    """As on a cover, beside a list of the contents: no line holds both."""
    title = [char for n, text in enumerate(TITLE) for char in put(50, 100 + 32 * n, text, 28)]
    contents = [
        char
        for n, text in enumerate(CONTENTS)
        for char in put(300, 90 + 22 * n, text, 9) + put(480, 90 + 22 * n, str(n + 1), 9)
    ]
    regions = layout.regions(title + contents)
    assert read(regions) == [TITLE, [f"{text}{n}" for n, text in enumerate(CONTENTS, start=1)]]
    assert [layout.grids(region) for region in regions] == [[], []]


def test_a_large_number_beside_its_line_is_read_across():
    page = put(50, 112, "42", 28) + column(
        120, 100, ["berths in the north basin", "are free from May to June"]
    )
    assert len(layout.regions(page)) == 1


def test_line_numbers_in_the_margin_stay_with_their_lines():
    page = column(50, 100, LEFT + RIGHT) + [
        char for n in range(10) for char in put(30, 100 + 12 * n, str(n + 1), 7)
    ]
    assert len(layout.regions(page)) == 1


TIP = [
    "Each boat pays by itself.",
    "If you and your neighbour each",
    "keep a boat here, you may want",
    "to pay both fees at one time.",
]


@pytest.mark.parametrize("height", [12, 18, 24])  # level with a line of the paragraph, or between two
def test_a_word_beside_a_paragraph_is_read_before_it(height):
    """The word in a picture, such as TIP, beside the middle of the text it belongs to."""
    paragraph = column(90, 112, TIP[1:])
    page = (
        put(50, 100, TIP[0])
        + put(55, 112 + height, "TIP", 6)
        + paragraph
        + put(50, 148, "The clerk knows more.")
    )
    assert read(layout.regions(page)) == [[TIP[0]], ["TIP"], TIP[1:], ["The clerk knows more."]]


def test_two_marks_of_one_picture_are_read_before_the_paragraph():
    page = (
        put(50, 100, TIP[0]) + put(60, 126, "!", 15) + put(52, 135, "CAUTION", 5) + column(90, 112, TIP[1:])
    )
    assert read(layout.regions(page)) == [[TIP[0]], ["!", "CAUTION"], TIP[1:]]


def test_a_mark_close_to_its_paragraph():
    """The first lines are set in to make room for the picture, with 6 points between them."""
    text = ["The berth of an owner who", "died may go to a child of", "Port Elm, or to a widow in"]
    page = (
        column(50, 88, ["Fees are due in", TIP[0]])
        + put(70, 128, "!", 20)
        + put(66.5, 134, "CAUTION", 5)
        + column(90, 112, text)
        + put(50, 148, "the year that follows.")
    )
    assert read(layout.regions(page)) == [
        ["Fees are due in", TIP[0]],
        ["!", "CAUTION"],
        text,
        ["the year that follows."],
    ]
    number = [char for char in page if char["size"] == 10] + put(70, 128, "7", 20)
    assert len(layout.regions(number)) == 1


@pytest.mark.parametrize(
    "label, lines",
    [
        (
            "2.",
            [
                "goes on from the page before it",
                "the second item of the list is",
                "as long as the first one was",
            ],
        ),
        (
            "Vessel",
            ["the title to a berth;", "means any ship or boat that is", "longer than four metres and"],
        ),
        (
            "Address",
            ["Harbour Board of Port Elm", "12 Quay Street, on the first", "floor of the old customs house"],
        ),
        (
            "(b)",
            ["the owner of the vessel, or", "the master who is in command", "of it when it enters the port"],
        ),
    ],
)
def test_a_label_stays_with_the_line_it_names(label, lines):
    """What stands above that line, set in like it, goes on from the column before."""
    page = put(50, 112, label) + column(100, 100, lines)
    assert len(layout.regions(page)) == 1


FAULTS = [
    "What you see",
    "The pump does not start at all.",
    "The pump starts and then stops.",
    "The water comes out too slowly.",
    "There is a loud noise from it.",
]
REMEDIES = [
    "What to do",
    "Check that the main fuse is in.",
    "Clean the filter and the pipe.",
    "Open the valve on its left side",  # a new sentence after it, without a full stop
    "Tighten the bolts of the frame.",
]


CAPITALS = [
    "THE MASTER KEEPS A FULL LIST.",
    "OF EVERY BOAT IT TELLS THE NAME",
    "AND THE BERTH. FEES ARE DUE ON",
    "THE LAST DAY OF THE MONTH.",
]


def test_rows_of_two_sentences_are_read_across():
    assert len(layout.regions(column(50, 100, FAULTS) + column(230, 100, REMEDIES))) == 1


@pytest.mark.parametrize(
    "left, right, shift",
    [
        (FAULTS, REMEDIES, 5),  # not level
        (LEFT, RIGHT, 0),  # they go on from line to line
        (FAULTS, RIGHT, 0),
        (CAPITALS, CAPITALS, 0),  # where a capital does not say that something begins
        # The items of a list that is set in two columns.
        ([f"{n}. {t}" for n, t in enumerate(FAULTS, 1)], [f"{n}. {t}" for n, t in enumerate(REMEDIES, 6)], 0),
    ],
)
def test_what_are_no_rows_of_two_sentences(left, right, shift):
    page = column(50, 100, left) + column(240, 100 + shift, right)
    assert read(layout.regions(page)) == [left, right]


def cells_beside(rows, step=12, gap=8) -> list[dict]:
    page, y = [], 100.0
    for left, right in rows:
        page += column(50, y, left, step) + column(230, y, right, step)
        y += step * max(len(left), len(right)) + gap
    return page


QUESTIONS = [
    (["Who may moor at the north quay?"], ["Any vessel with the consent of", "the harbour master."]),
    (["What does a day at the quay", "cost for a boat of ten metres?"], ["The fee is on the list."]),
    (["When is the office open?"], ["From eight to noon, each day", "but Sunday."]),
]


def test_rows_of_several_lines_are_read_cell_by_cell():
    """When the same white divides both sides. Paragraphs that only happen to be as long are two columns."""
    page = cells_beside(QUESTIONS)
    assert read(layout.regions(page)) == [cell for row in QUESTIONS for cell in row]
    equal = [(LEFT[:2] + ["it."], RIGHT[:2] + ["so."])] * 3
    assert len(layout.regions(cells_beside(equal))) == 2


POLICY = [
    "We pay back the full price within",
    "thirty days of the sale.",
    "We mend the goods free of charge",
    "for two years after the sale.",
    "We do not exchange what was made",
    "to order, or cut to a length.",
]


@pytest.mark.parametrize("gap", [0, 6])
def test_labels_in_small_type_stay_with_the_lines_they_name(gap):
    page = []
    for n, label in enumerate(("Refunds", "Repairs", "Exchanges")):
        y = 100 + n * (24 + gap)
        page += put(50, y, label, 7) + column(120, y, POLICY[2 * n : 2 * n + 2])
    assert len(layout.regions(page)) == 1


def test_notes_beside_the_middle_of_a_text_are_no_labels():
    """On the left of lines that go on from the one before, or on the right of lines that go on in the next."""
    text = LEFT + RIGHT + LEFT
    for x, order in ((4, slice(None)), (220, slice(None, None, -1))):
        page = column(50, 100, text) + put(x, 112, "Lists.", 6) + put(x, 172, "Boats.", 6)
        assert read(layout.regions(page)) == [["Lists.", "Boats."], text][order]


# ---- what is read across


def across(*columns, step: float = 12) -> int:
    """How many regions a page with these columns side by side has."""
    x, page = 50.0, []
    for texts in columns:
        page += column(x, 100, texts, step)
        x += max(len(text) for text in texts) * WIDTH * 10 + 30
    return len(layout.regions(page))


def test_what_belongs_together_is_read_across():
    contents = [
        "Berths and who may use them",
        "Fees that fall due each month",
        "Repairs to the quay",
        "Notices",
    ]
    assert across([*contents, *contents], ["1", "4", "9", "12", "13", "14", "15", "20"]) == 1
    assert across(["1.", "2.", "3.", "4.", "5."], LEFT) == 1
    labels = ["Name of the vessel", "Its owner", "Length in metres", "Year it was built"]
    assert across(labels, ["Grey Heron", "A. Marsh", "11.4", "1998"]) == 1


def test_the_cells_of_a_table_are_not_columns_of_text():
    """Cells of several lines, some of which go on in the next line."""
    rows = [
        ("Reports of faults", "Workdays in", "Alert the owner within", "98 of 100"),
        ("in the network", ""),
    ]
    page = []
    for n, row in enumerate(rows * 4):
        for x, cell in zip((50, 160, 240, 380), row, strict=False):
            page += put(x, 100 + 12 * n, cell)
    assert len(layout.regions(page)) == 1


def test_a_page_of_one_column_comes_back_as_it_was():
    page = column(50, 100, [f"{left} {right}" for left, right in zip(LEFT, RIGHT, strict=True)])
    (region,) = layout.regions(page)
    assert region.chars == page


def test_justified_lines_with_wide_gaps_are_one_column():
    page = []
    for n in range(8):
        for x, text in ((50, "actions and"), (120 + n % 3, "not just to"), (200, "grants and co-")):
            page += put(x, 100 + 12 * n, text)
    assert len(layout.regions(page)) == 1


# ---- nothing is lost, and no page takes long


def test_every_character_is_in_one_region():
    page = put(0, 700, "turned", upright=False) + column(50, 100, LEFT) + column(230, 100, RIGHT)
    page += put(100, 300, "   ") + put(50, 90, " ") + put(500, 640, "x", 0.001)
    regions = layout.regions(page)
    assert len(regions) > 2
    assert sorted(id(char) for region in regions for char in region.chars) == sorted(
        id(char) for char in page
    )
    assert "".join(char["text"] for char in regions[-1].chars).startswith("turned")


def test_an_empty_page():
    (region,) = layout.regions([])
    assert region.chars == [] and layout.grids(region) == []


@pytest.mark.timing
@pytest.mark.parametrize("shape", ["stairs", "grid", "heap"])
def test_a_page_made_to_be_slow_is_read_across(shape):
    many = 6000
    if shape == "stairs":  # each piece a little lower and further to the right
        page = [char for n in range(many) for char in put(n * 0.1, 10 + n * 0.1, "x", 1)]
    elif shape == "grid":
        page = [char for n in range(many) for char in put(20 * (n % 77), 10 + 4 * (n // 77), "xy", 3)]
    else:  # all at one height, but for a hair
        page = [char for n in range(many) for char in put(11 * (n % 50), 400 + n * 0.02, "x", 5)]
    start = time.process_time()
    regions = layout.regions(page)
    assert time.process_time() - start < 4
    assert sum(len(region.chars) for region in regions) == len(page)


# ---- tables without ruled lines


def cells(page, tables=()) -> list[list[list[str]]]:
    found = []
    (region,) = layout.regions(page, tables)
    for grid in layout.grids(region):
        texts = [["".join(char["text"] for char in cell) for cell in row] for row in grid.rows]
        found.append(texts)
    return found


FEES = [["Vessel", "Length", "Fee"], ["Grey Heron", "11.4 m", "1,250"], ["Blue Tern", "8.2 m", "940"]]


def table(rows, x=50, y=100, step=14, places=(0, 120, 200, 280)) -> list[dict]:
    return [
        char
        for n, row in enumerate(rows)
        for place, cell in zip(places, row, strict=False)
        for char in put(x + place, y + step * n, cell)
    ]


def test_text_that_stands_in_columns_is_a_table():
    assert cells(table(FEES)) == [FEES]


def test_the_text_around_a_table_is_not_in_it():
    page = put(50, 60, "The fees of the harbour are as follows, for each day:") + table(FEES)
    page += put(50, 160, "They were agreed by the council in the spring of the year.")
    assert cells(page) == [FEES]


def test_an_empty_cell_keeps_its_place():
    rows = [*FEES, ["Red Kite", "", "1,610"], ["White Gull", "6.5 m", "720"]]
    assert cells(table(rows)) == [rows]


@pytest.mark.parametrize(
    "rows",
    [
        FEES[:2],  # two rows
        [row[:2] for row in FEES] * 2,  # two columns
        [[f"1.{n}", "Berths and moorings", str(n * 3)] for n in range(1, 9)],  # a contents list
        [["Section 1", "Berths", "ii"], ["Section 2", "Fees", "iv"], ["Section 3", "Fees", "ix"]] * 1,
    ],
)
def test_what_is_no_table(rows):
    assert cells(table(rows)) == []


def test_places_to_sign_side_by_side_are_no_table():
    names = ["By:", "/s/ Alex Marsh", "By:", "/s/ Kim Heron"], ["Name:", "Alex Marsh", "Name:", "Kim Heron"]
    rows = [*names, ["Title:", "Chair", "Title:", "Clerk"], ["Date:", "7 May", "Date:", "9 May"]]
    regions = layout.regions(table(rows, places=(0, 40, 200, 240)))
    assert [layout.grids(region) for region in regions] == [[], []]


def test_a_column_that_only_the_text_around_a_table_fills_is_none_of_its_own():
    """A short line above the table that starts to the right of all its columns."""
    page = put(400, 86, "In rupees") + table(FEES)
    assert cells(page) == [FEES]


def test_the_cells_of_a_column_stand_under_each_other():
    """Those of an index, whose entries, sub-entries and second lines are set in further and further, do not."""
    indents = ((0, 0, 8), (0, 8, 16), (8, 16, 0), (16, 0, 8), (0, 8, 0), (8, 0, 16))
    page = []
    for n, row in enumerate(indents):
        for x, indent, cell in zip(
            (50, 180, 310), row, ("Berths 2", "Fees due 11", "Log of 1998"), strict=True
        ):
            page += put(x + indent, 100 + 12 * n, cell)
    assert cells(page) == []


def test_the_cells_of_a_row_stand_on_one_line():
    """Three columns whose lines stand at three heights are no table."""
    page = [
        char
        for x, y, texts in ((50, 100, "abcdef"), (150, 104, "123456"), (250, 108, "uvwxyz"))
        for char in column(x, y, texts)
    ]
    assert cells(page) == []


def test_a_raised_mark_is_part_of_its_cell():
    page = table(FEES) + put(50 + 200 + 26, 100 + 14 - 4, "3", 6)
    assert cells(page) == [[FEES[0], [*FEES[1][:2], "1,2503"], FEES[2]]]


def test_a_list_set_in_columns_is_no_table():
    """An index, or names: every column holds the same kind of thing. A table has a column of its own kind."""
    index = [
        ["Berths 2", "Fees due 11", "Log book 3"],
        ["Boats 3, 9", "Fuel 12", "Moorings 9"],
        ["Cranes 7", "Keys 6", "Quay 10"],
    ]
    names = [
        ["Alex Marsh", "Kim Heron", "Sam Adler"],
        ["Jo Quill", "Lee Berg", "Max Stone"],
        ["Ravi Dale", "Uma Finch", "Zoe Tern"],
    ]
    assert cells(table(index * 2)) == [] and cells(table(names * 2)) == []
    berths = [["North basin", "42 berths", "6 m deep"], ["South basin", "18 berths", "4 m deep"]] * 2
    assert cells(table(berths)) == [berths]


@pytest.mark.parametrize("side", [0, 0.5, 1])  # to the left, in the middle, to the right
def test_columns_may_be_set_to_either_side(side):
    page = []
    for n, row in enumerate(FEES):
        for x, cell in zip((50, 180, 310), row, strict=True):
            page += put(x + side * (60 - len(cell) * 5), 100 + 12 * n, cell)
    assert cells(page) == [FEES]


OTHER_SIZES = [
    ["Rules", "Grey Heron", "1,250"],
    ["for the", "Blue Tern", "940"],
    ["Harbour", "Old Puffin", "1,100"],
    ["and its", "Red Kite", "760"],
    ["Basins", "Black Swan", "880"],
]


def test_the_cells_of_a_table_are_set_in_the_same_type():
    """A title is no column of the list beside it, even where its lines stand level with those of the list."""
    title, *beside = [list(row) for row in zip(*OTHER_SIZES, strict=True)]
    page = [
        char
        for n, row in enumerate(OTHER_SIZES)
        for x, size, cell in zip((50, 200, 300), (22, 9, 9), row, strict=True)
        for char in put(x, 100 + 24 * n, cell, size)
    ]
    regions = layout.regions(page)
    assert read(regions) == [title, ["".join(row) for row in zip(*beside, strict=True)]]
    assert [layout.grids(region) for region in regions] == [[], []]


def test_prose_in_a_grid_is_no_table():
    long = "every vessel that enters the basin is listed with the name of its owner and berth"
    rows = [["(a)", "1.", long], ["(b)", "2.", long], ["(c)", "3.", long]]
    assert cells(table(rows)) == []


def test_rows_that_stand_far_apart_are_no_table():
    assert cells(table(FEES, step=60)) == []


def test_text_in_a_ruled_table_is_not_found_twice():
    assert cells(table(FEES), tables=[(40, 80, 400, 140)]) == []


def test_leaders_are_no_cells():
    rows = [["Berths ............", "$ 42", "$ 61"], ["Fees ..............", "$ 18", "$ 20"]] * 2
    page = table(rows)
    page += [char for n in range(4) for char in put(172, 100 + 14 * n, "....")]
    assert [len(row) for row in cells(page)[0]] == [3] * 4


SHIPS = [
    ["Port", "2021", "2022", "2023"],
    ["North", "410", "395", "380"],
    ["South", "12", "11", "9"],
    ["East", "7", "8", "6"],
]


def test_a_table_ends_at_a_ruled_one():
    """Every second row stands on a grey field for each of its cells, and is a ruled table of its own."""
    page = table([SHIPS[0], *SHIPS[1:], *SHIPS[1:]], step=16)
    ruled = [(45, 100 + 16 * n - 12, 400, 100 + 16 * n + 3) for n in (1, 3, 5)]
    assert cells(page, ruled) == []
    page += table(SHIPS, y=300)
    assert cells(page, ruled) == [SHIPS]


@pytest.mark.parametrize(
    "x, caption",
    [
        (120, "Ships that came in at each of the ports"),
        (50, "Table 1. The ships that came in"),
        (160, "Ships that came in, by year"),
    ],
)
def test_a_caption_does_not_widen_the_columns(x, caption):
    above = put(x, 84, caption)
    assert cells(above + table(SHIPS)) == [SHIPS]
    assert cells(put(x, 70, caption) + above + table(SHIPS)) == [SHIPS]


def test_a_heading_over_two_columns_does_not_make_them_one():
    heads = put(50, 72, "Port") + put(170, 72, "Ships of the two kinds") + put(330, 72, "Tons")
    more = put(50, 86, "Name") + put(170, 86, "that came in to them") + put(330, 86, "in all")
    assert cells(heads + more + table(SHIPS)) == [SHIPS]
    between = put(50, 86, "Port") + put(190, 86, "Two years now") + put(330, 86, "2023")
    assert cells(between + table(SHIPS)) == [SHIPS]  # close to the one and over the other


def test_the_sign_of_a_currency_is_no_column():
    """The heading stands over the sign and the number, which are one cell."""
    page = put(50, 100, "Port") + put(172, 100, "Fees of 2021") + put(292, 100, "Fees of 2022")
    for n, (port, one, two) in enumerate(
        [("North", "410", "395"), ("South", "12", "11"), ("East", "7", "8")]
    ):
        y = 114 + 14 * n
        page += put(50, y, port) + put(170, y, "$") + put(220, y, one) + put(290, y, "$") + put(340, y, two)
    assert cells(page)[0][:2] == [["Port", "Fees of 2021", "Fees of 2022"], ["North", "$410", "$395"]]


def test_a_row_with_a_long_label_does_not_end_a_table():
    total = "Total of the goods for the quay"
    rows = [
        ["Item", "Qty", "Price"],
        ["Rope", "4", "25.00"],
        ["Fender", "2", "60.00"],
        [total, "", "220.00"],
        ["The goods for the other quay", "", ""],
        ["Lamp", "1", "61.00"],
        ["Paint", "3", "22.00"],
    ]
    assert cells(table(rows)) == [rows]
    # Such a row at the end is a line of the text, and so are several of them.
    assert cells(table(rows[:4])) == [rows[:3]]
    apart = [*rows[:3], *[[f"{total} {n}"] for n in range(3)], rows[0], *rows[5:]]
    assert cells(table(apart)) == [rows[:3], [rows[0], *rows[5:]]]


def test_a_line_and_a_footer_below_a_table_do_not_undo_it():
    """The footer stands in the columns of the table, but too few rows are left that fill them."""
    below = [
        ["", "", "", "24"],
        ["", "", "", "25"],
        ["", "", "", "26"],
        ["They were counted by the clerk each day."],
    ]
    page = table([*SHIPS, *below, ["Quay", "A-3", "", "2024"]])
    assert cells(page) == [[*SHIPS]]


def test_small_type_that_hangs_below_its_line_is_part_of_the_row():
    rows = [["Gas", "2021", "2022"], ["CO", "410", "395"], ["Soot", "3", "4"], ["PM", "12", "11"]]
    page = table(rows) + put(60, 100 + 14 + 3, "2", 6) + put(60, 100 + 42 + 3, "10", 6)
    assert cells(page) == [[rows[0], ["CO2", *rows[1][1:]], rows[2], ["PM10", *rows[3][1:]]]]


def test_a_cell_that_stands_a_little_lower_is_part_of_the_row():
    rows = [*SHIPS, ["West", "21", "", "23"]]
    page = table(rows) + put(250, 100 + 14 * 4 + 3, "22")
    assert cells(page) == [[*SHIPS, ["West", "21", "22", "23"]]]


# ---- blocks that are no running text


SOLD = ["Sold to:", "Grey Heron Shipping Ltd", "14 Quay Street", "Port Amsel"]
SHIP = ["Ship to:", "Marsh and Daughters", "Unit 3, Long Yard", "Norrvale"]


def parts(page) -> list[list[str]]:
    return read(layout.regions(page))


def test_two_addresses_under_their_labels_are_read_one_after_the_other():
    assert parts(column(50, 100, SOLD) + column(300, 100, SHIP)) == [SOLD, SHIP]
    # A value that stands beside its label is read with it.
    assert across(["Sold to:", "Date:", "Order:"], ["Grey Heron Ltd", "4 May", "118"]) == 1


def test_blocks_whose_lines_do_not_stand_level_are_read_one_after_the_other():
    left, right = SOLD[1:], ["Marsh and Daughters", "Long Yard", "Norrvale", "Westmark"]
    assert parts(column(50, 100, left) + column(300, 105, right)) == [left, right]
    assert parts(column(50, 100, left) + column(300, 100, right, step=15)) == [left, right]


def test_values_that_stand_a_little_lower_than_their_labels_are_read_with_them():
    labels, values = (
        ["Vessel", "Owner", "Length", "Built"],
        ["Grey Heron", "A. Marsh", "Eleven metres", "In 1998"],
    )
    page = column(50, 100, labels, step=20) + column(200, 102, values, step=20)
    assert len(layout.regions(page)) == 1


def test_a_label_in_the_middle_of_its_cell_is_read_with_it():
    page = []
    for n, name in enumerate(["Berths", "Repairs", "Notices"]):
        page += put(50, 106 + 40 * n, name) + column(
            200, 100 + 40 * n, ["Ask at the office", "of the harbour"]
        )
    assert len(layout.regions(page)) == 1


def test_a_block_above_another_is_not_beside_it():
    page = column(50, 100, ["Exhibit C", "Form of notice"]) + column(300, 140, ["Port Amsel", "Norrvale"])
    assert len(layout.regions(page)) == 1


def test_places_to_sign_are_read_one_after_the_other():
    one = ["For the Harbour Council", "By: /s/ Alex Marsh", "Name: Alex Marsh", "Title: Chair"]
    other = ["For Grey Heron Shipping", "By: /s/ Kim Heron", "Name: Kim Heron", "Title: Clerk"]
    assert parts(column(50, 100, one) + column(300, 100, other)) == [one, other]


def test_a_text_and_its_translation_are_read_one_after_the_other():
    one = ["1. Berths", "2. Fees and when", "3. Repairs"]
    other = ["1. Liegeplätze", "2. Gebühren, wann", "3. Arbeiten"]
    assert parts(column(50, 100, one) + column(300, 100, other)) == [one, other]


@pytest.mark.parametrize(
    "left, right",
    [
        (["1 Bow line", "2 Stern line", "3 Fender"], ["4 Anchor", "5 Chain", "6 Bell"]),  # by number
        (  # by the alphabet
            ["anchor, 4", "bell, 12", "berth, 3", "bow line, 8", "chain, 9"],
            ["fees, 14", "fender, 2", "mast, 7", "quay, 1", "stern, 5"],
        ),
        (["• long nights", "• strong tea", "• wet ropes"], ["• cold hands", "• good friends", "• clean air"]),
    ],
)
def test_a_list_in_two_columns_is_read_down(left, right):
    assert parts(column(50, 100, left) + column(300, 100, right)) == [left, right]


def test_rows_that_are_sorted_on_one_side_only_are_read_across():
    vessels = ["Avocet", "Bittern", "Curlew", "Dunlin", "Egret"]
    assert across(vessels, ["Norrvale", "Port Amsel", "Elmsworth", "Wexbridge", "Harrow"]) == 1


def test_two_tables_with_the_same_columns_are_read_one_after_the_other():
    ropes = ["R 10", "short", "8.90"], ["R 12", "long", "11.40"], ["R 15", "thick", "14.20"]
    bells = ["B 10", "brass", "18.90"], ["B 12", "steel", "21.40"], ["B 15", "tin", "4.20"]
    page = table(ropes, x=50, places=(0, 40, 150)) + table(bells, x=300, places=(0, 40, 150))
    first, second = parts(page)
    assert (first[0], second[0]) == ("R 10short8.90", "B 10brass18.90")
    # Columns that all stand equally far apart are those of one table.
    rows = [[f"{n}{letter}" for letter in "abcdef"] for n in range(1, 5)]
    assert len(layout.regions(table(rows, places=[70 * n for n in range(6)]))) == 1


def test_a_heading_at_the_foot_of_the_left_column_goes_with_what_stands_below():
    page = column(50, 100, SOLD) + column(300, 100, SHIP[:3]) + put(50, 165, "Conditions", 14)
    below = "All prices are in pounds, and the fee for a berth is due on the first day."
    assert parts(page + put(50, 185, below)) == [SOLD, SHIP[:3], ["Conditions", below]]


def test_a_greeting_under_two_addresses_is_read_after_both():
    text = "We thank you for your order, which we will send on the first day of May."
    page = (
        column(50, 100, SOLD) + column(300, 100, SHIP) + put(50, 200, "Dear Ms Marsh,") + put(50, 220, text)
    )
    assert parts(page) == [SOLD, SHIP, ["Dear Ms Marsh,", text]]


def test_a_number_in_the_corner_above_two_blocks_is_read_first():
    page = put(400, 60, "Exhibit 7") + column(50, 100, SOLD) + column(300, 100, SHIP)
    assert parts(page) == [["Exhibit 7"], SOLD, SHIP]
    page = put(300, 60, "The harbour") + column(50, 100, LEFT) + column(230, 100, RIGHT)
    assert parts(page) == [["The harbour"], LEFT, RIGHT]


def test_the_line_at_the_foot_of_a_page_is_read_after_both_columns():
    page = column(50, 100, LEFT) + column(230, 100, RIGHT)
    assert parts(page + put(50, 200, "Rules") + put(370, 200, "31")) == [LEFT, RIGHT, ["Rules31"]]
    assert parts(page + put(50, 200, "Rules")) == [LEFT, RIGHT, ["Rules"]]
    # The notes at the foot of each column stay in it.
    notes = put(50, 200, "* Paid in May.") + put(230, 200, "* Paid in June.")
    assert parts(page + notes) == [[*LEFT, "* Paid in May."], [*RIGHT, "* Paid in June."]]


def test_what_stands_beside_the_middle_of_a_text_is_no_part_of_it():
    """Its lines stand level with those of the text by accident, for both are set alike."""
    text = [*LEFT[:3], "the berth it was given each time", "that it enters one of the basins", "of the port."]
    who = ["Kim Heron", "Port Amsel", "Alex Marsh"]
    assert parts(column(50, 100, text) + column(300, 112, who)) == [text, who]
    # Who has to do what a paragraph says stands beside its last line.
    page = []
    for n, name in enumerate(who):
        page += column(50, 100 + 50 * n, LEFT[:3]) + put(300, 124 + 50 * n, f"Action: {name}")
    assert len(layout.regions(page)) == 1


def test_the_name_at_the_head_of_a_letter_stands_beside_its_address():
    name = put(50, 105, "Kim Heron", 24) + put(50, 124, "Harbour master")
    address = ["14 Quay Street", "01632 960 418", "kim@harbour.example"]
    assert parts(name + column(300, 100, address)) == [["Kim Heron", "Harbour master"], address]


def test_the_numbers_of_the_items_on_the_right_stay_with_them():
    """The white on the right of the numbers is no gutter, though it is wider than that on their left."""
    questions = ["What is a berth?", "Who lowers a fee?", "When is it due?", "Who keeps the list?"]
    page = column(50, 100, LEFT[:4]) + column(230, 104, [f"{n}." for n in range(5, 9)])
    page += column(262, 104, questions)
    right = [f"{n}.{question}" for n, question in enumerate(questions, start=5)]
    assert parts(page) == [LEFT[:4], right]


HEADED = [
    ("PROFILE", ["Harbour master with nine years at sea", "and four on the quay of Port Amsel."]),
    (
        "WORK",
        ["Harbour of Port Amsel, since 2019", "Runs the berths and the list of fees", "for ninety vessels."],
    ),
    (
        "SCHOOLS",
        ["Nautical College, Norrvale", "Certificate of a coastal master", "First aid at sea", "Radio"],
    ),
]


def headed(rows, step: float = 12) -> list[dict]:
    page, y = [], 100.0
    for name, lines in rows:
        page += put(50, y, name) + column(150, y, lines, step)
        y += step * len(lines) + 8
    return page


def test_headings_in_the_margin_are_read_before_the_text_beside_them():
    assert parts(headed(HEADED)) == [part for name, lines in HEADED for part in ([name], lines)]


def test_a_heading_of_two_lines_in_the_margin():
    page = headed(HEADED) + put(50, 100 + 12 * 5 + 16 + 12, "AND COURSES")
    assert parts(page)[-2:] == [["SCHOOLS", "AND COURSES"], HEADED[-1][1]]


@pytest.mark.parametrize(
    "names",
    [
        ("Profile", "Work", "Schools"),  # set like the text beside them
        ("PROFILE:", "WORK:", "SCHOOLS:"),  # labels
        ("III.", "XIII.", "VIII."),  # the numbers of items
    ],
)
def test_what_is_no_heading_in_the_margin(names):
    page = headed([(name, lines) for name, (_, lines) in zip(names, HEADED, strict=True)])
    assert len(layout.regions(page)) == 1


def test_labels_in_capitals_stay_with_their_values():
    values = ["Grey Heron", "A. Marsh", "Eleven metres"]
    assert (
        len(
            layout.regions(
                headed([(n, [v]) for n, v in zip(("VESSEL", "OWNER", "LENGTH"), values, strict=True)])
            )
        )
        == 1
    )


def test_the_words_of_a_justified_line_are_one_piece():
    """In a narrow column the white between them can be as wide as a gutter."""
    whole = column(50, 100, ["we buy old rope and nets"] * 2)  # each 120 points wide

    def words(*places) -> list[int]:
        third = [char for x, word in places for char in put(x, 124, word)]
        return [piece.words for piece in layout.pieces(whole + third)][2:]

    assert words((50, "ring"), (90, "us"), (120, "after"), (165, "x")) == [4]
    assert words((50, "ring"), (90, "us"), (120, "at"), (150, "six")) == [1, 1, 1, 1]  # it ends too early
    assert words((50, "ring"), (80, "us"), (120, "after"), (165, "x")) == [1, 1, 1, 1]  # its white is uneven
    assert words((50, "11"), (80, "22"), (110, "333"), (145, "44444")) == [1, 1, 1, 1]  # numbers in columns


# ---- rows beside blocks, in one band


LABELS, VALUES = ["Vessel", "Berth", "Term", "Fee"], ["Grey Heron", "North quay", "One year", "Ninety pounds"]


@pytest.mark.parametrize("gap", [25, 60])
def test_a_large_title_above_rows_takes_no_value_from_its_label(gap):
    invoice = column(50, 100 + gap, ["Invoice number", "Invoice date", "Payment due"])
    invoice += column(170, 100 + gap, ["GH 118", "4 May 2026", "18 May 2026"])
    found = parts(put(50, 100, "INVOICE", 22) + invoice)
    assert "Invoice numberGH 118" in found[-1] and sum(map(len, found)) == 4
    prices = column(50, 100 + gap, ["Rope, ten mm", "Bow line", "Thin cord"])
    prices += column(300, 100 + gap, ["8.90 EUR", "11.40 EUR", "2.10 EUR"])
    assert "Bow line11.40 EUR" in parts(put(50, 100, "Ropes", 18) + prices)[-1]


def test_rows_above_two_places_to_sign_stay_rows():
    rows = column(50, 100, LABELS) + column(300, 100, VALUES)
    signed = [["Name: Kim Heron", "Date: 4 May"], ["Name: Alex Marsh", "Date: 5 May"]]
    page = rows + column(50, 180, signed[0]) + column(300, 180, signed[1])
    across = [a + b for a, b in zip(LABELS, VALUES, strict=True)]
    assert parts(page) == [across, *signed]
    # The names of the parties stand above the places and belong to them.
    named = [["HARBOUR BOARD", *signed[0]], ["GREY HERON LTD", *signed[1]]]
    page = rows + put(50, 180, named[0][0]) + put(300, 180, named[1][0])
    page += column(50, 220, signed[0]) + column(300, 220, signed[1])
    assert parts(page) == [across, *named]


def test_rows_below_two_addresses_stay_rows():
    sold = ["Sold to:", "Grey Heron Shipping Ltd", "14 Quay Street", "Port Amsel"]
    ship = ["Ship to:", "Marsh and Daughters", "Unit 3, Long Yard", "Norrvale"]
    page = column(50, 100, sold) + column(300, 100, ship)
    page += column(50, 170, LABELS) + column(300, 170, VALUES)
    assert parts(page) == [sold, ship, [a + b for a, b in zip(LABELS, VALUES, strict=True)]]


def test_rows_are_cut_off_blocks_only_where_blocks_are_left():
    """Rows with a bullet each make the band one of two lists, and below them only the right side goes on."""
    one, other = ["• Ropes", "Paint", "Fenders"], ["• Anchors", "Lamps", "Buoys"]
    page = [c for y in (100, 160) for x, some in ((50, one), (300, other)) for c in column(x, y, some)]
    note = ["Nothing here is for hire", "on a Sunday"]
    assert parts(page + column(300, 220, note)) == [one * 2, other * 2 + note]


def test_a_list_in_groups_that_goes_on_beside_stays_whole():
    left = ["Anchor", "Berth", "Boat", "Cable 4", "Crane", "Dock"]
    right = ["Harbour", "Island", "Jetty", "Keel", "Lamp", "Mast"]
    page = []
    for x, some in ((50, left), (300, right)):
        page += column(x, 100, some[:3]) + column(x, 160, some[3:])
    assert parts(page) == [left, right]


@pytest.mark.parametrize("last", [("Date:", "Date: 5 May"), ("Date: 4 May", "Date:"), ("Date:", "Date:")])
def test_a_place_to_sign_that_is_not_filled_in_is_no_label_of_the_other(last):
    left = ["HARBOUR BOARD", "Name: Kim Heron", "Title: Clerk"]
    right = ["GREY HERON LTD", "Name: Alex Marsh", "Title: Owner"]
    page = column(50, 100, left) + column(300, 100, right) + put(50, 160, last[0]) + put(300, 160, last[1])
    assert parts(page) == [[*left, last[0]], [*right, last[1]]]


def test_the_same_day_on_both_sides_of_a_statement_is_no_label():
    page = []
    for n, (day, what, sum_) in enumerate(
        [("04 May", "Harbour fee", "62.10"), ("05 May", "Ropes", "18.40"), ("07 May", "Paint", "9.95")]
    ):
        y = 100 + 44 * n
        page += put(50, y, day) + column(110, y, [what, "card ending 118", "Port Amsel"])
        page += put(300, y, day) + put(400, y, sum_)
    (rows,) = parts(page)
    assert rows[0] == "04 MayHarbour fee04 May62.10"


def test_justified_columns_under_a_justified_paragraph_stay_columns():
    """Side by side, their lines fill the width of the paragraph with even white."""
    wide = ("the harbour master keeps a list " * 4)[:99]
    columns = [line for x in (50, 220, 390) for line in column(x, 150, [LEFT[0]] * 4)]
    assert parts(column(50, 100, [wide] * 2) + columns) == [[wide] * 2, *[[LEFT[0]] * 4] * 3]


def test_a_heading_of_two_lines_that_start_a_hair_apart_is_one_heading():
    """Fault E15: the page has two margins a hair apart. By one of them the second line goes on the heading, by
    the other it begins one, so the line was in two regions, and the page failed with a `KeyError`."""
    lines = ["Nine years at sea, four on the quay"] * 3

    def headed(y, x, *names):
        return [
            c
            for n, name in enumerate(names)
            for c in put(x, y + 44 * n, name) + column(150, y + 44 * n, lines)
        ]

    kim = ["Referee:", "Captain Kim Heron, Norrvale", "01632 960 418"]
    alex = ["Referee:", "Captain Alex Marsh", "01632 960 419"]
    page = put(49.4, 100, "SCHOOLS") + put(50.6, 112, "AND COURSES") + column(150, 100, lines)
    page += headed(144, 50.4, "PROFILE", "WORK") + column(50, 244, kim) + column(300, 244, alex)
    page += headed(304, 50.6, "SKILLS", "TONGUES")
    assert parts(page) == [
        *[["SCHOOLS", "AND COURSES"], lines, ["PROFILE"], lines, ["WORK"], lines, kim, alex],
        *[["SKILLS"], lines, ["TONGUES"], lines],
    ]


def test_a_side_that_holds_only_a_drawn_line_has_no_lines_to_stand_above_the_other():
    """Fault E15: where the rows of labels and values are taken out of two blocks, one of them can be left with
    a drawn line alone. It has no group of lines then, not an empty one, and the page failed with a `ValueError`."""
    text = layout.pieces(put(50, 100, "Name of the owner", 12))
    drawn = [layout.Piece(300, 110, 400, 111)]
    assert layout._Side(drawn).groups() == []
    for is_text in (False, True):
        assert layout._higher([], text, drawn, is_text) == ([], drawn)


def test_headings_in_two_margins_a_hair_apart():
    """The two parts of the page start a fraction of a point apart, on both sides of a half."""
    lines = ["Nine years at sea, four on the quay"] * 3

    def headed(y, x, *names):
        return [
            c
            for n, name in enumerate(names)
            for c in put(50, y + 44 * n, name) + column(x, y + 44 * n, lines)
        ]

    kim = ["Referee:", "Captain Kim Heron, Norrvale", "01632 960 418"]
    alex = ["Referee:", "Captain Alex Marsh", "01632 960 419"]
    page = headed(100, 150, "PROFILE", "WORK") + column(50, 200, kim) + column(300, 200, alex)
    found = parts(page + headed(260, 150.6, "SCHOOLS", "SKILLS"))
    assert found == [
        *[["PROFILE"], lines, ["WORK"], lines, kim, alex],
        *[["SCHOOLS"], lines, ["SKILLS"], lines],
    ]


STOCK = [
    ("Rope, ten mm", "120", "North store", "8.90"),
    ("Bow line", "45", "South store", "11.40"),
    ("Fender", "8", "West quay", "14.20"),
    ("Anchor chain", "60", "West quay", "31.00"),
]


@pytest.mark.parametrize("head", [[], [("Article", "Pieces", "Store", "Price")]])
def test_a_table_of_two_kinds_of_things_and_numbers_is_one_table(head):
    """Its two halves are set alike, but what stands in their columns is not."""
    page = []
    for n, (what, count, store, price) in enumerate([*head, *STOCK]):
        y = 100 + 14 * n
        page += put(50, y, what) + put(168 - 5 * len(count), y, count)
        page += put(180, y, store) + put(298 - 5 * len(price), y, price)
    assert parts(page) == [["".join(row) for row in [*head, *STOCK]]]
    assert sum(len(layout.grids(region)) for region in layout.regions(page)) == 1


def test_a_column_that_goes_on_beside_loses_no_lines_at_its_foot():
    """Its last two lines, under a heading, are read before the right side that goes on from them, though a page
    number stands close below. The heading alone would go with what stands below."""
    text = [
        "the harbour master keeps a list",
        "of every vessel that enters it,",
        "with the name of its owner and",
        "the berth it was given. Fees are",
        "due on the last day of a month",
    ]
    foot = ["A vessel that is under repair", "pays a lower fee when its owner"]
    right = [
        "asks for it before it is due.",
        "The council decides within ten",
        "days, and writes to the owner.",
        "It may ask what the repair will",
        "cost, and who does the work.",
    ]
    page = column(50, 100, text * 2) + [
        dict(char, fontname="Arial-Bold") for char in put(50, 232, "Repairs of boats")
    ]
    page += column(50, 244, foot) + column(230, 100, right) + put(200, 280, "Page 4")
    assert [line for part in parts(page) for line in part] == [
        *[*text * 2, "Repairs of boats"],
        *[*foot, *right, "Page 4"],
    ]


def test_names_in_the_middle_of_their_cells_stay_with_them():
    cells = [["The quay is open to all boats", "from the first of May on, and", "every boat pays a fee."]] * 3
    page = []
    for n, name in enumerate(["North quay", "South quay", "West quay"]):
        page += put(50, 112 + 60 * n, name) + column(200, 100 + 60 * n, cells[n])
    assert len(parts(page)) == 1


def test_small_labels_level_with_the_top_of_larger_values():
    page = []
    for n, (label, value) in enumerate(zip(LABELS, VALUES, strict=True)):
        page += put(50, 108.8 + 20 * n, label, 8) + put(200, 113.2 + 20 * n, value, 12)
    assert len(parts(page)) == 1


@pytest.mark.timing
def test_large_pages_of_headings_take_no_square_of_their_size():
    n = 1400
    bold = [
        dict(char, fontname="Arial-Bold")
        for k in range(n - 10)
        for char in put(50, 118 + 12 * n + 18 * k, "Boats and ropes")
    ]
    page = column(50, 100, ["a list of boats"] * n) + column(300, 100, ["a list of boats"] * n) + bold
    page += put(50, 118 + 12 * n + 18 * (n - 10), "all of it " * 12)
    begun = time.perf_counter()
    layout.regions(page)
    assert time.perf_counter() - begun < 5


@pytest.mark.parametrize("seed", range(1, 4))
def test_no_page_loses_or_doubles_a_character(seed):
    """Whatever stands side by side: each character is in one region, and no arrangement stops the reading."""
    pick = random.Random(seed)
    starts = [
        "Name:",
        "Date: 4 May",
        "By:",
        "Vessel",
        "Fee",
        "Ship to:",
        "• Ropes",
        "1. Fees",
        "8.90",
        "04 May",
        "WORK",
    ]

    def text() -> str:
        words = " ".join(pick.choices(LEFT[0].split(), k=pick.randint(1, 8)))
        return pick.choice([*starts, words, words, words + "."])

    for _ in range(500):
        page, y = [], 80.0
        across = pick.sample([50, 110, 170, 200, 300, 390], pick.randint(1, 4))
        for _ in range(pick.randint(1, 5)):
            for x in across:
                lines = [text() for _ in range(pick.randint(0, 5))]
                size, step = pick.choice([8, 10, 10, 22]), pick.choice([12, 12, 14, 18])
                page += column(x, y + pick.choice([0, 0, 0, 0.4, 0.6, 3]), lines, step, size)
            y += pick.choice([60, 72, 90])
        found = [id(char) for region in layout.regions(page) for char in region.chars]
        assert sorted(found) == sorted(map(id, page))
