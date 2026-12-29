"""`ragnaroq-review.toml`: what a person decided on the flagged items of a folder's files. Here is how the file is
read, and what an item reads as; `policy.decide` applies it. A mistake raises `DecisionError` naming the line.

    [["contracts/hosting.pdf"]]
    sha256 = "ab12…"
    seen = true
    p1-l23 = { read = "OX2 0EL", page = "OX2 0EL" }

The header is for the person who reads the file: the content (`sha256`) says which files the entries are for."""

import hashlib
import json
import re
import tomllib
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field

from .model import Document, Figure, Flag, Line, Table

REVIEW = "ragnaroq-review.toml"
PERSON = "person"  # the source of a person's reading
READ = "person.read"  # the rule that settles a line with it
UNREADABLE = "person.unreadable"  # what a person could not read, or found not to be there
SEEN = "person.seen"  # a file that a person has seen: it asks for nobody
CHECKED = "person.checked:"  # and the key of a table, a picture or a note that a person closed

_LINE = re.compile(r"p[0-9]+-l[0-9]+")
_WHOLE = re.compile(r"p[0-9]+-[tf][0-9]+")  # a table or a picture
_NOTE = re.compile(r"(?:p[0-9]+:)?[a-z0-9-]+(?:\.[a-z0-9-]+)+")  # a flag of the file, or of a page
_SHA = re.compile(r"[0-9a-f]{64}")
_SURROGATES = re.compile(r"[\ud800-\udfff]")

Item = Line | Table | Figure | list[Flag]


class DecisionError(ValueError):
    pass


@dataclass(frozen=True)
class Decision:
    """`read` is what the item read as when it was decided on, and `page` what stands there: the text of a line, True
    for what was read, or False for nothing that can be read."""

    read: str
    page: str | bool
    line: int  # of the file, for a message


@dataclass(frozen=True)
class Decisions:
    """What was decided on the files with one content."""

    sha256: str
    seen: bool = False
    items: dict[str, Decision] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.seen or bool(self.items)

    def key(self) -> str:
        """A digest of what was decided, wherever in the file it stands."""
        body = {"seen": self.seen, "items": {key: [one.read, one.page] for key, one in self.items.items()}}
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Block:
    """One header of the file, with what stands below it."""

    path: str
    sha256: str
    line: int
    decisions: int


@dataclass(frozen=True)
class Reviewed:
    """Everything that `ragnaroq-review.toml` holds. `Reviewed()` is what a folder without the file gets."""

    files: dict[str, Decisions] = field(default_factory=dict)  # by content: only those with a decision
    blocks: list[Block] = field(default_factory=list)  # in the order of the file


def plain(text: str) -> str:
    """A text in the one form that texts are compared in: what TOML can hold of its NFC form."""
    return _SURROGATES.sub("\ufffd", unicodedata.normalize("NFC", text))


# ---- the file

_KEY = r"(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[\w-]+)"
_HEADER = re.compile(r"\s*\[")
_BLOCK = re.compile(rf"\s*\[\[\s*{_KEY}\s*\]\]")
_ENTRY = re.compile(rf"\s*{_KEY}\s*[=.]")


@dataclass
class _Place:
    """Where a header of the file stands, and the keys below it."""

    line: int
    keys: dict[str, int] = field(default_factory=dict)


def _name(written: str) -> str:
    """A key as it is written in TOML: quoted, in either way, or bare."""
    try:
        return tomllib.loads(f"key = {written}")["key"] if written[0] in "\"'" else written
    except tomllib.TOMLDecodeError:
        return written


def _places(text: str) -> tuple[dict[str, list[_Place]], dict[str, int]]:
    """Where the headers of each path stand, in order, and the first line of each key that is above them all or
    below a header of another form. Lines are those of TOML, which ends one only at a line feed."""
    found: dict[str, list[_Place]] = {}
    others: dict[str, int] = {}
    here: _Place | None = None
    for number, line in enumerate(text.split("\n"), 1):
        if block := _BLOCK.match(line):
            here = _Place(number)
            found.setdefault(_name(block[1]), []).append(here)
        elif _HEADER.match(line):
            here = None
            others.setdefault("[", number)
        elif entry := _ENTRY.match(line):
            (others if here is None else here.keys).setdefault(_name(entry[1]), number)
    return found, others


def load(text: str) -> Reviewed:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        at = re.search(r"\(at line (\d+), column \d+\)", str(error))
        # tomllib says "at end of document" with no line; the error is then on the last line with text
        line = int(at[1]) if at else len(text.rstrip().split("\n"))
        raise DecisionError(f"line {line}: this is not TOML: {error}") from None
    except RecursionError:
        raise DecisionError("this is not TOML that can be read: it is nested too deeply.") from None
    places, others = _places(text)
    written = []
    for path, blocks in data.items():
        if not isinstance(blocks, list) or not all(isinstance(block, dict) for block in blocks):
            raise _no_block(path, blocks, others)
        at = places.get(path, [])
        for number, block in enumerate(blocks):
            written.append((at[number] if number < len(at) else _Place(1), path, block))
    written.sort(key=lambda one: one[0].line)
    found = Reviewed()
    for place, path, block in written:
        one = _block(place, block)
        found.blocks.append(Block(path, one.sha256, place.line, len(one.items) + one.seen))
        last = found.files.get(one.sha256)
        seen = one.seen if last is None or "seen" in block else last.seen
        items = {**(last.items if last else {}), **one.items}
        found.files[one.sha256] = Decisions(one.sha256, seen, items)
    return Reviewed({sha: one for sha, one in found.files.items() if one}, found.blocks)


