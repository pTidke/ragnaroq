"""Which lines of a PDF are headings, and how deep their numbers are.

A heading is told from the text by how it looks (larger, bold, italic, in capitals) or by its number, and by how it
stands: alone, above a text of its own. Lines that look alike and go on from one to the next are judged as one, so a
heading of two lines is one heading and a paragraph in bold is none.

What is in doubt is no heading: one that is missed stays in the text, but a wrong one cuts a section in two and gives
its second half a wrong name. Lengths are in points, and y grows downwards.
"""

import math
import re
import statistics
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from functools import cached_property
from itertools import accumulate, chain, groupby, islice, takewhile, zip_longest

from . import forms, furniture
from .model import Document, Line

LARGER = 1.15  # type at least so many times as large as the text's is larger
SMALLER = 0.9  # capitals in type smaller than this part of the text's are no heading
SAME_SIZE = 0.5  # type sizes at most this far apart are one size
SMALL_SHARE = 0.1  # at most this part of the letters of a page is set smaller than its text
# Who wrote an article is set in type at most this part of its title's, or in a look of its own.
FAR_SMALLER = 0.6
CHARACTERS = 120  # a line of a heading has at most so many
WORDS = 30  # and the whole heading so many
SHORT = 12  # one that only its slant or its number shows, or that ends like a sentence, has at most so many
APART = 0.3  # a gap is wider than the white between two lines of a paragraph by this part of a line's height
ROOM = 0.1  # a line has room for another word when this part of the column's width would still be free
MOST = 0.5  # a look that more than this share of the text has marks no heading ...
ENOUGH_LINES = 10  # ... in a document of at least so many lines
RUNNING = 4  # a line of running text has at least so many words
NEAR_LINES = 6  # so many lines above and below show how wide a column is
BESIDE = 4  # the text beside a mark starts at most so many lines above it
ENTRIES = 3  # a contents list or a list of parts has at least so many entries
ENTRY_SHARE = 1 / 3  # and in a contents list, at least this share of the lines are entries
ALIGNED = 2.0  # what ends or is centred at most this far apart is aligned
# Nothing limits the time of this step, so what is compared with more than its neighbours has a limit of its own.
FAR_LINES = 100  # so many lines above and below are looked at where the near ones do not show a column
QUOTES = 50  # and so many large texts of a page are looked for in its sentences

# The words that name a part of a document. In capitals at the start of a line, the first ones are enough.
NAMED = re.compile(r"(?:CHAPTER|PART|SCHEDULE|ANNEXURE|APPENDIX|SECTION)\b|SEC\.(?=\s*\d)")
_PART = (
    r"(?:(?:sub)?(?:title|chapter|part)|section|sec\.|article|schedule|annex(?:ure)?|appendix|exhibit|attachment)"
    r"(?:\s*\d{1,3}|\s+(?-i:[IVXLC]{1,6}|[ivxlc]{1,6}|[A-Z]))\b(?:[.–-]\d{1,3})*(?:\([a-z\d]{1,3}\))*"
)
_NAMED_PART = re.compile(_PART, re.IGNORECASE)
_PART_ALONE = re.compile(_PART + r"\W*|appendix|exhibit|attachment", re.IGNORECASE)
ANNEX = "annex"
_ANNEXES = {ANNEX, "annexure", "schedule", "appendix", "exhibit", "attachment"}
_SECTION = re.compile(
    r"(?:section|sec\.|article)\s*(?:\d{1,3}|[ivxlc]{1,6})((?:\.\d{1,3})*)\b", re.IGNORECASE
)
_NUMBER = re.compile(
    r"(?:(\d{1,3}(?:\.\d{1,3})+|\d{1,3}(?=\.))\.?|(\d{1,2}))\s++(?!CFR\b|U\.?S\.?C\b)(?=\W*+[^\W\d_])"
)
_ITEM_NUMBER = re.compile(r"\(?(?:\d{1,3}|[A-Za-z]|[ivxlcIVXLC]{1,5})[.)]\s|\.\d{1,3}\s")
_LIST_ITEM = re.compile(r"(?:[a-z]|[ivxlcdm]{1,6})[.)](?:\s|$)")  # "b) ", "ii. ": in lower case, but a start
_DATE = re.compile(
    r"(?:dated?:?\s+)?\d{1,2}(?:\.|st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    r"\.?,?\s+\d{2,4}\b",
    re.IGNORECASE,
)
_SIGNS = re.compile(r"(?:by|per|its|signed|signatures?)\s*:|/s/", re.IGNORECASE)
_TO_FILL_IN = re.compile(
    r"(?:signed\b|signatures?\b|(?:by|per|witness|name|title|date):)|/s/|.*__", re.IGNORECASE
)
_LABEL = re.compile(r":(?=\s|$)")
_ENTRY = re.compile(r"(?:[\s·…_]|(?<!\d)\.)(\d{1,4})$")  # with a letter before it; "4.50" is a price
_LETTER = re.compile(r"[^\W\d_]")
_CONTENTS = re.compile(r"(?:table\s+of\s+)?contents\W*", re.IGNORECASE)
_QUOTED = re.compile(r"[“„«\"'‘].*[”“»\"'’]\W?")
_BRACKETED = re.compile(r"\[.*\]")
_QUOTE_MARKS = " \"'“”„‘’«»…."
_DASHES = re.compile(r"[-–—=_]{3,}")
_BYLINE = re.compile(r"[Bb]y\s+(?=[A-Z])")
NOTE_MARKS = "⁰¹²³⁴⁵⁶⁷⁸⁹*†‡"  # those of the notes on a name
_RAISED = re.compile(f"[{NOTE_MARKS}]")
# What stands beside a paragraph in a picture, and names nothing: in English, then in German, French, Spanish,
# Italian, Portuguese and Dutch, where it is another word.
_MARKS = frozenset(
    """
    attention caution danger example hint important info information note notes tip tips warning
    achtung beispiel gefahr hinweis hinweise tipp tipps vorsicht warnung wichtig
    avertissement conseil conseils exemple remarque remarques
    advertencia atención consejo consejos ejemplo importante nota notas peligro precaución
    attenzione avvertenza esempio note pericolo suggerimento
    atenção aviso cuidado dica dicas exemplo perigo
    gevaar opmerking voorbeeld waarschuwing
    """.split()
)
# Words that join two parts of a title, and that end no heading.
_LINKS = frozenset(
    "among and as at between by for from in into of on or that the this to whereas with &".split()
)
_JOINS_NAMES = frozenset("and & de da del der di la van von zu bin al".split())
_CLOSING = "\"'”’»›)]} \u00a0\u202f⁰¹²³⁴⁵⁶⁷⁸⁹"  # what may follow the last mark of a sentence

