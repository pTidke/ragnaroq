"""Where the columns of a page are, so that each is read to its end before the next one starts, and where text
stands in the rows and columns of a table that has no ruled lines.

A page is looked at as pieces: runs of characters on one baseline with no wide gap in them. A gutter is an
upright band that no piece stands in. It divides the text beside it when both sides are running text, or when
one is and the other is a sidebar or a note in the margin. It also divides blocks that are no running text, such
as addresses, places to sign and lists, when something shows that their lines are no rows: they do not stand
level, both sides begin with the same numbers or labels, a list goes on from the one to the other, or both hold
tables with the same columns. A heading in the margin is read before the text beside it. What else stands side by
side (numbers and their items, labels and their values, a contents list and its page numbers) belongs together
and is read across.

All of this goes by places and counts, and gives the same answer every time. Lengths are in points, and y grows
downwards.
"""

import math
import re
import statistics
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

Box = tuple[float, float, float, float]  # x0, top, x1, bottom

# How the name of a font says bold: "Arial-BoldMT", "AvantGarde-Demi", "HelveticaLTStd-Blk".
BOLD = re.compile(r"bold|black|heavy|demi|[-,](?:bd|blk|hv)(?:cn)?(?:it|obl)?$", re.IGNORECASE)
_BULLETS = frozenset("•‣▪●◦∙–*")
_ITEM = re.compile(r"\(?(\d{1,3})[.)]?\s")  # the number of an item, and the white after it
# A day in numbers, which is no number of an item: "04.05.", "4/5/2026", "2026-05-04".
_DAY = re.compile(r"\d\d[./-]\d\d[./-](?:\d\d)?|\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d\d-\d\d")

GAP = 0.6  # a gap wider than this part of the type size ends a piece
BASELINE = 1.0  # characters whose feet are at most this far apart stand on one baseline
# A gutter is at least this wide beside at least so many lines. Justified journals set 12 points, and a line is
# easily a little longer than its column is wide.
NARROW = 8.0
GUTTERS = ((12.0, 3), (NARROW, 8))
TEXT_LINES, TEXT_WORDS = 4, 4  # running text: at least so many lines, with a median of so many words
TEXT_SHARE = 0.3  # and at least this share of its lines ends a sentence or goes on in the next line
CLOSING = frozenset(".!?:;।。")  # what ends a sentence
ASIDE_LINES = 3  # a sidebar has at least so many lines
SAME_START = 0.5  # two pieces that start at most this far apart start at one place
LEVEL = 1.0  # two lines whose feet are at most this far apart stand at one height
STEP = 0.5  # the feet of labels and their values differ by the same amount, give or take this much
STEP_SIZE = 0.35  # which is at most this part of the type size
TWINS = 2  # two blocks have at least so many lines that begin with the same number or label
# A label has at most so many words, a telephone number at least so many digits.
LABEL_WORDS, PHONE_DIGITS = 5, 6
LIST_LINES = 5  # a list set in columns has at least so many entries in each
MARGIN_LINES = 3  # the text beside a heading in the margin has at least so many lines, taken over all of them
HEAD_LINES = 3  # a heading at the foot of a column, with the lines under it, has at most so many
LARGER = 1.1  # a heading is set in type at least this many times as large as the text, or it is bold
SMALL_TYPE = 0.85  # a note in the margin is set in type at most this part of the text's
OTHER_TYPE = 0.6  # and what is set in type this much smaller is never part of the same line
# Lines side by side are rows when at least this share of them stand level, and this one are units of their own.
ROWS_LEVEL, ROWS_UNITS = 0.8, 0.9
ROW_COUNT = 3  # cells of several lines side by side are rows when there are at least so many
APART = 0.3  # white wider than the usual between two lines by this part of the type size divides them
MEASURES = 20  # how many widths of lines are looked at, the most common first
# A justified line is set in, and its white is wide, by at most this many type sizes.
INDENT, WIDEST = 3.0, 4.0
MARK_LINES, MARK_WORDS = 2, 2  # the words in a picture beside a paragraph are no more than this
MARK_GAP = 4.0  # and the white between them and the paragraph is at least so wide
RULE = 36.0  # a drawn line shorter than this divides nothing
GRID_ROWS, GRID_COLUMNS = 3, 3  # a table has at least so many
SPANNING_ROWS = 2  # at most so many rows one after the other have a label that spans columns
GRID_SHARE = 0.6  # and at least this share of its rows fills the same number of columns
GRID_ALIGNED = 0.6, 1.5  # this share of a column's cells starts, ends or is centred within so many points
SAME_ROW = 0.2  # the feet of a row's cells are at most this part of the type size apart
GRID_STEP = 2.5  # with at most this many times the type size of white between two rows
ROW_OVERLAP = 0.4  # rows that share more than this part of it are one line, whose parts stand at two heights
PROSE_WORDS = 12  # a column whose cells hold more words than this is running text
# How much work a page may be. An ordinary page needs less than a tenth of it. Pages are not chosen by us, and one
# made to have very many bands is read across, as every page was before.
WORK = 1_000_000


class _TooMuch(Exception):
    """The page needs more work than WORK allows."""


@dataclass(slots=True)
class Piece:
    x0: float
    top: float
    x1: float
    bottom: float
    size: float = 0.0
    words: int = 0  # 0 for a drawn line
    letters: int = 0
    first: str = ""  # its first and its last visible character
    last: str = ""
    chars: list[dict] = field(default_factory=list)
    table: bool = False  # a table, which nothing cuts through
    cells: list["Piece"] = field(default_factory=list)  # the pieces of a table without ruled lines


@dataclass(slots=True)
class Region:
    """A part of the page that is read to its end before the next one starts."""

    chars: list[dict]  # in the order of the page's
    pieces: list[Piece]


@dataclass(slots=True)
class Grid:
    """A table without ruled lines: the characters of each cell, none for an empty one."""

    rows: list[list[list[dict]]]


# ---- pieces and lines


def pieces(chars: Sequence[dict]) -> list[Piece]:
    """The pieces of the upright characters among `chars`. A space goes with the piece before it: it stays where it
    was, but never makes a gap narrower."""
    rows: list[list[dict]] = []
    foot = 0.0
    for char in sorted((c for c in chars if c["upright"]), key=lambda c: c["bottom"]):
        if not rows or char["bottom"] - foot > BASELINE:
            rows.append([])
            foot = char["bottom"]
        rows[-1].append(char)
    for row in rows:
        row.sort(key=lambda c: c["x0"])
    return _filled([list(_cut(row)) for row in rows])


def _filled(rows: list[list[Piece]]) -> list[Piece]:
    """The pieces of all rows, with the words of a justified line as one piece, however wide the white between them
    is. Such a line fills the width that other lines of its column have, and all of its white is the same. The
    lines of justified columns under a wide paragraph do so too, side by side: each fills a width of its own."""
    widths = Counter((round(p.x0), round(p.x1)) for row in rows for p in row if p.words >= TEXT_WORDS)
    common = [width for width, count in widths.most_common(MEASURES) if count > 1]
    found: list[Piece] = []
    for row in rows:
        for x0, x1 in common if len(row) > 2 else ():
            inside = [n for n, p in enumerate(row) if p.x0 >= x0 - LEVEL and p.x1 <= x1 + LEVEL]
            some = row[inside[0] : inside[-1] + 1] if len(inside) > 2 else []
            is_line = some and all(widths[round(p.x0), round(p.x1)] < 2 for p in some)
            if is_line and _fills(some, x0, x1):
                row = [*row[: inside[0]], _joined(some), *row[inside[-1] + 1 :]]
        found += row
    return found


