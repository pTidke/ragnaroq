"""Tables and figures as the strategies cut and label them (spec section 3, `table-rows`).

`table_groups` is 0.3's cut of a table of a file that is not a PDF into groups of rows under the
header row; `labelled` writes a group's rows for embedding, each cell as "<caption> › <header>:
<value>"; `summary_text` is a table's summary. They live here, not in `export.chunks`, so that the
chunking package does not import the module that imports it (the 0.3 baseline keeps its own copies)."""

from collections import deque

from ..anchors import Anchor
from ..export import Unit, grid_cell, grid_markdown, layout
from ..model import Cell, Line, Table


def _key(anchor: Anchor | None) -> str:
    return anchor.model_dump_json() if anchor is not None else ""


def _line_rows(unit: Unit) -> dict[int, list[Line]]:
    """The table's lines by the row of the cell each belongs to (0 is the header row). A line is
    matched to a cell by anchor, in order: two cells may share one (a Markdown row, a JSON header
    and its first value), and several lines one cell (Word's paragraphs and nested tables)."""
    waiting: dict[str, deque[int]] = {}
    for cell in unit.table.cells:
        waiting.setdefault(_key(cell.anchor), deque()).append(cell.row)
    last: dict[str, int] = {}
    rows: dict[int, list[Line]] = {}
    row = 0
    for line in unit.lines:
        key = _key(line.anchor)
        if waiting.get(key):
            row = last[key] = waiting[key].popleft()
        elif key in last:
            row = last[key]
        rows.setdefault(row, []).append(line)  # a line no cell names stays with the line before it
    return rows


def _row_chars(widths: dict[int, int], columns: int) -> int:
    """The length of "| a | b |" in a grid of `columns`, from the lengths of the cells it holds."""
    return 4 + sum(widths.values()) + 3 * (columns - 1) if columns else 2


def table_groups(unit: Unit, limit: int) -> list[Unit]:
    """A table of a file that is not a PDF, as groups of rows whose Markdown fits in `limit`, each
    with the header row (row 1) above its rows. The header's lines belong to the first group and
    are context to the others; a row that alone is over the limit is a group of its own. Only the
    rows and columns that hold a cell are laid out (`layout`), so the work follows the cells, not
    the span of a sheet; every group is laid out in the whole table's columns."""
    table = unit.table
    if len(unit.text) <= limit:
        return [unit]
    lines = _line_rows(unit)
    shown, places = layout(table)
    columns = len(places)
    cells: dict[int, list] = {}
    for cell in table.cells:
        cells.setdefault(cell.row, []).append(cell.model_copy(update={"column": places[cell.column]}))
    sizes = {}
    for row, members in cells.items():
        # of two cells at one place, the last shows
        sizes[row] = _row_chars({cell.column: len(grid_cell(cell.text)) for cell in members}, columns)
    base = sizes.get(0, _row_chars({}, columns)) + 1 + 1 + 6 * columns  # the header, then "| --- |…"
    groups: deque[list[int]] = deque()
    current, size = [], base
    for row in shown[1:]:
        cost = 1 + sizes.get(row, _row_chars({}, columns))  # a row is empty only in a table with no cells
        if current and size + cost > limit:
            groups.append(current)
            current, size = [], base
        current.append(row)
        size += cost
    groups.append(current)
    header, heads = cells.get(0, []), lines.get(0, [])
    status = table.status if table.flags else "accepted"  # an exact table's status is its lines'
    made: list[Unit] = []
    while groups:
        rows = groups.popleft()
        moved = [c.model_copy(update={"row": i}) for i, row in enumerate(rows, 1) for c in cells.get(row, [])]
        text = grid_markdown(len(rows) + 1, columns, [*header, *moved])
        if len(rows) > 1 and len(text) > limit:  # a grid too large is written cell by cell
            groups.extendleft([row] for row in reversed(rows))
            continue
        grid = Table(
            id=table.id,
            page=table.page,
            rows=len(rows) + 1,
            columns=columns,
            cells=[*header, *moved],
            status=status,
            flags=table.flags,
        )
        own = [line for row in rows for line in lines.get(row, [])]
        if not made:
            own = [*heads, *own]
        if own:  # rows with no text have nothing to show or cite
            made.append(Unit("table", unit.page, own, grid, context=heads if made else [], markdown=text))
    return made


