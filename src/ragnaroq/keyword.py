"""The keyword index of an indexed folder: what a keyword search needs of `chunks.jsonl`, in one SQLite file,
`.ragnaroq/index/keyword.sqlite`, so that a search reads only the parts its question touches.

`ragnaroq index` writes it whole, after `chunks.jsonl`. It holds the counts, and the scores are worked out by the
functions of `chunkeval/bm25.py`, as they are from the texts in memory, so both give the same scores, to the bit.

It says what it was made from: the SHA-256 of `chunks.jsonl`, a digest of the chunk ids, the version of this
format, the version of the tokenizer, and the version of the Unicode tables the tokenizer's `\\w` and `lower()`
follow, which change with Python. It also holds a checksum of itself. `open_stored` gives an index only when all
five are right and it is whole. In every other case it gives None and the folder is searched from memory."""

import contextlib
import hashlib
import json
import os
import stat
import sys
import threading
import unicodedata
import weakref
import zlib
from array import array
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import IO, TYPE_CHECKING

from .chunkeval.bm25 import TOKENS_VERSION, best, idf, in_turn, norms, tokens, weight
from .jsonl import has_lone_surrogate
from .serve.filters import ANY_CASE, LIST_KEYS, Filters, _path_matches

if TYPE_CHECKING:
    import sqlite3

INDEX = "index"  # in .ragnaroq/: what is made from `chunks.jsonl` for search
NAME = "keyword.sqlite"
FORMAT = "2"  # raise it when the tables, or what is in them, change
HELD = 4_000_000  # how many (word, chunk) counts are held in memory before they are written
# Where the file keeps the CRC-32 of itself: the four bytes of SQLite's header that are left to the program
# that makes it (`user_version`). They count as zeros in it.
CHECKSUM = slice(60, 64)
TABLES = (
    "CREATE TABLE about (name TEXT, value)",
    # `place` counts from 0 in the order of chunks.jsonl; the chunk's row is `size` bytes from `start`.
    "CREATE TABLE chunk (place INTEGER PRIMARY KEY, id TEXT, start INTEGER, size INTEGER, text_sha256 BLOB, "
    "path TEXT, file_type TEXT, status TEXT, kind TEXT, parent_id TEXT, date_first INTEGER, date_last INTEGER, "
    # `first` is the place of the first chunk that says the same (`says`): its own, when none before it does.
    "cite TEXT, first INTEGER)",
    "CREATE INDEX chunk_id ON chunk (id)",
    "CREATE INDEX chunk_first ON chunk (first)",
    # Each value of the lists a filter looks in; `references` and `terms` casefolded, as `Filters` compares them.
    "CREATE TABLE label (name TEXT, value TEXT, place INTEGER, PRIMARY KEY (name, value, place)) WITHOUT ROWID",
    # The chunks that hold a word and how often, as numbers of 4 bytes. A common word has several parts.
    "CREATE TABLE term (word TEXT, part INTEGER, places BLOB, counts BLOB)",
    "CREATE UNIQUE INDEX term_word ON term (word, part)",
)


# Held by the thread that asks SQLite something. A fork waits for it: only the thread that forks goes on in the new
# process, where nothing could let go of a lock that another thread held, neither this one nor one of SQLite's.
ASKING = threading.RLock()


def _after_a_fork() -> None:
    global ASKING
    ASKING = threading.RLock()


if hasattr(os, "register_at_fork"):  # Windows has no fork
    os.register_at_fork(
        before=lambda: ASKING.acquire(),
        after_in_parent=lambda: ASKING.release(),
        after_in_child=_after_a_fork,
    )


class Damaged(Exception):
    """The index, or the `chunks.jsonl` it is of, is not what it was made as, or cannot be read."""


def says(chunk: dict) -> tuple[str, str]:
    """What a chunk says: two with the same text under the same headings say the same. The same words under other
    headings can answer another question."""
    return chunk["metadata"].get("heading_path", ""), chunk["text"]


