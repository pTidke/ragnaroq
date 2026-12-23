"""Where the columns of a page are, so that each is read to its end before the next one starts, and where text
stands in the rows and columns of a table that has no ruled lines.

A page is looked at as pieces: runs of characters on one baseline with no wide gap in them. A gutter is an
upright band that no piece stands in. It divides the text beside it when both sides are running text, or when
one is and the other is a sidebar or a note in the margin. What else stands side by side (numbers and their
items, labels and their values, a contents list and its page numbers) belongs together and is read across.

All of this goes by places and counts, and gives the same answer every time. Lengths are in points, and y grows
downwards.
"""

import re
import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

Box = tuple[float, float, float, float]  # x0, top, x1, bottom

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
SMALL_TYPE = 0.85  # a note in the margin is set in type at most this part of the text's
OTHER_TYPE = 0.6  # and what is set in type this much smaller is never part of the same line
MARK_LINES, MARK_WORDS = 2, 2  # the words in a picture beside a paragraph are no more than this
MARK_GAP = 4.0  # and the white between them and the paragraph is at least so wide
RULE = 36.0  # a drawn line shorter than this divides nothing
GRID_ROWS, GRID_COLUMNS = 3, 3  # a table has at least so many
GRID_SHARE = 0.6  # and at least this share of its rows fills the same number of columns
GRID_ALIGNED = 0.6, 1.5  # this share of a column's cells starts, ends or is centred within so many points
SAME_ROW = 0.2  # the feet of a row's cells are at most this part of the type size apart
GRID_STEP = 2.5  # with at most this many times the type size of white between two rows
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
    found: list[Piece] = []
    for row in rows:
        row.sort(key=lambda c: c["x0"])
        found += _cut(row)
    return found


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


class _Side:
    """The text on one side of a gutter."""

    def __init__(self, found: list[Piece]) -> None:
        self.lines = lines(found)
        self.tables = sum(piece.table for piece in found)
        # A line counts as long as its longest piece: the cells of a table side by side are no long line.
        self.longest = [max(line, key=lambda p: p.words) for line in self.lines]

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


def _goes_on(last: str, first: str) -> bool:
    """Whether a line that ends in `last` goes on in one that starts with `first`: a letter that is no capital.
    The letters of many scripts are neither capital nor small."""
    return last not in CLOSING and first.isalpha() and not first.isupper()


Band = tuple[float, float, float, float]  # x0, x1, top, bottom
Rank = tuple[int, int, int, float]
COLUMNS, ASIDE, MARK = 3, 2, 1
NONE: Rank = (0, 0, 0, 0.0)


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
            gutter = self._gutter(part) if len(part) > 1 else None
            whole = self._whole_tables(part, [gutter[:2]] if gutter else self.known)
            if whole:
                waiting.append(whole)
            elif gutter:
                waiting += [group for group in reversed(_divided(part, gutter)) if group]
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
                if min(len(side.lines) for side in sides) >= GRID_ROWS and not any(
                    side.is_wide() and side.runs_on() for side in sides
                ):
                    merged.append(_table(cells))
                    break
        inside = {id(piece) for table in merged for piece in table.cells}
        return [*(piece for piece in found if id(piece) not in inside), *merged] if merged else []

    def _gutter(self, found: list[Piece]) -> Band | None:
        """The band that divides the text best: columns before sidebars, and the one beside the most lines."""
        best, best_rank = None, NONE
        for band in self._bands(found):
            self._spend(len(found))
            _, left, right, _ = _divided(found, band)
            # No side has more lines than pieces.
            most = min(len(side) + TEXT_LINES * sum(p.table for p in side) for side in (left, right))
            if not most or (best_rank[0] == COLUMNS and most < best_rank[1]):
                continue
            x0, x1 = max(p.x1 for p in left), min(p.x0 for p in right)
            rank = _rank(_Side(left), _Side(right), x1 - x0, self._is_known(x0, x1))
            if rank > best_rank:
                best, best_rank = (x0, x1, *band[2:]), rank
        if best and best_rank[0] == COLUMNS:
            self.gutters.append(best[:2])
        return best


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


def _rank(left: _Side, right: _Side, width: float, known: bool) -> Rank:
    """How well a band of this width divides the text: NONE when it does not. `known` says that a gutter in the
    same place divides columns elsewhere on the page: a few lines are enough then."""
    count = min(left.height, right.height)
    score = count, left.height + right.height, width
    if known and left.is_wide() and right.is_wide():
        return COLUMNS, *score
    gutter = any(width >= least and count >= many for least, many in GUTTERS)
    texts = [left.is_text(), right.is_text()]
    only_table = any(side.tables and not side.lines for side in (left, right))
    if gutter and (all(texts) or (any(texts) and only_table)):
        return COLUMNS, *score
    if _is_aside(left, right, texts[1], gutter) or _is_aside(right, left, texts[0], gutter):
        return ASIDE, *score
    if gutter and _is_other_type(left, right):
        return ASIDE, *score
    return (MARK, *score) if _is_mark(left, right) else NONE


