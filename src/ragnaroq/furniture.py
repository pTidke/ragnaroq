"""What the pages of a PDF repeat: running headers, footers and the numbers of the pages.

They belong to the layout. In a chunk they stand in the middle of a sentence that runs over two pages. A line found
here gets the reason in `Line.excluded` and stays in document.json, with its place; no export shows it.

A line of the text that is left out is worse than a header that stays. So a line must pass every check below,
and stays when one of them is not sure. The words of a line do not say that it is a header, only how it repeats
does. What changes in it from page to page can be the number of the page, when the line shows that it is, what a
heading of the text says too, or what the page before said already. And what only headers or footers say stays once.
What somebody typed into a form always stays: many forms ask for the same name at the top of every page.
"""

import math
import re
import statistics
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property, lru_cache
from itertools import pairwise

from . import forms, headings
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
WIDE = 1.5  # a line that takes this much more room than its words do holds wide white space

_DIGITS = re.compile(r"\d+")
_JOINS = ".,:/‐‑–-"  # what joins the parts of one number
_NUMBER = re.compile(rf"\d+(?:[{_JOINS}]\d+)*")
_YEAR = re.compile(r"(?:19|20)\d\d")
_COUNTED = re.compile(r"0\d{3,}")  # "Frm 00082", "ABC-000123"
_SECTION = re.compile(r"(?=(?:\D*\d){3})\d+(?:[.‐‑–-]\d+)+")  # the number of a section: "200.307"
_SENTENCE = re.compile(r"[.,;:]\W*$")
_PAGE = r"(?:pages?|pp?|pg|slide|sheet|folio|seite|blatt|página|pagina|pág|पृष्ठ)"
_OF = r"(?:of|/|von|de|di|sur|van)"
_EDGE = r"[-‐‑–—|/\[\]()<>·•.:,]*"
_PAGE_NUMBER = re.compile(
    rf"{_EDGE}(?P<word>{_PAGE})?{_EDGE}"
    rf"(?P<part>[a-z]{{1,3}}[-‐‑–])?(?:(?P<digits>\d{{1,4}})|(?P<roman>[ivxlcdm]{{1,15}}))"
    rf"(?:{_OF}(?P<total>\d{{1,4}}))?{_EDGE}(?P<after>{_PAGE})?{_EDGE}"
)
_AFTER_A_WORD = re.compile(rf"(?<![^\W\d_]){_PAGE}$")  # asked where the last word before a number ends
_PAGE_LETTERS = 8  # no word for a page is longer
_TOTAL = re.compile(rf"\s*{_OF}\s*\d+")
_SIGNS = "|-‐‑–—•·"  # what stands between a header and the number of the page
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


def _tokens(text: str) -> tuple[str, ...]:
    """The words and numbers of a text, without what stands around them."""
    return tuple(token for part in _folded(text).split() if (token := _AROUND.sub("", part)))


def _is_label(token: str) -> bool:
    """Whether a word can stand before the name of a chapter: "2", "II", "A", as in "Chapter 2: Berths"."""
    return any(map(str.isdigit, token)) or len(token) == 1 or bool(_ROMAN.fullmatch(token))


def _ems(text: str) -> float:
    """About how wide a text is, in the size of its type."""
    return sum(
        0.28 if c.isspace() else 0.7 if c.isupper() else 0.5 if c.isalpha() else 0.55 if c.isdigit() else 0.3
        for c in text
    )


def _roman(text: str) -> int | None:
    if not text or not _ROMAN.fullmatch(text):
        return None
    values = [_ROMAN_VALUES[letter] for letter in text]
    return sum(-v if v < after else v for v, after in zip(values, [*values[1:], 0], strict=True))


