"""One script to a chunk (spec section 5): no chunk mixes scripts, lines of another script start a new chunk
with the same parent.

A line's script is the one most of its letters are in (`structure.line_script`), so a Hindi line with an
English word in it is a Hindi line and a sentence is not cut for it. `Para.breaks` already ends a sentence where
the script changes, so no sentence, and no overlap sentence, runs over two scripts. Here, after the strategy,
each piece is cut into runs of one script. A run that only repeats what the piece before it holds (the overlap
sentence, when it is in another script than the rest of its piece) is left out, so that no chunk repeats
another. A table whose cells are in two scripts is cut into one table piece for each script (`split_unit`),
each holding the cells and the lines of its script.
"""

from bisect import bisect_right
from dataclasses import dataclass, replace

from ..export import Unit
from ..model import Cell
from ..semantic.paragraphs import Para
from ..structure import dominant_script, line_script
from .pieces import BETWEEN_PARAGRAPHS, Piece, StrategyContext, embedding, joined
from .tables import headers, labelled

Part = tuple[Para, int, int]


@dataclass
class Run:
    """Parts of one script, in order; `table` marks a table of several scripts, alone in its run."""

    parts: list[Part]
    key: str | None = None
    table: bool = False


# --- the scripts of lines, tables and units ----------------------------------------------------------------


def unit_keys(unit: Unit) -> list[str]:
    """The scripts of a unit's lines (those it holds, then those it shows), each once, in order."""
    found: dict[str, None] = {}
    for line in [*unit.lines, *unit.context]:
        if key := line_script(line):
            found.setdefault(key)
    return list(found)


def _attached(keys: list[str | None], first: str) -> list[str]:
    """Each line's script, a line with none taking the script of the line before it (`first` when it comes
    first): a number or a sign never starts a chunk."""
    current, found = first, []
    for key in keys:
        current = key or current
        found.append(current)
    return found


def split_unit(unit: Unit) -> list[tuple[str, Unit]]:
    """A unit (a table, a row of cells) of more than one script as one unit for each script of the lines it
    holds, in the order they first appear: its lines of that script (a line with no script goes with the
    line before it), the header lines it shows of that script, and, for a table, a copy of the table with the
    cells of that script (a cell with no script goes with the cell before it, in reading order). What
    a unit shows of a script that none of its own lines is in is left out."""
    own = [line_script(line) for line in unit.lines]
    order = list(dict.fromkeys(key for key in own if key)) or unit_keys(unit)[:1]
    first = order[0]
    held = _attached(own, first)
    shown = _attached([line_script(line) for line in unit.context], first)
    cells: dict[str, list[Cell]] = {key: [] for key in order}
    if unit.table is not None:
        current = first
        for cell in sorted(unit.table.cells, key=lambda cell: (cell.row, cell.column)):
            current = dominant_script(cell.text or "") or current
            if current in cells:
                cells[current].append(cell)
    made = []
    for key in order:
        lines = [line for line, at in zip(unit.lines, held, strict=True) if at == key]
        context = [line for line, at in zip(unit.context, shown, strict=True) if at == key]
        table = None
        if unit.table is not None and cells[key]:
            table = unit.table.model_copy(update={"cells": cells[key]})
        made.append((key, Unit(unit.kind, unit.page, lines, table, unit.figure, context)))
    return made


# --- runs ----------------------------------------------------------------------------------------------------


def script_runs(parts: list[Part], tables: dict[int, tuple[str, ...]] | None = None) -> list[Run]:
    """The parts cut into runs of one script. A line's script is `line_script`; a change of it from one
    line to the next starts a new run. A line that has none (a number, a sign) never starts a run: it
    stays with the run before it, or with the first run when it comes first. The cuts fall between lines,
    so a part that spans lines of two scripts is cut at the end of the line before the change. A table
    part (its paragraph's id in `tables`, with the scripts of its cells) counts as a line of its script
    when it has one, as no line when it has none, and when it has several it is a run of its own."""
    tables = tables or {}
    runs = [Run([])]
    current: str | None = None

    def begin(key: str):
        nonlocal current
        if current is not None and key != current and runs[-1].parts:
            runs.append(Run([]))
        current = runs[-1].key = key

    for para, start, end in parts:
        if para.table is not None and id(para) in tables:
            keys = tables[id(para)]
            if len(keys) > 1:
                if runs[-1].parts:
                    runs.append(Run([]))
                runs[-1].parts.append((para, start, end))
                runs[-1].table = True
                runs.append(Run([]))
                current = None
                continue
            if keys:
                begin(keys[0])
            runs[-1].parts.append((para, start, end))
            continue
        spans, tops, keys = para.spans, para.tops, para.keys
        first = k = bisect_right(tops, start)
        if k >= len(spans) or spans[k].offset >= end:
            runs[-1].parts.append((para, start, end))
            continue
        seen = start  # where the piece of this part in the run being made begins
        while k < len(spans) and spans[k].offset < end:
            if keys[k] is not None and keys[k] != current:
                if current is not None and k > first:
                    runs[-1].parts.append((para, seen, min(end, tops[k - 1])))
                if current is not None:
                    seen = max(start, spans[k].offset)
                begin(keys[k])
            k += 1
        runs[-1].parts.append((para, seen, end))
    return [run for run in runs if run.parts]


