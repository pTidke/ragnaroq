"""The values typed into the fields of a PDF form.

They are not in the page's text: each belongs to an annotation, which a viewer draws over the page. `placed` makes
each a line at the rectangle of its field and puts it where a person reads it. For OCR the page is drawn without
those fields (`drawing`), so that no engine reads them a second time.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import accumulate, pairwise
from math import inf
from statistics import median_low

from .anchors import pdf_anchor
from .crosscheck import COLUMN_GAP, text_inside
from .model import Box, Cell, Flag, Line, Table
from .ocr import OcrLine

SOURCE = "pdf-form"
TICKED, EMPTY = "☑", "☐"
SHOWN_OTHERWISE = "form.shown-otherwise"  # the one flag of a line that is set here and not by the policy
MOST_CHARACTERS = 200_000  # of the values of one page; a value that would go over it is not read

_MOST_QUOTED = 80  # characters of what a field shows, in a message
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
    look: object = None  # what the file draws for a text field, a stream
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
    if not isinstance(value, PSLiteral):
        return None
    return str(value.name)  # one that is not UTF-8 is bytes; pdfminer spells it so as the key of a dictionary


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
    if "V" not in entries or (value := _name(entries["V"]) or _text(entries["V"])) == "Off":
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


def on_sheet(page, rectangle) -> tuple[float, float, float, float]:
    """A rectangle of the file where pdfplumber measures the characters of a page: from the top left corner of the
    sheet, turned as the page is shown. pdfplumber's own boxes are not turned with the page."""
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
    across, down = page.root_page.mediabox[:2]
    return x0 + across, top + down, x1 + across, bottom + down


def _box(page, rectangle) -> Box | None:
    """A field's rectangle as the lines of the page are measured: from the top left corner of what is shown of
    the page. None when nothing of it is shown."""
    x0, top, x1, bottom = on_sheet(page, rectangle)
    x0, x1 = max(0.0, x0 - page.bbox[0]), min(float(page.width), x1 - page.bbox[0])
    top, bottom = max(0.0, top - page.bbox[1]), min(float(page.height), bottom - page.bbox[1])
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
    elif kind == "Tx" and marks & _PASSWORD:
        return _Field(unread="password") if entries["V"] not in (b"", "") else None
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
    looks = _resolved(widget.get("AP")) if kind == "Tx" else None
    look = _resolved(looks.get("N")) if isinstance(looks, dict) else None
    return _Field(tuple(texts), box=box, look=look)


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


def _drawn(page, look, form: dict) -> str:
    """The text that a look of a field draws, in its own fonts."""
    from pdfminer.pdfdevice import PDFTextDevice
    from pdfminer.pdfinterp import PDFPageInterpreter

    said = []

    class Reader(PDFTextDevice):
        def render_char(self, matrix, font, fontsize, scaling, rise, cid, *_) -> float:
            said.append(font.to_unichr(cid))  # raises for a letter that the font does not name
            return font.char_width(cid) * fontsize * scaling

    named = _resolved(look.get("Resources")) or _resolved(form.get("DR")) or {}
    fonts = page.pdf.rsrcmgr  # keeps each font that was read
    PDFPageInterpreter(fonts, Reader(fonts)).render_contents(named, [look])
    return "".join(said)


def _signs(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text) if char.isalnum())


def _shown_otherwise(page, field: _Field) -> list[Flag]:
    """A flag for a text field that is drawn with other letters or digits than its value has: a program can store
    0.055 and draw 5.50%. A look that is empty or cannot be read says nothing, and so does each look of a form that
    asks the viewer to draw them again."""
    from pdfminer.pdftypes import PDFStream

    if not isinstance(field.look, PDFStream):
        return []
    try:
        form = _resolved(page.pdf.doc.catalog.get("AcroForm")) or {}
        drawn = "" if _resolved(form.get("NeedAppearances")) else _drawn(page, field.look, form)
    except Exception:  # pdfminer raises many kinds for a damaged file
        return []
    if not _signs(drawn) or _signs(drawn) == _signs("".join(field.texts)):
        return []
    drawn = " ".join(drawn.split())
    drawn = drawn if len(drawn) <= _MOST_QUOTED else drawn[:_MOST_QUOTED] + "…"
    message = f'The page shows "{drawn}" in this field. The text is the value that the file holds.'
    return [Flag(rule=SHOWN_OTHERWISE, severity="review", message=message)]


