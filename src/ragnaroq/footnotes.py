"""Small raised digits: footnote marks and powers, as in "2024⁴" and "100 m²".

On a page such a digit is an ordinary digit in small type that stands higher than its line. Read as it is, it
becomes a part of what stands before it: "20244". The PDF reader writes it as a superscript digit instead, and
whatever looks for numbers reads past it. A search has it as a word of its own after a number.

A Word, PowerPoint, Excel, HTML or Markdown file says which of its text is raised and which is lowered, and
`written` writes a raised number in the same way, and a lowered one that would run into a number in subscript
digits."""

import re
from collections.abc import Iterable, Sequence

DIGITS = "0123456789"
SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹"
SUBSCRIPT = "₀₁₂₃₄₅₆₇₈₉"
RAISED = str.maketrans(DIGITS, SUPERSCRIPT)
_SET_LOW = str.maketrans(DIGITS, SUBSCRIPT)
_DIGITS = frozenset(DIGITS)
# How a file sets a text, for `written`: raised (True), on the line (False), or lowered.
LOWERED = -1
_BLANK = str.maketrans(SUPERSCRIPT, " " * len(SUPERSCRIPT))
# One mark, or several with commas or a dash between them: "³", "¹,³", "²–⁴".
MARK = re.compile(rf"[{SUPERSCRIPT}]+(?:[,–-][{SUPERSCRIPT}]+)*")
_AFTER_DIGIT = re.compile(rf"(?<=[0-9]){MARK.pattern}")
_RUN = re.compile(rf"[{SUPERSCRIPT}]*")
_LOWERED = str.maketrans(SUPERSCRIPT, DIGITS)
# Measured on public PDFs: every digit in smaller type right after a larger character was a mark, of 0.6 to 0.7
# of its size, with its foot 0.4 of the size higher or more. One that stands on the line comes out 0.1 higher at
# most, since a box reaches below the baseline in proportion to the type.
SMALL = 0.75
HIGH = 0.2
_FRACTION = "/⁄∕"
# What a file says is raised is a number when it is digits, with a sign before them or not, or several such with
# a comma, a point or a dash between them: "1", "1, 2", "2–4", "-6", "2.5".
_NUMBER = re.compile(r"[+−–-]?[0-9]+(?:[.,–-] ?[0-9]+)*")


def blanked(text: str) -> str:
    """`text` with a space for each superscript digit: every other character keeps its place."""
    return text.translate(_BLANK)


def raised_at(text: str, place: int) -> str:
    """The raised digits that stand at `place`, as ordinary ones: "99" for the end of "$5⁹⁹"."""
    return _RUN.match(text, place)[0].translate(_LOWERED)


def apart(text: str) -> str:
    """`text` for a search: the raised digits after a digit are a number of their own, such as the cents of "$5⁹⁹" or
    the power of "10⁶". Those after a letter or a mark are left out."""
    return blanked(_AFTER_DIGIT.sub(lambda mark: f" {mark[0].translate(_LOWERED)} ", text))


def _is_raised(char: dict, base: dict) -> bool:
    """Whether the character stands above the line that `base`, which is before it, stands on."""
    if not (char.get("upright", True) and base.get("upright", True)):
        return False
    size = base["size"]
    return char["size"] <= SMALL * size and base["bottom"] - char["bottom"] >= HIGH * size