def _fills(some: list[Piece], x0: float, x1: float) -> bool:
    """Whether pieces side by side are the words of a line justified between `x0` and `x1`."""
    size = some[0].size
    whites = [right.x0 - left.x1 for left, right in zip(some, some[1:], strict=False)]
    return (
        some[0].x0 <= x0 + INDENT * size
        and some[-1].x1 >= x1 - LEVEL
        and max(whites) <= min(whites) + LEVEL
        and max(whites) <= WIDEST * size
        and 2 * sum(piece.letters > 0 for piece in some) > len(some)
    )


def _joined(some: list[Piece]) -> Piece:
    """Pieces side by side as one."""
    return replace(
        some[0],
        top=min(p.top for p in some),
        x1=some[-1].x1,
        bottom=max(p.bottom for p in some),
        words=sum(p.words for p in some),
        letters=sum(p.letters for p in some),
        last=some[-1].last,
        chars=[char for p in some for char in p.chars],
    )


def _cut(row: list[dict]) -> Iterable[Piece]:
    """One baseline's characters, from left to right, as pieces."""
    waiting: list[dict] = []  # spaces before the first visible character
    seen: list[dict] = []
    held: list[dict] = []
    right = 0.0
    for char in row:
        if char["text"].isspace():
            (held if seen else waiting).append(char)
            continue
        if seen and char["x0"] - right > GAP * max(1.0, char["size"]):
            yield _piece(seen, held)
            seen, held = [], []
        right = max(right, char["x1"]) if seen else char["x1"]
        seen.append(char)
        held += [*waiting, char]
        waiting = []
    if seen:
        yield _piece(seen, held)


