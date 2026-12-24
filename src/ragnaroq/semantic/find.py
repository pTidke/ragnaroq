"""Finders for dates, periods, amounts, references and file names in one string.

Each finder is a pure function: it returns `Match(text, value, start, end)` sorted by
`start`, with no overlaps. Every pattern is linear: no nested quantifiers, and each one is
anchored by a lookbehind so a long run of digits or dots is scanned once. A footnote mark is read as
a space: "2024⁴" holds the year 2024.
"""

import functools
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from ..footnotes import blanked, raised_at
from ..validators.dates import MONTHS


@dataclass(frozen=True)
class Match:
    text: str
    value: str | dict
    start: int
    end: int


def _keep(found: list[Match]) -> list[Match]:
    """Sort by start (longer first on a tie) and drop any match that overlaps an earlier one."""
    kept: list[Match] = []
    for m in sorted(found, key=lambda m: (m.start, -(m.end - m.start))):
        if not kept or m.start >= kept[-1].end:
            kept.append(m)
    return kept


def _match(m: re.Match, value: str | dict) -> Match:
    return Match(m.group(0), value, m.start(), m.end())


def _past_marks(finder: Callable[[str], list[Match]]) -> Callable[[str], list[Match]]:
    """The finder, reading each footnote mark as a space. What it finds is quoted as the text has it."""

    @functools.wraps(finder)
    def find(text: str) -> list[Match]:
        plain = blanked(text)
        if plain == text:
            return finder(text)
        return [replace(m, text=text[m.start : m.end]) for m in finder(plain)]

    return find


# --- dates ---------------------------------------------------------------------------------

