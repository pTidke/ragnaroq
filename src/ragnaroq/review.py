"""`ragnaroq review`: what a person still has to look at in an indexed folder, as text for its `ragnaroq-review.toml`.

Each item is an entry behind a `#`, so the text decides nothing until a person takes that away. It reads what
`ragnaroq index` wrote and what `ragnaroq-review.toml` says now, never the documents, and writes nothing."""

import json
import os
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Literal

from . import decisions, folder, policy
from .anchors import cite
from .decisions import REVIEW, Decisions, Reviewed, plain
from .export import table_markdown
from .folder import FolderError
from .model import Document, Figure, Flag, Line, Model, Table
from .semantic.overrides import matches
from .serve.folder import ServedFolder, folder_arguments, index_command

NOTHING = "# Nothing here needs a person.\n"
_ROWS, _LINES = 12, 10  # of a table, that are shown


class OpenItem(Model):
    """A line, a table, a picture or a note that a person still has to look at."""

    key: str  # as an entry of `ragnaroq-review.toml` takes it, and `read` too
    kind: Literal["line", "table", "picture", "note"]
    where: str
    read: str
    rules: list[str]
    why: list[str]  # what each of the rules says
    closes: bool = True  # False for a note that something was not read: only `seen` closes that
    shows: list[str] = []  # the first rows of a table, or the file of a picture
    lines: list[str] = []  # the lines of a table that a rule flagged, each with what it says


class OpenFile(Model):
    path: str
    sha256: str
    same: list[str] = []  # the other files with this content, for which its entries hold too
    items: list[OpenItem]


class Review(Model):
    folder: str
    state_dir: str | None = None
    files: list[OpenFile]
    notes: list[str] = []


def look(root: Path | str, state_dir: Path | str | None = None, patterns: Sequence[str] = ()) -> Review:
    """What is open in the indexed folder `root`, or in those of its files that one of the `patterns` matches. Raises
    FolderNotIndexed when it has no index that this version can read, and FolderError when a pattern matches no file
    or `ragnaroq-review.toml` has a mistake."""
    served, manifest = ServedFolder.with_manifest(root, state_dir)
    reviewed, notes = folder.decisions_of(root, state_dir) if folder.supported() else (Reviewed(), [])
    entries = [entry for entry in manifest.files if entry.status in ("ok", "review")]
    for pattern in patterns:
        if not any(matches(pattern, entry.path) for entry in entries):
            raise FolderError(f"No indexed file matches {pattern}.")
    paths: dict[str, list[str]] = {}
    for entry in entries:
        paths.setdefault(entry.sha256, []).append(entry.path)
    found: dict[str, OpenFile] = {}
    unapplied: list[str] = []
    others = 0
    for entry in entries:
        decided = reviewed.files.get(entry.sha256) or Decisions(entry.sha256)
        others += entry.judging.partition("+")[2] != (decided.key() if decided else "")
        if entry.sha256 in found:
            continue
        if entry.status != "review" and not decided.items:
            continue
        out = served.state / "files" / entry.file_id
        try:
            document = Document.model_validate_json((out / "document.json").read_bytes())
        except (OSError, ValueError):
            notes.append(f"The document.json of {entry.path} cannot be read; run: {_index(root, state_dir)}")
            continue
        items = decisions.items(document)
        unfit = {key: policy.unfit(items.get(key), one, items) for key, one in decided.items.items()}
        unapplied += [
            f"line {decided.items[key].line}: {key} was not applied: {why}"
            for key, why in unfit.items()
            if why
        ]
        if entry.status != "review" or decided.seen:
            continue
        if patterns and not any(matches(pattern, entry.path) for pattern in patterns):
            continue
        settled = {key for key, why in unfit.items() if not why}
        if still := [item for item in _items(document, out) if item.key not in settled]:
            same = [path for path in paths[entry.sha256] if path != entry.path]
            found[entry.sha256] = OpenFile(path=entry.path, sha256=entry.sha256, same=same, items=still)
    notes += folder.undecided_notes(reviewed, {entry.path: entry.sha256 for entry in entries})
    notes += folder.unapplied_notes(unapplied)
    if others:
        has = "file has" if others == 1 else "files have"
        notes.append(f"{others:,} {has} other decisions than in the last run; run: {_index(root, state_dir)}")
    where = None if served.state_dir is None else str(served.state_dir)
    return Review(folder=str(Path(root)), state_dir=where, files=list(found.values()), notes=notes)


def _index(root: Path | str, state_dir: Path | str | None) -> str:
    return index_command(root, state_dir=state_dir)


