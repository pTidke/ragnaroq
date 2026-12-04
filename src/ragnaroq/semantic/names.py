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
# a name backed as an issuer by its line alone (a letterhead or signature line) ends in a legal suffix or in
# one of these head words, as an organisation's name does ("Kestrel Credit Union", "Pennine Borough
# Council"); a document's title ("2025 Standard Mileage Rates"), a section heading or a person's line does
# not (R33 rule 2)
ORGANISATION_WORDS = frozenset(
    """administration agency association authority bank board bureau centre center college commission
    committee council department division federation foundation fund group hospital institute institution
    ministry office organisation organization partnership service services society trust union
    university""".split()
)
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
# the words, besides `CONTRACT_WORDS`, that make a role definition's term the name of a document: 'Lehman
# Brothers Inc. (the "Original Remarketing Agreement")' defines an agreement made with Lehman, not a role it
# holds in this one
INSTRUMENT_WORDS = frozenset("indenture plan note certificate prospectus".split())
# the lower-case words a title may hold before its document word (R28 a ii; "&", also allowed, has no letter)
TITLE_LINKS = frozenset("of to and for the".split())
# ... but a formation sentence's title holds no "of" before its first document word: such a title names an act
# on another document ("Approval of the Water Supply Amendment Between", "Notice of Filing of ...") (R33 rule
# 6)
FORMATION_LINKS = TITLE_LINKS - {"of"}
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
# an issuing cue that starts its sentence, after at most "Signed" (the text before the name, whitespace-
# collapsed and case-folded, a last "the" removed): "Issued by X", "Signed for and on behalf of X" (R33 rule
# 4)
_ISSUING_START = re.compile(
    r"(?:signed )?(?:(?:for,? (?:and|&),? )?on behalf of|issued by|published by|prepared by|by order of)"
)
# an execution block (R33 rule 1 a): a line that starts with a signature cue written with a capital: "By",
# "Name", "Its", "Per" or "Signature" in title or upper case, then a colon with any space before it ("By:",
# "NAME :"); "By /s/" or "BY /s/"; "/s/"; "\s\"; "Signed" or "SIGNED", then "by" or "for" in lower or upper
# case as a whole word ("Signed by", "SIGNED FOR", "Signed BY"); "Authorized", "Authorised" or "Legal" in title
# or upper case, then "Signatory" or "Representative" in title, lower or upper case, then a colon with any
# space before it ("Authorised signatory:", "LEGAL REPRESENTATIVE :"). Or the line starts with a testimonium in
# any case ("IN WITNESS WHEREOF", "in witness hereof"), or with an acceptance in any case: "accepted", "agreed",
# "acknowledged" or "confirmed", an optional "to", then "and" or "&", then one of the four as a whole word
# ("Accepted and agreed", "Agreed to and accepted"), or "accepted as of". Or the line ends in a seal or
# signature mark (`_MARKS`, case-folded).
_EXECUTION = re.compile(
    r"(?:B[Yy]|N(?:ame|AME)|I(?:ts|TS)|P(?:er|ER)|S(?:ignature|IGNATURE))\s*:|B[Yy]\s+/s/|/s/|\\s\\"
    r"|(?:Signed|SIGNED)\s+(?:by|BY|for|FOR)(?![^\W_])"
    r"|(?:Authori[sz]ed|AUTHORI[SZ]ED|Legal|LEGAL)\s+"
    r"(?:[Ss]ignatory|SIGNATORY|[Rr]epresentative|REPRESENTATIVE)\s*:"
    r"|(?i:in\s+witness\s+(?:where|there|here)of)"
    r"|(?i:(?:accepted|agreed|acknowledged|confirmed)(?:\s+to)?\s+(?:and|&)\s+(?:agreed|accepted|acknowledged"
    r"|confirmed)(?![^\W_])|accepted\s+as\s+of)"
)
_MARKS = ("(seal)", "(signature)", "(corporate seal)", "(common seal)")
# the words that open a list of the parties in a sentence, besides "between" ("by and among X, Y and Z") (R33
# rule 5)
LIST_WORDS = ("among", "amongst")
# a line of a cover block that only links the parties' lines ("BETWEEN", "and", "AND:") (R33 rule 7)
LIST_LINKS = frozenset({"between", "and", *LIST_WORDS})
# a party label that starts an opening line ("Party A:", "PARTY B :") (R33 rule 8)
_PARTY_LABEL = re.compile(r"\s*party\s?[a-z0-9]\s?[:：]\s*", re.IGNORECASE)
# where a role definition may open after a name (R33 rule 9): a bracket that holds a quoted term or
# "hereinafter" ...
_ROLE_BRACKET = re.compile(
    r"\(\s*(?:the\s+|hereinafter\s+)?[\"“‘']|\(\s*hereinafter(?![^\W_])", re.IGNORECASE
)
# ... or the word "hereinafter" itself
_HEREINAFTER = re.compile(r",?\s*hereinafter(?![^\W_])", re.IGNORECASE)
DESCRIPTOR_CHARS = 250  # a descriptor between a name and its role definition is at most this long
# a person who acts for a party (R33 rule 12): a cue before the name, back to the last list joint ...
_REP_BEFORE = re.compile(
    r"(?<![^\W_])(?:represented by|in the person of|acting through|through its|by its|legal representative"
    r"|authori[sz]ed representative)(?![^\W_])"
)
_JOINT = re.compile(r"(?<![^\W_])(?:between|among|amongst|and)(?![^\W_])|;")
# ... or a person's title and "of", or "on behalf of", just after it ("Mr. X, Managing Director of Y")
_REP_AFTER = re.compile(
    r"\s*,\s*(?:(?:acting\s+)?(?:for,?\s+(?:and|&),?\s+)?on\s+behalf\s+of|acting\s+for"
    r"|(?:its\s+|the\s+|a\s+|an\s+)?(?:[\w-]+\s+){0,2}?(?:director|president|chairman|chairwoman|chairperson"
    r"|secretary|treasurer|ceo|cfo|coo|chief\s+\w+\s+officer)\s+(?:of|for))(?![^\W_])",
    re.IGNORECASE,
)
# the words of no letter or digit a name may hold: "Procter & Gamble", "Alumni - Northern California Chapter"
# (R33 rule 15)
_JOINING_MARKS = frozenset({"&", "-", "–", "—"})
# a role bracket followed, a comma allowed, by "pursuant to" and an article before a capitalised word: the
# definition names the parties of a deal made under another document ('sold to X (the "Underwriters") pursuant to
# the Underwriting Agreement')
_PURSUANT = re.compile(r"\s*\([^()]*\)\s*,?\s*pursuant\s+to\s+(?:the|a|an)\s+(\S)", re.IGNORECASE)
# where a clause ends, back from a list: a ";", or a sentence mark (a closing quote or bracket allowed) before a
# word that starts with a capital, an opening quote or bracket first allowed ("... Inc. (the" does not end one)
_CLAUSE_END = re.compile(r";|[.!?][\"”’)]*\s+(?=[\"“(]?[A-Z])")
_HEREBY = re.compile(r"(?<![^\W_])hereby(?![^\W_])", re.IGNORECASE)
# the ways of writing a quote mark or an apostrophe that a party's quote may swap for one another (R33 rule 11)
_APOSTROPHES = "'‘’ʼ`"
_DOUBLE_QUOTES = '"“”'
_FOLD_MARKS = {c: "[" + re.escape(_APOSTROPHES) + "]" for c in _APOSTROPHES} | {
    c: "[" + re.escape(_DOUBLE_QUOTES) + "]" for c in _DOUBLE_QUOTES
}
_FOLD_TABLE = str.maketrans({c: "'" for c in _APOSTROPHES} | {c: '"' for c in _DOUBLE_QUOTES})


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
    """An issuing cue, an optional "the ", then the occurrence, and the cue starts the sentence, after at most
    "Signed": the whole text before the occurrence, whitespace-collapsed and case-folded with one final "the"
    removed, matches `_ISSUING_START` ("Issued by X under ...", "Signed for and on behalf of X"; "on behalf of"
    in any spelling: "for and on behalf of", "for, & on behalf of"). Every form of it ends in a cue of
    `places.ISSUING_CUES`. A cue after other words is about something else the sentence names ("guidance
    issued by the X", "The shares are issued by the X"), not about this document (R33 rule 4). The caller asks
    only in a document that is not a contract (R26 c iv)."""
    prefix = _collapse(text[:start]).casefold()
    if _ends_with(prefix, "the"):
        prefix = prefix[:-3].rstrip()
    return _ISSUING_START.fullmatch(prefix) is not None