_MONTH_NUMBER = {
    name: number
    for number, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
_ORDINAL = r"(?:st|nd|rd|th)?"
# A separator is a comma (with optional space around it) or a whitespace run: never empty, so "May 15000"
# is not 1 May 5000, and never two adjacent quantifiers that can both take the same whitespace.
_SEP = r"(?:\s*,\s*|\s+)"
_DAY_MONTH_YEAR = re.compile(
    rf"(?<![\w/.-])(?P<day>\d{{1,2}}){_ORDINAL}(?:,\s*|\s+(?:,\s*)?)(?:day\s+of\s+)?(?P<month>{MONTHS})\b\.?"
    rf"{_SEP}(?P<year>\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_MONTH_DAY_YEAR = re.compile(
    rf"(?<!\w)(?P<month>{MONTHS})\b\.?\s+(?P<day>\d{{1,2}}){_ORDINAL}{_SEP}(?P<year>\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_ISO = re.compile(r"(?<![\d/.-])(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?![\d-])")
_NUMERIC = re.compile(
    r"(?<![\d/.-])(?P<a>\d{1,2})(?P<sep>[/.-])(?P<b>\d{1,2})(?P=sep)(?P<year>\d{4})(?![\d/])"
)


def _iso(year: int, month: int, day: int) -> str:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


@_past_marks
def dates(text: str) -> list[Match]:
    found = []
    for m in _DAY_MONTH_YEAR.finditer(text):
        month = _MONTH_NUMBER[m["month"][:3].lower()]
        found.append(_match(m, _iso(int(m["year"]), month, int(m["day"]))))
    for m in _MONTH_DAY_YEAR.finditer(text):
        month = _MONTH_NUMBER[m["month"][:3].lower()]
        found.append(_match(m, _iso(int(m["year"]), month, int(m["day"]))))
    for m in _ISO.finditer(text):
        found.append(_match(m, _iso(int(m["year"]), int(m["month"]), int(m["day"]))))
    for m in _NUMERIC.finditer(text):
        first, second, year = int(m["a"]), int(m["b"]), int(m["year"])
        if first > 12 and second <= 12:
            value = _iso(year, second, first)
        elif second > 12 and first <= 12:
            value = _iso(year, first, second)
        elif first == second and first <= 12:
            value = _iso(year, first, second)
        else:
            value = ""
        found.append(_match(m, value))
    return _keep(found)


# --- periods -------------------------------------------------------------------------------

_SPAN = r"(?P<first>(?:19|20)\d{2}|2100)\s?[-–]\s?(?P<second>\d{4}|\d{2})(?![\d/-])"
_FISCAL = re.compile(
    rf"(?<![\w/.-])(?P<kind>FY|AY|F\.Y\.|A\.Y\.|(?i:financial\s+year|assessment\s+year))\s*{_SPAN}"
)
_BARE_SPAN = re.compile(rf"(?<![\d/.-]){_SPAN}")
_QUARTER = re.compile(r"(?<![\w/.-])(?P<part>Q[1-4]|H[12])(?:\s+|-|,\s*)(?P<year>(?:19|20)\d{2})(?![\d/-])")
_YEAR_THEN_PART = re.compile(r"(?<![\d/.-])(?P<year>(?:19|20)\d{2})[\s-](?P<part>Q[1-4]|H[12])\b")
_CALENDAR = re.compile(r"(?<!\w)(?i:calendar\s+year)\s+(?P<year>(?:19|20)\d{2})(?![\d/-])")


def _next_year(m: re.Match) -> int | None:
    """The span's first year when its second part is the next year (two or four digits)."""
    first, second = m["first"], m["second"]
    start = int(first)
    if len(second) == 4:
        return start if int(second) == start + 1 else None
    return start if int(second) == (start + 1) % 100 else None


@_past_marks
def periods(text: str) -> list[Match]:
    found = []
    for m in _FISCAL.finditer(text):
        year = _next_year(m)
        if year is not None:
            found.append(_match(m, f"{year}-04-01/{year + 1}-03-31"))
    for m in _BARE_SPAN.finditer(text):
        year = _next_year(m)
        if year is not None:
            found.append(_match(m, f"{year}/{year + 1}"))
    for m in _QUARTER.finditer(text):
        found.append(_match(m, f"{m['year']}-{m['part']}"))
    for m in _YEAR_THEN_PART.finditer(text):
        found.append(_match(m, f"{m['year']}-{m['part']}"))
    for m in _CALENDAR.finditer(text):
        found.append(_match(m, f"{m['year']}-01-01/{m['year']}-12-31"))
    return _keep(found)


# --- amounts -------------------------------------------------------------------------------

_CURRENCIES = {
    "₹": "INR",
    "rs.": "INR",
    "rs": "INR",
    "inr": "INR",
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}
_SCALES = {
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "cr.": 10_000_000,
    "thousand": 1_000,
    "k": 1_000,
    "million": 1_000_000,
    "m": 1_000_000,
    "mn": 1_000_000,
    "billion": 1_000_000_000,
    "bn": 1_000_000_000,
    "trillion": 1_000_000_000_000,
}
# Western grouping first (1,500,000), then Indian (1,50,000), then plain digits.
_NUMBER = r"(?<![\d,])(?<!\d\.)(?P<num>\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+)(?P<frac>\.\d+)?"
# A currency word needs a word start (so "members 5" is not rupees); a dollar sign is not the dollar of
# "A$" or "C$" (other dollars), only a bare one or the "US" of "US$".
_SYMBOL = r"₹|€|£|(?<![A-Za-z])\$|(?i:(?<=\bUS))\$|(?<![A-Za-z])(?i:rs\.?|inr|usd|eur|gbp)(?![A-Za-z])"
_CODE = r"(?i:rs|inr|usd|eur|gbp)(?![A-Za-z\d])"
_SCALE_WORD = r"lakhs?|lacs?|crores?|thousand|million|billion|trillion"
# A letter scale set apart from the figure ("$50 K") is not a scale when "&" or "_" and a letter or figure
# follow it ("M&A"), nor a single k or m before a hyphen or en dash and a figure or a capital ("K-12", "M-1",
# "M-Pesa"), nor mn, bn or cr before a hyphen or en dash and a figure ("$5 bn-6"). "$5 M-plus", "$10 M-led"
# and "$5 bn-plus" keep their scale. One attached to the figure ("$1.5m") is only refused before "&". A slash
# keeps the scale: "$3 M/yr" is three million a year. The dot of "cr." is possessive, so "cr.-6" cannot
# fall back to "cr" and get round the rule.
_LETTER_SCALE = (
    r"(?:(?:cr\.?+|mn|bn)(?(gap)(?![&_][A-Za-z\d]|[\-–]\d)|(?!&[A-Za-z\d]))"
    r"|[km](?(gap)(?![&_][A-Za-z\d]|[\-–](?-i:[A-Z\d]))|(?!&[A-Za-z\d])))"
)
_AMOUNT = re.compile(
    rf"(?:(?P<pre>{_SYMBOL})\s*)?{_NUMBER}"
    rf"(?:(?P<gap>\s+)?(?P<scale>(?i:(?:{_SCALE_WORD}|{_LETTER_SCALE})(?:\s*(?:{_SCALE_WORD}))?))(?![A-Za-z\d]))?"
    # A code after the figure is its currency only when no currency comes before it: in "Rs 5 cr. Rs 6 cr."
    # the second "Rs" starts the next amount, while "100 USD. 200 USD" is two amounts in dollars.
    rf"(?(pre)|(?:\s*(?P<post>{_CODE}))?)"
)
_PERCENT = re.compile(rf"{_NUMBER}\s*(?:%|(?i:per\s*cent\b|percent\b))")
_SCALE_PART = re.compile(rf"(?i:{_SCALE_WORD}|cr\.?|mn|bn|[km])")
CENTS, SMALL_PRICE = 2, 3  # so many raised digits after a price of at most so many are its cents
# More digits than this are not read as a value: the number would not read back from JSON.
_MAX_DIGITS = 30
# "1.000,50" and "1.000.000" group with the dot: read as a decimal they would be wrong.
_DOT_GROUPED = re.compile(r"(?:,\d|\.\d{3})")
# A dash straight after the figure, spaced or not, before another figure or currency: "5-10", "5 - 10",
# "$5-$10", "Rs 5 – Rs 10". The first figure of such a range gets no value.
_RANGE = re.compile(rf"\s*[-–]\s*(?:\d|{_SYMBOL})")


def _decimal(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _plain(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _readable(m: re.Match) -> bool:
    """False for a number too long to read back from JSON."""
    return len(m["num"].replace(",", "")) + len(m["frac"] or "") <= _MAX_DIGITS


def amounts(text: str) -> list[Match]:
    """Raised digits are read as a space here too, but for two: "$5⁹⁹" is 5.99, and "$10⁶" is no amount of 10. After
    a large amount, as in "Rs. 1,250¹²", they are the mark of a footnote."""
    found, plain = [], blanked(text)
    for m in _AMOUNT.finditer(plain):
        currency = m["pre"] or m["post"]
        if currency is None or not _readable(m):
            continue
        number = m["num"] + (m["frac"] or "")
        # What follows the figure is matched in place: to copy the rest of the text for each amount takes time
        # that grows with the square of its length.
        place = m.start("num") + len(number)
        raised, end = raised_at(text, place), m.end()
        if raised and number == "10":
            continue
        if len(raised) == CENTS and len(number) <= SMALL_PRICE and not m["frac"] and not m["scale"]:
            number, end = f"{number}.{raised}", max(end, place + CENTS)
        if m["frac"] and len(m["frac"]) == 4 and _DOT_GROUPED.match(plain, place):
            continue
        if _RANGE.match(plain, place):
            continue
        value = _decimal(number)
        for part in _SCALE_PART.findall(m["scale"] or ""):
            value *= _SCALES[part.lower()]
        code = _CURRENCIES[currency.lower()]
        found.append(
            Match(text[m.start() : end], {"amount": _plain(value), "currency": code}, m.start(), end)
        )
    for m in _PERCENT.finditer(plain):
        if not _readable(m):
            continue
        number = m["num"] + (m["frac"] or "")
        value = {"percent": _plain(_decimal(number))}
        found.append(Match(text[m.start() : m.end()], value, m.start(), m.end()))
    return _keep(found)


# --- references ----------------------------------------------------------------------------

_UNITS = {
    "section": "section",
    "sections": "section",
    "sec": "section",
    "s": "section",
    "article": "article",
    "articles": "article",
    "art": "article",
    "rule": "rule",
    "rules": "rule",
    "clause": "clause",
    "clauses": "clause",
    "regulation": "regulation",
    "regulations": "regulation",
    "reg": "regulation",
    "paragraph": "paragraph",
    "paragraphs": "paragraph",
    "para": "paragraph",
    "chapter": "chapter",
    "chapters": "chapter",
    "part": "part",
    "schedule": "schedule",
}
_UNIT_WORD = r"(?i:sections?|sec\.?|s\.|articles?|art\.?|rules?|clauses?|regulations?|reg\.?|paragraphs?|para\.?|chapters?|part|schedule)"
_UNIT_NUMBER = (
    r"(?:\d+(?:\.\d+)*(?:(?:-?[A-Za-z]|-?[A-Z]{2,3})(?![A-Za-z\d]))?(?:\([A-Za-z0-9]{1,4}\))*"
    r"|\([A-Za-z0-9]{1,4}\)"
    r"|(?-i:[IVXLC]+)(?![A-Za-z\d]))"
)
_UNIT_REF = re.compile(rf"(?<![\w'’./-])(?P<unit>{_UNIT_WORD})\s*(?P<number>{_UNIT_NUMBER})(?![\w])")
_INSTRUMENT = re.compile(
    r"(?<![\w'’./-])(?P<kind>(?i:notification|circular|order))\s+(?:(?i:no)\.?\s*)?"
    r"(?P<number>\d{1,6}/\d{2,4}(?:-\d{2,4})?)(?![\w/])"
)
_ACT = re.compile(r"(?<![\w-])Act,?\s+(?P<year>(?:18|19|20)\d{2})(?!\d)")
_URL = re.compile(r"(?<![\w.@/-])(?:https?://|www\.)[^\s<>\"'“”]+", re.IGNORECASE)
_CONNECTORS = {"of", "and", "for", "to", "the"}
_ACT_WORDS = 8


def _unit_ref(m: re.Match) -> Match | None:
    unit = m["unit"].lower().rstrip(".")
    if unit == "s" and not m["unit"].endswith("."):
        return None
    return _match(m, f"{_UNITS[unit]} {m['number']}")


def _acts(text: str) -> list[Match]:
    found = []
    for m in _ACT.finditer(text):
        before = text[max(0, m.start() - 160) : m.start()]
        words = list(re.finditer(r"[^\s]+", before))[-_ACT_WORDS:]
        first = None  # index of the earliest word of the Act's name
        for i in range(len(words) - 1, -1, -1):
            word = words[i].group(0)
            if re.fullmatch(r"[A-Z][\w'’-]*", word) and word != "The":
                first = i
            elif word in ("of", "and", "for", "to") or (
                word == "the" and i > 0 and words[i - 1].group(0) == "of"
            ):
                continue
            else:
                break
        if first is None:
            continue
        gap = before[words[first].start() :]
        start = m.start() - len(gap)
        name = " ".join(gap.split())
        found.append(Match(text[start : m.end()], f"{name.lower()} act, {m['year']}", start, m.end()))
    return found


@_past_marks
def references(text: str) -> list[Match]:
    found = []
    for m in _UNIT_REF.finditer(text):
        ref = _unit_ref(m)
        if ref:
            found.append(ref)
    for m in _INSTRUMENT.finditer(text):
        found.append(_match(m, f"{m['kind'].lower()} {m['number']}"))
    found.extend(_acts(text))
    for m in _URL.finditer(text):
        url = m.group(0).rstrip(".,;:!?)]}")
        found.append(Match(url, url, m.start(), m.start() + len(url)))
    return _keep(found)


# --- file mentions -------------------------------------------------------------------------

_FILE = re.compile(
    r"(?<![\w./-])[\w.-]+(?:/[\w.-]+)*\.(?:pdf|docx|xlsx|pptx|html|htm|md|json|xml|csv|tsv)(?!\w)",
    re.IGNORECASE,
)


@_past_marks
def file_mentions(text: str) -> list[Match]:
    return _keep([_match(m, "") for m in _FILE.finditer(text)])