def _page_number(text: str) -> tuple[str, int, bool, bool, int | None] | None:
    """What a line says that holds nothing but the number of its page: the kind of number, its value, whether a word
    for page stands with it, whether a sign does ("- 3 -"), and the number of all pages, if it has that ("3/12").
    None for any other line."""
    if len(text) > 60 or not (found := _PAGE_NUMBER.fullmatch(bare := "".join(_folded(text).split()))):
        return None
    digits, roman, total = found["digits"], found["roman"], found["total"]
    value = int(digits) if digits else _roman(roman)
    if value is None:
        return None
    kind = f"{found['part'] or ''}{'digits' if digits else 'roman'}"
    has_word = bool(digits and (found["word"] or found["after"]))
    return kind, value, has_word, bool(digits) and bare != digits, int(total) if total else None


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
    """On scans, give a line the form of the header that it differs from in a letter of ten or less, where the pages
    before and after it have that header at its height. With the header on one side only, or on neither, a line can be
    another name: "Exhibit B"."""
    levels: dict[tuple[str, int], list[_Edge]] = defaultdict(list)
    for edge in sorted(edges, key=lambda edge: edge.height):
        levels[edge.side, edge.at].append(edge)

    def forms(edge: _Edge, turn: int) -> set[str]:
        found = set()
        for at in range(edge.at + turn, edge.at + turn * (STEP + 1), turn):
            beside = levels.get((edge.side, at), [])
            start = bisect_left(beside, edge.height - edge.near, key=lambda other: other.height)
            found |= {
                other.form for other in beside[start : start + 4] if other.height <= edge.height + edge.near
            }
        return found

    misread = []
    for edge in edges:
        if edge.page.kind == "scanned":
            before, after = forms(edge, -1), forms(edge, 1)
            if edge.form not in before | after:
                misread += [(edge, form) for form in sorted(before & after) if _alike(form, edge.form)][:1]
    for edge, form in misread:
        edge.form, edge.misread = form, True