def _organisation(name: str) -> bool:
    """The name's last word is a legal suffix (`places._suffix`) or, case-folded and without the characters
    that are not letters or digits at either end (`_bare_word`), a head word of `ORGANISATION_WORDS` (R33
    rule 2)."""
    tokens = name.split()
    return bool(tokens) and (_suffix(tokens[-1]) or _bare_word(tokens[-1]).casefold() in ORGANISATION_WORDS)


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
    """The word before the occurrence (one "the" in any case skipped) is "between", "and" or a word of
    `LIST_WORDS` (R33 rule 5), ends in ",", ";" or ":", or is an enumerator ("(1)", "(a)", "1.", "a.")."""
    words = text[max(0, start - 200) : start].split()
    if words and words[-1].lower() == "the":
        words.pop()
    if not words:
        return False
    word = words[-1]
    if word.lower() in ("between", "and", *LIST_WORDS) or word[-1] in ",;:":
        return True
    return _ENUMERATOR.fullmatch(word) is not None


def _entry_edge(text: str, start: int) -> bool:
    """`_left_edge`, or the word before (one "the" skipped) is "by", or nothing but punctuation stands before
    the occurrence in its passage: where a descriptor definition's name may stand (R33 rule 9 a)."""
    if _left_edge(text, start) or _punctuation_only(text[:start]):
        return True
    words = text[max(0, start - 200) : start].split()
    if words and words[-1].lower() == "the":
        words.pop()
    return bool(words) and words[-1].lower() == "by"


