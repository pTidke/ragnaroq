"""What a folder adds to its documents' entries (spec sections 2 and 4): the catalogue, the links
between documents, the glossary, and the chunking plan.

Everything here is a function of the documents' entries and file mentions, made again on every
run. Links are found by lookup (a dict of the paths, one of the base names, one of the normalised
references in titles), so the time is linear in the files and their mentions.

The entries of all documents at once can be more than a machine has memory for: at 40 KB each, those of 20,000 files
are 840 MB of JSON, and several times that as objects. So a run holds a `brief` of each, `master_json` writes the
master file one document at a time, and `documents_in` reads it so."""

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from typing import TYPE_CHECKING, Literal

from pydantic import ConfigDict, Field

from ..model import Flag
from . import find
from .model import METADATA_VERSION, DocumentMetadata, Grounded, Model, Role
from .rules import DOC_LIST_LIMIT, STRATEGIES

if TYPE_CHECKING:  # groups.py imports this module
    from .groups import Groups

_INSTRUMENTS = ("notification", "circular", "order")


class CatalogueEntry(Model):
    """Every file the walk found, with the status of its reading. A failed or skipped file has no
    title or kind."""

    path: str
    title: str
    kind: str
    status: str


class Link(Model):
    """A mention or a reference in `from` that names the document `to`."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    text: str
    line_ids: list[str]
    cite: str


class GlossaryEntry(Model):
    term: str
    path: str
    line_ids: list[str]
    cite: str
    status: str


class NameUse(Model):
    path: str
    role: Role
    text: str = Field(description="The name as written in the document.")
    backed_by: str
    cite: str


class NameGroup(Model):
    name: str = Field(description="The group's name: the `[names]` key, else the longest variant.")
    roles: list[Role]
    variants: list[str]
    documents: list[NameUse]


class ProposalEntry(Model):
    path: str
    role: Role
    text: str
    group: str
    reason: str
    cite: str
    confirm: str = Field(description="The exact `[confirm]` line that would confirm it.")


class ConfirmEntry(Model):
    """One file's whole `[confirm]` entry: every name proposed for it, each once."""

    path: str
    confirm: str = Field(
        description="The exact `[confirm]` entry that would confirm every proposal of the file."
    )


class FolderMetadata(Model):
    schema_version: str = METADATA_VERSION
    catalogue: list[CatalogueEntry]
    documents: list[DocumentMetadata]
    links: list[Link]
    glossary: list[GlossaryEntry]
    names: list[NameGroup] = Field(default_factory=list)
    proposals: list[ProposalEntry] = Field(default_factory=list)
    confirm: list[ConfirmEntry] = Field(default_factory=list)


class PlanEntry(Model):
    path: str
    strategy: str
    chosen_by: Literal["rules", "override"]
    parameters: dict
    reasons: list[str]
    filters: list[str]


LINK_TARGET_LIMIT = 5  # a name held by more files links to this many, the nearest directories first


class _Holders:
    """The paths (sorted) that a name or an instrument reference points to, and a lookup of the
    `LINK_TARGET_LIMIT` nearest to a source path without scanning all of them: the paths are kept
    under every directory prefix they sit below, and a query walks from the source's own directory
    up to the root, taking paths in order until it has enough."""

    def __init__(self, paths: list[str]) -> None:
        self.paths = paths
        self._members = frozenset(paths)
        self._under: dict[tuple[str, ...], list[str]] | None = None

    def _index(self) -> dict[tuple[str, ...], list[str]]:
        if self._under is None:
            under: dict[tuple[str, ...], list[str]] = defaultdict(list)
            for path in self.paths:
                parts = tuple(path.split("/")[:-1])
                for depth in range(len(parts) + 1):
                    under[parts[:depth]].append(path)
            self._under = under
        return self._under

    def count_without(self, source: str) -> int:
        """How many paths there are other than `source`."""
        return len(self.paths) - (source in self._members)

    def nearest(self, source: str, limit: int) -> list[str]:
        """Up to `limit` paths other than `source`: the longest shared directory prefix first, then path."""
        if len(self.paths) <= limit + 1:
            near = [path for path in self.paths if path != source]
            return sorted(near, key=lambda target: _nearness(source, target))[:limit]
        under = self._index()
        directory = tuple(source.split("/")[:-1])
        found: list[str] = []
        for depth in range(len(directory), -1, -1):
            deeper = "/".join(directory[: depth + 1]) + "/" if depth < len(directory) else None
            for path in under.get(directory[:depth], ()):
                if path == source or (deeper is not None and path.startswith(deeper)):
                    continue
                found.append(path)
                if len(found) == limit:
                    return found
        return found


