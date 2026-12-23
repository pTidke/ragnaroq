"""What the pages of a PDF repeat: running headers, footers and the numbers of the pages.

They belong to the layout. In a chunk they stand in the middle of a sentence that runs over two pages. A line found
here gets the reason in `Line.excluded` and stays in document.json, with its place; no export shows it.

A line of the text that is left out is worse than a header that stays. So a line must pass every check below,
and stays when one of them is not sure. The words of a line do not say that it is a header, only how it repeats
does; but one with words that stand nowhere else in the document stays once. What somebody typed into a form
always stays: many forms ask for the same name at the top of every page.
"""

import math
import re
import statistics
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher

from . import forms
from .config import Config
from .model import Document, Flag, Line, Page

RULE = "pdf.headers-footers"
REASON = "furniture:"

BAND = 0.12  # the top and the bottom of a page, as a share of its height, where such a line stands
MARGIN = 0.05  # and the outer edge of its width, for what a printer adds there
FIRST_LINE = 0.25  # a page's first line may stand this far down: a book's page on a larger sheet
PAGES = 3  # on how many pages a line must stand ...
STEP = 2  # ... each at most this many after the one before: every page, or the left or the right ones
NEAR = 3.0  # how many points the heights of one header may differ
NEAR_ON_SCANS = 12.0  # paper never lies in a scanner in quite the same place
APART = 0.6  # the white space between a header and the text, as a share of a line's height ...
WIDER = 1.2  # ... and against the space between the lines of the page
LOOKED_AT = 12  # lines between a header and the text that are looked at, so that a page costs its size
LARGER = 1.3  # type this much larger than the text's is a title, unless ...
ON_EVERY_PAGE = 0.8  # ... this share of the pages has it

_DIGITS = re.compile(r"\d+")
_NUMBER = re.compile(r"\d+(?:[.,:/‐‑–-]\d+)*")
_YEAR = re.compile(r"(?:19|20)\d\d")
# A number that says which one it is: "Schedule 2", "Invoice No. 4711". It is part of the text.
_NAMED = re.compile(r"(?:^\W*[^\W\d_]+\W*|(?<![^\W\d_])(?:no|nr|num|number|ref|id)\W*|[#№°º]\W*)$", re.I)
_SENTENCE = re.compile(r"[.,;:]\W*$")
_PAGE = r"(?:pages?|pp?|pg|slide|sheet|folio|seite|blatt|página|pagina|pág|पृष्ठ)"
_EDGE = r"[-‐‑–—|/\[\]()<>·•.:,]*"
_PAGE_NUMBER = re.compile(
    rf"{_EDGE}{_PAGE}?{_EDGE}(?P<part>[a-z]{{1,3}}[-‐‑–])?(?:(?P<digits>\d{{1,4}})|(?P<roman>[ivxlcdm]{{1,15}}))"
    rf"(?:(?:of|/|von|de|di|sur|van)\d{{1,4}})?{_EDGE}{_PAGE}?{_EDGE}"
)
_PAGE_WORD = re.compile(_PAGE)
_AROUND = re.compile(r"^\W+|\W+$")
_LETTERS = re.compile(r"[^\W\d_]")
_ROMAN = re.compile(r"m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})")
_ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


@dataclass(eq=False, slots=True)
class _Edge:
    """A line at the edge of its page."""

    line: Line
    page: Page
    at: int  # the place of its page among the pages that hold text
    side: str  # "header" or "footer"
    height: float  # from that edge of the page to the middle of the line
    form: str  # its text without case and spaces, each number as "#"
    misread: bool = False  # its form is that of a line it differs from in a letter of ten

    @property
    def near(self) -> float:
        return NEAR_ON_SCANS if self.page.kind == "scanned" else NEAR


def _folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _form(text: str) -> str:
    """The text without case and spaces, each number as "#". One at either end is left out: the number of the
    page stands on the left of the left pages and on the right of the right ones."""
    form = "".join(_DIGITS.sub("#", _folded(text)).split())
    return form.strip("#") or form