def _defined_after(text: str, end: int) -> bool:
    """The name ending at `text[end]` is followed by its own role definition: an optional descriptor (", a
    Delaware corporation", "a company registered in England") that starts with "a" or "an" and holds no
    bracket, ";" or sentence end and is at most `DESCRIPTOR_CHARS` long, then a role bracket ('(the
    "Company")', '(hereinafter referred to as Party A)') or the word "hereinafter" (R33 rule 9 b)."""
    rest = text[end : end + DESCRIPTOR_CHARS + 40]
    if _HEREINAFTER.match(rest):
        return True
    at = len(rest) - len(rest.lstrip(", "))
    if _ROLE_BRACKET.match(rest, at):
        return True
    if not (rest.startswith("a ", at) or rest.startswith("an ", at)):
        return False
    bracket = rest.find("(", at)
    hereinafter = _HEREINAFTER.search(rest, at)
    stop = min(x for x in (bracket, hereinafter.start() if hereinafter else -1, len(rest)) if x >= 0)
    descriptor = rest[at:stop]
    if stop - at > DESCRIPTOR_CHARS or ";" in descriptor or _sentence_ends(descriptor):
        return False
    return (hereinafter is not None and hereinafter.start() == stop) or (
        bracket == stop and _ROLE_BRACKET.match(rest, bracket) is not None
    )


def _representative(text: str, start: int, end: int) -> bool:
    """The occurrence names a person who acts for a party, not a party: the text before it in its passage,
    whitespace-collapsed and case-folded and taken back to the last "between", "among", "amongst", "and" or ";"
    however far that is, holds a representative cue (`_REP_BEFORE`: "Acme Ltd, represented by its director,
    John Smith", "Legal Representative: Zhang San"), or it is directly followed by a person's title and "of" or
    "for", or by "on behalf of" (`_REP_AFTER`: "Mr. R. Kumar, Managing Director of Kumar Textiles Ltd", "Peter
    Grant, acting on behalf of Grant Media LLC") (R33 rule 12)."""
    head = _collapse(text[:start]).casefold()
    joints = [m.end() for m in _JOINT.finditer(head)]
    if _REP_BEFORE.search(head, joints[-1] if joints else 0):
        return True
    return _REP_AFTER.match(text, end) is not None


def _related(text: str, start: int) -> bool:
    """The occurrence directly follows the word "of", or "of" and one article of `_ARTICLES`, in any case ('a
    wholly owned subsidiary of Acme plc ("Acme")', 'a shareholder of the Acme Ltd ("Acme")', 'Mr. X, in his
    individual capacity and as a member of the Y Group (the "Y Designee")'): a body named by its tie to a party or
    a person, not a party (R33 rule 13, widened by R34). The word before "of" does not matter, so rule 13's list
    of relation words is gone: every name it refused is refused here. A name that holds "of" ("Bank of America,
    N.A.") starts before it and is not refused."""
    words = text[max(0, start - 200) : start].split()
    if words and words[-1].casefold() in _ARTICLES:
        words.pop()
    return bool(words) and words[-1].casefold() == "of"


