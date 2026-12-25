"""`ragnaroq.toml`: the options of `ragnaroq index` (`[index]`), the strategy a file or pattern is cut with
(`[chunking]`), and the three name tables `[names]`, `[confirm]` and `[reject]`. A mistake raises `OverrideError`
naming the line."""

import json
import re
import tomllib
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from difflib import get_close_matches
from fnmatch import fnmatchcase
from pathlib import Path

from .rules import MAX_CHARS_LIMITS, STRATEGIES

KEYS = ("strategy", "max_chars", "min_chars")
NAME_TABLES = ("names", "confirm", "reject")
TABLES = ("index", "chunking", *NAME_TABLES)
ROLE_KEYS = ("issuer", "parties")


# The value of a key of [index].
IndexValue = str | int | bool | list[str]


class OverrideError(ValueError):
    pass


def nfc(path: str) -> str:
    """A path in the one form that paths are compared in. "é" is one character or two (an "e" and its accent):
    a Mac may name a file in one way, and a person write it in the other."""
    return unicodedata.normalize("NFC", path)


@dataclass(frozen=True)
class Override:
    pattern: str
    strategy: str
    max_chars: int | None = None
    min_chars: int | None = None

    def key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class RoleValues:
    issuer: tuple[str, ...] = ()
    parties: tuple[str, ...] = ()


@dataclass(frozen=True)
class Settings:
    """Everything `ragnaroq.toml` holds. `text` is the file's TOML, kept so `line_of` can name the
    line of an entry in a note. The paths of `confirm` and `reject` are in the form of `nfc`. `index` holds the
    options of `ragnaroq index`, which that command has applied: nothing else reads them. `Settings()` is what
    a folder without the file gets."""

    chunking: list[Override] = field(default_factory=list)
    names: dict[str, tuple[str, ...]] = field(default_factory=dict)
    confirm: dict[str, RoleValues] = field(default_factory=dict)
    reject: dict[str, RoleValues] = field(default_factory=dict)
    text: str = ""
    index: dict[str, IndexValue] = field(default_factory=dict)
    _index: tuple | None = field(default=None, init=False, repr=False, compare=False)

    def line_of(self, table: str, path: str) -> int:
        """The line of `path` in `[table]`, as `_line_of` finds it, from an index of `text` made on
        the first call, so any number of lookups costs one pass over the file."""
        if self._index is None:
            object.__setattr__(self, "_index", _line_index(self.text))
        lines, headers = self._index
        path = nfc(path)
        forms = (json.dumps(path, ensure_ascii=False), f"'{path}'", path)
        found = [lines[(table, form)] for form in forms if (table, form) in lines]
        return min(found) if found else headers.get(table, 1)


def _lines(text: str) -> list[str]:
    """The lines of the TOML as TOML counts them: split only at a line feed, so a NEL, LS or PS in a
    quoted key or a comment is no line break (`str.splitlines` would break there)."""
    return text.split("\n")


def _forms(key: str) -> str:
    return "|".join(
        [re.escape(json.dumps(key, ensure_ascii=False)), re.escape("'" + key + "'"), re.escape(key)]
    )


def _line_of(text: str, key: str, table: str = "chunking") -> int:
    """The line of a key inside `[table]`: the key quoted (single or double, as written), bare or
    dotted, or a `[table."key"]` header. Never guesses 1: when the key cannot be found, the line
    of the `[table]` header."""
    forms = _forms(key)
    entry = re.compile(rf"\s*(?:{forms})\s*[=.]")
    sub = re.compile(rf"\s*\[\s*{re.escape(table)}\s*\.\s*(?:{forms})\s*[\].]")
    header = re.compile(rf"\s*\[\s*{re.escape(table)}\s*\]")
    found_header, inside = 1, False
    for number, line in enumerate(_lines(text), 1):
        if sub.match(line):
            return number
        if header.match(line):
            found_header, inside = number, True
        elif line.lstrip().startswith("["):
            inside = False
        elif inside and entry.match(line):
            return number
    return found_header


