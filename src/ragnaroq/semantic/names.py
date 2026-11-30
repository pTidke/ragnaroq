"""Grounding a model's reply in the text it read, and backing each name's role by rule.

The model returns two lists of names, `issuer` and `parties`. A name reaches a document's `issuers` or
`parties` only when two keys agree: the model quoted it exactly (it occurs in a passage the model read) and a
rule of that role backs one of its occurrences. Everything else that the text does give becomes a proposal
with a plain reason, and a name the text does not give is dropped and counted.

Every scan is linear in the passages' length and the reply's size, and nothing here is random."""

import json
import re
from bisect import bisect_left
from dataclasses import dataclass, field

from ..model import Document, Flag, Line
from .describe import _grounded, _lowest
from .model import Alias, Name, PlaceRecord, Proposal, Role
from .overrides import RoleValues
from .paragraphs import locate, paragraphs
from .places import (
    _CLOSERS,
    CAPS_STOPS,
    ISSUING_CUES,
    LINKS,
    PARTICLES,
    STOP_WORDS,
    SUFFIXES,
    Passage,
    Place,
    RoleDefinition,
    _between,
    _dotted_ok,
    _find_word,
    _quoted,
    _suffix,
    read_passages,
    spelled_out,
    word_kind,
)

MAX_NAMES = 10
MIN_NAME_CHARS = 2
MAX_NAME_CHARS = 200
BACKING = (
    "issuer.letterhead",
    "issuer.issued-by",
    "issuer.signature",
    "party.between",
    "party.definition",
    "party.signature",
)
LETTERHEAD_REST_CHARS = 80  # the rest of a letterhead line after the name
# the links a letterhead line may hold, but not end in: a line that ends in one runs on into the next (R28 d)
LETTERHEAD_LINKS = frozenset("of the for and at in on".split())
# the lower-case words the rest of a letterhead line may hold: links and contact words (R27 d; "&", also
# allowed, has no letter)
LETTERHEAD_WORDS = LETTERHEAD_LINKS | frozenset("tel fax email phone mobile web www".split())
_NEXT_WORD = re.compile(r"\s*(\S+)")
_ENUMERATOR = re.compile(r"\((?:\d+|[A-Za-z]|[ivxlcdmIVXLCDM]+)\)|(?:\d+|[A-Za-z])\.")
ROLE_WORDS = frozenset(
    """company corporation firm entity party seller buyer purchaser vendor supplier customer client contractor
    subcontractor consultant licensor licensee lessor lessee landlord tenant borrower lender employer employee
    distributor manufacturer reseller agent principal franchisor franchisee provider recipient discloser partner
    member owner operator sponsor investor guarantor assignor assignee grantor grantee trustee beneficiary
    affiliate subsidiary parent user issuer holder bank government authority department agency commission board
    ministry office service council committee secretary director administrator
    developer publisher insurer insured reinsurer carrier shipper consignor consignee servicer originator
    depositor underwriter obligor obligee pledgor pledgee mortgagor mortgagee sublessor sublessee sublicensor
    sublicensee producer artist author talent venturer collaborator dealer broker merchant retailer wholesaler
    importer exporter transferor transferee acquirer host payer payee debtor creditor surety indemnitor
    indemnitee executive officer adviser advisor manager counterparty""".split()
)
ROLE_QUALIFIERS = frozenset(
    """disclosing receiving first second third other contracting defaulting non-defaulting indemnifying
    indemnified relevant each either both""".split()
)
# a document's title or type ("Services Agreement", "Memorandum", "Revenue Procedure"): a name whose first or
# last word is one of these is no name (R25 b)
DOCUMENT_WORDS = frozenset(
    """agreement contract memorandum licence license procedure notice circular letter template schedule
    exhibit annex appendix addendum amendment report deed lease announcement ruling bulletin guidance
    regulation regulations order statement form terms conditions minutes invoice""".split()
)
# the document words of a contract: a formation sentence's first document word is one (R28 a); "memorandum"
# counts only before "of understanding" or "of agreement", and "letter" only before "agreement"
CONTRACT_WORDS = frozenset(
    """agreement contract licence license lease deed amendment addendum schedule exhibit annex appendix terms
    conditions statement""".split()
)
# the lower-case words a title may hold before its document word (R28 a ii; "&", also allowed, has no letter)
TITLE_LINKS = frozenset("of to and for the".split())
# a title's first word is none of these function and part-reference words: "Under the Settlement Agreement
# between", "WHEREAS the Loan Agreement between" and "Chapter 4 of the Agreement between" refer to an
# agreement between others, they do not form the document (R29 a iii)
FUNCTION_WORDS = frozenset(
    """about above according after against along also although among and around as at because before
    besides between beyond but by concerning despite during except following for from further however if in
    including into like moreover nor notwithstanding of on once or per pursuant regarding since so subject
    than then though through throughout to toward towards under unless until upon via when where whereas
    whether while with within without yet chapter article section subsection part subpart paragraph
    subparagraph clause item""".split()
)
# a trade-name or former-name marker ("Acme Inc. d/b/a Beta Shops", "F/K/A Acme"): a name that holds one as a
# whole word is dropped (R26 c ii, R27 b, R28 c)
TRADE_MARKERS = frozenset(
    "dba d/b/a d.b.a. oba fka f/k/a aka a/k/a t/a n/k/a nka a.k.a. f.k.a. n.k.a. o.b.a. formerly".split()
)
# ... and so is a name that holds one of these as whole words (R28 c)
TRADE_PHRASES = ("known as", "doing business as", "trading as", "operating as")
_ARTICLES = frozenset({"the", "a", "an"})
_MARKER_LEFT = "([{\"'\u201c\u2018"  # stripped before a word that may be a marker ...
_MARKER_RIGHT = ")]}\"'\u201d\u2019,;:."  # ... and after it
_QUOTE_PAIRS = {'"': '"', "'": "'", "\u201c": "\u201d", "\u2018": "\u2019"}  # opening mark -> closing mark
_CLOSING_QUOTES = "\"\u201d\u2019'"
_BRACKETED_WORD = re.compile(r"\s*\([^()\s]+\)\s+(\S+)")  # "(UK) Ltd"
# a name that starts with an issuing or signature cue is not a name (R18 b)
_CUE_START = re.compile(
    r"(?:(?:issued|published|prepared) by|by order of|(?:for,? (?:and|&),? )?on behalf of"
    r"|signed|from|to|by|name|title)(?![^\W_])",
    re.IGNORECASE,
)
_COMMA_LOWER = re.compile(r",\s*([^\W\d_])")
_SENTENCE_KINDS = frozenset({"issued-by", "between", "definition"})
_WINDOW = 200  # how far back a cue is looked for
# "on behalf of" in any spelling (the text is whitespace-collapsed and case-folded first)
_BEHALF_ALONE = re.compile(r"(?:for,? (?:and|&),? )?on behalf of")
_FOR_AND_BEHALF = re.compile(r"for,? (?:and|&),? on behalf of")
_SENTENCE_MARK = re.compile(r"[.!?]")
# a "By:" or "Name:" cue that starts a word (the text is whitespace-collapsed and case-folded first)
_NAME_CUE = re.compile(r"(?<![^\W_])(?:by|name):")
_SPAN_END = re.compile(r";|,\s*(?:which|who|whose|that)(?![^\W_])|\swhereas(?![^\W_])", re.IGNORECASE)
_ACRONYM = re.compile(r"[A-Z]{2,8}")
_ONE_WORD = re.compile(r"(?:the|The) (\S+)")
_PARTY_WORDS = re.compile(r"(?:the|The) \S+ (?:Party|Parties)")


