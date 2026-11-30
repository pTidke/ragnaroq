"""Places where issuers and parties are named.

A place is a run of whole passages, each a line or a sentence, that a rule or a model reads for the names of
a document's issuer and parties: the opening, the sentences with an issuing cue (or, in a document that is not
a contract, an "AGENCY:" field at the start of a line), the sentences that open a contract "between ... and
...", the bracketed role definitions and the signature. Every passage keeps the ids of the lines it covers and
a way back from a range of its text to those lines.

Every scan is linear in the text. The name scan behind a bracket looks at most ten words and 200 characters
back, a bracket's closing quote at most a few dozen characters ahead, and the cues are found by `str.find`
on word boundaries: no regular expression runs over a sentence, so hostile text cannot make one quadratic.

The name scan only proposes a range. A scanned name is a candidate, not a fact: it can be cut or glued on
free text (a title line, a descriptor, an address), and Task 6 backs it only when the model's quote gives
the same text. A wrong range therefore costs coverage, not a wrong value.
"""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..chunking.sentences import sentences
from ..model import Document, Line
from .describe import _table_lines
from .model import PlaceKind
from .paragraphs import Para, locate, paragraphs

OPENING_LINES = 12
OPENING_CHARS = 1000
OPENING_STOP_WORDS = 30
ISSUED_BY_SENTENCES = 3
BETWEEN_SENTENCES = 3
BETWEEN_SHARE = 0.2
BETWEEN_PAGES = 3
DEFINITIONS = 10
SIGNATURE_LINES = 15
SIGNATURE_CHARS = 1000
MODEL_INPUT_CHARS = 4000
ISSUING_CUES = ("issued by", "published by", "prepared by", "by order of", "on behalf of")
# a field label that names the issuer ("AGENCY: ..."): an issuing cue only where it begins its line, and only in
# a document with no between place and no role definition (R25 c); each ends in ":"
FIELD_CUES = ("agency:",)
SIGNATURE_CUES = (
    "signed", "for and on behalf of", "by:", "name:", "title:", "authorised signatory", "authorized signatory",
)  # fmt: skip

NAME_WORDS = 10  # a name is at most this many words ...
NAME_CHARS = 200  # ... and this many characters (a longer name is dropped in Task 6 anyway)
TERM_CHARS = 60  # a role term is at most this long
LINKS = frozenset({"of", "the", "for"})
PARTICLES = frozenset(
    {"de", "del", "della", "der", "des", "di", "du", "da", "das", "do", "dos", "la", "le", "van", "von"}
)  # lower case, inside a name: "Banco de Chile"
SUFFIXES = frozenset(
    {
        "ltd", "limited", "inc", "incorporated", "plc", "llc", "llp", "lp", "pvt", "private", "co", "company",
        "corp", "corporation", "gmbh", "ag", "sa", "nv", "bv", "pty", "pte", "sdn", "bhd", "na", "ltda", "srl",
        "spa", "kk", "oy", "ab", "se", "sas", "sarl", "pc", "pllc", "cv",
    }
)  # fmt: skip
ABBREVIATIONS = frozenset(
    {
        "mfg", "mfrs", "bros", "intl", "assn", "assoc", "assocs", "ind", "inds", "dept", "univ", "natl",
        "svcs", "mgmt", "hldgs", "cos", "grp", "tech", "ins", "cap", "gen", "cia", "cie", "labs", "sys", "fin",
        "med", "prods", "st", "mt", "ft",
    }
)  # fmt: skip  # dotted name abbreviations a name may hold ("Mfg.", "Bros.")
STOP_WORDS = frozenset({"and", "or", "between", "among", "amongst"})  # a clean stop in any case
CAPS_STOPS = frozenset(
    {
        "BY", "WITH", "TO", "FROM", "INTO", "IN", "ON", "AT", "AS", "IS", "ARE", "WAS", "MADE", "ENTERED",
        "EXECUTED", "DATED", "UNDER", "UPON", "HEREBY",
    }
)  # fmt: skip  # all-caps preamble words: "MADE AND ENTERED INTO BY ACME LTD"
OPENERS = frozenset(
    {
        "this", "that", "these", "those", "each", "every", "both", "either", "neither", "any", "all", "such",
        "said", "whereas", "when", "where", "while", "if", "unless", "once", "now", "then", "later", "after",
        "before", "following", "notwithstanding", "pursuant",
    }
)  # fmt: skip  # a name that begins with one at a sentence start is refused
SOFT_OPENERS = frozenset({"by", "with", "from", "to", "upon", "under"})  # at a sentence start: a clean stop
QUOTES = '"“”'
_CLOSERS = ':;!?)]"”’'  # a word ending in one of these ends a name's scan
_WORD = re.compile(r"\S+")
_ACRONYM = re.compile(r"[A-Z]{2,8}")
_KIND_ORDER = ("opening", "issued-by", "between", "definition", "signature")
_LINE_ENDS = "\n\r\u2028\u2029"