def _items(document: Document, out: Path) -> Iterator[OpenItem]:
    """What is open in a document, whose output is in `out`: its lines, tables and pictures, then its notes."""
    tables = {table.id for page in document.pages for table in page.tables}
    members: dict[str, list[Line]] = {}
    for line in document.lines():
        if line.table_id in tables:
            members.setdefault(line.table_id, []).append(line)
    for item in policy.open_items(document):
        if isinstance(item, Line):
            if item.table_id not in tables:  # else it is settled with its table
                yield _open(item, "line", _place(item))
        elif isinstance(item, Table):
            held = members.get(item.id, [])
            grid = table_markdown(item).split("\n")
            shows = [*grid[:_ROWS], *_more(len(grid) - _ROWS, "row")]
            flagged = [said for line in held for said in _said(line)]
            lines = [*flagged[:_LINES], *_more(len(flagged) - _LINES, "line")]
            pdf = document.source.format == "pdf" or not held
            yield _open(
                item, "table", f"p. {item.page}" if pdf else _place(held[0]), shows=shows, lines=lines
            )
        else:
            shows = [str(out / item.path)] if item.path.startswith("images/") else []
            yield _open(item, "picture", cite(item.anchor), shows=shows)
    for key, flags in policy.open_notes(document).items():
        page = key.partition(":")[0]
        yield OpenItem(
            key=key,
            kind="note",
            where=f"p. {page[1:]}" if ":" in key else "the file",
            read=decisions.read_as(flags),
            rules=[flag.rule for flag in flags],
            why=[flag.message for flag in flags],
            closes=all(flag.severity != "blocking" for flag in flags),
        )


def _place(line: Line) -> str:
    return f"p. {line.page}" if line.anchor is None else cite(line.anchor)


def _open(item: Line | Table | Figure, kind: str, where: str, **more) -> OpenItem:
    rules, why = [flag.rule for flag in item.flags], [flag.message for flag in item.flags]
    return OpenItem(
        key=item.id, kind=kind, where=where, read=decisions.read_as(item), rules=rules, why=why, **more
    )


def _said(line: Line) -> list[str]:
    """What the rules say of a line of a table, besides that it is one."""
    flags: list[Flag] = [flag for flag in line.flags if flag.rule != "table.member"]
    if line.excluded or line.status == "accepted":
        return []
    return [f'"{line.text}": {flag.rule}. {flag.message}' for flag in flags]


def _more(count: int, what: str) -> list[str]:
    return [f"and {count:,} more {what}{'' if count == 1 else 's'}"] if count > 0 else []


# ---- as text for ragnaroq-review.toml

# What a terminal would act on instead of showing it, and what turns the order of the letters around.
_UNSEEN = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def _string(text: str) -> str:
    """A TOML string that loads back as `text`, in the form that texts are compared in."""
    return _UNSEEN.sub(lambda one: f"\\u{ord(one[0]):04x}", json.dumps(plain(text), ensure_ascii=False))


def _remark(text: str) -> str:
    """A line of a comment: TOML takes no control character in one."""
    shown = _UNSEEN.sub(lambda one: f"\\u{ord(one[0]):04x}", " ".join(plain(text).split()))
    return f"# {shown}\n"


def _entry(item: OpenItem) -> str:
    """The entry that says that an item is right as it was read, behind a `#`."""
    key = _string(item.key) if item.kind == "note" else item.key
    page = "true"
    if item.kind == "line":  # to be corrected where it stands
        page = _string(item.read) if item.read.strip() else "false"
    return f"#{key} = {{ read = {_string(item.read)}, page = {page} }}\n"


def as_toml(review: Review) -> str:
    """The text that `ragnaroq review` prints."""
    if not review.files:
        return NOTHING
    files = len(review.files)
    kept = Path(review.folder) / REVIEW
    if review.state_dir and not kept.exists():
        beside = Path(review.state_dir) / REVIEW
        kept = beside if beside.exists() or not os.access(review.folder, os.W_OK) else kept
    said = [
        _remark(
            f"What needs a person in {folder_arguments(review.folder, review.state_dir)}: {files:,} "
            f"file{'' if files == 1 else 's'}, {sum(len(one.items) for one in review.files):,} to look at."
        ),
        _remark(
            "Compare each with its file. Where it is right, take away the # before its entry; where it is not,"
        ),
        _remark(
            "correct the text after page first, or write page = false if it cannot be read: it is left out."
        ),
        _remark("seen = true closes a whole file: what was not compared stays flagged in the search."),
        _remark(f"Then add this to the end of {kept}"),
        _remark(f"and run, with your usual options: {_index(review.folder, review.state_dir)}"),
    ]
    for one in review.files:
        said.append(f"\n[[{_string(one.path)}]]\nsha256 = {_string(one.sha256)}\n#seen = true\n")
        if one.same:
            said.append(_remark(f"The same content: {', '.join(one.same)}"))
        for item in one.items:
            said.append("\n")
            for rule, why in zip(item.rules, item.why, strict=True):
                close = "" if item.closes else " Only seen = true closes this."
                said.append(_remark(f"{item.where}: {rule}. {why}{close}"))
            if not item.rules:
                said.append(_remark(f"{item.where}: a table with lines to compare"))
            said += [_remark(row).replace("# ", "#   ", 1) for row in (*item.shows, *item.lines)]
            if item.closes:
                said.append(_entry(item))
    return "".join(said)