def _earlier_deal(text: str, start: int, end: int) -> bool:
    """The occurrence is defined as one of the buyers of a deal made under another document, not as a party of
    this one ('the Company and the Trust issued and sold to Lehman Brothers Inc. and Banc of America Securities
    LLC (the "Underwriters") pursuant to the Underwriting Agreement'). All of these hold:

    - its role bracket is followed, a comma allowed, by "pursuant to", then "the", "a" or "an", then a word that
      starts with a capital or a digit (`_PURSUANT`, any case);
    - the last word of the bracket, without the characters that are not letters or digits at either end, is a
      plural in "s" ("Underwriters", "Initial Purchasers");
    - the occurrence is the last of a list of at least two names that directly follows the word "to": back from
      it stand only words that start with a capital or a digit, "and" and "&", the links and particles a name
      holds ("of", "the", "de") and the commas between them, then "to"; "to" and "and" count in any case, and
      the list is joined by an "and" or by a comma that is not the one before a company suffix ("America,
      Incorporated"). The list is read only in the `_WINDOW` (200) characters before the occurrence, less a
      word their start cuts (the "to" of "into"): a list whose "to" stands further back is not refused;
    - the clause before the list's "to", back to the last ";" or the end of the last sentence however far back,
      holds no "hereby": a document that itself transfers to a list ('hereby assigns to X and Y (the
      "Assignees") pursuant to the Purchase Agreement') names its own parties.

    A single name after "to" is never refused, so a present-tense transfer, a statement of work, a grant or a
    warrant made "pursuant to" an earlier agreement keeps its party, and a preamble's list follows "between",
    "among" or "by", so an amendment made "pursuant to" an earlier agreement between its own parties is not
    refused."""
    pursuant = _PURSUANT.match(text, end)
    if pursuant is None or not _capital(pursuant.group(1)):
        return False
    bracket = text.index("(", end)
    term = text[bracket + 1 : text.index(")", bracket)].split()
    if not term or not _bare_word(term[-1]).casefold().endswith("s"):
        return False
    base = max(0, start - _WINDOW)
    tokens = list(re.finditer(r"\S+", text[base:start]))
    if base > 0 and not text[base - 1].isspace() and tokens and tokens[0].start() == 0:
        tokens = tokens[1:]  # a word the window's start cuts ("in|to") is no word of the list
    words = [token.group() for token in tokens]
    joined, following = False, text[start:end].split()[0]
    while words and words[-1].casefold() != "to":
        word = words.pop()
        if word.casefold() == "and":
            joined = True
        elif not (_capital(word[0]) or word == "&" or word in LINKS or word in PARTICLES):
            return False
        if word.endswith(","):
            joined = joined or _bare_word(following).casefold() not in SUFFIXES
        following = word
    if not words or not joined:
        return False
    # the clause before the list: back from its "to" to the last ";" or sentence end, however far back
    clause = _CLAUSE_END.split(text[: base + tokens[len(words) - 1].start()])[-1]
    return _HEREBY.search(clause) is None


def _recital(text: str) -> bool:
    """The passage is a recital: its first word, without the characters that are not letters or digits at
    either end, is "whereas" in any case ("WHEREAS, Gamma Holdings Inc., a Delaware corporation ("Parent"),
    owns ..."). A recital defines the companies, places and bodies a contract refers to, not its parties (R33
    rule 14)."""
    words = text.split(None, 1)
    return bool(words) and _bare_word(words[0]).casefold() == "whereas"