@dataclass(frozen=True)
class Passage:
    """A line or a sentence: its text, the ids of the lines it covers, and `resolve`, which maps a range of
    `text` to `(line, from_char, to_char)` as `describe._Segment.resolve` does."""

    text: str
    line_ids: tuple[str, ...]
    resolve: Callable[[int, int], list[tuple[Line, int, int]]]


@dataclass(frozen=True)
class RoleDefinition:
    name: str
    term: str
    start: int  # the name's range in the text it was found in
    end: int


@dataclass(frozen=True)
class Place:
    kind: PlaceKind
    passages: tuple[Passage, ...]
    definitions: tuple[RoleDefinition, ...] = ()  # `definitions[i]` belongs to `passages[i]`

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.passages)


# --- words --------------------------------------------------------------------------------------------------


def _is_word(text: str, start: int, end: int) -> bool:
    """True when `text[start:end]` is not part of a longer word."""
    return (start <= 0 or not text[start - 1].isalnum()) and (end >= len(text) or not text[end].isalnum())


def _find_word(text: str, word: str, start: int = 0, stop: int | None = None) -> int:
    """The first place of `word` in `text[start:stop]` on word boundaries, or -1. One forward pass."""
    stop = len(text) if stop is None else stop
    at = text.find(word, start, stop)
    while at >= 0:
        if _is_word(text, at, at + len(word)):
            return at
        at = text.find(word, at + 1, stop)
    return -1


def _has_cue(low: str, cues: Sequence[str]) -> bool:
    return any(_find_word(low, cue) >= 0 for cue in cues)


def line_start(resolve: Callable[[int, int], list[tuple[Line, int, int]]], at: int) -> bool:
    """True when the character at `at` of a text that `resolve` maps to its lines begins its line: in that
    line's own text, only whitespace other than a line end stands before it, back to a line end or the start
    of the line (a <pre> block keeps its newlines inside one line)."""
    pieces = resolve(at, at + 1)
    if not pieces:
        return False
    line, k, _ = pieces[0]
    text = line.text
    while k > 0 and text[k - 1].isspace() and text[k - 1] not in _LINE_ENDS:
        k -= 1
    return k == 0 or text[k - 1] in _LINE_ENDS


def field_cues(
    text: str, resolve: Callable[[int, int], list[tuple[Line, int, int]]]
) -> list[tuple[int, int]]:
    """`(start, end)` of each field cue (`FIELD_CUES`, any case) in `text` that begins its line (`line_start`),
    in order. One pass over the colons; the whitespace walked back over before each cue is its own."""
    found = []
    at = text.find(":")
    while at >= 0:
        for cue in FIELD_CUES:
            begin = at + 1 - len(cue)
            if begin >= 0 and text[begin : at + 1].casefold() == cue and line_start(resolve, begin):
                found.append((begin, at + 1))
        at = text.find(":", at + 1)
    return found