@dataclass(frozen=True)
class Reply:
    issuer: tuple[str, ...]
    parties: tuple[str, ...]


def parse_reply(raw: str) -> Reply | None:
    """The reply as a `Reply`: one surrounding ```json fence and whitespace are stripped, and the rest must be
    a JSON object with exactly the keys `issuer` and `parties`, each a list of at most `MAX_NAMES` strings.
    Anything else is `None`."""
    text = raw.strip()
    if text.startswith("```"):
        end = text.find("\n")
        if end < 0 or text[:end].rstrip().lower() not in ("```", "```json") or not text.endswith("```"):
            return None
        if end + 1 > len(text) - 3:
            return None
        text = text[end + 1 : len(text) - 3].strip()
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or set(data) != {"issuer", "parties"}:
        return None
    for value in data.values():
        if (
            not isinstance(value, list)
            or len(value) > MAX_NAMES
            or not all(isinstance(v, str) for v in value)
        ):
            return None
    return Reply(tuple(data["issuer"]), tuple(data["parties"]))


@dataclass
class DocumentNames:
    issuers: list[Name] = field(default_factory=list)
    parties: list[Name] = field(default_factory=list)
    proposed: list[Proposal] = field(default_factory=list)
    aliases: list[Alias] = field(default_factory=list)
    places: list[PlaceRecord] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    unconfirmed: list[tuple[Role, str, str]] = field(default_factory=list)


# --- text helpers ---------------------------------------------------------------------------------------------


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _term_key(text: str) -> str:
    """Case-folded, whitespace collapsed, a leading "the " ignored."""
    text = _collapse(text)
    if text[:4].lower() == "the ":
        text = text[4:]
    return text.casefold()


def _punctuation_only(text: str) -> bool:
    return not any(c.isalnum() for c in text)


def _sentence_ends(text: str) -> list[int]:
    """Where a sentence ends in `text`: a full stop, "!" or "?" followed by whitespace or the end, apart from
    a dotted name abbreviation ("Ltd.", "St.") and a lone full stop closing the name itself."""
    found = []
    for match in _SENTENCE_MARK.finditer(text):
        i = match.start()
        j = i + 1
        while j < len(text) and text[j] in '"”’)]':
            j += 1
        if j < len(text) and not text[j].isspace():
            continue
        if text[i] == ".":
            begin = max(text.rfind(" ", 0, i) + 1, i - 30)
            word = text[begin : i + 1]
            if word[:1].isupper() and _dotted_ok(word):
                continue
            if j >= len(text) and not text[:i].strip():
                continue
        found.append(i)
    return found


# --- the backing rules ----------------------------------------------------------------------------------------


def _bare_word(token: str) -> str:
    """`token` without the characters that are not letters or digits at either end ("(formerly" gives
    "formerly", "e-mail:" gives "e-mail")."""
    a, b = 0, len(token)
    while a < b and not token[a].isalnum():
        a += 1
    while b > a and not token[b - 1].isalnum():
        b -= 1
    return token[a:b]