def _nearness(source: str, target: str) -> tuple[int, str]:
    """Sort key: the target sharing the longest directory prefix with `source` first, then by path."""
    near = 0
    for mine, theirs in zip(source.split("/")[:-1], target.split("/")[:-1], strict=False):
        if mine != theirs:
            break
        near += 1
    return (-near, target)


def _is_instrument(value: str) -> bool:
    """A normalised reference to a numbered instrument: `circular 7/2026`, or an Act with its year
    (`income-tax act, 1961`). A unit (`section 3`) or a web address is not one."""
    first, _, rest = value.partition(" ")
    if first in _INSTRUMENTS and "/" in rest:
        return True
    return " act, " in value and value[-4:].isdigit()


def _names_an_instrument(reference: Grounded | find.Match) -> bool:
    return isinstance(reference.value, str) and _is_instrument(reference.value)


def _title_references(documents: list[DocumentMetadata]) -> dict[str, list[str]]:
    """Normalised instrument reference to the paths of the documents whose title holds it."""
    found: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        values = {
            match.value
            for match in find.references(document.title.text)
            if _names_an_instrument(match)
        }
        for value in values:
            found[value].append(document.path)
    return found


def folder_metadata(
    entries: list[DocumentMetadata],
    mentions: dict[str, list[Grounded]],
    catalogue: list[CatalogueEntry],
    groups: "Groups | None" = None,
) -> FolderMetadata:
    """The master file. `entries` are the ok and review documents, `mentions` each one's file-name
    candidates (by path), `catalogue` every file. A mention whose name equals another document's
    path or base name is a link, and goes in that document's `files`; a reference to a numbered
    instrument links to the documents whose title holds the same normalised reference. With `groups`
    the file also lists the folder's `names`, `proposals` and each file's merged `confirm` entry, and
    each issuer and party of a document has as its `value` the name of its group."""
    documents = sorted(entries, key=lambda document: document.path)
    by_path = {document.path for document in documents}
    base_paths: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        base_paths[document.path.rsplit("/", 1)[-1]].append(document.path)
    by_base = {name: _Holders(paths) for name, paths in base_paths.items()}
    by_reference = {value: _Holders(paths) for value, paths in _title_references(documents).items()}

    links: list[Link] = []
    seen: set[tuple] = set()
    made: list[DocumentMetadata] = []
    glossary: list[GlossaryEntry] = []

    def link(source: str, target: str, found: Grounded) -> None:
        key = (source, target, found.text, tuple(found.line_ids))
        if key not in seen:
            seen.add(key)
            links.append(
                Link(**{"from": source}, to=target, text=found.text, line_ids=found.line_ids, cite=found.cite)
            )

    for document in documents:
        files: list[Grounded] = []
        capped: set[str] = set()
        for mention in mentions.get(document.path, ()):
            name = mention.text
            if "/" in name:  # a path from the root names one file
                holders = _Holders([name] if name in by_path else [])
            else:
                holders = by_base.get(name)
            if holders is None:
                continue
            total = holders.count_without(document.path)
            if not total:
                continue
            if total > LINK_TARGET_LIMIT:
                capped.add(name)
            ordered = holders.nearest(document.path, LINK_TARGET_LIMIT)
            files.append(mention.model_copy(update={"value": ordered[0] if total == 1 else ""}))
            for target in ordered:
                link(document.path, target, mention)
        for reference in document.references:
            if _names_an_instrument(reference):
                holders = by_reference.get(reference.value)
                if holders is None:
                    continue
                if holders.count_without(document.path) > LINK_TARGET_LIMIT:
                    capped.add(reference.value)
                for target in holders.nearest(document.path, LINK_TARGET_LIMIT):
                    link(document.path, target, reference)
        flags = list(document.flags)
        if capped:
            flags.append(
                Flag(
                    rule="metadata.link-limit",
                    severity="review",
                    message=f"{len(capped)} names or references match more than {LINK_TARGET_LIMIT} files; "
                    f"each links to the {LINK_TARGET_LIMIT} nearest.",
                )
            )
        if len(files) > DOC_LIST_LIMIT:
            flags.append(
                Flag(
                    rule="metadata.list-limit",
                    severity="review",
                    message=f"files holds {len(files)} values; the first {DOC_LIST_LIMIT} are kept.",
                )
            )
            files = files[:DOC_LIST_LIMIT]
        update: dict = {"files": files, "flags": flags}
        if groups is not None:
            update["issuers"] = [
                n.model_copy(update={"value": groups.name_of(n.text)}) for n in document.issuers
            ]
            update["parties"] = [
                n.model_copy(update={"value": groups.name_of(n.text)}) for n in document.parties
            ]
        made.append(document.model_copy(update=update))
        glossary.extend(
            GlossaryEntry(
                term=definition.term,
                path=document.path,
                line_ids=definition.line_ids,
                cite=definition.cite,
                status=definition.status,
            )
            for definition in document.structure.definitions
        )
    links.sort(key=lambda found: (found.from_, found.to))  # stable: a document's own order stays
    glossary.sort(key=lambda found: (found.term, found.path))
    return FolderMetadata(
        catalogue=sorted(catalogue, key=lambda found: found.path),
        documents=made,
        links=links,
        glossary=glossary,
        names=groups.groups if groups is not None else [],
        proposals=groups.proposals if groups is not None else [],
        confirm=groups.confirm if groups is not None else [],
    )


