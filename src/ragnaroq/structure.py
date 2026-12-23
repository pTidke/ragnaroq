"""Light structure: scripts, headings, paragraphs, title. All of it is a proposal drawn
from layout, kept simple on purpose. It changes how text is grouped, never the text.
"""

import re
import statistics
import unicodedata
from collections import defaultdict
from functools import lru_cache

from . import furniture
from .config import Config
from .model import Document, Line, Page, Table

HEADING_WORD = re.compile(r"^(CHAPTER|PART|SCHEDULE|ANNEXURE|APPENDIX|SECTION)\b")
SCRIPTS = {"LATIN": "Latn", "DEVANAGARI": "Deva"}
CLOSING = "\"'”’»›)]} \u00a0\u202f"  # what may follow the last mark of a sentence
# "b) ", "ii. ", "3. ": what begins an item of a list
ITEM = re.compile(r"(?:[a-z]|[ivx]{1,6})[.)](?:\s|$)|\d{1,2}[.)]\s", re.IGNORECASE)
SAME_EDGE = 3.0  # how many points the columns of a table may stand apart on two pages
NEAR_THE_TOP = 36.0  # and how far below where text begins one that goes on may
FAR_DOWN = 0.75  # the share of a page's height that text can fill, also in a paper without a full page


@lru_cache(maxsize=1 << 16)  # asked for every character of a document, several times
def script_of(ch: str) -> str | None:
    """The script of one character, named as `Line.scripts` names it; None for a character that has none."""
    if ch.isalpha() or unicodedata.category(ch).startswith("M"):
        name = unicodedata.name(ch, "").split(" ")[0]
        return SCRIPTS.get(name, name.title()[:4] or "Zzzz")
    return None


def scripts_of(text: str) -> list[str]:
    return sorted({script for ch in text if (script := script_of(ch))})


def dominant_script(text: str) -> str | None:
    """The script most of the text's characters are in (ties go to the later name); None when none has one."""
    counts: dict[str, int] = {}
    for ch in text:
        if script := script_of(ch):
            counts[script] = counts.get(script, 0) + 1
    return max(counts, key=lambda name: (counts[name], name)) if counts else None


def line_script(line) -> str | None:
    """The script of a line for cutting by script: the one it is in, or the one most of it is in when it
    carries two (a Hindi line with one English word is a Hindi line). None for a line with no letter."""
    if len(line.scripts) <= 1:
        return line.scripts[0] if line.scripts else None
    return dominant_script(line.text)


def same_script(line, other) -> bool:
    """Whether two lines are not in different scripts; a line with no letter goes with any other."""
    scripts = line_script(line), line_script(other)
    return None in scripts or scripts[0] == scripts[1]


