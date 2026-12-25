import time

import pytest

from ragnaroq.semantic.find import Match, amounts, dates, file_mentions, periods, references


@pytest.mark.parametrize(
    "text, value",
    [
        ("on 5th January, 2026", "2026-01-05"),
        ("January 5, 2026", "2026-01-05"),
        ("on 1 Sept 2026", "2026-09-01"),
        ("2026-01-05", "2026-01-05"),
        ("13/01/2026", "2026-01-13"),
        ("01/13/2026", "2026-01-13"),
        ("05/05/2026", "2026-05-05"),
        ("05/01/2026", ""),
        ("31 February 2026", ""),
        ("31/02/2026", ""),
        ("2026-02-30", ""),
    ],
)
def test_dates(text, value):
    assert [m.value for m in dates(text)] == [value]


def test_dates_ground_to_text_and_are_sorted():
    text = "Signed 5th January, 2026 and again 2026-03-01."
    found = dates(text)
    assert [m.text for m in found] == ["5th January, 2026", "2026-03-01"]
    assert all(text[m.start : m.end] == m.text for m in found)
    assert [m.start for m in found] == sorted(m.start for m in found)


def test_dates_ignore_non_dates():
    assert dates("pages 12/2026 and 1.2.3 and version 2026-27") == []


@pytest.mark.parametrize(
    "text, value",
    [
        ("for 2026-27", "2026/2027"),
        ("for 2026–2027", "2026/2027"),
        ("FY 2025-26", "2025-04-01/2026-03-31"),
        ("AY 2026-27", "2026-04-01/2027-03-31"),
        ("the financial year 2025-26", "2025-04-01/2026-03-31"),
        ("assessment year 2026-27", "2026-04-01/2027-03-31"),
        ("Q3 2026", "2026-Q3"),
        ("H1 2026", "2026-H1"),
        ("calendar year 2026", "2026-01-01/2026-12-31"),
    ],
)
def test_periods(text, value):
    assert [m.value for m in periods(text)] == [value]


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="fault E21, held for the release that cuts again"
)
@pytest.mark.parametrize(
    "text, value", [("FY 2024\u201125", "2024-04-01/2025-03-31"), ("for 2026\u201127", "2026/2027")]
)
def test_periods_know_the_hyphen_that_never_breaks(text, value):
    """Typed as the character U+2011, where Word's own such hyphen is read as a plain one. The periods of a
    text are a part of each chunk, so the finder learns this in a release that raises `CHUNKING_VERSION`."""
    assert [m.value for m in periods(text)] == [value]


@pytest.mark.parametrize(
    "text", ["pages 12-27", "see 2026-01-05", "ref 2026-28", "codes 1850-51", "pages 2026/27 only"]
)
def test_periods_ignore_non_years(text):
    assert periods(text) == []


def test_period_text_covers_the_whole_form():
    (m,) = periods("in FY 2025-26 we")
    assert m.text == "FY 2025-26"


def test_amounts_read_indian_grouping_and_scale_words():
    assert [m.value for m in amounts("₹1,50,000 and Rs. 2 lakh and 5%")] == [
        {"amount": 150000, "currency": "INR"},
        {"amount": 200000, "currency": "INR"},
        {"percent": 5},
    ]


@pytest.mark.parametrize(
    "text, value",
    [
        ("$150,000", {"amount": 150000, "currency": "USD"}),
        ("USD 1.5 million", {"amount": 1500000, "currency": "USD"}),
        ("€2 billion", {"amount": 2000000000, "currency": "EUR"}),
        ("£12.50", {"amount": 12.5, "currency": "GBP"}),
        ("INR 3 crore", {"amount": 30000000, "currency": "INR"}),
        ("100 GBP", {"amount": 100, "currency": "GBP"}),
        ("12.5 per cent", {"percent": 12.5}),
        ("7 percent", {"percent": 7}),
        ("Rs.1,500", {"amount": 1500, "currency": "INR"}),
    ],
)
def test_amounts(text, value):
    assert [m.value for m in amounts(text)] == [value]


def test_amounts_need_a_currency_or_percent():
    assert amounts("there are 150 items and 2 lakh people") == []


def test_amount_text_and_offsets():
    text = "paid Rs. 2 lakh today"
    (m,) = amounts(text)
    assert m.text == "Rs. 2 lakh" and text[m.start : m.end] == m.text


def test_references():
    assert [m.value for m in references("under section 10(46) and Notification No. 1/2026")] == [
        "section 10(46)",
        "notification 1/2026",
    ]