def _letterhead(text: str, start: int, end: int) -> bool:
    """The occurrence starts the line or follows only "From:"; the rest of the line has no sentence end, is at
    most `LETTERHEAD_REST_CHARS` characters, and holds no all-letter word that starts in lower case other than a
    link or contact word of `LETTERHEAD_WORDS` (R27 d, superseding R26 c v): a line that goes on in prose ("...
    announce that Canada", "registered in England") is the first line of a sentence, not a letterhead. Nor does
    the rest end in a link of `LETTERHEAD_LINKS` or "&" (R28 d): such a line runs on into the next ("Government
    of Canada and the")."""
    if _collapse(text[:start]).casefold() not in ("", "from:"):
        return False
    rest = text[end:]
    if len(rest.strip()) > LETTERHEAD_REST_CHARS or _sentence_ends(rest):
        return False
    tokens = rest.split()
    for token in tokens:
        word = _bare_word(token)
        if word.isalpha() and word[0].islower() and word.casefold() not in LETTERHEAD_WORDS:
            return False
    return not tokens or (tokens[-1] != "&" and _bare_word(tokens[-1]).casefold() not in LETTERHEAD_LINKS)


def _before(text: str, start: int) -> str:
    """The text just before `text[start]`, whitespace-collapsed, case-folded and without trailing space: the
    one form every cue and prefix is compared on. A word cut by the window is left out."""
    a = max(0, start - _WINDOW)
    if a and not text[a - 1].isspace():
        while a < start and not text[a].isspace():
            a += 1
    return _collapse(text[a:start]).casefold()


def _ends_with(head: str, cue: str) -> bool:
    """`head` ends with `cue` as whole words."""
    return head.endswith(cue) and (len(head) == len(cue) or not head[-len(cue) - 1].isalnum())


def _issued_by(text: str, start: int) -> bool:
    """An issuing cue, an optional "the ", then the occurrence. "On behalf of" in any spelling ("for and on
    behalf of", "for, & on behalf of") ends in the cue. The caller asks only in a document that is not a
    contract (R26 c iv)."""
    if start == 0 or not text[start - 1].isspace():
        return False
    head = _before(text, start)
    if _ends_with(head, "the"):
        head = head[:-3].rstrip()
    return any(_ends_with(head, cue) for cue in ISSUING_CUES)


def _runs_on(text: str, end: int) -> bool:
    """True when the name ending at `text[end]` goes on into a longer one: "," and a legal suffix, a next word
    that the name scan would take (`places.word_kind`; a comma on that word is ignored, as the scan ignores
    one on the last word of a name), a bracketed word and a legal suffix ("Acme (UK) Ltd"), or any character
    that is not an edge: only the end, whitespace, `, ; : . ) ] ! ?` and a closing quote end a name, and a
    "." only when no letter or digit follows ("Acme.com"; an apostrophe before a letter is not a quote)."""
    if end >= len(text):
        return False
    char = text[end]
    if char == ",":
        match = _NEXT_WORD.match(text, end + 1)
        return match is not None and _suffix(match.group(1))
    if char.isspace():
        bracketed = _BRACKETED_WORD.match(text, end)
        if bracketed is not None and _suffix(bracketed.group(1)):
            return True  # "Acme (UK) Ltd"
        match = _NEXT_WORD.match(text, end)
        return match is not None and word_kind(match.group(1).rstrip(",")) != "stop"
    if char in ";:)]!?":
        return False
    if char == ".":
        return end + 1 < len(text) and text[end + 1].isalnum()  # "Acme.com"
    if char in _CLOSING_QUOTES:
        return char in "'\u2019" and end + 1 < len(text) and text[end + 1].isalnum()  # "Acme's"
    return True  # a hyphen, slash, underscore, bracket or any other glue


def _left_edge(text: str, start: int) -> bool:
    """The word before the occurrence (one "the" in any case skipped) is "between" or "and", ends in ",", ";"
    or ":", or is an enumerator ("(1)", "(a)", "1.", "a.")."""
    words = text[max(0, start - 200) : start].split()
    if words and words[-1].lower() == "the":
        words.pop()
    if not words:
        return False
    word = words[-1]
    return word.lower() in ("between", "and") or word[-1] in ",;:" or _ENUMERATOR.fullmatch(word) is not None


def _whole_line(text: str, start: int, end: int) -> bool:
    return _punctuation_only(text[:start]) and _punctuation_only(text[end:])


def _signatory(text: str, start: int) -> bool:
    """The occurrence follows "By:" or "Name:"."""
    head = _before(text, start)
    return _ends_with(head, "by:") or _ends_with(head, "name:")


def _is_name_cue(text: str) -> bool:
    low = _collapse(text[:60]).casefold()
    return low.startswith("by:") or low.startswith("name:")


def _side_by_side(text: str) -> bool:
    """A cue line that holds two or more "By:" or "Name:" cues, each starting a word: two signature blocks
    side by side ("By: By: /s/ ...", "Name: A Name: B"), whose line above may hold both names (R26 c i)."""
    return len(_NAME_CUE.findall(_collapse(text).casefold())) >= 2


def _same_cue(below: str, after: str) -> bool:
    """`after`, the line directly after the cue line `below`, starts with the same "By:" or "Name:" cue: two
    blocks side by side, staggered (R28 e)."""
    low = _collapse(below[:60]).casefold()
    cue = "by:" if low.startswith("by:") else "name:"
    return _collapse(after[:60]).casefold().startswith(cue)


