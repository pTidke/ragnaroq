"""What every strategy adds to the pieces it made (spec sections 3 and 5): a chunk never mixes scripts,
each table has a summary chunk, each definition of the document's metadata has a chunk of its own, and
each chunk lists the defined terms it uses. Done once, after the strategy, so that no strategy repeats it.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from itertools import pairwise

from ..export import Unit, layout
from ..export.citing import citation
from ..model import Line
from ..semantic.paragraphs import Para
from ..semantic.rules import CHUNK_LIST_LIMIT
from .pieces import LONG_SENTENCE, Piece, StrategyContext, document_parent, embedding, joined
from .scripts import script_runs, split_scripts, split_unit, unit_keys
from .sentences import pack, sentences
from .tables import summary_text


def _word_class() -> str:
    """The characters of a word: what `\\w` takes, and every combining mark (a Devanagari vowel sign is
    one: `\\w` alone cuts "आयोग" into "आय" and "ग"), and the joiners that keep a conjunct whole."""
    ranges, start = [], None
    for code in range(0x300, 0x20000):
        mark = unicodedata.category(chr(code)).startswith("M")
        if mark and start is None:
            start = code
        elif not mark and start is not None:
            ranges.append(f"{re.escape(chr(start))}-{re.escape(chr(code - 1))}")
            start = None
    return "[\\w\u200c\u200d" + "".join(ranges) + "]+"


WORD = re.compile(_word_class())


# --- the defined terms a chunk uses ----------------------------------------------------------------------------


class Terms:
    """The defined terms, found in a text as whole words in any case: a trie of the words of each term,
    walked from every word of the text, so a text costs its words and the length of the longest term,
    whatever the number of terms."""

    def __init__(self, terms: list[str]):
        self.root: dict = {}
        for term in terms:
            words = [word.casefold() for word in WORD.findall(term)]
            if not words:
                continue
            node = self.root
            for word in words:
                node = node.setdefault(word, {})
            node.setdefault(None, term)  # the term as written, kept under no word

    def used(self, text: str) -> list[str]:
        """The terms in the text, in order of first use, each once, at most `CHUNK_LIST_LIMIT`."""
        if not self.root:
            return []
        words = [match.group().casefold() for match in WORD.finditer(text)]
        found: dict[str, None] = {}
        for i, word in enumerate(words):
            node = self.root.get(word)
            j = i
            while node is not None:
                if None in node:
                    found.setdefault(node[None], None)
                j += 1
                node = node.get(words[j]) if j < len(words) else None
            if len(found) >= CHUNK_LIST_LIMIT:
                break
        return list(found)[:CHUNK_LIST_LIMIT]


# --- a summary for each table, a chunk for each definition ----------------------------------------------------


def _summaries(context: StrategyContext, made: list[Piece]) -> dict[int, list[Piece]]:
    """The summary piece of each table that has a piece, by the index of the last piece that holds the table
    (the summary follows it), a list in table order when several tables end in one piece (in `single` all of
    them do): one summary for each table, in every strategy. A table of cells in more than one script has
    one summary, as it is one chunk."""
    last: dict[int, int] = {}
    for i, piece in enumerate(made):
        if piece.kind in ("table", "text"):
            for para, _, _ in piece.parts:
                if para.table is not None:
                    last[id(para)] = i
    found: dict[int, list[Piece]] = {}
    for para in context.paras:
        if para.kind != "table" or para.table is None or id(para) not in last:
            continue
        unit = context.table_unit(para)
        kept = (
            [line for line in unit.lines if not line.excluded and line.status in context.include]
            if unit
            else []
        )
        if not kept:
            continue
        at = last[id(para)]
        count = (len(layout(para.table)[0]) - 1) if para.table.cells else max(para.table.rows - 1, 0)
        text = summary_text(context.caption(para), para.table, citation(kept), context.max_chars, count)
        found.setdefault(at, []).append(
            Piece(
                "summary",
                [(para, 0, len(para.text))],
                text,
                embedding(context.document, para.heading_path, text),
                made[at].parent,
                made[at].parent_cite,
                para.heading_path,
                rules=sorted({flag.rule for flag in para.table.flags}),
                units=[Unit("table", para.page, kept)],
                what_prefix="summary:",
                what_key=para.table.id,
            )
        )
    return found


def _by_script(context: StrategyContext, piece: Piece) -> list[Piece]:
    """A definition piece as one piece for each script its words or its cells are in."""
    if piece.parts:
        runs = script_runs(piece.parts)
        if len(runs) > 1:
            return [
                replace(
                    piece,
                    parts=run.parts,
                    text=joined(run.parts),
                    embedding_text=embedding(context.document, piece.heading_path, joined(run.parts)),
                )
                for run in runs
            ]
    elif piece.units and len(unit_keys(piece.units[0])) > 1:
        cut = []
        for _, sub in split_unit(piece.units[0]):
            text = " ".join(line.text.strip() for line in sub.lines if line.text.strip())
            cut.append(
                replace(
                    piece,
                    text=text,
                    embedding_text=embedding(context.document, piece.heading_path, text),
                    units=[sub],
                )
            )
        return cut
    return [piece]


def _whole_sentences(
    ranges: list[tuple[int, int]], starts: list[int], text: str, start: int, end: int
) -> tuple[int, int]:
    """`start:end` of the paragraph's text widened to the sentences (`ranges`, cut at `starts`) that hold
    it, without their outer whitespace: a definition chunk never begins or ends inside a sentence (spec
    section 5, R32). Always widened; `_cut_definition` cuts what is then over `max_chars`."""
    i = bisect_right(starts, start) - 1
    j = bisect_left(starts, end) - 1  # the sentence with a < end <= b
    first, last = start, end
    if i >= 0:
        a, b = ranges[i]
        first = a + len(text[a:b]) - len(text[a:b].lstrip())
    if 0 <= j < len(ranges):
        a, b = ranges[j]
        last = b - (len(text[a:b]) - len(text[a:b].rstrip()))
    return min(first, start), max(last, end)


def _cut_definition(
    ranges: list[tuple[int, int]], starts: list[int], text: str, first: int, last: int, room: int
) -> list[tuple[int, int, bool]]:
    """`first:last` (whole sentences, longer than `room`) as ranges of whole sentences each at most `room`;
    a sentence longer than that is cut by words and marked long (`chunk.long-sentence`). The sentences
    are found by bisect on their starts, not by a scan of the paragraph."""
    low = max(bisect_right(starts, first) - 1, 0)
    if ranges[low][1] <= first:
        low += 1
    inside = ranges[low : bisect_left(starts, last)]
    found = []
    for cut in pack(text, inside, room, overlap=False):
        piece = text[max(cut.start, first) : min(cut.end, last)]
        a = max(cut.start, first) + len(piece) - len(piece.lstrip())
        b = min(cut.end, last) - (len(piece) - len(piece.rstrip()))
        if a < b:
            found.append((a, b, cut.long))
    return found


@dataclass
class _Span:
    """The definitions of one paragraph that begin in one sentence: whole sentences from `first` to `last`,
    cut as one span, every piece of it listing all their terms."""

    para: Para
    first: int
    last: int
    at: int | None  # the piece that holds the sentence of the first of them
    terms: list[str]


def _definitions(context: StrategyContext, made: list[Piece]) -> tuple[dict[int, list[Piece]], list[Piece]]:
    """The definition pieces of the document's metadata: each after the piece that holds its sentence (or
    its row of cells), and any whose sentence no piece holds at the end.

    A definition's text in the metadata runs to the end of its sentence as the definition finder reads it,
    which may be past the sentence in which the paragraph's next definition begins (a sentence end before a
    clause number, "developed. 2.4", is not one to the finder). So the definitions of a paragraph that begin
    in one sentence are one span, to the furthest of their ends, and a span stops before the sentence in
    which the paragraph's next span begins. The spans of a paragraph never overlap, so no two definition
    pieces hold the same text and no two chunks share an id."""
    definitions = context.meta.structure.definitions
    if not definitions:
        return {}, []
    lines: dict[str, Line] = {line.id: line for line in context.document.lines()}
    owner: dict[str, Para] = {}
    for para in context.paras:
        for span in para.spans:
            owner[span.line.id] = para
    table_owner: dict[str, Para] | None = None
    holders: dict[int, list[tuple[int, int, int]]] = {}
    for i, piece in enumerate(made):
        for para, start, end in piece.parts:
            holders.setdefault(id(para), []).append((start, end, i))
    cursor: dict[int, int] = {}
    cut: dict[int, tuple[list[tuple[int, int]], list[int]]] = {}  # each paragraph's sentences, once
    spans_of: dict[tuple[int, int], _Span] = {}  # by paragraph and first sentence
    ordered: list[_Span | tuple] = []  # spans and table definitions, in the order of their first definition
    for definition in definitions:
        held = [lines[line_id] for line_id in definition.line_ids if line_id in lines]
        if not held:
            continue
        if held[0].table_id:
            if table_owner is None:
                table_owner = {}
                for para in context.paras:
                    unit = context.table_unit(para) if para.kind == "table" else None
                    for line in unit.lines if unit else []:
                        table_owner[line.id] = para
            para = table_owner.get(held[0].id)
            if para is None:
                continue
            at = holders[id(para)][-1][2] if id(para) in holders else None
            ordered.append((para, held, definition.text, definition.term, at))
            continue
        para = owner.get(held[0].id)
        if para is None:
            continue
        start = para.text.find(definition.text, cursor.get(id(para), 0))
        if start < 0:
            start = para.text.find(definition.text)
        if start < 0:
            continue
        end = start + len(definition.text)
        cursor[id(para)] = end
        at = next((i for s, e, i in holders.get(id(para), []) if s <= start < e), None)
        if id(para) not in cut:
            found = sentences(para.text, para.breaks)
            cut[id(para)] = (found, [a for a, _ in found])
        ranges, starts = cut[id(para)]
        first, last = _whole_sentences(ranges, starts, para.text, start, end)
        span = spans_of.get((id(para), first))
        if span is None:
            span = spans_of[id(para), first] = _Span(para, first, last, at, [definition.term])
            ordered.append(span)
        else:  # a sentence defining two terms is one piece, or one set of pieces
            span.last = max(span.last, last)
            if definition.term not in span.terms:
                span.terms.append(definition.term)
    by_para: dict[int, list[_Span]] = {}
    for span in spans_of.values():
        by_para.setdefault(id(span.para), []).append(span)
    for found in by_para.values():
        found.sort(key=lambda span: span.first)
        for span, following in pairwise(found):
            if span.last > following.first:  # it ran into the next definition's sentence: stop before it
                span.last = span.first + len(span.para.text[span.first : following.first].rstrip())
    after: dict[int, list[Piece]] = {}
    loose: list[Piece] = []
    for entry in ordered:
        if isinstance(entry, _Span):
            para, at, terms = entry.para, entry.at, entry.terms
            ranges, starts = cut[id(para)]
            if entry.last - entry.first > context.max_chars:  # over the limit: cut its sentences whole
                spans = _cut_definition(ranges, starts, para.text, entry.first, entry.last, context.max_chars)
            else:
                spans = [(entry.first, entry.last, False)]
            made_of = [([(para, a, b)], [], para.text[a:b], long) for a, b, long in spans]
        else:
            para, held, text, term, at = entry
            terms = [term]
            made_of = [([], [Unit("table", para.page, held)], text, False)]
        holder = made[at] if at is not None else None
        fallback = document_parent(context)
        for n, (parts, units, text, long) in enumerate(made_of, 1):
            piece = Piece(
                "definition",
                parts,
                text,
                embedding(context.document, para.heading_path, text),
                holder.parent if holder else fallback.key,
                holder.parent_cite if holder else fallback.cite,
                para.heading_path,
                part_of=(n, len(made_of)) if len(made_of) > 1 else None,
                rules=[LONG_SENTENCE] if long else [],
                terms=terms,
                units=units,
                what_prefix="definition:",
            )
            if at is None:
                loose.extend(_by_script(context, piece))
            else:
                after.setdefault(at, []).extend(_by_script(context, piece))
    return after, loose


def with_additions(context: StrategyContext, made: list[Piece]) -> list[Piece]:
    """The strategy's pieces with one script to each, a summary after each table, a definition piece after
    the piece that holds its sentence, and each piece's defined terms."""
    made = split_scripts(context, made)
    summaries = _summaries(context, made)
    definitions, loose = _definitions(context, made)
    matcher = Terms([definition.term for definition in context.meta.structure.definitions])
    out: list[Piece] = []
    for i, piece in enumerate(made):
        out.append(replace(piece, terms=matcher.used(piece.text)))
        for extra in [*summaries.get(i, []), *definitions.get(i, [])]:
            out.append(
                extra if extra.kind == "definition" else replace(extra, terms=matcher.used(extra.text))
            )
    return [*out, *loose]