def _between(low: str) -> bool:
    """A sentence (lower-cased) with "between" then "and", "by and between", or "made" or "entered into"
    anywhere before a "between". The first "between" decides the "and" rule; "by and between" and the
    made form may be completed by any later one."""
    first = _find_word(low, "between")
    if first < 0:
        return False
    if _find_word(low, "and", first + 7) >= 0:
        return True
    marks = [m for m in (_find_word(low, "made"), _find_word(low, "entered into")) if m >= 0]
    earliest = min(marks) if marks else -1
    at = first
    while at >= 0:
        if 0 <= earliest < at:
            return True
        if _follows(low, _follows(low, at, "and"), "by") >= 0:
            return True
        at = _find_word(low, "between", at + 7)
    return False


def _follows(low: str, at: int, word: str) -> int:
    """The start of `word` when it ends just before `low[at]`, separated from it by whitespace only (at least
    one character), as a whole word; else -1. Each call walks back over one run of whitespace."""
    if at < 0:
        return -1
    end = at
    while end > 0 and low[end - 1].isspace():
        end -= 1
    start = end - len(word)
    if end == at or start < 0 or low[start:end] != word or not _is_word(low, start, end):
        return -1
    return start


# --- names and role definitions -----------------------------------------------------------------------------


def _suffix(word: str) -> bool:
    """A legal suffix in any case with dots ignored; one of two letters only when it starts with a capital
    ("Co", "S.A.", but not "co" or "sa")."""
    base = word.rstrip(",").replace(".", "")
    if base.lower() not in SUFFIXES:
        return False
    return len(base) > 2 or base[:1].isupper()


def _initial(bare: str) -> bool:
    """A single initial ("J.") or an initialism ("U.S.", "N.A."): single letters, each followed by a dot."""
    parts = bare.split(".")
    return len(parts) >= 2 and parts[-1] == "" and all(len(p) == 1 and p.isalpha() for p in parts[:-1])


def _dotted_ok(bare: str) -> bool:
    """True when the scan takes a capitalised word that ends in a full stop."""
    return _suffix(bare) or _initial(bare) or bare.rstrip(".").lower() in ABBREVIATIONS


def word_kind(word: str, nxt: str | None = None) -> str:
    """How the name scan treats `word`, the whitespace-separated word before `nxt` (the word to its right in
    the name, or None when it would be the last): "stop" (a clean stop: the name does not include it), "take"
    (a name word) or "refuse" (a capitalised word ending in a full stop that is neither a legal suffix, an
    initial nor a listed abbreviation: a name holding it would be cut or glued). A word ending in a comma is
    taken only directly before a legal suffix."""
    bare = word.rstrip(",")
    if not bare:
        return "stop"
    if bare.lower() in STOP_WORDS or bare in CAPS_STOPS or bare[-1] in _CLOSERS:
        return "stop"
    if bare != word and nxt is not None and not _suffix(nxt):
        return "stop"
    if bare == "&":
        return "take"
    if not any(c.isalpha() for c in bare):
        return "stop"
    if not bare[0].isupper():
        linked = bare.lower() in LINKS or bare in PARTICLES or _suffix(bare)
        return "take" if bare[0].isalpha() and linked else "stop"
    if bare[-1] == "." and not _dotted_ok(bare):
        return "refuse"
    return "take"