LARGER_TYPE, BOLD, ITALIC, CAPITALS, PLAIN, TABLE = "larger", "bold", "italic", "capitals", "plain", "table"


def runs_on(before: str, after: str) -> bool:
    """Whether the text of a line goes on in another: no closing punctuation before (a comma and a dash do not
    close), and after it a start in lower case that is not the mark of a list."""
    return _end(before) not in tuple(".!?:;") and _starts_low(after)


def depth(text: str) -> int:
    """How deep the number of a heading is, and 0 when it has none: 1 for "3. Fees" and "SECTION 3. FEES", 2 for
    "3.2 Scope of work" and ".02 Scope of work"."""
    text = text.strip()
    if section := _SECTION.match(text):
        return 1 + section[1].count(".")
    if re.match(r"\.\d{1,3}\s", text):
        return 2
    number = _NUMBER.match(text)
    return (number[1] or number[2]).count(".") + 1 if number and not _DATE.match(text) else 0


def _name_of_part(text: str) -> str:
    """The word at the start of a heading, "chapter" of "CHAPTER 2 RATES", and nothing before a bare number."""
    return re.match(r"[^\W\d_]*", text.strip())[0].casefold()


def part_of(text: str) -> str | None:
    """The kind of part of a document that a heading begins: "chapter", ANNEX for all that stands behind the text,
    "" for one that has only a number, and None for one without."""
    text = text.strip()
    if not _NAMED_PART.match(text) and not _PART_ALONE.fullmatch(text):
        return "" if depth(text) else None
    name = _name_of_part(text)
    return ANNEX if name in _ANNEXES else {"sec": "section"}.get(name, name)


def _digits(text: str) -> str:
    """The number at the start of a heading: "3.2" of "3.2 Scope of work"."""
    number = _NUMBER.match(text.strip())
    return (number[1] or number[2]) if number else ""


def bare_number(text: str) -> int | None:
    """The number at the start of a heading that has no full stop after it: "30 Days in May" may just have one."""
    number = _NUMBER.match(text.strip())
    return int(number[2]) if number and number[2] else None


def _end(text: str) -> str:
    return text.rstrip().rstrip(_CLOSING)[-1:]


def _starts_low(text: str) -> bool:
    """Whether a text starts in lower case, as the middle of a sentence does and an item of a list may."""
    text = text.strip()
    if text.startswith("(cid:"):  # a sign that the font gives no letter for, mostly a bullet
        return False
    text = text.lstrip(_QUOTE_MARKS + "([")  # another mark, such as a bullet, starts an item
    return text[:1].islower() and not _LIST_ITEM.match(text)


def _in_capitals(text: str) -> bool:
    letters = [char for char in text if char.isalpha()]
    return len(letters) > 1 and all(char.isupper() for char in letters)