def _piece(seen: list[dict], held: list[dict]) -> Piece:
    """`seen` are its visible characters, `held` those and its spaces."""
    words, letters, right = 0, 0, float("-inf")
    for char in seen:
        words += char["x0"] - right > 0.15 * char["size"]
        letters += char["text"].isalpha()
        right = max(right, char["x1"])
    return Piece(
        x0=min(c["x0"] for c in seen),
        top=min(c["top"] for c in seen),
        x1=right,
        bottom=max(c["bottom"] for c in seen),
        size=statistics.median(c["size"] for c in seen),
        words=max(words, len(seen) // 6),  # Chinese and Japanese set no spaces between words
        letters=letters,
        first=seen[0]["text"],
        last=seen[-1]["text"],
        chars=held,
    )


def lines(found: Iterable[Piece]) -> list[list[Piece]]:
    """Pieces as lines, from the top: those that share more than half of the height of the smaller one."""
    rows: list[list[Piece]] = []
    top = bottom = 0.0
    for piece in sorted((p for p in found if p.words and not p.table), key=lambda p: (p.bottom, p.x0)):
        shared = min(bottom, piece.bottom) - max(top, piece.top)
        if rows and shared * 2 > min(bottom - top, piece.bottom - piece.top):
            rows[-1].append(piece)
            top, bottom = min(top, piece.top), max(bottom, piece.bottom)
        else:
            rows.append([piece])
            top, bottom = piece.top, piece.bottom
    for row in rows:
        row.sort(key=lambda p: p.x0)
    return rows


# ---- columns


Lines = list[list[Piece]]


class _Side:
    """The text on one side of a gutter."""

    def __init__(self, found: list[Piece]) -> None:
        self.lines = lines(found)
        self.tables = sum(piece.table for piece in found)
        # A line counts as long as its longest piece: the cells of a table side by side are no long line.
        self.longest = [max(line, key=lambda p: p.words) for line in self.lines]
        # Its type size, and whether most of its lines are not bold.
        self.usual: tuple[float, bool] | None = None

    @property
    def height(self) -> int:
        return len(self.lines) + TEXT_LINES * self.tables

    def size(self) -> float:
        return statistics.median(piece.size for piece in self.longest) if self.longest else 0.0

    def is_wide(self) -> bool:
        """Whether its lines are as long as those of a text."""
        return bool(self.longest) and statistics.median(p.words for p in self.longest) >= TEXT_WORDS

    def is_text(self) -> bool:
        """Whether it is running text: long lines, of which some end a sentence or go on in the next. Those of an
        address, of a place to sign or of a contents list do neither."""
        return len(self.lines) >= TEXT_LINES and self.is_wide() and self.runs_on()

    def runs_on(self) -> bool:
        """Whether some of its lines end a sentence or go on in the next."""
        after = [line[0].first for line in self.lines[1:]]
        like_text = sum(
            _goes_on(line[-1].last, first) or (line[-1].last in CLOSING and line[-1].words >= TEXT_WORDS)
            for line, first in zip(self.lines, [*after, ""], strict=True)
        )
        return like_text >= TEXT_SHARE * len(self.lines)

    def is_one_column(self) -> bool:
        return 2 * sum(len(line) == 1 for line in self.lines) >= len(self.lines)

    def has_words(self) -> bool:
        """Whether it is more than numbers: those of the lines, or of the items of a list."""
        return 2 * sum(any(p.letters >= 3 for p in line) for line in self.lines) >= len(self.lines) > 0

    def is_in_capitals(self) -> bool:
        """Whether it has no small letters, so that a capital says nothing of where a sentence starts."""
        letters = [c["text"] for line in self.lines for p in line for c in p.chars if c["text"].isalpha()]
        return 10 * sum(letter.islower() for letter in letters) < len(letters)

    def is_heading(self, line: list[Piece]) -> bool:
        """Whether a line is set like a heading of this side: in larger type, or in bold where the others are not."""
        if self.usual is None:
            self.usual = self.size(), 2 * sum(map(_is_bold, self.lines)) < len(self.lines)
        size, is_plain = self.usual
        return min(piece.size for piece in line) >= LARGER * size or (is_plain and _is_bold(line))

    def groups(self) -> list[Lines]:
        """Its lines, divided where the white between two of them is wider than usual. The usual white is that of the
        closer half. Where all of it is as wide as between columns, each line stands alone. A side of drawn lines
        or tables alone has no lines, and so no groups."""
        if not self.lines:
            return []
        size = self.size()
        whites = [_white(above, below) for above, below in zip(self.lines, self.lines[1:], strict=False)]
        usual = statistics.median(sorted(whites)[: (len(whites) + 1) // 2]) if whites else 0.0
        if usual >= GAP * size:
            usual = 0.0
        found = [self.lines[:1]]
        for white, line in zip(whites, self.lines[1:], strict=True):
            if white > usual + APART * size:
                found.append([])
            found[-1].append(line)
        return found

    def are_units(self, groups: list[Lines]) -> bool:
        """Whether nearly every group of lines ends a sentence, or something new begins after it."""
        capitals = self.is_in_capitals()
        ends = [
            above[-1][-1].last in CLOSING or not (capitals or _goes_on(above[-1][-1].last, below[0][0].first))
            for above, below in zip(groups, groups[1:], strict=False)
        ]
        return sum(ends) >= ROWS_UNITS * len(ends)


def _is_bold(line: list[Piece]) -> bool:
    return all(BOLD.search(c.get("fontname", "")) for p in line for c in p.chars if not c["text"].isspace())


def _goes_on(last: str, first: str) -> bool:
    """Whether a line that ends in `last` goes on in one that starts with `first`: a letter that is no capital.
    The letters of many scripts are neither capital nor small."""
    return last not in CLOSING and first.isalpha() and not first.isupper()


Band = tuple[float, float, float, float]  # x0, x1, top, bottom
Rank = tuple[int, int, int, float, bool]  # the last says that both sides are text
COLUMNS, ASIDE, MARK = 3, 2, 1
NONE: Rank = (0, 0, 0, 0.0, False)


class _Page:
    """The search for the gutters of one page, and the work it has taken."""

    def __init__(self) -> None:
        self.work = 0
        self.known: list[tuple[float, float]] = []  # the gutters between text columns, once they are found
        self.gutters: list[tuple[float, float]] = []

    def _spend(self, work: int) -> None:
        self.work += work
        if self.work > WORK:
            raise _TooMuch

    def _is_known(self, x0: float, x1: float) -> bool:
        return any(x0 < (a + b) / 2 < x1 for a, b in self.known)

    def _bands(self, found: list[Piece]) -> Iterable[Band]:
        """The upright bands that no piece stands in, each as tall as it can be. Every one worth looking at ends on
        the right where some piece starts."""
        by_top = sorted(found, key=lambda p: p.top)
        top, bottom = by_top[0].top, max(p.bottom for p in found)
        size = statistics.median([p.size for p in found if p.size] or [0.0])
        marks = [p.x1 for p in found if 0 < p.words <= MARK_WORDS and _is_other_size(p.size, size)]
        last = min(p.x0 for p in found)
        for x1 in sorted({p.x0 for p in found}):
            if x1 - last < SAME_START:
                continue
            last = x1
            before = -1
            by_mark = any(x1 - NARROW < right <= x1 - MARK_GAP for right in marks)
            for width in (GUTTERS[0][0], NARROW, *[MARK_GAP] * by_mark):
                self._spend(len(found))
                in_it = [p for p in by_top if p.x0 < x1 and p.x1 > x1 - width]
                if len(in_it) == before:
                    continue  # nothing stands only in the wider one: it has been looked at
                before = len(in_it)
                least = size if self._is_known(x1 - width, x1) else size * (TEXT_LINES - 1)
                reached = top
                for piece in in_it:
                    if piece.top - reached >= least:
                        yield x1 - width, x1, reached, piece.top
                    reached = max(reached, piece.bottom)
                if bottom - reached >= least:
                    yield x1 - width, x1, reached, bottom

    def split(self, found: list[Piece]) -> list[list[Piece]]:
        """The regions of `found` in the order in which they are read: what stands above the gutter, its left side,
        its right side and what stands below, each divided again in the same way."""
        parts: list[list[Piece]] = []
        waiting = [found]
        while waiting:
            part = waiting.pop()
            gutter, rank = self._gutter(part) if len(part) > 1 else (None, NONE)
            whole = self._whole_tables(part, [gutter[:2]] if gutter else self.known)
            if whole:
                waiting.append(whole)
            elif gutter:
                above, left, right, below = _divided(part, gutter)
                is_text = rank[-1]
                if rank[0] == COLUMNS:
                    if not is_text:
                        above, left, right, below = _without_rows(above, left, right, below)
                    above, right = _higher(above, left, right, is_text)
                    left, right, below = _foot(left, right, below)
                    left, below = _with_next(left, right, below, is_text)
                beside = _by_rows(left, right, _row_tops(_Side(left), _Side(right)))
                waiting += [group for group in reversed([above, *beside, below]) if group]
            elif any(piece.chars for piece in part):
                parts.append(part)
        return parts

    def _whole_tables(self, found: list[Piece], gutters: list[tuple[float, float]]) -> list[Piece]:
        """`found` with each table without ruled lines that stands across one of the gutters as one piece, or
        nothing when there is none. A table inside a column has the text of another column beside it."""
        merged: list[Piece] = []
        rows = _table_rows(found) if gutters else []
        for table in rows:
            cells = [piece for row in table for piece in row]
            for x0, x1 in gutters:
                left = [piece for piece in cells if piece.x1 <= x0 + LEVEL]
                right = [piece for piece in cells if piece.x0 >= x1 - LEVEL]
                sides = _Side(left), _Side(right)
                if min(len(side.lines) for side in sides) >= GRID_ROWS and not (
                    any(side.is_wide() and side.runs_on() for side in sides) or _are_alike(*sides)
                ):
                    merged.append(_table(cells))
                    break
        inside = {id(piece) for table in merged for piece in table.cells}
        return [*(piece for piece in found if id(piece) not in inside), *merged] if merged else []

    def _gutter(self, found: list[Piece]) -> tuple[Band | None, Rank]:
        """The band that divides the text best: columns before sidebars, and the one beside the most lines. And
        how well it does."""
        best, best_rank = None, NONE
        for band in self._bands(found):
            self._spend(len(found))
            _, left, right, _ = _divided(found, band)
            # No side has more lines than pieces.
            most = min(len(side) + TEXT_LINES * sum(p.table for p in side) for side in (left, right))
            if not most or (best_rank[0] == COLUMNS and most < best_rank[1]) or _ends_in_marks(left, right):
                continue
            x0, x1 = max(p.x1 for p in left), min(p.x0 for p in right)
            rank = _rank(_Side(left), _Side(right), x1 - x0, self._is_known(x0, x1))
            if rank > best_rank:
                best, best_rank = (x0, x1, *band[2:]), rank
        if best and best_rank[-1]:
            self.gutters.append(best[:2])
        return best, best_rank


def _by_headings(parts: list[list[Piece]]) -> list[list[Piece]]:
    """The regions of a page, with each heading in the margin as one of its own, before the text beside it."""
    places = {place for part in parts if (place := _margin(part))}
    found = []
    for part in parts:
        # Two places a hair apart have the same headings.
        margins = [_in_margin(lines(part), *place)[0] for place in sorted(places)]
        by_piece = {id(heading[0]): heading for margin in margins for heading in margin}
        # By one of two such places a line can go on a heading, and by the other begin one. It is of the first.
        headings, held = [], set()
        for heading in sorted(by_piece.values(), key=lambda heading: heading[0].top):
            own = [piece for piece in heading if id(piece) not in held]
            if own:
                headings.append(own)
                held.update(map(id, own))
        tops = [heading[0].top - LEVEL for heading in headings]
        texts: list[list[Piece]] = [[] for _ in range(len(tops) + 1)]
        for piece in part:
            if id(piece) not in held:
                texts[bisect_right(tops, (piece.top + piece.bottom) / 2)].append(piece)
        found += [texts[0], *(group for pair in zip(headings, texts[1:], strict=True) for group in pair)]
    return [part for part in found if any(piece.chars for piece in part)]


def _margin(part: list[Piece]) -> tuple[float, float] | None:
    """Where the headings in the left margin of a region start, and where the texts beside them do, as in many a
    curriculum vitae. Their texts have several lines, where the value beside a label has one, and nothing else
    stands in the margin."""
    rows = lines(part)
    places = Counter(
        (round(row[0].x0), round(row[1].x0)) for row in rows if len(row) > 1 and _is_title(row[0], row[1])
    )
    if not places or (most := places.most_common(1)[0])[1] < 2:
        return None
    headings, count = _in_margin(rows, *most[0])
    return most[0] if len(headings) > 1 and count >= MARGIN_LINES * len(headings) else None


def _in_margin(rows: Lines, x0: float, x1: float) -> tuple[list[list[Piece]], int]:
    """The headings that start at `x0`, each beside the first line of a text that starts at `x1`, and how many lines
    these texts have. Nothing when something else stands beside the texts."""
    headings: list[list[Piece]] = []
    count = seen = 0  # lines from the first heading on, and those of the texts beside the headings
    for row in rows:
        first = row[0]
        last = headings[-1][-1] if headings else None
        is_beside = len(row) > 1 and abs(row[1].x0 - x1) <= 1
        if last and abs(first.x0 - x0) <= 1 and first.x1 < x1 and _is_next_line(last, first):
            headings[-1].append(first)
            count, seen = count + is_beside, seen + is_beside
        elif is_beside and abs(first.x0 - x0) <= 1 and _is_title(first, row[1]):
            if seen < count:
                return [], 0
            headings.append([first])
            count, seen = count + 1, seen + 1
        elif headings:
            count, seen = count + 1, seen + (first.x0 >= x1 - 1 - LEVEL)
    return headings, seen


def _is_next_line(above: Piece, below: Piece) -> bool:
    """Whether two pieces look alike and have no more white between them than the lines of one heading have."""
    white = below.top - above.bottom
    return above.size == below.size and _is_bold([above]) == _is_bold([below]) and white <= GAP * above.size


def _is_title(piece: Piece, text: Piece) -> bool:
    """Whether a piece is set like a heading of the text beside it: in larger type, in bold or in capitals, where the
    text is not. The number of an item, the label of a value and a term that its definition goes on from are none."""
    if piece.words > LABEL_WORDS or piece.letters < 3 or _PAGE_NUMBER.fullmatch(_text([piece])):
        return False
    if not piece.last.isalnum() or _goes_on(piece.last, text.first):
        return False
    if piece.size >= LARGER * text.size or (_is_bold([piece]) and not _is_bold([text])):
        return True
    return piece.size > SMALL_TYPE * text.size and _is_upper(piece) and not _is_upper(text)


def _is_upper(piece: Piece) -> bool:
    return not any(char["text"].islower() for char in piece.chars)


def _table(cells: list[Piece]) -> Piece:
    """A table without ruled lines as one piece."""
    return Piece(
        min(p.x0 for p in cells),
        min(p.top for p in cells),
        max(p.x1 for p in cells),
        max(p.bottom for p in cells),
        words=1,
        chars=[char for piece in cells for char in piece.chars],
        table=True,
        cells=cells,
    )


def _divided(found: list[Piece], band: Band) -> tuple[list[Piece], ...]:
    """`found` as what stands above the band, on its left, on its right, and below it. Every piece is in one."""
    x0, x1, top, bottom = band
    above, left, right, below = [], [], [], []
    for piece in found:
        middle = (piece.top + piece.bottom) / 2
        if middle <= top:
            above.append(piece)
        elif middle >= bottom:
            below.append(piece)
        elif piece.x0 + piece.x1 < x0 + x1:
            left.append(piece)
        else:
            right.append(piece)
    return above, left, right, below


def _are_rows(left: _Side, right: _Side) -> bool:
    """Whether the lines of two sides are rows of two cells, such as a fault and its remedy: they stand level, one
    beside the other, and nearly every line of both is a unit of its own. Those of two columns of running text go on
    from one to the next."""
    if not all(
        _level(a.lines, b.lines) >= ROWS_LEVEL * len(a.lines) for a, b in ((left, right), (right, left))
    ):
        return False
    return _are_cells(left, [[line] for line in left.lines], right, [[line] for line in right.lines])


def _are_cells(left: _Side, one: list[Lines], right: _Side, other: list[Lines]) -> bool:
    """Whether the groups of lines of two sides can be cells beside each other: units, and no lists of which each
    item has a mark or a number."""
    if left.tables or right.tables or not (left.are_units(one) and right.are_units(other)):
        return False
    return any(
        sum(not group[0][0].first.isalpha() for group in groups) < ROWS_UNITS * len(groups)
        for groups in (one, other)
    )


def _level(some: Lines, others: Lines, near: float = LEVEL) -> int:
    """How many of the lines stand at the height of one of the others."""
    feet = [line[0].bottom for line in others]
    return sum(any(abs(line[0].bottom - foot) <= near for foot in feet) for line in some)


def _row_tops(left: _Side, right: _Side) -> list[float]:
    """Where the rows of a table begin whose cells have several lines, on both sides of a gutter: the same white
    divides both sides into units that stand level. None when the left side is read to its end first."""
    if not (left.lines and right.lines) or _are_twins(left, right):
        return []
    one, other = left.groups(), right.groups()
    # Paragraphs of the same length stand level in two columns of text too. After cells of two lengths only the
    # next row of a table does.
    if not len(one) == len(other) >= ROW_COUNT or [*map(len, one)] == [*map(len, other)]:
        return []
    firsts = [(a[0], b[0]) for a, b in zip(one, other, strict=True)]
    if any(abs(a[0].bottom - b[0].bottom) > LEVEL for a, b in firsts) or not _are_cells(
        left, one, right, other
    ):
        return []
    return [min(p.top for p in a + b) for a, b in firsts]


def _are_labels(small: _Side, large: _Side, on_left: bool) -> bool:
    """Whether `small` holds labels in small type, one line each, and most name a line of the text. They are read
    across with it, as those in the type of the text are. A label on the left stands beside a line that begins
    something, after a full stop or a gap, and one on the right beside a line that ends something. A note in the
    margin stands anywhere."""
    if small.size() > SMALL_TYPE * large.size() or not small.has_words():
        return False
    count = len(small.lines)
    if count < 2 or len(small.groups()) < count or not large.is_text():
        return False
    named = []
    for group in large.groups():
        ends = [line[-1].last in CLOSING for line in group[:-1]]
        whole = [True, *ends] if on_left else [*ends, True]
        named += [line for line, is_whole in zip(group, whole, strict=True) if is_whole]
    near = LEVEL + SAME_ROW * (large.size() - small.size())  # a foot is lower in larger type
    return 2 * _level(small.lines, named, near) > count


def _higher(
    above: list[Piece], left: list[Piece], right: list[Piece], is_text: bool
) -> tuple[list[Piece], list[Piece]]:
    """What stands above two blocks, and the right one, where the lines of the right side that end above the left
    side begins stand above both, such as the number of an exhibit in the corner over a title. Of a column of text
    this is only a line with much white under it, such as the title of a book over each page."""
    start = min(p.top for p in left)
    side = _Side(right)
    if is_text:
        alone = len(side.lines) > 1 and _white(*side.lines[:2]) > GRID_STEP * side.size()
        groups = [side.lines[:1]] if alone else []
    else:
        groups = side.groups()
    first = [
        piece
        for group in groups
        if max(p.bottom for line in group for p in line) <= start
        for line in group
        for piece in line
    ]
    held = set(map(id, first))
    return above + first, [p for p in right if id(p) not in held]


def _without_rows(
    above: list[Piece], left: list[Piece], right: list[Piece], below: list[Piece]
) -> tuple[list[Piece], list[Piece], list[Piece], list[Piece]]:
    """What stands above two blocks, the blocks and what stands below them, without the rows of labels and values
    that the same white runs through: the terms of a contract over the places to sign, or the number and the date of
    an invoice under its two addresses. They go with what stands above or below, and are looked at again. A list or a
    table that goes on from the left side to the right one has no such rows."""
    whole = _Side(left), _Side(right)
    if _goes_on_beside(*whole) or _are_alike(*whole):
        return above, left, right, below
    on_left = set(map(id, left))
    groups = _Side(left + right).groups()
    first, last = 0, len(groups)
    while first < last and _are_named_values(groups[first], on_left):
        first += 1
    while last > first and _are_named_values(groups[last - 1], on_left):
        last -= 1
    over, under = (
        {id(piece) for group in some for line in group for piece in line}
        for some in (groups[:first], groups[last:])
    )
    moved = over | under
    sides = [[p for p in side if id(p) not in moved] for side in (left, right)]
    if not all(sides):
        return above, left, right, below
    return (
        above + [p for p in left + right if id(p) in over],
        *sides,
        [p for p in left + right if id(p) in under] + below,
    )


def _are_named_values(group: Lines, on_left: set[int]) -> bool:
    """Whether a group of lines on both sides of a gutter are rows of labels and their values: each label ends in a
    colon and no value has a label of its own, or there are at least three of them without a digit. An address has
    one."""
    rows = [
        ([p for p in line if id(p) in on_left], [p for p in line if id(p) not in on_left]) for line in group
    ]
    if not all(label and value for label, value in rows):
        return False
    labels = [_text(label) for label, _ in rows]
    if all(label.endswith(":") for label in labels):
        return not any(_label(value).endswith(":") for _, value in rows)
    sides = [_Side([p for row in rows for p in row[n]]) for n in (0, 1)]
    return (
        len(rows) >= ROW_COUNT
        and all(len(label.split()) <= LABEL_WORDS for label in labels)
        and not any(char.isdigit() for label in labels for char in label)
        and not (_are_twins(*sides) or _goes_on_beside(*sides) or _are_alike(*sides))
    )


def _foot(
    left: list[Piece], right: list[Piece], below: list[Piece]
) -> tuple[list[Piece], list[Piece], list[Piece]]:
    """The two sides and what stands below both, where the line at the foot of a page goes below. It has much white
    above it. Its parts are the last lines of both sides, and stand level at the outer edges, where the note at the
    foot of a column does not. Or all of it stands at the left, lower than the right side ends."""
    sides = [_Side(found) for found in (left, right)]
    if below or min(len(side.lines) for side in sides) < 2:
        return left, right, below
    alone = [_white(*side.lines[-2:]) > GRID_STEP * side.size() for side in sides]
    last = [side.lines[-1] for side in sides]
    edge = min(line[0].x0 for line in sides[1].lines)
    if all(alone) and abs(last[0][0].bottom - last[1][0].bottom) <= LEVEL and last[1][0].x0 > edge + LEVEL:
        foot = {id(piece) for line in last for piece in line}
    elif alone[0] and min(p.top for p in last[0]) >= max(p.bottom for p in right):
        foot = {id(piece) for piece in last[0]}
    else:
        return left, right, below
    left, right, moved = (
        [p for p in found if (id(p) in foot) is wanted]
        for found, wanted in ((left, False), (right, False), (left + right, True))
    )
    return left, right, moved + below


def _with_next(
    left: list[Piece], right: list[Piece], below: list[Piece], is_text: bool
) -> tuple[list[Piece], list[Piece]]:
    """The left side and what stands below both, where a heading at the foot of the left side, under the end of the
    right one, goes with what stands below: nobody leaves a heading at the foot of a column. With lines of text under
    it the right side goes on from there. So does all that has much more white above it than there is in a block,
    such as the greeting under the addresses of a letter."""
    if not (right and below):
        return left, below
    side = _Side(left)
    end, start = max(p.bottom for p in right), min(p.top for p in below)
    if not is_text:
        widest = GRID_STEP * side.size()
        for n, (one, other) in enumerate(zip(side.lines, side.lines[1:], strict=False), start=1):
            white = _white(one, other)
            if min(p.top for p in other) >= end and white > 1.5 * widest:
                rest = {id(piece) for line in side.lines[n:] for piece in line}
                return [p for p in left if id(p) not in rest], [p for p in left if id(p) in rest] + below
            widest = max(widest, white)
    groups = side.groups()
    moved: set[int] = set()
    while len(groups) > 1:
        last = [piece for line in groups[-1] for piece in line]
        top, bottom = min(p.top for p in last), max(p.bottom for p in last)
        if (
            len(groups[-1]) > HEAD_LINES
            or top < end
            or start - bottom > GRID_STEP * side.size()
            or not all(map(side.is_heading, groups[-1][: None if is_text else 1]))
        ):
            break
        moved.update(map(id, last))
        start = top
        groups.pop()
    if not moved:
        return left, below
    return [p for p in left if id(p) not in moved], [p for p in left if id(p) in moved] + below


def _ends_in_marks(left: list[Piece], right: list[Piece]) -> bool:
    """Whether the left side ends in the numbers of the items on the right side: the gutter is on their left."""
    marks = [p for p in left if p.words and not p.letters and _ITEM.fullmatch(_text([p]) + " ")]
    others = [p.x1 for p in left if p.words and p.letters]
    if len(marks) < 2 or not others:
        return False
    beside = [p for p in marks if p.x0 >= max(others) + MARK_GAP]
    if len(beside) < 2:
        return False
    numbers = [int(_ITEM.match(_text([p]) + " ")[1]) for p in sorted(beside, key=lambda p: p.bottom)]
    return all(b == a + 1 for a, b in zip(numbers, numbers[1:], strict=False)) and all(
        any(abs(p.bottom - other.bottom) <= STEP_SIZE * other.size for other in right if other.words)
        for p in beside
    )


def _by_rows(left: list[Piece], right: list[Piece], tops: list[float]) -> list[list[Piece]]:
    """What stands on the two sides of a gutter in the order in which it is read: the left side and then the right
    one, or row by row where rows begin at `tops`."""
    cells: list[list[Piece]] = [[] for _ in range(2 * max(1, len(tops)))]
    for side, found in enumerate((left, right)):
        for piece in found:
            row = sum(top <= (piece.top + piece.bottom) / 2 for top in tops[1:])
            cells[2 * row + side].append(piece)
    return cells


def _rank(left: _Side, right: _Side, width: float, known: bool) -> Rank:
    """How well a band of this width divides the text: NONE when it does not. `known` says that a gutter in the
    same place divides columns elsewhere on the page: a few lines are enough then."""
    count = min(left.height, right.height)
    score = count, left.height + right.height, width
    if known and left.is_wide() and right.is_wide():
        return COLUMNS, *score, True
    gutter = any(width >= least and count >= many for least, many in GUTTERS)
    texts = [left.is_text(), right.is_text()]
    only_table = any(side.tables and not side.lines for side in (left, right))
    if all(texts) and _are_rows(left, right):
        return NONE
    if gutter and (all(texts) or (any(texts) and only_table)):
        return COLUMNS, *score, True
    if _are_labels(left, right, True) or _are_labels(right, left, False):
        return NONE
    if _is_aside(left, right, texts[1], gutter) or _is_aside(right, left, texts[0], gutter):
        return ASIDE, *score, False
    if gutter and _is_other_type(left, right):
        return ASIDE, *score, False
    if _are_blocks(left, right, width, gutter):
        return COLUMNS, *score, False
    return (MARK, *score, False) if _is_mark(left, right) else NONE


def _are_blocks(left: _Side, right: _Side, width: float, gutter: bool) -> bool:
    """Whether the two sides are blocks of their own though they are no running text: addresses, places to sign,
    the parts of a list or of an index. Their lines are no rows."""
    if not (left.has_words() and right.has_words()):
        return False
    if gutter and (_are_twins(left, right) or _goes_on_beside(left, right) or _are_alike(left, right)):
        return True
    count = min(len(left.lines), len(right.lines))
    if width < GUTTERS[0][0] and not gutter or count < 2 or not _are_beside(left, right):
        return False
    size = min(left.size(), right.size())
    for side, other in ((left, right), (right, left)):
        rest = side.lines[1:]
        if _is_other_size(side.lines[0][0].size, other.size()) and _level(
            rest, other.lines
        ) < ROWS_LEVEL * max(2, len(rest)):
            return True  # the name at the head of a letter, with the address beside it
    for steps in (_steps(left, right, "bottom"), _steps(left, right, "top")):
        usual = statistics.median(steps)
        if abs(usual) <= STEP_SIZE * size and sum(
            abs(step - usual) <= STEP for step in steps
        ) >= ROWS_LEVEL * len(steps):
            return False  # labels and their values, whose feet differ a little, or whose tops do
    level = sum(abs(step) <= LEVEL for step in _steps(left, right, "bottom"))
    return (level * 2 < count if gutter else level == 0) and not _are_centred(left, right)


def _are_beside(left: _Side, right: _Side) -> bool:
    """Whether the two sides stand beside each other. A block that stands above or below the other one, or in the
    white between two of its lines, does not."""
    shares = []
    for side, other in ((left, right), (right, left)):
        top, bottom = other.lines[0][0].top - LEVEL, other.lines[-1][0].bottom + LEVEL
        beside = sum(line[0].bottom > top and line[0].top < bottom for line in side.lines)
        if beside < 2:
            return False
        shares.append(beside / len(side.lines))
    return max(shares) > 0.5


def _steps(left: _Side, right: _Side, edge: str) -> list[float]:
    """How much lower the nearest line of the other side stands, for each line of the side that has fewer. What
    counts is the "top" or the "bottom" of the piece that stands next to the gutter."""
    one = [getattr(line[-1], edge) for line in left.lines]
    other = [getattr(line[0], edge) for line in right.lines]
    if len(one) > len(other):
        one, other = other, one
    other.sort()
    return [_nearest(other, foot) for foot in one]


def _nearest(feet: list[float], foot: float) -> float:
    """How much lower the nearest one of the sorted `feet` is."""
    at = bisect_left(feet, foot)
    return min((other - foot for other in feet[max(0, at - 1) : at + 1]), key=abs)


def _are_centred(left: _Side, right: _Side) -> bool:
    """Whether the groups of lines on both sides are cells that stand in the middle of their row."""
    one, other = (
        [(group[0][0].top + group[-1][0].bottom) / 2 for group in side.groups()] for side in (left, right)
    )
    return len(one) == len(other) > 1 and all(
        abs(a - b) <= 2 * LEVEL for a, b in zip(one, other, strict=True)
    )


def _are_twins(left: _Side, right: _Side) -> bool:
    """Whether lines that stand level begin with the same number, label or bullet on both sides, as those of two
    places to sign or of a text and its translation do, or both sides begin with a label that has its value below
    it: "Sold to:", "Ship to:". The cells of a row do neither."""
    for one, other in ((left.lines, right.lines), (right.lines, left.lines)):
        beside = (line for line in other if abs(line[0].bottom - one[0][0].bottom) <= LEVEL)
        if _is_label(one[0]) and _is_label(next(beside, [])):
            return True
    # What begins with the same number and says the same is a date or a sum, and stands twice in one row.
    feet: dict[str, list[float]] = {}
    same: dict[str, list[float]] = {}
    for line in right.lines:
        feet.setdefault(_label(line), []).append(line[0].bottom)
        same.setdefault(_text(line[:1]), []).append(line[0].bottom)
    for found in (*feet.values(), *same.values()):
        found.sort()
    count = 0
    for line in left.lines:
        label, text, foot = _label(line), _text(line[:1]), line[0].bottom
        if not label or label not in feet or abs(_nearest(feet[label], foot)) > LEVEL:
            continue
        is_twice = (
            label[0].isdigit() and " " in text and abs(_nearest(same.get(text, [math.inf]), foot)) <= LEVEL
        )
        count += not is_twice
    return count >= TWINS


def _is_label(line: list[Piece]) -> bool:
    """Whether a line is a label that has nothing beside it."""
    text = _text(line)
    return len(line) == 1 and text.endswith(":") and len(text.split()) <= LABEL_WORDS


def _label(line: list[Piece]) -> str:
    """What says of which kind a line is: the bullet or the number before its text ("2.1"), the first word of its
    label ("Name:", "If to the owner:"), or that it is a telephone number or an address for mail. Nothing for any
    other line."""
    text = _text(line[:1])
    words = text.casefold().split()
    if not words:
        return ""
    before, colon, _ = text.partition(":")
    if colon and len(before.split()) <= LABEL_WORDS:
        return words[0].rstrip(":") + ":"
    if "@" in text:
        return "@"
    digits = sum(char.isdigit() for char in text)
    if digits >= PHONE_DIGITS and digits * 2 > len(text) and not any(char.isalpha() for char in text):
        return "0"
    is_mark = (
        words[0] in _BULLETS or any(char.isdigit() for char in words[0]) and not _DAY.fullmatch(words[0])
    )
    return words[0] if is_mark and (len(words) > 1 or len(line) > 1) else ""


def _goes_on_beside(left: _Side, right: _Side) -> bool:
    """Whether a list goes on from the foot of the left side to the head of the right one: in the order of the
    alphabet, or of its numbers."""
    numbers = [_item_numbers(side) for side in (left, right)]
    if all(len(found) >= 2 for found in numbers) and numbers[1][0] == numbers[0][-1] + 1:
        return True
    entries = [_entries(side) for side in (left, right)]
    if min(map(len, entries)) < LIST_LINES or not entries[0][-1][:1] <= entries[1][0][:1]:
        return False
    return all(_is_sorted(found) for found in entries)


def _are_alike(left: _Side, right: _Side) -> bool:
    """Whether both sides hold tables with the same columns, as the pages of a catalogue do: the same words stand
    over them, if any, and the same kind of numbers in them. One table goes from one side to the other with other
    columns. When all columns are as far apart as the two sides are, nobody can say."""
    shapes, heads = [], []
    for side in (left, right):
        counts = Counter(len(line) for line in side.lines if len(line) > 1)
        usual, times = max(counts.items(), key=lambda item: (item[1], item[0]), default=(0, 0))
        if times < GRID_ROWS:
            return False
        rows = [line for line in side.lines if len(line) == usual]
        columns = [
            (
                statistics.median(p.x0 for p in cells),
                statistics.median(p.x1 for p in cells),
                _form(cells),
            )
            for cells in zip(*rows, strict=True)
        ]
        shapes.append(columns)
        texts = [_text([piece]) for piece in rows[0]]
        is_head = any(form for *_, form in columns) and not any(c.isdigit() for text in texts for c in text)
        heads.append(texts if is_head else [])
    one, other = shapes
    if all(heads) and heads[0] != heads[1]:
        return False
    if len(one) != len(other) or (len(one) == 2 and bool(one[0][2]) == bool(one[1][2])):
        return False
    shift = other[0][0] - one[0][0]
    if any(
        a[2] != b[2] or min(abs(b[k] - a[k] - shift) for k in (0, 1)) > LEVEL
        for a, b in zip(one, other, strict=True)
    ):
        return False
    steps = [b[0] - a[0] for a, b in zip([*one, *other], [*one[1:], *other], strict=False)]
    return max(steps) - min(steps) > SAME_ROW * max(steps)


def _form(cells: Sequence[Piece]) -> str:
    """What stands in a column: nothing for words, and otherwise how most of its numbers are written, "0.0"."""
    if 2 * sum(piece.letters > 0 for piece in cells) > len(cells):
        return ""
    forms = Counter(re.sub(r"\d+(?:,\d{3})*", "0", _text([piece])) for piece in cells if not piece.letters)
    return max(forms, key=lambda form: (forms[form], form))


def _item_numbers(side: _Side) -> list[int]:
    """The numbers of the items on a side when each is one more than the last, and nothing otherwise."""
    found = [
        int(match[1])
        for line in side.lines
        if (match := _ITEM.match(_text(line[:1]) + " " * (len(line) > 1)))
        and any(piece.letters for piece in line)
    ]
    return found if all(b == a + 1 for a, b in zip(found, found[1:], strict=False)) else []


def _entries(side: _Side) -> list[str]:
    """The lines of a side that start at its left edge, as the entries of a list do and their parts do not."""
    edge = min(line[0].x0 for line in side.lines)
    starts = [_text(line[:1]).casefold() for line in side.lines if line[0].x0 <= edge + LEVEL]
    return [text for text in starts if text[:1].isalpha()]


def _is_sorted(entries: list[str]) -> bool:
    """Whether a list is in the order of the alphabet, and does not only repeat a few words."""
    letters = [entry[0] for entry in entries]
    rising = sum(a <= b for a, b in zip(entries, entries[1:], strict=False))
    return (
        letters == sorted(letters) and rising >= ROWS_UNITS * (len(entries) - 1) and letters[0] < letters[-1]
    )


def _is_aside(small: _Side, large: _Side, is_text: bool, gutter: bool) -> bool:
    """Whether `small` is a text of its own beside `large`. `is_text` says whether `large` is running text, and
    `gutter` whether the white between them is as wide as between columns."""
    if not (small.is_one_column() and small.has_words()):
        return False
    if is_text and large.is_one_column():
        if small.size() <= SMALL_TYPE * large.size():
            return True  # a note in the margin, of any number of lines
        if gutter and len(small.lines) >= ASIDE_LINES:
            # The parts of one line stand at one height, and what belongs to a line of a text stands where something
            # begins or ends in it.
            named = []
            for group in large.groups():
                goes_on = [
                    _goes_on(above[-1].last, below[0].first)
                    for above, below in zip(group, group[1:], strict=False)
                ]
                inside = zip([False, *goes_on], [*goes_on, False], strict=True)
                named += [line for line, both in zip(group, inside, strict=True) if not all(both)]
            return _level(small.lines, named) * 2 < len(small.lines) and not _are_centred(small, large)
    return False


def _is_other_size(one: float, other: float) -> bool:
    """Whether one type is much larger than the other."""
    small, large = sorted((one, other))
    return 0 < small <= OTHER_TYPE * large


def _is_other_type(left: _Side, right: _Side) -> bool:
    """Whether one side is set in much larger type than the other, as a title beside a list of the contents is."""
    return _is_other_size(left.size(), right.size()) and left.has_words() and right.has_words()


def _is_mark(small: _Side, large: _Side) -> bool:
    """Whether `small` is the word in a picture beside a paragraph, such as TIP. It is set in other type, or it
    stands beside the middle of the paragraph, whose text runs on past it. A label stands beside the line that it
    names, and so does the number of an item: a new sentence or item starts there."""
    if len(small.lines) > MARK_LINES or not (small.has_words() and large.is_wide() and large.is_one_column()):
        return False
    if any(len(line) > 1 or line[0].words > MARK_WORDS for line in small.lines):
        return False
    if all(_is_other_size(piece.size, large.size()) for (piece,) in small.lines):
        return True
    for (piece,) in small.lines:
        beside = next((n for n, line in enumerate(large.lines) if line[0].bottom >= piece.bottom - LEVEL), 0)
        if not beside or not _goes_on(large.lines[beside - 1][-1].last, large.lines[beside][0].first):
            return False
    return True


def regions(chars: Sequence[dict], tables: Iterable[Box] = (), rules: Iterable[Box] = ()) -> list[Region]:
    """A page's characters as the regions that are read one after the other: one region when nothing divides the
    page. `tables` are the boxes of its ruled tables, and `rules` those of the lines drawn across it, which end a
    gutter."""
    found = pieces(chars)
    for x0, top, x1, bottom in tables:
        inside, outside = [], []
        for piece in found:
            x, y = (piece.x0 + piece.x1) / 2, (piece.top + piece.bottom) / 2
            (inside if x0 <= x <= x1 and top <= y <= bottom else outside).append(piece)
        held = [char for piece in inside for char in piece.chars]
        found = [*outside, Piece(x0, top, x1, bottom, words=1, chars=held, table=True)]
    drawn = [Piece(*rule) for rule in rules if rule[2] - rule[0] >= RULE]
    whole = [Region(list(chars), found)]
    page = _Page()
    try:
        parts = page.split(found + drawn)
        page.known = gutters = sorted(set(page.gutters))
        kept_in = [_kept_in(piece, gutters) for piece in found + drawn]
        if any(new is not old for new, old in zip(kept_in, found + drawn, strict=True)):
            parts = page.split(kept_in)
        elif gutters:
            parts = [again for part in parts for again in page.split(part)]
    except _TooMuch:
        return whole
    parts = _by_headings(parts)
    if len(parts) < 2:
        return whole
    place = {id(char): n for n, char in enumerate(chars)}
    divided = []
    for part in parts:
        held = sorted((char for piece in part for char in piece.chars), key=lambda c: place.pop(id(c)))
        divided.append(Region(held, [cell for piece in part for cell in piece.cells or [piece]]))
    # What is not upright, and spaces on a line of their own.
    rest = [char for char in chars if id(char) in place]
    return [*divided, Region(rest, [])] if rest else divided


def _kept_in(piece: Piece, gutters: list[tuple[float, float]]) -> Piece:
    """The piece as it would be if it did not stick out of its column into the gutter, as an address or a formula
    that LaTeX could not break does."""
    for x0, x1 in gutters:
        if piece.x0 < x0 < piece.x1 < x1 - 2:
            return replace(piece, x1=x0)
        if x0 + 2 < piece.x0 < x1 < piece.x1:
            return replace(piece, x0=x1)
    return piece


# ---- tables without ruled lines


_LEADER = frozenset(".·…_ ")
_PAGE_NUMBER = re.compile(r"\d{1,4}|[ivxlc]+", re.IGNORECASE)


Span = tuple[float, float]  # x0, x1


def grids(region: Region) -> list[Grid]:
    """The tables of a region that have no ruled lines."""
    return [grid for _, grid in _grids(region.pieces)]


def is_cell(char: dict) -> bool:
    """Whether a character is more than one of the leaders between two cells."""
    return char["text"] not in _LEADER


def _table_rows(pieces: list[Piece]) -> list[list[list[Piece]]]:
    """The rows of pieces of each table without ruled lines."""
    return [rows for rows, _ in _grids(pieces)]


def _grids(pieces: list[Piece]) -> list[tuple[list[list[Piece]], Grid]]:
    """The tables without ruled lines among the pieces: the rows of each, and the table that they are."""
    ruled = [piece for piece in pieces if piece.table]
    rows = _rows(
        piece for piece in pieces if piece.words and not piece.table and any(map(is_cell, piece.chars))
    )
    rows, uneven = _evened(rows)
    spans = [_spans(row) for row in rows]
    found, start, work = [], 0, 0
    while start + GRID_ROWS <= len(rows) and work <= WORK:
        if len(spans[start]) < 2:
            start += 1
            continue
        end, across, spent = _run(rows, spans, start, ruled)
        after = [n for n in range(start + 1, end) if n not in across]
        work += spent + len(after) * len(spans[start])
        joined = sum(_joins(spans[start], spans[n], _type(rows[start])) for n in after)
        if after and 2 * joined >= len(after):
            start += 1  # a caption, or a heading over several columns: it does not say where they are
            continue
        table = _grid(rows, spans, range(start, end), across)
        if table is None and across:  # what follows the first such row is no part of it
            table = _grid(rows, spans, range(start, min(across)), set())
        # The lines of columns that stand beside each other at several heights are no rows.
        if table and len(uneven.intersection(table[0])) > (1 - GRID_SHARE) * len(table[0]):
            table = None
        if table:
            kept, grid = table
            found.append((rows[kept.start : kept.stop], grid))
        start = kept.stop if table else start + 1
    return found


def _evened(rows: list[list[Piece]]) -> tuple[list[list[Piece]], set[int]]:
    """The rows with the parts of a line that stand at two heights as one, and which rows these are."""
    found: list[list[Piece]] = []
    uneven = set()
    for row in rows:
        if found and _white(found[-1], row) < -ROW_OVERLAP * _type(row):
            uneven.add(len(found) - 1)
            if not any(a.x0 < b.x1 and b.x0 < a.x1 for a in found[-1] for b in row):
                found[-1] = sorted(found[-1] + row, key=lambda p: p.x0)
                continue
            uneven.add(len(found))
        found.append(row)
    return found, uneven


def _run(
    rows: list[list[Piece]], spans: list[list[Span]], start: int, ruled: list[Piece]
) -> tuple[int, set[int], int]:
    """Where the run of rows ends that starts at `start` and leaves the same bands free, which of its rows have a
    label that spans columns, and the work it took. Such a row, a total or the title of a part, is one of the table
    when the row after it stands in the columns of those before it."""
    columns, across, work, end = spans[start], set(), 0, start + 1
    while end < len(rows):
        for after in range(end, min(end + 1 + SPANNING_ROWS, len(rows))):
            if _is_apart(rows[after - 1], rows[after], ruled):
                return end, across, work
            wider = _merged([*columns, *spans[after]], _type(rows[after]))
            work += len(wider)
            fits = len(wider) >= max(GRID_COLUMNS, len(columns))
            if fits and (after == end or len(spans[after]) >= GRID_COLUMNS):
                break
        else:
            break
        across.update(range(end, after))
        columns, end = wider, after + 1
    return end, across, work


def _is_apart(above: list[Piece], below: list[Piece], ruled: list[Piece]) -> bool:
    """Whether two rows that follow each other belong to two tables: with much white or a ruled table between them."""
    if _white(above, below) > GRID_STEP * _type(below):
        return True
    both = above + below
    x0, x1 = min(p.x0 for p in both) + LEVEL, max(p.x1 for p in both) - LEVEL
    top, bottom = min(p.top for p in both) + LEVEL, max(p.bottom for p in both) - LEVEL
    return any(t.x0 < x1 and t.x1 > x0 and t.top < bottom and t.bottom > top for t in ruled)


def _rows(found: Iterable[Piece]) -> list[list[Piece]]:
    """Pieces as the rows of a table: those on one baseline, with the small ones raised above it or hanging below."""
    rows: list[list[Piece]] = []
    for piece in sorted(found, key=lambda p: (p.bottom, p.x0)):
        if not rows or piece.bottom - rows[-1][0].bottom > SAME_ROW * piece.size:
            rows.append([])
        rows[-1].append(piece)
    hanging = []
    for n, row in enumerate(rows):
        near = [other for other in rows[max(0, n - 2) : n + 3] if _type(row) <= SMALL_TYPE * _type(other)]
        line = max(near, key=lambda other: _shared(row, other), default=row)
        if line is not row and _shared(row, line) * 3 > _type(row):
            hanging.append((row, line))
    for row, line in sorted(
        hanging, key=lambda pair: _type(pair[0])
    ):  # the smallest first: it can hang on one
        line += row
        row.clear()
    return [sorted(row, key=lambda p: p.x0) for row in rows if row]


def _shared(one: list[Piece], other: list[Piece]) -> float:
    """How much of their height two rows share."""
    return min(max(p.bottom for p in row) for row in (one, other)) - max(
        min(p.top for p in row) for row in (one, other)
    )


def _white(above: list[Piece], below: list[Piece]) -> float:
    return min(p.top for p in below) - max(p.bottom for p in above)


def _type(row: list[Piece]) -> float:
    return max(piece.size for piece in row)


def _spans(row: list[Piece]) -> list[Span]:
    """Where the cells of a row stand. The sign of a currency is one with the number after it, however far away."""
    spans: list[Span] = []
    sign: float | None = None
    for piece in row:
        x0 = piece.x0 if sign is None else sign
        sign = x0 if _is_currency(piece) else None
        if sign is None:
            spans.append((x0, piece.x1))
    if sign is not None:
        spans.append((sign, row[-1].x1))
    return _merged(spans, _type(row))


def _is_currency(piece: Piece) -> bool:
    return all(
        unicodedata.category(char["text"][0]) == "Sc" or char["text"].isspace() for char in piece.chars
    )


def _merged(spans: list[Span], gap: float) -> list[Span]:
    """The spans from left to right, those with less than `gap` between them as one."""
    merged: list[Span] = []
    for x0, x1 in sorted(spans):
        if merged and x0 - merged[-1][1] < gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], x1))
        else:
            merged.append((x0, x1))
    return merged