def _held(piece: Piece) -> dict[int, list[tuple[int, int]]]:
    held: dict[int, list[tuple[int, int]]] = {}
    for para, start, end in piece.parts:
        held.setdefault(id(para), []).append((start, end))
    return held


def _inside(parts: list[Part], held: dict[int, list[tuple[int, int]]]) -> bool:
    """True when every part lies inside a range the held parts cover."""
    return all(any(s <= start and end <= e for s, e in held.get(id(para), ())) for para, start, end in parts)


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


def _texts(piece: Piece, runs: list[Run]) -> tuple[list[str], list[int] | None]:
    """The text of each run: what the piece's text holds from the run's first part to its last, with the
    label that stands in front of the record, anchor or heading the run's first part belongs to put in front
    of a run that does not start at it. A label is what stands between two parts and is not blank: in a
    piece of several records (`join_small`) each record has its own, and a run takes its own record's. Also
    the record (the index of the label) each run starts in, when the piece holds more than one."""
    where = _offsets(piece.text, piece.parts)
    if where is None:
        return [joined(run.parts) for run in runs], None
    parts = piece.parts
    ends = [at + len(para.text[start:stop]) for at, (para, start, stop) in zip(where, parts, strict=True)]
    labels, segment = [piece.text[: where[0]]], [0]
    for i in range(1, len(parts)):
        gap = piece.text[ends[i - 1] : where[i]]
        labels.append(gap.lstrip() if gap.strip() else labels[-1])
        segment.append(i if gap.strip() else segment[-1])
    found = 0

    def place(part: Part, last: bool) -> tuple[int, int]:
        """The offset in the piece's text of the start of a part of a run, or of its end, and the index of the
        original part it lies in."""
        nonlocal found
        para, start, stop = part
        while not (parts[found][0] is para and parts[found][1] <= start and stop <= parts[found][2]):
            found += 1
        return where[found] + (stop if last else start) - parts[found][1], found

    texts, starts = [], []
    for n, run in enumerate(runs):
        first, at = place(run.parts[0], False)
        end = len(piece.text) if n == len(runs) - 1 else place(run.parts[-1], True)[0]
        texts.append(labels[at] + piece.text[first:end])
        starts.append(segment[at])
    return texts, starts if len(set(segment)) > 1 else None


# --- the pieces of a cut piece -------------------------------------------------------------------------------


def _table_piece(context: StrategyContext, piece: Piece, para: Para, key_unit: Unit, names=None) -> Piece:
    """A table piece for one unit of a table: its Markdown grid as text, its labelled cells to embed."""
    body = (
        labelled(context.caption(para), key_unit.table, key_unit.text, names)
        if key_unit.table
        else key_unit.text
    )
    return replace(
        piece,
        kind="table",
        parts=[(para, 0, len(para.text))],
        text=key_unit.text,
        embedding_text=embedding(context.document, piece.heading_path, body),
        units=[key_unit],
        embed_body=body,
        part_of=None,
    )


def _joined_to(context: StrategyContext, lead: Piece | None, piece: Piece, tail: Piece | None) -> Piece:
    """A table piece with a text piece of its script in front of it (a heading) and one after it."""
    text, body, parts = piece.text, piece.embed_body, piece.parts
    rules = set(piece.rules)
    if lead is not None:
        text = lead.text + BETWEEN_PARAGRAPHS + text
        body = lead.text + BETWEEN_PARAGRAPHS + body
        parts = [*lead.parts, *parts]
        rules |= set(lead.rules)
    if tail is not None:
        text = text + BETWEEN_PARAGRAPHS + tail.text
        body = body + BETWEEN_PARAGRAPHS + tail.text
        parts = [*parts, *tail.parts]
        rules |= set(tail.rules)
    return replace(
        piece,
        parts=parts,
        text=text,
        embedding_text=embedding(context.document, piece.heading_path, body),
        embed_body=body,
        rules=sorted(rules),
    )