def _document_term(text: str, end: int) -> bool:
    """The first bracket after the name ending at `text[end]` (within `DESCRIPTOR_CHARS` and a little, where a
    role definition's bracket stands, and with no "hereinafter" before it) holds a quoted term
    (`places._quoted`) that names a document, not a role: its last word, without the characters that are not
    letters or digits at either end and case-folded, is a contract word (`CONTRACT_WORDS`) or one of
    `INSTRUMENT_WORDS`, a final "s" allowed ('between the Company and Lehman Brothers Inc. (the "Original
    Remarketing Agreement")'). A document word that only qualifies the role ("Contract Manufacturer") does
    not count, and neither does a document word that is no contract word ('notice to HOC (the "Rights
    Notice")', a real party)."""
    bracket = text.find("(", end, end + DESCRIPTOR_CHARS + 40)
    if bracket < 0 or _HEREINAFTER.search(text, end, bracket):
        return False  # "hereinafter" defined the role before any bracket
    quoted = _quoted(text, bracket)
    words = quoted[0].split() if quoted else []
    if not words:
        return False
    word = _bare_word(words[-1]).casefold()
    listed = CONTRACT_WORDS | INSTRUMENT_WORDS
    return word in listed or (word.endswith("s") and word[:-1] in listed)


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
    """A formation sentence (R28 a, superseding R27 c; R29 a): a between sentence (`places._between`), or one
    that holds no "between" but a word of `LIST_WORDS` ("by and among"; "between" below then means that word,
    R33 rule 5: only an issued-by place can hold such a sentence, as the between place takes between sentences
    only), that, after an optional enumerator ("1.", "(a)"), either starts with "This" in any case,
    or starts with a title: every word up to and including the first document word starts with a capital
    letter or a digit or is a link of `FORMATION_LINKS` (no "of", R33 rule 6), and the first word is no
    article ("The", "A", "An" in any case) and none of `FUNCTION_WORDS` (case-folded); no whitespace token
    before the last "between" token ends in ":" once closing quotes are stripped (a field label:
    "Description:", "PURPOSE(S):"); and no whitespace token before the first document word's token ends in ","
    or ";" (a clause break: "WHEREAS, the", "On July 1, 2020, the"). Either way the first document word (R25
    b, a final "s" allowed) stands before the sentence's last "between" and is a contract word
    (`_contract_word`). A word is a whitespace token without the characters that are not letters or digits at
    either end (`_bare_word`, so an opening quote is no part of it); an empty one is skipped. Linear."""
    tokens = text.split()
    low = " ".join(tokens).lower()
    if _between(low):
        anchors: tuple[str, ...] = ("between",)
    elif _find_word(low, "between") < 0 and any(_find_word(low, word) >= 0 for word in LIST_WORDS):
        anchors = LIST_WORDS  # "... shares costs between them" is no between sentence, and no among one
    else:
        return False
    last = max(k for k, token in enumerate(tokens) if any(_find_word(token.lower(), a) >= 0 for a in anchors))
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
    return all(_capital(word[0]) or word in FORMATION_LINKS for _, word in words[: found + 1])


def _contract_title(text: str) -> bool:
    """A contract's title or exhibit legend ("AGENCY AGREEMENT", "Exhibit 10.65", "Contract of Employment"):
    every word of the line starts with a capital letter or a digit or is a link of `TITLE_LINKS`, and its
    first or its last word is a contract word (`_contract_word`, a final "s" allowed). A word is `_bare_word`
    of a whitespace token; an empty one is skipped. A notice's title ("Notice of Road Closure", "Boat Licences
    for the Coming Season") and a line of prose ("... against your bank statements.") are none (R33 rule 1
    b)."""
    raw = [word for token in text.split() if (word := _bare_word(token))]
    if not raw or not all(_capital(word[0]) or word.casefold() in TITLE_LINKS for word in raw):
        return False
    words = [word.casefold() for word in raw]
    return any(_document_word(words[k]) and _contract_word(words, k) for k in (0, len(words) - 1))


def _executed(document: Document) -> bool:
    """The document shows an execution block: one of its lines that is not excluded starts with
    `_EXECUTION` or ends in one of `_MARKS` (R33 rule 1 a)."""
    for line in document.lines():
        text = line.text.strip()
        if not line.excluded and (_EXECUTION.match(text) or text.casefold().endswith(_MARKS)):
            return True
    return False


def _list_link(text: str) -> bool:
    """A cover block's link line: one word of `LIST_LINKS` in any case, a colon allowed (R33 rule 7)."""
    tokens = text.split()
    return len(tokens) == 1 and _bare_word(tokens[0]).casefold() in LIST_LINKS


def _held_stop(name: str) -> bool:
    """The name holds a capitalised stop word of the name scan (`CAPS_STOPS`: "TO", "ON", "BY"): it runs two
    phrases together ("THE TRUST ADVISORS TO THE SELLER TRUSTS LISTED ON SCHEDULE A") (R33 rules 7 and 8)."""
    return any(word.strip(",.") in CAPS_STOPS for word in name.split())


def _find_all(low: str, word: str) -> list[int]:
    """Every place of `word` in `low` on word boundaries (a between span starts after each, R33 rule 5)."""
    found, at = [], _find_word(low, word)
    while at >= 0:
        found.append(at)
        at = _find_word(low, word, at + len(word))
    return found


