"""Grouping names across a folder (spec section 5).

The groups that reach chunks, and their names, are made from confirmed values (`issuers`, `parties`)
and `[names]` only. Proposals are grouped the same way in a second, separate union that is used only
to say which group a `ProposalEntry` belongs to: a proposal never adds a variant to a confirmed
group, renames it or merges two.

Names are first reduced to a `key`; equal keys are one node. `[names]` is applied first, then the
automatic edges, which are the alias pairs a document gives (`Full Name (ACR)`). Everything is a
union-find over the keys plus sorting, so the time is near-linear, and every step runs in sorted
order, so the result does not depend on the order of the documents or of the values."""

import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .folder import ConfirmEntry, NameGroup, NameUse, ProposalEntry
from .model import DocumentMetadata, Role

LEGAL_SUFFIXES: dict[str, str] = {
    "ltd": "limited",
    "limited": "limited",
    "inc": "incorporated",
    "incorporated": "incorporated",
    "co": "company",
    "company": "company",
    "corp": "corporation",
    "corporation": "corporation",
    "pvt": "private",
    "private": "private",
    "llc": "llc",
}

_DROPPED = str.maketrans("", "", ".,'’\"-‐‑")
_ACRONYM = re.compile(r"[A-Z]{2,8}")


def key(name: str) -> str:
    """The spelling two names share when they differ only in case, punctuation or the written-out
    form of a legal suffix: NFKC, case-folded, `.,'’"` and hyphens removed, whitespace collapsed (a
    newline too), then each word that is a legal suffix mapped to its full form."""
    folded = unicodedata.normalize("NFKC", name).casefold().translate(_DROPPED)
    return " ".join(LEGAL_SUFFIXES.get(word, word) for word in folded.split())


def _is_acronym(text: str) -> bool:
    return _ACRONYM.fullmatch(text.replace(".", "")) is not None


def _variant(text: str) -> str:
    return " ".join(text.split())