_KEY = r"(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[\w-]+)"
_ENTRY = re.compile(rf"\s*{_KEY}\s*[=.]")
_SUB = re.compile(rf"\s*\[\s*(\w+)\s*\.\s*{_KEY}\s*[\].]")
_HEADER = re.compile(r"\s*\[\s*(\w+)\s*\]")


def _line_index(text: str) -> tuple[dict[tuple[str, str], int], dict[str, int]]:
    """One pass over the TOML: the first line of each key as written (`(table, key as written)`, in the form of
    `nfc`), by the rules of `_line_of`, and the last header line of each table."""
    lines: dict[tuple[str, str], int] = {}
    headers: dict[str, int] = {}
    inside = None
    for number, line in enumerate(_lines(nfc(text)), 1):
        sub = _SUB.match(line)
        if sub:
            lines.setdefault((sub.group(1), sub.group(2)), number)
            inside = None  # a table header ends the current table, taken or not, as in `_line_of`
            continue
        header = _HEADER.match(line)
        if header:
            inside = header.group(1)
            headers[inside] = number
        elif line.lstrip().startswith("["):
            inside = None
        elif inside is not None:
            entry = _ENTRY.match(line)
            if entry:
                lines.setdefault((inside, entry.group(1)), number)
    return lines, headers


_HINTS = {
    "chunking": '"faq.pdf" = "sentences"',
    "names": '"Central Board of Direct Taxes" = ["CBDT"]',
    "confirm": '"circulars/c-7.pdf" = { issuer = ["CBDT"] }',
    "reject": '"contracts/acme.docx" = { parties = ["Gamma plc"] }',
}


def _quote_hint(table: str) -> str:
    what = "a pattern" if table == "chunking" else "a name" if table == "names" else "a path"
    return f"({what} with a dot or a slash must be quoted, as {_HINTS[table]})"


_ONLY_TABLES = "ragnaroq.toml holds only the tables [index], [chunking], [names], [confirm] and [reject]"


def _top_level_line(text: str, name: str) -> int:
    """The line of a top-level table or key `name` (a header anywhere, a key before the first header)."""
    forms = _forms(name)
    header = re.compile(rf"\s*\[\[?\s*(?:{forms})\s*[\].]")
    entry = re.compile(rf"\s*(?:{forms})\s*[=.]")
    in_table = False
    for number, line in enumerate(_lines(text), 1):
        if header.match(line):
            return number
        if line.lstrip().startswith("["):
            in_table = True
        elif not in_table and entry.match(line):
            return number
    return 1


def _check_top_level(text: str, data: dict) -> None:
    for name, value in data.items():
        if name in TABLES:
            continue
        line = _top_level_line(text, name)
        if isinstance(value, (dict, list)):
            what = f"unknown table [{name}]"
        else:
            what = f"unknown key {name!r}"
        near = get_close_matches(name, list(TABLES), n=1, cutoff=0.6)
        hint = f" (did you mean [{near[0]}]?)" if near else ""
        raise OverrideError(f"line {line}: {what}; {_ONLY_TABLES}{hint}")


def _table_at(text: str, line: int) -> str | None:
    """The one of the tables the text is inside at the end of `line`, if any."""
    inside = None
    for current in _lines(text)[:line]:
        stripped = current.lstrip()
        if stripped.startswith("["):
            found = re.match(r"\[\s*(\w+)\s*(?:\]|\.)", stripped)
            inside = found.group(1) if found and found.group(1) in TABLES else None
    return inside


