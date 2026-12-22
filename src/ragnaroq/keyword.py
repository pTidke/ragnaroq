"""The keyword index of an indexed folder: what a keyword search needs of `chunks.jsonl`, in one SQLite file,
`.ragnaroq/index/keyword.sqlite`, so that a search reads only the parts its question touches.

`ragnaroq index` writes it whole, after `chunks.jsonl`. It holds the counts, and the scores are worked out by the
functions of `chunkeval/bm25.py`, as they are from the texts in memory, so both give the same scores, to the bit.

It says what it was made from: the SHA-256 of `chunks.jsonl`, a digest of the chunk ids, the version of this
format, the version of the tokenizer, and the version of the Unicode tables the tokenizer's `\\w` and `lower()`
follow, which change with Python. `open_stored` gives an index only when all five are right. In every other
case, a damaged file included, it gives None and the folder is searched from memory."""

import contextlib
import hashlib
import json
import os
import stat
import sys
import threading
import unicodedata
import weakref
from array import array
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from functools import cached_property
from pathlib import Path
from typing import IO, TYPE_CHECKING

from .chunkeval.bm25 import TOKENS_VERSION, best, idf, norms, tokens, weight
from .jsonl import has_lone_surrogate
from .serve.filters import ANY_CASE, LIST_KEYS, Filters, _path_matches

if TYPE_CHECKING:
    import sqlite3

INDEX = "index"  # in .ragnaroq/: what is made from `chunks.jsonl` for search
NAME = "keyword.sqlite"
FORMAT = "1"  # raise it when the tables, or what is in them, change
HELD = 4_000_000  # how many (word, chunk) counts are held in memory before they are written
TABLES = (
    "CREATE TABLE about (name TEXT, value)",
    # `place` counts from 0 in the order of chunks.jsonl; the chunk's row is `size` bytes from `start`.
    "CREATE TABLE chunk (place INTEGER PRIMARY KEY, id TEXT, start INTEGER, size INTEGER, text_sha256 BLOB, "
    "path TEXT, file_type TEXT, status TEXT, kind TEXT, parent_id TEXT, date_first INTEGER, date_last INTEGER)",
    "CREATE INDEX chunk_id ON chunk (id)",
    # Each value of the lists a filter looks in; `references` and `terms` casefolded, as `Filters` compares them.
    "CREATE TABLE label (name TEXT, value TEXT, place INTEGER, PRIMARY KEY (name, value, place)) WITHOUT ROWID",
    # The chunks that hold a word and how often, as numbers of 4 bytes. A common word has several parts.
    "CREATE TABLE term (word TEXT, part INTEGER, places BLOB, counts BLOB)",
    "CREATE UNIQUE INDEX term_word ON term (word, part)",
)


class Damaged(Exception):
    """The index, or the `chunks.jsonl` it is of, is not what it was made as."""


def _facts(chunks_sha256: str, ids_sha256: str) -> dict[str, str]:
    """What an index of these chunks says of itself when this build makes it on this Python."""
    return {
        "format": FORMAT,
        "tokens": TOKENS_VERSION,
        "unicode": unicodedata.unidata_version,
        "chunks_sha256": chunks_sha256,
        "ids_sha256": ids_sha256,
    }


def _ids_sha256(ids: Iterable[str]) -> str:
    digest = hashlib.sha256()
    for chunk_id in ids:
        digest.update(chunk_id.encode("utf8", "surrogatepass") + b"\n")
    return digest.hexdigest()


def _packed(numbers: array) -> bytes:
    """The numbers as 4 bytes each, little-endian."""
    if sys.byteorder == "big":
        numbers = array("I", numbers)
        numbers.byteswap()
    return numbers.tobytes()


def _unpacked(data: bytes) -> array:
    numbers = array("I")
    numbers.frombytes(data)
    if sys.byteorder == "big":
        numbers.byteswap()
    return numbers


# ------------------------------------------------------------------------------------------------- writing


