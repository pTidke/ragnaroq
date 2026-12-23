"""Light structure: scripts, headings, paragraphs, title. All of it is a proposal drawn
from layout, kept simple on purpose. It changes how text is grouped, never the text.
"""

import re
import statistics
import unicodedata
from functools import lru_cache

from . import forms
from .config import Config
from .model import Document

HEADING_WORD = re.compile(r"^(CHAPTER|PART|SCHEDULE|ANNEXURE|APPENDIX|SECTION)\b")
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
    sizes = [
        line.font_size
        for line in document.lines()
        if line.font_size and line.role == "body"
        for _ in range(max(1, len(line.text) // 20))
    ]
    body_size = statistics.median(sizes) if sizes else None
    for page in document.pages:
        heights = [line.box.bottom - line.box.top for line in page.lines if line.source != forms.SOURCE]
        height = statistics.median(heights) if heights else 0.0
        divided = {
            id(part) for row in forms.parts(page.lines) for part in row
        }  # such as "Yes" beside its box
        paragraph, previous = 0, None
        for line in page.lines:
            line.scripts = scripts_of(line.text)
            if line.scripts and config.exclude_scripts and set(line.scripts) <= set(config.exclude_scripts):
                line.excluded = "script:" + "+".join(line.scripts)
            text = line.text.strip()
            running = line.source == forms.SOURCE or id(line) in divided
            if line.role == "body" and not running and text and len(text) <= 120:
                larger = bool(body_size and line.font_size and line.font_size >= body_size * 1.15)
                bold_title = line.bold and not text.endswith((".", ",", ";", ":"))
                if larger or bold_title or HEADING_WORD.match(text):
                    line.role = "heading"
            gap = line.box.top - previous.box.bottom if previous else 0.0
            if previous and (
                line.role != previous.role
                or line.role == "heading"
                or line.table_id != previous.table_id
                or gap > 0.6 * height
            ):
                paragraph += 1
            line.paragraph = paragraph
            previous = line
    document.title = title(document)


def title(document: Document) -> str | None:
    """The first heading's text. Call it again after a decision that can change a line's
    text (a third reading can), since `apply` runs before the decision."""
    return next((line.text.strip() for line in document.lines() if line.role == "heading"), None)


def levels(document: Document) -> None:
    """Give every heading line without a level one. A PDF heading's level is the rank of its font
    size among the document's heading sizes, largest first, capped at 6; a heading with no font size,
    and a heading of any other format, is level 1. A level a reader already set is kept."""
    ranked = {}
    if document.source.format == "pdf":
        sizes = sorted(
            {line.font_size for line in document.lines() if line.role == "heading" and line.font_size},
            reverse=True,
        )
        ranked = {size: min(rank, 6) for rank, size in enumerate(sizes, 1)}
    for line in document.lines():
        if line.role == "heading" and line.level == 0:
            line.level = ranked.get(line.font_size, 1)