def _is_link(text: str) -> bool:
    """Whether it only joins what stands before and after it: "BY AND BETWEEN"."""
    words = [word.strip(".,:;").casefold() for word in text.split()]
    return bool(words) and all(word in _LINKS for word in words)


def _is_start(text: str) -> bool:
    """Whether a line has a number or a name of its own, and so starts a heading of its own."""
    text = text.strip()
    return bool(text[:1] == "§" or depth(text) or _ITEM_NUMBER.match(text) or _NAMED_PART.match(text))


def _height(line: Line) -> float:
    return line.box.bottom - line.box.top


def _is_below(line: Line, before: Line) -> bool:
    """Whether a line stands below the one before it: otherwise it starts a new column."""
    return line.box.top > before.box.top + APART * _height(before)


@dataclass(frozen=True)
class _Look:
    kind: str
    size: float
    bold: bool
    italic: bool

    def is_like(self, other: "_Look") -> bool:
        same = (self.kind, self.bold, self.italic) == (other.kind, other.bold, other.italic)
        return same and abs(self.size - other.size) <= SAME_SIZE


class _Alike:
    """What has been seen, by its look and by where it starts: `first` gives the first of it that is like another,
    as a list does that is asked from its start. A file may give every line a look of its own, and asking each of
    them for each takes the square of their number. Here a look is asked only for what is near it: a cell is twice
    as wide as what counts as alike, so what is alike is in the same cell or in the one beside it."""

    def __init__(self) -> None:
        self.cells: dict[tuple, list[tuple[int, _Look, float, object]]] = defaultdict(list)
        self.count = 0

    @staticmethod
    def _cell(look: _Look, x0: float) -> tuple[int, int] | None:
        if not (math.isfinite(look.size) and math.isfinite(x0)):
            return None  # it is like nothing, itself included
        return math.floor(look.size / (2 * SAME_SIZE)), math.floor(x0 / (2 * ALIGNED))

    def add(self, look: _Look, value: object, x0: float = 0.0) -> None:
        cell = self._cell(look, x0)
        if cell is not None:
            self.cells[look.kind, look.bold, look.italic, *cell].append((self.count, look, x0, value))
            self.count += 1

    def first(self, look: _Look, x0: float = 0.0):
        """What was added first of all that looks like this and starts at most `ALIGNED` from `x0`, or None."""
        cell = self._cell(look, x0)
        if cell is None:
            return None
        near = [
            one
            for size in range(cell[0] - 1, cell[0] + 2)
            for place in range(cell[1] - 1, cell[1] + 2)
            for one in self.cells.get((look.kind, look.bold, look.italic, size, place), ())
            if one[1].is_like(look) and abs(one[2] - x0) <= ALIGNED
        ]
        return min(near, key=lambda one: one[0])[3] if near else None


@dataclass(eq=False)
class _Block:
    """Lines that look alike and go on from one to the next. In the type of the text, one line."""

    lines: list[Line]
    look: _Look
    previous: "_Block | None"
    is_under: bool  # whether it stands below the block before it, in one column of text
    is_apart: bool  # whether a gap, a table or the top of the column is above it
    following: "_Block | None" = None
    is_heading: bool = False

    def add(self, lines: list[Line]) -> None:
        self.lines += lines
        self.__dict__.pop("text", None)

    @cached_property
    def text(self) -> str:
        return " ".join(line.text.strip() for line in self.lines)

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def end(self) -> str:
        return _end(self.lines[-1].text)

    @property
    def is_open(self) -> bool:
        """Whether its last word asks for more: "ADDENDUM TO"."""
        return _is_link(self.lines[-1].text.split()[-1])

    @property
    def before(self) -> "_Block | None":
        return self.previous if self.is_under else None

    @property
    def after(self) -> "_Block | None":
        return self.following if self.following and self.following.is_under else None