def _joins(row: list[Span], other: list[Span], gap: float) -> bool:
    """Whether a cell of `row` would make one column of several cells of `other`."""
    return any(sum(a - gap < x1 and x0 < b + gap for a, b in other) > 1 for x0, x1 in row)


def _grid(
    rows: list[list[Piece]], spans: list[list[Span]], run: range, across: set[int]
) -> tuple[range, Grid] | None:
    """The rows of a run that are a table, and the table, or None when they are none. `across` are the rows with a
    label that spans columns: they have no say in where the columns are."""
    while True:
        plain = [n for n in run if n not in across]
        if len(plain) < GRID_ROWS:
            return None
        columns = _merged([span for n in plain for span in spans[n]], max(_type(rows[n]) for n in plain))
        if len(columns) < GRID_COLUMNS:
            return None
        placed = {n: _placed(rows[n], columns) for n in run}
        # A row with one cell at either end is a line of the text around the table, which stands in one column.
        # Without it the columns can be narrower.
        inside = [n for n in plain if sum(map(bool, placed[n])) > 1]
        if len(inside) < GRID_ROWS:
            return None
        kept = range(inside[0], inside[-1] + 1)
        if kept == run:
            break
        run = kept
    used = [c for c in range(len(columns)) if any(placed[n][c] for n in run)]
    cells = {n: [placed[n][c] for c in used] for n in run}
    if not _is_table([cells[n] for n in plain], len(run)):
        return None
    return run, Grid([[[char for piece in cell for char in piece.chars] for cell in cells[n]] for n in run])


