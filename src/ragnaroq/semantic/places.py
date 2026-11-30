"""Places where issuers and parties are named.

A place is a run of whole passages, each a line or a sentence, that a rule or a model reads for the names of
a document's issuer and parties: the opening, the sentences with an issuing cue, the sentences that open a
contract "between ... and ...", the bracketed role definitions and the signature. Every passage keeps the ids
of the lines it covers and a way back from a range of its text to those lines.

Every scan is linear in the text. The name scan behind a bracket looks at most ten words and 200 characters
back, a bracket's closing quote at most a few dozen characters ahead, and the cues are found by `str.find`
on word boundaries: no regular expression runs over a sentence, so hostile text cannot make one quadratic.
"""

import re
from bisect import bisect_right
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
SIGNATURE_CUES = (
    "signed", "for and on behalf of", "by:", "name:", "title:", "authorised signatory", "authorized signatory",
)  # fmt: skip

NAME_WORDS = 10  # a name is at most this many words ...
NAME_CHARS = 200  # ... and this many characters (a longer name is dropped in Task 6 anyway)
TERM_CHARS = 60  # a role term is at most this long
LINKS = frozenset({"of", "the", "for", "&"})
SUFFIXES = frozenset(
    {"ltd", "inc", "plc", "llc", "llp", "lp", "pvt", "co", "corp", "limited", "gmbh", "ag", "sa", "nv", "bv", "pty", "na"}
)  # fmt: skip
QUOTES = '"“”'
_WORD = re.compile(r"\S+")
_LABEL_ENDS = (":", ";", "!", "?")
_ACRONYM = re.compile(r"[A-Z]{2,8}")
_KIND_ORDER = ("opening", "issued-by", "between", "definition", "signature")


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


def _between(low: str) -> bool:
    """A sentence (lower-cased) with "between" then "and", "by and between", or "made" or "entered into"
    before "between". The first "between" decides all but "by and between", which any one may complete."""
    first = _find_word(low, "between")
    if first < 0:
        return False
    if _find_word(low, "and", first + 7) >= 0:
        return True
    if _find_word(low, "made", 0, first) >= 0 or _find_word(low, "entered into", 0, first) >= 0:
        return True
    at = first
    while at >= 0:
        j = at
        while j > 0 and low[j - 1].isspace():
            j -= 1
        if low.endswith("by and", 0, j) and _is_word(low, j - 6, j):
            return True
        at = _find_word(low, "between", at + 7)
    return False


# --- names and role definitions -----------------------------------------------------------------------------


def _suffix(word: str) -> bool:
    return word.lower().replace(".", "").strip(",") in SUFFIXES  # "N.A." is "na"


_NAME_ABBREVIATIONS = frozenset(
    {"mfg", "mfrs", "bros", "intl", "assn", "assoc", "ind", "inds", "dept", "univ", "natl", "svcs", "mgmt", "hldgs", "cos", "grp"}
)  # fmt: skip


def _name_sentence_starts(window: str) -> set[int]:
    """Where sentences begin in `window`, except after a dotted legal suffix or a name abbreviation or initialism
    that `sentences` does not know ("Mfg. Co", "U.S. Steel"): those words end no sentence inside a name."""
    starts = set()
    for a, _ in sentences(window):
        before = window[:a].split()
        previous = before[-1] if before else ""
        base = previous.rstrip(".").lower()
        initialism = "." in base and all(len(part) == 1 and part.isalpha() for part in base.split("."))
        if previous.endswith(".") and (initialism or base in _NAME_ABBREVIATIONS or _suffix(previous)):
            continue
        starts.add(a)
    return starts


def _name_before(text: str, stop: int) -> tuple[int, int] | None:
    """The range of the name that ends just before `text[stop]`: words are taken backwards, at most ten
    and within 200 characters, while each starts with a capital, or is `&`, `of`, `the` or `for`, or is a
    legal suffix. A comma, "and" and any other lower-case word stop the scan, as does a word ending in ":", ";", "!" or "?", a line
    break, and a sentence start (found by `sentences`): a name never begins before the sentence it is in.
    A word ending in a full stop does not stop it: "Bros.", "U.S." and "N.A." belong to names.
    Leading `of`, `the`, `for` and `&` are dropped."""
    low = max(0, stop - NAME_CHARS)
    window = text[low:stop]
    words = [(m.start() + low, m.end() + low) for m in _WORD.finditer(window)]
    if words and words[0][0] == low and low > 0 and not text[low - 1].isspace():
        words = words[1:]  # cut by the window: it belongs to a name longer than 200 characters
        cut = True
    else:
        cut = False
    starts = _name_sentence_starts(window) if words else set()
    taken: list[tuple[int, int]] = []
    for start, end in reversed(words):
        word = text[start:end]
        bare = word.rstrip(",")
        if bare[-1:] in _LABEL_ENDS:
            break  # a label colon, ";", "!" or "?" ends what came before
        if taken and "\n" in text[end : taken[-1][0]]:
            break  # a line break
        comma = bare != word
        if comma and taken and not _suffix(text[taken[-1][0] : taken[-1][1]]):
            break
        if not bare:
            break
        if bare.lower() == "and":
            break
        if not (bare[0].isupper() or bare.lower() in LINKS or bare == "&" or _suffix(bare)):
            break
        taken.append((start, end))
        if len(taken) == NAME_WORDS or start - low in starts:
            break  # the name begins where a sentence does
    if not taken:
        return None
    if len(taken) == len(words) and cut:
        return None  # the scan ran into the window's edge: the name is longer than 200 characters
    taken.reverse()
    while taken and text[taken[0][0] : taken[0][1]].lower() in LINKS:
        taken.pop(0)
    while taken and text[taken[-1][0] : taken[-1][1]].rstrip(",").lower() in LINKS:
        taken.pop()
    if not taken:
        return None
    start, end = taken[0][0], taken[-1][1]
    while text[end - 1] == ",":
        end -= 1
    return start, end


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
    or curly quotes: the name's range, and the term without a leading "the"."""
    return [d for d, _ in _definitions(text)]