@pytest.mark.parametrize(
    "text, value",
    [
        ("s. 3", "section 3"),
        ("Section 21A", "section 21A"),
        ("Article 21", "article 21"),
        ("Rule 3", "rule 3"),
        ("clause (b)", "clause (b)"),
        ("Regulation 4", "regulation 4"),
        ("paragraph 2", "paragraph 2"),
        ("Chapter IV", "chapter IV"),
        ("Part  II", "part II"),
        ("SCHEDULE II", "schedule II"),
        ("Circular 7/2026", "circular 7/2026"),
        ("Order No. 12/2025", "order 12/2025"),
        ("the Income-tax Act, 1961", "income-tax act, 1961"),
        ("Under the Prevention of Money-laundering Act 2002", "prevention of money-laundering act, 2002"),
        ("see https://example.com/a/b.html.", "https://example.com/a/b.html"),
        ("see www.example.org/x, then", "www.example.org/x"),
    ],
)
def test_reference_values(text, value):
    assert [m.value for m in references(text)] == [value]


def test_references_ignore_prose():
    assert references("this part of the rule is a section of town") == []


def test_url_swallows_inner_reference():
    found = references("http://x.org/section-3 and rule 4")
    assert [m.value for m in found] == ["http://x.org/section-3", "rule 4"]


def test_file_mentions():
    found = file_mentions("see report.pdf and docs/notes/a-b.md, not file.exe or x.pdfx")
    assert [(m.text, m.value) for m in found] == [("report.pdf", ""), ("docs/notes/a-b.md", "")]


def test_finders_return_no_overlaps_sorted():
    text = "FY 2025-26: Rs. 5 lakh at 12% under section 3 on 2026-01-05, see a.pdf"
    for finder in (dates, periods, amounts, references, file_mentions):
        found = finder(text)
        assert found == sorted(found, key=lambda m: m.start)
        assert all(a.end <= b.start for a, b in zip(found, found[1:], strict=False))


def test_match_is_frozen():
    with pytest.raises(AttributeError):
        Match("a", "", 0, 1).text = "b"


@pytest.mark.timing
def test_finders_are_linear_on_hostile_text():
    started = time.perf_counter()
    for finder in (dates, periods, amounts, references, file_mentions):
        finder("1" * 200_000 + "/" + "a." * 100_000)
    assert time.perf_counter() - started < 2


_SEPARATOR_HOSTILE = {
    "digit-spaces": "1" + " " * 20_000 + "x",
    "jan-5-spaces": "jan 5" + " " * 20_000 + "x",
    "5-jan-spaces": "5 jan" + " " * 20_000 + "x",
    "fy-spaces": "FY" + " " * 20_000 + "x",
    "section-repeated": "section " * 20_000,
    "rs-commas": "Rs. " + "1," * 50_000,
    "slashes": "1/" * 50_000,
    "year-dashes": "2026-" * 20_000,
}


@pytest.mark.timing
@pytest.mark.parametrize("name", list(_SEPARATOR_HOSTILE))
def test_finders_are_linear_on_separator_runs(name):
    text = _SEPARATOR_HOSTILE[name]
    started = time.perf_counter()
    for finder in (dates, periods, amounts, references, file_mentions):
        finder(text)
    assert time.perf_counter() - started < 2


@pytest.mark.timing
def test_many_amounts_in_one_text_are_found_in_linear_time():
    text = "₹5 is due on the last day. " * 60_000
    started = time.perf_counter()
    found = amounts(text)
    assert time.perf_counter() - started < 3  # 8 seconds when each amount copied the rest of the text
    assert len(found) == 60_000


@pytest.mark.parametrize(
    "text",
    [
        "In 3 years 5 months",
        "members 5",
        "years 10",
        "users 100",
        "errors 0",
        "10 hours 30 minutes",
        "tiers 2",
    ],
)
def test_a_word_ending_in_rs_before_a_number_is_not_rupees(text):
    assert amounts(text) == []


@pytest.mark.parametrize("text", ["Rs 5", "Rs. 5", "INR 5", "(Rs. 5)", "INR5", "Rs.5", "paid rs 5"])
def test_a_currency_word_at_a_word_start_is_read(text):
    assert [m.value for m in amounts(text)] == [{"amount": 5, "currency": "INR"}]


@pytest.mark.parametrize(
    "text", ["The fee is $" + "9" * 5000, "9" * 5000 + "%", "Rs " + "1" * 31, "1" * 40 + " percent"]
)
def test_a_number_of_many_digits_is_not_read_as_a_value(text):
    assert amounts(text) == []


def test_a_number_of_thirty_digits_still_reads_back_as_json():
    import json

    (m,) = amounts("Rs " + "9" * 30)
    assert json.loads(json.dumps(m.value)) == m.value


