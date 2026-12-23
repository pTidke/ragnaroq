"""Draw pages of text that write down their own truth.

`Sheet.put` draws one printed line and records its label, so the labels of a generated page come from the
drawing and never from a reader of this project. `Flow` lets text run down a column and on into the next one,
and the order in which it draws is the order in which a person reads. Nothing here depends on the clock or on
chance: the same reportlab gives the same bytes every time.

A text may be marked: *bold*, _italic_, ^1^ for a raised footnote mark, and a soft hyphen where a word may be
divided at the end of a line.
"""

import re
from collections.abc import Callable, Mapping
from io import BytesIO
from typing import NamedTuple

import labels
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

FONTS = {
    "Helvetica": {"": "Helvetica", "*": "Helvetica-Bold", "_": "Helvetica-Oblique", "^": "Helvetica"},
    "Times": {"": "Times-Roman", "*": "Times-Bold", "_": "Times-Italic", "^": "Times-Roman"},
}
RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
SOFT_HYPHEN = "\u00ad"

Word = list[tuple[str, str]]  # its runs: the text of each, and its mark


class Face(NamedTuple):
    """A typeface at a size, and the distance from one line to the next, in points."""

    family: str
    size: float
    leading: float


class Column(NamedTuple):
    x0: float
    x1: float
    top: float
    bottom: float


def words_of(text: str) -> list[Word]:
    """The words of a marked text."""
    words, mark = [], ""
    for word in filter(None, text.split(" ")):
        runs = []
        for piece in re.split(r"([*_^])", word):
            if piece in ("*", "_", "^"):
                mark = "" if mark == piece else piece
            elif piece:
                runs.append((piece, mark))
        words.append(runs)
    if mark:
        raise ValueError(f"a {mark} is not closed: {text}")
    return words


def plain(words: list[Word]) -> str:
    """What a person reads: a raised mark is written with raised digits."""
    text = " ".join("".join(t.translate(RAISED) if m == "^" else t for t, m in word) for word in words)
    return text.replace(SOFT_HYPHEN, "")


def _runs(words: list[Word]) -> list[tuple[str, str]]:
    """The words joined, in as few pieces as their marks allow."""
    runs: list[tuple[str, str]] = []
    for n, word in enumerate(words):
        for text, mark in ([(" ", word[0][1])] if n else []) + word:
            if runs and runs[-1][1] == mark:
                runs[-1] = (runs[-1][0] + text, mark)
            else:
                runs.append((text, mark))
    return [(text.replace(SOFT_HYPHEN, ""), mark) for text, mark in runs]


def _font(mark: str, face: Face) -> tuple[str, float]:
    return FONTS[face.family][mark], face.size * (0.65 if mark == "^" else 1)


def width_of(words: list[Word], face: Face) -> float:
    return sum(pdfmetrics.stringWidth(text, *_font(mark, face)) for text, mark in _runs(words))


def _divided(line: list[Word], word: Word, face: Face, width: float) -> tuple[Word, Word] | None:
    """The word divided at the last soft hyphen that still fits the line, when there is one."""
    if len(word) != 1:
        return None
    text, mark = word[0]
    for at in reversed([place for place, char in enumerate(text) if char == SOFT_HYPHEN]):
        head = [(text[:at] + "-", mark)]
        if width_of([*line, head], face) <= width:
            return head, [(text[at + 1 :], mark)]
    return None


def wrap(words: list[Word], face: Face, first: float, others: float) -> list[list[Word]]:
    """The lines of a paragraph: the first is `first` points wide, the others `others`."""
    waiting, lines, line = list(words), [], []
    while waiting:
        word, width = waiting.pop(0), others if lines else first
        if width_of([*line, word], face) <= width:
            line.append(word)
            continue
        if parts := _divided(line, word, face, width):
            line.append(parts[0])
            waiting.insert(0, parts[1])
        elif line:
            waiting.insert(0, word)
        else:
            raise ValueError(f"wider than its column: {plain([word])}")
        lines.append(line)
        line = []
    return [*lines, line] if line else lines