def _inner_name(text: str, bracket: int) -> tuple[int, int, int] | None:
    """`(start, end, after)` of a name inside brackets: `(Full Name)` opened at `text[bracket]`."""
    close = text.find(")", bracket + 1, bracket + 2 + NAME_CHARS)
    if close < 0:
        return None
    words = [
        (m.start() + bracket + 1, m.end() + bracket + 1) for m in _WORD.finditer(text[bracket + 1 : close])
    ]
    if not words or len(words) > NAME_WORDS:
        return None
    for start, end in words:
        word = text[start:end]
        if not (word[0].isupper() or word in LINKS or _suffix(word)):
            return None
    while words and text[words[0][0] : words[0][1]].lower() in LINKS:
        words.pop(0)
    while words and text[words[-1][0] : words[-1][1]].lower() in LINKS:
        words.pop()
    if not words or not text[words[0][0]].isupper():
        return None
    return words[0][0], words[-1][1], close + 1


def spelled_out(text: str) -> list[tuple[str, str, int, int]]:
    """`(full, acronym, start, end)` for `Full Name (ACR)`, `ACR (Full Name)` and `Full Name (the "ACR")`;
    the acronym is two to eight capitals and `start`, `end` bound the full name in `text`."""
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
                if (named := _inner_name(text, at)) is not None:
                    found.append((text[named[0] : named[1]], word, named[0], named[1]))
        elif name:
            found.append((text[name[0] : name[1]], acronym, name[0], name[1]))
        at = text.find("(", at + 1)
    return found


# --- segments -----------------------------------------------------------------------------------------------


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
            self._ranges = sentences(self.text, self.breaks)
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
    issued: list[Passage] = []
    between: list[Passage] = []
    passages: list[Passage] = []
    defined: list[RoleDefinition] = []
    for segment in segments:
        want_issued = len(issued) < ISSUED_BY_SENTENCES
        want_between = len(between) < BETWEEN_SENTENCES and (
            segment.page <= BETWEEN_PAGES or segment.start <= BETWEEN_SHARE * total
        )
        want_defined = len(defined) < DEFINITIONS and "(" in segment.text
        if not (want_issued or want_between or want_defined):
            if (
                len(issued) >= ISSUED_BY_SENTENCES
                and len(between) >= BETWEEN_SENTENCES
                and len(defined) >= DEFINITIONS
            ):
                break
            continue
        low = segment.text.lower()
        want_issued = want_issued and _has_cue(low, ISSUING_CUES)
        want_between = want_between and _find_word(low, "between") >= 0
        found = _definitions(segment.text, DEFINITIONS - len(defined)) if want_defined else []
        if not (want_issued or want_between or found):
            continue
        ranges = segment.ranges()
        starts = [a for a, _ in ranges]
        if want_issued or want_between:
            for a, b in ranges:
                if len(issued) >= ISSUED_BY_SENTENCES or not want_issued:
                    if len(between) >= BETWEEN_SENTENCES or not want_between:
                        break
                piece = segment.text[a:b]
                low_piece = piece.lower()
                if want_issued and len(issued) < ISSUED_BY_SENTENCES and _has_cue(low_piece, ISSUING_CUES):
                    if made := _sentence(segment, a, b):
                        issued.append(made[0])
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
    return issued, between, place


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


def model_input(found: Sequence[Place]) -> str:
    """Each place as `[<kind>]` and its passages, one to a line; a passage appears once (by its lines and
    text), in the first place that holds it, and whole passages are added until the next would pass
    `MODEL_INPUT_CHARS`. A place none of whose passages fit adds no marker."""
    seen: set[tuple[tuple[str, ...], str]] = set()
    blocks: list[list[str]] = []
    size = 0
    for place in found:
        block: list[str] | None = None
        for passage in place.passages:
            key = (passage.line_ids, passage.text)
            if key in seen:
                continue
            if block is None:
                extra = (1 if blocks else 0) + len(f"[{place.kind}]\n") + len(passage.text)
            else:
                extra = 1 + len(passage.text)
            if size + extra > MODEL_INPUT_CHARS:
                return _join(blocks)
            if block is None:
                block = []
                blocks.append(block)
                block.append(place.kind)
            block.append(passage.text)
            seen.add(key)
            size += extra
    return _join(blocks)


def _join(blocks: list[list[str]]) -> str:
    return "\n".join(f"[{block[0]}]\n" + "\n".join(block[1:]) for block in blocks)
