"""Markdown for a language model to read. Page breaks and review flags are HTML comments,
so they survive in the text without being mistaken for content."""

import re

from ..anchors import cite
from ..forms import SOURCE as FORM
from ..model import Document, Figure, Page
from . import Unit, table_markdown, units
from .words import Words, joined

_REMOTE = re.compile(r"^(?:https?:|//)", re.IGNORECASE)
_SAFE_PATH = re.compile(r"images/[a-z0-9][a-z0-9-]*\.[a-z0-9]+")
_MARKUP = str.maketrans({ch: "\\" + ch for ch in "\\[]<>&"})
_URL = str.maketrans({ch: f"%{ord(ch):02X}" for ch in " ()<>\\\r\n\t"})


def escape(text: str) -> str:
    """Words from a file, written so that no file can make markup: a backslash before each
    character that opens a link, an image or a tag."""
    return text.translate(_MARKUP)


def _one_line(text: str) -> str:
    return escape(" ".join(text.split()))


def _comment(text: str) -> str:
    """Text inside an HTML comment, which backslashes do not protect: nothing in it can end it."""
    return " ".join(text.split()).replace("<", "&lt;").replace(">", "&gt;")


def _destination(url: str) -> str:
    return "<" + url.translate(_URL) + ">"


def marker(page: Page) -> str:
    match page.kind:
        case "sheet":
            return f"<!-- sheet {_comment(page.name or '')} -->"
        case "slide":
            return f"<!-- slide {page.number} -->"
        case "body":
            return f"<!-- body {_comment(page.name)} -->" if page.name else "<!-- body -->"
    return f"<!-- page {page.number} -->"


def _figure(figure: Figure) -> str:
    """A saved image is embedded. One with no file is text, and a remote one a plain link, so
    no viewer fetches an address a file only named. Everything the file wrote is escaped."""
    place = f"*({_one_line(cite(figure.anchor))})*"
    description = _one_line(figure.description)
    path = figure.path
    label = f" — model: {_one_line(figure.model_description)}" if figure.model_description else ""
    if path and not _REMOTE.match(path):
        return (
            f"![{description}]({path if _SAFE_PATH.fullmatch(path) else _destination(path)}){label} {place}"
        )
    link = f"({_destination(path)})" if path and _REMOTE.match(path) else ""
    return f"[image: {description}]{link}{label} {place}"


def _text(unit: Unit, words: Words) -> str:
    if unit.figure:
        return _figure(unit.figure)
    if unit.table:
        return table_markdown(unit.table, escape)
    return "".join(
        before + escape(line.text[start:end]) for line, start, end, before in joined(unit.lines, words)
    )


def to_markdown(document: Document, include: tuple[str, ...] = ("accepted", "flagged")) -> str:
    out: list[str] = []
    page = 0
    parts = {p.number: p for p in document.pages}
    words = Words(document)
    for unit in units(document):
        if unit.page != page:
            page = unit.page
            out.append(marker(parts[page]))
        out += _shown(unit, include, words)
        for number in sorted({line.page for line in unit.lines} & parts.keys()):
            if number > page:  # the unit goes on over a page: what follows it is on the last page it reaches
                page = number
                out.append(marker(parts[page]))
    unread = (p for p in document.pages if p.kind in {"failed", "scanned"})
    missing = [p.number for p in unread if all(line.source == FORM for line in p.lines)]
    if missing:
        out.append(f"<!-- no text for pages: {', '.join(map(str, missing))} -->")
    return "\n\n".join(out) + "\n"


def _shown(unit: Unit, include: tuple[str, ...], words: Words) -> list[str]:
    """What the Markdown shows of a unit: its text and, when a person must look at it, why."""
    if unit.status not in include:
        return [f"<!-- omitted ({unit.status}): {', '.join(unit.rules)} -->"]
    text = _text(unit, words)
    if not text:
        return []
    shown = [f"## {text}" if unit.kind == "heading" else text]
    if unit.status != "accepted":
        shown.append(f"<!-- {unit.status}: {', '.join(unit.rules)} -->")
    return shown