# ---- where a value stands

_SQUARE = 1.5  # a field that is no more times as wide as it is high is a box to tick, or as small as one
_NEAR = 12  # points between a box to tick and the word that belongs to it, at most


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
    """Whether a line and a value stand side by side: they share half of the height of the lower one. A box to tick
    needs a little less, since it often stands higher than its words, and a line's box reaches below its letters."""
    line_height, height = line.bottom - line.top, value.bottom - value.top
    shared = min(line.bottom, value.bottom) - max(line.top, value.top)
    square = value.x1 - value.x0 <= _SQUARE * height
    return shared >= (0.4 if square else 0.5) * min(line_height, height)


def _before(line: Box, value: Box) -> bool:
    """Whether a line is read before a value: it stands above it, or begins to its left at its height. One that
    begins over the field is a label whose box reaches into it, or a mark printed there."""
    if not _level(line, value):
        return _middle(line) < _middle(value)
    return line.x0 < value.x0 or (line.x0 < value.x1 and line.top <= _middle(value))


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
    """A word of a text line: its place in the text and on the page, and its characters (pdfplumber's)."""

    start: int
    end: int
    x0: float
    x1: float
    chars: list[dict]


@dataclass(frozen=True)
class Found:
    """What a text line is made of. Its box is as high as most of its letters: a brace over two lines would move
    its middle."""

    words: list[Word]
    box: Box
    chars: list[dict]


def words(found: dict, left: float) -> list[Word]:
    """The words of a text line as pdfplumber finds it, on a page that is shown from `left` on. None when its
    characters do not fit its text."""
    chars, words, at = found["chars"], [], 0
    for word in re.finditer(r"\S+", found["text"]):
        letters = chars[at : at + len(word[0])]  # pdfplumber gives one for each letter, but none for a space
        at += len(word[0])
        if letters:
            x0, x1 = min(char["x0"] for char in letters), max(char["x1"] for char in letters)
            words.append(Word(*word.span(), x0 - left, x1 - left, letters))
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


_Row = list[tuple[Line, list[dict]]]  # lines, each with its characters; a value has none
_Ends = dict[int, list[Line]]  # the values that follow a line or a part of it, by the words up to its end


def _divided(line: Line, found: Found, values: list[Line]) -> _Row:
    """A line with the values that stand at its height between its words. A word that begins within a field, such
    as the hint "MM", stands before its value."""
    row, words, at = [], found.words, 0
    for value in [*sorted(values, key=lambda value: (value.box.x0, value.box.top)), None]:
        start = at
        while at < len(words) and (value is None or words[at].x0 < value.box.x1 - 1):
            at += 1
        row += _piece(line, found, start, at)
        if value:
            row.append((value, []))
    return row


def _piece(line: Line, found: Found, start: int, end: int) -> _Row:
    """Some words of a line, as a line."""
    if end - start == len(found.words):
        return [(line, found.chars)]
    words = found.words[start:end]
    return [(_part(line, words), [char for word in words for char in word.chars])] if words else []


def _right_below(label: Box, value: Box) -> bool:
    """Whether a value stands under a label, with no more white between them than the label is high."""
    across = min(label.x1, value.x1) - max(label.x0, value.x0)
    near = value.top - label.bottom <= label.bottom - label.top
    return across > 1 and near and _middle(label) < _middle(value) and not _level(label, value)


def _labels(line: Box, words: list[Word]) -> Iterator[tuple[Box, int]]:
    """The parts of a line that wide white sets apart, as in a row of labels, each with the number of the words up
    to its end. Running text is one."""
    start = 0
    for end in range(1, len(words) + 1):
        gap = words[end].x0 - words[end - 1].x1 if end < len(words) else inf
        if gap >= COLUMN_GAP * (line.bottom - line.top):
            x0 = words[start].x0
            yield line.model_copy(update={"x0": x0, "x1": max(x0, words[end - 1].x1)}), end
            start = end
    if not words:
        yield line, 0


