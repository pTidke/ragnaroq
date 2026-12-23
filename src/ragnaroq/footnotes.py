"""Small raised digits: footnote marks and powers, as in "2024⁴" and "100 m²".

On a page such a digit is an ordinary digit in small type that stands higher than its line. Read as it is, it
becomes a part of what stands before it: "20244". The PDF reader writes it as a superscript digit instead, and
whatever looks for numbers or words reads past it."""

import re
from collections.abc import Sequence

DIGITS = "0123456789"
SUPERSCRIPT = "⁰¹²³⁴⁵⁶⁷⁸⁹"
RAISED = str.maketrans(DIGITS, SUPERSCRIPT)
_BLANK = str.maketrans(SUPERSCRIPT, " " * len(SUPERSCRIPT))
# One mark, or several with commas or a dash between them: "³", "¹,³", "²–⁴".
MARK = re.compile(rf"[{SUPERSCRIPT}]+(?:[,–-][{SUPERSCRIPT}]+)*")
# Measured on public PDFs: every digit in smaller type right after a larger character was a mark, of 0.6 to 0.7
# of its size, with its foot 0.4 of the size higher or more. One that stands on the line comes out 0.1 higher at
# most, since a box reaches below the baseline in proportion to the type.
SMALL = 0.75
HIGH = 0.2
_FRACTION = "/⁄∕"


def blanked(text: str) -> str:
    """`text` with a space for each superscript digit: every other character keeps its place."""
    return text.translate(_BLANK)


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