@dataclass(frozen=True)
class Place:
    """A chunk, and where it stands."""

    id: str
    cite: str
    status: str
    path: str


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
    firsts: dict[bytes, int] = {}  # by a digest of what a chunk says, the first place that says it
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
                said = json.dumps(says(chunk)).encode()
                base.execute(
                    "INSERT INTO chunk VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                        metadata.get("cite", ""),
                        firsts.setdefault(hashlib.sha256(said).digest(), place),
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
    _seal(target)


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


def _checksums(file: IO[bytes]) -> tuple[bytes, bytes]:
    """The checksum that an index holds, and the one that it should hold."""
    file.seek(0)
    head = file.read(CHECKSUM.stop)
    found = zlib.crc32(head[: CHECKSUM.start] + bytes(4))
    while part := file.read(1 << 20):
        found = zlib.crc32(part, found)
    return head[CHECKSUM], found.to_bytes(4, "big")


def _seal(where: Path) -> None:
    """Write its checksum into the index `where`."""
    with open(where, "r+b") as file:
        _, right = _checksums(file)
        file.seek(CHECKSUM.start)
        file.write(right)


def _check(file: IO[bytes]) -> None:
    held, right = _checksums(file)
    if held != right:
        raise ValueError("the checksum is wrong")


# ------------------------------------------------------------------------------------------------- reading


def _open(where: Path) -> "sqlite3.Connection":
    """The database at `where`, only to be read: SQLite writes nothing beside it and takes no lock."""
    import sqlite3

    uri = where.absolute().as_uri() + "?mode=ro&immutable=1"
    try:
        return sqlite3.connect(uri, uri=True, isolation_level=None, check_same_thread=False)
    except sqlite3.OperationalError:
        # SQLite opens no file whose path has some 500 bytes or more, so it is given what such a file holds.
        base = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        base.deserialize(where.read_bytes())
        return base


def _about(base: "sqlite3.Connection") -> dict[str, str]:
    """What the index says of itself, or nothing when it does not hold the tables of this format and no more."""
    base.execute("PRAGMA trusted_schema = OFF")
    made = base.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY rowid").fetchall()
    if made != [(statement,) for statement in TABLES]:
        return {}
    return dict(base.execute("SELECT name, value FROM about WHERE name <> 'lengths'"))


@contextlib.contextmanager
def _as_damage() -> Iterator[None]:
    """Raises Damaged for whatever comes of reading an index that is not whole, or a file that is gone."""
    import sqlite3

    expected = (OSError, ValueError, TypeError, AttributeError, LookupError, OverflowError)
    try:
        yield
    except (sqlite3.Error, *expected) as error:
        raise Damaged(f"{type(error).__name__}: {error}") from error


def is_of(where: Path, chunks_sha256: str) -> bool:
    """Whether the file `where` is a whole keyword index that this build could use for the `chunks.jsonl` with
    this SHA-256."""
    try:
        with _as_damage(), open(where, "rb") as file:
            _check(file)
            with contextlib.closing(_open(where)) as base:
                about = _about(base)
    except (Damaged, ImportError):  # ImportError: a Python with no sqlite3
        return False
    return about == _facts(chunks_sha256, about.get("ids_sha256", ""))


def _which(found: os.stat_result) -> tuple[int, int, int, int]:
    """Which file was found, and what changes when something is written into it."""
    return found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns


class Held:
    """A file that stays open as it was found. An index run puts new files in the place of the old ones, so this
    one keeps what it held. When something else writes into it, that is noticed: what it should hold and does
    not raises ValueError. It has no position, which a process would share with those forked from it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = open(path, "rb")
        weakref.finalize(self, self._file.close)
        found = os.fstat(self._file.fileno())
        self._was, self._size = _which(found), found.st_size

    def whole(self) -> bool:
        """Whether nothing was written into it since it was opened, as far as can be told."""
        try:
            return _which(os.fstat(self._file.fileno())) == self._was
        except OSError:
            return False

    def read(self, start: int = 0, size: int | None = None) -> bytes:
        """`size` bytes from `start`, or all from there."""
        return b"".join(self._parts(start, self._size - start if size is None else size, 1 << 30))

    def parts(self) -> Iterator[bytes]:
        """All of it, a part at a time."""
        return self._parts(0, self._size, 1 << 20)

    def sha256(self) -> str:
        found = hashlib.sha256()
        for part in self.parts():
            found.update(part)
        return found.hexdigest()

    def _parts(self, start: int, size: int, most: int) -> Iterator[bytes]:
        if not 0 <= start <= start + size <= self._size:
            raise ValueError("outside the file")
        while size and (part := self._some(start, min(size, most))):
            yield part
            start, size = start + len(part), size - len(part)
        if size or not self.whole():
            raise ValueError("the file was written into")

    def _some(self, start: int, most: int) -> bytes:
        if hasattr(os, "pread"):
            return os.pread(self._file.fileno(), most, start)
        with ASKING:  # Windows
            self._file.seek(start)
            return self._file.read(most)


def open_stored(state: Path, ids: Iterable[str]) -> "Stored | None":
    """The keyword index in the state folder `state`, when it is whole, of the `chunks.jsonl` beside it, of chunks
    with these `ids` in this order, and of this build; else None. Both files stay open as long as it is kept, so
    it answers from the chunks it was opened with whatever a later run puts in their place."""
    try:
        return Stored(state, ids)
    except (Damaged, ImportError):  # ImportError: a Python with no sqlite3
        return None


class Stored:
    """An open keyword index and the `chunks.jsonl` it was made from. A chunk is named by its place in that file,
    from 0. Its methods may be called from several threads, and in a process forked from the one that opened it.
    Each raises Damaged rather than answer from a file that was written into since, or that cannot be read."""

    def __init__(self, state: Path, ids: Iterable[str]) -> None:
        state = state.absolute()  # a forked server may leave the folder it was started in
        self._where, self._process = state / INDEX / NAME, None
        with _as_damage():
            if not stat.S_ISREG(os.stat(self._where).st_mode):
                raise ValueError("not a file")  # a pipe would never answer
            with open(self._where, "rb") as file:
                self._was = _which(os.fstat(file.fileno()))
                _check(file)
                with self._asking() as base:
                    about = _about(base)
            self._sha256 = about.get("chunks_sha256", "")
            if about != _facts(self._sha256, _ids_sha256(ids)):
                raise ValueError("not of these chunks, or not of this build")
            self._chunks = Held(state / "chunks.jsonl")
            if self._chunks.sha256() != self._sha256:
                raise ValueError("not of these chunks")

    def _connect(self) -> None:
        """Open the index for this process. SQLite finds it by its name, where a run may have put a new one since
        this one was checked."""
        with contextlib.ExitStack() as opened:
            base = opened.enter_context(contextlib.closing(_open(self._where)))
            if _which(os.stat(self._where)) != self._was:
                raise ValueError("another file is in its place")
            opened.pop_all()
        weakref.finalize(self, base.close)
        self._base, self._process = base, os.getpid()

    @contextlib.contextmanager
    def _asking(self) -> "Iterator[sqlite3.Connection]":
        """The database, for one thread at a time. What it says counts only when nothing was written into the
        file until then."""
        with _as_damage(), ASKING:
            if self._process != os.getpid():  # a connection is of no use in a process forked from its own
                self._connect()
            yield self._base
            if not self._index_is_whole():
                raise ValueError("the index was written into")

    def _index_is_whole(self) -> bool:
        """Whether the index still is the file that was checked. It is when another one has its name now: then it
        is open here, and nothing else can find it to write into it."""
        try:
            now = _which(os.stat(self._where))
        except OSError as error:
            return isinstance(error, FileNotFoundError)
        return now == self._was or now[:2] != self._was[:2]

    def whole(self) -> bool:
        """Whether nothing was written into its two files since they were opened, as far as can be told."""
        return self._index_is_whole() and self._chunks.whole()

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
        with self._asking() as base:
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
        with self._asking() as base:
            return best(query, k, self._weights(base), allowed)

    def walk(self, query: str, allowed: Sequence[int] | None = None) -> Iterator[tuple[int, float]]:
        """What `BM25.walk` gives over them. The index is asked for all of it here, and not as it is read."""
        with self._asking() as base:
            return in_turn(query, self._weights(base), allowed)

    def _weights(self, base: "sqlite3.Connection") -> Callable[[str], list[tuple[int, float]]]:
        """What each chunk's score gets from a word, as `BM25` has it."""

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

        return weights

    def row(self, place: int) -> dict:
        """The chunk at `place`, read from `chunks.jsonl`."""
        with self._asking() as base:
            [(chunk_id, start, size)] = base.execute(
                "SELECT id, start, size FROM chunk WHERE place = ?", (place,)
            )
        with _as_damage():
            chunk = json.loads(self._chunks.read(start, size).decode("utf8"))
            if chunk["id"] != chunk_id:
                raise ValueError("another chunk")
        return chunk

    def place_of(self, chunk_id: str) -> int | None:
        if has_lone_surrogate(chunk_id):
            return None
        with self._asking() as base:
            [(place,)] = base.execute("SELECT max(place) FROM chunk WHERE id = ?", (chunk_id,))
            return place

    def near(self, place: int, key: str) -> list[int]:
        """The other chunks with the `key` (`parent_id` or `path`) of the one at `place`, blocked ones left out,
        in order."""
        column = {"parent_id": "parent_id", "path": "path"}[key]
        with self._asking() as base:
            rows = base.execute(
                f"SELECT place FROM chunk WHERE {column} = (SELECT {column} FROM chunk WHERE place = ?) "
                "AND place <> ? AND status <> 'blocked' ORDER BY place",
                (place, place),
            )
            return [other for (other,) in rows]

    def same(self, place: int) -> dict[int, Place]:
        """The chunks that say the same as the one at `place` (`says`), itself among them, in order."""
        with self._asking() as base:
            rows = base.execute(
                "SELECT place, id, cite, status, path FROM chunk "
                "WHERE first = (SELECT first FROM chunk WHERE place = ?) ORDER BY place",
                (place,),
            )
            return {other: Place(*found) for other, *found in rows}

    def counts(self) -> Counter[tuple[str, str]]:
        """How many chunks each path has with each status, by (path, status)."""
        with self._asking() as base:
            rows = base.execute("SELECT path, status, count(*) FROM chunk GROUP BY path, status")
            return Counter({(path, status): count for path, status, count in rows})

    def ids(self) -> list[str]:
        with self._asking() as base:
            return [chunk_id for (chunk_id,) in base.execute("SELECT id FROM chunk ORDER BY place")]

    def text_sha(self) -> list[str]:
        """The SHA-256 of each chunk's `embedding_text`."""
        with self._asking() as base:
            return [sha.hex() for (sha,) in base.execute("SELECT text_sha256 FROM chunk ORDER BY place")]

    def read(self) -> bytes:
        """The whole of `chunks.jsonl`: from the open file or, when that no longer gives it, from the one that has
        its name now."""
        for read in (self._chunks.read, self._chunks.path.read_bytes):
            with contextlib.suppress(OSError, ValueError):
                data = read()
                if hashlib.sha256(data).hexdigest() == self._sha256:
                    return data
        raise Damaged("chunks.jsonl was written into")