def _scan(text: str, stop: int) -> tuple[int, int, bool] | None:
    """The name that ends just before `text[stop]`, as `(start, end, reached_the_start_of_text)`, or None.

    A proposal, not a guarantee: words (whitespace-separated; a newline is whitespace) are taken backwards, at
    most ten and within 200 characters, until a clean stop, and the cases that are known to cut or glue a name
    refuse it. Free text can still fool it, so the range is a candidate that Task 6 checks against the model's
    quote. See R11 and R13 (global-constraints.md) for the rules."""
    low = max(0, stop - NAME_CHARS)
    words = [(m.start(), m.end()) for m in _WORD.finditer(text, low, stop)]
    if words and words[0][0] == low and low > 0 and not text[low - 1].isspace():
        words = words[1:]  # cut by the window: it belongs to a longer name
    taken: list[tuple[int, int]] = []  # right to left; ends exclude a comma
    stopper: str | None = None
    for start, end in reversed(words):
        word = text[start:end]
        nxt = text[taken[-1][0] : taken[-1][1]] if taken else ""
        kind = word_kind(word, nxt if taken else None)
        if kind == "stop":
            stopper = word
            break
        if kind == "refuse":
            return None  # a sentence end or an unlisted abbreviation: the name would be cut or glued
        bare = word.rstrip(",")
        if bare[-1] == "." and _suffix(bare) and taken and not _suffix(nxt):
            return None  # a dotted legal suffix followed by a non-suffix: a sentence end or two names
        if len(taken) == NAME_WORDS:
            return None  # the ten-word cap reached before a stop
        taken.append((start, start + len(bare)))
    else:
        if low > 0:
            return None  # the 200-character cap reached before a stop
    reached = stopper is None
    if not taken:
        return None
    ender = (stopper or "").rstrip('"”’)]')[-1:]
    if reached or (ender != "" and ender in ".!?"):  # the name begins a sentence
        first = text[taken[-1][0] : taken[-1][1]].lower()
        if first in OPENERS:
            return None
        if first in SOFT_OPENERS:
            taken.pop()
    taken.reverse()
    while taken and not text[taken[0][0]].isupper():
        taken.pop(0)  # leading lower-case links, particles, "&" and suffixes
    if not taken:
        return None
    last = text[taken[-1][0] : taken[-1][1]]
    if last.lower() in LINKS or last in PARTICLES or last == "&":
        return None  # a name ending in a link or particle
    if not any(
        text[a].isupper() and not _suffix(w := text[a:b]) and w.lower() not in LINKS and w not in PARTICLES
        for a, b in taken
    ):
        return None  # only suffixes, links and particles
    return taken[0][0], taken[-1][1], reached


def _name_before(text: str, stop: int) -> tuple[int, int] | None:
    found = _scan(text, stop)
    return None if found is None else found[:2]


def _skip_space(text: str, at: int, limit: int = 8) -> int:
    stop = min(len(text), at + limit)
    while at < stop and text[at].isspace():
        at += 1
    return at


def _word_at(text: str, at: int, word: str) -> int:
    """The index after `word` when `text[at:]` starts with it (any case) as a whole word, else -1."""
    end = at + len(word)
    if text[at:end].lower() == word and (end >= len(text) or not text[end].isalnum()):
        return end
    return -1


def _quoted(text: str, bracket: int) -> tuple[str, int] | None:
    """The term of `(the "Term")`, `(hereinafter "the Term")` or `("Term")` opened at `text[bracket]`, and
    the index after its closing bracket."""
    at = _skip_space(text, bracket + 1)
    for word in ("hereinafter", "the"):
        after = _word_at(text, at, word)
        if after >= 0:
            at = _skip_space(text, after)
    if at >= len(text) or text[at] not in QUOTES:
        return None
    close = at + 1
    stop = min(len(text), at + 1 + TERM_CHARS)
    while close < stop and text[close] not in QUOTES:
        close += 1
    if close >= stop or text[close] not in QUOTES:
        return None
    term = text[at + 1 : close].strip()
    after = _skip_space(text, close + 1)
    if after >= len(text) or text[after] != ")" or not term or "(" in term:
        return None
    if term[:4].lower() == "the " and term[4:].strip():
        term = term[4:].strip()
    return term, after + 1


def _definitions(text: str, limit: int | None = None) -> list[tuple[RoleDefinition, int]]:
    """Each role definition with the index of its opening bracket."""
    found: list[tuple[RoleDefinition, int]] = []
    at = text.find("(")
    while at >= 0 and (limit is None or len(found) < limit):
        quoted = _quoted(text, at)
        if quoted and (name := _name_before(text, at)):
            found.append((RoleDefinition(text[name[0] : name[1]], quoted[0], name[0], name[1]), at))
        at = text.find("(", at + 1)
    return found


def role_definitions(text: str) -> list[RoleDefinition]:
    """Each `NAME (the "Term")`, `NAME (hereinafter "the Term")` and `NAME ("Term")` in `text`, with straight
    or curly quotes: the name's range as the scan proposes it (a candidate for Task 6 to check against the
    model's quote), and the term without a leading "the"."""
    return [d for d, _ in _definitions(text)]


