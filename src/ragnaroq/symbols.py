"""Fonts whose codes are their own, and what the codes of the font Symbol say.

In a font such as Symbol or Wingdings a code is not the character that Unicode has there: the code of `m` draws
a `μ` in Symbol and a bomb in Wingdings. A file that sets text in such a font says the sign by the font and the
code together, so a reader that takes only the code reads another character than the one that is shown.

For Symbol the Unicode Consortium publishes what each code is (MAPPINGS/VENDORS/ADOBE/symbol.txt), and Adobe
does too, as the names of the glyphs and its list of what each name stands for. `SYMBOL` is that table, and a
test compares it with the copies that pypdf, reportlab and pdfminer carry. For the other fonts no table is
here, so a sign of theirs is written as U+FFFD, for a reader to flag."""

UNREAD = "\ufffd"  # where a sign stands that no table here reads

# Fonts whose codes are their own and not Unicode's, by their names in small letters. A file can name more of
# them. A name too many here costs a flag, and a name too few an accepted wrong character.
OWN_CODES = frozenset(
    {
        "symbol",
        "wingdings",
        "wingdings 2",
        "wingdings 3",
        "webdings",
        "mt extra",
        "marlett",
        "monotype sorts",
        "zapfdingbats",
        "zapf dingbats",
        "bookshelf symbol 7",
        "ms outlook",
        "ms reference specialty",
    }
)

# The codes of Symbol from 20 to 7F and from A0 to FF, eight to a row, each as its character of Unicode. A 0 is
# a code that is not read: one without a glyph, or one for which both published tables give a code of private
# use. Those are the pieces of tall brackets and the parts that lengthen a sign, and ®, © and ™, with serifs
# and without, which the tables keep apart from Unicode's ®, © and ™ by their cut.
#
# Where the two tables agree, the character is theirs, in the form that a line's text carries (NFC): the two
# angle brackets are U+3008 and U+3009. For five codes the table of Unicode gives two characters. 20 is the
# plain blank and not the one that never breaks, and A4 the slash of a fraction and not the one of a division.
# 44, 57 and 6D are the Greek letters delta, omega and mu, as the letters around them are, and not the signs
# of an increment, of the ohm and of a millionth: a search for ΔH or for μg types the letter.
_ROWS = {
    0x20: (0x0020, 0x0021, 0x2200, 0x0023, 0x2203, 0x0025, 0x0026, 0x220B),  # ␠ ! ∀ # ∃ % & ∋
    0x28: (0x0028, 0x0029, 0x2217, 0x002B, 0x002C, 0x2212, 0x002E, 0x002F),  # ( ) ∗ + , − . /
    0x30: (0x0030, 0x0031, 0x0032, 0x0033, 0x0034, 0x0035, 0x0036, 0x0037),  # 0 1 2 3 4 5 6 7
    0x38: (0x0038, 0x0039, 0x003A, 0x003B, 0x003C, 0x003D, 0x003E, 0x003F),  # 8 9 : ; < = > ?
    0x40: (0x2245, 0x0391, 0x0392, 0x03A7, 0x0394, 0x0395, 0x03A6, 0x0393),  # ≅ Α Β Χ Δ Ε Φ Γ
    0x48: (0x0397, 0x0399, 0x03D1, 0x039A, 0x039B, 0x039C, 0x039D, 0x039F),  # Η Ι ϑ Κ Λ Μ Ν Ο
    0x50: (0x03A0, 0x0398, 0x03A1, 0x03A3, 0x03A4, 0x03A5, 0x03C2, 0x03A9),  # Π Θ Ρ Σ Τ Υ ς Ω
    0x58: (0x039E, 0x03A8, 0x0396, 0x005B, 0x2234, 0x005D, 0x22A5, 0x005F),  # Ξ Ψ Ζ [ ∴ ] ⊥ _
    0x60: (0, 0x03B1, 0x03B2, 0x03C7, 0x03B4, 0x03B5, 0x03C6, 0x03B3),  # - α β χ δ ε φ γ
    0x68: (0x03B7, 0x03B9, 0x03D5, 0x03BA, 0x03BB, 0x03BC, 0x03BD, 0x03BF),  # η ι ϕ κ λ μ ν ο
    0x70: (0x03C0, 0x03B8, 0x03C1, 0x03C3, 0x03C4, 0x03C5, 0x03D6, 0x03C9),  # π θ ρ σ τ υ ϖ ω
    0x78: (0x03BE, 0x03C8, 0x03B6, 0x007B, 0x007C, 0x007D, 0x223C, 0),  # ξ ψ ζ { | } ∼ -
    0xA0: (0x20AC, 0x03D2, 0x2032, 0x2264, 0x2044, 0x221E, 0x0192, 0x2663),  # € ϒ ′ ≤ ⁄ ∞ ƒ ♣
    0xA8: (0x2666, 0x2665, 0x2660, 0x2194, 0x2190, 0x2191, 0x2192, 0x2193),  # ♦ ♥ ♠ ↔ ← ↑ → ↓
    0xB0: (0x00B0, 0x00B1, 0x2033, 0x2265, 0x00D7, 0x221D, 0x2202, 0x2022),  # ° ± ″ ≥ × ∝ ∂ •
    0xB8: (0x00F7, 0x2260, 0x2261, 0x2248, 0x2026, 0, 0, 0x21B5),  # ÷ ≠ ≡ ≈ … - - ↵
    0xC0: (0x2135, 0x2111, 0x211C, 0x2118, 0x2297, 0x2295, 0x2205, 0x2229),  # ℵ ℑ ℜ ℘ ⊗ ⊕ ∅ ∩
    0xC8: (0x222A, 0x2283, 0x2287, 0x2284, 0x2282, 0x2286, 0x2208, 0x2209),  # ∪ ⊃ ⊇ ⊄ ⊂ ⊆ ∈ ∉
    0xD0: (0x2220, 0x2207, 0, 0, 0, 0x220F, 0x221A, 0x22C5),  # ∠ ∇ - - - ∏ √ ⋅
    0xD8: (0x00AC, 0x2227, 0x2228, 0x21D4, 0x21D0, 0x21D1, 0x21D2, 0x21D3),  # ¬ ∧ ∨ ⇔ ⇐ ⇑ ⇒ ⇓
    0xE0: (0x25CA, 0x3008, 0, 0, 0, 0x2211, 0, 0),  # ◊ 〈 - - - ∑ - -
    0xE8: (0, 0, 0, 0, 0, 0, 0, 0),
    0xF0: (0, 0x3009, 0x222B, 0x2320, 0, 0x2321, 0, 0),  # - 〉 ∫ ⌠ - ⌡ - -
    0xF8: (0, 0, 0, 0, 0, 0, 0, 0),
}
SYMBOL: dict[int, str] = {
    start + place: chr(point) for start, row in _ROWS.items() for place, point in enumerate(row) if point
}
_PRIVATE = 0xF000  # where Word and PowerPoint keep the codes of such a font: F06D is the code 6D
# A blank that never breaks and a hyphen that may. Typed in such a font they stand where two of its codes do,
# but the program that shows the file draws neither from the font: one is a blank, the other a place to break.
_NO_SIGNS = "\u00a0\u00ad"