@dataclass
class _Info:
    """A passage the model read, with what the rules need to know about it."""

    passage: Passage
    kinds: set[str] = field(default_factory=set)
    ranges: set[tuple[int, int]] = field(default_factory=set)  # the role definitions' name ranges
    above: bool = False  # the line directly above a "By:" or "Name:" line in a signature
    beside: bool = False  # ... above one that holds two or more such cues, or one directly followed by a line
    # that starts with the same cue: two blocks side by side (R26 c i, R28 e)
    listed: bool = False  # an opening line just after a cover block's link line, or just before an "and" line
    # (R33 rule 7)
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
        starts = sorted((at, len(word)) for word in ("between", *LIST_WORDS) for at in _find_all(low, word))
        for at, size in starts:
            if at >= last:
                begin = at + size
                k = bisect_left(ends, begin)
                while k < len(ends) and depth[ends[k]]:
                    k += 1  # a stop inside brackets does not end the span
                last = ends[k] if k < len(ends) else len(text)
                spans.append((begin, last))
        self._depth, self._spans = depth, spans

    def between(self, start: int, end: int) -> bool:
        """The occurrence lies after "between" (or a word of `LIST_WORDS`, R33 rule 5) and before the earliest
        stop, outside brackets."""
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
        for place in found:
            if place.kind != "opening":
                continue
            passages = place.passages
            for i, passage in enumerate(passages):
                info = self.infos.get((passage.line_ids, passage.text))
                after_link = i > 0 and _list_link(passages[i - 1].text)
                before_and = i + 1 < len(passages) and _bare_word(passages[i + 1].text).casefold() == "and"
                if info is not None and (after_link or before_and):
                    info.listed = True  # a cover block: "BETWEEN" / X / "AND" / Y (R33 rule 7)
        # formation sentences (R28 a) in a between or issued-by place: party.between backs a sentence's list
        # only inside one; a role definition alone ('X Corp. ("X")') is none (R33 rule 1 b)
        formations = {
            (passage.line_ids, passage.text)
            for place in found
            if place.kind in ("between", "issued-by")
            for passage in place.passages
            if _formation(passage.text)
        }
        for key in formations & self.infos.keys():
            self.infos[key].formation = True
        self.formed = bool(formations)
        # a contract's title or exhibit legend on a line of the opening (R33 rule 1 b)
        self.titled = any(
            _contract_title(passage.text)
            for place in found
            if place.kind == "opening"
            for passage in place.passages
        )
        # the party test (R33 rule 1, replacing R28 b's): a document makes parties only when its parties executed
        # it: it shows an execution block, and a formation sentence or a contract title names them
        self.parties = (self.formed or self.titled) and _executed(document)
        # the issuer gate (R28 b): issuer.issued-by and issuer.signature back only in a document with no between
        # place, no role definition, no formation sentence and no contract title (R33 rule 3); R18 f asks the
        # same
        self.contract = (
            any(place.kind == "between" for place in found)
            or any(place.definitions for place in found)
            or self.formed
            or self.titled
        )
        # the reply's party names, whitespace-collapsed (set by name_document; R33 rule 10)
        self.replied: set[str] = set()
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

    def occurrences(self, name: str, fold: bool = False) -> list[_Occurrence]:
        """Every occurrence of `name` in the passages read, in document order: its tokens joined by `\\s+`,
        case-sensitive, with no letter or digit just before or after. With `fold`, also every spelling that
        differs from it only in letter case or in how a quote mark or apostrophe is written (`_FOLD_MARKS`, R33
        rule 11)."""
        tokens = name.split()
        if not tokens:
            return []
        if fold:
            body = r"\s++".join("".join(_FOLD_MARKS.get(c) or re.escape(c) for c in t) for t in tokens)
            pattern = re.compile(r"(?<![^\W_])" + body + r"(?![^\W_])", re.IGNORECASE)
        else:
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
        """The occurrence is a whole name on a letterhead line of the opening (`_letterhead`), shaped as an
        organisation's (`_organisation`, R33 rule 2)."""
        info, s, e = occurrence.info, occurrence.start, occurrence.end
        text = info.passage.text
        return (
            "opening" in info.kinds
            and not _runs_on(text, e)
            and _letterhead(text, s, e)
            and _organisation(occurrence.text)
        )

    def _two_replied(self, text: str, start: int, end: int) -> bool:
        """The line above two side-by-side signature blocks is exactly two of the reply's party names: this
        one and, before or after it, another (or the same) one (R33 rule 10)."""
        before, after = _collapse(text[:start]), _collapse(text[end:])
        other = before or after
        return bool(other) and not (before and after) and other in self.replied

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
            # a document with a formation sentence or a contract title has no issuer by letterhead (R28 b, R33
            # rule 3)
            if letterhead and not (self.formed or self.titled) and self.letterhead(occurrence):
                found.append("issuer.letterhead")
            if whole and sentence and not self.contract and _issued_by(text, s):
                found.append("issuer.issued-by")
            if whole and signing and not self.contract and _organisation(occurrence.text):
                prefix = _collapse(text[:s]).casefold()
                if _whole_line(text, s, e) or prefix == "for" or _BEHALF_ALONE.fullmatch(prefix):
                    found.append("issuer.signature")
            return found
        # only a document that passes the party test makes parties (R33 rule 1), and a person who acts for a
        # party is none (R33 rule 12)
        if not self.parties or _representative(text, s, e):
            return found
        # `info.formation` marks a formation sentence that a between or issued-by place holds
        if whole and sentence and info.formation and info.between(s, e) and _left_edge(text, s):
            found.append("party.between")
        if whole and info.listed and _whole_line(text, s, e) and not _held_stop(text[s:e]):
            found.append("party.between")  # a cover block: "BETWEEN" / X / "AND" / Y (R33 rule 7)
        elif (
            whole
            and "opening" in info.kinds
            and _PARTY_LABEL.fullmatch(text[:s])
            and not _held_stop(text[s:e])
        ):
            found.append("party.between")  # "Party A: X" (R33 rule 8)
        # a role definition in a recital, or directly after "of" (one article allowed), defines a body tied to the
        # parties, not a party (R33 rules 13 and 14, R34); one whose term names a document defines that
        # document, and one after "to" and before "pursuant to" another document defines the parties of an
        # earlier deal
        if (
            not _recital(text)
            and not _related(text, s)
            and not _document_term(text, e)
            and not _earlier_deal(text, s, e)
        ):
            if (s, e) in info.ranges:
                found.append("party.definition")
            elif whole and _entry_edge(text, s) and _defined_after(text, e):
                found.append("party.definition")  # 'X, a Delaware corporation ("Licensor")' (R33 rule 9)
        if whole and signing and not info.beside:
            prefix = _collapse(text[:s]).casefold().rstrip(" :")
            if _FOR_AND_BEHALF.fullmatch(prefix) or (info.above and _whole_line(text, s, e)):
                found.append("party.signature")
        elif whole and signing and self._two_replied(text, s, e):
            found.append("party.signature")  # two side-by-side blocks: "X Y", both the reply's parties (R33
            # rule 10)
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
    """A reply name that is no value and no proposal: a document's title or type (R25 b), a name that holds
    a trade-name marker (R26 c ii, R27 b), or one that holds a word with no letter or digit other than one of
    `_JOINING_MARKS`: such a word joins two names ("Acme, LLC / Beta, Inc."), a heading and its subject
    ("Section 2 --- Prices") or stands for a blank ("[●]") (R33 rule 15)."""
    return (
        _document_type(name)
        or _trade_marked(name)
        or any(_punctuation_only(word) and word not in _JOINING_MARKS for word in name.split())
    )


