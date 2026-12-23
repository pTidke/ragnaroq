"""Paragraphs with the lines and characters they come from."""

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

from ..export import Unit, table_markdown, units
from ..export.words import Words, joined
from ..model import Document, Figure, Line, Status, Table
from ..structure import levels, line_script

_NUMBER = re.compile(
    r"""(?:
        (?P<dotted>\d{1,3}(?:\.\d{1,3})*\.?)
      | \(\d{1,3}\) | \d{1,3}\)
      | \([a-z]\) | [a-z]\)
      | \([ivxlcdm]{1,6}\) | [ivxlcdm]{1,6}\)
      | [IVXLC]{1,6}\.
    )(?=\s|$)""",
    re.VERBOSE,
)
_LABELLED = re.compile(r"(?:Article|Section|Clause)\s+\d{1,3}(?:\.\d{1,3})*\.?(?![0-9A-Za-z])")
_BULLETS = "•◦▪-*–"


def numbering(text: str) -> str | None:
    """The paragraph's leading number token ("1.", "1.1", "(1)", "1)", "(a)", "(i)", "I.",
    "Article 5", "Section 3.", "Clause 4"), or None."""
    text = text.lstrip()
    if match := _LABELLED.match(text):
        return match.group()
    match = _NUMBER.match(text)
    if match and (not match.group("dotted") or "." in match.group()):
        return match.group()
    return None


def _marked(text: str) -> bool:
    return (len(text) > 1 and text[0] in _BULLETS and text[1].isspace()) or numbering(text) is not None


def script_starts(keys: list[str | None]) -> list[int]:
    """The indexes of the lines (given by their scripts, None for a line with none) where a line of another
    script begins. A line with no script never begins one: it stays with the line before it."""
    starts, current = [], None
    for k, key in enumerate(keys):
        if key is None:
            continue
        if current is None:
            current = key
        elif key != current:
            starts.append(k)
            current = key
    return starts


@dataclass(frozen=True)
class Span:
    """`line.text[start:end]` sits at `offset` in the paragraph's text."""

    line: Line
    start: int
    end: int
    offset: int


@dataclass
class Para:
    kind: Literal["heading", "body", "table", "image"]
    page: int
    text: str
    spans: list[Span] = field(default_factory=list)
    breaks: tuple[int, ...] = ()
    level: int = 0
    heading_path: tuple[str, ...] = ()
    table: Table | None = None
    figure: Figure | None = None
    status: Status = "accepted"
    joins: tuple[int, ...] = ()  # where in `text` the second half of a word begins that a line's end divides

    @cached_property
    def keys(self) -> list[str | None]:
        """The script of each span's line (`line_script`), for cutting by script."""
        return [line_script(span.line) for span in self.spans]

    @cached_property
    def tops(self) -> list[int]:
        """Where each span ends in `text`, in order: `locate` finds a range's first span by bisection."""
        return [span.offset + (span.end - span.start) for span in self.spans]


def _spans(unit: Unit, words: Words) -> tuple[str, list[Span], tuple[int, ...]]:
    """The text of a unit's lines, the part of each line in it, and where a line goes on with a word."""
    spans, parts, joins, offset = [], [], [], 0
    for line, start, end, before in joined(unit.lines, words):
        offset += len(before)
        if spans and not before:
            joins.append(offset)
        spans.append(Span(line, start, end, offset))
        parts += [before, line.text[start:end]]
        offset += end - start
    return "".join(parts), spans, tuple(joins)


def paragraphs(document: Document) -> list[Para]:
    """One Para per unit, in reading order; heading levels are set first."""
    levels(document)
    result: list[Para] = []
    stack: list[tuple[int, str]] = []
    words = Words(document)
    for unit in units(document):
        spans: list[Span] = []
        joins: tuple[int, ...] = ()
        level = 0
        if unit.kind == "table" and unit.table:
            text = table_markdown(unit.table)
        elif unit.kind == "image":
            text = unit.figure.description if unit.figure else ""
        else:
            text, spans, joins = _spans(unit, words)
            if not spans:
                continue
        kind = unit.kind if unit.kind in ("heading", "table", "image") else "body"
        if kind == "heading":
            level = max(unit.lines[0].level, 1)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
        marked = {s.offset for s in spans if kind == "body" and _marked(s.line.text.strip())} - set(joins)
        # a line of another script starts a sentence: no sentence runs over two scripts, so a chunk cut by
        # script (`chunking.additions`) never cuts one, and no overlap sentence has two scripts
        changes = script_starts([line_script(s.line) for s in spans]) if spans else []
        breaks = tuple(sorted(marked | {spans[k].offset for k in changes}))
        result.append(
            Para(
                kind,
                unit.page,
                text,
                spans,
                breaks,
                level,
                tuple(t for _, t in stack),
                unit.table,
                unit.figure,
                unit.status,
                joins,
            )
        )
    return result


def locate(para: Para, start: int, end: int) -> list[tuple[Line, int, int]]:
    """The lines and `(from_char, to_char)` offsets into each line's text that cover
    `para.text[start:end]`; lines the range does not touch are skipped. The spans are in order, so
    the first one the range reaches is found by bisection: a call costs the lines it returns."""
    found = []
    spans = para.spans
    for k in range(bisect_right(para.tops, start), len(spans)):
        span = spans[k]
        if span.offset >= end:
            break
        top = para.tops[k]
        low, high = max(start, span.offset), min(end, top)
        if low < high:
            found.append((span.line, span.start + low - span.offset, span.start + high - span.offset))
    return found
