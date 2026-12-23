"""Light structure: scripts, headings, paragraphs, title. All of it is a proposal drawn
from layout, kept simple on purpose. It changes how text is grouped, never the text.
"""

import statistics
import unicodedata
from collections import Counter
from functools import lru_cache

from . import forms, headings
from .config import Config
from .model import Document

SCRIPTS = {"LATIN": "Latn", "DEVANAGARI": "Deva"}


@lru_cache(maxsize=1 << 16)  # asked for every character of a document, several times
def script_of(ch: str) -> str | None:
    """The script of one character, named as `Line.scripts` names it; None for a character that has none."""
    if ch.isalpha() or unicodedata.category(ch).startswith("M"):
        name = unicodedata.name(ch, "").split(" ")[0]
        return SCRIPTS.get(name, name.title()[:4] or "Zzzz")
    return None


def scripts_of(text: str) -> list[str]:
    return sorted({script for ch in text if (script := script_of(ch))})


def dominant_script(text: str) -> str | None:
    """The script most of the text's characters are in (ties go to the later name); None when none has one."""
    counts: dict[str, int] = {}
    for ch in text:
        if script := script_of(ch):
            counts[script] = counts.get(script, 0) + 1
    return max(counts, key=lambda name: (counts[name], name)) if counts else None


def line_script(line) -> str | None:
    """The script of a line for cutting by script: the one it is in, or the one most of it is in when it
    carries two (a Hindi line with one English word is a Hindi line). None for a line with no letter."""
    if len(line.scripts) <= 1:
        return line.scripts[0] if line.scripts else None
    return dominant_script(line.text)


def apply(document: Document, config: Config) -> None:
    goes_on = headings.mark(document)
    for page in document.pages:
        heights = [line.box.bottom - line.box.top for line in page.lines if line.source != forms.SOURCE]
        height = statistics.median(heights) if heights else 0.0
        paragraph, previous = 0, None
        for line in page.lines:
            line.scripts = scripts_of(line.text)
            if line.scripts and config.exclude_scripts and set(line.scripts) <= set(config.exclude_scripts):
                line.excluded = "script:" + "+".join(line.scripts)
            gap = line.box.top - previous.box.bottom if previous else 0.0
            if (
                previous
                and line.id not in goes_on
                and (
                    line.role != previous.role
                    or line.role == "heading"
                    or line.table_id != previous.table_id
                    or gap > 0.6 * height
                    or (line.box.bottom < previous.box.top and not headings.runs_on(previous.text, line.text))
                )
            ):
                paragraph += 1
            line.paragraph = paragraph
            previous = line
    document.title = title(document)


def title(document: Document) -> str | None:
    """The first heading's text: all of its lines, in a PDF. Call it again after a decision that can change a
    line's text (a third reading can), since `apply` runs before the decision."""
    for page in document.pages:
        first = next((line for line in page.lines if line.role == "heading"), None)
        if first and document.source.format == "pdf":
            whole = [n for n in page.lines if n.role == "heading" and n.paragraph == first.paragraph]
            return " ".join(line.text.strip() for line in whole)
        if first:
            return first.text.strip()
    return None


def levels(document: Document) -> None:
    """Give every heading line without a level one. A PDF heading's level is the rank of its font size among the
    document's heading sizes, largest first; one with a number is as far below "1" as its number is deep. It is
    at most 6. A heading with no font size, and a heading of any other format, is level 1. A level a reader
    already set is kept."""
    ranked: dict[float | None, int] = {}
    numbered: dict[tuple[int, int], int] = {}  # how deep the number of each heading is, by its paragraph
    top = 0
    if document.source.format == "pdf":
        lines = [line for line in document.lines() if line.role == "heading"]
        sizes = sorted({line.font_size for line in lines if line.font_size}, reverse=True)
        ranked = {size: rank for rank, size in enumerate(sizes, 1)}
        firsts = {(line.page, line.paragraph): line for line in reversed(lines)}
        bare = {headings.bare_number(line.text) for line in firsts.values()} - {None}
        numbered = {
            place: depth
            for place, line in firsts.items()
            if (depth := headings.depth(line.text))
            and ((number := headings.bare_number(line.text)) is None or {number - 1, number + 1} & bare)
        }
        if numbered:
            least = min(numbered.values())
            ranks = Counter(
                ranked.get(firsts[place].font_size, 1) for place, n in numbered.items() if n == least
            )
            top = max(1, min(ranks, key=lambda rank: (-ranks[rank], rank)) - (least - 1))
    for line in document.lines():
        if line.role == "heading" and line.level == 0:
            depth = numbered.get((line.page, line.paragraph))
            line.level = min(top + depth - 1 if depth else ranked.get(line.font_size, 1), 6)
