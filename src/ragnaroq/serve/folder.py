"""A read-only view of an indexed folder: what `ragnaroq index` wrote under `.ragnaroq/`, opened once
for search and for the server.

Nothing here writes. `ServedFolder.open` reads `manifest.json` first, then takes `chunks.jsonl` and
`metadata.json` only when the chunks are the ones the manifest lists, so one load never holds two runs.
A run writes `manifest.json` last: `fresh` loads again when it changed, so while a run is writing it keeps the
last whole index. It also keeps its last load when the new one fails, as on an index that a later version wrote,
and says so in `behind`, but not when a run may be between its files: that one ends in an index to load.

With the keyword index a run leaves beside the chunks (`keyword.py`), the folder answers from the disk: it
reads the counts of a query's words and the chunks it returns, and holds none of the rest. Without a whole one
of these chunks, or when that can no longer be read, it reads every chunk and answers from memory. The answers
are the same. A vector index (`index.py`) is read by the first search that asks for it, and read again whenever
an update has swapped in a new one, which leaves `manifest.json` as it was."""

import contextlib
import hashlib
import json
import os
import re
import shlex
import stat
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from pydantic import ValidationError

from .. import __version__, keyword
from ..chunkeval.bm25 import BM25
from ..export.citing import citation
from ..folder import MANIFEST_VERSION, STATE, Manifest, marked, other_folder, state_of
from ..jsonl import rows
from ..keyword import Damaged, Held, Place, Stored, open_stored
from ..model import Document
from ..semantic.folder import FolderMetadata, documents_in
from ..semantic.model import DocumentMetadata
from .filters import Filters

if TYPE_CHECKING:
    from .index import VectorIndex

Answer = TypeVar("Answer")

SHOWN = ("accepted", "flagged")  # the lines a document page shows: those the chunks hold
LINE_CHARS = len('{"id": "", "cite": "", "text": "", "status": ""}, ')  # a served line beside its values
PAGE_CHARS = len('{"path": "", "lines": [], "next_line": null}')  # a served page beside its path and lines
CUT = "[cut: {:,} more characters]"  # ends the text of a line longer than its page
BEHIND = "the index in use is an earlier one, as the folder has none now that can be read"  # then why


class FolderNotIndexed(Exception):
    """The folder has no index this version can serve. The message is one line: for a folder, it ends with
    the command that makes one, or, when a later version wrote the index, says to upgrade; for a path that is
    not a folder of documents (missing, a file, or inside an index), it says what to give instead."""


class _BetweenFiles(FolderNotIndexed):
    """`manifest.json` can be read, and `chunks.jsonl` is not the one it lists. A run puts the chunks in first and
    the manifest last, so one is at work between the two, or was stopped there and the next one ends it."""


def shell_quote(value: str | os.PathLike) -> str:
    """`value` as one argument of a command typed in this system's shell: quoted where it needs to be, so a
    folder named "My Drive" stays one argument."""
    text = os.fspath(value)
    if os.name == "nt":
        import subprocess

        return subprocess.list2cmdline([text])
    return shlex.quote(text)


def folder_arguments(root: str | os.PathLike, state_dir: str | os.PathLike | None = None) -> str:
    """The folder `root` as a command takes it, with `--state-dir` when its index is in `state_dir`."""
    return shell_quote(root) + (f" --state-dir {shell_quote(state_dir)}" if state_dir is not None else "")


def index_command(root: str | os.PathLike, *flags: str, state_dir: str | os.PathLike | None = None) -> str:
    """`ragnaroq index` on the folder `root` with `flags` (each quoted already where it needs to be), as one
    line to type."""
    return " ".join(["ragnaroq index", folder_arguments(root, state_dir), *flags])


def _not_indexed(root: Path, reason: str, state_dir: Path | None = None) -> FolderNotIndexed:
    run = index_command(root, state_dir=state_dir)
    return FolderNotIndexed(f"{root}: {' '.join(reason.split())}; run: {run}")


