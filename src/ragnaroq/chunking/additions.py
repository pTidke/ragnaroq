"""What every strategy adds to the pieces it made (spec sections 3 and 5): a chunk never mixes scripts,
each table has a summary chunk, each definition of the document's metadata has a chunk of its own, and
each chunk lists the defined terms it uses. Done once, after the strategy, so that no strategy repeats it.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from dataclasses import replace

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
    ranges: list[tuple[int, int]], starts: list[int], text: str, start: int, end: int, room: int
) -> tuple[int, int]:
    """`start:end` of the paragraph's text widened to the sentences (`ranges`, cut at `starts`) that hold
    it, without their outer whitespace: a definition chunk never begins or ends inside a sentence (spec
    section 5). It is widened only when the result fits `room`; a longer sentence is cut by the text
    chunks (`chunk.long-sentence`), and the definition keeps its own range."""
    i = bisect_right(starts, start) - 1
    j = bisect_left(starts, end) - 1  # the sentence with a < end <= b
    first, last = start, end
    if i >= 0:
        a, b = ranges[i]
        first = a + len(text[a:b]) - len(text[a:b].lstrip())
    if 0 <= j < len(ranges):
        a, b = ranges[j]
        last = b - (len(text[a:b]) - len(text[a:b].rstrip()))
    first, last = min(first, start), max(last, end)
    return (first, last) if last - first <= room or end - start > room else (start, end)


def _cut_definition(
    ranges: list[tuple[int, int]], text: str, first: int, last: int, room: int
) -> list[tuple[int, int, bool]]:
    """`first:last` (whole sentences, longer than `room`) as ranges of whole sentences each at most `room`;
    a sentence longer than that is cut by words and marked long (`chunk.long-sentence`)."""
    inside = [(a, b) for a, b in ranges if b > first and a < last]
    found = []
    for cut in pack(text, inside, room, overlap=False):
        piece = text[max(cut.start, first) : min(cut.end, last)]
        a = max(cut.start, first) + len(piece) - len(piece.lstrip())
        b = min(cut.end, last) - (len(piece) - len(piece.rstrip()))
        if a < b:
            found.append((a, b, cut.long))
    return found


def _definitions(context: StrategyContext, made: list[Piece]) -> tuple[dict[int, list[Piece]], list[Piece]]:
    """The definition pieces of the document's metadata: each after the piece that holds its sentence (or
    its row of cells), and any whose sentence no piece holds at the end."""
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
    seen: dict[tuple[int, int, int], list[str]] = {}  # a sentence defining two terms is one piece
    after: dict[int, list[Piece]] = {}
    loose: list[Piece] = []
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
            parts, units, start = [], [Unit("table", para.page, held)], 0
            spans = [(0, 0, False)]
            text, terms = definition.text, [definition.term]
            at = holders[id(para)][-1][2] if id(para) in holders else None
        else:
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
            first, last = _whole_sentences(ranges, starts, para.text, start, end, context.max_chars)
            if (id(para), first, last) in seen:
                if definition.term not in seen[id(para), first, last]:
                    seen[id(para), first, last].append(definition.term)
                continue
            terms = seen[id(para), first, last] = [definition.term]
            if last - first > context.max_chars:  # its own sentences are over the limit: cut them whole
                spans = _cut_definition(ranges, para.text, first, last, context.max_chars)
            else:
                spans = [(first, last, False)]
        holder = made[at] if at is not None else None
        fallback = document_parent(context)
        for n, (a, b, long) in enumerate(spans, 1):
            if not held[0].table_id:
                parts, units, text = [(para, a, b)], [], para.text[a:b]
            piece = Piece(
                "definition",
                parts,
                text,
                embedding(context.document, para.heading_path, text),
                holder.parent if holder else fallback.key,
                holder.parent_cite if holder else fallback.cite,
                para.heading_path,
                part_of=(n, len(spans)) if len(spans) > 1 else None,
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
