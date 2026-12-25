"""Which chunks a search may return, by what each chunk's metadata says (chunk format 0.4.2): its status,
its path, its file type and kind, the names, references and terms it carries, and the dates it names.

`Filters.matches` reads one chunk's `metadata`. `parse_filters` makes the filters from `KEY=VALUE` pairs,
as the command line's `--filter` takes them."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatchcase

from ..semantic.find import references as found_references
from ..semantic.overrides import nfc

STATUSES = ("accepted", "flagged", "blocked")
LIST_KEYS = ("issuer", "parties", "references", "terms")  # lists in a chunk, [""] when it has none
KEYS = ("status", "path", "file_type", "kind", *LIST_KEYS, "date_from", "date_to")
ONE_VALUE = ("path", "date_from", "date_to")
TUPLE_KEYS = ("status", "file_type", "kind", *LIST_KEYS)
ANY_CASE = ("references", "terms")  # matched without regard to case: a chunk keeps them in one form
_GLOB = re.compile(r"[*?\[]")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{8}")


def _path_matches(wanted: str, path: str) -> bool:
    wanted, path = nfc(wanted), nfc(path)
    if _GLOB.search(wanted):
        return fnmatchcase(path, wanted)  # as ragnaroq.toml matches paths: `*` crosses folders
    if wanted.endswith("/"):
        return path.startswith(wanted)
    return path == wanted


def _named(value) -> str:
    return type(value).__name__


@dataclass(frozen=True)
class Filters:
    """Every key that is set must match. A tuple matches any of its values, and an empty one, except
    status, anything; `status` lists the statuses served (blocked chunks only when asked for) and is never
    empty. A value matches a whole value of the chunk, never a part of one; `references` and `terms` match
    without regard to case, the others exactly. A date filter keeps the chunks whose dates (`date_first` to
    `date_last`) overlap the range, so a chunk that names no date never passes one.

    Each tuple field takes a tuple (or a list) of str, never one str; a value of the wrong type, an empty
    `status` or a status that is not one of STATUSES raises ValueError, in one line."""

    status: tuple[str, ...] = ("accepted", "flagged")
    path: str | None = None  # an exact path, a prefix ending in "/", or a glob holding *, ? or [
    file_type: tuple[str, ...] = ()
    kind: tuple[str, ...] = ()
    issuer: tuple[str, ...] = ()
    parties: tuple[str, ...] = ()
    references: tuple[str, ...] = ()
    terms: tuple[str, ...] = ()
    date_from: int | None = None  # YYYYMMDD
    date_to: int | None = None  # YYYYMMDD

    def __post_init__(self) -> None:
        for key in TUPLE_KEYS:
            value = getattr(self, key)
            if isinstance(value, str):
                raise ValueError(f"{key} takes a tuple of values, such as ({value!r},), not a str")
            if not isinstance(value, (tuple, list)) or not all(isinstance(one, str) for one in value):
                raise ValueError(f"{key} takes a tuple of str, not {value!r}")
            object.__setattr__(self, key, tuple(value))  # frozen: set as the dataclass sets it
        if not self.status:
            raise ValueError(
                f"status needs at least one of {', '.join(STATUSES)}; pass STATUSES for every status"
            )
        unknown = [value for value in self.status if value not in STATUSES]
        if unknown:
            raise ValueError(f"unknown status {unknown[0]!r}; the statuses are {', '.join(STATUSES)}")
        if self.path is not None and not isinstance(self.path, str):
            raise ValueError(f"path takes one str, such as 'notes/', not a {_named(self.path)}")
        for key in ("date_from", "date_to"):
            value = getattr(self, key)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise ValueError(
                    f"{key} takes a whole number YYYYMMDD, such as 20260101, not a {_named(value)}"
                )
        # what references and terms are matched against, folded once
        object.__setattr__(
            self, "_folded", {key: {v.casefold() for v in getattr(self, key)} for key in ANY_CASE}
        )

    def matches(self, metadata: dict) -> bool:
        if metadata.get("status") not in self.status:
            return False
        if self.path is not None and not _path_matches(self.path, metadata.get("path", "")):
            return False
        if self.file_type and metadata.get("file_type") not in self.file_type:
            return False
        if self.kind and metadata.get("kind") not in self.kind:
            return False
        for key in LIST_KEYS:
            wanted = getattr(self, key)
            if not wanted:
                continue
            values = [value for value in metadata.get(key) or () if isinstance(value, str) and value]
            if key in ANY_CASE:
                folded = self._folded[key]
                if not any(value.casefold() in folded for value in values):
                    return False
            elif not any(value in wanted for value in values):
                return False
        if self.date_from is None and self.date_to is None:
            return True
        first, last = metadata.get("date_first", 0), metadata.get("date_last", 0)
        if not first:
            return False
        if self.date_from is not None and last < self.date_from:
            return False
        return self.date_to is None or first <= self.date_to


def _day(key: str, value: str) -> int:
    try:
        if not _DAY.fullmatch(value):
            raise ValueError
        return int(date.fromisoformat(value).strftime("%Y%m%d"))
    except ValueError:
        raise ValueError(f"{key}={value!r} is not a date: use YYYY-MM-DD") from None


def _reference(value: str) -> str:
    """A reference as a chunk keeps it (`Section 80C` and `s. 80C` as `section 80C`, `Notification No.
    1/2026` as `notification 1/2026`) when `value` holds exactly one; else `value` as it is."""
    found = found_references(value)
    return found[0].value if len(found) == 1 and isinstance(found[0].value, str) else value


def parse_filters(pairs: Sequence[str]) -> Filters:
    """The filters `KEY=VALUE` pairs give (see `KEYS`). A repeated key matches any of its values, and
    `status=all` means every status. `path`, `date_from` and `date_to` take one value; a date is
    YYYY-MM-DD or YYYYMMDD. A reference is written as a chunk keeps it (see `_reference`), so it may be
    given as the document writes it. A pair that is not one of these raises ValueError, in one line."""
    given: dict[str, list[str]] = {}
    for pair in pairs:
        key, equals, value = pair.partition("=")
        key, value = key.strip(), value.strip()
        if not equals or not key:
            raise ValueError(f"filter {pair!r} is not KEY=VALUE")
        if key not in KEYS:
            raise ValueError(f"unknown filter key {key!r}; the keys are {', '.join(KEYS)}")
        if not value:
            raise ValueError(f"filter {pair!r} has no value")
        if value not in given.setdefault(key, []):
            given[key].append(value)
    fields: dict[str, object] = {}
    for key, values in given.items():
        if key in ONE_VALUE and len(values) > 1:
            raise ValueError(f"{key} takes one value, not {len(values)}")
        if key == "path":
            fields[key] = values[0]
        elif key in ("date_from", "date_to"):
            fields[key] = _day(key, values[0])
        elif key == "status":
            unknown = [value for value in values if value not in (*STATUSES, "all")]
            if unknown:
                raise ValueError(
                    f"unknown status {unknown[0]!r}; the statuses are {', '.join(STATUSES)} and all"
                )
            fields[key] = STATUSES if "all" in values else tuple(values)
        elif key == "references":
            fields[key] = tuple(dict.fromkeys(_reference(value) for value in values))
        else:
            fields[key] = tuple(values)
    return Filters(**fields)