def _to_labels(boxes: list[Box], found: list[Found] | None, after: dict[int, list[Line]]) -> dict[int, _Ends]:
    """Take from `after` the values that stand in one row, each under a label of its own in the row of lines above
    them, and give them by the place of that line and the number of its words up to the end of the label. When it
    is not clear for one of the values, they all stay as they are."""
    ends: dict[int, _Ends] = {}
    for spot, values in after.items():
        if not spot or len(values) > _MOST_LINES:
            continue
        if not all(_level(values[0].box, value.box) for value in values):
            continue
        if spot < len(boxes) and any(_level(boxes[spot], value.box) for value in values):
            continue  # the label is beside them
        first = spot - 1
        while first and spot - first < _MOST_LINES and _level(boxes[first - 1], boxes[spot - 1]):
            first -= 1
        labels = [
            (label, at, end)
            for at in range(first, spot)
            for label, end in _labels(boxes[at], found[at].words if found else [])
        ]
        over = [[label for label in labels if _right_below(label[0], value.box)] for value in values]
        lines = {at for some in over for _, at, _ in some}
        between = any(_level(boxes[at], value.box) for at in lines for value in after.get(at + 1, []))
        if between or len(labels) == 1 or any(len(some) != 1 for some in over):
            continue
        after[spot] = []
        for value, ((_, at, end),) in zip(values, over, strict=True):
            ends.setdefault(at, {}).setdefault(end, []).append(value)
    return ends


def _woven(lines: list[Line], values: list[Line], flags: list[Flag], found: list[Found] | None) -> _Row:
    """`woven`, with the characters of each line where they are known, and without numbers."""
    boxes = [line.box for line in (found or lines)]
    letters = [line.chars for line in found] if found else [[] for _ in lines]
    columns = _columns(boxes)
    after: dict[int, list[Line]] = {}  # by the number of lines before them
    for value in values:
        after.setdefault(_spot(columns, value), []).append(value)
    rows: dict[int, _Row] = {}
    for at, ends in _to_labels(boxes, found, after).items():
        rows[at + 1], start = [], 0
        words = len(found[at].words) if found else 0
        for end in sorted({*ends, words}):
            rows[at + 1] += _piece(lines[at], found[at], start, end) if words else [(lines[at], letters[at])]
            rows[at + 1] += [(value, []) for value in _rows(ends.get(end, []))]
            start = end
    inside = 0
    for spot in sorted(after):
        if not spot:
            continue
        line, box = lines[spot - 1], boxes[spot - 1]
        between = [value for value in after[spot] if _goes_on(box, value.box)]
        if not between:
            continue
        beside = [value for value in after[spot] if _level(box, value.box)]
        after[spot] = [value for value in after[spot] if not _level(box, value.box)]
        if spot == 1 or not _level(boxes[spot - 2], box):  # else a value before the line has its own label
            before = after.get(spot - 1, [])
            beside += [value for value in before if _level(box, value.box)]
            after[spot - 1] = [value for value in before if not _level(box, value.box)]
        if found and found[spot - 1].words:
            rows[spot] = _divided(line, found[spot - 1], beside)
        else:
            rows[spot] = [(line, letters[spot - 1]), *((value, []) for value in _rows(beside))]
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
    placed: _Row = [(value, []) for value in _rows(after.get(0, []))]
    for spot, line in enumerate(lines, 1):
        placed += rows.get(spot, [(line, letters[spot - 1])])
        placed += [(value, []) for value in _rows(after.get(spot, []))]
    return placed


def _numbered(row: _Row, number: int) -> list[Line]:
    for order, (line, _) in enumerate(row):
        line.id, line.order = f"p{number}-l{order + 1}", order
    return [line for line, _ in row]


def woven(
    lines: list[Line],
    values: list[Line],
    number: int,
    flags: list[Flag],
    found: list[Found] | None = None,
) -> list[Line]:
    """The lines of a page with the values of its form among them, each after the last line of its column that is
    read before it. All get the ids and the order of their places.

    A line is divided at the fields between its words, so that each value stands beside the words it belongs to.
    `found` holds what each line is made of. Without it, as for a line that OCR read, all values at its height
    follow the line, and a flag of the page says so."""
    return _numbered(_woven(lines, values, flags, found), number)


