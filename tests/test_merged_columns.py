"""A line of the text layer that an OCR engine sees as two columns: both readings have the same words, so without
a rule of its own the line would be accepted, although it runs from one column into the other."""

import pdf_cases as cases
import pytest

from ragnaroq import Config, convert
from ragnaroq.crosscheck import columns_inside
from ragnaroq.model import Box, Document
from ragnaroq.ocr import OcrLine
from ragnaroq.policy import decide

LEFT = ("The harbour master shall", "keep a register of all the", "vessels that lie there.")
RIGHT = ("Each owner pays the fee", "for the berth before the", "end of the month.")


def strip(x: float = 310) -> bytes:
    """Two columns of three lines: too few to tell them from labels and their values by the layout alone."""

    def draw(page):
        cases._lines(page, LEFT, 56, 760)
        cases._lines(page, RIGHT, x, 760)

    return cases._made(draw)


class Reader:
    """An OCR engine that finds the words of the page as they stand, in the blocks it is told."""

    name, parallel = "fake", True

    def __init__(self, blocks: tuple = (1, 2), x: float = 310):
        self.blocks, self.x = blocks, x

    def version(self) -> str:
        return "1"

    def read(self, image, languages):
        scale = image.info["dpi"][0] / 72 if "dpi" in image.info else image.width / 595.28
        found = []
        for x, texts, block in ((56, LEFT, self.blocks[0]), (self.x, RIGHT, self.blocks[1])):
            for n, text in enumerate(texts):
                top = 841.89 - 760 + 14 * n - 9
                box = tuple(scale * v for v in (x, top, x + 5 * len(text), top + 11))
                found.append(OcrLine(text, box, 90.0, block=block))
        return found


def lines(engine, pdf: bytes | None = None):
    return convert(pdf or strip(), config=Config(), engines=[engine]).pages[0].lines


def test_a_line_over_two_columns_is_flagged():
    found = lines(Reader())
    assert [line.text for line in found] == [f"{a} {b}" for a, b in zip(LEFT, RIGHT, strict=True)]
    assert [line.readings[0].text for line in found] == [line.text for line in found]
    assert [line.readings[0].columns for line in found] == [2, 2, 2]
    assert [[flag.rule for flag in line.flags] for line in found] == [["layout.merged-columns"]] * 3
    assert {line.status for line in found} == {"flagged"}


@pytest.mark.parametrize("blocks", [(1, 1), (None, None), (None, 2)])
def test_one_block_or_an_engine_that_names_none_says_nothing(blocks):
    found = lines(Reader(blocks))
    assert {line.readings[0].columns for line in found} == {1} and {line.status for line in found} == {
        "accepted"
    }


def test_the_flag_comes_from_the_stored_document():
    """The policy can judge a document again, long after the engine ran."""
    document = convert(strip(), config=Config(), engines=[Reader()])
    again = Document.model_validate_json(document.model_dump_json())
    decide(again, Config().policy)
    assert [flag.rule for line in again.pages[0].lines for flag in line.flags] == [
        "layout.merged-columns"
    ] * 3


def test_a_line_of_a_table_is_not_flagged_for_its_columns():
    class Table(Reader):
        def read(self, image, languages):
            scale = image.width / 595.28
            row = [("Grey Heron", 56, 1), ("11.4 m", 210, 2), ("1,250", 330, 3)]
            return [
                OcrLine(text, tuple(scale * v for v in (x, 0, x + 50, 200)), 90.0, block=block)
                for text, x, block in row
            ]

    found = lines(Table(), cases.borderless_table())
    assert {line.role for line in found} == {"table"}
    assert not any(flag.rule == "layout.merged-columns" for line in found for flag in line.flags)


def boxes(*lines) -> list[tuple[Box, OcrLine]]:
    return [
        (Box(x0=x0, top=100, x1=x1, bottom=110), OcrLine(*text or ["two words"], (0, 0, 0, 0), block=block))
        for x0, x1, block, *text in lines
    ]


LINE = Box(x0=50, top=100, x1=500, bottom=110)


@pytest.mark.parametrize(
    "found, columns",
    [
        ([], 1),
        ([(50, 500, 1)], 1),
        ([(50, 200, 1), (220, 500, 2)], 2),
        ([(50, 200, 1), (219, 500, 2)], 1),  # less than twice the line's height apart
        ([(220, 500, 2), (50, 200, 1)], 2),  # in whatever order the engine gives them
        ([(50, 150, 1), (180, 300, 2), (330, 500, 3)], 3),
        ([(50, 150, 1), (180, 300, 2), (330, 500, 2)], 2),
        ([(50, 150, 1), (60, 300, 2), (330, 500, 3)], 2),  # one over the other is no column
        # A number, a bullet or a label in front of its text, or a page number after it.
        ([(50, 80, 1, "3.2.6."), (110, 500, 2)], 1),
        ([(50, 80, 1, "• Fees:"), (110, 500, 2)], 1),
        ([(50, 300, 1), (480, 500, 2, "25")], 1),
        ([(50, 80, 1, "3.2.6."), (110, 250, 2), (300, 500, 3)], 2),
    ],
)
def test_blocks_side_by_side_are_counted(found, columns):
    assert columns_inside(LINE, boxes(*found)) == columns
