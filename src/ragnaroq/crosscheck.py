"""Compare two readings of the same place. Agreement is decided by rule, not by confidence."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from .footnotes import MARK
from .model import Box
from .ocr import OcrLine

NEGATIONS = {"not", "no", "nor", "never", "without", "except", "unless", "neither", "none"}
EDGE = ".,;:'\"“”‘’"
TYPOGRAPHY = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "…": "..."})
COLUMN_GAP = 2  # two blocks side by side are columns when at least so many line heights lie between them
# Leaders and fill lines: ". . . . 24", "Name ________". Layout, not content.
LEADERS = re.compile(r"(?:[._-]\s?){3,}")


def normalise(text: str, fold: bool = True) -> str:
    """Case-folded, single-spaced. `fold` also applies compatibility folding (NFKC), which
    turns a superscript or a ligature into the plain characters; off, only NFC is used."""
    return " ".join(unicodedata.normalize("NFKC" if fold else "NFC", text).casefold().split())


def canonical(text: str) -> str:
    """The form two texts are compared in: Unicode-normalised, case-folded, single
    spaces, typographic quotes and dashes made plain, and runs of leader dots, rules
    and fill underscores removed. Nothing else is forgiven."""
    return normalise(LEADERS.sub(" ", text.translate(TYPOGRAPHY)))


# Checkboxes, bullets and stray form rules a reader may draw as characters: layout, not text
# when they stand alone. Inside a word a mark may stand for a character, so it stays.
LAYOUT_MARKS = re.compile(r"(?:^|(?<=\s))[☐□■☑☒▢◻◼▪●○◯|](?=\s|$)")


def without_marks(text: str) -> str:
    """`text` with layout marks replaced by spaces and whitespace collapsed."""
    return " ".join(LAYOUT_MARKS.sub(" ", text).split())


def shares_words(a: str, b: str, n: int) -> bool:
    """True when the canonical texts have `n` consecutive words in common."""
    first, second = canonical(a).split(), canonical(b).split()
    if n < 1 or len(first) < n or len(second) < n:
        return False
    grams = {tuple(first[i : i + n]) for i in range(len(first) - n + 1)}
    return any(tuple(second[i : i + n]) in grams for i in range(len(second) - n + 1))


def letters(text: str) -> str:
    """Only the letters and digits, case-folded: two readings that differ in nothing
    else differ only in spacing, punctuation or symbols."""
    return "".join(ch for ch in normalise(text) if ch.isalnum())


def _words(text: str, fold: bool = True) -> list[str]:
    """The words of a text without the punctuation around them."""
    words = []
    for word in normalise(text, fold).split():
        word = word.strip(EDGE)
        if word.count("(") > word.count(")"):
            word = word.lstrip("(")
        if word.count(")") > word.count("("):
            word = word.rstrip(")")
        words.append(word)
    return words


def _is_critical(word: str) -> bool:
    return any(ch.isdigit() for ch in word) or word in NEGATIONS


def critical_tokens(text: str, fold: bool = True) -> Counter:
    """Tokens where one wrong character changes the meaning: anything with a digit
    (amounts, dates, section and instrument numbers) and negations. With `fold` off,
    "80¹" is not "801"."""
    return Counter(word for word in _words(text, fold) if _is_critical(word))


def _apart(first: str, second: str) -> tuple[Counter, Counter]:
    """The critical tokens that each text has and the other has not.

    A footnote mark in the first text is no part of its number. The second reader may have missed it, or have
    read it as its digits, on the number or after a space, or as another sign: for "2024⁴", all of "2024",
    "20244", "2024 4" and "2024*" say the same."""
    a, b = critical_tokens(MARK.sub("", first)), critical_tokens(second)
    a, b = a - b, b - a
    for word in first.split():
        marks = list(MARK.finditer(word))
        if not marks or not b:
            continue
        number = "".join(_words(MARK.sub("", word)))
        seen = "".join(_words(word))
        if len(marks) == 1 and not b[seen]:
            before, after = (
                re.escape(normalise(part)) for part in (word[: marks[0].start()], word[marks[0].end() :])
            )
            sign = re.compile(rf"{before}[^\w\s]{{1,3}}{after}")
            seen = next((token for token in b if sign.fullmatch(token)), seen)
        if b[seen] and (a[number] or not _is_critical(number)):
            b[seen] -= 1
            a[number] -= 1
        elif b[alone := "".join(_words(" ".join(mark[0] for mark in marks)))]:
            b[alone] -= 1
        a, b = +a, +b
    return a, b


def _same_letters(first: str, second: str) -> bool:
    """Whether two texts have the same letters and digits. The second may lack any footnote mark of the first."""
    wanted = letters(second)
    if letters(first) == wanted:
        return True
    places, start = {0}, 0  # how far the second text can be read by now, for each choice of marks
    for mark in MARK.finditer(first):
        text, digits = letters(first[start : mark.start()]), letters(mark[0])
        places = {place + len(text) for place in places if wanted.startswith(text, place)}
        places |= {place + len(digits) for place in places if wanted.startswith(digits, place)}
        start = mark.end()
    rest = letters(first[start:])
    return any(wanted[place:] == rest for place in places)


@dataclass(frozen=True)
class Agreement:
    similarity: float
    critical_equal: bool
    only_first: tuple[str, ...]
    only_second: tuple[str, ...]

    letters_equal: bool = True  # the same letters and digits, whatever the spacing and punctuation

    def agrees(self, min_similarity: float, same_letters: bool = False) -> bool:
        return (
            self.critical_equal
            and self.similarity >= min_similarity
            and (self.letters_equal or not same_letters)
        )


def compare(first: str, second: str) -> Agreement:
    if MARK.search(second) and not MARK.search(first):  # what is said of a mark holds for either text
        a = compare(second, first)
        return replace(a, only_first=a.only_second, only_second=a.only_first)
    a, b = _apart(first, second)
    plain = MARK.sub("", first)
    ratios = [
        SequenceMatcher(None, normalise(text), normalise(second)).ratio()
        for text in ((first,) if plain == first else (first, plain))
    ]
    return Agreement(
        similarity=round(max(ratios), 4),
        critical_equal=not a and not b,
        only_first=tuple(sorted(a.elements())),
        only_second=tuple(sorted(b.elements())),
        letters_equal=_same_letters(first, second),
    )


def to_points(line: OcrLine, dpi: int) -> Box:
    scale = 72 / dpi
    x0, top, x1, bottom = (value * scale for value in line.box)
    return Box(x0=x0, top=top, x1=x1, bottom=bottom)


def lies_in(other: Box, box: Box, margin: float = 2.0) -> bool:
    """Whether the centre of `other` falls in `box`."""
    return (
        box.x0 - margin <= (other.x0 + other.x1) / 2 <= box.x1 + margin
        and box.top - margin <= (other.top + other.bottom) / 2 <= box.bottom + margin
    )


def _inside(box: Box, readings: list[tuple[Box, OcrLine]]) -> list[tuple[Box, OcrLine]]:
    """The OCR lines whose centre falls in `box`, from left to right."""
    return sorted((pair for pair in readings if lies_in(pair[0], box)), key=lambda pair: pair[0].x0)


def text_inside(box: Box, readings: list[tuple[Box, OcrLine]]) -> OcrLine | None:
    """The other engine's reading of the same line: OCR lines whose centre falls in `box`,
    joined left to right. None when the other engine found nothing there."""
    inside = _inside(box, readings)
    if not inside:
        return None
    scores = [line.confidence for _, line in inside if line.confidence is not None]
    return OcrLine(
        text=" ".join(line.text for _, line in inside),
        box=(0, 0, 0, 0),
        confidence=round(sum(scores) / len(scores), 1) if scores else None,
    )


def columns_inside(box: Box, readings: list[tuple[Box, OcrLine]]) -> int:
    """In how many columns the other engine found this line: 1 unless it has parts of different blocks, side by
    side, with a gap of twice the line's height between them. A part of one word is none: a number or a label in
    front of its text belongs to it, although an engine may give it a block of its own."""
    count, before, end = 1, None, 0.0
    for other, line in _inside(box, readings):
        if sum(any(ch.isalnum() for ch in word) for word in line.text.split()) < 2:
            continue
        apart = other.x0 - end >= COLUMN_GAP * (box.bottom - box.top)
        if before is not None and line.block not in (None, before) and apart:
            count += 1
        before, end = line.block, max(end, other.x1)
    return count