def _goes_on(line: Box, value: Box) -> bool:
    """Whether a line that is read before a value has words beyond its field."""
    return _level(line, value) and value.x1 - 1 < line.x1


def parts(lines: list[Line]) -> list[list[Line]]:
    """The lines of a page that were divided at the fields between their words, each as its parts: they have the
    top and the bottom of the whole line, and only values stand between them, beside or right below the first."""
    rows: list[list[Line]] = [[]]
    apart = False
    for line in lines:
        last = rows[-1][-1] if rows[-1] else None
        if line.source == SOURCE:
            apart = apart or bool(last and (_level(last.box, line.box) or _right_below(last.box, line.box)))
            continue
        if last and apart and (last.box.top, last.box.bottom) == (line.box.top, line.box.bottom):
            rows[-1].append(line)
        else:
            rows.append([line])
        apart = False
    return [row for row in rows if len(row) > 1]


def _is_box(line: Line) -> bool:
    return line.source == SOURCE and line.text in (TICKED, EMPTY)


def _label(lines: list[Line], n: int) -> int | None:
    """The place of the line with the word that a box to tick belongs to: the nearer one of the two lines that it
    is read between."""
    box, near = lines[n].box, []
    for place in (n + 1, n - 1):
        line = lines[place] if place in range(len(lines)) else lines[n]
        away = max(line.box.x0 - box.x1, box.x0 - line.box.x1)
        if line.source != SOURCE and away <= _NEAR and _level(line.box, box):
            near.append((away, -place))
    return -min(near)[1] if near else None


def entries(lines: list[Line]) -> set[str]:
    """The ids of the lines of a page that belong to the fields of a form, and so are no headings: the values, the
    parts of a line that was divided, and the label beside a box to tick."""
    found = {line.id for line in lines if line.source == SOURCE}
    found |= {part.id for row in parts(lines) for part in row}
    beside = [_label(lines, n) for n, line in enumerate(lines) if _is_box(line)]
    return found | {lines[place].id for place in beside if place is not None}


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


def _centre(box: Box) -> tuple[float, float]:
    return (box.x0 + box.x1) / 2, _middle(box)


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


class _Characters:
    """The characters of a page (pdfplumber's), to find those that stand in a box. `origin` is where on the page
    its shown part begins, from which the boxes are measured."""

    def __init__(self, chars: list[dict], origin: tuple[float, float]):
        self.left, self.top = origin
        self.chars = sorted(chars, key=lambda char: char["top"] + char["bottom"])
        self.heights = [(char["top"] + char["bottom"]) / 2 - self.top for char in self.chars]

    def box(self, found: dict) -> Box:
        """The box of a character, a word or a line."""
        return Box(
            x0=found["x0"] - self.left,
            top=found["top"] - self.top,
            x1=found["x1"] - self.left,
            bottom=found["bottom"] - self.top,
        )

    def found(self, line: dict) -> Found:
        """What a text line is made of, as pdfplumber finds it."""
        box, chars = self.box(line), line["chars"]
        if chars:
            top, bottom = (median_low(char[side] for char in chars) - self.top for side in ("top", "bottom"))
            box = Box(x0=box.x0, top=top, x1=box.x1, bottom=bottom)
        return Found(words(line, self.left), box, chars)

    def level(self, box: Box) -> list[dict]:
        return self.chars[bisect_left(self.heights, box.top) : bisect_left(self.heights, box.bottom)]

    def within(self, box: Box) -> list[dict]:
        """The characters that pdfplumber counts to a cell with this box: those whose middle stands in it."""
        x0, x1 = box.x0 + self.left, box.x1 + self.left
        return [char for char in self.level(box) if x0 <= (char["x0"] + char["x1"]) / 2 < x1]


def _is_comb(table: Table) -> bool:
    """Whether a ruled row is only the printed boxes for the digits of a field."""
    return table.rows == 1 and not any(_letters(cell.text) for cell in table.cells)


