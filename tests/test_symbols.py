"""Fonts whose codes are their own: what the codes of the font Symbol say, checked against the published tables."""

import unicodedata

import pytest

from ragnaroq import symbols


def test_the_table_of_symbol_is_the_one_that_unicode_and_adobe_publish():
    """Three packages carry what is published. pypdf has the table of the Unicode Consortium
    (MAPPINGS/VENDORS/ADOBE/symbol.txt), reportlab the name that Adobe gives the glyph at each code, and pdfminer
    Adobe's list of the character that each name stands for."""
    for package in ("pypdf", "reportlab", "pdfminer"):
        pytest.importorskip(package)
    # Past this line a part that has moved inside its package fails the test, and does not skip it.
    from pdfminer.glyphlist import glyphname2unicode as adobe
    from pypdf._codecs.symbol import _symbol_encoding as unicode_table
    from reportlab.pdfbase._fontdata_enc_symbol import SymbolEncoding as names

    differ = {}
    for code in range(256):
        ours = symbols.SYMBOL.get(code)
        if names[code] is None:
            assert ours is None, hex(code)  # the font has no glyph there
            continue
        one, other = unicode_table[code], adobe[names[code]]
        if unicodedata.category(one) == "Co":
            # a piece of a tall bracket, or ®, © and ™ in a second cut: private use in both, so it is not read
            assert unicodedata.category(other) == "Co" and ours is None, hex(code)
        elif one == other and code != 0x44:
            # as a line's text carries it: the ohm sign is the letter omega
            assert ours == unicodedata.normalize("NFC", one), hex(code)
        else:
            differ[code] = (one, other, ours)
    # For five codes the table of Unicode gives two characters: 20, 44, 57, 6D and A4. The copy in pypdf holds
    # the later of each two. Ours is the plain blank, the slash of a fraction, and the Greek letter each time:
    # mu and not the micro sign, delta and not the sign of an increment, which both copies have, and omega,
    # which the ohm sign is in a line's text anyway.
    assert differ == {
        0x20: ("\u00a0", " ", " "),
        0x44: ("\u2206", "\u2206", "\u0394"),
        0x6D: ("\u03bc", "\u00b5", "\u03bc"),
        0xA4: ("\u2215", "\u2044", "\u2044"),
    }
    assert symbols.SYMBOL[0x57] == "\u03a9" == unicodedata.normalize("NFC", unicode_table[0x57])
    assert len(symbols.SYMBOL) == 160 and all(len(char) == 1 for char in symbols.SYMBOL.values())


@pytest.mark.parametrize(
    "code, char",
    [
        (0x6D, "μ"),
        (0xB4, "×"),
        (0xB0, "°"),
        (0xB1, "±"),
        (0xA3, "≤"),
        (0xB3, "≥"),
        (0xAE, "→"),
        (0x57, "Ω"),
        (0x44, "Δ"),  # the Greek letter, as a search for ΔH types it
    ],
)
def test_the_signs_that_documents_take_from_symbol(code, char):
    assert symbols.SYMBOL[code] == char


def test_a_character_set_in_symbol_is_read_as_the_sign_that_it_shows():
    assert symbols.shown("Symbol", "m") == "μ"
    assert symbols.shown("symbol", "\u00b4") == "×"
    # Word keeps the codes of such a font in the private use area: F06D is the code 6D
    assert symbols.shown("Symbol", "\uf06d") == "μ"
    # a digit and a blank are themselves, and so is what the font has no code for
    assert [symbols.shown("Symbol", char) for char in "5 \tα\u2011"] == ["5", " ", "\t", "α", "\u2011"]


def test_a_blank_that_never_breaks_and_a_hyphen_that_may_are_no_signs_of_such_a_font():
    """Typed in the font Symbol they stand where its codes A0 and AD do, a euro sign and an arrow. The program
    that shows the file draws neither: one is a blank and the other a place to break a word."""
    for font in ("Symbol", "Wingdings"):
        assert [symbols.shown(font, char) for char in "\u00a0\u00ad"] == ["\u00a0", "\u00ad"]
    # the codes themselves, as a symbol that is taken by its code has them
    assert symbols.shown("Symbol", "\uf0a0") == "€" == symbols.coded("Symbol", 0xA0)
    assert symbols.coded("Symbol", 0xF0AD) == "↑"


def test_what_no_table_reads_is_marked():
    # a piece of a tall bracket and a code without a glyph, in Symbol; any sign of a font that has no table here
    assert symbols.shown("Symbol", "\u00e6") == symbols.UNREAD == "\ufffd"
    assert symbols.shown("Symbol", "\u0080") == symbols.UNREAD
    assert symbols.shown("Wingdings", "J") == symbols.UNREAD
    assert symbols.shown("Wingdings", "\uf04a") == symbols.UNREAD
    assert symbols.shown("Wingdings", " ") == " "


def test_which_fonts_have_codes_of_their_own():
    assert symbols.own_codes("Symbol") and symbols.own_codes("WINGDINGS 2") and symbols.own_codes("Webdings")
    assert not symbols.own_codes("Arial") and not symbols.own_codes("") and not symbols.own_codes(None)
    # a file may name more of them
    assert symbols.own_codes("Dingbats of ours", frozenset({"dingbats of ours"}))


def test_the_code_of_a_symbol_that_word_takes_by_its_code():
    assert symbols.coded("Symbol", 0xF0B4) == "×" and symbols.coded("Symbol", 0xB4) == "×"
    assert symbols.coded("Symbol", 0xF0E6) == symbols.UNREAD  # a piece of a tall bracket
    assert symbols.coded("Symbol", 0x2022) == symbols.UNREAD  # no code of the font
    assert symbols.coded("Wingdings", 0xF04A) == symbols.UNREAD


def test_a_flag_names_each_sign_once_and_only_the_first_few():
    assert symbols.listed(["Symbol F0E6"]) == "Symbol F0E6"
    assert (
        symbols.listed(["Wingdings 00FC", "Symbol F0E6", "Wingdings 00FC"]) == "Wingdings 00FC, Symbol F0E6"
    )
    names = [f"Wingdings 00{code:02X}" for code in range(0x41, 0x49)]
    assert symbols.listed(names + names) == ", ".join(names[:5]) + " and 3 more"