def apply(document: Document, config: Config) -> None:
    furniture.mark(document, config)
    sizes = [
        line.font_size
        for line in document.lines()
        if line.font_size and line.role == "body" and not furniture.marked(line)
        for _ in range(max(1, len(line.text) // 20))
    ]
    body_size = statistics.median(sizes) if sizes else None
    for page in document.pages:
        heights = [line.box.bottom - line.box.top for line in page.lines]
        height = statistics.median(heights) if heights else 0.0
        paragraph, previous = 0, None
        reach = white = 0.0  # how far down the text goes, and the widest white band since its last line
        for line in page.lines:
            line.scripts = scripts_of(line.text)
            if furniture.marked(line):  # it cuts no paragraph: only the white space around it can
                line.paragraph = paragraph
                if previous and line.box.x0 < previous.box.x1 and previous.box.x0 < line.box.x1:
                    white, reach = max(white, line.box.top - reach), max(reach, line.box.bottom)
                continue
            if line.scripts and config.exclude_scripts and set(line.scripts) <= set(config.exclude_scripts):
                line.excluded = "script:" + "+".join(line.scripts)
            text = line.text.strip()
            if line.role == "body" and text and len(text) <= 120:
                larger = bool(body_size and line.font_size and line.font_size >= body_size * 1.15)
                bold_title = line.bold and not text.endswith((".", ",", ";", ":"))
                if larger or bold_title or HEADING_WORD.match(text):
                    line.role = "heading"
            gap = max(white, line.box.top - reach) if previous else 0.0
            if previous and (
                line.role != previous.role
                or line.role == "heading"
                or line.table_id != previous.table_id
                or gap > 0.6 * height
            ):
                paragraph += 1
            line.paragraph = paragraph
            previous, reach, white = line, line.box.bottom, 0.0
    join_tables(document)
    document.title = title(document)


def runs_on(before: str, after: str) -> bool:
    """Whether the text of a line goes on in the next one, over a page or a column: no closing punctuation before
    (a comma and a dash do not close), and after it a start in lower case that is not the mark of a list."""
    after = after.lstrip()
    closed = before.rstrip().rstrip(CLOSING)[-1:] in tuple(".!?:;")
    return not closed and after[:1].islower() and not ITEM.match(after)


def join_tables(document: Document) -> None:
    """Say in `Table.continues` which tables of a PDF go on one of the page before: the first thing on their page,
    after a table that was the last thing on its page, with the same columns, under the same header row again or
    where the page is what cut the rows."""
    if document.source.format != "pdf":
        return
    held: list[tuple[Page, list[Line]]] = []
    # where the text of each page begins and ends, by the size of the page
    reach: dict[tuple, list[tuple[float, float]]] = defaultdict(list)
    for page in document.pages:
        for table in page.tables:
            table.continues = None
        lines = [line for line in page.lines if line.text.strip() and not furniture.marked(line)]
        if lines:
            tops, ends = zip(*((line.box.top, line.box.bottom) for line in lines), strict=True)
            reach[page.width, page.height].append((min(tops), max(ends)))
        if lines or page.kind != "blank":
            held.append((page, lines))
    # the room for text on pages of a size: from where most of them begin to where a quarter of them reach
    room: dict[tuple, tuple[float, float]] = {}
    for (width, height), found in reach.items():
        tops, ends = zip(*found, strict=True)
        end = sorted(ends)[3 * len(ends) // 4]
        room[width, height] = statistics.median(tops), max(end, FAR_DOWN * (height or 0.0))
    # the table that is the last thing on the page before, and where the room of that page ends
    before: tuple[Table, float] | None = None
    for page, lines in held:
        tables = {table.id: table for table in page.tables}
        first, last = (tables.get(line.table_id) for line in (lines[0], lines[-1])) if lines else (None, None)
        top, end = room.get((page.width, page.height), (0.0, 0.0))
        if before and first and _same_columns(before[0], first):
            header = header_row(first)
            if (any(header) and header == header_row(before[0])) or _cut_by_the_page(*before, first, top):
                first.continues = before[0].id
        before = (last, end) if last else None


def header_row(table: Table) -> list[str]:
    """What the first row of a table says."""
    return [" ".join((cell.text or "").split()) for cell in table.cells if cell.row == 0]


def _same_columns(one: Table, other: Table) -> bool:
    a, b = _edges(one), _edges(other)
    return bool(a) and a.keys() == b.keys() and all(abs(a[k] - b[k]) <= SAME_EDGE for k in a)


def _edges(table: Table) -> dict[int, float]:
    """Where each column of a table begins and, as column -1, where the last one ends."""
    edges: dict[int, float] = {}
    for cell in table.cells:
        if cell.box:
            edges[cell.column] = min(cell.box.x0, edges.get(cell.column, cell.box.x0))
            edges[-1] = max(cell.box.x1, edges.get(-1, cell.box.x1))
    return edges


def _cut_by_the_page(table: Table, end: float, rest: Table, top: float) -> bool:
    """Whether the first row of the rest had no room between a table and the end of its page, and the rest begins
    where text does. Otherwise somebody ended the page between two tables, and these can have the same columns:
    Word makes every table as wide as the text."""
    rows = [cell.box.bottom - cell.box.top for cell in rest.cells if cell.row == 0 and cell.box]
    return bool(
        table.box
        and rest.box
        and rest.box.top <= top + NEAR_THE_TOP
        and end - table.box.bottom <= min(rows, default=0.0) + SAME_EDGE
    )


def title(document: Document) -> str | None:
    """The first heading's text. Call it again after a decision that can change a line's
    text (a third reading can), since `apply` runs before the decision."""
    return next((line.text.strip() for line in document.lines() if line.role == "heading"), None)


def levels(document: Document) -> None:
    """Give every heading line without a level one. A PDF heading's level is the rank of its font
    size among the document's heading sizes, largest first, capped at 6; a heading with no font size,
    and a heading of any other format, is level 1. A level a reader already set is kept."""
    ranked = {}
    if document.source.format == "pdf":
        sizes = sorted(
            {line.font_size for line in document.lines() if line.role == "heading" and line.font_size},
            reverse=True,
        )
        ranked = {size: min(rank, 6) for rank, size in enumerate(sizes, 1)}
    for line in document.lines():
        if line.role == "heading" and line.level == 0:
            line.level = ranked.get(line.font_size, 1)
