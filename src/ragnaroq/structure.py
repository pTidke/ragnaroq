"""Light structure: scripts, headings, paragraphs, title. All of it is a proposal drawn
from layout, kept simple on purpose. It changes how text is grouped, never the text.
"""

import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache

from . import forms, furniture, headings
from .config import Config
from .decisions import UNREADABLE
from .model import Box, Document, Line, Page, Table

SCRIPTS = {"LATIN": "Latn", "DEVANAGARI": "Deva"}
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
    goes_on = headings.mark(document, aside=furniture.mark(document, config))
    for page in document.pages:
        heights = [line.box.bottom - line.box.top for line in page.lines if line.source != forms.SOURCE]
        height = statistics.median(heights) if heights else 0.0
        paragraph, previous = 0, None
        reach = white = 0.0  # how far down the text goes, and the widest white band since its last line
        heading = 0  # where the last line of a heading is
        for n, line in enumerate(page.lines):
            line.scripts = scripts_of(line.text)
            if furniture.marked(line):  # it cuts no paragraph: only the white space around it can
                line.paragraph = paragraph
                if previous and line.box.x0 < previous.box.x1 and previous.box.x0 < line.box.x1:
                    white, reach = max(white, line.box.top - reach), max(reach, line.box.bottom)
                continue
            if line.scripts and config.exclude_scripts and set(line.scripts) <= set(config.exclude_scripts):
                line.excluded = "script:" + "+".join(line.scripts)
            gap = max(white, line.box.top - reach) if previous else 0.0
            if line.id in goes_on:  # with what stands between the lines of the heading, such as dashes
                paragraph = page.lines[heading].paragraph
                for between in page.lines[heading:n]:
                    between.paragraph = paragraph
            elif previous and (
                line.role != previous.role
                or line.role == "heading"
                or line.table_id != previous.table_id
                or gap > 0.6 * height
                or (line.box.bottom < previous.box.top and not headings.runs_on(previous.text, line.text))
            ):
                paragraph += 1
            line.paragraph = paragraph
            heading = n if line.role == "heading" else heading
            previous, reach, white = line, line.box.bottom, 0.0
    join_tables(document)
    document.title = title(document)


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
    """Whether the columns of two tables stand under each other: each edge where it was or, without ruled lines, the
    words of each column. A cell is as wide as its words then, and they begin, end or are centred at one place."""
    a, b = _columns(one), _columns(other)
    if not a or a.keys() != b.keys():
        return False
    if _is_ruled(a) or _is_ruled(b):
        return all(abs(x - y) <= SAME_EDGE for x, y in zip(_edges(a), _edges(b), strict=True))
    pairs = zip(_places(a), _places(b), strict=True)
    return all(any(abs(x - y) <= SAME_EDGE for x, y in zip(p, q, strict=True)) for p, q in pairs)


def _columns(table: Table) -> dict[int, list[Box]]:
    """The boxes of the cells of each column, from left to right."""
    found: dict[int, list[Box]] = defaultdict(list)
    for cell in table.cells:
        if cell.box:
            found[cell.column].append(cell.box)
    return dict(sorted(found.items()))


def _edges(columns: dict[int, list[Box]]) -> list[float]:
    """Where each column begins, and where the last one ends. A cell may reach into the columns after its own."""
    starts = [min(box.x0 for box in boxes) for boxes in columns.values()]
    return [*starts, max(box.x1 for boxes in columns.values() for box in boxes)]


def _is_ruled(columns: dict[int, list[Box]]) -> bool:
    """Whether a cell ends where the next column begins. Without a line between them there is white space."""
    nexts = _edges(columns)[1:-1]
    return any(
        abs(box.x1 - x) < 1 for boxes, x in zip(columns.values(), nexts, strict=False) for box in boxes
    )


def _places(columns: dict[int, list[Box]]) -> list[tuple[float, ...]]:
    """Where the words of each column mostly begin and end, and where their middle mostly is. The first column has
    its left edge as well: it names the rows, and those that are parts of another are set in."""
    found = []
    for boxes in columns.values():
        sides = (
            [box.x0 for box in boxes],
            [box.x1 for box in boxes],
            [(box.x0 + box.x1) / 2 for box in boxes],
        )
        found.append(tuple(map(statistics.median, sides)))
    return [(*found[0], _edges(columns)[0]), *found[1:]]


def _cut_by_the_page(table: Table, end: float, rest: Table, top: float) -> bool:
    """Whether the first row of the rest had no room between a table and the end of its page, and the rest begins
    where text does. Otherwise somebody ended the page between two tables, and these can have the same columns:
    Word makes every table as wide as the text."""
    first = [cell.box for cell in rest.cells if cell.row == 0 and cell.box]
    second = [cell.box.top for cell in rest.cells if cell.row == 1 and cell.box]
    if not (table.box and rest.box and first):
        return False
    # to where the next row begins: without ruled lines a row is higher than its words
    row = min(second or [box.bottom for box in first]) - min(box.top for box in first)
    return rest.box.top <= top + NEAR_THE_TOP and end - table.box.bottom <= row + SAME_EDGE


