"""`ragnaroq.toml`: the strategy a file or pattern is cut with (spec section 3). A mistake raises
`OverrideError` naming the line."""

import json
import re
import tomllib
from dataclasses import asdict, dataclass
from difflib import get_close_matches
from fnmatch import fnmatchcase
from pathlib import Path

from .rules import MAX_CHARS_LIMITS, STRATEGIES

KEYS = ("strategy", "max_chars", "min_chars")


class OverrideError(ValueError):
    pass


@dataclass(frozen=True)
class Override:
    pattern: str
    strategy: str
    max_chars: int | None = None
    min_chars: int | None = None

    def key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)


def _line_of(text: str, key: str) -> int:
    """The line of a key inside `[chunking]`: the key quoted (single or double, as written), bare or
    dotted, or a `[chunking."key"]` header. Never guesses 1: when the key cannot be found, the line
    of the `[chunking]` header."""
    forms = "|".join(
        [re.escape(json.dumps(key, ensure_ascii=False)), re.escape("'" + key + "'"), re.escape(key)]
    )
    entry = re.compile(rf"\s*(?:{forms})\s*[=.]")
    sub = re.compile(rf"\s*\[\s*chunking\s*\.\s*(?:{forms})\s*[\].]")
    header = re.compile(r"\s*\[\s*chunking\s*\]")
    found_header, inside = 1, False
    for number, line in enumerate(text.splitlines(), 1):
        if sub.match(line):
            return number
        if header.match(line):
            found_header, inside = number, True
        elif line.lstrip().startswith("["):
            inside = False
        elif inside and entry.match(line):
            return number
    return found_header


_QUOTE_HINT = '(a pattern with a dot or a slash must be quoted, as "faq.pdf" = "sentences")'
_ONLY_CHUNKING = "ragnaroq.toml holds only a [chunking] table"


def _top_level_line(text: str, name: str) -> int:
    """The line of a top-level table or key `name` (a header anywhere, a key before the first header)."""
    forms = "|".join(
        [re.escape(json.dumps(name, ensure_ascii=False)), re.escape("'" + name + "'"), re.escape(name)]
    )
    header = re.compile(rf"\s*\[\[?\s*(?:{forms})\s*[\].]")
    entry = re.compile(rf"\s*(?:{forms})\s*[=.]")
    in_table = False
    for number, line in enumerate(text.splitlines(), 1):
        if header.match(line):
            return number
        if line.lstrip().startswith("["):
            in_table = True
        elif not in_table and entry.match(line):
            return number
    return 1


def _check_top_level(text: str, data: dict) -> None:
    for name, value in data.items():
        if name == "chunking":
            continue
        line = _top_level_line(text, name)
        if isinstance(value, (dict, list)):
            what = f"unknown table [{name}]"
        else:
            what = f"unknown key {name!r}"
        near = get_close_matches(name, ["chunking"], n=1, cutoff=0.6)
        hint = " (did you mean [chunking]?)" if near else ""
        raise OverrideError(f"line {line}: {what}; {_ONLY_CHUNKING}{hint}")


def _inside_chunking(text: str, line: int) -> bool:
    inside = False
    for current in text.splitlines()[:line]:
        stripped = current.lstrip()
        if stripped.startswith("["):
            inside = bool(re.match(r"\[\s*chunking\s*(?:\]|\.)", stripped))
    return inside


def _integer(value: object, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be a whole number")
    if not low <= value <= high:
        raise ValueError(f"{name} = {value} is outside {low} to {high}")
    return value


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


def load(text: str, *, chunk_chars: int = 1200) -> list[Override]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        found = re.search(r"\(at line (\d+), column \d+\)", str(error))
        # tomllib says "at end of document" with no line; the error is then on the last line with text
        line = int(found.group(1)) if found else len(text.rstrip().splitlines()) or 1
        message = f"line {line}: {error}"
        lines = text.splitlines()
        shown = lines[line - 1] if 0 < line <= len(lines) else ""
        bare_glob = re.match(r"\s*[^\s\"'#\[=]*[/*?]", shown)
        if _inside_chunking(text, line) and ("Invalid statement" in str(error) or bare_glob):
            message += f" {_QUOTE_HINT}"
        raise OverrideError(message) from error
    _check_top_level(text, data)
    table = data.get("chunking", {})
    if not isinstance(table, dict):
        raise OverrideError(f"line {_line_of(text, 'chunking')}: [chunking] must be a table")
    found_overrides = []
    for pattern, value in table.items():
        try:
            found_overrides.append(_one(pattern, value, chunk_chars))
        except ValueError as error:
            number = _line_of(text, pattern)
            message = f"line {number}: {error}"
            shown = text.splitlines()[number - 1]
            if str(error).startswith("unknown key") and re.match(r"\s*[\w-]+\s*\.", shown):
                message += f" {_QUOTE_HINT}"
            raise OverrideError(message) from error
    return found_overrides


def load_file(path: Path, *, chunk_chars: int = 1200) -> list[Override]:
    if not path.is_file():
        return []
    return load(path.read_text(encoding="utf-8-sig"), chunk_chars=chunk_chars)


def match(overrides: list[Override], path: str) -> Override | None:
    return next((o for o in overrides if fnmatchcase(path, o.pattern)), None)