def own_codes(font: str | None, more: frozenset[str] = frozenset()) -> bool:
    """Whether the codes of `font` are its own: a well-known such font, or one of `more`, the names in small
    letters that a file gives."""
    name = (font or "").lower()
    return name in OWN_CODES or name in more


def coded(font: str, code: int) -> str:
    """What the code of a font with codes of its own is read as: its character of Unicode, or `UNREAD`. A code
    may come with the F000 of private use on it or without."""
    if _PRIVATE + 0x20 <= code <= _PRIVATE + 0xFF:
        code -= _PRIVATE
    if code == 0x20:
        return " "  # a blank in every font
    return SYMBOL.get(code, UNREAD) if font.lower() == "symbol" else UNREAD


def shown(font: str, char: str) -> str:
    """What `char` of a text is read as when the text is set in `font`, whose codes are its own: the sign that
    it shows, or `UNREAD`. A character that is no code of such a font is itself: the program that shows the
    file takes it from another font. So are the blank that never breaks and the hyphen that may."""
    code = ord(char)
    if char in _NO_SIGNS:
        return char
    if 0x20 <= code <= 0xFF or _PRIVATE + 0x20 <= code <= _PRIVATE + 0xFF:
        return coded(font, code)
    return char


def listed(names: list[str], most: int = 5) -> str:
    """The signs that a flag names: each once, the first `most` by their names and the others by their number."""
    once = list(dict.fromkeys(names))
    more = f" and {len(once) - most} more" if len(once) > most else ""
    return ", ".join(once[:most]) + more