class _Union:
    """Union-find over keys. `owner` maps a root to the `[names]` key of its component."""

    def __init__(self, keys: Iterable[str]) -> None:
        self.parent = {k: k for k in keys}
        self.owner: dict[str, str] = {}

    def find(self, k: str) -> str:
        root = k
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[k] != root:
            self.parent[k], k = root, self.parent[k]
        return root

    def join(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        # The smaller key is the root, so a root never depends on the order of the joins.
        if rb < ra:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if rb in self.owner:
            self.owner[ra] = self.owner.pop(rb)


def _union(keys: set[str], names: Mapping[str, Sequence[str]], pairs: Mapping[str, set[str]]) -> _Union:
    """`[names]` first (its variants join its key's group, the key is the group's name), then the
    alias edges, skipping any that would join two `[names]` groups. `pairs` maps an acronym's key to
    the keys of the full names the folder pairs it with; an acronym with two joins neither."""
    union = _Union(keys)
    claimed: set[str] = set()
    for table_key in sorted(names):
        reached = sorted(
            {k for k in (key(table_key), *(key(v) for v in names[table_key])) if k in keys} - claimed
        )
        if not reached:
            continue
        for k in reached[1:]:
            union.join(reached[0], k)
        claimed.update(reached)
        union.owner[union.find(reached[0])] = table_key
    for acronym in sorted(pairs):
        fulls = pairs[acronym]
        if len(fulls) != 1 or acronym not in keys:
            continue
        (full,) = fulls
        if full not in keys:
            continue
        a, f = union.find(acronym), union.find(full)
        if a == f or (a in union.owner and f in union.owner):
            continue
        union.join(a, f)
    return union


def _name_of_variants(variants: Mapping[str, int]) -> str:
    """Rule 5 without `[names]`: the longest variant that is not an acronym; ties to the variant in
    the most documents, then the first in sorted order. A group of acronyms only uses the same order."""
    full = [v for v in variants if not _is_acronym(v)] or list(variants)
    return min(full, key=lambda v: (-len(v), -variants[v], v))


@dataclass
class Groups:
    groups: list[NameGroup]
    proposals: list[ProposalEntry]
    confirm: list[ConfirmEntry] = field(default_factory=list)
    _by_key: dict[str, str] = field(default_factory=dict, repr=False, compare=False)

    def name_of(self, text: str) -> str:
        """The name of the group a confirmed value belongs to; the text itself when none does."""
        return self._by_key.get(key(text), text)

    def labels(self, meta: DocumentMetadata) -> tuple[list[str], list[str]]:
        """The group names of a document's issuers and of its parties, in document order, once each."""

        def names(values) -> list[str]:
            return list(dict.fromkeys(self.name_of(v.text) for v in values))

        return names(meta.issuers), names(meta.parties)


_SURROGATES = re.compile(r"[\ud800-\udfff]")


def _toml_string(text: str) -> str:
    """A TOML basic string that loads back as `text`. JSON quoting escapes the quote, the backslash and
    the control characters below U+0020; TOML also forbids DEL, and a lone surrogate cannot be written
    at all, so it becomes U+FFFD."""
    quoted = json.dumps(_SURROGATES.sub("\ufffd", text), ensure_ascii=False)
    return quoted.replace("\x7f", "\\u007f")


def _confirm_line(path: str, role: Role, text: str) -> str:
    field_name = "issuer" if role == "issuer" else "parties"
    return f"{_toml_string(path)} = {{ {field_name} = [{_toml_string(text)}] }}"


def _confirm_entry(path: str, issuers: Sequence[str], parties: Sequence[str]) -> str:
    """One file's whole `[confirm]` entry, so a file with several proposals is pasted once: TOML refuses
    the same path twice. For one name it is that name's `_confirm_line`."""
    lists = [
        f"{field_name} = [{', '.join(_toml_string(text) for text in texts)}]"
        for field_name, texts in (("issuer", issuers), ("parties", parties))
        if texts
    ]
    return f"{_toml_string(path)} = {{ {', '.join(lists)} }}"


def group(documents: Sequence[DocumentMetadata], aliases: Mapping[str, Sequence[str]]) -> Groups:
    """Group the documents' confirmed names, and place each proposal. `aliases` is `Settings.names`."""
    uses: list[tuple[str, Role, str, str, str]] = []  # path, role, text, backed_by, cite
    proposed: list[tuple[str, Role, str, str, str]] = []  # path, role, text, reason, cite
    pairs: dict[str, set[str]] = defaultdict(set)
    for meta in documents:
        for role, values in (("issuer", meta.issuers), ("party", meta.parties)):
            uses.extend((meta.path, role, v.text, v.backed_by, v.cite) for v in values if key(v.text))
        proposed.extend((meta.path, p.role, p.text, p.reason, p.cite) for p in meta.proposed if key(p.text))
        for alias in meta.aliases:
            acronym, full = key(alias.short), key(alias.full)
            if acronym and full and acronym != full and _is_acronym(alias.short):
                pairs[acronym].add(full)
    uses.sort()
    proposed.sort()

    confirmed_keys = {key(text) for _, _, text, _, _ in uses}
    union = _union(confirmed_keys, aliases, pairs)

    members: dict[str, list[tuple[str, Role, str, str, str]]] = defaultdict(list)
    for use in uses:
        members[union.find(key(use[2]))].append(use)
    groups: list[NameGroup] = []
    by_key: dict[str, str] = {}
    for root, items in members.items():
        paths: dict[str, set[str]] = defaultdict(set)
        for path, _, text, _, _ in items:
            paths[_variant(text)].add(path)
        name = union.owner.get(root) or _name_of_variants({v: len(p) for v, p in paths.items()})
        groups.append(
            NameGroup(
                name=name,
                roles=[r for r in ("issuer", "party") if any(i[1] == r for i in items)],
                variants=sorted(paths),
                documents=[
                    NameUse(path=path, role=role, text=text, backed_by=backed_by, cite=cite)
                    for path, role, text, backed_by, cite in items
                ],
            )
        )
        for _, _, text, _, _ in items:
            by_key[key(text)] = name
    groups.sort(key=lambda g: g.name)

    # Proposals: a second union over the confirmed and the proposed keys, used only to name each
    # proposal's group. Nothing from it reaches the groups above.
    proposal_keys = confirmed_keys | {key(p[2]) for p in proposed}
    second = _union(proposal_keys, aliases, pairs)
    reached: dict[str, set[str]] = defaultdict(set)
    for k, name in by_key.items():
        reached[second.find(k)].add(name)
    only: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for path, _, text, _, _ in proposed:
        only[second.find(key(text))][_variant(text)].add(path)
    component_names: dict[str, str] = {}  # each component is named once, however many proposals it has

    def component_name(root: str) -> str:
        if root not in component_names:
            if reached.get(root):
                component_names[root] = min(reached[root])
            else:
                component_names[root] = second.owner.get(root) or _name_of_variants(
                    {v: len(p) for v, p in only[root].items()}
                )
        return component_names[root]

    entries: list[ProposalEntry] = []
    for path, role, text, reason, cite in proposed:
        k = key(text)
        name = by_key[k] if k in by_key else component_name(second.find(k))
        entries.append(
            ProposalEntry(
                path=path,
                role=role,
                text=text,
                group=name,
                reason=reason,
                cite=cite,
                confirm=_confirm_line(path, role, text),
            )
        )

    # Each file's proposals as one entry, each name once. `proposed` is sorted, so the files come in path
    # order and each role's names in sorted order.
    by_file: dict[str, tuple[dict[str, None], dict[str, None]]] = {}
    for path, role, text, _, _ in proposed:
        issuers, parties = by_file.setdefault(path, ({}, {}))
        (issuers if role == "issuer" else parties)[text] = None
    confirm = [
        ConfirmEntry(path=path, confirm=_confirm_entry(path, list(issuers), list(parties)))
        for path, (issuers, parties) in by_file.items()
    ]
    return Groups(groups=groups, proposals=entries, confirm=confirm, _by_key=by_key)