class _Marker:
    def __init__(self, document: Document, aside: Collection[str]):
        self.pages = [_without_underlines(page.lines, aside) for page in document.pages]
        self.entries = {id for page in document.pages for id in forms.entries(page.lines)}  # of a form
        body = _text([line for lines in self.pages for line in lines])
        sizes = [
            line.font_size for line in body if line.font_size for _ in range(max(1, len(line.text) // 20))
        ]
        self.size = statistics.median(sizes) if sizes else None  # of the text
        written = sum(len(line.text) for line in body)

        def marks(has_look: Callable[[Line], bool]) -> bool:
            most = sum(len(line.text) for line in body if has_look(line)) > MOST * written
            return not most or len(body) < ENOUGH_LINES

        self.bold_marks = marks(lambda line: line.bold)
        self.italic_marks = marks(lambda line: line.italic)
        self.capitals_mark = marks(lambda line: _in_capitals(line.text))
        pairs = [pair for lines in self.pages for pair in _pairs(lines)]
        gaps = (
            _within(pairs)
            or sorted(after.box.top - before.box.bottom for before, after in pairs)[: len(pairs) // 2]
        )
        self.white = _usual(gaps) if gaps else 0.0  # between two lines of a paragraph
        self.columns = {id: column for lines in self.pages for id, column in _columns(lines)}
        self.foot = _foot(self.pages)
        self.in_margin: set[str] = set()
        self.bylines: set[str] = set()

    def mark(self) -> set[str]:
        pages = [self._blocks(lines) for lines in self.pages]
        self.in_margin = _in_margin(pages)
        self.bylines = {id for blocks in pages for id in _bylines(blocks)}
        for lines, blocks in zip(self.pages, pages, strict=True):
            listed = _entries_of_contents(lines)
            for block in blocks:
                block.is_heading = block.lines[0].id not in listed and self._is_heading(block)
            _drop_quotes(blocks)
        _drop_repeated(pages)
        for blocks in pages:
            _join(blocks)
            _drop_lists(blocks)
        goes_on: set[str] = set()
        for block in (block for blocks in pages for block in blocks if block.is_heading):
            for line in block.lines:
                line.role = "heading"
            goes_on.update(line.id for line in block.lines[1:])
        return goes_on

    def _look(self, line: Line, text_size: float | None) -> _Look:
        """How a line looks on a page whose text is set in type of this size."""
        size = line.font_size or 0.0
        if line.role == "table" or line.id in self.entries:
            return _Look(TABLE if line.role == "table" else PLAIN, size, False, False)
        bold, italic = line.bold and self.bold_marks, line.italic and self.italic_marks
        if text_size and size >= LARGER * text_size:
            kind = LARGER_TYPE
        elif bold or italic:
            kind = BOLD if bold else ITALIC
        else:
            kind = CAPITALS if self.capitals_mark and _in_capitals(line.text) else PLAIN
        return _Look(kind, size, bold, italic)

    def _blocks(self, lines: list[Line]) -> list[_Block]:
        gaps = _within(_pairs(lines))
        white = _usual(gaps) if len(gaps) >= ENOUGH_LINES else self.white
        size = self._text_size(lines)
        blocks: list[_Block] = []
        for line in lines:
            look, previous = self._look(line, size), blocks[-1] if blocks else None
            above = previous.lines[-1] if previous else None
            is_under = bool(above) and "table" not in (above.role, line.role) and _is_below(line, above)
            gap = APART * min(_height(line), _height(above)) if is_under else 0.0
            is_apart = not is_under or line.box.top - above.box.bottom > white + gap
            if is_under and not is_apart and look.is_like(previous.look) and self._goes_on(previous, line):
                previous.add([line])
                continue
            blocks.append(_Block([line], look, previous, is_under, is_apart))
            if previous:
                previous.following = blocks[-1]
        return blocks

    def _text_size(self, lines: list[Line]) -> float | None:
        """The type size of a page's text: the document's, or its own where much of it is running text in larger
        type and hardly any is smaller, as the text of a book is beside the many small lines of its index. Where
        more is smaller, as the answers below questions in larger type, that is the text."""
        lines = [line for line in lines if line.font_size and line.role != "table"]
        sizes = [line.font_size for line in lines if _is_running(line.text)]
        if not self.size or len(sizes) < ENOUGH_LINES:
            return self.size
        size = statistics.median(sizes)
        smaller = sum(len(line.text) for line in lines if line.font_size < size - SAME_SIZE)
        is_text = smaller <= SMALL_SHARE * sum(len(line.text) for line in lines)
        return max(self.size, size) if is_text else self.size

    def _goes_on(self, block: _Block, line: Line) -> bool:
        """Whether a line that looks like the block right above it goes on with it."""
        above = block.lines[-1]
        if block.look.kind in (PLAIN, TABLE) or _is_start(line.text) or _end(above.text) in tuple(".!?:"):
            return False
        # Centred with blanks, it is so to the width of a character.
        off = abs(sum(_span(above)) - sum(_span(line))) / 2
        is_centred = off <= max(ALIGNED, _character(above))
        is_cut = _end(above.text) == "," or _starts_low(line.text) or not self._has_room(above, line)
        return block.look.kind == LARGER_TYPE or is_centred or block.is_open or is_cut

    def _has_room(self, line: Line, after: Line, spare: float = 0.0) -> bool:
        """Whether the first word of the next line would have had room at the end of this one, with a part of the
        column's width to spare. If not, the text goes on there for want of room. The next line shows how far the
        column goes, too."""
        left, right = self.columns[line.id]
        right = max(right, after.box.x1)
        word = len(after.text.split()[0]) + 1
        width = (after.box.x1 - after.box.x0) * word / max(word, len(after.text))
        return line.box.x1 + width <= right - spare * (right - left)

    def _is_byline(self, block: _Block) -> bool:
        """Whether it belongs to what stands above it: it says who wrote what the heading there names, or is a line
        in italics with white under it and none above it."""
        above, below = block.before, block.after
        if not above:
            return False
        if above.is_heading:
            is_smaller = block.look.kind == LARGER_TYPE and block.look.size < above.look.size
            return block.lines[0].id in self.bylines or (is_smaller and _are_authors(block.text))
        if block.look.kind != ITALIC or block.is_apart or _is_start(block.text):
            return False
        return not below or below.is_apart

    def _is_heading(self, block: _Block) -> bool:
        kind, text, end = block.look.kind, block.text, block.end
        if (
            kind == TABLE
            or block.lines[0].id in self.entries
            or furniture.marked(block.lines[0])
            or not any(char.isalpha() for char in text)
            or max(len(line.text) for line in block.lines) > CHARACTERS
            or block.words > WORDS
            or _BRACKETED.fullmatch(text)
            or _QUOTED.fullmatch(text)
            or _interrupts(block)
            or (_stands_beside(block) and block.lines[0].id not in self.in_margin)
            or self._is_byline(block)
        ):
            return False
        if kind == LARGER_TYPE:
            return end != "." or block.words <= SHORT
        if (
            _is_link(text)
            or _DATE.match(text)
            or _TO_FILL_IN.match(text)
            or len(_LABEL.findall(text)) > 1
            or (block.after and _SIGNS.match(block.after.text))
            or (block.words > SHORT and not block.following)
            or (block.before and not block.is_apart and runs_on(block.before.text, text))
        ):
            return False
        is_named = bool(NAMED.match(text))
        if is_named and kind in (PLAIN, CAPITALS):
            before = block.before
            return (
                block.is_apart or before.is_heading or before.words < RUNNING or before.end in tuple(".!?:;")
            )
        if end in tuple(",;-"):
            return False
        if end == ":" and not _in_capitals(text) and not (kind == BOLD and depth(text)):
            return False
        if (
            end == "."
            and not _NAMED_PART.match(text)
            and (kind == PLAIN or block.words > SHORT or not _is_start(text))
        ):
            return False
        if kind in (BOLD, CAPITALS) and self._is_name(block):
            return False
        return kind == BOLD or (_stands_alone(block) and self._is_marked(block))

    def _is_name(self, block: _Block) -> bool:
        """Whether it is the name of somebody: under the last line of a letter, a line to sign on or "write to:", or
        with one short line for the office below it, at the foot of the text or, of several people, under its title.
        Elsewhere such words above a short line are a heading: "Security Deposit" above "Two months of rent"."""
        names = _names(block.lines[0].text)
        if not names:
            return False
        above, office = block.before, block.after
        is_led_to = above and (above.end == "," or (above.is_open and above.end == ":"))
        if is_led_to or (above and (_SIGNS.match(above.text) or not above.text.strip("_ "))):
            # The text of a letter stands below its subject, which stands below "Dear Sir,".
            return not (office and _is_running(office.text))
        if any(len(word) > 2 and word.isupper() for name in names for word in name):
            return False
        if (
            not office
            or office.is_apart
            or office.look.kind not in (PLAIN, ITALIC)
            or office.words > 2 * RUNNING
        ):
            return False
        if office.end in tuple(".:") or (office.after and not office.after.is_apart):
            return False
        is_under_title = above and above.is_heading and above.look.kind == LARGER_TYPE
        return block.lines[0].id in self.foot or bool(is_under_title and len(names) > 1)

    def _is_marked(self, block: _Block) -> bool:
        """Whether a line in the text's own type is a heading by its capitals, its slant or its number."""
        kind, size, before, after = block.look.kind, block.look.size, block.before, block.after
        if after and after.lines[0].source == forms.SOURCE:  # what is typed there is an answer to it
            return False
        if after and not after.is_apart and not self._has_room(block.lines[-1], after.lines[0], ROOM):
            return False
        if kind == CAPITALS:
            longest = max(sum(char.isalpha() for char in word) for word in block.text.split())
            # Not "UK", "AND" or a postcode. "FEES" is one below "ARTICLE 1".
            is_name = before and _PART_ALONE.fullmatch(before.text)
            is_word = longest >= (4 if block.words > 1 or is_name else 5)
            return is_word and (not self.size or not size or size >= SMALLER * self.size)
        if not after or block.words > SHORT or _starts_low(block.text):
            return False
        if kind == ITALIC:
            return after.look.kind == PLAIN or _is_start(after.text)
        if after.look.kind != PLAIN or not depth(block.text):
            return False
        if _digits(after.text).startswith(_digits(block.text) + "."):  # "6 Fees" above "6.1 A fee is due ..."
            return True
        # In a list the next item follows at once, or the one before it was none either. Without a gap, a number that
        # has no full stop may be that of a house.
        is_item = depth(after.text) or (
            before and depth(before.text) and before.end != "." and not before.is_heading
        )
        return not is_item and (block.is_apart or bare_number(block.text) is None)


def _text(lines: list[Line]) -> list[Line]:
    """The lines that show how the text looks: those outside of tables. Where the tables hold most of what a document
    says, the headings above them may be all the rest. Its running text shows the look then or, without one, all of
    its lines do."""
    body = [line for line in lines if line.role != "table"]
    if sum(len(line.text) for line in body) >= (1 - MOST) * sum(len(line.text) for line in lines):
        return body
    return [line for line in body if not line.bold and _is_running(line.text)] or lines


def _is_read(line: Line, aside: Collection[str]) -> bool:
    """Whether a line counts here. A running header does not, but where it says "Contents", a list of contents is
    below it."""
    text = line.text.strip()
    is_aside = furniture.marked(line) or line.id in aside
    return bool(line.box and text) and (not is_aside or bool(_CONTENTS.fullmatch(text)))


def _without_underlines(lines: list[Line], aside: Collection[str]) -> list[Line]:
    """The lines that are read, without the dashes that underline the one above them."""
    read = [line for line in lines if _is_read(line, aside)]
    return read[:1] + [
        line
        for above, line in zip(read, read[1:], strict=False)
        if not _DASHES.fullmatch(line.text.strip()) or not _is_aligned(above, line)
    ]


def _is_aligned(above: Line, line: Line) -> bool:
    return max(abs(line.box.x0 - above.box.x0), abs(line.box.x1 - above.box.x1)) <= _character(above)


def _character(line: Line) -> float:
    """How wide a character of a line is."""
    return (line.box.x1 - line.box.x0) / len(line.text)


def _pairs(lines: list[Line]) -> list[tuple[Line, Line]]:
    """The lines of the text that follow each other in one column."""
    return [
        (before, line)
        for before, line in zip(lines, lines[1:], strict=False)
        if "table" not in (before.role, line.role) and _is_below(line, before)
    ]


def _within(pairs: list[tuple[Line, Line]]) -> list[float]:
    """The white between lines of one paragraph: a sentence goes on from the first to the second."""
    return [line.box.top - before.box.bottom for before, line in pairs if runs_on(before.text, line.text)]


def _usual(gaps: list[float]) -> float:
    """The white between two lines of a paragraph: the wider one, where a text with wide lines holds quotes with
    narrow ones."""
    return sorted(gaps)[len(gaps) * 2 // 3]


def _span(line: Line) -> tuple[float, float]:
    return line.box.x0, line.box.x1


def _columns(lines: list[Line]) -> Iterator[tuple[str, tuple[float, float]]]:
    """For each line, from where to where its column goes, as the lines near it show, or many more of the page's
    where it is wider than they are."""

    def spans(line: Line, others: list[Line]) -> tuple[float, float]:
        beside = [_span(one) for one in others if one.box.x0 <= line.box.x1 and line.box.x0 <= one.box.x1]
        # The second widest: a line that crosses two columns may stand near.
        return min(x0 for x0, _ in beside), sorted(x1 for _, x1 in beside)[-2:][0]

    for at, line in enumerate(lines):
        left, right = spans(line, lines[max(0, at - NEAR_LINES) : at + NEAR_LINES + 1])
        if right < line.box.x1 - ROOM * (line.box.x1 - left):
            left, right = spans(line, lines[max(0, at - FAR_LINES) : at + FAR_LINES + 1])
        yield line.id, (left, max(right, line.box.x1))


def _stands_alone(block: _Block) -> bool:
    """Whether the text before it is complete, and the text after it does not go on with it. A word that joins the
    names of parties, "and", asks for the one below it, and is no text that goes on with the one above it."""
    before, after = block.before, block.after
    if after and _starts_low(after.text) and not _is_link(after.text):
        return False
    if before and _is_link(before.text) and not before.look.is_like(block.look):
        return False
    return block.is_apart or block.before.is_heading or block.before.end in tuple(".!?")


def _interrupts(block: _Block) -> bool:
    """Whether a sentence of the text goes on past it: large words in the middle of a text are a quote from it."""
    before, after = block.previous, block.following
    if not before or not after or (before.look.kind, after.look.kind) != (PLAIN, PLAIN):
        return False
    return min(before.words, after.words) >= RUNNING and runs_on(before.text, after.text)


def _drop_quotes(blocks: list[_Block]) -> None:
    """Large words with which a sentence of the same page starts and goes on are a quote from it. A text that names
    a heading ("see Late payment of fees, below") does not start so. The text right below a heading may, but not
    below large words in italics: these are set in the middle of a text, just above the sentence they come from."""
    large = (
        one for one in blocks if one.is_heading and one.look.kind == LARGER_TYPE and one.words >= RUNNING
    )
    quotes = list(islice(large, QUOTES))
    plain = [block for block in blocks if block.look.kind == PLAIN] if quotes else []
    text = " ".join(block.text for block in plain)
    ends = accumulate(len(block.text) + 1 for block in plain)
    starts = dict(zip(map(id, plain), chain([0], ends), strict=False))
    for block in quotes:
        words = re.escape(block.text.strip(_QUOTE_MARKS)) + r"\s+(?=\S)"
        below = starts.get(id(block.after))
        is_above = below is not None and re.compile(words, re.IGNORECASE).match(text, below)
        if is_above and not block.look.italic:
            continue
        found = re.finditer(rf"(?:^|[.!?]\s+){words}", text, re.IGNORECASE)
        block.is_heading = not any(text[one.end()].islower() for one in found)


def _stands_beside(block: _Block) -> bool:
    """Whether it is a mark beside a paragraph, such as TIP in a picture: that text starts above its foot."""
    first, last, after = block.lines[0], block.lines[-1], block.following
    if not after or after.is_under or after.look.kind == TABLE:
        return False
    beside = after.lines[0]
    near = first.box.top - BESIDE * max(_height(last), _height(beside))
    return beside.box.x0 >= last.box.x1 and beside.box.top > near


def _in_margin(pages: list[list[_Block]]) -> set[str]:
    """The ids of the lines of headings in the margin, each beside the first line of its text: there are several,
    which look alike, start at one place and say different things. On a scan, without a type size, nothing tells
    them from the labels of a form."""
    found: list[list[_Block]] = []
    alike = _Alike()  # the groups of `found`, by the look and the place of the first of each
    for blocks in pages:
        for block in blocks:
            if not block.look.size or block.look.kind in (PLAIN, ITALIC, TABLE) or not _stands_beside(block):
                continue
            first, beside = block.lines[0].box, block.following.lines[0].box
            if first.top >= beside.bottom or beside.top >= first.bottom:
                continue
            others = alike.first(block.look, first.x0)
            if others is None:
                found.append(others := [])
                alike.add(block.look, others, first.x0)
            others.append(block)
    said = [[(block, block.text.casefold().strip(" .:!")) for block in others] for others in found]
    return {
        block.lines[0].id
        for others in said
        if 1 < len({text for _, text in others} - _MARKS) >= 0.8 * len(others)
        for block, text in others
        if text not in _MARKS
    }


def _bylines(blocks: list[_Block]) -> set[str]:
    """The ids of the lines of a page that may name the author of a text, "By Alex Marsh". None stands below a line of
    text, and nothing else has the look of such a line, or it stands under a title in far larger type: "By Post" and
    "By Mutual Agreement" are headings."""
    found: list[list[_Block]] = []
    alike, others = (
        _Alike(),
        _Alike(),
    )  # the groups of `found` by the look of their first, and the other looks
    for block in (block for block in blocks if block.look.kind not in (PLAIN, TABLE)):
        start = _BYLINE.match(block.text)
        is_one = start and _names(block.text[start.end() :])
        if is_one and not (block.before and block.before.look.kind == PLAIN):
            looks = alike.first(block.look)
            if looks is None:
                found.append(looks := [])
                alike.add(block.look, looks)
            looks.append(block)
        elif others.first(block.look) is None:
            others.add(block.look, block.look)

    def is_far_smaller(block: _Block) -> bool:
        size = block.before.look.size if block.before else None
        return bool(size and block.look.size) and block.look.size <= FAR_SMALLER * size

    return {
        block.lines[0].id
        for some in found
        for block in some
        if is_far_smaller(block) or others.first(some[0].look) is None
    }


def _are_authors(text: str) -> bool:
    """Whether it names several people, with the mark of a note after one that is not the last: "Alex Marsh¹, Kim
    Heron²". Without a mark it may be a heading: "Risk Management and Internal Control"."""
    return len(_names(text)) > 1 and bool(_RAISED.search(text.rstrip(NOTE_MARKS + " ,")))


def _names(text: str) -> list[list[str]]:
    """The names of people that a text consists of, each as its words, or none when it holds anything else."""
    names = [
        [word for word in name.split() if word.casefold() not in _JOINS_NAMES]
        for name in re.split(r"[,;]|\s(?:and|&)\s", _RAISED.sub("", text).strip())
    ]
    return (
        names
        if all(2 <= len(name) <= 3 and all(word[0].isupper() for word in name) for name in names)
        else []
    )


def _is_running(text: str) -> bool:
    """Whether a line is one of running text: longer than an office or an address, or the end of a sentence."""
    words = len(text.split())
    return words > 2 * RUNNING or (words >= RUNNING and _end(text) in tuple(".!?"))


def _foot(pages: list[list[Line]]) -> set[str]:
    """The ids of the last lines of the text that are no running text, where those who sign it stand: at the end of
    the document, and before a page that starts an annex."""
    found: set[str] = set()
    pages = [lines for lines in pages if lines]
    for lines, after in zip_longest(pages, pages[1:]):
        if after is None or part_of(after[0].text) == ANNEX:
            last = takewhile(lambda line: not _is_running(line.text), reversed(lines[-NEAR_LINES:]))
            found.update(line.id for line in last)
    return found


def _entries_of_contents(lines: list[Line]) -> set[str]:
    """The ids of the lines of each contents list, from the one under its title to its last entry."""
    found: set[str] = set()
    titles = [at for at, line in enumerate(lines) if _CONTENTS.fullmatch(line.text.strip())]
    done = 0
    for run in _numbered_runs(lines):
        if len(run) < ENTRIES or len(run) < ENTRY_SHARE * (run[-1] - run[0] + 1):
            continue
        if 2 * len({_ENTRY.sub("", lines[at].text.strip()) for at in run}) <= len(run):
            continue  # "Article 1", "Article 2": the number is a part of the name
        above = bisect_left(titles, run[0])
        first = titles[above - 1] + 1 if above else run[0]
        found.update(line.id for line in lines[max(first, done) : run[-1] + 1])
        done = run[-1] + 1
    return found


def _numbered_runs(lines: list[Line]) -> Iterator[list[int]]:
    """The places of the lines that end in a page number, in runs in which the numbers never go down and end at one
    place."""
    run: list[int] = []
    number = 0
    for at, line in enumerate(lines):
        text = line.text.strip()
        entry = _ENTRY.search(text)
        if not entry or not _LETTER.search(text, 0, entry.start()):
            continue
        if run and (int(entry[1]) < number or abs(line.box.x1 - lines[run[-1]].box.x1) > ALIGNED):
            yield run
            run = []
        run.append(at)
        number = int(entry[1])
    yield run


def _drop_repeated(pages: list[list[_Block]]) -> None:
    """The headings below a title such as "Contents" that stand again further on are the entries of the list."""

    def name(block: _Block) -> str:
        return "".join(char for char in block.text.casefold() if char.isalnum())

    headings = [
        block for blocks in pages for block in blocks if block.is_heading or _CONTENTS.fullmatch(block.text)
    ]
    last = {name(block): block for block in headings}
    at = 0
    while at < len(headings):
        first = at + 1
        if _CONTENTS.fullmatch(headings[at].text):
            entries = takewhile(
                lambda n: last[name(headings[n])] is not headings[n], range(first, len(headings))
            )
            at += len(entries := list(entries))
            if len(entries) >= ENTRIES:
                for n in entries:
                    headings[n].is_heading &= bool(_CONTENTS.fullmatch(headings[n].text))
        at += 1


def _join(blocks: list[_Block]) -> None:
    """Make one heading of a part and its name ("ARTICLE 1" above "FEES"), and of the lines of a title that a word
    such as "BETWEEN" joins. What then still asks for more is none."""
    joined, at = [], 0
    while at < len(blocks):
        block = blocks[at]
        at += 1
        joined.append(block)
        if not block.is_heading:
            continue
        while more := _more(block, blocks[at : at + 2]):
            for part in more:
                block.add(part.lines)
            at += len(more)
        block.is_heading = block.look.kind == LARGER_TYPE or not block.is_open
    blocks[:] = joined


def _more(block: _Block, following: list[_Block]) -> list[_Block]:
    """Which of the next two blocks go on with a heading."""
    if following and not _is_link(following[0].text):
        following = following[:1] if block.is_open or _PART_ALONE.fullmatch(block.text) else []
    if not following or not following[-1].is_heading or _is_start(following[-1].text):
        return []
    is_near = all(other.is_under and block.look.is_like(other.look) for other in following)
    return following if is_near and block.words + sum(other.words for other in following) <= WORDS else []


def _drop_lists(blocks: list[_Block]) -> None:
    """Numbered headings that follow each other with no text between them are a list of the parts. A part, its first
    chapter and its first section are none: one word names several entries of a list."""

    def part(block: _Block) -> int:
        """-1 for a chapter or a schedule, or how deep its number is."""
        if not block.is_heading or block.look.kind == LARGER_TYPE:
            return 0
        return -1 if _NAMED_PART.match(block.text) else depth(block.text)

    for kind, run in groupby(blocks, part):
        run = list(run)
        if kind and max(Counter(_name_of_part(block.text) for block in run).values()) >= ENTRIES:
            for block in run:
                block.is_heading = False


def mark(document: Document, aside: Collection[str] = ()) -> set[str]:
    """Give the headings of a PDF their role. The lines with the ids in `aside` are no part of its text. Returns
    the ids of the lines that go on with the heading in the line before them."""
    return _Marker(document, aside).mark()
