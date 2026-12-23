"""Read a hand-written JSON Lines file so that no fault comes out without its line number."""

import json
from collections.abc import Iterator
from pathlib import Path


def has_lone_surrogate(text: str) -> bool:
    """True when `text` holds a code point that UTF-8 cannot write (a JSON `\\ud800` escape gives one)."""
    try:
        text.encode("utf8")
    except UnicodeEncodeError:
        return True
    return False


def read_rows(path: Path) -> Iterator[tuple[int, object]]:
    """`rows` of the file at `path`. A file that cannot be read raises `OSError`."""
    yield from rows(Path(path).read_bytes())


def rows(data: bytes) -> Iterator[tuple[int, object]]:
    """`(line number, parsed JSON)` for each non-blank line. Lines are split on `\\n` only (U+2028 and U+0085
    may sit inside a JSON string). A fault raises `ValueError` starting `line N:`."""
    for number, raw in enumerate(data.split(b"\n"), start=1):
        try:
            line = raw.decode("utf8")
        except UnicodeDecodeError as error:
            raise ValueError(f"line {number}: not UTF-8") from error
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f"line {number}: not valid JSON ({error.msg})") from error
        except RecursionError as error:
            raise ValueError(f"line {number}: nested too deeply") from error
        except ValueError as error:  # e.g. a number with thousands of digits
            raise ValueError(f"line {number}: not valid JSON ({error})") from error
        yield number, row