def _words(text: str) -> Iterator[str]:
    """The words of three letters or more, and what mixes letters with digits, as the name of a paper does."""
    for token in _folded(text).split():
        parts = [token] if any(map(str.isdigit, token)) else re.split(r"[-‐‑–—/|]", token)
        for part in (_AROUND.sub("", part) for part in parts):
            letters = len(_LETTERS.findall(part))
            if letters > 2 or 0 < letters < len(part) and any(map(str.isdigit, part)):
                yield part


def _roman(text: str) -> int | None:
    if not text or not _ROMAN.fullmatch(text):
        return None
    values = [_ROMAN_VALUES[letter] for letter in text]
    return sum(-v if v < after else v for v, after in zip(values, [*values[1:], 0], strict=True))


def _page_number(text: str) -> tuple[str, int, bool] | None:
    """What a line says that holds nothing but the number of its page: the kind of number, its value, and
    whether the line itself shows that it is one ("Page 3", "- 3 -"). None for any other line."""
    if len(text) > 60 or not (found := _PAGE_NUMBER.fullmatch(bare := "".join(_folded(text).split()))):
        return None
    digits, roman = found["digits"], found["roman"]
    value = int(digits) if digits else _roman(roman)
    if value is None:
        return None
    return f"{found['part'] or ''}{'digits' if digits else 'roman'}", value, bare != digits and bool(digits)


def _can_go(line: Line) -> bool:
    """Whether a line is one that a header or a footer could be made of."""
    return not line.table_id and line.source != forms.SOURCE


def _middle(line: Line) -> float:
    return (line.box.top + line.box.bottom) / 2


def _side(line: Line, page: Page) -> str | None:
    box = line.box
    if box.top < BAND * page.height:
        return "header"
    if box.bottom > (1 - BAND) * page.height:
        return "footer"
    if page.width and (box.x1 < MARGIN * page.width or box.x0 > (1 - MARGIN) * page.width):
        return "header" if _middle(line) < page.height / 2 else "footer"
    return None


def _edge(line: Line, page: Page, at: int, side: str) -> _Edge:
    height = _middle(line) if side == "header" else page.height - _middle(line)
    return _Edge(line, page, at, side, height, _form(line.text))


def _enough(pages: int, of: int) -> bool:
    """Whether a line on `pages` pages of a document of `of` repeats: three, or half of a short document."""
    return pages >= PAGES or (2 <= of <= 5 and pages >= 2 and pages * 2 >= of)


def _on(edges: Iterable[_Edge]) -> int:
    return len({edge.at for edge in edges})


def _runs(edges: list[_Edge]) -> Iterator[list[_Edge]]:
    """`edges` of one side, as the runs that stand at one height on pages that follow each other or alternate."""
    levels: list[list[_Edge]] = []
    for edge in sorted(edges, key=lambda edge: edge.height):
        if levels and edge.height - levels[-1][-1].height <= max(edge.near, levels[-1][-1].near):
            levels[-1].append(edge)
        else:
            levels.append([edge])
    for level in levels:
        run: list[_Edge] = []
        for edge in sorted(level, key=lambda edge: edge.at):
            if run and edge.at - run[-1].at > STEP:
                yield run
                run = []
            run.append(edge)
        yield run


def _alike(one: str, other: str) -> bool:
    """Whether two forms differ in no more than one letter of ten, as two readings of one line can."""
    longer = max(len(one), len(other))
    if longer < 5 or longer > 300 or abs(len(one) - len(other)) > (wrong := math.ceil(longer / 10)):
        return False
    if len(one) == len(other) and sum(a != b for a, b in zip(one, other, strict=True)) <= wrong:
        return True
    match = SequenceMatcher(None, one, other, autojunk=False)
    return (
        longer - match.quick_ratio() * (len(one) + len(other)) / 2 <= wrong
        and longer - sum(block.size for block in match.get_matching_blocks()) <= wrong
    )


def _forgive_misreadings(edges: list[_Edge]) -> None:
    """On scans, give a line the form of the line at its height just before it that it differs from in a letter of
    ten or less."""
    levels: dict[tuple[str, int], list[_Edge]] = defaultdict(list)
    for edge in sorted(edges, key=lambda edge: (edge.at, edge.height)):
        levels[edge.side, edge.at].append(edge)
        if edge.page.kind != "scanned":
            continue
        for at in range(edge.at - 1, edge.at - 1 - STEP, -1):
            before = levels.get((edge.side, at), [])
            start = bisect_left(before, edge.height - edge.near, key=lambda edge: edge.height)
            close = [other for other in before[start : start + 4] if other.height <= edge.height + edge.near]
            if any(other.form == edge.form for other in close):
                break
            if like := next((other for other in close if _alike(other.form, edge.form)), None):
                edge.form, edge.misread = like.form, True
                break