def _document_word(word: str) -> bool:
    """A listed document word, or one with a final "s" (`word` is case-folded; R25 b)."""
    return word in DOCUMENT_WORDS or (word.endswith("s") and word[:-1] in DOCUMENT_WORDS)


def _contract_word(words: list[str], k: int) -> bool:
    """`words[k]`, a document word (case-folded), is a contract word (`CONTRACT_WORDS`, a final "s" allowed): a
    "memorandum" only when the next two words are "of understanding" or "of agreement", a "letter" only when the
    next word is "agreement" (R28 a)."""
    word = words[k] if words[k] in DOCUMENT_WORDS else words[k][:-1]
    after = words[k + 1 : k + 3]
    if word == "memorandum":
        return after in (["of", "understanding"], ["of", "agreement"])
    if word == "letter":
        return after[:1] == ["agreement"]
    return word in CONTRACT_WORDS


def _formation(text: str) -> bool:
    """A formation sentence (R28 a, superseding R27 c; R29 a): a between sentence (`places._between`)
    that, after an optional enumerator ("1.", "(a)"), either starts with "This" in any case, or starts with a
    title: every word up to and including the first document word starts with a capital letter or a digit or
    is a link of `TITLE_LINKS`, and the first word is no article ("The", "A", "An" in any case) and none of
    `FUNCTION_WORDS` (case-folded); no whitespace token before the last "between" token ends in ":" once
    closing quotes are stripped (a field label: "Description:", "PURPOSE(S):"); and no whitespace token before
    the first document word's token ends in "," or ";" (a clause break: "WHEREAS, the", "On July 1, 2020,
    the"). Either way the first document word (R25 b, a final "s" allowed) stands before the sentence's last
    "between" and is a contract word (`_contract_word`). A word is a whitespace token without the characters
    that are not letters or digits at either end (`_bare_word`, so an opening quote is no part of it); an
    empty one is skipped. Linear."""
    tokens = text.split()
    if not _between(" ".join(tokens).lower()):
        return False
    last = max(k for k, token in enumerate(tokens) if _find_word(token.lower(), "between") >= 0)
    skip = 1 if tokens and _ENUMERATOR.fullmatch(tokens[0]) else 0
    words = [(k, word) for k in range(skip, len(tokens)) if (word := _bare_word(tokens[k]))]
    folded = [word.casefold() for _, word in words]
    found = next((j for j, word in enumerate(folded) if _document_word(word)), None)
    if found is None or words[found][0] >= last or not _contract_word(folded, found):
        return False
    if folded[0] == "this":
        return True
    if folded[0] in _ARTICLES:
        return False
    if folded[0] in FUNCTION_WORDS:  # "Under the ...", "WHEREAS the ...", "Chapter 4 of the ..." (R29 a iii)
        return False
    if any(token.rstrip(_CLOSING_QUOTES).endswith(":") for token in tokens[skip:last]):
        return False  # a field label (R29 a i)
    if any(token.endswith((",", ";")) for token in tokens[skip : words[found][0]]):
        return False  # a clause break (R29 a ii)
    return all(_capital(word[0]) or word in TITLE_LINKS for _, word in words[: found + 1])


@dataclass
class _Info:
    """A passage the model read, with what the rules need to know about it."""

    passage: Passage
    kinds: set[str] = field(default_factory=set)
    ranges: set[tuple[int, int]] = field(default_factory=set)  # the role definitions' name ranges
    above: bool = False  # the line directly above a "By:" or "Name:" line in a signature
    beside: bool = False  # ... above one that holds two or more such cues, or one directly followed by a line
    # that starts with the same cue: two blocks side by side (R26 c i, R28 e)
    formation: bool = False  # a formation sentence of a between or issued-by place: party.between backs only
    # inside one (R28 a, b)
    _depth: list[int] | None = None
    _spans: list[tuple[int, int]] | None = None

    def _scan(self) -> None:
        text = self.passage.text
        depth, level = [], 0
        for ch in text:
            depth.append(level)
            if ch == "(":
                level += 1
            elif ch == ")" and level:
                level -= 1
        ends = sorted({m.start() for m in _SPAN_END.finditer(text)} | set(_sentence_ends(text)))
        low = text.lower()
        spans: list[tuple[int, int]] = []
        last = -1
        at = _find_word(low, "between")
        while at >= 0:
            if at >= last:
                begin = at + len("between")
                k = bisect_left(ends, begin)
                while k < len(ends) and depth[ends[k]]:
                    k += 1  # a stop inside brackets does not end the span
                last = ends[k] if k < len(ends) else len(text)
                spans.append((begin, last))
            at = _find_word(low, "between", at + 7)
        self._depth, self._spans = depth, spans

    def between(self, start: int, end: int) -> bool:
        """The occurrence lies after "between" and before the earliest stop, outside brackets."""
        if self._spans is None:
            self._scan()
        assert self._depth is not None and self._spans is not None
        if self._depth[start] or self._depth[end - 1]:
            return False
        return any(a <= start and end <= b for a, b in self._spans)


@dataclass
class _Occurrence:
    info: _Info
    start: int
    end: int
    lines: list[Line]
    rank: tuple[int, int]

    @property
    def text(self) -> str:
        return self.info.passage.text[self.start : self.end]

    @property
    def accepted(self) -> bool:
        return _lowest(self.lines) == "accepted"


