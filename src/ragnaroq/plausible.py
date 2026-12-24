"""Does the text of a page read like words?

A PDF can hold a wrong character map: the page shows the right letters, and its text layer says others. An OCR
reading brings that to light. Without one, only the text itself can, and a wrong map leaves one of four traces:
letters that no language puts together, marks where letters should stand, one character for all letters, or hardly a
letter without an accent. How the limits were measured is in
docs/superpowers/specs/2026-12-23-pdf-text-in-order-design.md, under L7.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from itertools import pairwise

# The pairs of letters found most in the words of 34 languages with Latin letters, all languages with the same
# weight and accents left out, counted in the Universal Declaration of Human Rights.
COMMON = frozenset(
    """ab ac ad ag ai ak al am an ar as at au av az ba be bi ca ce ch ci co da de di do du ea ec ed eg ei ek el em en
    er es et ez fa fo ga ge gi go gr gu ha he hi ho hu ia ic id ie ig ik il im in io ir is it iv iz ja je ji ka ke ki
    ko ku la le li lo lt lu ma me mi mo mu na nd ne ng ni no ns nt nu ny ob oc od ol om on op or os ot ov pa pe po pr
    ra re ri ro rs rt ru sa se si sk so sp st su ta te th ti to tr tu ul um un uo ur us ut va ve vi vo wa za ze
    zi""".split()
)
TOKEN = re.compile(r"[^\W_]+(?:[-/.][^\W_]+)*")  # what "-", "/" or "." joins is one: "KX-4410", "well-known"
LETTERS = re.compile(r"[^\W\d_]+")
LATIN = re.compile(r"[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]")
ACCENTED = re.compile(r"[\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]")
# Marks that seldom stand beside a letter, and control codes.
_ODD = r"!\"#$%&*+;<=>?@\[\\\]^_`{|}~\x00-\x08\x0e-\x1f\x7f-\x9f"
# Two characters side by side, neither a space, a digit nor a bracket, with such a mark among them. Beside a bracket
# it can belong to a number: "(2.5)%", "$(120)".
MARKED = re.compile(rf"(?=[{_ODD}][^\s\d()]|[^\s\d(){_ODD}][{_ODD}])")
REPEATED = re.compile(r"(\S)\1+")  # a rule across the page, or the dots before a page number
# A word of at least two characters. What leaders, rules and numbers are made of is none, nor what stands at one.
_APART = r"\s.,;:()_=-"
WORD = re.compile(rf"(?<![^{_APART}])[^\d{_APART}]{{2,}}(?![^{_APART}])")
ENOUGH_WORDS = 20
ENOUGH = 60  # pairs or letters: some twenty different words. A page with less is not judged.


def _words(text: str) -> Iterator[str]:
    """The words that can be judged by their letters. One of fewer than four may be a code, and so may any with a
    digit in it, and one in capitals on a page that has more small letters. But a code with digits stands on a page
    once, while a word that a wrong map writes with digits comes back."""
    small = sum(map(str.islower, text)) > sum(map(str.isupper, text))
    for token, times in Counter(TOKEN.findall(text)).items():
        if any(map(str.isdigit, token)):
            if times > 1:
                yield from LETTERS.findall(token.lower())
        elif not (small and token.isupper()):
            yield from (word for word in LETTERS.findall(token.lower()) if len(word) > 3)


def _pairs(text: str) -> Iterator[str]:
    """The letters that stand side by side in the different words of a text, without their accents. A letter that is
    not Latin says nothing here."""
    for word in set(_words(text)):
        if not word.isascii():
            word = "".join(c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c))
        yield from (a + b for a, b in pairwise(word) if a != b and a.isascii() and b.isascii())


def _over(part: int, whole: int, limit: float) -> bool:
    return whole >= ENOUGH and part > limit * whole


def implausible(texts: Iterable[str]) -> bool:
    """Whether these lines of a page are not text that a page would show, so that its character map is likely wrong."""
    text = "\n".join(texts)
    words = WORD.findall(text)
    if len(words) >= ENOUGH_WORDS and sum(len(set(word)) == 1 for word in words) > 0.5 * len(words):
        return True  # one mark or one letter for every letter
    text = REPEATED.sub(r"\1", text)
    pairs = list(_pairs(text))
    marked = sum(1 for _ in MARKED.finditer(text))
    return (
        _over(sum(pair not in COMMON for pair in pairs), len(pairs), 0.5)
        or _over(marked, marked + sum(len(run) - 1 for run in LETTERS.findall(text)), 0.6)
        or _over(len(ACCENTED.findall(text)), len(LATIN.findall(text)), 0.7)
    )
