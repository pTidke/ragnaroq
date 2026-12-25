"""Small raised digits: how a page's text says them, and what they mean to a comparison, a finder and a search."""

import pytest

from ragnaroq import footnotes
from ragnaroq.chunkeval.bm25 import tokens
from ragnaroq.crosscheck import compare
from ragnaroq.semantic import find
from ragnaroq.validators.dates import check_dates


def line(*parts, size: float = 10) -> tuple[str, list[dict]]:
    """A line as pdfplumber gives it. A part is a text, or (text, size, how far it is raised). The letters reach
    from 8 points above the baseline to 2 below it, and smaller ones in proportion."""
    text, chars = "", []
    for part in parts:
        written, own, raised = part if isinstance(part, tuple) else (part, size, 0)
        text += written
        foot = 100 - raised + 0.2 * own
        chars += [
            {"text": c, "size": own, "top": foot - own, "bottom": foot} for c in written if not c.isspace()
        ]
    return text, chars


MARK = (6, 3.5)  # a size and a rise that journals use


@pytest.mark.parametrize(
    "parts, expected",
    [
        (["changed in 2024", ("4", *MARK), " by the council"], "changed in 2024⁴ by the council"),
        (["the council", ("12", *MARK), "."], "the council¹²."),
        (["the fee", ("1,3", *MARK), " is due"], "the fee¹,³ is due"),
        (["the fee", ("1", *MARK), ", the berth", ("2", *MARK)], "the fee¹, the berth²"),
        (["a basin of 100 m", ("2", 5.8, 4), ""], "a basin of 100 m²"),
        # Not marks: what stands on the line, below it, or is a part of a fraction or of a small word.
        (["the 21", ("st", *MARK), " of May"], "the 21st of May"),
        (["form ", ("1040", 7, 0), " is due"], "form 1040 is due"),
        (["CO", ("2", 6, -1.5), " in the air"], "CO2 in the air"),
        (["it is 5", ("1", *MARK), "/", ("2", 6, 0), " m deep"], "it is 51/2 m deep"),
        (["it is 5", ("1", *MARK), "⁄", ("2", 6, 0), " m deep"], "it is 51⁄2 m deep"),
        (["it is 5", ("1/2", *MARK), " m deep"], "it is 51/2 m deep"),
        (["the power 10", ("2n", *MARK), " is even"], "the power 102n is even"),
        # The mark in front of the note itself, and digits that nobody sees.
        ([("4", *MARK), " At its meeting in March."], "4 At its meeting in March."),
        (["Pub. 559", ("559", 0, 0), " says so"], "Pub. 559559 says so"),
        (["changed in 2024", ("4", 9, 1), " by the council"], "changed in 20244 by the council"),
    ],
)
def test_raised_digits_are_written_as_raised(parts, expected):
    written, chars = line(*parts)
    text, raised = footnotes.marked(written, chars)
    assert text == expected
    assert [char["text"] for char in raised] == [a for a, b in zip(written, expected, strict=True) if a != b]


def test_a_letter_that_stands_for_several_keeps_every_mark_in_its_place():
    """One glyph can stand for two letters: pdfplumber then names it twice."""
    text, chars = line("the office", ("4", *MARK), " is shut")
    assert footnotes.marked(text, chars)[0] == "the office⁴ is shut"
    joined = [
        *chars[:5],
        {**chars[5], "text": "ﬃ"},
        {**chars[5], "text": "ﬃ"},
        {**chars[5], "text": "ﬃ"},
        *chars[8:],
    ]
    assert len(joined) == len(chars)
    assert footnotes.marked(text, joined)[0] == "the office⁴ is shut"


def test_a_line_whose_letters_do_not_fit_its_glyphs_is_left_alone():
    text, chars = line("changed in 2024", ("4", *MARK), " by the council")
    assert footnotes.marked(text, chars[:-1]) == (text, [])
    assert footnotes.marked("", []) == ("", [])


# ---- comparing


def agrees(first: str, second: str) -> bool:
    return compare(first, second).agrees(0.9, same_letters=True)


FEE = "The fee was last changed in {} by the council."


@pytest.mark.parametrize("read", ["2024", "20244", "2024*", "2024°", "2024 4", "2024⁴"])
def test_another_reader_may_see_the_mark_or_not(read):
    assert agrees(FEE.format("2024⁴"), FEE.format(read))


@pytest.mark.parametrize("read", ["2023", "20234", "20245", "2024 5", "202", "2024 4 4", "20244 4"])
def test_a_mark_hides_no_wrong_digit(read):
    result = compare(FEE.format("2024⁴"), FEE.format(read))
    assert not result.critical_equal


def test_a_mark_on_a_word_and_a_unit():
    assert agrees("Set by the council³ in the spring", "Set by the council3 in the spring")
    assert agrees("Set by the council³ in the spring", "Set by the council in the spring")
    assert agrees("a basin of 100 m² in the harbour", "a basin of 100 m2 in the harbour")
    assert not agrees("a basin of 100 m² in the harbour", "a basin of 180 m2 in the harbour")