def write(chunks: IO[bytes], target: Path) -> None:
    """Make the keyword index of `chunks`, an open `chunks.jsonl`, in the new file `target`. What is not a chunk
    raises ValueError, KeyError or TypeError, a Python with no `sqlite3` ImportError, and what stops the writing
    OSError or `sqlite3.Error`. The file is then of no use."""
    try:
        import sqlite3
    except ImportError:
        raise ImportError("this Python has no sqlite3") from None
    whole, ids, lengths = hashlib.sha256(), [], array("I")
    held: dict[str, tuple[array, array]] = {}
    start = waiting = part = 0
    with contextlib.closing(sqlite3.connect(target, isolation_level=None)) as base:
        # Nobody reads the file before it is whole, and whoever moves it into place syncs it.
        base.execute("PRAGMA journal_mode = OFF")
        base.execute("PRAGMA synchronous = OFF")
        base.execute("BEGIN")
        for statement in TABLES:
            base.execute(statement)
        for line in chunks:
            whole.update(line)
            if line.strip():
                chunk, place = json.loads(line.decode("utf8")), len(lengths)
                text, metadata = chunk["embedding_text"], chunk["metadata"]
                ids.append(chunk["id"])
                base.execute(
                    "INSERT INTO chunk VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        place,
                        chunk["id"],
                        start,
                        len(line),
                        hashlib.sha256(text.encode("utf8", "surrogatepass")).digest(),
                        metadata.get("path", ""),
                        metadata.get("file_type"),
                        metadata.get("status"),
                        metadata.get("kind"),
                        metadata.get("parent_id"),
                        metadata.get("date_first", 0),
                        metadata.get("date_last", 0),
                    ),
                )
                base.executemany("INSERT INTO label VALUES (?, ?, ?)", _labels(metadata, place))
                counted = Counter(tokens(text))
                lengths.append(counted.total())
                for word, count in counted.items():
                    found = held.get(word)
                    if found is None:
                        found = held[word] = (array("I"), array("I"))
                    found[0].append(place)
                    found[1].append(count)
                waiting += len(counted)
                if waiting >= HELD:
                    _write_words(base, held, part)
                    held, waiting, part = {}, 0, part + 1
            start += len(line)
        _write_words(base, held, part)
        facts = {**_facts(whole.hexdigest(), _ids_sha256(ids)), "lengths": _packed(lengths)}
        base.executemany("INSERT INTO about VALUES (?, ?)", facts.items())
        base.execute("COMMIT")


def _labels(metadata: dict, place: int) -> Iterator[tuple[str, str, int]]:
    for key in LIST_KEYS:
        values = {value for value in metadata.get(key) or () if isinstance(value, str) and value}
        if key in ANY_CASE:
            values = {value.casefold() for value in values}
        yield from ((key, value, place) for value in sorted(values))


def _write_words(base: "sqlite3.Connection", held: dict[str, tuple[array, array]], part: int) -> None:
    base.executemany(
        "INSERT INTO term VALUES (?, ?, ?, ?)",
        ((word, part, _packed(places), _packed(counts)) for word, (places, counts) in sorted(held.items())),
    )


# ------------------------------------------------------------------------------------------------- reading


def _open(where: Path) -> "sqlite3.Connection":
    """The database at `where`, only to be read: SQLite writes nothing beside it and takes no lock."""
    import sqlite3

    uri = where.absolute().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)


def _about(base: "sqlite3.Connection") -> dict[str, str]:
    """What the index says of itself, or nothing when it does not hold the tables of this format and no more."""
    base.execute("PRAGMA trusted_schema = OFF")
    made = base.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY rowid").fetchall()
    if made != [(statement,) for statement in TABLES]:
        return {}
    return dict(base.execute("SELECT name, value FROM about WHERE name <> 'lengths'"))