def _integer(value: object, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise ValueError(f"{name} = {value} is outside {low} to {high}")
    return value


def _count(name: str, low: int) -> Callable[[object], int]:
    def count(value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be a whole number")
        if value < low:
            raise ValueError(f"{name} must be {low} or more")
        return value

    return count


def _switch(name: str) -> Callable[[object], bool]:
    def switch(value: object) -> bool:
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false")
        return value

    return switch


def _languages(value: object) -> str:
    if not isinstance(value, str) or not all(part.strip() for part in value.split("+")):
        raise ValueError('lang must be languages joined by +, such as "eng+hin"')
    return value


def _ocr(value: object) -> str:
    if value not in ("auto", "none"):
        raise ValueError('ocr must be "auto" or "none"')
    return value


def _embed_model(value: object) -> str:
    # kept local, so importing overrides does not load the search
    from ..serve.embed import CANDIDATES

    if not isinstance(value, str) or value not in CANDIDATES:
        raise ValueError(f"embed-model must be one of {', '.join(sorted(CANDIDATES))}")
    return value


def _patterns(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(one, str) and one for one in value):
        raise ValueError('exclude must be a list of patterns, such as ["drafts/"]')
    return value


# The keys of [index]: options of `ragnaroq index`, by their long names, and what checks the value of each.
INDEX_KEYS: dict[str, Callable[[object], IndexValue]] = {
    "lang": _languages,
    "dpi": _count("dpi", 1),
    "ocr": _ocr,
    "trust-native": _switch("trust-native"),
    "semantic": _switch("semantic"),
    "embed": _switch("embed"),
    "embed-model": _embed_model,
    "chunk-chars": lambda value: _integer(value, "chunk-chars", *MAX_CHARS_LIMITS),
    "jobs": _count("jobs", 0),
    "exclude": _patterns,
}


def _options(data: dict, text: str) -> dict[str, IndexValue]:
    """`[index]`."""
    found = {}
    for name, value in _table(data, text, "index").items():
        try:
            if name not in INDEX_KEYS:
                near = get_close_matches(name, list(INDEX_KEYS), n=1, cutoff=0.6)
                hint = f" (did you mean {near[0]}?)" if near else ""
                raise ValueError(f"unknown key {name!r}{hint}; the keys are {', '.join(INDEX_KEYS)}")
            found[name] = INDEX_KEYS[name](value)
        except ValueError as error:
            raise _entry_error(text, "index", name, error, False) from error
    return found


def _one(pattern: str, value: object, chunk_chars: int) -> Override:
    if isinstance(value, str):
        value = {"strategy": value}
    if not isinstance(value, dict):
        raise ValueError("expected a strategy name or a table")
    extra = sorted(set(value) - set(KEYS))
    if extra:
        raise ValueError(f"unknown key {extra[0]!r}; the keys are {', '.join(KEYS)}")
    if "strategy" not in value:
        raise ValueError("strategy is missing")
    strategy = value["strategy"]
    if not isinstance(strategy, str) or strategy not in STRATEGIES:
        raise ValueError(f"unknown strategy {strategy!r}; the strategies are {', '.join(STRATEGIES)}")
    max_chars = min_chars = None
    if "max_chars" in value:
        max_chars = _integer(value["max_chars"], "max_chars", *MAX_CHARS_LIMITS)
    if "min_chars" in value:
        top = (max_chars if max_chars is not None else chunk_chars) // 2
        min_chars = _integer(value["min_chars"], "min_chars", 0, top)
    return Override(pattern, strategy, max_chars, min_chars)


def _name_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError("expected a list of names")
    return tuple(value)


def _role_values(value: object) -> RoleValues:
    if not isinstance(value, dict):
        raise ValueError('expected a table such as { issuer = ["Name"] }')
    extra = sorted(set(value) - set(ROLE_KEYS))
    if extra:
        raise ValueError(f"unknown key {extra[0]!r}; the keys are {', '.join(ROLE_KEYS)}")
    found = {}
    for role in ROLE_KEYS:
        if role in value:
            try:
                found[role] = _name_list(value[role])
            except ValueError:
                raise ValueError(f"{role} must be a list of names") from None
    return RoleValues(**found)


def _table(data: dict, text: str, name: str) -> dict:
    table = data.get(name, {})
    if not isinstance(table, dict):
        raise OverrideError(f"line {_top_level_line(text, name)}: [{name}] must be a table")
    return table


def _entry_error(text: str, table: str, key: str, error: ValueError, dotted_hint: bool) -> OverrideError:
    number = _line_of(text, key, table)
    message = f"line {number}: {error}"
    shown = _lines(text)[number - 1]
    if dotted_hint and re.match(r"\s*[\w-]+\s*\.", shown):
        message += f" {_quote_hint(table)}"
    return OverrideError(message)


def _names(data: dict, text: str) -> dict[str, tuple[str, ...]]:
    """`[names]`. Grouping reduces every name to its `groups.key`, which sets aside case, punctuation
    and the short form of a legal suffix (Ltd is Limited; Ltd is never Inc). If two entries' spellings
    shared a key, the entry first in sorted order would take that spelling, and the documents that use
    it, from the other without a word. That is an error naming both lines; a name and its own variants
    may share a key. A spelling whose key is empty reaches no group, so it clashes with nothing."""
    # kept local, so importing overrides (rules, names, stage, cli) does not load groups
    from .groups import key

    found: dict[str, tuple[str, ...]] = {}
    owner: dict[str, str] = {}  # a variant, and the name it is listed under
    folded: dict[str, tuple[str, str]] = {}  # a key, the first spelling with it and that entry's name
    for name, value in _table(data, text, "names").items():
        try:
            if not name.strip():
                raise ValueError("a name must not be empty")
            variants = _name_list(value)
        except ValueError as error:
            raise _entry_error(text, "names", name, error, isinstance(value, dict)) from error
        taken = [v for v in variants if v != name and (v in owner and owner[v] != name or v in found)]
        taken += [name] if name in owner and owner[name] != name else []
        if taken:
            number = _line_of(text, name, "names")
            raise OverrideError(f'line {number}: "{taken[0]}" is listed under two names')
        spellings = [(spelling, key(spelling)) for spelling in (name, *variants)]
        for spelling, folded_key in spellings:
            first, first_name = folded.get(folded_key, (spelling, name))
            if folded_key and first_name != name:
                number, other = _line_of(text, name, "names"), _line_of(text, first_name, "names")
                raise OverrideError(
                    f'line {number}: "{spelling}" is "{first}" of line {other} once case, punctuation '
                    "and the short form of a legal suffix are set aside"
                )
        found[name] = variants
        for variant in variants:
            owner.setdefault(variant, name)
        for spelling, folded_key in spellings:
            folded.setdefault(folded_key, (spelling, name))
    return found


def _roles(data: dict, text: str, table: str) -> dict[str, RoleValues]:
    """`[confirm]` or `[reject]`. Each key is the literal path it is, looked up exactly: `*`, `?` and
    `[` are characters of a file's name (`contracts/Supply [signed].pdf`), never a pattern."""
    found = {}
    first: dict[str, str] = {}  # a path, and how its entry writes it
    for path, value in _table(data, text, table).items():
        if nfc(path) in first:  # one path, written in two Unicode forms
            lines = [_line_of(text, written, table) for written in (first[nfc(path)], path)]
            raise OverrideError(_repeat_message(table, path, *lines))
        first[nfc(path)] = path
        try:
            found[nfc(path)] = _role_values(value)
        except ValueError as error:
            raise _entry_error(text, table, path, error, str(error).startswith("unknown key")) from error
    return found


# tomllib's words for a key set twice: an entry, a dotted key or a `[table."key"]` header
_SET_TWICE = re.compile(
    r"Cannot (?:overwrite a value|mutate immutable namespace|redefine namespace|declare .* twice)"
)
_PER_FILE = ("confirm", "reject")
# a dotted key: its first two parts
_DOTTED = re.compile(rf"\s*{_KEY}\s*\.\s*{_KEY}")


def _key_text(written: str) -> str | None:
    """A key as TOML reads it, from the way it is written (in either quotes, or bare)."""
    try:
        (found,) = tomllib.loads(f"{written} = 0")
    except (tomllib.TOMLDecodeError, ValueError):
        return None
    return found


def _stray_dot(line: str) -> bool:
    """The line's key is dotted and its second part is no role: the dot is in a path that was not quoted
    (`notes.md = ...`), so its first part is no path."""
    dotted = _DOTTED.match(line)
    return dotted is not None and _key_text(dotted.group(2)) not in ROLE_KEYS


def _repeated_path(text: str, line: int) -> tuple[str, str, int, int] | None:
    """When TOML stopped at `line` on a key set twice, the `[confirm]` or `[reject]` path it repeats: the
    table, the path, the line of its first entry and the line of the entry TOML stopped in. That entry is
    the last key or header at or before `line`, so a value over several lines is named at its key. Lines
    are read as `_line_index` reads them, split only at a line feed, as TOML counts them (`_lines`). None
    when that key is new to its table, in another table, or a dotted key whose second part is no role."""
    seen: dict[tuple[str, str], int] = {}
    last = None
    inside = None
    for number, current in enumerate(_lines(text)[:line], 1):
        sub = _SUB.match(current)
        if sub:
            table, written = sub.group(1), sub.group(2)
            inside = None  # the lines below a [table."key"] header are that entry's own keys
        elif current.lstrip().startswith("["):
            header = _HEADER.match(current)
            inside = header.group(1) if header else None
            last = None
            continue
        elif inside is not None and (entry := _ENTRY.match(current)):
            table, written = inside, entry.group(1)
            if _stray_dot(current):
                last = None
                continue
        else:
            continue
        path = _key_text(written)
        if table not in _PER_FILE or path is None:
            last = None
            continue
        first = seen.setdefault((table, path), number)
        last = (table, path, first, number) if first != number else None
    return last


def _repeat_message(table: str, path: str, first: int, line: int) -> str:
    shown = json.dumps(path, ensure_ascii=False)
    message = (
        f"line {line}: {shown} is already in [{table}], at line {first}; a file takes one entry, with all "
        f"its names, as {shown} = {{ issuer = [...], parties = [...] }}"
    )
    if table == "confirm":
        message += ' (the folder\'s .ragnaroq/metadata.json gives that entry for each file, under "confirm")'
    return message


def _parsed(text: str) -> dict:
    """The TOML, when it is valid and holds only the tables that there are."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        found = re.search(r"\(at line (\d+), column \d+\)", str(error))
        # tomllib says "at end of document" with no line; the error is then on the last line with text
        line = int(found.group(1)) if found else len(_lines(text.rstrip())) or 1
        repeat = _repeated_path(text, line) if _SET_TWICE.search(str(error)) else None
        if repeat is not None:
            raise OverrideError(_repeat_message(*repeat)) from error
        message = f"line {line}: {error}"
        lines = _lines(text)
        shown = lines[line - 1] if 0 < line <= len(lines) else ""
        bare_glob = re.match(r"\s*[^\s\"'#\[=]*[/*?]", shown)
        table = _table_at(text, line)
        bare_dot = table in _PER_FILE and re.match(r"\s*[\w-]+\s*\.", shown) and _stray_dot(shown)
        if table in _HINTS and ("Invalid statement" in str(error) or bare_glob or bare_dot):
            message += f" {_quote_hint(table)}"
        raise OverrideError(message) from error
    _check_top_level(text, data)
    return data


def load_index(text: str) -> dict[str, IndexValue]:
    """`[index]` alone. The command reads it first: the other tables are checked with the options that the run
    has in the end (`min_chars` with its `--chunk-chars`)."""
    return _options(_parsed(text), text)


def load_settings(text: str, *, chunk_chars: int = 1200) -> Settings:
    data = _parsed(text)
    options = _options(data, text)
    found_overrides = []
    for pattern, value in _table(data, text, "chunking").items():
        try:
            found_overrides.append(_one(pattern, value, chunk_chars))
        except ValueError as error:
            raise _entry_error(
                text, "chunking", pattern, error, str(error).startswith("unknown key")
            ) from error
    return Settings(
        found_overrides,
        _names(data, text),
        _roles(data, text, "confirm"),
        _roles(data, text, "reject"),
        text,
        options,
    )


def load(text: str, *, chunk_chars: int = 1200) -> list[Override]:
    return load_settings(text, chunk_chars=chunk_chars).chunking


def load_file(path: Path, *, chunk_chars: int = 1200) -> list[Override]:
    if not path.is_file():
        return []
    return load(path.read_text(encoding="utf-8-sig"), chunk_chars=chunk_chars)


def matches(pattern: str, path: str) -> bool:
    """Whether a path is one that a pattern stands for: `*` crosses folders, and case counts."""
    return fnmatchcase(nfc(path), nfc(pattern))


def match(overrides: list[Override], path: str) -> Override | None:
    return next((o for o in overrides if matches(o.pattern, path)), None)
