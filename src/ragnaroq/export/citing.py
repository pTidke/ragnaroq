"""Where a chunk came from: its anchors and its citation, built from the anchors of its lines.

Kept apart from `export.chunks` so that the chunking package (which needs `citation`) and `export.chunks`
(which needs the chunking package) do not import each other. `export.chunks` re-exports both."""

import re

from ..anchors import Anchor, MdAnchor, PdfAnchor, XlsxAnchor, cite
from ..model import Line

CELL = re.compile(r"([A-Z]+)(\d+)")


def anchor_json(anchor: Anchor) -> dict:
    return anchor.model_dump(mode="json", exclude_none=True)


def _number(letters: str) -> int:
    total = 0
    for letter in letters:
        total = total * 26 + ord(letter) - 64
    return total


def _letters(number: int) -> str:
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _bounding_range(group: list[Line]) -> XlsxAnchor | None:
    """The range covering a table's cells, or None when the lines are not all table cells of one sheet."""
    anchors = [line.anchor for line in group]
    if not group or not all(isinstance(a, XlsxAnchor) for a in anchors):
        return None
    if not all(line.table_id for line in group) or len({a.sheet for a in anchors}) != 1:
        return None
    cells = [(_number(m[1]), int(m[2])) for a in anchors for m in CELL.finditer(a.cell)]
    if not cells:
        return None
    columns, rows = [c[0] for c in cells], [c[1] for c in cells]
    first, last = (min(columns), min(rows)), (max(columns), max(rows))
    corner = [f"{_letters(column)}{row}" for column, row in (first, last)]
    return XlsxAnchor(sheet=anchors[0].sheet, cell=corner[0] if first == last else ":".join(corner))


def _groups(lines: list[Line]) -> list[list[Line]]:
    """Lines with an anchor, one list per part (page, sheet or slide), in order."""
    parts: dict[int, list[Line]] = {}
    for line in lines:
        if line.anchor is not None:
            parts.setdefault(line.page, []).append(line)
    return [parts[number] for number in sorted(parts)]


def _span(group: list[Line]) -> tuple[Anchor, Anchor]:
    bound = _bounding_range(group)
    return (bound, bound) if bound else (group[0].anchor, group[-1].anchor)


def _with_chars(anchor: dict, line: Line, chars: dict[str, tuple[int, int]]) -> dict:
    if line.id in chars:
        anchor["from_char"], anchor["to_char"] = chars[line.id]
    return anchor


def chunk_anchors(lines: list[Line], chars: dict[str, tuple[int, int]] | None = None) -> list[dict]:
    """Where a chunk came from, built from each line's anchor and never from a box.

    A PDF gives one anchor per page, with the box around that page's lines. An xlsx table gives one
    anchor, the range its cells cover. Anything else gives {"from", "to"} per part. `chars` names
    the lines the chunk holds only in part, with the `(from, to)` offsets into each one's text: a
    PDF page's anchor lists them under "chars"; a "from" or "to" anchor gets `from_char` and
    `to_char` when its line is one of them."""
    chars = chars or {}
    anchors: list[dict] = []
    for group in _groups(lines):
        first, last = _span(group)
        if isinstance(first, PdfAnchor):
            boxes = [line.anchor.box for line in group if isinstance(line.anchor, PdfAnchor)]
            anchor = {
                "page": first.page,
                "box": [
                    round(min(b[0] for b in boxes), 2),
                    round(min(b[1] for b in boxes), 2),
                    round(max(b[2] for b in boxes), 2),
                    round(max(b[3] for b in boxes), 2),
                ],
                "line_ids": [line.id for line in group],
            }
            partial = {line.id: list(chars[line.id]) for line in group if line.id in chars}
            if partial:
                anchor["chars"] = partial
            anchors.append(anchor)
        elif _bounding_range(group):
            anchors.append(anchor_json(first))
        else:
            anchors.append(
                {
                    "from": _with_chars(anchor_json(first), group[0], chars),
                    "to": _with_chars(anchor_json(last), group[-1], chars),
                }
            )
    return anchors


def citation(lines: list[Line]) -> str:
    """A short citation for the lines, as a chunk carries it."""
    groups = _groups(lines)
    if not groups:
        return ""
    first, last = _span(groups[0])[0], _span(groups[-1])[1]
    if isinstance(first, PdfAnchor):
        pages = sorted({line.page for group in groups for line in group})
        return f"p. {pages[0]}" if len(pages) == 1 else f"pp. {pages[0]}–{pages[-1]}"
    if isinstance(first, MdAnchor) and isinstance(last, MdAnchor):
        # A Markdown place is already a range of lines: one range, from the first line to the last. Not
        # anchors.cite, which the frozen 0.3 chunker (chunkeval/baseline.py) still uses as it was.
        start, end = first.lines[0], last.lines[1]
        return f"line {start}" if start == end else f"lines {start}–{end}"
    return cite(first) if first == last else f"{cite(first)}–{cite(last)}"