def marked(text: str, chars: Sequence[dict]) -> tuple[str, list[dict]]:
    """A line's text with its raised digits as superscript digits, and the characters that these are.

    `chars` are the line's characters as pdfplumber gives them, one for each letter of `text` but the spaces.
    A digit is raised against the last character before it that stands on the line, with no space between them.
    So the number in front of a note stays as it is. So do the upper half of a fraction, and a number with
    letters, such as the power "2n"."""
    places = [n for n, letter in enumerate(text) if not letter.isspace()]
    if len(places) != len(chars):
        return text, []
    letters, found = list(text), []
    base: dict | None = None  # what stands on the line, with only `group` after it
    group: list[tuple[int, dict]] = []

    def close(after: str) -> None:
        raised = [(place, char) for place, char in group if text[place] in DIGITS]
        if after not in _FRACTION and not any(text[place].isalpha() for place, _ in group):
            for place, char in raised:
                letters[place] = text[place].translate(RAISED)
                found.append(char)
        group.clear()

    for n, (place, char) in enumerate(zip(places, chars, strict=True)):
        if not char["size"]:
            continue  # text that nobody sees
        if n and place != places[n - 1] + 1:
            close(" ")
            base = None
        if base is not None and _is_raised(char, base) and text[place] not in _FRACTION:
            group.append((place, char))
        else:
            close(text[place])
            base = char
    close(" ")
    return "".join(letters), found


def _spans(parts: Iterable[tuple[str, bool | int]]) -> tuple[str, list[list[int]], list[list[int]]]:
    """The text of `parts`, and where its raised and its lowered parts stand in it, each as a start and an end.
    Parts of one kind that follow each other are one."""
    pieces, raised, lowered, length = [], [], [], 0
    for piece, level in parts:
        if not piece:
            continue
        if level:
            spans = raised if level > 0 else lowered
            if spans and spans[-1][1] == length:
                spans[-1][1] += len(piece)
            else:
                spans.append([length, length + len(piece)])
        pieces.append(piece)
        length += len(piece)
    return "".join(pieces), raised, lowered


def written(parts: Iterable[tuple[str, bool | int]]) -> str:
    """The text of `parts`, each a text and how its file sets it: raised (True), as `<sup>` does in HTML and a
    superscript run in Word, on the line (False), or lowered (`LOWERED`). Parts of one kind that follow each other
    are one.

    As on the page of a PDF, a raised number right after a word or a number is written in superscript digits:
    "5,000¹" and "10⁶", not "5,0001" and "106". Whatever else is raised stays as the file has it: letters, such as
    "st" and the power "2n"; what goes on the number before it, such as the cents of "$12.99"; the upper half
    of a fraction; and a number after a blank, which runs into nothing.

    The upper half of a fraction right after a digit is written raised all the same, since it would run into the
    whole number before it: "2¹⁄₂", not "21⁄2". A lowered number is written in subscript digits where it would
    run into a number: right after a digit or right before one ("5₁₀" and "log₂8", not "510" and "log28"), and
    as the lower half of a fraction whose upper half is written raised. One that touches no digit stays as the
    file has it ("H2O"), and so does whatever else is lowered. The slash of a fraction may be set with either
    of its halves: it is no part of the number."""
    text, raised, lowered = _spans(parts)
    if not (raised or lowered):
        return text  # nearly every text
    letters = list(text)
    for start, end in raised:
        end = start + len(text[start:end].rstrip())
        if end - start > 1 and text[end - 1] in _FRACTION:  # the slash, set with the upper half
            end -= 1
        if (
            start
            and not text[start - 1].isspace()
            and _NUMBER.fullmatch(text, start, end)
            and (text[start - 1] in _DIGITS or not text.startswith(tuple(_FRACTION), end))
        ):
            letters[start:end] = text[start:end].translate(RAISED)
    for start, end in lowered:
        end = start + len(text[start:end].rstrip())
        if end - start > 1 and text[start] in _FRACTION:  # the slash, set with the lower half
            start += 1
        if _NUMBER.fullmatch(text, start, end) and (
            text[start - 1 : start] in _DIGITS
            or text[end : end + 1] in _DIGITS
            # the lower half of a fraction whose upper half is written raised
            or (start > 1 and text[start - 1] in _FRACTION and letters[start - 2] in SUPERSCRIPT)
        ):
            letters[start:end] = text[start:end].translate(_SET_LOW)
    return "".join(letters)