def _placed(row: list[Piece], columns: list[Span]) -> list[list[Piece]]:
    """The pieces of a row in their columns. One that spans several stands in the first."""
    cells: list[list[Piece]] = [[] for _ in columns]
    for piece in row:
        cells[next((n for n, (_, x1) in enumerate(columns) if piece.x0 < x1), -1)].append(piece)
    return cells


def _is_table(placed: list[list[list[Piece]]], count: int) -> bool:
    """Whether rows of cells are a table, and no text, list or form that is set in columns. `count` is the number of
    all its rows, those with a label that spans columns too."""
    if len(placed[0]) < GRID_COLUMNS or not all(any(row[n] for row in placed) for n in range(len(placed[0]))):
        return False
    most, times = Counter(sum(map(bool, row)) for row in placed).most_common(1)[0]
    if most < GRID_COLUMNS or times < GRID_SHARE * count:
        return False
    by_column = [[cell for cell in column if cell] for column in zip(*placed, strict=True)]
    words = [statistics.median(sum(piece.words for piece in cell) for cell in column) for column in by_column]
    if max(words[1:]) > PROSE_WORDS or min(words) >= TEXT_WORDS:
        return False  # running text
    if not all(map(_is_aligned, by_column[1:])):  # the first column may name rows and, set in, their parts
        return False
    sizes = [statistics.median(piece.size for cell in column for piece in cell) for column in by_column]
    if min(sizes) <= OTHER_TYPE * max(sizes):
        return False  # a title beside something smaller
    texts = [[_text(cell) for cell in column] for column in by_column]
    if _is_contents(texts) or any(_is_labels(column) for column in texts):
        return False
    # A list that is set in columns, such as an index or names, is none.
    return min(words) < 2 or len({_kind(column) for column in texts}) > 1


