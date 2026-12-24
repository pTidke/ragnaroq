"""Words that the end of a line divides.

The lines of a PDF are those of the print. "infor-" at the end of one and "mation" at the start of the next are one
word, and in "well-" and "known" the hyphen is part of the word. The paragraphs and the Markdown put both together
here. The lines keep their text, and a chunk with a word whose hyphen was left out names RULE.

Which it is, the document's own words say: does it write the word elsewhere, and how? For the others there is a
rule that was chosen by measurement, on the Federal Register, the CFR and a public law (docs/superpowers/specs/
2026-12-23-pdf-text-in-order-design.md, L3).
"""

import re
from collections import Counter
from functools import cached_property

from ..model import Document, Line
from ..structure import ITEM, same_script

RULE = "chunk.joined-word"
SOFT = "\u00ad"  # the hyphen of a file that knows where a word may be divided
HYPHENS = "-\u2010\u2011" + SOFT
# First halves that keep their hyphen: "self-employed", "five-year".
KEPT = frozenset(
    "self well non half cross high low long short full third one two three four five six seven eight nine ten".split()
)
# A word of so few letters is not divided at the end of a line, in none of 7,461 cases there: "AB-CD" is a code.
SHORT = 5
# A word that joins a part of a word to a later one, as in "medium- and long-term". So does a single letter: "pre- y
# posguerra". The French "et" is not here, as it ends words too: "budg-et".
JOINING = frozenset("and or nor to und oder bis".split())
# With no word to go by, a document divides words when this many of its lines, and this share, end in a hyphen.
# In the CFR 25 lines of 100 do, in a public law 9, and in the Federal Register, which divides no words, 1.
FEW, SHARE = 3, 0.04
# When the words of a document decide so few of so many, the lines do not belong together: columns that were read
# across. On a page of the CFR they decide six of ten, and on the same page read across less than one of ten.
MANY, SURE = 10, 0.25
REACH = 100  # the characters around a line's end that are looked at: a word is not longer

_ADDRESS = re.compile(r"@|://|www\.|\w\.\w+/")
_ONE_KIND = str.maketrans({**dict.fromkeys(HYPHENS, "-"), "’": "'"})
_WORD = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*")
_FIRST = re.compile(r"([^\W_]+(?:[-'][^\W_]+)*)-$")
_SECOND = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*")


def _folded(text: str) -> str:
    return text.translate(_ONE_KIND).casefold()


def _halves(before: str, after: str) -> tuple[str, str] | None:
    """The two halves of the word that a line with the text `before` and the next one, `after`, divide, folded.
    None when the first does not end in a word and a hyphen, or the second begins no word, or the item of a list
    ("Copies go to-", "1. the clerk")."""
    if before[-1:] not in HYPHENS or not after[:1].isalnum():
        return None
    if ITEM.match(after) and not (before[-2:-1].isdigit() and after[:1].isdigit()):
        return None
    if not (first := _FIRST.search(before[-REACH:].translate(_ONE_KIND))):
        return None
    second = _SECOND.match(after[:REACH].translate(_ONE_KIND))
    return first[1].casefold(), second[0].casefold()


def _one_case(before: str, after: str) -> bool:
    """Whether the letters on both sides of a hyphen are both small or both capitals. In "non-Federal", "IP-based"
    and "24-hour" they are not, and the hyphen is part of the word."""
    one, other = before[-2:-1], after[:1]
    return (one.islower() and other.islower()) or (one.isupper() and other.isupper())


def _is_in_an_address(before: str, after: str) -> bool:
    """Whether the hyphen stands in a web or a mail address."""
    return bool(_ADDRESS.search(before[-REACH:].split()[-1]) or "@" in after[:REACH].split()[0])


class Words:
    """How a document writes its words. Nothing is counted before a line ends in a hyphen."""

    def __init__(self, document: Document):
        self.document = document
        self.divided = document.source.format == "pdf"  # in any other file a line is a whole paragraph

    def between(self, before: Line, after: Line) -> str:
        """What stands between the last word of a line and the first of the next: a space, a hyphen that is there
        already, or nothing, when it goes."""
        one, other = before.text.rstrip(), after.text.lstrip()
        if not self.divided or (halves := _halves(one, other)) is None or not same_script(before, after):
            return " "
        if one.endswith(SOFT) and not self._soft_are_hyphens:
            return ""
        same = _one_case(one, other)
        if same and (own := self._own(*halves)) is not None:
            return own
        if self._otherwise == " " or halves[1] in JOINING or (len(halves[1]) == 1 and other[0].islower()):
            return " "
        if not same or halves[0] in KEPT or len("".join(halves)) <= SHORT or _is_in_an_address(one, other):
            return "-"
        return self._otherwise

    def _own(self, first: str, second: str) -> str | None:
        """What the words of the document say of two halves; None when it writes the word nowhere, or both ways."""
        whole, apart = self._said[first + second], self._said[f"{first}-{second}"]
        return None if whole == apart else "" if whole > apart else "-"

    @cached_property
    def _texts(self) -> list[str]:
        return [text for line in self.document.lines() if not line.excluded and (text := line.text.strip())]

    @cached_property
    def _cuts(self) -> list[tuple[str, str] | None]:
        """For each line but the last, the halves of a word that it and the next divide."""
        return [_halves(one, other) for one, other in zip(self._texts, self._texts[1:], strict=False)]

    @cached_property
    def _said(self) -> Counter[str]:
        """How often each word stands in the document. The halves of a divided one are no words of its own."""
        said: Counter[str] = Counter()
        cuts = [None, *self._cuts, None]
        for text, cut_before, cut_after in zip(self._texts, cuts, cuts[1:], strict=False):
            words = _WORD.findall(_folded(text))
            said.update(words[bool(cut_before) : len(words) - bool(cut_after)])
        return said

    @cached_property
    def _otherwise(self) -> str:
        """What stands between two halves of which its words say nothing. The hyphen goes in a document that divides
        words, which those say that they do decide."""
        pairs = zip(self._cuts, self._texts, self._texts[1:], strict=False)
        said = Counter(self._own(*cut) for cut, one, other in pairs if cut and _one_case(one, other))
        cuts, goes, stays = said.total(), said[""], said["-"]
        if cuts >= MANY and goes + stays < SURE * cuts:
            return " "
        if goes == stays:
            return "" if cuts >= FEW and cuts >= SHARE * len(self._texts) else "-"
        return "" if goes > stays else "-"

    @cached_property
    def _soft_are_hyphens(self) -> bool:
        """Whether soft hyphens stand inside the lines too, where one is not drawn: the font has no other."""
        return any(SOFT in text[:-1] for text in self._texts)


def joined(lines: list[Line], words: Words) -> list[tuple[Line, int, int, str]]:
    """The lines that hold text, each with the range of it to show and what stands before that: a space, or nothing
    where the line goes on with a word of the line before. A hyphen that goes is left out of the range before."""
    found: list[tuple[Line, int, int, str]] = []
    for line in lines:
        text = line.text
        stripped = text.strip()
        if line.excluded or not stripped:
            continue
        start = len(text) - len(text.lstrip())
        before = ""
        if found:
            last, low, high, space = found[-1]
            between = words.between(last, line)
            before = between if between == " " else ""
            if not between:
                found[-1] = (last, low, high - 1, space)
        found.append((line, start, start + len(stripped), before))
    return found