def _cut(context: StrategyContext, piece: Piece, previous: Piece | None) -> tuple[list[Piece], bool] | None:
    """The piece as one piece for each run of one script, and whether they are already counted `part_of`
    (a piece of several records counts each record's pieces alone); None when it has one run."""
    if piece.kind not in ("text", "table") or not piece.parts:
        return None
    units = {unit.table.id: unit for unit in piece.units if unit.table}
    tables = {
        id(para): tuple(unit_keys(units[para.table.id]))
        for para, _, _ in piece.parts
        if para.table is not None and para.table.id in units
    }
    runs = script_runs(piece.parts, tables)
    if len(runs) < 2 and not runs[0].table:
        return None
    if previous is not None:
        held = _held(previous)
        while len(runs) > 1 and not runs[0].table and _inside(runs[0].parts, held):
            runs.pop(0)  # the overlap sentence, in a script of its own: the piece before holds it
    texts, records = _texts(piece, runs)
    first_text = next((n for n, run in enumerate(runs) if not run.table), 0)
    assigned: dict[int, list[Unit]] = {n: [] for n in range(len(runs))}
    for unit in piece.units:  # a unit goes with the run that holds its table, else with the first text run
        n = next((n for n, run in enumerate(runs) if _in_run(unit, run)), first_text)
        assigned[n].append(unit)
    made: list[list[Piece]] = []
    scripts: list[list[str]] = []
    for n, (run, text) in enumerate(zip(runs, texts, strict=True)):
        if run.table:
            para = run.parts[0][0]
            whole = units[para.table.id]
            subs = split_unit(whole)
            names = headers(whole.table)
            made.append([_table_piece(context, piece, para, sub, names) for _, sub in subs])
            scripts.append([key for key, _ in subs])
            continue
        own = [para for para, _, _ in run.parts if para.table is not None]
        body = ""
        if own and piece.embed_body:  # a table piece's text to embed labels its cells
            unit = units[own[0].table.id]
            labelled_rows = (
                labelled(context.caption(own[0]), unit.table, unit.text) if unit.table else unit.text
            )
            body = text.replace(unit.text, labelled_rows, 1)
        made.append(
            [
                replace(
                    piece,
                    kind="table" if piece.kind == "table" and own else "text",
                    parts=run.parts,
                    text=text,
                    embedding_text=embedding(context.document, piece.heading_path, body or text),
                    embed_body=body,
                    units=assigned[n],
                )
            ]
        )
        scripts.append([])
    # a heading before a table, or text after it, in one of the table's scripts, joins that table piece
    for n, run in enumerate(runs):
        if not run.table:
            continue
        before = n > 0 and not runs[n - 1].table and made[n - 1]
        after = n + 1 < len(runs) and not runs[n + 1].table and made[n + 1]
        if before and (i := _slot(scripts[n], runs[n - 1].key)) is not None:
            made[n][i] = _joined_to(context, made[n - 1][0], made[n][i], None)
            made[n - 1] = []
        if after and (i := _slot(scripts[n], runs[n + 1].key)) is not None:
            made[n][i] = _joined_to(context, None, made[n][i], made[n + 1][0])
            made[n + 1] = []
    if records is not None and piece.part_of is None:
        # several records joined into one piece (`join_small`): each is a unit of its own, counted alone
        count = {record: records.count(record) for record in set(records)}
        seen: dict[int, int] = {}
        for n, record in enumerate(records):
            if runs[n].table or made[n] == [] or len(made[n]) != 1:
                continue
            seen[record] = seen.get(record, 0) + 1
            if count[record] > 1:
                made[n] = [replace(made[n][0], part_of=(seen[record], count[record]))]
        return [one for group in made for one in group], True
    return [one for group in made for one in group], False


def _slot(keys: list[str], key: str | None) -> int | None:
    """The first of a table's scripts that is the text's, or the first when the text has none; None otherwise."""
    return keys.index(key) if key in keys else (0 if key is None else None)


def _in_run(unit: Unit, run: Run) -> bool:
    return any(
        p.table is not None and unit.table is not None and p.table.id == unit.table.id
        for p, _, _ in run.parts
    )


def _renumbered(made: list[Piece], expanded: list[list[Piece]], counted: set[int]) -> list[Piece]:
    """The expanded pieces in order, with `part_of` made again for each unit that grew: a unit is the run
    of pieces that count themselves 1/m, 2/m, … under one parent."""
    open_runs: dict[tuple[str, int], list[int]] = {}
    units: list[list[int]] = []  # the indexes into `made` of each unit
    for i, piece in enumerate(made):
        if piece.part_of is None:
            if len(expanded[i]) > 1 and i not in counted:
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


def split_scripts(context: StrategyContext, made: list[Piece]) -> list[Piece]:
    """Every piece that holds lines of more than one script as one piece for each run of one script
    (`script_runs`), under the same parent, its anchor (if any) in front of each; a run that only repeats
    the piece before it is left out, and a table of several scripts is one table piece for each. The pieces
    of a unit that were numbered `part_of` are numbered again."""
    expanded: list[list[Piece]] = []
    counted: set[int] = set()
    changed = False
    previous = None
    for i, piece in enumerate(made):
        cut = _cut(context, piece, previous)
        changed = changed or cut is not None
        expanded.append(cut[0] if cut is not None else [piece])
        if cut is not None and cut[1]:
            counted.add(i)
        previous = piece
    return _renumbered(made, expanded, counted) if changed else made