def _first(occurrences: list[_Occurrence]) -> _Occurrence:
    """The first occurrence on accepted lines, else the first."""
    return next((o for o in occurrences if o.accepted), occurrences[0])


class _Context:
    """The passages the model read, and everything the rules ask of them."""

    def __init__(self, document: Document, found: list[Place]):
        self.infos: dict[tuple[tuple[str, ...], str], _Info] = {}
        self.order = {line.id: k for k, line in enumerate(document.lines())}
        live = [line for line in document.lines() if not line.excluded and line.text.strip()]
        index = {line.id: k for k, line in enumerate(live)}
        for _, passage in read_passages(found):
            self.infos[(passage.line_ids, passage.text)] = _Info(passage)
        self.definitions: list[tuple[RoleDefinition, Passage]] = []
        for place in found:
            for i, passage in enumerate(place.passages):
                info = self.infos.get((passage.line_ids, passage.text))
                if info is None:
                    continue
                info.kinds.add(place.kind)
                if place.kind == "definition" and i < len(place.definitions):
                    definition = place.definitions[i]
                    info.ranges.add((definition.start, definition.end))
                    self.definitions.append((definition, passage))
                if place.kind == "signature" and i + 1 < len(place.passages):
                    below = place.passages[i + 1]
                    if (
                        _is_name_cue(below.text)
                        and passage.line_ids
                        and below.line_ids
                        and index.get(below.line_ids[0], -2) == index.get(passage.line_ids[-1], -3) + 1
                    ):
                        k = index[below.line_ids[-1]] + 1
                        if _side_by_side(below.text) or (
                            k < len(live) and _same_cue(below.text, live[k].text)
                        ):
                            info.beside = True
                        else:
                            info.above = True
        # the party test (R28 b): a formation sentence in a between or issued-by place makes parties, and
        # party.between backs only inside one; a role definition alone ('X Corp. ("X")') makes none
        formations = {
            (passage.line_ids, passage.text)
            for place in found
            if place.kind in ("between", "issued-by")
            for passage in place.passages
            if _formation(passage.text)
        }
        for key in formations & self.infos.keys():
            self.infos[key].formation = True
        self.parties = bool(formations)
        # the issuer gate (R28 b): issuer.issued-by and issuer.signature back only in a document with no between
        # place, no role definition and no formation sentence; R18 f asks the same
        self.contract = (
            any(place.kind == "between" for place in found)
            or any(place.definitions for place in found)
            or self.parties
        )
        self.terms: set[str] = set()
        for info in self.infos.values():
            text = info.passage.text
            at = text.find("(")
            while at >= 0:
                if quoted := _quoted(text, at):
                    self.terms.add(quoted[0].casefold())
                at = text.find("(", at + 1)

    # -- role terms (R15 a)

    def role_term(self, name: str, given: set[str]):
        """`("keep",)`, `("drop",)`, `("replace", defined name)` or `("propose", definition, passage)`."""
        key = _term_key(name)
        matches = [(d, p) for d, p in self.definitions if _term_key(d.term) == key]
        if matches:
            defined = {_collapse(d.name) for d, _ in matches}
            if len(defined) > 1:
                return ("drop",)  # two names for one term: ambiguous
            (only,) = defined
            if only in given:
                return ("replace", only)
            return ("propose", *matches[0])
        if key in self.terms or _role_shaped(name):
            return ("drop",)
        return ("keep",)

    # -- occurrences

    def occurrences(self, name: str) -> list[_Occurrence]:
        """Every occurrence of `name` in the passages read, in document order: its tokens joined by `\\s+`,
        case-sensitive, with no letter or digit just before or after."""
        tokens = name.split()
        if not tokens:
            return []
        pattern = re.compile(r"(?<![^\W_])" + r"\s++".join(re.escape(t) for t in tokens) + r"(?![^\W_])")
        found = []
        for info in self.infos.values():
            for match in pattern.finditer(info.passage.text):
                pieces = info.passage.resolve(match.start(), match.end())
                lines = _lines(pieces)
                if lines:
                    rank = (self.order.get(pieces[0][0].id, 0), pieces[0][1])
                    found.append(_Occurrence(info, match.start(), match.end(), lines, rank))
        found.sort(key=lambda o: o.rank)
        return found

    def letterhead(self, occurrence: _Occurrence) -> bool:
        """The occurrence is a whole name on a letterhead line of the opening (`_letterhead`)."""
        info, s, e = occurrence.info, occurrence.start, occurrence.end
        text = info.passage.text
        return "opening" in info.kinds and not _runs_on(text, e) and _letterhead(text, s, e)

    def backers(self, role: Role, occurrence: _Occurrence, letterhead: bool = True) -> list[str]:
        """The rules of `role` that back this occurrence, in `BACKING` order; `letterhead` False leaves out
        issuer.letterhead (a party of the contract is not its issuer by letterhead, R18 f)."""
        info, s, e = occurrence.info, occurrence.start, occurrence.end
        text = info.passage.text
        found = []
        whole = not _runs_on(text, e)  # every rule but a definition's exact range needs the whole name
        signing = "signature" in info.kinds
        sentence = not info.kinds.isdisjoint(_SENTENCE_KINDS)  # a sentence passage, not one line of a place
        if role == "issuer":
            # a document that makes parties has no issuer by letterhead (R28 b)
            if letterhead and not self.parties and self.letterhead(occurrence):
                found.append("issuer.letterhead")
            if whole and sentence and not self.contract and _issued_by(text, s):
                found.append("issuer.issued-by")
            if whole and signing and not self.contract:
                prefix = _collapse(text[:s]).casefold()
                if _whole_line(text, s, e) or prefix == "for" or _BEHALF_ALONE.fullmatch(prefix):
                    found.append("issuer.signature")
        else:  # only a document with a formation sentence makes parties (R28 b)
            # `info.formation` marks a formation sentence that a between or issued-by place holds
            if whole and sentence and info.formation and info.between(s, e) and _left_edge(text, s):
                found.append("party.between")
            if self.parties and (s, e) in info.ranges:
                found.append("party.definition")
            if whole and signing and self.parties and not info.beside:
                prefix = _collapse(text[:s]).casefold().rstrip(" :")
                if _FOR_AND_BEHALF.fullmatch(prefix) or (info.above and _whole_line(text, s, e)):
                    found.append("party.signature")
        return found