def _no_block(path: str, value: object, others: dict[str, int]) -> DecisionError:
    example = 'A file is named in two brackets and in quotes: [["{}"]].'
    if isinstance(value, (dict, list)) and "[" in others:
        return DecisionError(f"line {others['[']}: {example.format(path)}")
    return DecisionError(
        f"line {others.get(path, 1)}: {path} stands above the first header. {example.format('contracts/a.pdf')}"
    )


def _block(place: _Place, block: dict) -> Decisions:
    """What stands below one header."""

    def wrong(why: str, key: str = "") -> DecisionError:
        return DecisionError(f"line {place.keys.get(key, place.line)}: {why}")

    sha = block.get("sha256")
    if not isinstance(sha, str) or not _SHA.fullmatch(sha.lower()):
        raise wrong('sha256 has to be there: the 64 digits that "ragnaroq review" gives.', "sha256")
    seen = block.get("seen", False)
    if not isinstance(seen, bool):
        raise wrong("seen is true or false.", "seen")
    items = {}
    for key, value in block.items():
        if key in ("sha256", "seen"):
            continue
        why = _wrong_key(key, value) or _wrong_value(key, value)
        if why:
            raise wrong(why, key)
        items[key] = Decision(value["read"], value["page"], place.keys.get(key, place.line))
    return Decisions(sha.lower(), seen, items)


def _wrong_key(key: str, value: object) -> str:
    if any(form.fullmatch(key) for form in (_LINE, _WHOLE, _NOTE)):
        return ""
    if isinstance(value, dict) and not {"read", "page"} & set(value) and value:
        return f'a key with a dot goes in quotes: "{key}.{next(iter(value))}".'
    return (
        f"{key} is not a line (p1-l2), a table (p1-t2), a picture (p1-f2) or a note in quotes "
        '("docx.comments", "p1:xlsx.hidden").'
    )


def _wrong_value(key: str, value: object) -> str:
    if not isinstance(value, dict) or not isinstance(value.get("read"), str):
        return f'{key} needs what was read, and what is on the page: {{ read = "…", page = "…" }}.'
    if more := sorted(set(value) - {"read", "page"}):
        return f"{key} has read and page only, not {more[0]}."
    page = value.get("page")
    if _NOTE.fullmatch(key):
        return "" if page is True else f"page of {key} is true: a note can only be closed."
    if _WHOLE.fullmatch(key):
        return "" if isinstance(page, bool) else f"page of {key} is true or false: it is right, or left out."
    if isinstance(page, bool):
        return ""
    if not isinstance(page, str):
        return f"{key} needs page: the text on the page, true for what was read, or false."
    if not page.strip():
        return f"page of {key} is empty. If nothing can be read there, write page = false."
    if len(page.splitlines()) > 1 and page != value["read"]:
        return f"page of {key} is one line."
    return ""


# ---- what an item reads as


def items(document: Document) -> dict[str, Item]:
    """Every item of a document that can be decided on, by its key."""

    def notes(flags: list[Flag], before: str = "") -> Iterator[tuple[str, Flag]]:
        return ((before + flag.rule, flag) for flag in flags if not flag.rule.startswith(f"{PERSON}."))

    found: dict[str, Item] = {}
    for page in document.pages:
        for one in (*page.lines, *page.tables, *page.figures):
            found[one.id] = one
        for key, flag in notes(page.flags, f"p{page.number}:"):
            found.setdefault(key, []).append(flag)
    for key, flag in notes(document.flags):
        found.setdefault(key, []).append(flag)
    return found


def read_as(item: Item) -> str:
    """What `ragnaroq review` writes as `read` for an item."""
    if isinstance(item, Line):
        return plain(item.raw)
    if isinstance(item, Table):
        cells = sorted((cell.row, cell.column, cell.text or "") for cell in item.cells)
        digest = hashlib.sha256(json.dumps(cells).encode()).hexdigest()[:8]
        rows, columns = _count(item.rows, "row"), _count(item.columns, "column")
        return f"{rows}, {columns}, {digest}"
    if isinstance(item, Figure):
        return plain(item.description)
    return plain(" ".join(flag.message for flag in item))


def _count(number: int, what: str) -> str:
    return f"{number:,} {what}{'' if number == 1 else 's'}"


def readings(line: Line) -> dict[str, str]:
    """What each reader made of a line, by its name. What a person read is none of them."""
    found = {line.source: plain(line.raw)}
    for one in line.readings:
        if one.source != PERSON:
            found.setdefault(one.source, plain(one.text))
    return found


def says(document: Document, key: str) -> set[str] | None:
    """What `read` may be in an entry for an item: any of the readings of a line. None when there is no such item."""
    item = items(document).get(key)
    if item is None:
        return None
    return set(readings(item).values()) if isinstance(item, Line) else {read_as(item)}