def _cell_at(table: Table) -> Callable[[tuple[float, float]], Cell | None]:
    """What finds the cell at a place of a table. An empty cell inside a larger one is a box that is printed
    between the words of the larger, and they belong together. Where a border is missing, pdfplumber finds no
    cell: there it is the empty one of that row and column."""
    tops: dict[int, float] = {}
    lefts: dict[int, float] = {}
    for cell in table.cells:
        if cell.box:
            tops[cell.row] = min(cell.box.top, tops.get(cell.row, inf))
            lefts[cell.column] = min(cell.box.x0, lefts.get(cell.column, inf))
    rows = sorted((top, row) for row, top in tops.items())
    columns = sorted((left, column) for column, left in lefts.items())
    cells: dict[tuple[int, int], Cell] = {}
    around: dict[tuple[int, int], Cell] = {}  # the outermost cell at each place
    for cell in sorted(table.cells, key=lambda cell: (cell.row, cell.column)):
        corner = lefts.get(cell.column, -inf) + 1, tops.get(cell.row, -inf) + 1
        near = around.get((cell.row, cell.column - 1)), around.get((cell.row - 1, cell.column))
        outer = next((other for other in near if other and _holds(other.box, *corner)), None)
        if outer or cell.box:
            around[cell.row, cell.column] = outer or cell
        cells[cell.row, cell.column] = outer if outer and not _letters(cell.text) else cell

    def at(place: tuple[float, float]) -> Cell | None:
        if not rows:
            return None
        row = rows[max(bisect_right(rows, (place[1], inf)) - 1, 0)][1]
        column = max(bisect_right(columns, (place[0], inf)) - 1, 0)
        here = row, columns[column][1]
        for cell in (cells.get(here), around.get(here)):
            if cell and (cell.box is None or _holds(cell.box, *place)):
                return cell
        after = cells.get((row, columns[column + 1][1])) if column + 1 < len(columns) else None
        return after if after and after.box is None else cells.get(here)

    return at


def _filled(cell: Cell, values: list[Line], loose: list[dict], page: _Characters) -> str:
    """The text of a cell with its values between its words. `loose` are the characters that stand in no cell and
    are put into this one."""
    from pdfplumber.utils.text import chars_to_textmap, extract_text

    own = page.within(cell.box) if cell.box else []
    if _letters(extract_text(own) if own else "") != _letters(cell.text):  # not put together as it is here
        added = [extract_text(loose) if loose else "", *(value.text for value in values)]
        return "\n".join(filter(None, [cell.text, *added]))
    found = chars_to_textmap(own + loose).extract_text_lines() if own or loose else []
    lines = [
        Line(
            id="",
            page=1,
            order=0,
            box=page.box(line),
            raw=line["text"],
            text=unicodedata.normalize("NFC", line["text"]),
            source="native",
        )
        for line in found
    ]
    pieces = [piece for piece, _ in _woven(lines, values, [], [page.found(line) for line in found])]
    text = pieces[0].text
    for one, two in pairwise(pieces):
        beside = _level(one.box, two.box) and one.box != two.box  # the lines of one value have the same box
        text += (" " if beside else "\n") + two.text
    return text


def _in_text(lines: list[Line], tables: dict[str, Table]) -> set[str]:
    """Take from the tables the lines that are not theirs, now that some are divided, and give the ids of the
    values that stand between them. A line is a table's when its middle stands in it: that holds for each part of
    a line by itself. Nothing belongs to the boxes that are printed for the digits of a field."""
    rows, found = parts(lines), set()
    divided = {part.id for row in rows for part in row}
    for line in lines:
        table = tables.get(line.table_id or "")
        if line.table_id and (
            table is None or (line.id in divided and not _holds(table.box, *_centre(line.box)))
        ):
            line.role, line.table_id = "body", None
    for one, two in (pair for row in rows for pair in pairwise(row)):
        if not one.table_id and not two.table_id:
            found |= {value.id for value in lines[one.order + 1 : two.order]}
    return found


# Words with one space between them, and the spaces after them: where there are more, the next words stand apart.
_PHRASE = re.compile(r"x+(?: x+)* *")