def _plain_listed(word: str) -> bool:
    """A listed role word or its plural in "s", "es" or "ies" ("agencies" for "agency"; case-folded)."""
    return (
        word in ROLE_WORDS
        or (word.endswith("ies") and word[:-3] + "y" in ROLE_WORDS)
        or (word.endswith("es") and word[:-2] in ROLE_WORDS)  # no listed word needs it yet (R18 d)
        or (word.endswith("s") and word[:-1] in ROLE_WORDS)
    )


def _listed(word: str) -> bool:
    """A listed role word (`word` is case-folded): with a plural, without a possessive "'s", or a word joined
    by "/" or "-" whose every part is a listed role word or a legal suffix ("Seller/Buyer", "Co-Owner"), at
    least one being a role word."""
    for mark in ("'s", "\u2019s"):
        if word.endswith(mark):
            word = word[: -len(mark)]
    if word.endswith(("s'", "s\u2019")):
        word = word[:-1]  # a plural possessive: "Sellers'"
    if _plain_listed(word):
        return True
    parts = [p for p in re.split(r"[/-]", word) if p]
    if len(parts) < 2 or len(parts) != len(re.split(r"[/-]", word)):
        return False
    return all(_plain_listed(p) or p.rstrip(".") in SUFFIXES for p in parts) and any(
        _plain_listed(p) for p in parts
    )


def _role_part(word: str) -> bool:
    """A listed role word, a role qualifier, or a label of one letter or digit."""
    word = word.rstrip(".").casefold()
    return _listed(word) or word in ROLE_QUALIFIERS or (len(word) == 1 and word.isalnum())


def _role_name(name: str) -> bool:
    """A role word: after one leading article, every word is a role word, a qualifier or a label ("Party A",
    "DISCLOSING PARTY", "Company.")."""
    words = name.split()
    if words and words[0].casefold() in _ARTICLES:
        words = words[1:]
    return bool(words) and all(_role_part(w) for w in words)


def _document_type(name: str) -> bool:
    """A document's title or type, not a name: its first or its last word, case-folded and without a trailing
    full stop, is a listed document word, or one with a final "s" (R25 b). Known cost: an organisation whose
    name starts or ends with one of these words."""
    words = name.split()
    for word in words[:1] + words[-1:]:
        word = word.rstrip(".").casefold()
        if word in DOCUMENT_WORDS or (word.endswith("s") and word[:-1] in DOCUMENT_WORDS):
            return True
    return False


def _trade_marked(name: str) -> bool:
    """A word of the name, case-folded, is a trade-name or former-name marker ("OBA Seattle Software
    Developers", "Summit Outdoor Holdings, Inc. d/b/a TrailPeak Gear", "formerly"; an opening bracket or quote
    before it and a closing one, ",", ":", ";" or a full stop after it are ignored), or the name holds a phrase
    of `TRADE_PHRASES` as whole words in any case ("trading as"): the marker joins another name of a party to
    it, so the reply is not one name as the text writes it (R26 c ii, R27 b, R28 c)."""
    markers = {marker.rstrip(".") for marker in TRADE_MARKERS}
    for word in name.split():
        if word.casefold().lstrip(_MARKER_LEFT).rstrip(_MARKER_RIGHT) in markers:
            return True
    low = name.casefold()  # the name is cleaned, so its whitespace is collapsed (`_clean`)
    return any(_find_word(low, phrase) >= 0 for phrase in TRADE_PHRASES)


def _no_name(name: str) -> bool:
    """A reply name that is no value and no proposal: a document's title or type (R25 b) or a name that holds
    a trade-name marker (R26 c ii, R27 b)."""
    return _document_type(name) or _trade_marked(name)


def _capital(char: str) -> bool:
    """A capital: a letter that is not lower case (so a caseless script passes) or a digit."""
    return char.isdigit() or (char.isalpha() and not char.islower())


def _stop_word(bare: str) -> bool:
    """A clean stop of the name scan (`places.word_kind`), apart from the case test: "and", "BY", a word that
    ends in a closer, or one with no letter."""
    return (
        bare.lower() in STOP_WORDS
        or bare in CAPS_STOPS
        or bare[-1] in _CLOSERS
        or not any(c.isalpha() for c in bare)
    )