def _inner_name(text: str, bracket: int) -> tuple[int, int, int] | None:
    """`(start, end, after)` of a name inside brackets: `(Full Name)` opened at `text[bracket]`, of at least
    two words, all of them taken by the name rules."""
    close = text.find(")", bracket + 1, bracket + 2 + NAME_CHARS)
    if close < 0:
        return None
    inner = text[bracket + 1 : close].rstrip()
    found = _scan(inner, len(inner))
    if found is None or not found[2] or len(inner[found[0] : found[1]].split()) < 2:
        return None
    return found[0] + bracket + 1, found[1] + bracket + 1, close + 1


def _initials_match(full: str, acronym: str) -> bool:
    """True when `acronym` (dots removed) equals, ignoring case, the first letters of the words of `full`
    (split on whitespace and hyphens), counted with every word or without links, particles, "&" and legal
    suffixes: "Bank of America" gives BOA, "Central Board of Direct Taxes" gives CBDT, and the fragment
    "Exchange Commission" of "Securities and Exchange Commission" cannot give SEC."""
    words = [w for w in re.split(r"[\s-]+", full) if any(c.isalpha() for c in w)]
    target = acronym.replace(".", "").lower()
    every = "".join(next(c for c in w if c.isalpha()) for w in words).lower()
    core = "".join(
        next(c for c in w if c.isalpha())
        for w in words
        if w.lower() not in LINKS and w not in PARTICLES and not _suffix(w)
    ).lower()
    return target in (every, core)


def spelled_out(text: str) -> list[tuple[str, str, int, int]]:
    """`(full, acronym, start, end)` for `Full Name (ACR)`, `ACR (Full Name)` and `Full Name (the "ACR")`;
    the acronym is two to eight capitals and `start`, `end` bound the full name in `text`. The full name is
    the scan's proposal, kept only when the acronym is the initials of its words (`_initials_match`)."""
    found = []
    at = text.find("(")
    while at >= 0:
        acronym, name = None, None
        close = text.find(")", at + 1, at + 10)
        inner = text[at + 1 : close] if close >= 0 else ""
        if inner and _ACRONYM.fullmatch(inner):
            acronym, name = inner, _name_before(text, at)
        elif quoted := _quoted(text, at):
            if _ACRONYM.fullmatch(quoted[0]):
                acronym, name = quoted[0], _name_before(text, at)
        if acronym is None:
            end = at
            while end > 0 and text[end - 1] == " ":
                end -= 1
            begin = end
            while begin > 0 and text[begin - 1].isalpha() and text[begin - 1].isupper():
                begin -= 1
            word = text[begin:end]
            if end < at and _ACRONYM.fullmatch(word) and (begin == 0 or not text[begin - 1].isalnum()):
                if (named := _inner_name(text, at)) is not None and _initials_match(
                    text[named[0] : named[1]], word
                ):
                    found.append((text[named[0] : named[1]], word, named[0], named[1]))
        elif name and _initials_match(text[name[0] : name[1]], acronym):
            found.append((text[name[0] : name[1]], acronym, name[0], name[1]))
        at = text.find("(", at + 1)
    return found


# --- segments -----------------------------------------------------------------------------------------------