@pytest.mark.parametrize(
    "text, amount, currency",
    [
        ("Rs 5 lakh crore", 5 * 10**12, "INR"),
        ("Rs 1.5 Cr", 15_000_000, "INR"),
        ("Rs. 1.5 cr.", 15_000_000, "INR"),
        ("Rs 2 crore", 20_000_000, "INR"),
        ("$1.5m", 1_500_000, "USD"),
        ("$1.5 M", 1_500_000, "USD"),
        ("USD 2 bn", 2_000_000_000, "USD"),
        ("USD 2bn", 2_000_000_000, "USD"),
        ("€3 mn", 3_000_000, "EUR"),
        ("$5k", 5_000, "USD"),
        ("$5 K", 5_000, "USD"),
        ("£7 thousand", 7_000, "GBP"),
        ("$2 trillion", 2 * 10**12, "USD"),
        ("US$5", 5, "USD"),
        ("Rs 3 lacs", 300_000, "INR"),
    ],
)
def test_amounts_with_scale_words_and_suffixes(text, amount, currency):
    assert [m.value for m in amounts(text)] == [{"amount": amount, "currency": currency}]


@pytest.mark.parametrize(
    "text", ["€ 1.000,50", "Rs. 5-10 lakh", "Rs. 2.5-10 lakh", "A$5", "C$5", "€ 1.000.000"]
)
def test_a_form_that_cannot_be_valued_gets_no_value(text):
    assert amounts(text) == []


def test_a_suffix_letter_that_starts_a_word_is_not_a_scale():
    assert [m.value for m in amounts("Rs 5 more or Rs 7 mark")] == [
        {"amount": 5, "currency": "INR"},
        {"amount": 7, "currency": "INR"},
    ]


@pytest.mark.parametrize(
    "text", ["In May 15000 people came", "March 12345 units", "Jan 20260", "5 May20260", "May 1 20260"]
)
def test_a_day_and_year_must_be_apart(text):
    assert dates(text) == []


@pytest.mark.parametrize(
    "text, value",
    [
        ("May 5, 2026", "2026-05-05"),
        ("May 5 2026", "2026-05-05"),
        ("5th January, 2026", "2026-01-05"),
        ("Jan 31st,2026", "2026-01-31"),
        ("5 May,2026", "2026-05-05"),
        ("March 31st , 2026", "2026-03-31"),
        ("31 March 2026", "2026-03-31"),
    ],
)
def test_dates_with_a_space_or_comma_before_the_year_still_read(text, value):
    assert [m.value for m in dates(text)] == [value]


@pytest.mark.parametrize("text", ["H3 2026", "H4 2026", "2026 H3", "2026-H4"])
def test_a_year_has_two_halves(text):
    assert periods(text) == []


@pytest.mark.parametrize(
    "text, value",
    [("H1 2026", "2026-H1"), ("H2 2026", "2026-H2"), ("Q4 2026", "2026-Q4"), ("2026-H2", "2026-H2")],
)
def test_halves_and_quarters_still_read(text, value):
    assert [m.value for m in periods(text)] == [value]


def test_a_calendar_year_is_valued_from_january_to_december():
    (m,) = periods("for calendar year 2026 only")
    assert m.text == "calendar year 2026" and m.value == "2026-01-01/2026-12-31"


@pytest.mark.parametrize(
    "text, text_found, value",
    [
        ("See Section 3.2 above", "Section 3.2", "section 3.2"),
        ("Clause 4.2 applies", "Clause 4.2", "clause 4.2"),
        ("under para 3.2.1 of", "para 3.2.1", "paragraph 3.2.1"),
        ("section 80-IA applies", "section 80-IA", "section 80-IA"),
        ("section 80IA(1) applies", "section 80IA(1)", "section 80IA(1)"),
        ("Circular No. 3/2026-27 says", "Circular No. 3/2026-27", "circular 3/2026-27"),
        ("Notification 12/2026 says", "Notification 12/2026", "notification 12/2026"),
        ("section 3 and section 4(1)", "section 3", "section 3"),
    ],
)
def test_dotted_and_hyphenated_unit_numbers_are_kept_whole(text, text_found, value):
    found = references(text)
    assert (found[0].text, found[0].value) == (text_found, value)


@pytest.mark.parametrize("text", ["as in section 3.", "as in section 3. Next", "see section 3.2."])
def test_a_full_stop_after_a_unit_number_is_not_part_of_it(text):
    (m,) = references(text)
    assert not m.text.endswith(".")