def _is_aside(small: _Side, large: _Side, is_text: bool, gutter: bool) -> bool:
    """Whether `small` is a text of its own beside `large`. `is_text` says whether `large` is running text, and
    `gutter` whether the white between them is as wide as between columns."""
    if not (small.is_one_column() and small.has_words()):
        return False
    if is_text and large.is_one_column():
        if small.size() <= SMALL_TYPE * large.size():
            return True  # a note in the margin, of any number of lines
        if gutter and len(small.lines) >= ASIDE_LINES:
            # The parts of one line stand at one height.
            feet = [line[0].bottom for line in large.lines]
            level = sum(any(abs(line[0].bottom - foot) <= LEVEL for foot in feet) for line in small.lines)
            return level * 2 < len(small.lines)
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


def grids(region: Region) -> list[Grid]:
    """The tables of a region that have no ruled lines."""
    return [grid for _, grid in _grids(region.pieces)]


def _table_rows(pieces: list[Piece]) -> list[list[list[Piece]]]:
    """The rows of pieces of each table without ruled lines."""
    return [rows for rows, _ in _grids(pieces)]


def _grids(pieces: list[Piece]) -> list[tuple[list[list[Piece]], Grid]]:
    """Each run of rows that leave the same bands free, with the table that it is."""
    rows = _rows(
        piece
        for piece in pieces
        if piece.words and not piece.table and any(char["text"] not in _LEADER for char in piece.chars)
    )
    found, start, work = [], 0, 0
    while start + GRID_ROWS <= len(rows):
        columns: list[tuple[float, float]] = []
        end = start
        while end < len(rows):
            if end > start and _white(rows[end - 1], rows[end]) > GRID_STEP * _type(rows[end]):
                break
            wider = _merged([*columns, *((p.x0, p.x1) for p in rows[end])], _type(rows[end]))
            work += len(wider)
            if end > start and len(wider) < max(GRID_COLUMNS, len(columns)):
                break
            columns, end = wider, end + 1
        grid = _grid(rows[start:end], columns)
        if grid:
            found.append((rows[start:end], grid))
        start = end if grid else start + 1
        if work > WORK:
            break
    return found


def _rows(found: Iterable[Piece]) -> list[list[Piece]]:
    """Pieces as the rows of a table: those on one baseline, with the marks that are raised above it."""
    rows: list[list[Piece]] = []
    for piece in sorted(found, key=lambda p: (p.bottom, p.x0)):
        if not rows or piece.bottom - rows[-1][0].bottom > SAME_ROW * piece.size:
            rows.append([])
        rows[-1].append(piece)
    for above, row in zip(rows, rows[1:], strict=False):
        if above and _type(above) <= SMALL_TYPE * _type(row) and _white(above, row) < 0:
            row += above
            above.clear()
    return [sorted(row, key=lambda p: p.x0) for row in rows if row]


def _white(above: list[Piece], below: list[Piece]) -> float:
    return min(p.top for p in below) - max(p.bottom for p in above)


def _type(row: list[Piece]) -> float:
    return max(piece.size for piece in row)


def _merged(spans: list[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    """The spans from left to right, those with less than `gap` between them as one."""
    merged: list[tuple[float, float]] = []
    for x0, x1 in sorted(spans):
        if merged and x0 - merged[-1][1] < gap:
            merged[-1] = (merged[-1][0], max(merged[-1][1], x1))
        else:
            merged.append((x0, x1))
    return merged


def _grid(rows: list[list[Piece]], columns: list[tuple[float, float]]) -> Grid | None:
    """The rows as a table, or None when they are none."""
    if len(columns) < GRID_COLUMNS:
        return None
    placed: list[list[list[Piece]]] = []
    for row in rows:
        cells: list[list[Piece]] = [[] for _ in columns]
        for piece in row:
            cells[next(n for n, (x0, x1) in enumerate(columns) if x0 <= piece.x0 <= x1)].append(piece)
        placed.append(cells)
    # A row with one cell at either end is a line of the text around the table, which stands in one column.
    while placed and sum(map(bool, placed[-1])) < 2:
        placed.pop()
    while placed and sum(map(bool, placed[0])) < 2:
        placed.pop(0)
    used = [n for n in range(len(columns)) if any(row[n] for row in placed)]
    if len(placed) < GRID_ROWS or len(used) < GRID_COLUMNS:
        return None
    placed = [[row[n] for n in used] for row in placed]
    most, times = Counter(sum(map(bool, row)) for row in placed).most_common(1)[0]
    if most < GRID_COLUMNS or times < GRID_SHARE * len(placed):
        return None
    by_column = [[cell for cell in column if cell] for column in zip(*placed, strict=True)]
    words = [statistics.median(sum(piece.words for piece in cell) for cell in column) for column in by_column]
    if max(words[1:]) > PROSE_WORDS or min(words) >= TEXT_WORDS:
        return None  # running text
    if not all(map(_is_aligned, by_column[1:])):  # the first column may name rows and, set in, their parts
        return None
    sizes = [statistics.median(piece.size for cell in column for piece in cell) for column in by_column]
    if min(sizes) <= OTHER_TYPE * max(sizes):
        return None  # a title beside something smaller
    texts = [[_text(cell) for cell in column] for column in by_column]
    if _is_contents(texts) or any(_is_labels(column) for column in texts):
        return None
    if min(words) >= 2 and len({_kind(column) for column in texts}) == 1:
        return None  # a list that is set in columns, such as an index or names
    return Grid([[[char for piece in cell for char in piece.chars] for cell in row] for row in placed])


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
