"""The values typed into the fields of a PDF form.

They are not in the page's text: each belongs to an annotation, which a viewer draws over the page. `placed` makes
each a line at the rectangle of its field and puts it where a person reads it. For OCR the page is drawn without
those fields (`drawing`), so that no engine reads them a second time.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import accumulate, pairwise
from math import inf

from .anchors import pdf_anchor
from .crosscheck import text_inside
from .model import Box, Cell, Flag, Line, Table
from .ocr import OcrLine

SOURCE = "pdf-form"
TICKED, EMPTY = "☑", "☐"
MOST_CHARACTERS = 200_000  # of the values of one page; a value that would go over it is not read

# Flags of an annotation, and of a field (PDF 32000-1:2008, tables 165, 226 and 228).
_HIDDEN, _NO_VIEW = 1 << 1, 1 << 5
_PASSWORD, _RADIO, _PUSH_BUTTON = 1 << 13, 1 << 15, 1 << 16
# How far a reference and the parents of a field are followed: in a damaged file both can form a ring.
_HOPS = 50


# ---- what a field says


@dataclass(frozen=True)
class _Field:
    """A form field that has a value, as it stands on its page."""

    texts: tuple[str, ...] = ()  # the value, line by line
    unread: str = ""  # why the value is not read, where it is not
    box: Box | None = None
    place: int = 0  # among the annotations of the page


def _resolved(value):
    """What a reference of the file leads to."""
    from pdfminer.pdftypes import PDFObjRef

    for _ in range(_HOPS):
        if not isinstance(value, PDFObjRef):
            return value
        value = value.resolve()
    return None


def _name(value) -> str | None:
    from pdfminer.psparser import PSLiteral

    value = _resolved(value)
    return value.name if isinstance(value, PSLiteral) and isinstance(value.name, str) else None


def _marks(value) -> int:
    value = _resolved(value)
    return value if isinstance(value, int) else 0


_ENCODINGS = ((b"\xfe\xff", "utf-16-be"), (b"\xff\xfe", "utf-16-le"), (b"\xef\xbb\xbf", "utf-8"))
_LANGUAGE = re.compile(r"\x1b[^\x1b]{1,8}\x1b")  # names the language of what follows it, and is not shown
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f-\x9f]")


def _text(value) -> str:
    """A text string of the file, decoded (PDF 32000-1:2008, 7.9.2.2)."""
    from pdfminer.pdftypes import PDFStream
    from pdfminer.psparser import PSLiteral
    from pdfminer.utils import PDFDocEncoding

    value = _resolved(value)
    if isinstance(value, PDFStream):
        value = value.get_data()
    elif isinstance(value, PSLiteral):
        value = value.name
    elif isinstance(value, int | float):
        value = str(value)
    if isinstance(value, bytes):
        value = value[: 4 * MOST_CHARACTERS + 4]  # enough to see that a longer one is too long
        for mark, encoding in _ENCODINGS:
            if value.startswith(mark):
                value = value[len(mark) :].decode(encoding, "replace")
                break
        else:
            value = "".join(PDFDocEncoding[byte] for byte in value)
    if not isinstance(value, str):
        raise ValueError("The value of a field is not a text.")
    return _LANGUAGE.sub("", value)


def _lines(text: str) -> list[str]:
    """The lines of a value that show something. A control character in one says that it was not decoded as it
    was written: it becomes U+FFFD, which the policy flags (`encoding.unmapped`)."""
    return [_CONTROL.sub("\ufffd", line) for line in text.splitlines() if line.strip()]


def _entries(widget: dict) -> dict:
    """What a widget says of its field, and what it takes from the fields above it, the nearest first."""
    found: dict = {}
    node = widget
    for _ in range(_HOPS):
        for key in ("FT", "Ff", "V", "Opt", "I"):
            if key not in found and (value := _resolved(node.get(key))) is not None:
                found[key] = value
        node = _resolved(node.get("Parent"))
        if not isinstance(node, dict):
            break
    return found


def _ticked(widget: dict, entries: dict) -> bool:
    """Whether a box or a radio button is shown as chosen. The look that the file names for it counts, as in a
    viewer, and its value only where the file names none."""
    if (look := _name(widget.get("AS"))) is not None:
        return look != "Off"
    if "V" not in entries or (value := _text(entries["V"])) == "Off":
        return False
    looks = _resolved(widget.get("AP"))
    looks = _resolved(looks.get("N")) if isinstance(looks, dict) else None
    if isinstance(looks, dict) and looks:
        return value in looks
    if _marks(entries.get("Ff")) & _RADIO:
        raise ValueError("The file does not say which of the buttons its value names.")
    return True


def _chosen(entries: dict) -> list[str]:
    """The options chosen from a list, as the list shows them: the value holds a code for each. `I` holds their
    places in the list, for lists in which two options have the same code."""
    value = entries["V"]
    codes = [_text(item) for item in (value if isinstance(value, list) else [value])]
    options = []
    for option in _resolved(entries.get("Opt")) or []:
        option = _resolved(option)
        pair = option if isinstance(option, list) else [option]
        if pair:
            options.append((_text(pair[0]), _text(pair[-1])))
    places = [_resolved(place) for place in entries.get("I", [])]
    picked = [options[place] for place in places if place in range(len(options))]
    if sorted(code for code, _ in picked) == sorted(codes):
        return [shown for _, shown in picked]
    shown = dict(reversed(options))  # of two with one code, the first
    return [shown.get(code, code) for code in codes]


def _box(page, rectangle) -> Box | None:
    """A field's rectangle as the lines of the page are measured: from the top left corner of what is shown of
    the page, turned as the page is. None when nothing of it is shown."""
    x0, y0, x1, y1 = (float(_resolved(value)) for value in _resolved(rectangle))
    (x0, x1), (y0, y1) = sorted((x0, x1)), sorted((y0, y1))
    left, low, right, high = page.page_obj.mediabox
    match page.page_obj.rotate:
        case 90:
            x0, top, x1, bottom = y0 - low, x0 - left, y1 - low, x1 - left
        case 180:
            x0, top, x1, bottom = right - x1, y0 - low, right - x0, y1 - low
        case 270:
            x0, top, x1, bottom = high - y1, right - x1, high - y0, right - x0
        case _:
            x0, top, x1, bottom = x0 - left, high - y1, x1 - left, high - y0
    across, down = page.root_page.mediabox[0] - page.bbox[0], page.root_page.mediabox[1] - page.bbox[1]
    x0, x1 = max(0.0, x0 + across), min(float(page.width), x1 + across)
    top, bottom = max(0.0, top + down), min(float(page.height), bottom + down)
    return Box(x0=x0, top=top, x1=x1, bottom=bottom) if x1 - x0 >= 1 and bottom - top >= 1 else None


def _field(page, widget) -> _Field | None:
    """The field that a widget shows; None for an annotation of another kind, and for a field with no value."""
    if not isinstance(widget, dict) or _name(widget.get("Subtype")) != "Widget":
        return None
    entries = _entries(widget)
    kind, marks = _name(entries.get("FT")), _marks(entries.get("Ff"))
    if kind == "Btn":
        if marks & _PUSH_BUTTON:
            return None
        texts = [TICKED if _ticked(widget, entries) else EMPTY]
    elif "V" not in entries:
        return None
    elif kind == "Sig":
        return _Field(unread="signature")
    elif kind in ("Tx", "Ch"):
        shown = _chosen(entries) if kind == "Ch" else [_text(entries["V"])]
        texts = [line for text in shown for line in _lines(text)]
    else:
        raise ValueError("A field of no known kind.")
    if not texts:
        return None
    hidden = _marks(widget.get("F")) & (_HIDDEN | _NO_VIEW)
    box = None if hidden else _box(page, widget.get("Rect"))
    if box is None:
        return _Field(unread="not shown") if texts != [EMPTY] else None
    if kind == "Tx" and marks & _PASSWORD:
        return _Field(unread="password")
    return _Field(tuple(texts), box=box)


def _fields(page) -> Iterator[_Field]:
    """The form fields of a pdfplumber page that have a value, in the file's order. Whatever a damaged file says
    of its fields, the page keeps its text: a field that cannot be read is one that was not read."""
    from pdfminer.pdftypes import PDFObjRef

    try:
        annotations = _resolved(page.page_obj.annots)
    except Exception:  # pdfminer raises many kinds for a damaged file; a viewer shows no field of such a page
        return
    room, seen = MOST_CHARACTERS, set()
    for place, annotation in enumerate(annotations if isinstance(annotations, list) else []):
        if isinstance(annotation, PDFObjRef):
            if annotation.objid in seen:
                continue  # named twice, shown once
            seen.add(annotation.objid)
        try:
            field = _field(page, _resolved(annotation))
        except Exception:
            field = _Field(unread="damaged")
        if field is None:
            continue
        size = sum(map(len, field.texts))
        if size > room:
            field = _Field(unread="too long")
        else:
            room -= size
        yield replace(field, place=place)


# ---- where a value stands


@dataclass(frozen=True)
class _Column:
    """Lines that are read downwards, one after the other."""

    start: int  # the place of its first line on the page
    boxes: list[Box]
    tops: list[float]  # the lowest top of the lines up to and with each line


# A page has a few columns, and few lines stand beside a field. Without these limits a file could be made
# whose fields take hours to place.
_MOST_COLUMNS, _MOST_LINES = 30, 50


def _middle(box: Box) -> float:
    return (box.top + box.bottom) / 2


def _level(line: Box, value: Box) -> bool:
    """Whether a line and a value stand side by side."""
    return value.top <= _middle(line) <= value.bottom or line.top <= _middle(value) <= line.bottom


def _before(line: Box, value: Box) -> bool:
    """Whether a line is read before a value: it stands above it, or begins to its left at its height. One that
    begins over the field is a label whose box reaches into it, or a mark printed there."""
    if _middle(line) > value.bottom:
        return False
    if _middle(line) < value.top or line.x0 < value.x0:
        return True
    return line.x0 < value.x1 and line.top <= _middle(value)


def _columns(boxes: list[Box]) -> list[_Column]:
    """The lines of a page, in the columns they are read in: a line that stands wholly above the one before it
    begins the next."""
    starts = [0, *(i for i, (one, two) in enumerate(pairwise(boxes), 1) if two.bottom <= one.top)]
    starts = starts[:_MOST_COLUMNS]
    return [
        _Column(start, boxes[start:end], list(accumulate((box.top for box in boxes[start:end]), max)))
        for start, end in zip(starts, [*starts[1:], len(boxes)], strict=True)
    ]


def _distance(line: Box, value: Box, ticked: bool) -> float:
    """How far a line stands from a value, to tell which column the value belongs to. The words that belong to a
    field stand above it or to its left, and those of a box to tick on either side. Other lines count as 40 points
    farther: the next column can be nearer to a field than its label is."""
    across = max(line.x0 - value.x1, value.x0 - line.x1, 0.0)
    down = max(line.top - value.bottom, value.top - line.bottom, 0.0)
    label = line.x0 < value.x1 and line.top <= _middle(value)
    return across + down + (0 if label or (ticked and not down) else 40)


def _spot(columns: list[_Column], value: Line) -> int:
    """How many lines of the page are read before a value: those of its own column that are, and all of the columns
    before that one."""
    best, spot = inf, 0
    for column in columns:
        end = bisect_right(column.tops, value.box.bottom)
        least = max(end - _MOST_LINES, 0)
        at = next((i for i in range(end, least, -1) if _before(column.boxes[i - 1], value.box)), least)
        around = column.boxes[max(at - 3, 0) : at + 3]
        ticked = value.text in (TICKED, EMPTY)
        distance = min((_distance(line, value.box, ticked) for line in around), default=inf)
        if distance < best:
            best, spot = distance, column.start + at
    return spot


def _rows(values: list[Line]) -> list[Line]:
    """Values that follow the same line, from top to bottom, and from left to right where they stand side by side."""
    rows: list[list[Line]] = []
    for value in sorted(values, key=lambda value: value.box.top):
        if rows and value.box.top < _middle(rows[-1][0].box):
            rows[-1].append(value)
        else:
            rows.append([value])
    return [value for row in rows for value in sorted(row, key=lambda value: value.box.x0)]


@dataclass(frozen=True)
class Word:
    """A word of a text line: its place in the text, and on the page."""

    start: int
    end: int
    x0: float
    x1: float


def words(found: dict, left: float) -> list[Word]:
    """The words of a text line as pdfplumber finds it, on a page that is shown from `left` on. None when its
    characters do not fit its text."""
    chars, words, at = found["chars"], [], 0
    for word in re.finditer(r"\S+", found["text"]):
        letters = chars[at : at + len(word[0])]  # pdfplumber gives one for each letter, but none for a space
        at += len(word[0])
        if letters:
            x0, x1 = min(char["x0"] for char in letters), max(char["x1"] for char in letters)
            words.append(Word(*word.span(), x0 - left, x1 - left))
    return words if at == len(chars) else []


def _part(line: Line, words: list[Word]) -> Line:
    raw = line.raw[words[0].start : words[-1].end]
    x0, x1 = (
        max(line.box.x0, min(word.x0 for word in words)),
        min(line.box.x1, max(word.x1 for word in words)),
    )
    box = Box(x0=x0, top=line.box.top, x1=max(x0, x1), bottom=line.box.bottom)
    anchor = pdf_anchor(line.page, box.x0, box.top, box.x1, box.bottom)
    text = unicodedata.normalize("NFC", raw)
    return line.model_copy(deep=True, update={"raw": raw, "text": text, "box": box, "anchor": anchor})


def _divided(line: Line, words: list[Word], values: list[Line]) -> list[Line]:
    """A line with the values that stand at its height between its words. A word that begins within a field, such
    as the hint "MM", stands before its value."""
    row, at = [], 0
    for value in [*sorted(values, key=lambda value: (value.box.x0, value.box.top)), None]:
        start = at
        while at < len(words) and (value is None or words[at].x0 < value.box.x1 - 1):
            at += 1
        if at > start:
            row.append(line if at - start == len(words) else _part(line, words[start:at]))
        if value:
            row.append(value)
    return row


def woven(
    lines: list[Line],
    values: list[Line],
    number: int,
    flags: list[Flag],
    found: list[list[Word]] | None = None,
) -> list[Line]:
    """The lines of a page with the values of its form among them, each after the last line of its column that is
    read before it. All get the ids and the order of their places.

    A line is divided at the fields between its words, so that each value stands beside the words it belongs to.
    `found` holds the words of each line. Without them, as for a line that OCR read, all values at its height
    follow the line, and a flag of the page says so."""
    columns = _columns([line.box for line in lines])
    after: dict[int, list[Line]] = {}  # by the number of lines before them
    for value in values:
        after.setdefault(_spot(columns, value), []).append(value)
    rows: dict[int, list[Line]] = {}
    inside = 0
    for spot in sorted(after):
        line = lines[spot - 1] if spot else None
        between = [value for value in after[spot] if line and _goes_on(line.box, value.box)]
        if not between:
            continue
        beside = [value for value in after[spot] if _level(line.box, value.box)]
        after[spot] = [value for value in after[spot] if not _level(line.box, value.box)]
        if spot == 1 or not _level(
            lines[spot - 2].box, line.box
        ):  # else a value before the line has its own label
            before = after.get(spot - 1, [])
            beside += [value for value in before if _level(line.box, value.box)]
            after[spot - 1] = [value for value in before if not _level(line.box, value.box)]
        if found and found[spot - 1]:
            rows[spot] = _divided(line, found[spot - 1], beside)
        else:
            rows[spot] = [line, *_rows(beside)]
            inside += len({tuple(value.box.model_dump().values()) for value in between})
    if inside:
        flags.append(
            Flag(
                rule="form.inside-line",
                severity="review",
                message=f"{inside} form {'value stands' if inside == 1 else 'values stand'} between the words of a "
                "line, and it is not known between which. The values follow the line, from left to right.",
            )
        )
    placed = _rows(after.get(0, []))
    for spot, line in enumerate(lines, 1):
        placed += [*rows.get(spot, [line]), *_rows(after.get(spot, []))]
    for order, line in enumerate(placed):
        line.id, line.order = f"p{number}-l{order + 1}", order
    return placed


def _goes_on(line: Box, value: Box) -> bool:
    """Whether a line that is read before a value has words beyond its field."""
    return _level(line, value) and value.x1 - 1 < line.x1


def parts(lines: list[Line]) -> list[list[Line]]:
    """The lines of a page that were divided at the fields between their words, each as its parts: they have the
    top and the bottom of the whole line, and only values stand between them."""
    rows: list[list[Line]] = [[]]
    apart = False
    for line in lines:
        last = rows[-1][-1] if rows[-1] else None
        if line.source == SOURCE:
            apart = apart or (last is not None and _level(last.box, line.box))
            continue
        if last and apart and (last.box.top, last.box.bottom) == (line.box.top, line.box.bottom):
            rows[-1].append(line)
        else:
            rows.append([line])
        apart = False
    return [row for row in rows if len(row) > 1]


# ---- what OCR reads of a line that was divided

_MOST_LETTERS = 400  # of a reading that is divided: the time it takes grows with their square


def _shared(parts: list[str], text: str) -> list[str]:
    """The words of `text`, each with the part that most of its letters are found in. A word that is in none stays
    with the one before it, so that nothing of the reading is left out."""
    whole = " ".join(parts)
    if max(len(whole), len(text)) > _MOST_LETTERS:
        return [text] * len(parts)
    owners = [n for n, part in enumerate(parts) for _ in range(len(part) + 1)]
    blocks = SequenceMatcher(None, whole, text, autojunk=False).get_matching_blocks()
    owner = {block.b + n: owners[block.a + n] for block in blocks for n in range(block.size)}
    shared: list[list[str]] = [[] for _ in parts]
    last = 0
    for word in re.finditer(r"\S+", text):
        if votes := Counter(owner[n] for n in range(*word.span()) if n in owner):
            last = votes.most_common(1)[0][0]
        shared[last].append(word[0])
    return [" ".join(words) for words in shared]


def apart(lines: list[Line], read: list[tuple[Box, OcrLine]]) -> list[tuple[Box, OcrLine]]:
    """What an engine read on a page, divided where the lines of the page were divided at the fields of its form:
    an engine reads such a row as one line, and that would confirm none of its parts."""
    for row in parts(lines):
        first, last = row[0].box, row[-1].box
        whole = Box(x0=first.x0, top=first.top, x1=last.x1, bottom=first.bottom)
        seen = text_inside(whole, read)
        if seen:
            texts = _shared([part.text for part in row], seen.text)
            read = [pair for pair in read if not text_inside(whole, [pair])]
            read += [
                (part.box, replace(seen, text=text)) for part, text in zip(row, texts, strict=True) if text
            ]
    return read


# ---- the cells of tables


def _holds(box: Box, x: float, y: float) -> bool:
    return box.x0 <= x <= box.x1 and box.top <= y <= box.bottom


def _grid(table: Table) -> tuple[list, list, dict[tuple[int, int], Cell]]:
    """Where the rows and the columns of a table begin, and the cell at each place. A cell that spans several
    places is at each of them; at a place where no cell was found is the one that has no box."""
    tops: dict[int, float] = {}
    lefts: dict[int, float] = {}
    for cell in table.cells:
        if cell.box:
            tops.setdefault(cell.row, cell.box.top)
            lefts.setdefault(cell.column, cell.box.x0)
    cells: dict[tuple[int, int], Cell] = {}
    for cell in sorted(table.cells, key=lambda cell: (cell.row, cell.column)):
        row, column = cell.row, cell.column
        if cell.box is None and row in tops and column in lefts:
            for near in (cells.get((row, column - 1)), cells.get((row - 1, column))):
                if near and near.box and _holds(near.box, lefts[column] + 1, tops[row] + 1):
                    cell = near
                    break
        cells[row, column] = cell
    return (
        sorted((top, row) for row, top in tops.items()),
        sorted((left, column) for column, left in lefts.items()),
        cells,
    )


def _filled(cell: Cell, values: list[Line], chars: list[dict], origin: tuple[float, float]) -> str:
    """The text of a cell with its values between its words. `chars` are the characters that stand in it."""
    from pdfplumber.utils.text import chars_to_textmap

    left, top = origin
    found = chars_to_textmap(chars).extract_text_lines() if chars else []
    if "".join("".join(line["text"].split()) for line in found) != "".join((cell.text or "").split()):
        return "\n".join(filter(None, (cell.text, *(value.text for value in values))))
    lines = [
        Line(
            id="",
            page=values[0].page,
            order=0,
            box=Box(
                x0=line["x0"] - left, top=line["top"] - top, x1=line["x1"] - left, bottom=line["bottom"] - top
            ),
            raw=line["text"],
            text=unicodedata.normalize("NFC", line["text"]),
            source="native",
        )
        for line in found
    ]
    pieces = woven(lines, values, 1, [], [words(line, left) for line in found])
    text = pieces[0].text
    for one, two in pairwise(pieces):
        beside = _level(one.box, two.box) and one.box != two.box  # the lines of one value have the same box
        text += (" " if beside else "\n") + two.text
    return text


def into_cells(
    values: list[Line], tables: list[Table], chars: list[dict], origin: tuple[float, float]
) -> None:
    """Put each value that stands in a table into its cell: a table is shown and cut by its cells. The row is the
    last one that begins above the middle of the field, the column the last one that begins to the left of it.
    `chars` are the characters of the page (pdfplumber's), and `origin` is where on it the shown part begins."""
    grids: dict[str, tuple] = {}
    held: dict[int, tuple[Cell, list[Line]]] = {}
    for value in values:
        x, y = (value.box.x0 + value.box.x1) / 2, _middle(value.box)
        table = next((table for table in tables if table.box and _holds(table.box, x, y)), None)
        if table is None:
            continue
        rows, columns, cells = grids.get(table.id) or grids.setdefault(table.id, _grid(table))
        row, column = bisect_right(rows, (y, inf)) - 1, bisect_right(columns, (x, inf)) - 1
        cell = cells.get((rows[row][1], columns[column][1])) if row >= 0 and column >= 0 else None
        if cell is not None:
            held.setdefault(id(cell), (cell, []))[1].append(value)
            value.role, value.table_id = "table", table.id
    if not held:
        return
    left, top = origin
    chars = sorted(chars, key=lambda char: char["top"] + char["bottom"])
    middles = [(char["top"] + char["bottom"]) / 2 - top for char in chars]
    for cell, typed in held.values():
        inside = []
        if box := cell.box:
            level = chars[bisect_left(middles, box.top) : bisect_left(middles, box.bottom)]
            inside = [char for char in level if box.x0 <= (char["x0"] + char["x1"]) / 2 - left < box.x1]
        cell.text = _filled(cell, typed, inside, origin)


# ---- the page and the document

_MOST_PICTURES = 100  # of a page, for each of its boxes to be compared with all of them
_LARGEST_SQUARE = 24  # in points; a larger field with a box to tick covers its label too


def _counted(unread: Counter[str]) -> str:
    return ", ".join(f"{count} {why}" for why, count in sorted(unread.items()))


def _not_read(unread: Counter[str]) -> Flag:
    return Flag(
        rule="pdf.form-fields",
        severity="review",
        message=f"Form fields with a value that was not read: {_counted(unread)}.",
    )


def placed(
    lines: list[Line], found: list[dict], page, number: int, tables: list[Table], flags: list[Flag]
) -> list[Line]:
    """The lines of a pdfplumber page with the values of its form at their places. `found` is what each line was
    made from. A value in a table goes into its cell too. `flags` gains what was not read."""
    values, unread = [], Counter()
    for field in _fields(page):
        if field.unread:
            unread[field.unread] += 1
            continue
        box = field.box
        for text in field.texts:
            values.append(
                Line(
                    id="",
                    page=number,
                    order=0,
                    box=box,
                    anchor=pdf_anchor(number, box.x0, box.top, box.x1, box.bottom),
                    raw=text,
                    text=unicodedata.normalize("NFC", text),
                    source=SOURCE,
                )
            )
    if unread:
        flags.append(_not_read(unread))
    if not values:
        return lines
    into_cells(values, tables, page.chars, (page.bbox[0], page.bbox[1]))
    return woven(lines, values, number, flags, [words(line, page.bbox[0]) for line in found])


def drawing(page, dpi: int):
    """The page as pdfplumber draws it, without the fields whose values were read; None for a page that has none.

    pdfplumber draws the values of a form with the page. An engine would read them beside labels that the text
    layer has without them, and on a scan each value would be there twice."""
    fields = [field for field in _fields(page) if not field.unread]
    if not fields:
        return None
    import pypdfium2
    from pdfplumber.display import PageImage

    page.pdf.stream.seek(0)
    document = pypdfium2.PdfDocument(page.pdf.path or page.pdf.stream, password=page.pdf.password)
    try:
        shown = document[page.page_number - 1]
        for field in reversed(fields):  # from the last: each one that goes moves those behind it
            pypdfium2.raw.FPDFPage_RemoveAnnot(shown, field.place)
        shown.close()
        document.init_forms()  # only now, so that it knows nothing of the fields that are gone
        drawn = document[page.page_number - 1].render(scale=dpi / 72, prefer_bgrx=True)
        image = PageImage(page, original=drawn.to_pil().convert("RGB"), resolution=dpi).original
    finally:
        document.close()
    _clear_squares(image, fields, page, dpi / 72)
    return image


def _clear_squares(image, fields: list[_Field], page, scale: float) -> None:
    """Paint out the square that is printed for each box to tick: engines read it as a letter. One that stands on
    a picture stays, since a mark made by hand can be in it."""
    from PIL import ImageDraw

    pictures = page.images[: _MOST_PICTURES + 1]
    if len(pictures) > _MOST_PICTURES:
        return
    draw, left, top = ImageDraw.Draw(image), page.bbox[0], page.bbox[1]
    for box in (field.box for field in fields if field.texts in ((TICKED,), (EMPTY,))):
        x, y = (box.x0 + box.x1) / 2 + left, _middle(box) + top
        on_picture = any(p["x0"] <= x <= p["x1"] and p["top"] <= y <= p["bottom"] for p in pictures)
        if not on_picture and max(box.x1 - box.x0, box.bottom - box.top) <= _LARGEST_SQUARE:
            corners = box.x0 - 1, box.top - 1, box.x1 + 1, box.bottom + 1
            draw.rectangle([value * scale for value in corners], fill="white")


def of_document(reader) -> list[Flag]:
    """What the pages do not tell of the form of a document (pypdf's): that it is an XFA form, and how many of its
    fields have a value and stand on no page."""
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    def listed(node, key: str) -> list:
        value = node.get(key)
        value = value.get_object() if value is not None else None
        return value if isinstance(value, ArrayObject) else []

    try:
        form = reader.trailer["/Root"].get("/AcroForm")
        form = form.get_object() if form is not None else None
        if not isinstance(form, DictionaryObject):
            return []
        flags = []
        if form.get("/XFA") is not None:
            message = "An XFA form: what its XML says was not read, only the fields that stand on its pages."
            flags.append(Flag(rule="form.xfa", severity="review", message=message))
        above: dict[int, int | None] = {}  # each field, and the one it belongs to
        valued: set[int] = set()
        waiting = [(field, None) for field in listed(form, "/Fields")]
        while waiting:
            field, parent = waiting.pop()
            if not isinstance(field, IndirectObject) or field.idnum in above:
                continue
            above[field.idnum] = parent
            node = field.get_object()
            if isinstance(node, DictionaryObject):
                value = node.get("/V")
                value = value.get_object() if value is not None else None
                if value is not None and str(value) not in ("", "/Off", "NullObject"):
                    valued.add(field.idnum)
                waiting += [(kid, field.idnum) for kid in listed(node, "/Kids")]
        if valued:
            for page in reader.pages:
                for annotation in listed(page, "/Annots"):
                    shown = annotation.idnum if isinstance(annotation, IndirectObject) else None
                    while shown is not None:  # each field is left behind once, so this ends
                        valued.discard(shown)
                        shown = above.pop(shown, None)
        if valued:
            flags.append(_not_read(Counter({"on no page": len(valued)})))
        return flags
    except Exception:  # pypdf raises many kinds for a damaged file
        return [_not_read(Counter({"in a damaged form": 1}))]