def _amount_values(text):
    return [(m.text, m.value["amount"]) for m in amounts(text) if "amount" in m.value]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Rs 5 cr. Rs 6 cr. were paid.", [("Rs 5 cr.", 50_000_000), ("Rs 6 cr.", 60_000_000)]),
        ("Rs. 5 cr. Rs. 7,000 followed", [("Rs. 5 cr.", 50_000_000), ("Rs. 7,000", 7_000)]),
        ("Rs 5 lakh Rs 6 lakh", [("Rs 5 lakh", 500_000), ("Rs 6 lakh", 600_000)]),
        ("100 USD and 5 EUR", [("100 USD", 100), ("5 EUR", 5)]),
        ("Rs 5 cr. INR 6 lakh", [("Rs 5 cr.", 50_000_000), ("INR 6 lakh", 600_000)]),
    ],
)
def test_a_currency_word_before_a_figure_starts_the_next_amount(text, expected):
    assert _amount_values(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("He paid 100 USD. 200 USD was due.", [("100 USD", 100), ("200 USD", 200)]),
        ("It cost 5 USD. 6 USD more.", [("5 USD", 5), ("6 USD", 6)]),
        ("100 USD 200 USD", [("100 USD", 100), ("200 USD", 200)]),
        ("5 lakh INR. 6 lakh INR.", [("5 lakh INR", 500_000), ("6 lakh INR", 600_000)]),
        ("10 USD. 5 items", [("10 USD", 10)]),
        ("10 USD. $5", [("10 USD", 10), ("$5", 5)]),
        ("5 Rs. 7,000 later", [("5 Rs", 5)]),
    ],
)
def test_a_figure_without_a_currency_before_it_keeps_the_code_after_it(text, expected):
    assert _amount_values(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("USD 20 M&A deals", 20),
        ("$50 K-12 schools", 50),
        ("Rs 5 M-1 visa", 5),
        ("$50 K–12 schools", 50),
        ("Rs 5 mn_x", 5),
    ],
)
def test_a_letter_scale_joined_to_a_word_or_figure_is_not_a_scale(text, expected):
    assert [m.value["amount"] for m in amounts(text)] == [expected]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("$3 M/yr", 3_000_000),
        ("$3 K/yr", 3_000),
        ("£3 m/year", 3_000_000),
        ("€5 bn/year", 5_000_000_000),
        ("$3 k/month", 3_000),
        ("$3m/year", 3_000_000),
        ("Rs 5 K/month", 5_000),
    ],
)
def test_a_letter_scale_before_a_per_period_slash_still_scales(text, expected):
    assert [m.value["amount"] for m in amounts(text)] == [expected]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("a $5 bn-plus deal", 5_000_000_000),
        ("$5 bn-ish", 5_000_000_000),
        ("Rs 5 cr-odd", 50_000_000),
        ("$2 mn-a-year", 2_000_000),
        ("$5 M-Pesa transfers", 5),
        ("$50 K-Pop albums", 50),
        ("$5 bn-6", 5),
        ("$5 M-plus", 5_000_000),
        ("$10 M-led round", 10_000_000),
        ("$5 k-plus", 5_000),
        ("$5M-plus", 5_000_000),
    ],
)
def test_a_hyphen_after_a_scale_keeps_it_unless_a_figure_or_a_capital_follows_a_single_letter(text, expected):
    assert [m.value["amount"] for m in amounts(text)] == [expected]


@pytest.mark.parametrize("text", ["Rs 5 cr.-6", "Rs 5 cr-6", "Rs 5 cr.&A", "Rs 5 cr._x"])
def test_a_dot_after_cr_does_not_get_round_the_joiner_rule(text):
    assert [m.value["amount"] for m in amounts(text)] == [5]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("$1.5m", 1_500_000),
        ("5k USD", 5_000),
        ("Rs 1.5 Cr", 15_000_000),
        ("Rs 5 cr.", 50_000_000),
        ("$20 M budget", 20_000_000),
        ("$3 bn", 3_000_000_000),
        ("Rs 2 mn", 2_000_000),
        ("$1.5m-$2m", 1_500_000),
        ("$20 M, then more", 20_000_000),
        ("$20 M.", 20_000_000),
    ],
)
def test_a_plain_letter_scale_still_scales(text, expected):
    assert _amount_values(text)[0][1] == expected


@pytest.mark.parametrize(
    "text",
    [
        "Rs 5 - 10 lakh",
        "Rs 5 – 10 lakh",
        "Rs 5 -10 lakh",
        "Rs 5- 10 lakh",
        "Rs 5 - Rs 10 lakh",
        "Rs 5 –Rs. 10 lakh",
    ],
)
def test_a_range_gives_no_value_for_its_first_figure(text):
    assert all(v != 5 for _, v in _amount_values(text))


def test_a_range_with_a_second_currency_keeps_the_second_amount():
    assert _amount_values("$5-$10 million") == [("$10 million", 10_000_000)]
    assert _amount_values("Rs 5 - Rs 10 lakh") == [("Rs 10 lakh", 1_000_000)]


def test_a_to_range_and_a_hyphenated_word_are_not_guarded():
    assert _amount_values("Rs 5 to 10 lakh") == [("Rs 5", 5)]
    assert _amount_values("$5-off coupon") == [("$5", 5)]