def _text(cell: list[Piece]) -> str:
    return "".join(char["text"] for piece in cell for char in piece.chars).strip()


def _is_aligned(column: list[list[Piece]]) -> bool:
    """Whether the cells stand under each other: to the left, to the right or in the middle."""
    share, most = GRID_ALIGNED
    starts, ends = [cell[0].x0 for cell in column], [max(p.x1 for p in cell) for cell in column]
    centres = [(x0 + x1) / 2 for x0, x1 in zip(starts, ends, strict=True)]
    for places in (starts, ends, centres):
        middle = statistics.median(places)
        if sum(abs(place - middle) <= most for place in places) >= share * len(places):
            return True
    return False


def _kind(column: list[str]) -> tuple[str, str]:
    """What most cells of a column start and end with: a letter, a number or a sign."""

    def kind(char: str) -> str:
        return "letter" if char.isalpha() else "number" if char.isdigit() else "sign"

    return Counter((kind(cell[0]), kind(cell[-1])) for cell in column).most_common(1)[0][0]


def _is_labels(column: list[str]) -> bool:
    """Whether the column only names what stands beside it, as in a form or a place to sign: "Name:", "Date:"."""
    return 2 * sum(cell.endswith(":") for cell in column) > len(column)


def _is_contents(columns: list[list[str]]) -> bool:
    """Whether the columns are a contents list: numbers, titles, and pages that never go down."""
    *_, pages = columns
    if not all(_PAGE_NUMBER.fullmatch(page) for page in pages):
        return False
    numbers = [int(page) for page in pages if page.isdigit()]
    return all(a <= b for a, b in zip(numbers, numbers[1:], strict=False))
