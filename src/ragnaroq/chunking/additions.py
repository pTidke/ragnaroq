"""What every strategy adds to the pieces it made (spec sections 3 and 5): a chunk never mixes scripts,
each table has a summary chunk, each definition of the document's metadata has a chunk of its own, and
each chunk lists the defined terms it uses. Done once, after the strategy, so that no strategy repeats it.
"""

import re
from bisect import bisect_right
from dataclasses import replace

from ..export import Unit
from ..export.citing import citation
from ..model import Line
from ..semantic.paragraphs import Para
from ..semantic.rules import CHUNK_LIST_LIMIT
from .pieces import Piece, StrategyContext, document_parent, embedding, joined
from .tables import summary_text

WORD = re.compile(r"\w+")

Part = tuple[Para, int, int]


# --- one script to a chunk -----------------------------------------------------------------------------------


def script_runs(parts: list[Part]) -> list[list[Part]]:
    """The parts cut into runs of one script. A line's script is the set of scripts it carries; a change
    of that set from one line to the next starts a new run. A line that carries none (a number, a
    sign) never starts a run: it stays with the run before it, or with the first run when it comes
    first. A line of two scripts is one line and is not cut. The cuts fall between lines, so a part
    that spans lines of two scripts is cut at the end of the line before the change."""
    runs: list[list[Part]] = [[]]
    current: frozenset[str] | None = None
    for para, start, end in parts:
        spans, tops = para.spans, para.tops
        first = k = bisect_right(tops, start)
        if k >= len(spans) or spans[k].offset >= end:
            runs[-1].append((para, start, end))
            continue
        seen = start  # where the piece of this part in the run being made begins
        while k < len(spans) and spans[k].offset < end:
            scripts = frozenset(spans[k].line.scripts)
            if scripts and current is None:
                current = scripts
            elif scripts and scripts != current:
                if k > first:
                    runs[-1].append((para, seen, min(end, tops[k - 1])))
                if runs[-1]:
                    runs.append([])
                seen, current = max(start, spans[k].offset), scripts
            k += 1
        runs[-1].append((para, seen, end))
    return [run for run in runs if run]


def _offsets(text: str, parts: list[Part]) -> list[int] | None:
    """Where the text of each part sits in the piece's text (it also holds what is put in front of its
    parts, as an anchor), found from the end; None when one is not there."""
    found, end = [0] * len(parts), len(text)
    for i in range(len(parts) - 1, -1, -1):
        para, start, stop = parts[i]
        at = text.rfind(para.text[start:stop], 0, end)
        if at < 0:
            return None
        found[i], end = at, at
    return found


def _cut_texts(context: StrategyContext, piece: Piece, runs: list[list[Part]]) -> list[str]:
    """The text of each run: what the piece's text holds from the run's first part to its last, with
    what stands in front of the piece's first part (its anchor, a record's label) put in front of
    the runs that follow when nothing else stands between them."""
    where = _offsets(piece.text, piece.parts)
    if where is None:
        return [joined(run) for run in runs]
    original, found = piece.parts, 0

    def place(part: Part, end: bool) -> int:
        """The offset in the piece's text of the start of a run's part, or of its last character + 1."""
        nonlocal found
        para, start, stop = part
        while not (original[found][0] is para and original[found][1] <= start and stop <= original[found][2]):
            found += 1
        base, begin = where[found], original[found][1]
        return base + (stop if end else start) - begin

    lead = piece.text[: where[0]]
    texts, previous = [], 0
    for n, run in enumerate(runs):
        first = place(run[0], False)
        last = len(piece.text) if n == len(runs) - 1 else place(run[-1], True)
        if not n:
            texts.append(piece.text[:last])
        else:
            between = piece.text[previous:first]
            head = lead if not between.strip() else between.lstrip()
            texts.append(head + piece.text[first:last])
        previous = last
    return texts


def split_scripts(context: StrategyContext, made: list[Piece]) -> list[Piece]:
    """Every text piece that holds lines of more than one script, as one piece for each run of one script
    (`script_runs`), under the same parent, its anchor (if any) in front of each. Tables, figures,
    definitions and summaries are not cut: their cells are not text to cut. The pieces of a unit that
    were numbered `part_of` are numbered again."""
    expanded: list[list[Piece]] = []
    changed = False
    for piece in made:
        runs = script_runs(piece.parts) if piece.kind == "text" and piece.parts else []
        if len(runs) < 2:
            expanded.append([piece])
            continue
        changed = True
        texts = _cut_texts(context, piece, runs)
        units = {id(run): [] for run in runs}
        for unit in piece.units:
            home = next(
                (
                    run
                    for run in runs
                    if any(
                        para.table is not None and unit.table and para.table.id == unit.table.id
                        for para, _, _ in run
                    )
                ),
                runs[0],
            )
            units[id(home)].append(unit)
        expanded.append(
            [
                replace(
                    piece,
                    parts=run,
                    text=text,
                    embedding_text=embedding(context.document, piece.heading_path, text),
                    units=units[id(run)],
                )
                for run, text in zip(runs, texts, strict=True)
            ]
        )
    if not changed:
        return made
    return _renumbered(made, expanded)


def _renumbered(made: list[Piece], expanded: list[list[Piece]]) -> list[Piece]:
    """The expanded pieces in order, with `part_of` made again for each unit that grew: a unit is the run
    of pieces that count themselves 1/m, 2/m, … under one parent."""
    open_runs: dict[tuple[str, int], list[int]] = {}
    units: list[list[int]] = []  # the indexes into `made` of each unit
    for i, piece in enumerate(made):
        if piece.part_of is None:
            if len(expanded[i]) > 1:
                units.append([i])
            continue
        n, m = piece.part_of
        key = (piece.parent, m)
        run = open_runs.get(key)
        if n == 1 or run is None or len(run) + 1 != n:
            run = open_runs[key] = []
            units.append(run)
        run.append(i)
    out = [list(group) for group in expanded]
    for unit in units:
        members = [(i, k) for i in unit for k in range(len(expanded[i]))]
        total = len(members)
        if total == len(unit) and all(made[i].part_of for i in unit):
            continue
        for number, (i, k) in enumerate(members, 1):
            out[i][k] = replace(out[i][k], part_of=(number, total) if total > 1 else None)
    return [piece for group in out for piece in group]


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
    """The summary piece of each table that has a piece, by the index of the last piece of the table (the
    summary follows it). `single` makes none: its one chunk holds the table, it is not cut."""
    if context.choice.strategy == "single":
        return {}
    last: dict[int, int] = {}
    for i, piece in enumerate(made):
        if piece.kind == "table":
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
        text = summary_text(context.caption(para), para.table, citation(kept), context.max_chars)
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
    seen: set[tuple[int, int, int]] = set()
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
            text = definition.text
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
            if (id(para), start, end) in seen:
                continue
            seen.add((id(para), start, end))
            cursor[id(para)] = end
            parts, units, text = [(para, start, end)], [], definition.text
            at = next((i for s, e, i in holders.get(id(para), []) if s <= start < e), None)
        holder = made[at] if at is not None else None
        fallback = document_parent(context)
        piece = Piece(
            "definition",
            parts,
            text,
            embedding(context.document, para.heading_path, text),
            holder.parent if holder else fallback.key,
            holder.parent_cite if holder else fallback.cite,
            para.heading_path,
            terms=[definition.term],
            units=units,
            what_prefix="definition:",
        )
        if at is None:
            loose.append(piece)
        else:
            after.setdefault(at, []).append(piece)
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