class Sheet:
    """One page: `canvas` to draw on, and `lines`, the labels of what was drawn, in the order of drawing."""

    def __init__(self, canvas: Canvas, size: tuple[float, float]):
        self.canvas = canvas
        self.width, self.height = size
        self.lines: list[dict] = []

    def _draw(self, x: float, y: float, words: list[Word], face: Face, to: float | None) -> float:
        """Draw words from x with their foot y points below the top of the page, spread to end at `to` when
        it is given. Returns where they end."""
        spread = 0 if to is None or len(words) < 2 else (to - x - width_of(words, face)) / (len(words) - 1)
        for text, mark in _runs(words):
            font, size = _font(mark, face)
            rise = 0.33 * face.size if mark == "^" else 0
            self.canvas.setFont(font, size)
            self.canvas.drawString(x, self.height - y + rise, text, wordSpace=spread)
            x += pdfmetrics.stringWidth(text, font, size) + spread * text.count(" ")
        return x

    def put(self, y: float, face: Face, *pieces, **label) -> None:
        """Draw one printed line and record it. Each piece is (x, text) or (x, text, end): a line may have
        several, as a row of a table has."""
        ends, texts = [], []
        for x, text, *to in pieces:
            words = words_of(text) if isinstance(text, str) else text
            ends.append(self._draw(x, y, words, face, to[0] if to else None))
            texts.append(plain(words))
        ascent, descent = pdfmetrics.getAscentDescent(FONTS[face.family][""], face.size)
        box = (pieces[0][0], y - ascent, max(ends), y - descent)
        self.lines.append(labels.line(" ".join(texts), box, **label))

    def right(self, y: float, face: Face, x1: float, text: str, **label) -> None:
        self.put(y, face, (x1 - width_of(words_of(text), face), text), **label)

    def centre(self, y: float, face: Face, x: float, text: str, **label) -> None:
        self.put(y, face, (x - width_of(words_of(text), face) / 2, text), **label)

    def row(self, y: float, face: Face, cells: list[tuple[float, str]], ends=(), **label) -> None:
        """A row of a table: each cell with the x it starts at, or ends at when its number is in `ends`."""
        at = [
            (x - width_of(words_of(text), face) if n in ends else x, text)
            for n, (x, text) in enumerate(cells)
        ]
        self.put(y, face, *at, **({"role": "table"} | label))

    def rule(self, x0: float, x1: float, y: float, thick: float = 0.5) -> None:
        self.canvas.setLineWidth(thick)
        self.canvas.line(x0, self.height - y, x1, self.height - y)

    def frame(self, x0: float, top: float, x1: float, bottom: float, grey: float | None = None) -> None:
        """A box, filled when `grey` says how light."""
        self.canvas.setLineWidth(0.5)
        self.canvas.setFillGray(0 if grey is None else grey)
        self.canvas.rect(x0, self.height - bottom, x1 - x0, bottom - top, fill=int(grey is not None))
        self.canvas.setFillGray(0)


class Flow:
    """Text that runs down a column and on into the next."""

    def __init__(self, sheet: Sheet, face: Face, *columns: Column, justify: bool = False):
        self.sheet, self.face, self.columns, self.justify = sheet, face, columns, justify
        self.at, self.y = 0, columns[0].top  # the column, and where in it the next line begins

    def skip(self, height: float) -> None:
        """Leave a space, except at the top of a column."""
        if self.y > self.columns[self.at].top:
            self.y += height

    def place(self, height: float) -> tuple[float, float, float]:
        """Take a space `height` points high, here or at the top of the next column: its x0, x1 and top."""
        if self.y + height > self.columns[self.at].bottom + 0.01:
            self.at += 1
            self.y = self.columns[self.at].top
        column, top = self.columns[self.at], self.y
        self.y += height
        return column.x0, column.x1, top

    def text(
        self,
        text: str,
        *,
        face: Face | None = None,
        above: float = 0,
        margin: float = 0,
        indent: float = 0,
        hang: float = 0,
        number: str = "",
        centre: bool = False,
        **label,
    ) -> None:
        """A paragraph, `margin` points from the edge of the column. Its first line is moved in by `indent`
        and the others by `hang`; a `number` stands before the first, at the margin, and belongs to it."""
        face = face or self.face
        self.skip(above)
        wide = self.columns[self.at].x1 - self.columns[self.at].x0 - margin
        lines = wrap(words_of(text), face, wide - indent, wide - hang)
        for n, words in enumerate(lines):
            x0, x1, top = self.place(face.leading)
            x0 += margin
            y = top + face.leading - 0.25 * face.size
            x = (x0 + x1 - width_of(words, face)) / 2 if centre else x0 + (hang if n else indent)
            to = x1 if self.justify and not centre and n < len(lines) - 1 else None
            pieces = [(x0, number)] if number and not n else []
            self.sheet.put(y, face, *pieces, (x, words, to), **label)

    def heading(self, text: str, level: int = 1, **options) -> None:
        """A heading. When two lines of text do not fit below it, it begins the next column."""
        options = {"face": self.face, "above": self.face.leading, "heading": True, "level": level} | options
        need = options["above"] + options["face"].leading + 2 * self.face.leading
        if self.y + need > self.columns[self.at].bottom and self.at + 1 < len(self.columns):
            self.at += 1
            self.y = self.columns[self.at].top
        self.text(text, **options)


def _at_the_foot(line: dict, height: float) -> bool:
    return line["role"] == "furniture" and line["box"][1] > height / 2


def drawn(
    name: str, size: tuple[float, float], pages: Mapping[str, Callable[[Sheet], None]]
) -> tuple[bytes, list[dict]]:
    """A PDF and the labels of its pages. `pages` gives, for the layout of each page, what draws it."""
    buffer = BytesIO()
    # not compressed: another zlib would give other bytes
    canvas = Canvas(buffer, pagesize=size, invariant=1, pageCompression=0)
    truth = []
    for draw in pages.values():
        sheet = Sheet(canvas, size)
        draw(sheet)
        canvas.showPage()
        # a page number at the foot is read last, whenever it was drawn
        truth.append(sorted(sheet.lines, key=lambda line: _at_the_foot(line, sheet.height)))
    canvas.save()
    data = buffer.getvalue()
    return data, [
        labels.page(name, data, number, "generated", layout, "", lines)
        for number, (layout, lines) in enumerate(zip(pages, truth, strict=True), start=1)
    ]