def test_several_marks_of_which_the_other_reader_saw_some():
    first = "In 2024⁴ the fee was 1,250³ for each of the berths in the basin"
    assert agrees(first, "In 20244 the fee was 1,250 for each of the berths in the basin")
    assert not agrees(first, "In 20244 the fee was 1,260 for each of the berths in the basin")


def test_readings_without_marks_are_compared_as_before():
    result = compare("Fee 1,250 due", "Fee 1,260 due")
    assert (result.critical_equal, result.only_first, result.only_second) == (False, ("1,250",), ("1,260",))


# ---- finding and searching


def test_finders_read_past_a_mark():
    (found,) = find.dates("It was agreed on 31 March 2024⁴ by the council")
    assert (found.text, found.value, found.start) == ("31 March 2024", "2024-03-31", 17)
    assert (
        [m.value for m in find.periods("the budget of FY 2023-24³ was")]
        == [m.value for m in find.periods("the budget of FY 2023-24 was")]
        != []
    )
    assert [m.text for m in find.amounts("a fee of Rs. 1,250³ for each")] == ["Rs. 1,250"]
    assert [m.text for m in find.references("under section 12⁴ of the")] == ["section 12"]


def test_a_finder_quotes_the_text_as_it_stands():
    """A mark in the middle of a find is in its quotation, which must be the text at its place."""
    text = "a grant of Rs. 1,250³ crore, and Rs. 40"
    found = find.amounts(text)
    assert [(m.text, m.value["amount"]) for m in found] == [
        ("Rs. 1,250³ crore", 12_500_000_000),
        ("Rs. 40", 40),
    ]
    assert all(text[m.start : m.end] == m.text for m in found)


def test_the_check_of_dates_reads_past_a_mark():
    assert check_dates("due on 21³ March 2024⁴ at noon") == []
    (flag,) = check_dates("due on 21 March 1724³ at noon")
    assert flag.rule == "date.year-implausible" and '"21 March 1724"' in flag.message
    (flag,) = check_dates("due on 41³ March")
    assert flag.rule == "date.day-out-of-range" and '"41³ March"' in flag.message


@pytest.mark.parametrize(
    "text, found",
    [
        ("costs $5⁹⁹ at the door", [("$5⁹⁹", 5.99)]),
        ("costs EUR 299⁰⁰ with tax", [("EUR 299⁰⁰", 299)]),
        (
            "a deposit of Rs. 1,250¹² and",
            [("Rs. 1,250", 1250)],
        ),  # note 12: such a price is no longer a small one
        ("a cap of USD 250000¹⁵ in all", [("USD 250000", 250000)]),
        ("costs 299⁵⁰ EUR with tax", [("299⁵⁰ EUR", 299.5)]),
        ("from $5⁹⁹ - $7⁴⁹ each", [("$7⁴⁹", 7.49)]),  # the first of a range has no value, as in "$5 - $7"
        ("a fine of $100² a day", [("$100", 100)]),
        ("a fine of $5.50¹² a day", [("$5.50", 5.5)]),  # it has its cents
        ("a fine of $5.5¹² a day", [("$5.5", 5.5)]),
        ("a fund of $5¹² million", [("$5¹² million", 5_000_000)]),
        ("a budget of $10⁶ was set", []),
        ("a budget of 10⁶ EUR was set", []),
        ("a fee of $10 and $110³", [("$10", 10), ("$110", 110)]),
    ],
)
def test_raised_cents_and_powers_are_no_marks(text, found):
    matches = find.amounts(text)
    assert [(m.text, m.value["amount"]) for m in matches] == found
    assert all(text[m.start : m.end] == m.text for m in matches)


def test_a_search_finds_a_number_with_a_mark():
    """And the raised digits as a number of their own, since they may be cents, minutes or a power."""
    text = "changed in 2024⁴ by the council³, for $5⁹⁹ (see 7¹,³ and h²)"
    words = "changed in 2024 4 by the council for 5 99 see 7 1 3 and h"
    assert tokens(text) == words.split()


@pytest.mark.parametrize(
    "parts, expected",
    [
        ([("pays 5,000", False), ("1", True), (" rupees", False)], "pays 5,000¹ rupees"),
        ([("10", False), ("6", True)], "10⁶"),
        ([("100 m", False), ("2", True)], "100 m²"),
        ([("costs $5", False), ("99", True)], "costs $5⁹⁹"),
        ([("income.", False), ("1", True), (",", True), ("3", True)], "income.¹,³"),  # parts in a row are one
        ([("see", False), ("2–4", True), (" and", False)], "see²–⁴ and"),
        ([("see", False), ("1, 2 ", True), ("and", False)], "see¹, ² and"),
        ([("10", False), ("-6", True)], "10-⁶"),
        ([("x", False), ("2.5", True)], "x².⁵"),
        # what is raised and no number stays as the file has it
        ([("the 21", False), ("st", True)], "the 21st"),
        ([("x", False), ("2n", True)], "x2n"),
        ([("x", False), ("2", True), ("n", True)], "x2n"),
        ([("2024", False), ("*", True)], "2024*"),
        ([("note", False), ("[1]", True)], "note[1]"),
        ([("$12", False), (".99", True)], "$12.99"),  # the cents go on the number before them
        ([("12", False), (",50", True), (" €", False)], "12,50 €"),
        ([("Total:", False), ("$5.99", True)], "Total:$5.99"),
        # the upper half of a fraction, and a number that follows a blank or nothing
        ([("1", True), ("/", False), ("2", False)], "1/2"),
        ([("is ", False), ("1", True), ("⁄", False), ("2", False)], "is 1⁄2"),
        ([("x", False), ("1", True), ("⁄", False), ("2", False)], "x1⁄2"),
        ([("1", True), (" Rates of 2024.", False)], "1 Rates of 2024."),
        ([("see note ", False), ("1", True)], "see note 1"),
        ([("see note", False), (" 1", True)], "see note 1"),
        ([("nothing is raised", False), ("", True)], "nothing is raised"),
        ([], ""),
    ],
)
def test_a_number_that_its_file_says_is_raised_is_written_as_raised(parts, expected):
    assert footnotes.written(parts) == expected