def brief(document: DocumentMetadata) -> DocumentMetadata:
    """The entry of a document with only what the rest of the folder's files are made from: without its dates,
    periods and amounts, the references that can be no link, and what else is shown in its entry alone."""
    links = [found for found in document.references if _names_an_instrument(found)]
    left_out = {name: [] for name in ("dates", "periods", "amounts", "places", "scripts")}
    return document.model_copy(update={"references": links, **left_out})


_DOCUMENTS = b'\n  "documents": ['  # where they begin in `FolderMetadata` as JSON with an indent of 2
_END = b"\n    }"  # of one of them


def master_json(
    master: FolderMetadata, whole: Callable[[str], DocumentMetadata] | None = None
) -> Iterator[bytes]:
    """`master` as JSON, the same to the byte as one dump of it with an indent of 2, in parts of a document each.
    Its documents may be made from briefs: `whole` then gives, by path, the entry that each was made from. JSON
    escapes a line break in a value, so a line of the file is always one of its layout."""
    rest = master.model_copy(update={"documents": []}).model_dump_json(indent=2, by_alias=True).encode()
    head, _, tail = rest.partition(_DOCUMENTS)
    yield head + _DOCUMENTS
    for number, made in enumerate(master.documents):
        if whole is not None:
            added = {name: getattr(made, name) for name in ("files", "flags", "issuers", "parties")}
            made = whole(made.path).model_copy(update=added)
        data = made.model_dump_json(indent=2, by_alias=True).encode()
        yield (b",\n    " if number else b"\n    ") + data.replace(b"\n", b"\n    ")
    yield (b"\n  " if master.documents else b"") + tail


def documents_in(parts: Iterable[bytes]) -> Iterator[bytes]:
    """The JSON of each document of a master file, one at a time, from the bytes of the file in parts of any size. A
    file that ends before its documents do, or that is not laid out as `master_json` does it, raises ValueError."""
    held, begun = b"", False
    for part in parts:
        held += part
        if not begun:
            before, begun, after = held.partition(_DOCUMENTS)
            held = after if begun else before[-len(_DOCUMENTS) :]
            if not begun:
                continue
        *ended, held = held.split(_END)
        for one in ended:
            if not (document := one.removeprefix(b",")).startswith(b"\n    {"):
                return  # it belongs to what comes after the documents
            yield document + _END
    if not begun or not held.startswith((b"]", b"\n  ]")):
        raise ValueError("its documents do not end, or are not laid out as ragnaroq index does it")


def plan_entries(entries: list[DocumentMetadata]) -> list[PlanEntry]:
    """One plan entry per document that has a chunking, in path order (spec section 4)."""
    return [
        PlanEntry(
            path=document.path,
            strategy=document.chunking.strategy,
            chosen_by=document.chunking.chosen_by,
            parameters=document.chunking.parameters,
            reasons=document.chunking.reasons,
            filters=document.chunking.filters,
        )
        for document in sorted(entries, key=lambda document: document.path)
        if document.chunking is not None
    ]


def plan_markdown(entries: list[DocumentMetadata]) -> str:
    """The plan for a person: a table of how many documents took each strategy, then one short
    section for each document."""
    plan = plan_entries(entries)
    lines = ["# Chunking plan", ""]
    if not plan:
        return "\n".join([*lines, "No document was chunked.", ""])
    counts = {name: sum(entry.strategy == name for entry in plan) for name in STRATEGIES}
    lines += ["How many documents took each strategy:", "", "| Strategy | Documents |", "| --- | --- |"]
    lines += [f"| {name} | {count} |" for name, count in counts.items() if count]
    for entry in plan:
        parameters = entry.parameters
        lines += ["", f"## {entry.path}", ""]
        lines.append(f"- Strategy: {entry.strategy}, chosen by {entry.chosen_by}.")
        lines.append(f"- Chunks: {parameters.get('min_chars')} to {parameters.get('max_chars')} characters.")
        keep = ", ".join(parameters.get("keep_with_parent", [])) or "nothing"
        lines.append(f"- Parent: {parameters.get('parent')}; kept with it: {keep}.")
        lines.append(f"- Why: {'; '.join(entry.reasons)}.")
        lines.append(f"- Filters: {', '.join(entry.filters) or 'none'}.")
    return "\n".join([*lines, ""])