def _name_shaped(name: str) -> bool:
    """Starts with a capital (`_capital`) and holds a capitalised word that is not a link, legal suffix, clean
    stop or role word; and is none of: a name whose first word is a legal suffix, one that holds ":", one that
    starts with an issuing or signature cue, one with a comma before a lower-case word ("Acme Ltd, a company
    ..."), or one that ends in a link, a particle, "&" or a clean stop (R18 b)."""
    words = name.split()
    if not words or not _capital(name[0]) or _suffix(words[0]):
        return False
    if ":" in name or _CUE_START.match(name):
        return False
    if any(m.group(1).islower() for m in _COMMA_LOWER.finditer(name)):
        return False
    last = words[-1]
    if last.lower() in LINKS or last in PARTICLES or _stop_word(last):  # "&" has no letter: a stop
        return False
    if last[0].islower() and not _suffix(last):
        return False  # R11(b): a word that starts with a lower-case letter is a stop ("Acme Corp delivers")
    for word in words:
        bare = word.rstrip(",")
        # the capital test is not redundant: it keeps a lower-case word ("Seller delivers") from counting
        # as a name word
        if (
            _capital(bare[:1])
            and bare.lower() not in LINKS
            and not _suffix(bare)
            and not _stop_word(bare)
            and not _listed(bare.rstrip(".,;:").casefold())
        ):
            return True
    return False


def _clean(name: str) -> str:
    """Repeat until nothing changes: strip trailing ",", ":" and ";", then one matching pair of surrounding
    quotes, straight or curly (R18 a). Whitespace is collapsed."""
    text = _collapse(name)
    while True:
        before = text
        text = text.rstrip(",:; ")
        if len(text) >= 2 and _QUOTE_PAIRS.get(text[0]) == text[-1]:
            text = text[1:-1].strip()
        if text == before:
            return text


def _role_head(name: str) -> str:
    """The cleaned name as the role-term lookup sees it: the leading lower-case words are dropped, but a last
    "the" among them stays ("and the Contractor" gives "the Contractor", so R15 a's shapes still apply)."""
    words = name.split()
    k = 0
    while k < len(words) and words[k][0].islower():
        k += 1
    if k and words[k - 1].lower() == "the":
        k -= 1
    return " ".join(words[k:])


def _lead(name: str) -> str:
    """Every leading word that starts with a lower-case letter is dropped."""
    words = name.split()
    k = 0
    while k < len(words) and words[k][0].islower():
        k += 1
    return " ".join(words[k:])


def _role_shaped(name: str) -> bool:
    """A role term with no definition: "the"/"The" and one word that is not an acronym, or and two words
    ending in Party or Parties."""
    if _PARTY_WORDS.fullmatch(name):
        return True
    match = _ONE_WORD.fullmatch(name)
    return match is not None and not _ACRONYM.fullmatch(match.group(1).replace(".", ""))


def _detail(occurrence: _Occurrence) -> str:
    text = occurrence.info.passage.text
    start = occurrence.start
    words = text[max(0, start - 60) : start].split()
    if start > 60 and words and not text[start - 61].isspace():
        words = words[1:]
    if not words:
        return "the name stands at the start of its passage"
    return f'the name follows "{" ".join(words[-4:])}"'


def _lines(pieces: list[tuple[Line, int, int]]) -> list[Line]:
    """The distinct lines of `pieces`, in order."""
    return list({line.id: line for line, _, _ in pieces}.values())


def _ground(text: str, lines: list[Line]):
    return _grounded(text, "", lines)


# --- the document -----------------------------------------------------------------------------------------------