LOW = footnotes.LOWERED


@pytest.mark.parametrize(
    "parts, expected",
    [
        # a lowered number that touches a digit of the line would be read as a part of that number
        ([("5", False), ("10", LOW), (" is five", False)], "5₁₀ is five"),
        ([("1010", False), ("2", LOW)], "1010₂"),
        ([("log", False), ("2", LOW), ("8 is 3", False)], "log₂8 is 3"),
        ([("x", False), ("1", LOW), (",", LOW), ("2", LOW), ("5", False)], "x₁,₂5"),  # parts in a row are one
        ([("235", True), ("92", LOW), ("U", False)], "235₉₂U"),
        # one that touches none stays as the file has it, and so does what is lowered and no number
        ([("H", False), ("2", LOW), ("O", False)], "H2O"),
        ([("2H", False), ("2", LOW), ("O and CO", False), ("2", LOW)], "2H2O and CO2"),
        ([("x", False), ("12", LOW), (" 5", False)], "x12 5"),
        ([("5", False), ("n", LOW)], "5n"),
        ([("5", False), ("1n", LOW)], "51n"),
        ([("5 ", False), ("10", LOW)], "5 10"),
        ([("5", False), (" 10", LOW)], "5 10"),
        ([("10", LOW), (" 5", False)], "10 5"),
        # a whole number and a fraction: the halves are written as the file sets them, and the number stays whole
        ([("2", False), ("1", True), ("⁄", False), ("2", LOW), (" cups", False)], "2¹⁄₂ cups"),
        ([("12", False), ("3", True), ("/", False), ("16", LOW)], "12³/₁₆"),
        ([("2", False), ("1", True), ("⁄", False), ("2", False)], "2¹⁄2"),
        # the slash may be set with either half
        ([("2", False), ("1⁄", True), ("2", LOW), (" cups", False)], "2¹⁄₂ cups"),
        ([("2", False), ("1", True), ("⁄", True), ("2", LOW)], "2¹⁄₂"),
        ([("2", False), ("1", True), ("⁄2", LOW), (" cups", False)], "2¹⁄₂ cups"),
        ([("is ", False), ("1⁄", True), ("2", LOW)], "is 1⁄2"),
        ([("5", False), ("/", True), ("2", LOW)], "5/2"),
        ([("in 2024", False), ("1", True), ("/2025", False), ("2", True)], "in 2024¹/2025²"),
        # a fraction by itself stays plain, as it was
        ([("is ", False), ("1", True), ("⁄", False), ("2", LOW)], "is 1⁄2"),
        ([("(", False), ("1", True), ("/", False), ("2", LOW), (")", False)], "(1/2)"),
        ([("x", False), ("1", True), ("⁄", False), ("2", LOW)], "x1⁄2"),
        ([("2 ", False), ("1", True), ("⁄", False), ("2", LOW)], "2 1⁄2"),
    ],
)
def test_a_lowered_number_and_a_fraction_after_a_number_are_written_as_the_file_sets_them(parts, expected):
    assert footnotes.written(parts) == expected


def test_what_is_written_lowered_is_no_part_of_the_number_before_it():
    text = footnotes.written(
        [("pays $2", False), ("1", True), ("⁄", False), ("2", LOW), (" on 5", False), ("10", LOW)]
    )
    assert text == "pays $2¹⁄₂ on 5₁₀"
    assert all(not found.text.endswith(("21", "510")) for found in find.amounts(text))
    assert "21" not in tokens(text) and "510" not in tokens(text)


def test_what_a_file_says_is_raised_means_what_a_raised_digit_of_a_page_means():
    text = footnotes.written(
        [("a fee of $5", False), ("99", True), (" due on 31 March 2024", False), ("4", True)]
    )
    assert text == "a fee of $5⁹⁹ due on 31 March 2024⁴"
    assert [(m.text, m.value["amount"]) for m in find.amounts(text)] == [("$5⁹⁹", 5.99)]
    assert [m.value for m in find.dates(text)] == ["2024-03-31"] and check_dates(text) == []