def is_of(where: Path, chunks_sha256: str) -> bool:
    """Whether the file `where` is a keyword index that this build could use for the `chunks.jsonl` with this
    SHA-256."""
    try:
        import sqlite3
    except ImportError:
        return False
    try:
        with contextlib.closing(_open(where)) as base:
            about = _about(base)
    except (OSError, sqlite3.Error):
        return False
    return about == _facts(chunks_sha256, about.get("ids_sha256", ""))


def _seen(file: IO[bytes]) -> tuple[int, int]:
    found = os.fstat(file.fileno())
    return found.st_size, found.st_mtime_ns


def open_stored(state: Path, ids: Iterable[str]) -> "Stored | None":
    """The keyword index in the state folder `state`, when it is of the `chunks.jsonl` beside it, of chunks with
    these `ids` in this order, and of this build; else None. Both files stay open as long as it is kept, so it
    answers from the chunks it was opened with whatever a later run puts in their place."""
    try:
        import sqlite3
    except ImportError:
        return None
    where = state / INDEX / NAME
    with contextlib.ExitStack() as opened:
        try:
            if not stat.S_ISREG(os.stat(where).st_mode):
                return None  # a pipe would never answer
            base = opened.enter_context(contextlib.closing(_open(where)))
            about = _about(base)
            chunks_sha256 = about.get("chunks_sha256", "")
            if about != _facts(chunks_sha256, _ids_sha256(ids)):
                return None
            chunks = opened.enter_context(open(state / "chunks.jsonl", "rb"))
            seen = _seen(chunks)
            if hashlib.file_digest(chunks, "sha256").hexdigest() != chunks_sha256 or _seen(chunks) != seen:
                return None
        except (OSError, sqlite3.Error):
            return None
        opened.pop_all()
        return Stored(base, chunks, chunks_sha256, seen)


def _close(*files) -> None:
    for file in files:
        file.close()