def name_document(
    document: Document,
    found: list[Place],
    reply: Reply | None,
    *,
    model: str,
    confirm: RoleValues | None = None,
    reject: RoleValues | None = None,
) -> DocumentNames:
    """Ground `reply` in the passages the model read and back each role by rule. `confirm` and `reject` are
    the folder's `[confirm]` and `[reject]` values for this document."""
    context = _Context(document, found)
    reply = reply or Reply((), ())
    given = {_lead(_clean(name)) for name in (*reply.issuer, *reply.parties)}
    # the names of the contract's parties: the reply's parties and the role definitions' names (R18 f)
    contract_names: set[str] = {_collapse(d.name) for d, _ in context.definitions}
    for raw in reply.parties:
        decision = context.role_term(_role_head(_clean(raw)), given)
        if decision[0] == "keep":  # a replaced role term names a definition's name, which is already in
            contract_names.add(_collapse(_lead(_clean(raw))))
    names: dict[Role, list[Name]] = {"issuer": [], "party": []}
    proposed: list[Proposal] = []
    unquoted = 0

    def propose(role: Role, text: str, lines: list[Line], reason: str) -> None:
        proposal = Proposal(role=role, reason=reason, model=model, **_ground(text, lines).model_dump())
        if not any(p.role == role and p.text == proposal.text for p in proposed):
            proposed.append(proposal)

    for role, values in (("issuer", reply.issuer), ("party", reply.parties)):
        seen: set[str] = set()
        for raw in values:
            name = _clean(raw)
            if not _lead(name) or _no_name(_lead(name)):
                continue  # no value and no proposal, even as a role term (R25 b, R26 c ii)
            decision = context.role_term(_role_head(name), given)
            if decision[0] == "drop":
                continue
            if decision[0] == "propose":
                _, definition, passage = decision
                pieces = passage.resolve(definition.start, definition.end)
                lines = _lines(pieces)
                if lines:
                    propose(role, definition.name, lines, "named only by its role term")
                continue
            name = decision[1] if decision[0] == "replace" else _lead(name)
            if not _name_shaped(name) or _role_name(name) or _no_name(name):
                continue
            if not MIN_NAME_CHARS <= len(name) <= MAX_NAME_CHARS:
                continue
            if name in seen:
                continue
            seen.add(name)
            occurrences = context.occurrences(name)
            if not occurrences:
                unquoted += 1
                continue
            if role == "party":
                signatories = [
                    o
                    for o in occurrences
                    if "signature" in o.info.kinds and _signatory(o.info.passage.text, o.start)
                ]
                if signatories:  # a signatory is never a party, whatever else would back the name (R18 e)
                    occurrence = _first(signatories)
                    propose(role, occurrence.text, occurrence.lines, "signs for a party")
                    continue
            issuer_of_party = role == "issuer" and _collapse(name) in contract_names and context.contract
            backed = [
                (o, b)
                for o in occurrences
                for b in context.backers(role, o, letterhead=not issuer_of_party)[:1]
            ]
            if backed:
                chosen = next(((o, b) for o, b in backed if o.accepted), backed[0])
                occurrence, backer = chosen
                status = _lowest(occurrence.lines)
                if status == "accepted":
                    names[role].append(
                        Name(
                            backed_by=backer,
                            model=model,
                            **_ground(occurrence.text, occurrence.lines).model_dump(),
                        )
                    )
                else:
                    propose(role, occurrence.text, occurrence.lines, f"line {status}")
                continue
            signing = [o for o in occurrences if _signatory(o.info.passage.text, o.start)]
            heads = [o for o in occurrences if issuer_of_party and context.letterhead(o)]
            if heads:  # a party of the contract is not its issuer by its letterhead (R18 f)
                occurrence = _first(heads)
                reason = "a party of this contract"
            elif role == "party" and signing:
                occurrence = _first(signing)
                reason = "signs for a party"
            else:
                occurrence = _first(occurrences)
                reason = f"no rule backs {role}: {_detail(occurrence)}"
            propose(role, occurrence.text, occurrence.lines, reason)

    rejected = {
        "issuer": {_collapse(v) for v in (reject.issuer if reject else ())},
        "party": {_collapse(v) for v in (reject.parties if reject else ())},
    }
    for role in names:
        names[role] = [n for n in names[role] if _collapse(n.text) not in rejected[role]]
    proposed = [p for p in proposed if _collapse(p.text) not in rejected[p.role]]

    unconfirmed: list[tuple[Role, str, str]] = []
    wanted = (("issuer", confirm.issuer if confirm else ()), ("party", confirm.parties if confirm else ()))
    for role, values in wanted:
        for value in dict.fromkeys(values):
            occurrences = context.occurrences(_collapse(value))
            if not occurrences:
                unconfirmed.append((role, value, "not quoted in a place"))
                continue
            accepted = next((o for o in occurrences if o.accepted), None)
            if accepted is None:
                unconfirmed.append((role, value, "on a flagged line"))
                continue
            proposed = [p for p in proposed if not (p.role == role and _collapse(p.text) == _collapse(value))]
            if not any(_collapse(n.text) == _collapse(value) for n in names[role]):
                names[role].append(
                    Name(backed_by="ragnaroq.toml", **_ground(accepted.text, accepted.lines).model_dump())
                )

    flags = []
    if unquoted:
        flags.append(
            Flag(
                rule="names.unquoted",
                severity="review",
                message=f"{unquoted} names the model gave are not in the text it read; they were dropped.",
            )
        )
    texts = {_collapse(v.text) for v in (*names["issuer"], *names["party"], *proposed)}
    return DocumentNames(
        issuers=names["issuer"],
        parties=names["party"],
        proposed=proposed,
        aliases=_aliases(document, texts),
        places=[
            PlaceRecord(
                kind=place.kind,
                line_ids=list(dict.fromkeys(i for passage in place.passages for i in passage.line_ids)),
            )
            for place in found
        ],
        flags=flags,
        unconfirmed=unconfirmed,
    )


def _aliases(document: Document, texts: set[str]) -> list[Alias]:
    """Each `spelled_out` pair of a heading or body paragraph on accepted lines whose full name or acronym is
    the text of a name or proposal."""
    aliases: list[Alias] = []
    seen: set[tuple[str, str]] = set()
    for para in paragraphs(document):
        if para.kind not in ("heading", "body"):
            continue
        for full, acronym, start, end in spelled_out(para.text):
            if _collapse(full) not in texts and acronym not in texts:
                continue
            close = para.text.find(")", end, end + 60)
            before = para.text.rfind(acronym, max(0, start - 30), start)
            low, high = (before if before >= 0 else start), (close + 1 if close >= 0 else end)
            lines = _lines(locate(para, low, high))
            key = (_collapse(full), acronym)
            if not lines or key in seen:
                continue
            grounded = _grounded(full, "", lines)
            if grounded.status != "accepted":
                continue
            seen.add(key)
            aliases.append(Alias(full=full, short=acronym, line_ids=grounded.line_ids, cite=grounded.cite))
    return aliases
