"""The values typed into the fields of a PDF form.

They are not in the page's text: each belongs to an annotation, which a viewer draws over the page. `placed` makes
each a line at the rectangle of its field and puts it where a person reads it. For OCR the page is drawn without
those fields (`drawing`), so that no engine reads them a second time.
"""

import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import accumulate, pairwise
from math import inf

from .anchors import pdf_anchor
from .model import Box, Cell, Flag, Line, Table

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


def _place(value: Line) -> tuple[float, ...]:
    return value.box.x0, value.box.top, value.box.x1, value.box.bottom


def _rows(values: list[Line]) -> list[Line]:
    """Values that follow the same line, from top to bottom, and from left to right where they stand side by side."""
    rows: list[list[Line]] = []
    for value in sorted(values, key=lambda value: value.box.top):
        if rows and value.box.top < _middle(rows[-1][0].box):
            rows[-1].append(value)
        else:
            rows.append([value])
    return [value for row in rows for value in sorted(row, key=lambda value: value.box.x0)]


def woven(lines: list[Line], values: list[Line], number: int, flags: list[Flag]) -> list[Line]:
    """The lines of a page with the values of its form among them, each after the last line of its column that is
    read before it. All get the ids and the order of their places.

    A line is not divided at a field that stands between its words, since OCR reads such a line whole and could
    confirm neither part. All values at the height of such a line follow it, in their order, and a flag of the
    page says so."""
    columns = _columns([line.box for line in lines])
    after: dict[int, list[Line]] = {}  # by the number of lines before them
    for value in values:
        after.setdefault(_spot(columns, value), []).append(value)
    inside = 0
    for spot, held in sorted(after.items()):
        if not spot:
            continue
        line = lines[spot - 1].box
        within = [value for value in held if _level(line, value.box) and value.box.x0 < line.x1]
        if within:
            inside += len(
                {_place(value) for value in within if not value.table_id}
            )  # a cell is a place of its own
            before = after.get(spot - 1, [])
            after[spot - 1] = [value for value in before if not _level(line, value.box)]
            held[:0] = [value for value in before if _level(line, value.box)]
    if inside:
        flags.append(
            Flag(
                rule="form.inside-line",
                severity="review",
                message=f"{inside} form {'value stands' if inside == 1 else 'values stand'} between the words of a "
                "line. The line was not divided: the values follow it, from left to right.",
            )
        )
    found = _rows(after.get(0, []))
    for spot, line in enumerate(lines, 1):
        found += [line, *_rows(after.get(spot, []))]
    for order, line in enumerate(found):
        line.id, line.order = f"p{number}-l{order + 1}", order
    return found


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


def into_cells(values: list[Line], tables: list[Table]) -> None:
    """Put each value that stands in a table into its cell, after the words of the cell: a table is shown and cut
    by its cells. The row is the last one that begins above the middle of the field, the column the last one that
    begins to the left of it."""
    grids: dict[str, tuple] = {}
    for value in values:
        x, y = (value.box.x0 + value.box.x1) / 2, _middle(value.box)
        table = next((table for table in tables if table.box and _holds(table.box, x, y)), None)
        if table is None:
            continue
        rows, columns, cells = grids.get(table.id) or grids.setdefault(table.id, _grid(table))
        row, column = bisect_right(rows, (y, inf)) - 1, bisect_right(columns, (x, inf)) - 1
        cell = cells.get((rows[row][1], columns[column][1])) if row >= 0 and column >= 0 else None
        if cell is not None:
            cell.text = "\n".join(filter(None, (cell.text, value.text)))
            value.role, value.table_id = "table", table.id


# ---- the page and the document


def _counted(unread: Counter[str]) -> str:
    return ", ".join(f"{count} {why}" for why, count in sorted(unread.items()))


def _not_read(unread: Counter[str]) -> Flag:
    return Flag(
        rule="pdf.form-fields",
        severity="review",
        message=f"Form fields with a value that was not read: {_counted(unread)}.",
    )


def placed(lines: list[Line], page, number: int, tables: list[Table], flags: list[Flag]) -> list[Line]:
    """The lines of a pdfplumber page with the values of its form at their places. A value in a table goes into
    its cell too. `flags` gains what was not read."""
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
    into_cells(values, tables)
    return woven(lines, values, number, flags)


def drawing(page, dpi: int):
    """The page as pdfplumber draws it, without the fields whose values were read; None for a page that has none.

    pdfplumber draws the values of a form with the page. An engine would read them beside labels that the text
    layer has without them, and on a scan each value would be there twice."""
    places = [field.place for field in _fields(page) if not field.unread]
    if not places:
        return None
    import pypdfium2
    from pdfplumber.display import PageImage

    page.pdf.stream.seek(0)
    document = pypdfium2.PdfDocument(page.pdf.path or page.pdf.stream, password=page.pdf.password)
    try:
        shown = document[page.page_number - 1]
        for place in reversed(places):  # from the last: each one that goes moves those behind it
            pypdfium2.raw.FPDFPage_RemoveAnnot(shown, place)
        shown.close()
        document.init_forms()  # only now, so that it knows nothing of the fields that are gone
        drawn = (
            document[page.page_number - 1].render(scale=dpi / 72, prefer_bgrx=True).to_pil().convert("RGB")
        )
    finally:
        document.close()
    return PageImage(page, original=drawn, resolution=dpi).original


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