def _capital(char: str) -> bool:
    """A capital: a letter that is not lower case (so a caseless script passes) or a digit."""
    return char.isdigit() or (char.isalpha() and not char.islower())


def _mixed(word: str) -> bool:
    """A word that starts with a lower-case letter but holds a capital or a digit after it ("iPAYMENT",
    "eBay", "i3"): a name word, not a lower-case word of a sentence (R33 rule 16)."""
    return bool(word) and word[0].islower() and any(c.isdigit() or c.isupper() for c in word)


def _fold_key(text: str) -> str:
    """`text` whitespace-collapsed and case-folded, with every quote mark and apostrophe written one way (R33
    rule 11)."""
    return _collapse(text).translate(_FOLD_TABLE).casefold()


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
    """Starts with a capital (`_capital`) or a mixed word (`_mixed`, R33 rule 16) and holds a capitalised or
    mixed word that is not a link, legal suffix, clean stop or role word; and is none of: a name whose first
    word is a legal suffix, one that holds ":", one that starts with an issuing or signature cue, one with a
    comma before a lower-case word ("Acme Ltd, a company ..."), or one that ends in a link, a particle, "&" or
    a clean stop (R18 b). A last word that starts with a lower-case letter ends it only when it is a legal
    suffix or a mixed word."""
    words = name.split()
    if not words or not (_capital(name[0]) or _mixed(words[0])) or _suffix(words[0]):
        return False
    if ":" in name or _CUE_START.match(name):
        return False
    if any(m.group(1).islower() for m in _COMMA_LOWER.finditer(name)):
        return False
    last = words[-1]
    if last.lower() in LINKS or last in PARTICLES or _stop_word(last):  # "&" has no letter: a stop
        return False
    if last[0].islower() and not _suffix(last) and not _mixed(last):
        return False  # R11(b): a word that starts with a lower-case letter is a stop ("Acme Corp delivers")
    for word in words:
        bare = word.rstrip(",")
        # the capital test is not redundant: it keeps a lower-case word ("Seller delivers") from counting
        # as a name word; a mixed word ("iPAYMENT") counts (R33 rule 16)
        if (
            (_capital(bare[:1]) or _mixed(bare))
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
    """The cleaned name as the role-term lookup sees it: the leading lower-case words are dropped, up to a mixed
    word (`_mixed`, R33 rule 16), but a last "the" among them stays ("and the Contractor" gives "the
    Contractor", so R15 a's shapes still apply)."""
    words = name.split()
    k = 0
    while k < len(words) and words[k][0].islower() and not _mixed(words[k]):
        k += 1
    if k and words[k - 1].lower() == "the":
        k -= 1
    return " ".join(words[k:])


def _lead(name: str) -> str:
    """Every leading word that starts with a lower-case letter is dropped, up to a mixed word (`_mixed`:
    "iPAYMENT, INC." stays whole, R33 rule 16)."""
    words = name.split()
    k = 0
    while k < len(words) and words[k][0].islower() and not _mixed(words[k]):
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
    context.replied = {_collapse(_lead(_clean(raw))) for raw in reply.parties}
    given = {_lead(_clean(name)) for name in (*reply.issuer, *reply.parties)}
    # the names of the contract's parties: the reply's parties and the role definitions' names (R18 f),
    # compared in any letter case and quote-mark spelling (`_fold_key`, R33 rule 11)
    contract_names: set[str] = {_fold_key(d.name) for d, _ in context.definitions}
    for raw in reply.parties:
        decision = context.role_term(_role_head(_clean(raw)), given)
        if decision[0] == "keep":  # a replaced role term names a definition's name, which is already in
            contract_names.add(_fold_key(_lead(_clean(raw))))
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
            # a party's occurrences as the reply spells it, and then those of each spelling that differs from
            # it only in letter case or quote marks and is itself a name: the value is the text's own spelling
            # (R33 rule 11)
            spelled = [
                o
                for o in context.occurrences(name, fold=role == "party")
                if o.text.split() == name.split()
                or (
                    _name_shaped(_collapse(o.text))
                    and not _role_name(o.text)
                    and not _no_name(_collapse(o.text))
                )
            ]
            if not spelled:
                unquoted += 1
                continue
            occurrences = [o for o in spelled if o.text.split() == name.split()]
            variants = [o for o in spelled if o.text.split() != name.split()]
            if role == "party":
                signatories = [  # the reply's own spelling decides, when the text has it (R33 rule 11)
                    o
                    for o in occurrences or variants
                    if "signature" in o.info.kinds and _signatory(o.info.passage.text, o.start)
                ]
                if signatories:  # a signatory is never a party, whatever else would back the name (R18 e)
                    occurrence = _first(signatories)
                    propose(role, occurrence.text, occurrence.lines, "signs for a party")
                    continue
            issuer_of_party = role == "issuer" and _fold_key(name) in contract_names and context.contract
            backed = []
            for group in (occurrences, variants):  # the reply's own spelling first
                backed = [
                    (o, b)
                    for o in group
                    for b in context.backers(role, o, letterhead=not issuer_of_party)[:1]
                ]
                if backed:
                    break
            if backed:
                chosen = next(((o, b) for o, b in backed if o.accepted), backed[0])
                occurrence, backer = chosen
                status = _lowest(occurrence.lines)
                if status != "accepted":
                    propose(role, occurrence.text, occurrence.lines, f"line {status}")
                elif not any(
                    n.text == occurrence.text for n in names[role]
                ):  # once per spelling (R33 rule 11)
                    names[role].append(
                        Name(
                            backed_by=backer,
                            model=model,
                            **_ground(occurrence.text, occurrence.lines).model_dump(),
                        )
                    )
                continue
            signing = [o for o in spelled if _signatory(o.info.passage.text, o.start)]
            heads = [o for o in spelled if issuer_of_party and context.letterhead(o)]
            if heads:  # a party of the contract is not its issuer by its letterhead (R18 f)
                occurrence = _first(heads)
                reason = "a party of this contract"
            elif role == "party" and signing:
                occurrence = _first(signing)
                reason = "signs for a party"
            else:
                occurrence = _first(occurrences or variants)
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
