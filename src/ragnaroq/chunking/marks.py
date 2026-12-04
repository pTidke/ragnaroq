"""What sentence ends are made of: the abbreviations a full stop may follow without ending a sentence, and
the opening and closing marks around one. The chunker's sentences and the definition finder both use them.

This module imports nothing from the package: `semantic.shape` imports it, and `chunking.sentences` cannot be
imported there (it imports `semantic.rules`, which imports `semantic.shape`).
"""

ABBREVIATIONS = frozenset(
    {
        "no", "nos", "rs", "sec", "s", "art", "cl", "e.g", "i.e", "viz", "etc",
        "mr", "mrs", "ms", "dr", "st", "vs", "ltd", "co", "inc",
        "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    }
)  # fmt: skip
OPENERS = frozenset("([\"'“‘")
CLOSERS = ")]\"'”’」』）"  # may stand between a sentence's last mark and the space after it
_TOKEN_LIMIT = 12


def is_abbreviation(text: str, dot: int) -> bool:
    """True when the dot at `dot` follows an abbreviation or a single-letter initial."""
    start = dot
    low = max(0, dot - _TOKEN_LIMIT)
    while start > low and not text[start - 1].isspace() and text[start - 1] not in OPENERS:
        start -= 1
    token = text[start:dot].lower()
    if len(token) == 1:
        return token.isalpha()
    return token in ABBREVIATIONS