def title(document: Document) -> str | None:
    """The first heading's text: all of its lines, in a PDF. Call it again after a decision that can change a
    line's text (a third reading can, and a person), since `apply` runs before the decision."""
    for page in document.pages:
        lines = (line for line in page.lines if line.excluded != UNREADABLE)
        first = next((line for line in lines if line.role == "heading"), None)
        if first and document.source.format == "pdf":
            whole = [n for n in page.lines if n.role == "heading" and n.paragraph == first.paragraph]
            return " ".join(line.text.strip() for line in whole)
        if first:
            return first.text.strip()
    return None


def levels(document: Document) -> None:
    """Give every heading line without a level one, at most 6. A PDF heading's level is the rank of its type size
    among those of the document's headings, largest first. One with a number, or that names a part, is as far below
    the first of them as `_depths` says, and a part at the top that only a word names is never lower than its size
    says. A heading with no font size, and a heading of any other format, is level 1. A level a reader already set
    is kept."""
    ranked: dict[float | None, int] = {}
    numbered: dict[tuple[int, int], int] = {}  # how deep each heading with a number is, by its paragraph
    named: set[tuple[int, int]] = set()  # and those of them that a word names, such as "PART I"
    top = 0
    if document.source.format == "pdf":
        lines = [line for line in document.lines() if line.role == "heading"]
        sizes = sorted({line.font_size for line in lines if line.font_size}, reverse=True)
        rank = 0
        for above, size in zip([None, *sizes], sizes, strict=False):
            rank += above is None or above - size > headings.SAME_SIZE
            ranked[size] = rank
        firsts = {(line.page, line.paragraph): line for line in reversed(lines)}
        numbered = _depths({place: firsts[place].text for place in sorted(firsts)})
        named = {place for place in numbered if not headings.depth(firsts[place].text)}
        if numbered:
            least = min(numbered.values())
            ranks = Counter(
                ranked.get(firsts[place].font_size, 1) for place, n in numbered.items() if n == least
            )
            top = max(1, min(ranks, key=lambda rank: (-ranks[rank], rank)) - (least - 1))
    for line in document.lines():
        if line.role == "heading" and line.level == 0:
            depth = numbered.get((line.page, line.paragraph))
            by_size = ranked.get(line.font_size, 1)
            line.level = min(top + depth - 1 if depth else by_size, 6)
            if depth == 1 and (line.page, line.paragraph) in named:
                line.level = min(line.level, by_size)


def _depths(texts: dict[tuple[int, int], str]) -> dict[tuple[int, int], int]:
    """How deep each heading is that has a number or names a part, from the texts of all in their order. An annex is
    always at the top. Of the other kinds (part, chapter, section, a bare number), the one that the document has
    fewer of stands above the one it has more of, or else the one that comes first. A heading stands below the kinds
    above its own that came before it in the text or in its annex, and is never less deep than its own number: "1.1"
    is below "1.". An annex on the first page, with no other part before it, is the label of the whole: "Exhibit
    10.1" above a contract. A few bare numbers stand above the named parts only where they hold some: one article
    may have a list of its own."""
    bare = {headings.bare_number(text) for text in texts.values()} - {None}
    kinds: dict[tuple[int, int], str] = {}
    for place, text in texts.items():
        number = headings.bare_number(text)
        if number is None or {number - 1, number + 1} & bare:
            kind = headings.part_of(text)
            if kind is not None:
                kinds[place] = kind
    counts = Counter(kinds.values())
    own = {place: max(1, headings.depth(texts[place])) for place in kinds}
    least = {kind: min(own[place] for place in kinds if kinds[place] == kind) for kind in counts}
    is_inside = not _holds_parts(texts, kinds)
    order = sorted(
        counts,
        key=lambda kind: (kind != headings.ANNEX, least[kind], kind == "" and is_inside, counts[kind]),
    )
    found, seen = {}, set()
    first = next(iter(texts), (0, 0))[0]
    for place, kind in kinds.items():
        if kind != headings.ANNEX:
            seen.add(kind)
        elif seen or place[0] > first:
            seen = {kind}
        above = sum(other in seen for other in order[: order.index(kind)])
        found[place] = own[place] + max(0, above + 1 - least[kind])
    return found


def _holds_parts(texts: dict[tuple[int, int], str], kinds: dict[tuple[int, int], str]) -> bool:
    """Whether a named part stands between two bare numbers that follow each other, such as "2." and "3."."""
    last, is_between = None, False
    for place, kind in kinds.items():
        if kind:
            is_between |= kind != headings.ANNEX
        # "ARTICLEIV" has the depth of a number and begins with none: it is no bare number, and no named part.
        elif headings.depth(texts[place]) == 1 and (digits := re.match(r"\d+", texts[place].strip())):
            number = int(digits[0])
            if is_between and last is not None and number == last + 1:
                return True
            last, is_between = number, False
    return False