class Stored:
    """An open keyword index and the `chunks.jsonl` it was made from. A chunk is named by its place in that file,
    from 0. Its methods may be called from several threads, and each raises Damaged when what it reads cannot be
    what `write` wrote."""

    def __init__(
        self, base: "sqlite3.Connection", chunks: IO[bytes], chunks_sha256: str, seen: tuple[int, int]
    ) -> None:
        self._base, self._chunks = base, chunks
        self._sha256, self._was = chunks_sha256, seen
        self._one = threading.Lock()
        weakref.finalize(self, _close, base, chunks)

    @contextlib.contextmanager
    def _reading(self) -> "Iterator[sqlite3.Connection]":
        """The database, for one thread at a time."""
        import sqlite3

        with self._one:
            try:
                yield self._base
            except (sqlite3.Error, ValueError, TypeError, LookupError, OverflowError) as error:
                raise Damaged(f"{type(error).__name__}: {error}") from error

    @cached_property
    def _norms(self) -> list[float]:
        [(lengths,)] = self._base.execute("SELECT value FROM about WHERE name = 'lengths'")
        return norms(_unpacked(lengths))

    def allowed(self, filters: Filters) -> list[int]:
        """The chunks that `filters` lets through, in order."""
        tests: list[str] = []
        given: list[object] = []

        def one_of(test: str, *values) -> None:
            # A value that UTF-8 cannot write is in no chunk, and SQLite cannot be asked for it.
            values = [value for value in values if not has_lone_surrogate(value)]
            tests.append(test.format(", ".join("?" * len(values))))
            given.extend(values)

        for key in ("status", "file_type", "kind"):
            if getattr(filters, key):
                one_of(key + " IN ({})", *getattr(filters, key))
        for key in LIST_KEYS:
            wanted = getattr(filters, key)
            if key in ANY_CASE:
                wanted = {value.casefold() for value in wanted}
            if wanted:
                one_of(
                    f"place IN (SELECT place FROM label WHERE name = '{key}' AND value IN ({{}}))", *wanted
                )
        if filters.date_from is not None or filters.date_to is not None:
            tests.append("date_first <> 0")  # 0: the chunk names no date
        if filters.date_from is not None:
            tests.append("date_last >= ?")
            given.append(filters.date_from)
        if filters.date_to is not None:
            tests.append("date_first <= ?")
            given.append(filters.date_to)
        with self._reading() as base:
            if filters.path is None:
                rows = base.execute(
                    f"SELECT place FROM chunk WHERE {' AND '.join(tests)} ORDER BY place", given
                )
                return [place for (place,) in rows]
            rows = base.execute(
                f"SELECT place, path FROM chunk WHERE {' AND '.join(tests)} ORDER BY place", given
            )
            matches: dict[str, bool] = {}
            kept = []
            for place, path in rows:
                if path not in matches:
                    matches[path] = _path_matches(filters.path, path)
                if matches[path]:
                    kept.append(place)
            return kept

    def top(self, query: str, k: int, allowed: Sequence[int] | None = None) -> list[tuple[int, float]]:
        """What `BM25.top` gives over the chunks' `embedding_text`."""

        def weights(word: str) -> list[tuple[int, float]]:
            places, counts = array("I"), array("I")
            parts = base.execute("SELECT places, counts FROM term WHERE word = ? ORDER BY part", (word,))
            for some_places, some_counts in parts:
                places.extend(_unpacked(some_places))
                counts.extend(_unpacked(some_counts))
            worth = idf(len(self._norms), len(places))
            return [
                (place, weight(count, worth, self._norms[place]))
                for place, count in zip(places, counts, strict=True)
            ]

        with self._reading() as base:
            return best(query, k, weights, allowed)

    def row(self, place: int) -> dict:
        """The chunk at `place`, read from `chunks.jsonl`."""
        with self._reading() as base:
            [(chunk_id, start, size)] = base.execute(
                "SELECT id, start, size FROM chunk WHERE place = ?", (place,)
            )
            if _seen(self._chunks) != self._was:
                raise ValueError("chunks.jsonl was written into")
            if not 0 <= start <= start + size <= self._was[0]:
                raise ValueError("outside the file")
            self._chunks.seek(start)
            chunk = json.loads(self._chunks.read(size).decode("utf8"))
            if chunk["id"] != chunk_id:
                raise ValueError("another chunk")
            return chunk

    def place_of(self, chunk_id: str) -> int | None:
        if has_lone_surrogate(chunk_id):
            return None
        with self._reading() as base:
            [(place,)] = base.execute("SELECT max(place) FROM chunk WHERE id = ?", (chunk_id,))
            return place

    def near(self, place: int, key: str) -> list[int]:
        """The other chunks with the `key` (`parent_id` or `path`) of the one at `place`, blocked ones left out,
        in order."""
        column = {"parent_id": "parent_id", "path": "path"}[key]
        with self._reading() as base:
            rows = base.execute(
                f"SELECT place FROM chunk WHERE {column} = (SELECT {column} FROM chunk WHERE place = ?) "
                "AND place <> ? AND status <> 'blocked' ORDER BY place",
                (place, place),
            )
            return [other for (other,) in rows]

    def counts(self) -> Counter[tuple[str, str]]:
        """How many chunks each path has with each status, by (path, status)."""
        with self._reading() as base:
            rows = base.execute("SELECT path, status, count(*) FROM chunk GROUP BY path, status")
            return Counter({(path, status): count for path, status, count in rows})

    def ids(self) -> list[str]:
        with self._reading() as base:
            return [chunk_id for (chunk_id,) in base.execute("SELECT id FROM chunk ORDER BY place")]

    def text_sha(self) -> list[str]:
        """The SHA-256 of each chunk's `embedding_text`."""
        with self._reading() as base:
            return [sha.hex() for (sha,) in base.execute("SELECT text_sha256 FROM chunk ORDER BY place")]

    def read(self) -> bytes:
        """The whole of `chunks.jsonl`."""
        with self._reading():
            self._chunks.seek(0)
            data = self._chunks.read()
            if hashlib.sha256(data).hexdigest() != self._sha256:
                raise ValueError("chunks.jsonl was written into")
            return data