def _unreadable(root: Path, state_dir: Path | None, name: str, error: Exception) -> FolderNotIndexed:
    """The file `name` of the folder's index cannot be read, which `error` says."""
    return _not_indexed(root, f"{_named(state_dir, name)} cannot be read ({_why(error)})", state_dir)


def _of_a_later_version(root: Path, state_dir: Path | None, data: bytes) -> FolderNotIndexed | None:
    """What to say of a manifest that cannot be used when a later version than this one wrote it, else None.
    `ragnaroq index` of this version would read every file again, to leave an index of its own."""
    try:
        writer = json.loads(data).get("ragnaroq")
    except (ValueError, AttributeError, RecursionError):
        return None
    if not isinstance(writer, str) or (_release(writer) or ()) <= (_release(__version__) or ()):
        return None
    return FolderNotIndexed(
        f"{root}: {_named(state_dir, 'manifest.json')} was written by ragnaroq {writer}, which {__version__} "
        "cannot read; upgrade ragnaroq, and restart a server that is running"
    )


def _release(version: str) -> tuple[int, ...] | None:
    """The three numbers that a version starts with; None for what is not a version."""
    found = re.fullmatch(r"(\d{1,9})\.(\d{1,9})\.(\d{1,9})\S*", version)
    return tuple(map(int, found.groups())) if found else None


def _named(state_dir: Path | None, name: str) -> str:
    """A file of an index, as messages name it."""
    return f"{STATE if state_dir is None else state_dir}/{name}"


def _not_a_folder(root: Path) -> FolderNotIndexed | None:
    """Why `root` is no folder of documents to serve: it is not there, it is a file, or it is inside the index
    a folder keeps (`.ragnaroq/`, which `ragnaroq index` would index as documents); None when it is a folder
    that may simply not be indexed yet."""
    try:
        found = root.stat()
    except (FileNotFoundError, NotADirectoryError):
        return FolderNotIndexed(f"{root}: no such folder")
    except OSError:
        return None  # reading the manifest says why
    if not stat.S_ISDIR(found.st_mode):
        what = "a file, not a folder" if stat.S_ISREG(found.st_mode) else "not a folder"
        return FolderNotIndexed(f"{root} is {what}; search the folder that holds it")
    for place in (root, root.absolute().parent):
        if folder := marked(place):  # an index that is not in its folder
            return FolderNotIndexed(
                f"{root} is inside the index ragnaroq keeps for a folder; give that folder and its index instead: "
                f"{folder_arguments(folder, place)}"
            )
    holder = None
    for parts in (root.parts, root.absolute().parts):
        if STATE in parts:
            at = len(parts) - 1 - parts[::-1].index(STATE)
            holder = Path(*parts[:at]) if at else Path(".")
            break
    else:
        if (root / "manifest.json").is_file() and (root / "chunks.jsonl").is_file():
            holder = root.absolute().parent  # an index's own files, whatever its folder is called
    if holder is None:
        return None
    return FolderNotIndexed(
        f"{root} is inside the index ragnaroq keeps for a folder; give that folder instead: "
        f"{shell_quote(holder)}"
    )