class _Marker:
    """What is found in one document, and the checks that a line must pass."""

    def __init__(self, pages: list[Page]):
        self.pages = pages
        self.found: dict[int, tuple[_Edge, str]] = {}  # by the identity of the line
        self.repeating: set[int] = set()  # what stands on enough pages, whatever the other checks say
        self.counting: set[tuple[int, str]] = set()  # numbers that count the pages, each with its line
        self.spared: set[str] = set()  # the ids of the lines that stay once, for what only they say
        self.ordered = [sorted((line for line in page.lines if line.box), key=_middle) for page in pages]
        self.places = [{id(line): k for k, line in enumerate(lines)} for lines in self.ordered]
        sizes = [
            line.font_size
            for page in pages
            for line in page.lines
            if line.font_size and line.box and not _side(line, page)
            for _ in range(max(1, len(line.text) // 20))
        ]
        self.size = statistics.median(sizes) if sizes else None  # of the text between the bands
        self.wide = [_wide(page) for page in pages]
        self.numbers = Counter(n for page in pages for line in page.lines for n in _NUMBER.findall(line.text))

    def left(self, edges: Iterable[_Edge]) -> list[_Edge]:
        return [edge for edge in edges if id(edge.line) not in self.found]

    def take(self, edges: Iterable[_Edge], why: str | None = None) -> None:
        for edge in edges:
            self.found[id(edge.line)] = (edge, why or edge.side)

    # ---- the checks

    def stands_apart(self, edge: _Edge) -> bool:
        """Whether white space separates the line from the text: right after it, or after one or two more
        lines of the same header. The first row of a table is followed by its rows."""
        lines, k = self.ordered[edge.at], self.places[edge.at][id(edge.line)]
        inwards = range(k + 1, len(lines)) if edge.side == "header" else range(k - 1, -1, -1)
        last, steps, wide = edge.line.box, 0, self.wide[edge.at]
        for k in inwards[:LOOKED_AT]:
            box = lines[k].box
            if box.x0 >= last.x1 or box.x1 <= last.x0:
                continue  # beside it, in another column or in the margin
            if (box.top - last.bottom if edge.side == "header" else last.top - box.bottom) > wide:
                return True
            steps += id(lines[k]) not in self.repeating
            if steps == 3:
                return False
            last = box
        return not steps  # nothing but the header on the page

    def is_outermost(self, edge: _Edge) -> bool:
        """Whether nothing stands further out on the page but what was found, and what is on the same line."""
        lines, k = self.ordered[edge.at], self.places[edge.at][id(edge.line)]
        outwards = range(k - 1, -1, -1) if edge.side == "header" else range(k + 1, len(lines))
        middle = _middle(edge.line)
        others = (lines[k] for k in outwards[:LOOKED_AT])
        return len(outwards) <= LOOKED_AT and all(
            id(line) in self.found or abs(_middle(line) - middle) <= NEAR for line in others
        )

    def is_title(self, run: list[_Edge]) -> bool:
        """Whether the line is set larger than the text, and too few pages have it to be a header all the same:
        three slides on the same thing have the same title."""
        large = [edge for edge in run if self.larger(edge.line)]
        same = max(Counter(edge.line.text.strip() for edge in run).values())
        return len(large) * 2 > len(run) and same < max(2, ON_EVERY_PAGE * len(self.pages))

    def larger(self, line: Line) -> bool:
        return bool(self.size and line.font_size and line.font_size >= LARGER * self.size)

    def without_news(self, run: list[_Edge]) -> list[_Edge]:
        """The lines of a run whose numbers are the same on every page, count the pages, or stand in the text as
        well. One of four digits or more passes too: `spare` keeps it once, unless it counts the pages."""
        numbers = [set(_DIGITS.findall(edge.line.text)) for edge in run]
        always = set.intersection(*numbers)
        here = Counter(number for edge in run for number in _NUMBER.findall(edge.line.text))

        def is_news(k: int, number: re.Match) -> bool:
            whole = number.group()
            changing = [digits for digits in _DIGITS.findall(whole) if digits not in always]
            if not changing:
                return False
            if _NAMED.search(number.string[: number.start()]):
                return not _tells(whole)
            if all(_counts(run, numbers, k, digits) for digits in changing):
                self.counting.add((id(run[k].line), whole))
                return False
            return not _tells(whole) and (
                sum(map(str.isdigit, whole)) < 3 or self.numbers[whole] <= here[whole]
            )

        return [
            edge
            for k, edge in enumerate(run)
            if edge.misread or not any(is_news(k, number) for number in _NUMBER.finditer(edge.line.text))
        ]

    def passed(self, run: list[_Edge], need) -> list[_Edge]:
        """The lines of a run that can go, none when too few pages are left (`need` says how many are enough)."""
        if not need(_on(run)) or self.is_title(run):
            return []
        if sum(map(self.stands_apart, run)) * 2 <= len(run):
            return []
        free = self.without_news(run)
        return free if len(free) * 2 > len(run) else []

    # ---- the rules

    def repeated(self, edges: Iterable[_Edge], need) -> None:
        """Lines of one form at one height."""
        forms: dict[tuple[str, str], list[_Edge]] = defaultdict(list)
        for edge in self.left(edges):
            if not _page_number(edge.line.text):  # the pages decide about those, below
                forms[edge.side, edge.form].append(edge)
        runs = [run for group in forms.values() if need(_on(group)) for run in _runs(group) if need(_on(run))]
        self.repeating.update(id(edge.line) for run in runs for edge in run)
        for run in runs:
            self.take(self.passed(run, need))

    def begun_alike(self, edges: Iterable[_Edge], need) -> None:
        """Lines at one height that begin, or end, with the same words: "Harbour Rules: Berths". What differs in
        them could be what a page is about, so they must be the first or the last line of their pages, and none
        may be a sentence."""
        for turn in (1, -1):
            starts: dict[tuple, list[tuple[_Edge, list[str]]]] = defaultdict(list)
            for edge in edges:  # those found as well: a line of its own may begin like them
                words = [_form(word) for word in edge.line.text.split()][::turn]
                if len(words) > 2 and not _page_number(edge.line.text):
                    starts[edge.side, *words[:2]].append((edge, words))
            for group in starts.values():
                words = {id(edge): said for edge, said in group}
                if not need(_on(edge for edge, _ in group)) or not self.left(edge for edge, _ in group):
                    continue
                for run in _runs([edge for edge, _ in group]):
                    if (
                        need(_on(run))
                        and _share_enough([words[id(edge)] for edge in run])
                        and all(self.is_outermost(edge) for edge in run)
                        and not any(_SENTENCE.search(edge.line.text) for edge in run)
                    ):
                        self.take(self.passed(run, need))

    def beside(self, edges: Iterable[_Edge]) -> None:
        """Lines at the height of what was found that stand on two pages: a header that names the chapter."""
        heights = defaultdict(list)
        for edge, why in self.found.values():
            if why == edge.side:
                heights[edge.side].append(edge.height)
        for found in heights.values():
            found.sort()

        def at_a_height_found(edge: _Edge) -> bool:
            found = heights[edge.side]
            k = bisect_left(found, edge.height - edge.near)
            return k < len(found) and found[k] <= edge.height + edge.near

        self.repeated(filter(at_a_height_found, self.left(edges)), lambda pages: pages >= 2)

    def outermost(self, at: int, side: str) -> list[_Edge]:
        """The lines of a page with nothing further out on that side but what was found."""
        page, lines = self.pages[at], self.ordered[at]
        found: list[_Edge] = []
        for line in lines if side == "header" else reversed(lines):
            if id(line) in self.found:
                continue
            edge = _edge(line, page, at, side)
            if found and (edge.height - found[0].height > NEAR or len(found) == LOOKED_AT):
                break
            found.append(edge)
        return [edge for edge in found if _can_go(edge.line)]

    def page_numbers(self) -> None:
        """Lines with nothing but a number, outermost on their pages, that go up with the pages. A number alone in
        a band that is the page's own needs no other, and in a document of one or two pages, nor does a line that
        shows what it is."""
        before: list[tuple[_Edge, str, int]] = []
        proven: dict[int, _Edge] = {}
        others: list[_Edge] = []
        for at, page in enumerate(self.pages):
            here = []
            sides = {side: self.outermost(at, side) for side in ("header", "footer")}
            for edge in (*sides["header"], *sides["footer"]):
                if not edge.line.text.strip() or (said := _page_number(edge.line.text)) is None:
                    continue
                kind, value, shows = said
                here.append((edge, kind, value))
                counted = False
                for other, its_kind, its_value in before:
                    if kind == its_kind and value - its_value in _steps(other, edge):
                        proven[id(other.line)], proven[id(edge.line)] = other, edge
                        counted = True
                own = kind == "digits" and value == page.number and len(sides[edge.side]) == 1
                if not counted and (own or (shows and len(self.pages) <= 2)) and _side(edge.line, page):
                    proven[id(edge.line)] = edge
                elif not counted:
                    others.append(edge)
            before = [one for one in before if at - one[0].at < STEP] + here
        years = [key for key, edge in proven.items() if _YEAR.fullmatch(edge.line.text.strip())]
        if len(years) < PAGES:  # 2025 on one page and 2026 on the next prove nothing
            for key in years:
                others.append(proven.pop(key))
        self.take(proven.values(), "page-number")
        heights = defaultdict(list)
        for edge in proven.values():
            heights[edge.side, edge.at].append(edge.height)
        for edge in others:  # a page number that was misread, or left out of the count
            near = (
                h
                for at in range(edge.at - STEP, edge.at + STEP + 1)
                for h in heights.get((edge.side, at), ())
            )
            if any(abs(height - edge.height) <= edge.near for height in near):
                self.take([edge], "page-number")

    # ---- what stays all the same

    def spare(self) -> None:
        """Take back what would be lost. The first page keeps a letterhead: a header of two lines or more, or one
        set larger than the text. And words, or a number, that stand nowhere else are kept once: in a header on
        its first page, in a footer on its last, where they stand in no sentence."""
        kinds = {"header": [], "footer": []}
        for edge, why in self.found.values():
            if why in kinds:
                kinds[why].append(edge)
        first = [edge for edge in kinds["header"] if edge.at == 0 and _side(edge.line, edge.page)]
        if len(first) > 1 or any(self.larger(edge.line) for edge in first):
            for edge in first:
                del self.found[id(edge.line)]
        told = Counter(n for edge, _ in self.found.values() for n in _NUMBER.findall(edge.line.text))
        only_there = self.words_only_there()
        seen: set[str] = set()
        for why, turn in (("header", 1), ("footer", -1)):
            for edge in sorted(kinds[why], key=lambda edge: turn * edge.at):
                key = id(edge.line)
                if key in self.found:
                    numbers = {n for n in _NUMBER.findall(edge.line.text) if (key, n) not in self.counting}
                    lost = {n for n in numbers if _tells(n) and self.numbers[n] <= told[n]}
                    if not edge.misread and not _upright(edge):
                        lost |= only_there.intersection(_words(edge.line.text))
                    if lost - seen:
                        del self.found[key]
                        self.spared.add(edge.line.id)
                        seen |= lost

    def words_only_there(self) -> set[str]:
        """The words of the headers and footers found that no other line has."""
        words = {
            word
            for edge, why in self.found.values()
            if why == edge.side
            for word in _words(edge.line.text)
            if not _PAGE_WORD.fullmatch(word)
        }
        for page in self.pages:
            for line in page.lines:
                if not words:
                    return words
                if id(line) not in self.found:
                    words.difference_update(_words(line.text))
        return words


def _upright(edge: _Edge) -> bool:
    """Whether a line stands in the margin beside the text, where a printer's marks stand."""
    return not edge.page.width or not (
        edge.line.box.x1 >= MARGIN * edge.page.width and edge.line.box.x0 <= (1 - MARGIN) * edge.page.width
    )


def _tells(number: str) -> bool:
    """Whether a number can say what a paper is about, as that of an account does."""
    return sum(map(str.isdigit, number)) >= 4 and not _YEAR.fullmatch(number)


def _steps(before: _Edge, after: _Edge) -> set[int]:
    """By how much the numbers of two pages differ: with the pages, or with the pages that hold text."""
    return {after.page.number - before.page.number, after.at - before.at}


def _counts(run: list[_Edge], numbers: list[set[str]], k: int, number: str) -> bool:
    """Whether a number of line `k` of a run counts the pages: the line of the page before holds one that is less
    by the pages between them, or that of the page after one that is more."""
    if len(number) > 9:
        return False
    for other in (k - 1, k + 1):
        if 0 <= other < len(run) and run[other].at != run[k].at:
            steps = _steps(run[other], run[k])  # below 0 for the page after
            if any(len(theirs) <= 9 and int(number) - int(theirs) in steps for theirs in numbers[other]):
                return True
    return False


def _share_enough(lines: list[list[str]]) -> bool:
    """Whether lines, given as their words, begin with the same two words or more, and those are at least half
    of most of the lines."""
    common = lines[0]
    for words in lines[1:]:
        common = common[
            : next((k for k, (a, b) in enumerate(zip(common, words, strict=False)) if a != b), len(words))
        ]
    if sum(any(map(str.isalpha, word)) for word in common) < 2:
        return False
    shared = sum(map(len, common))
    return sum(2 * shared >= sum(map(len, words)) for words in lines) * 2 > len(lines)


def _wide(page: Page) -> float:
    """The white space that sets a line of this page apart from the next: wider than between its lines."""
    lines = [line for line in page.lines if line.box]
    heights = [line.box.bottom - line.box.top for line in lines]
    gaps = [b.box.top - a.box.bottom for a, b in zip(lines, lines[1:], strict=False)]
    usual = [gap for gap in gaps if gap > 0]
    return max(
        APART * (statistics.median(heights) if heights else 0.0),
        WIDER * (statistics.median(usual) if len(usual) > 3 else 0.0),
    )


def marked(line: Line) -> bool:
    """Whether `mark` left the line out."""
    return bool(line.excluded) and line.excluded.startswith(REASON)


def _clear(document: Document) -> None:
    for line in document.lines():
        if marked(line):
            line.excluded = None
    document.flags = [flag for flag in document.flags if flag.rule != RULE]


def mark(document: Document, config: Config) -> set[str]:
    """Set `Line.excluded` on the running headers, footers and page numbers of a PDF, and say in a flag how many
    there are. Marking again gives the same. Returns the ids of those that stay once, for what only they say."""
    _clear(document)
    if document.source.format != "pdf" or not config.drop_furniture:
        return set()
    pages = [page for page in document.pages if page.height and any(line.box for line in page.lines)]
    if not pages:
        return set()
    marker = _Marker(pages)
    edges = [
        _edge(line, page, at, side)
        for at, page in enumerate(pages)
        for line in page.lines
        if line.box and _can_go(line) and line.text.strip() and (side := _side(line, page))
    ]
    _forgive_misreadings(edges)

    def need(on: int) -> bool:
        return _enough(on, len(pages))

    marker.repeated(edges, need)
    marker.begun_alike(edges, need)
    marker.beside(edges)
    marker.page_numbers()
    headed = {
        edge.at for edge in edges if edge.side == "header" and edge.line.box.top < BAND * edge.page.height
    }
    first = [
        edge
        for at, page in enumerate(pages)
        if at not in headed
        for edge in marker.outermost(at, "header")
        if edge.line.box.top < FIRST_LINE * page.height
    ]
    marker.repeated(first, need)
    marker.begun_alike(first, need)
    marker.spare()
    if not marker.found:
        return marker.spared
    counts = Counter(why for _, why in marker.found.values())
    for edge, why in marker.found.values():
        edge.line.excluded = REASON + why
    total = sum(counts.values())
    document.flags.append(
        Flag(
            rule=RULE,
            severity="review",
            message=f"{total} {'line is' if total == 1 else 'lines are'} left out of the chunks: headers "
            f"({counts['header']}), footers ({counts['footer']}) and page numbers ({counts['page-number']}).",
        )
    )
    return marker.spared