def page_groups(unit: Unit, limit: int) -> list[Unit]:
    """A table of a PDF whose Markdown is longer than `limit`, as the rows of each page it stands on, each under the
    header row. The header's lines belong to the first group and are context to the others; a page that holds
    nothing but the header goes with the one beside it. A table on one page is whole, its lines not being matched
    to its cells."""
    table = unit.table
    if table is None or len({line.page for line in unit.lines}) < 2 or len(unit.text) <= limit:
        return [unit]
    header = [cell for cell in table.cells if cell.row == 0]
    below = min((cell.box.bottom for cell in header if cell.box), default=0.0)
    lines: dict[int, list[Line]] = {}
    for line in unit.lines:
        lines.setdefault(line.page, []).append(line)
    first = lines.get(unit.page, [])
    heads = [line for line in first if line.box and (line.box.top + line.box.bottom) / 2 < below]
    rows: dict[int, dict[int, list[Cell]]] = {page: {} for page in lines}
    page = unit.page
    for cell in table.cells:
        if cell.anchor:  # one that another cell spans has none, and stands beside it
            page = cell.anchor.page
        if cell.row:
            rows.setdefault(page, {}).setdefault(cell.row, []).append(cell)
    groups: list[tuple[int, list[Line], list[list[Cell]]]] = []
    for page, held in rows.items():
        if groups and not (held and groups[-1][2]):
            groups[-1][1].extend(lines.get(page, []))
            groups[-1][2].extend(held.values())
        else:
            groups.append((page, list(lines.get(page, [])), list(held.values())))
    made = []
    for page, own, held in groups:
        moved = [cell.model_copy(update={"row": i}) for i, row in enumerate(held, 1) for cell in row]
        grid = table.model_copy(update={"page": page, "rows": len(held) + 1, "cells": [*header, *moved]})
        made.append(Unit(unit.kind, page, own, grid, context=heads if made else []))
    return made


def _model_label(figure) -> str:
    return f"(model) {figure.model_description.strip()}" if figure.model_description else ""


def figure_embedding(figure) -> str:
    """The description, then the model's sentence marked "(model)": only the embedding sees it."""
    return "\n".join(part for part in (figure.description.strip(), _model_label(figure)) if part)


def headers(table: Table) -> dict[int, str]:
    """The text of each column's header cell (row 0) as the grid shows it; a column with no header
    text is left out."""
    return {cell.column: text for cell in table.cells if cell.row == 0 and (text := grid_cell(cell.text))}


def labelled(caption: str, table: Table, fallback: str = "", names: dict[int, str] | None = None) -> str:
    """The rows of a table (or of a group of its rows) for embedding, one line a row, each cell written
    "<caption> › <header>: <value>" and the cells of a row joined by "; ". A cell whose column has no
    header is labelled "column N" (N from 1); a cell with no text is left out. A table with no row
    under its header is `fallback`. `names` are the headers to use when they are not the table's own (a
    table cut by script keeps the names of the whole table)."""
    names = headers(table) if names is None else names
    rows: dict[int, list[Cell]] = {}
    for cell in table.cells:
        if cell.row > 0 and (cell.text or "").strip():
            rows.setdefault(cell.row, []).append(cell)
    lines = [
        "; ".join(
            f"{caption} › {names.get(cell.column) or f'column {cell.column + 1}'}: {grid_cell(cell.text)}"
            for cell in sorted(rows[row], key=lambda cell: cell.column)
        )
        for row in sorted(rows)
    ]
    return "\n".join(lines) or fallback


def summary_text(caption: str, table: Table, cited: str, limit: int, rows: int | None = None) -> str:
    """ "<caption>: <n> rows; columns <h1>, <h2>, …; range <cite>": n counts the rows below the header
    that hold a cell. The column names are cut with "…" and a count of the others when the whole
    would run over `limit`. `rows` is the count to give when the table is one of several cut from a larger
    one (by script)."""
    shown, columns = layout(table)
    names = headers(table)
    heads = [names.get(column) or f"column {column + 1}" for column in sorted(columns)]
    count = rows if rows is not None else (len(shown) - 1) if table.cells else max(table.rows - 1, 0)
    first, last = f"{caption}: {count} {'row' if count == 1 else 'rows'}; columns ", f"; range {cited}"
    text = first + ", ".join(heads) + last
    if len(text) <= limit:
        return text
    kept: list[str] = []
    for head in heads:
        more = f", … (+{len(heads) - len(kept) - 1} more)"
        if len(first) + len(", ".join([*kept, head])) + len(more) + len(last) > limit:
            break
        kept.append(head)
    rest = len(heads) - len(kept)
    return first + ", ".join(kept) + (f", … (+{rest} more)" if kept else f"… ({rest} columns)") + last