def _why(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "not what ragnaroq index writes"  # its own message is many lines
    if isinstance(error, OSError):
        return error.strerror or type(error).__name__
    return str(error)


def _cut(text: str, room: int) -> str:
    """`text`, longer than `room`, cut to fit in it with a note of how many characters are left out; just
    the note when not even that fits."""
    kept = text[: max(0, room - len(CUT.format(len(text))) - 1)].rstrip()
    note = CUT.format(len(text) - len(kept))
    return f"{kept} {note}" if kept else note


@dataclass
class DocumentPage:
    path: str
    lines: list[tuple[str, str, str, str]]  # (line id, text, cite, status)
    next_line: int | None  # the `from_line` of the next page; None after the last line


def _chunks(root: Path, state_dir: Path | None, data: bytes) -> list[dict]:
    """The chunks of `data`, the bytes of the folder's `chunks.jsonl`."""
    chunks = []
    try:
        for number, row in rows(data):
            if not (
                isinstance(row, dict)
                and isinstance(row.get("id"), str)
                and isinstance(row.get("metadata"), dict)
            ):
                raise ValueError(f"line {number}: not a chunk")
            chunks.append(row)
    except ValueError as error:
        raise _unreadable(root, state_dir, "chunks.jsonl", error) from None
    return chunks


def _documents(root: Path, state_dir: Path | None, data: bytes) -> list[dict]:
    """The documents of `data`, the bytes of the folder's `metadata.json`."""
    try:
        master = FolderMetadata.model_validate_json(data)
    except ValueError as error:
        raise _unreadable(root, state_dir, "metadata.json", error) from None
    return [document.model_dump(mode="json") for document in master.documents]


_LISTED = {"path", "title", "kind", "issuers", "parties", "dates"}


def _listing(document: dict) -> dict:
    """What a list of the documents says of one of them. The values of its names and dates come once each, in
    order; a value that could not be written is left out."""

    def values(grounded: list[dict]) -> list[str]:
        found = (item["value"] for item in grounded)
        return list(dict.fromkeys(value for value in found if isinstance(value, str) and value))

    return {
        "path": document["path"],
        "title": document["title"]["text"],
        "kind": document["kind"]["value"],
        "issuer": values(document["issuers"]),
        "parties": values(document["parties"]),
        "dates": values(document["dates"]),
    }


class _InMemory:
    """What `keyword.Stored` answers from the disk, answered from the chunks and the BM25 of a served folder."""

    def __init__(self, served: "ServedFolder") -> None:
        self._served = served

    def allowed(self, filters: Filters) -> list[int]:
        return [
            place for place, chunk in enumerate(self._served.chunks) if filters.matches(chunk["metadata"])
        ]

    def top(self, query: str, k: int, allowed: Sequence[int] | None = None) -> list[tuple[int, float]]:
        return self._served.bm25.top(query, k, allowed)

    def walk(self, query: str, allowed: Sequence[int] | None = None) -> Iterator[tuple[int, float]]:
        return self._served.bm25.walk(query, allowed)

    def row(self, place: int) -> dict:
        return self._served.chunks[place]

    def place_of(self, chunk_id: str) -> int | None:
        return self._served.by_id.get(chunk_id)

    def near(self, place: int, key: str) -> list[int]:
        wanted = self._served.chunks[place]["metadata"][key]
        return [
            other
            for other, chunk in enumerate(self._served.chunks)
            if other != place
            and chunk["metadata"][key] == wanted
            and chunk["metadata"]["status"] != "blocked"
        ]

    def same(self, place: int) -> dict[int, Place]:
        return self._served._alike[keyword.says(self._served.chunks[place])]

    def counts(self) -> Counter[tuple[str, str]]:
        return Counter(
            (chunk["metadata"]["path"], chunk["metadata"]["status"]) for chunk in self._served.chunks
        )

    def ids(self) -> list[str]:
        return [chunk["id"] for chunk in self._served.chunks]

    def text_sha(self) -> list[str]:
        from .index import text_sha256

        return [text_sha256(chunk["embedding_text"]) for chunk in self._served.chunks]


class ServedFolder:
    """An indexed folder as it was when it was opened; `stamp` is the SHA-256 of the bytes of its
    `manifest.json`. A chunk is named by its place in `chunks.jsonl`, from 0.

    `allowed`, `top`, `walk`, `row`, `place_of`, `near`, `same` and `counts` answer from the keyword index on
    disk while there is one (`on_disk`), else from `chunks`, all the rows of `chunks.jsonl` in file order.
    Whoever asks for `chunks`, `by_id` (the place of each chunk id) or `bm25` has them all read, and the folder
    answers from them from then on. `documents` are the documents of the folder's `metadata.json`, `listed` is
    what a list says of them, and `vector_index` gives the vectors of an embedding model's index. `state` is the
    folder that holds the index: `state_dir`, or when that is None the `.ragnaroq` of the folder `root`. `behind`
    is None, or why the last `fresh` kept this load although the folder has changed: one line, which `search`
    puts in its note. It is None too while a run may be writing."""

    behind: str | None = None

    def __init__(
        self,
        root: Path,
        stamp: str,
        manifest: Manifest,
        stored: Stored | None = None,
        metadata: Held | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self.root, self.state_dir, self.state = root, state_dir, state_of(root, state_dir)
        self.stamp = stamp
        self._file_ids = {
            entry.path: entry.file_id for entry in manifest.files if entry.status in ("ok", "review")
        }
        self._vectors: dict[str, tuple] = {}  # each key's index, with what its index.json was when read
        self._stored, self._metadata = stored, metadata

    def __reduce__(self):
        """A copy, such as `multiprocessing` makes for another process, opens the folder itself."""
        return type(self).open, (self.root, self.state_dir)

    @classmethod
    def open(cls, root: Path | str, state_dir: Path | str | None = None) -> "ServedFolder":
        """Open the folder's index: the one in `state_dir`, where `index` was given one. One that is missing,
        written by another version, unreadable, half-written or of another folder raises FolderNotIndexed."""
        return cls.with_manifest(root, state_dir)[0]

    @classmethod
    def with_manifest(
        cls, root: Path | str, state_dir: Path | str | None = None
    ) -> "tuple[ServedFolder, Manifest]":
        """The same, with the manifest that was read."""
        root = Path(root)
        state, state_dir = state_of(root, state_dir), None if state_dir is None else Path(state_dir)
        if state_dir is not None and (other := other_folder(state, root)):
            raise FolderNotIndexed(f"{root}: {state_dir} is the index of {other}, not of this folder")
        try:
            data = (state / "manifest.json").read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            missing = _not_indexed(root, f"no {_named(state_dir, 'manifest.json')}", state_dir)
            raise _not_a_folder(root) or missing from None
        except OSError as error:
            raise _unreadable(root, state_dir, "manifest.json", error) from None
        try:
            manifest = Manifest.model_validate_json(data)
        except ValueError as error:
            later = _of_a_later_version(root, state_dir, data)
            raise later or _unreadable(root, state_dir, "manifest.json", error) from None
        if manifest.schema_version != MANIFEST_VERSION:
            reason = f"the index has schema {manifest.schema_version}, not {MANIFEST_VERSION}"
            raise _of_a_later_version(root, state_dir, data) or _not_indexed(root, reason, state_dir)
        stamp = hashlib.sha256(data).hexdigest()
        ids = [chunk_id for entry in manifest.files for chunk_id in entry.chunk_ids]
        stored = open_stored(state, ids)
        if stored is not None:
            try:
                held = Held(state / "metadata.json")
            except OSError as error:
                raise _unreadable(root, state_dir, "metadata.json", error) from None
            return cls(root, stamp, manifest, stored, held, state_dir), manifest
        served = cls(root, stamp, manifest, state_dir=state_dir)
        try:
            served.chunks = _chunks(root, state_dir, (state / "chunks.jsonl").read_bytes())
        except OSError as error:
            raise _unreadable(root, state_dir, "chunks.jsonl", error) from None
        if [chunk["id"] for chunk in served.chunks] != ids:
            chunks = _named(state_dir, "chunks.jsonl")
            reason = f"{chunks} does not match manifest.json (an index run may be under way)"
            raise _BetweenFiles(str(_not_indexed(root, reason, state_dir)))
        try:
            served.documents = _documents(root, state_dir, (state / "metadata.json").read_bytes())
        except OSError as error:
            raise _unreadable(root, state_dir, "metadata.json", error) from None
        return served, manifest

    def fresh(self) -> "ServedFolder":
        """This folder while its `manifest.json` is unchanged and nothing was written into the files it holds;
        else the new load, or this folder while that fails, with why in `behind`, unless a run may be writing."""
        again, behind = self, None
        try:
            now = hashlib.sha256((self.state / "manifest.json").read_bytes()).hexdigest()
        except OSError:
            now = None  # `open` says why
        if now != self.stamp or not all(file.whole() for file in (self._stored, self._metadata) if file):
            try:
                again = self.open(self.root, self.state_dir)
            except _BetweenFiles:
                pass  # nothing is wrong with the folder, and nothing is there to do
            except (OSError, FolderNotIndexed) as error:
                behind = f"{BEHIND}: {error}"
        self.behind = behind
        return again

    @property
    def on_disk(self) -> bool:
        """Whether it answers from the keyword index on disk, not from all the chunks in memory."""
        return self._stored is not None and "chunks" not in vars(self)

    def _ask(self, question: "Callable[[Stored | _InMemory], Answer]") -> Answer:
        if self.on_disk:
            with contextlib.suppress(Damaged):
                return question(self._stored)
        return question(_InMemory(self))

    def allowed(self, filters: Filters) -> list[int]:
        """The places of the chunks that `filters` lets through, in order."""
        if type(filters).matches is not Filters.matches:  # a test of the caller's own looks at each chunk
            return _InMemory(self).allowed(filters)
        return self._ask(lambda index: index.allowed(filters))

    def top(self, query: str, k: int, allowed: Sequence[int] | None = None) -> list[tuple[int, float]]:
        """The `k` chunks of `allowed` (all when None) that rank best by BM25 over each `embedding_text`, as
        `BM25.top` gives them: (place, score)."""
        return self._ask(lambda index: index.top(query, k, allowed))

    def walk(self, query: str, allowed: Sequence[int] | None = None) -> Iterator[tuple[int, float]]:
        """What `top` gives with no limit, put in order only as far as it is read."""
        return self._ask(lambda index: index.walk(query, allowed))

    def row(self, place: int) -> dict:
        """The chunk at `place`."""
        return self._ask(lambda index: index.row(place))

    def place_of(self, chunk_id: str) -> int | None:
        """The place of the chunk with this id, None when there is none."""
        return self._ask(lambda index: index.place_of(chunk_id))

    def near(self, place: int, key: str) -> list[int]:
        """The places of the other chunks with the `key` (`parent_id` or `path`) of the one at `place`, blocked
        ones left out, in order."""
        return self._ask(lambda index: index.near(place, key))

    def same(self, place: int) -> dict[int, Place]:
        """The chunks with the text of the one at `place` under the same headings, itself and blocked ones among
        them, by their places, in order."""
        return self._ask(lambda index: index.same(place))

    def counts(self) -> Counter[tuple[str, str]]:
        """How many chunks each path has with each status, by (path, status)."""
        return self._ask(lambda index: index.counts())

    @cached_property
    def ids(self) -> list[str]:
        """The id of each chunk, in file order."""
        return self._ask(lambda index: index.ids())

    @cached_property
    def text_sha(self) -> list[str]:
        """The SHA-256 of each chunk's `embedding_text`, in file order, as a vector index records the text of
        each row: made on the first search that reads vectors, then kept with this load."""
        return self._ask(lambda index: index.text_sha())

    @cached_property
    def chunks(self) -> list[dict]:
        """The rows of `chunks.jsonl`, in file order."""
        with keyword.ASKING:  # threads that need them at once read them once
            if "chunks" not in vars(self):
                try:
                    data = self._stored.read()
                except Damaged:
                    raise self._changed("chunks.jsonl") from None
                vars(self)["chunks"] = _chunks(self.root, self.state_dir, data)
            return vars(self)["chunks"]

    def _changed(self, name: str) -> FolderNotIndexed:
        reason = f"{_named(self.state_dir, name)} changed while it was in use"
        return _not_indexed(self.root, reason, self.state_dir)

    @cached_property
    def by_id(self) -> dict[str, int]:
        return {chunk["id"]: place for place, chunk in enumerate(self.chunks)}

    @cached_property
    def _alike(self) -> dict[tuple[str, str], dict[int, Place]]:
        """What `same` gives, by what the chunks say."""
        alike: dict[tuple[str, str], dict[int, Place]] = {}
        for place, chunk in enumerate(self.chunks):
            metadata = chunk["metadata"]
            found = Place(chunk["id"], metadata["cite"], metadata["status"], metadata["path"])
            alike.setdefault(keyword.says(chunk), {})[place] = found
        return alike

    @cached_property
    def bm25(self) -> BM25:
        """BM25 over the chunks' `embedding_text`, in file order: made on the first search from memory, then kept
        with this load."""
        return BM25([chunk["embedding_text"] for chunk in self.chunks])

    @cached_property
    def documents(self) -> list[dict]:
        """The documents of the folder's `metadata.json`, read when they are first asked for."""
        try:
            data = self._metadata.read()
        except ValueError:
            raise self._changed("metadata.json") from None
        except OSError as error:
            raise _unreadable(self.root, self.state_dir, "metadata.json", error) from None
        return _documents(self.root, self.state_dir, data)

    @cached_property
    def listed(self) -> list[dict]:
        """The path, title, kind, issuer, parties and dates of each document, in path order: what `documents` says
        of it that a list shows. It is read one document at a time, so it takes little memory in a folder of many."""
        if "documents" not in vars(self):
            try:
                found = []
                for data in documents_in(self._metadata.parts()):
                    document = DocumentMetadata.model_validate_json(data)
                    found.append(_listing(document.model_dump(mode="json", include=_LISTED)))
                if self._metadata.whole():
                    return found
            except (OSError, ValueError):
                pass  # damaged, or written anew by another tool: `documents` reads it whole, or says what is wrong
        return [_listing(document) for document in self.documents]

    def vector_index(self, key: str) -> "VectorIndex | None":
        """The vector index of the embedding model `key` in the folder, None when there is none (see
        `load_index`). It is read on the first call and kept, and read again when its `index.json` is no
        longer the file it was, as after an update. A missing numpy raises EngineUnavailable."""
        from .index import INDEX, load_index

        try:
            found = os.stat(self.state / INDEX / key / "index.json")
            seen = (found.st_dev, found.st_ino, found.st_mtime_ns, found.st_size)
        except (OSError, ValueError):
            seen = None
        kept = self._vectors.get(key)
        if kept is None or kept[0] != seen:
            # Looked at before it is read: an update that lands between the two is read again next time.
            index = None if seen is None else load_index(self.root, key, state_dir=self.state_dir)
            kept = self._vectors[key] = (seen, index)
        return kept[1]

    def document_page(self, path: str, from_line: int = 0, max_chars: int = 20_000) -> DocumentPage:
        """The document's lines from `from_line` (0 is the first) while they fit in `max_chars`. Each line is
        (line id, text, cite, status), cited as a chunk of that line alone is, with its own status. The
        lines are those its chunks draw on: accepted or flagged, not excluded, not blank.

        A page counts as it is served, as JSON before escapes: each line's four values and LINE_CHARS around
        them, and the path, PAGE_CHARS and room for any next line number around the lines. A page holds at
        least one line: a line longer than the page comes alone, its text cut to fit and ended by a note of
        what is left out, and the next page starts after it. A path that is not a document of the folder
        raises ValueError."""
        if from_line < 0 or max_chars < 1:
            raise ValueError(
                f"from_line must be 0 or more and max_chars 1 or more, not {from_line}, {max_chars}"
            )
        file_id = self._file_ids.get(path)
        if file_id is None:
            raise ValueError(f"{path!r} is not a document of this folder")
        try:
            data = (self.state / "files" / file_id / "document.json").read_bytes()
            document = Document.model_validate_json(data)
        except (OSError, ValueError) as error:
            name = f"files/{file_id}/document.json ({path})"
            raise _unreadable(self.root, self.state_dir, name, error) from None
        lines = [
            line
            for line in document.lines()
            if line.status in SHOWN and not line.excluded and line.text.strip()
        ]
        page: list[tuple[str, str, str, str]] = []
        used = len(path) + PAGE_CHARS + len(str(len(lines)))  # next_line is null or below len(lines)
        for number in range(from_line, len(lines)):
            line, text, cited = lines[number], lines[number].text.strip(), citation([lines[number]])
            cite = f"{path}, {cited}" if cited else path
            size = len(line.id) + len(cite) + len(line.status) + LINE_CHARS
            if used + size + len(text) > max_chars:
                if page:
                    return DocumentPage(path, page, number)
                text = _cut(text, max_chars - used - size)
            page.append((line.id, text, cite, line.status))
            used += size + len(text)
        return DocumentPage(path, page, None)
