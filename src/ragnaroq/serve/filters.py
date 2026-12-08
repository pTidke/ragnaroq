"""Which chunks a search may return, by what each chunk's metadata says (chunk format 0.4.2): its status,
its path, its file type and kind, the names, references and terms it carries, and the dates it names.

`Filters.matches` reads one chunk's `metadata`. `parse_filters` makes the filters from `KEY=VALUE` pairs,
as the command line's `--filter` takes them."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from fnmatch import fnmatchcase

STATUSES = ("accepted", "flagged", "blocked")
LIST_KEYS = ("issuer", "parties", "references", "terms")  # lists in a chunk, [""] when it has none
KEYS = ("status", "path", "file_type", "kind", *LIST_KEYS, "date_from", "date_to")
ONE_VALUE = ("path", "date_from", "date_to")
_GLOB = re.compile(r"[*?\[]")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{8}")


def _path_matches(wanted: str, path: str) -> bool:
    if _GLOB.search(wanted):
        return fnmatchcase(path, wanted)  # as ragnaroq.toml matches paths: `*` crosses folders
    if wanted.endswith("/"):
        return path.startswith(wanted)
    return path == wanted


@dataclass(frozen=True)
class Filters:
    """Every key that is set must match. A tuple matches any of its values, and an empty one anything;
    `status` lists the statuses served (blocked chunks only when asked for). A date filter keeps the
    chunks whose dates (`date_first` to `date_last`) overlap the range, so a chunk that names no date
    never passes one."""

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
            if wanted and not any(value and value in wanted for value in metadata.get(key) or ()):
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


def parse_filters(pairs: Sequence[str]) -> Filters:
    """The filters `KEY=VALUE` pairs give (see `KEYS`). A repeated key matches any of its values, and
    `status=all` means every status. `path`, `date_from` and `date_to` take one value; a date is
    YYYY-MM-DD or YYYYMMDD. A pair that is not one of these raises ValueError, in one line."""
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
        else:
            fields[key] = tuple(values)
    return Filters(**fields)