def _joined(text: str, ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """`ranges` with a sentence joined to the one before it when that ends with a dotted word a name takes
    ("Acme Pte. | Ltd.", "BETA CORP. | (\"Beta\")") and it starts with a legal suffix or a role or acronym
    bracket: `sentences` does not know those words, and a name or its bracket must not be cut in two."""
    joined: list[tuple[int, int]] = []
    for start, end in ranges:
        if joined:
            floor, stop = joined[-1]
            while stop > floor and text[stop - 1].isspace():
                stop -= 1
            begin = stop
            while begin > floor and not text[begin - 1].isspace():
                begin -= 1
            word = text[begin:stop]
            if (
                word[-1:] == "."
                and (word[0].isupper() or _suffix(word))
                and _dotted_ok(word)
                and _opens_like_a_name_tail(text[start : start + 120].lstrip())
            ):
                joined[-1] = (floor, end)
                continue
        joined.append((start, end))
    return joined


def _opens_like_a_name_tail(head: str) -> bool:
    """True when `head` starts with a legal suffix or with a role or acronym bracket."""
    if head[:1] == "(":
        close = head.find(")", 1, 12)
        return _quoted(head, 0) is not None or (close > 0 and _ACRONYM.fullmatch(head[1:close]) is not None)
    first = head.split(None, 1)[0] if head else ""
    return bool(first) and _suffix(first)


@dataclass
class _Segment:
    """A string the sentence rules run over, with the way back to its lines."""

    text: str
    resolve: Callable[[int, int], list[tuple[Line, int, int]]]
    breaks: tuple[int, ...]
    page: int
    start: int  # the characters of the document before it
    _ranges: list[tuple[int, int]] | None = None

    def ranges(self) -> list[tuple[int, int]]:
        if self._ranges is None:
            self._ranges = _joined(self.text, sentences(self.text, self.breaks))
        return self._ranges


def _line_passage(line: Line, offset: int | None = None) -> Passage:
    text = line.text.strip()
    lead = len(line.text) - len(line.text.lstrip()) if offset is None else offset
    return Passage(text, (line.id,), lambda s, e, line=line, lead=lead: [(line, lead + s, lead + e)])


@dataclass
class _Row:
    """One line of the document, as a passage; `para` is the paragraph it belongs to."""

    para: Para
    passage: Passage


def _rows(paras: list[Para], tables: dict[str, list[Line]]):
    """The lines of every heading, body and table paragraph in reading order, one passage each."""
    for para in paras:
        if para.kind in ("heading", "body"):
            for span in para.spans:
                yield _Row(para, _line_passage(span.line, span.start))
        elif para.kind == "table" and para.table:
            for line in tables.get(para.table.id, []):
                yield _Row(para, _line_passage(line))


def _segments(paras: list[Para], tables: dict[str, list[Line]]) -> tuple[list[_Segment], int]:
    segments, total = [], 0
    for para in paras:
        if para.kind in ("heading", "body"):
            segments.append(
                _Segment(para.text, lambda s, e, para=para: locate(para, s, e), para.breaks, para.page, total)
            )
        elif para.kind == "table" and para.table:
            for line in tables.get(para.table.id, []):
                passage = _line_passage(line)
                segments.append(_Segment(passage.text, passage.resolve, (), para.page, total))
        total += len(para.text) + 1
    return segments, total


def _sentence(segment: _Segment, start: int, end: int) -> tuple[Passage, int] | None:
    """The passage of `segment.text[start:end]` and where its stripped text begins in the segment."""
    piece = segment.text[start:end]
    lead = len(piece) - len(piece.lstrip())
    text = piece.strip()
    first = start + lead
    pieces = segment.resolve(first, first + len(text))
    ids = tuple(dict.fromkeys(line.id for line, _, _ in pieces))
    if not text or not ids:
        return None
    return Passage(text, ids, lambda s, e, a=first, r=segment.resolve: r(a + s, a + e)), first


# --- the five places ------------------------------------------------------------------------------------------


def _opening(paras: list[Para], rows: list[_Row], document: Document) -> list[Passage]:
    kinds = {page.number: page.kind for page in document.pages}
    lead = next((p for p in paras if p.kind != "image"), None)
    mode = kinds.get(lead.page) if lead else None
    first_page = document.pages[0] if document.pages else None
    if first_page is not None and first_page.kind == "slide":
        mode = (
            "slide"  # a deck's opening is its first slide's lines only: a picture-only first slide has none
        )
        lead = next((p for p in paras if p.page == first_page.number), None)
        if lead is None:
            return []
    taken: list[Passage] = []
    chars = 0
    last = None
    for row in rows:
        para = row.para
        if mode == "slide" and para.page != lead.page:
            break
        if mode == "sheet" and (para.kind != "table" or (last is not None and para is not last)):
            if last is not None:
                break
            continue
        if para is not last and para.kind == "body" and mode not in ("slide", "sheet"):
            if len(para.text.split(None, OPENING_STOP_WORDS)) > OPENING_STOP_WORDS:
                break
        last = para
        size = len(row.passage.text)
        if size > OPENING_CHARS or len(taken) + 1 > OPENING_LINES or chars + size > OPENING_CHARS:
            break
        taken.append(row.passage)
        chars += size
    return taken


def _cue_line(text: str) -> bool:
    low = text.lower()
    for cue in SIGNATURE_CUES:
        if low.startswith(cue) and (not cue[-1].isalpha() or _is_word(low, 0, len(cue))):
            return True
    return False


def _signature(rows: list[_Row]) -> list[Passage]:
    chosen: dict[int, Passage] = {}
    chars = 0
    full = False

    def add(index: int) -> bool:
        nonlocal chars, full
        if index < 0 or index in chosen:
            return True
        size = len(rows[index].passage.text)
        if size > SIGNATURE_CHARS:
            return True  # a line that alone passes the cap is no signature line
        if len(chosen) + 1 > SIGNATURE_LINES or chars + size > SIGNATURE_CHARS:
            full = True
            return False
        chosen[index] = rows[index].passage
        chars += size
        return True

    for index in range(len(rows) - 1, -1, -1):
        if _cue_line(rows[index].passage.text) and not (add(index) and add(index - 1)):
            break
    if not full:
        for index in range(len(rows) - 1, -1, -1):
            if not add(index):
                break
    return [chosen[k] for k in sorted(chosen)]


def _sentence_places(
    segments: list[_Segment], total: int
) -> tuple[list[Passage], list[Passage], Place | None]:
    """The issued-by and between sentences and the definition place. Two issued-by lists are kept, each under
    `ISSUED_BY_SENTENCES`: the sentences with an issuing cue, which a contract (a between sentence or a role
    definition) takes, and the sentences with an issuing cue or a field cue that begins its line, which any
    other document takes (R25 c)."""
    issued: list[Passage] = []
    fielded: list[Passage] = []
    between: list[Passage] = []
    passages: list[Passage] = []
    defined: list[RoleDefinition] = []
    for segment in segments:
        want_issued = len(issued) < ISSUED_BY_SENTENCES or len(fielded) < ISSUED_BY_SENTENCES
        want_between = len(between) < BETWEEN_SENTENCES and (
            segment.page <= BETWEEN_PAGES or segment.start <= BETWEEN_SHARE * total
        )
        want_defined = len(defined) < DEFINITIONS and "(" in segment.text
        if not (want_issued or want_between or want_defined):
            if len(between) >= BETWEEN_SENTENCES and len(defined) >= DEFINITIONS:
                break
            continue
        low = segment.text.lower()
        fields = (
            [start for start, _ in field_cues(segment.text, segment.resolve)]
            if len(fielded) < ISSUED_BY_SENTENCES and any(cue in low for cue in FIELD_CUES)
            else []
        )
        cued = want_issued and _has_cue(low, ISSUING_CUES)
        want_issued = cued or bool(fields)
        want_between = want_between and _find_word(low, "between") >= 0
        found = _definitions(segment.text, DEFINITIONS - len(defined)) if want_defined else []
        if not (want_issued or want_between or found):
            continue
        ranges = segment.ranges()
        starts = [a for a, _ in ranges]
        if want_issued or want_between:
            for a, b in ranges:
                issued_full = len(issued) >= ISSUED_BY_SENTENCES and len(fielded) >= ISSUED_BY_SENTENCES
                if issued_full or not want_issued:
                    if len(between) >= BETWEEN_SENTENCES or not want_between:
                        break
                piece = segment.text[a:b]
                low_piece = piece.lower()
                if want_issued:
                    has_cue = cued and _has_cue(low_piece, ISSUING_CUES)
                    k = bisect_left(fields, a)
                    has_field = k < len(fields) and fields[k] < b
                    lists = [issued] if has_cue and len(issued) < ISSUED_BY_SENTENCES else []
                    if (has_cue or has_field) and len(fielded) < ISSUED_BY_SENTENCES:
                        lists.append(fielded)
                    if lists and (made := _sentence(segment, a, b)):
                        for kept in lists:
                            kept.append(made[0])
                if want_between and len(between) < BETWEEN_SENTENCES and _between(low_piece):
                    if made := _sentence(segment, a, b):
                        between.append(made[0])
        for d, bracket in found:
            # the passage runs from the sentence the name starts in to the one holding the bracket: a dotted
            # suffix ("Corp.") can end a sentence between them
            k = max(bisect_right(starts, d.start) - 1, 0)
            j = max(bisect_right(starts, bracket) - 1, k)
            made = _sentence(segment, ranges[k][0], ranges[j][1])
            if made is None:
                continue
            passage, first = made
            begin = max(d.start - first, 0)
            end = min(d.end - first, len(passage.text))
            if end > begin:
                passages.append(passage)
                defined.append(RoleDefinition(passage.text[begin:end], d.term, begin, end))
    place = Place("definition", tuple(passages), tuple(defined)) if passages else None
    return (issued if between or defined else fielded), between, place


def places(document: Document, paras: list[Para] | None = None) -> list[Place]:
    """The places of the document where its issuer and parties are named, in document order of their first
    passage, at most one for each kind; a kind with nothing found is absent. Line status is not looked at:
    a flagged line is a place like any other."""
    paras = paragraphs(document) if paras is None else paras
    tables = _table_lines(document)
    rows = list(_rows(paras, tables))
    segments, total = _segments(paras, tables)
    issued, between, definition = _sentence_places(segments, total)
    found = [
        Place("opening", tuple(_opening(paras, rows, document))),
        Place("issued-by", tuple(issued)),
        Place("between", tuple(between)),
        Place("signature", tuple(_signature(rows))),
    ]
    if definition:
        found.append(definition)
    order = {line.id: k for k, line in enumerate(document.lines())}

    def first(place: Place) -> tuple[int, int, int]:
        """Where the place's first passage begins: its line, the character in it, then the kind."""
        passage = place.passages[0]
        pieces = passage.resolve(0, 1)
        return order.get(passage.line_ids[0], 0), pieces[0][1] if pieces else 0, _KIND_ORDER.index(place.kind)

    return sorted((p for p in found if p.passages), key=first)


def read_passages(found: Sequence[Place]) -> list[tuple[Place, Passage]]:
    """The passages the model reads, each with the place that holds it, in the order `model_input` writes
    them: a passage appears once (by its lines and text), in the first place that holds it, and whole
    passages are added until the next would pass `MODEL_INPUT_CHARS`. A place none of whose passages fit
    adds no marker. A passage that does not fit is skipped, and a later, shorter one may."""
    seen: set[tuple[tuple[str, ...], str]] = set()
    chosen: list[tuple[Place, Passage]] = []
    size = 0
    for place in found:
        opened = False
        for passage in place.passages:
            key = (passage.line_ids, passage.text)
            if key in seen:
                continue
            if opened:
                extra = 1 + len(passage.text)
            else:
                extra = (1 if chosen else 0) + len(f"[{place.kind}]\n") + len(passage.text)
            if size + extra > MODEL_INPUT_CHARS:
                continue
            opened = True
            chosen.append((place, passage))
            seen.add(key)
            size += extra
    return chosen


def model_input(found: Sequence[Place]) -> str:
    """Each place as `[<kind>]` and its passages, one to a line, as `read_passages` chooses them."""
    blocks: list[list[str]] = []
    last: Place | None = None
    for place, passage in read_passages(found):
        if place is not last:
            blocks.append([place.kind])
            last = place
        blocks[-1].append(passage.text)
    return _join(blocks)


def _join(blocks: list[list[str]]) -> str:
    return "\n".join(f"[{block[0]}]\n" + "\n".join(block[1:]) for block in blocks)
