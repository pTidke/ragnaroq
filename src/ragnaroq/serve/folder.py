"""A read-only view of an indexed folder: what `ragnaroq index` wrote under `.ragnaroq/`, loaded once
for search and for the server.

Nothing here writes. `ServedFolder.open` reads `manifest.json` first, then `chunks.jsonl` and
`metadata.json`, and takes them only when the chunks are the ones the manifest lists, so one load never
holds two runs. A run writes `manifest.json` last: `fresh` loads again when it changed, and keeps the last
load while the new one fails, as it does while a run is writing. A vector index beside the chunks
(`.ragnaroq/index/`, see `index.py`) is read by the first search that asks for it, and read again whenever
an update has swapped in a new one, which leaves `manifest.json` as it was."""

import hashlib
import os
import shlex
import stat
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from ..chunkeval.bm25 import BM25
from ..export.citing import citation
from ..folder import MANIFEST_VERSION, STATE, Manifest
from ..jsonl import read_rows
from ..model import Document
from ..semantic.folder import FolderMetadata

if TYPE_CHECKING:
    from .index import VectorIndex

SHOWN = ("accepted", "flagged")  # the lines a document page shows: those the chunks hold
LINE_CHARS = len('{"id": "", "cite": "", "text": "", "status": ""}, ')  # a served line beside its values
PAGE_CHARS = len('{"path": "", "lines": [], "next_line": null}')  # a served page beside its path and lines
CUT = "[cut: {:,} more characters]"  # ends the text of a line longer than its page


class FolderNotIndexed(Exception):
    """The folder has no index this version can serve. The message is one line: for a folder, it ends with
    the command that makes one; for a path that is not a folder of documents (missing, a file, or inside an
    index), it says what to give instead."""


def shell_quote(value: str | os.PathLike) -> str:
    """`value` as one argument of a command typed in this system's shell: quoted where it needs to be, so a
    folder named "My Drive" stays one argument."""
    text = os.fspath(value)
    if os.name == "nt":
        import subprocess

        return subprocess.list2cmdline([text])
    return shlex.quote(text)


def index_command(root: str | os.PathLike, *flags: str) -> str:
    """`ragnaroq index` on the folder `root` with `flags` (each quoted already where it needs to be), as one
    line to type."""
    return " ".join(["ragnaroq index", shell_quote(root), *flags])


def _not_indexed(root: Path, reason: str) -> FolderNotIndexed:
    return FolderNotIndexed(f"{root}: {' '.join(reason.split())}; run: {index_command(root)}")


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


class ServedFolder:
    """`chunks` are the rows of `chunks.jsonl` in file order, `by_id` the place of each chunk id in them,
    `documents` the documents of the folder's `metadata.json`, and `stamp` the SHA-256 of the bytes of
    the `manifest.json` they were loaded with. `bm25` ranks the chunks, and `vector_index` gives the vectors
    of an embedding model's index beside them."""

    def __init__(
        self, root: Path, stamp: str, manifest: Manifest, chunks: list[dict], documents: list[dict]
    ) -> None:
        self.root = root
        self.stamp = stamp
        self.chunks = chunks
        self.by_id = {chunk["id"]: place for place, chunk in enumerate(chunks)}
        self.documents = documents
        self._file_ids = {
            entry.path: entry.file_id for entry in manifest.files if entry.status in ("ok", "review")
        }
        self._vectors: dict[str, tuple] = {}  # each key's index, with what its index.json was when read

    @classmethod
    def open(cls, root: Path | str) -> "ServedFolder":
        """Load the folder's index. One that is missing, written by another version, unreadable or
        half-written raises FolderNotIndexed."""
        root = Path(root)
        state = root / STATE
        try:
            data = (state / "manifest.json").read_bytes()
        except FileNotFoundError:
            raise _not_a_folder(root) or _not_indexed(root, f"no {STATE}/manifest.json") from None
        except NotADirectoryError:
            raise _not_a_folder(root) or _not_indexed(root, f"no {STATE}/manifest.json") from None
        except OSError as error:
            raise _not_indexed(root, f"{STATE}/manifest.json cannot be read ({_why(error)})") from None
        try:
            manifest = Manifest.model_validate_json(data)
        except ValueError as error:
            raise _not_indexed(root, f"{STATE}/manifest.json cannot be read ({_why(error)})") from None
        if manifest.schema_version != MANIFEST_VERSION:
            raise _not_indexed(
                root, f"the index has schema {manifest.schema_version}, not {MANIFEST_VERSION}"
            )
        chunks = []
        try:
            for number, row in read_rows(state / "chunks.jsonl"):
                if not (
                    isinstance(row, dict)
                    and isinstance(row.get("id"), str)
                    and isinstance(row.get("metadata"), dict)
                ):
                    raise ValueError(f"line {number}: not a chunk")
                chunks.append(row)
        except (OSError, ValueError) as error:
            raise _not_indexed(root, f"{STATE}/chunks.jsonl cannot be read ({_why(error)})") from None
        if [chunk["id"] for chunk in chunks] != [i for entry in manifest.files for i in entry.chunk_ids]:
            raise _not_indexed(
                root, f"{STATE}/chunks.jsonl does not match manifest.json (an index run may be under way)"
            )
        try:
            master = FolderMetadata.model_validate_json((state / "metadata.json").read_bytes())
        except (OSError, ValueError) as error:
            raise _not_indexed(root, f"{STATE}/metadata.json cannot be read ({_why(error)})") from None
        documents = [document.model_dump(mode="json") for document in master.documents]
        return cls(root, hashlib.sha256(data).hexdigest(), manifest, chunks, documents)

    def fresh(self) -> "ServedFolder":
        """This folder while its `manifest.json` is unchanged or a new load fails, else the new load."""
        try:
            if hashlib.sha256((self.root / STATE / "manifest.json").read_bytes()).hexdigest() == self.stamp:
                return self
            return self.open(self.root)
        except (OSError, FolderNotIndexed):
            return self

    @cached_property
    def bm25(self) -> BM25:
        """BM25 over the chunks' `embedding_text`, in file order: made on the first search, then kept with
        this load."""
        return BM25([chunk["embedding_text"] for chunk in self.chunks])

    @cached_property
    def text_sha(self) -> list[str]:
        """The SHA-256 of each chunk's `embedding_text`, in file order, as a vector index records the text of
        each row: made on the first search that reads vectors, then kept with this load."""
        from .index import text_sha256

        return [text_sha256(chunk["embedding_text"]) for chunk in self.chunks]

    def vector_index(self, key: str) -> "VectorIndex | None":
        """The vector index of the embedding model `key` in the folder, None when there is none (see
        `load_index`). It is read on the first call and kept, and read again when its `index.json` is no
        longer the file it was, as after an update. A missing numpy raises EngineUnavailable."""
        from .index import INDEX, load_index

        try:
            found = os.stat(self.root / STATE / INDEX / key / "index.json")
            seen = (found.st_dev, found.st_ino, found.st_mtime_ns, found.st_size)
        except (OSError, ValueError):
            seen = None
        kept = self._vectors.get(key)
        if kept is None or kept[0] != seen:
            # Looked at before it is read: an update that lands between the two is read again next time.
            kept = self._vectors[key] = (seen, None if seen is None else load_index(self.root, key))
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
            data = (self.root / STATE / "files" / file_id / "document.json").read_bytes()
            document = Document.model_validate_json(data)
        except (OSError, ValueError) as error:
            raise _not_indexed(
                self.root, f"{STATE}/files/{file_id}/document.json ({path}) cannot be read ({_why(error)})"
            ) from None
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