def _homes(
    table: Table, at: Callable, chars: list[dict], page: _Characters
) -> tuple[dict[int, Cell], dict[int, list[dict]]]:
    """The cell of each character of a table's lines, and the characters that stand in none, by the cell they are
    put into: the one that their words go on from, or that they begin in."""
    from pdfplumber.utils.text import extract_words

    homes = {id(char): cell for cell in table.cells if cell.box for char in page.within(cell.box)}
    loose: dict[int, list[dict]] = {}
    once = {id(char): char for char in chars}  # one that is a ligature is there for each of its letters
    blanks = [char for char in page.level(table.box) if not char["text"].strip()]
    for run in extract_words([*once.values(), *blanks], return_chars=True, keep_blank_chars=True):
        marks = "".join("x" if char["text"].strip() else " " for char in run["chars"])
        for found in _PHRASE.finditer(marks):
            phrase = run["chars"][found.start() : found.end()]
            box = page.box(phrase[0])
            cell = next((homes[id(char)] for char in phrase if id(char) in homes), None)
            cell = cell or at((box.x0 + 1, _middle(box)))
            for char in phrase:
                if id(char) not in homes and cell:
                    loose.setdefault(id(cell), []).append(char)
                    homes[id(char)] = cell
                cell = homes.get(id(char))
    return homes, loose


def into_cells(row: _Row, tables: list[Table], page: _Characters) -> None:
    """Put each value that stands in a table into its cell, since a table is shown and cut by its cells. `row` is
    all of the page, with the values at their places. A box to tick is where its word is, unless a cell is drawn
    around it. In a table with values, the words of its lines that stand in no cell are put into one too: they
    are what the values belong to."""
    known = {table.id: table for table in tables if table.box and not _is_comb(table)}
    finders = {name: _cell_at(table) for name, table in known.items()}
    lines = [line for line, _ in row]
    in_text = _in_text(lines, known)
    letters: dict[str, list[dict]] = {}
    for line, chars in row:
        letters.setdefault(line.table_id or "", []).extend(chars)

    def table_at(x: float, y: float) -> str | None:
        return next((name for name, table in known.items() if _holds(table.box, x, y)), None)

    typed: dict[str, list[tuple[Line, Cell | None, dict | None]]] = {}
    for n, value in enumerate(lines):
        if value.source != SOURCE or value.id in in_text:
            continue
        x, y = _centre(value.box)
        name = table_at(x, y)
        if name is None and (name := table_at(value.box.x0 + 1, y)):
            x = value.box.x0 + 1
        cell, letter = finders[name]((x, y)) if name else None, None
        beside = _label(lines, n) if _is_box(value) else None
        if beside is not None and not (cell and cell.box and _holds(cell.box, x, y)):
            label, chars = row[beside]
            name, cell = label.table_id, finders[label.table_id]((x, y)) if label.table_id else None
            letter = chars[0 if beside > n else -1] if chars else None
        if name:
            value.role, value.table_id = "table", name
            typed.setdefault(name, []).append((value, cell, letter))
    for name, there in typed.items():
        cells = {id(cell): cell for cell in known[name].cells}
        homes, loose = _homes(known[name], finders[name], letters.get(name, []), page)
        beside: dict[int, list[Line]] = {}
        for value, cell, letter in there:
            if cell := homes.get(id(letter), cell):
                beside.setdefault(id(cell), []).append(value)
        for key in {**beside, **loose}:
            if key in beside or _letters("".join(char["text"] for char in loose[key])):
                cells[key].text = _filled(cells[key], beside.get(key, []), loose.get(key, []), page)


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
        box, said = field.box, _shown_otherwise(page, field)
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
                    flags=[flag.model_copy() for flag in said],
                )
            )
    if unread:
        flags.append(_not_read(unread))
    if not values:
        return lines
    characters = _Characters(page.chars, page.bbox[:2])
    # A page with too little text for a text layer keeps none of its lines.
    row = _woven(lines, values, flags, [characters.found(line) for line in found[: len(lines)]])
    lines = _numbered(row, number)
    into_cells(row, tables, characters)
    return lines


def drawing(page, dpi: int):
    """The page as pdfplumber draws it, without the fields whose values were read and without passwords; None for
    a page that has neither.

    pdfplumber draws the values of a form with the page. An engine would read them beside labels that the text
    layer has without them, and on a scan each value would be there twice. A password can be drawn in clear text."""
    fields = [field for field in _fields(page) if field.unread in ("", "password")]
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

    from .isolation import unless_short  # not above: it reads pages, and so imports this module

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
    except Exception as error:  # pypdf raises many kinds for a damaged file
        unless_short(error)
        return [_not_read(Counter({"in a damaged form": 1}))]