class _Marker:
    """What is found in one document, and the checks that a line must pass."""

    def __init__(self, pages: list[Page]):
        self.pages = pages
        self.found: dict[int, tuple[_Edge, str]] = {}  # by the identity of the line
        self.repeating: set[int] = set()  # what stands on enough pages, whatever the other checks say
        self.counting: dict[int, set[str]] = defaultdict(set)  # the numbers of each line that are its page's
        # what each line does not share with those it was found with
        self.changing: dict[int, tuple[str, ...]] = {}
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

    @cached_property
    def em(self) -> float:
        """How wide the type of the text is, against what `_ems` says."""
        lines = [
            line for at, page in enumerate(self.pages) for line in self.ordered[at] if not _side(line, page)
        ]
        shares = [_width(line) for line in lines[:: len(lines) // 500 + 1]]
        return statistics.median([share for share in shares if share] or [1.0])

    @cached_property
    def titles(self) -> dict[tuple[str, ...], list[int]]:
        """The lines that say a thing and nothing else, with or without a label before it ("Chapter 2: Berths"), and
        those that begin with the number of a section ("200.307 Berths")."""
        found: dict[tuple[str, ...], list[int]] = defaultdict(list)
        for page in self.pages:
            for line in page.lines:
                tokens = _tokens(line.text[:300])
                if tokens and _SECTION.fullmatch(tokens[0]) and len(tokens) > 1:
                    found[tokens[:1]].append(id(line))
                for k in range(min(4, len(tokens))):
                    if not k or _is_label(tokens[k - 1]):
                        found[tokens[k:]].append(id(line))
        return found

    def is_heading(self, said: tuple[str, ...], own: Collection[int] = ()) -> bool:
        """Whether a line that stays, and is none of `own`, says this as a heading does."""
        return any(key not in self.found and key not in own for key in self.titles.get(said, ()))

    def shows_the_page(self, edge: _Edge, number: re.Match) -> bool:
        """Whether a number between other words is shown as that of the page: after a word for page, in a footer with
        zeros before it, as a printer or a stamp counts, or at an end of the line and apart from the words, by a sign
        or by wide white space."""
        text, (start, end) = number.string, number.span()
        # A line may hold thousands of numbers. Each is asked for what stands right beside it, and never for the
        # line from its start, which would take the square of their number.
        word = start
        while word and not (text[word - 1].isalnum() or text[word - 1] == "_"):
            word -= 1
        if _AFTER_A_WORD.search(text, max(0, word - _PAGE_LETTERS), word):
            return True
        if edge.side == "footer" and _COUNTED.fullmatch(number.group()):
            return True
        if total := _TOTAL.match(text, end):
            end = total.end()
        # What stands on the left without the blanks at its end, and on the right without those at its start.
        while start and text[start - 1].isspace():
            start -= 1
        while end < len(text) and text[end].isspace():
            end += 1
        left, right = text[max(0, start - 2) : start], text[end : end + 2]
        signs = (
            left[-1:] in _SIGNS and not left[-2:-1].strip(),
            right[:1] in _SIGNS and not right[1:2].strip(),
        )
        first, last = _word_ends(text)
        if first < start and last >= end:  # words on both sides
            return all(signs)
        apart = signs[0] if first < start else signs[1] and bool(right)
        return apart or _width(edge.line) > WIDE * self.em

    def what_changes(self, run: list[_Edge]) -> list[tuple[str, ...]]:
        """The numbers of each line of a run that are not on all its lines and are not shown as that of the page."""
        numbers = [set(_DIGITS.findall(_folded(edge.line.text))) for edge in run]
        always = set.intersection(
            *([said for edge, said in zip(run, numbers, strict=True) if not edge.misread] or numbers)
        )
        values = _values(numbers)
        changing = []
        for k, edge in enumerate(run):
            found = []
            for number in _NUMBER.finditer(_folded(edge.line.text)):
                whole, parts = number.group(), _DIGITS.findall(number.group())
                if always.issuperset(parts) or (edge.misread and _in_a_word(number)):
                    continue
                if (
                    len(parts) < 3
                    and not _YEAR.fullmatch(whole)
                    and all(_counts(run, values, k, digits) for digits in parts if digits not in always)
                    and self.shows_the_page(edge, number)
                ):
                    self.counting[id(edge.line)].add(whole)
                else:
                    found.append(whole)
            changing.append(tuple(found))
        return changing

    def says(self, edge: _Edge, skip: slice = slice(None)) -> tuple[str, ...]:
        """The words of a line, or of a part of them, without the number of the page."""
        text = " ".join(_folded(edge.line.text).split()[skip])
        counting = self.counting.get(id(edge.line), ())
        # A line may hold thousands of such numbers, and these may be a few of its words: only those that stand
        # in them are looked for. Taking one out puts none in that was not there.
        there = _numbers_in(text) if counting else ()
        for number in counting:
            if number in there:
                shown = rf"(?:(?<![^\W\d_]){_PAGE}\W*)?(?<!\d){re.escape(number)}(?!\d)(?:{_TOTAL.pattern})?"
                text = re.sub(shown, " ", text)
        return _tokens(text)

    def without_news(self, run: list[_Edge], changing: list[tuple[str, ...]]) -> list[_Edge]:
        """The lines of a run in which nothing changes but what a heading says too, or what a line before it said
        already: the page before for a header, the page after for a footer. `changing` holds what changes in each."""
        turn, own = 1 if run[0].side == "header" else -1, {id(edge.line) for edge in run}
        said: set[tuple[str, ...]] = {()}
        known = []
        for edge, change in sorted(zip(run, changing, strict=True), key=lambda one: turn * one[0].at):
            if change in said or self.is_heading(change, own):
                known.append(edge)
            said.add(change)
            self.changing[id(edge.line)] = change
        return known

    def take_run(self, run: list[_Edge], need, rest: slice | None = None) -> None:
        """Take the lines of a run that can go, none when too few pages have it (`need` says how many are enough) or
        when most of its lines have news: a header says the same on the pages of a chapter. `rest` says which words
        of the lines are not the same; without it only numbers are not."""
        if not need(_on(run)) or self.is_title(run):
            return
        if sum(map(self.stands_apart, run)) * 2 <= len(run):
            return
        changing = self.what_changes(run)
        if rest:  # and the numbers in the words that all lines share
            words = [self.says(edge, rest) for edge in run]
            changing = [
                (*(n for n in numbers if n not in said), *said)
                for numbers, said in zip(changing, words, strict=True)
            ]
        known = self.without_news(run, changing)
        if len(known) * 2 >= len(run):
            self.take(known)
            self.spared.update(edge.line.id for edge in self.left(run))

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
            self.take_run(run, need)

    def begun_alike(self, edges: Iterable[_Edge], need) -> None:
        """Lines at one height that begin, or end, with the same words: "Harbour Rules: Berths". They must be the first
        or the last line of their pages, and none may be a sentence."""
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
                        and (shared := _shared([words[id(edge)] for edge in run]))
                        and all(self.is_outermost(edge) for edge in run)
                        and not any(_SENTENCE.search(edge.line.text) for edge in run)
                    ):
                        self.take_run(run, need, slice(shared, None) if turn == 1 else slice(-shared))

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
        a band that is the page's own needs no other. In a document of one or two pages, nor does one that a sign
        stands with ("- 1 -"), or any that a word for page does. One set larger than the text is a heading."""
        before: list[tuple[_Edge, str, int]] = []
        proven: dict[int, _Edge] = {}
        others: list[_Edge] = []
        for at, page in enumerate(self.pages):
            here = []
            sides = {side: self.outermost(at, side) for side in ("header", "footer")}
            for edge in (*sides["header"], *sides["footer"]):
                if self.larger(edge.line) or not edge.line.text.strip():
                    continue
                if (said := _page_number(edge.line.text)) is None:
                    continue
                kind, value, has_word, has_sign, total = said
                here.append((edge, kind, value))
                counted = False
                for other, its_kind, its_value in before:
                    if kind == its_kind and value - its_value in _steps(other, edge):
                        proven[id(other.line)], proven[id(edge.line)] = other, edge
                        counted = True
                own = kind == "digits" and value == page.number and total in (None, self.pages[-1].number)
                alone = len(sides[edge.side]) == 1
                if len(self.pages) <= 2:
                    own, alone = own or has_word, alone or has_word or has_sign
                if not counted and own and alone and _side(edge.line, page):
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
        set larger than the text. And what only headers or footers say stays once."""
        found = [edge for edge, why in self.found.values() if why == edge.side]
        first = [
            edge for edge in found if edge.side == "header" and edge.at == 0 and _side(edge.line, edge.page)
        ]
        if len(first) > 1 or any(self.larger(edge.line) for edge in first):
            for edge in first:
                del self.found[id(edge.line)]
        # each header from its first page on, each footer from its last page back
        found.sort(key=lambda edge: (edge.side == "footer", edge.at if edge.side == "header" else -edge.at))
        groups: dict[tuple, list[_Edge]] = defaultdict(list)
        for edge in found:
            if id(edge.line) in self.found and not _upright(edge):
                groups[edge.side, edge.form, self.changing.get(id(edge.line), ())].append(edge)
        self.keep_names(groups)
        self.keep_words(groups)

    def keep(self, group: list[_Edge]) -> None:
        """Keep the first line of a header that stands where one text ends and another begins."""
        group = [edge for edge in group if not edge.misread] or group
        edge = next((edge for edge in group if not self.is_in_a_sentence(edge)), group[0])
        del self.found[id(edge.line)]
        self.spared.add(edge.line.id)

    def is_in_a_sentence(self, edge: _Edge) -> bool:
        """Whether a sentence, or a table, goes on over the end of a page and the line stands there."""
        after = edge.at + (edge.side == "footer")
        if not 0 < after < len(self.pages):
            return False
        above, below = (
            next((line for line in lines if line.text.strip() and id(line) not in self.found), None)
            for lines in (reversed(self.pages[after - 1].lines), self.pages[after].lines)
        )
        if not above or not below:
            return False
        return bool(above.table_id and below.table_id) or headings.runs_on(above.text, below.text)

    @staticmethod
    def reach(group: list[_Edge]) -> int:
        """How many pages a header runs over. One that stands on every second page, as in a book, has two for each."""
        at = sorted(edge.at for edge in group)
        return at[-1] - at[0] + min(2, min((b - a for a, b in pairwise(at)), default=1))

    def keep_names(self, groups: dict[tuple, list[_Edge]]) -> None:
        """Keep once what does not stand on the pages of the whole document, and that no heading of the text says:
        the name of a chapter, or of the person whom a page is about."""
        kept: set[tuple[str, ...]] = set()
        for (*_, change), group in groups.items():
            whole = self.says(next((edge for edge in group if not edge.misread), group[0]))
            names = {whole, change} - {()}
            if (
                whole
                and self.reach(group) < ON_EVERY_PAGE * len(self.pages)
                and not names & kept
                and not any(map(self.is_heading, names))
            ):
                self.keep(group)
                kept |= names

    def keep_words(self, groups: dict[tuple, list[_Edge]]) -> None:
        """Keep once the words, and the long numbers, that stand nowhere else."""
        told = Counter(n for edge, _ in self.found.values() for n in _NUMBER.findall(edge.line.text))
        only_there = self.words_only_there()
        seen: set[str] = set()
        for group in groups.values():
            group = [edge for edge in group if id(edge.line) in self.found]
            if not (edge := next((edge for edge in group if not edge.misread), None)):
                continue
            counting = self.counting.get(id(edge.line), ())
            numbers = {n for n in _NUMBER.findall(edge.line.text) if n not in counting}
            lost = {n for n in numbers if _tells(n) and self.numbers[n] <= told[n]}
            lost |= only_there.intersection(_words(edge.line.text))
            if lost - seen:
                self.keep(group)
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


def _numbers_in(text: str) -> set[str]:
    """Every number of one part or of two that stands in a text with no digit before or after it: in "3-4 of 12"
    these are 3, 4, 12 and 3-4."""
    runs = list(_DIGITS.finditer(text))
    found = {run.group() for run in runs}
    for one, other in pairwise(runs):
        if other.start() - one.end() == 1 and text[one.end()] in _JOINS:
            found.add(text[one.start() : other.end()])
    return found


def _values(numbers: list[set[str]]) -> list[set[int]]:
    """The numbers of each line of a run that can count pages, as numbers: one of more than nine digits counts
    none."""
    return [{int(number) for number in said if len(number) <= 9} for said in numbers]


def _counts(run: list[_Edge], values: list[set[int]], k: int, number: str) -> bool:
    """Whether a number of line `k` of a run counts the pages: the line of the page before holds one that is less
    by the pages between them, or that of the page after one that is more. `values` are the numbers of each line
    (`_values`): a line may hold thousands, so the one that is looked for is looked up."""
    if len(number) > 9:
        return False
    for other in (k - 1, k + 1):
        if 0 <= other < len(run) and run[other].at != run[k].at:
            steps = _steps(run[other], run[k])  # below 0 for the page after
            if any(int(number) - step in values[other] for step in steps):
                return True
    return False


@lru_cache(maxsize=2)
def _word_ends(text: str) -> tuple[int, int]:
    """Where the first and the last character of a line stand that are no sign between a header and its number
    and no blank: its length and -1 when it has none. It is asked for each number of a line, and found once."""
    return len(text) - len(text.lstrip(_SIGNS + " ")), len(text.rstrip(_SIGNS + " ")) - 1


def _shared(lines: list[list[str]]) -> int:
    """With how many same words lines, given as their words, begin: two or more that are at least half of most of the
    lines. 0 when they share less."""
    common = lines[0]
    for words in lines[1:]:
        common = common[
            : next((k for k, (a, b) in enumerate(zip(common, words, strict=False)) if a != b), len(words))
        ]
    if sum(any(map(str.isalpha, word)) for word in common) < 2:
        return 0
    size = sum(map(len, common))
    return len(common) if sum(2 * size >= sum(map(len, words)) for words in lines) * 2 > len(lines) else 0


def _width(line: Line) -> float:
    """How wide a line is, against how wide its words are, about."""
    size = line.font_size or line.box.bottom - line.box.top
    return (line.box.x1 - line.box.x0) / max(0.01, size * _ems(line.text))


def _in_a_word(number: re.Match) -> bool:
    """Whether a letter stands right beside a number: OCR can read "Ru1es" for "Rules"."""
    text, (start, end) = number.string, number.span()
    return text[start - 1 : start].isalpha() or text[end : end + 1].isalpha()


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
