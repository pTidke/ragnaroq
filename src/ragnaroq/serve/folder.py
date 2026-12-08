"""A read-only view of an indexed folder: what `ragnaroq index` wrote under `.ragnaroq/`, loaded once
for search and for the server.

Nothing here writes. `ServedFolder.open` reads `manifest.json` first, then `chunks.jsonl` and
`metadata.json`, and takes them only when the chunks are the ones the manifest lists, so one load never
holds two runs. A run writes `manifest.json` last: `fresh` loads again when it changed, and keeps the last
load while the new one fails, as it does while a run is writing."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from ..export.citing import citation
from ..folder import MANIFEST_VERSION, STATE, Manifest
from ..jsonl import read_rows
from ..model import Document
from ..semantic.folder import FolderMetadata

SHOWN = ("accepted", "flagged")  # the lines a document page shows: those the chunks hold


class FolderNotIndexed(Exception):
    """The folder has no index this version can serve. The message is one line, ending with the command
    that makes one."""


def _not_indexed(root: Path, reason: str) -> FolderNotIndexed:
    return FolderNotIndexed(f"{root}: {' '.join(reason.split())}; run: ragnaroq index {root}")


def _why(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "not what ragnaroq index writes"  # its own message is many lines
    if isinstance(error, OSError):
        return error.strerror or type(error).__name__
    return str(error)


@dataclass
class DocumentPage:
    path: str
    lines: list[tuple[str, str, str]]  # (line id, text, cite)
    next_line: int | None  # the `from_line` of the next page; None after the last line


class ServedFolder:
    """`chunks` are the rows of `chunks.jsonl` in file order, `by_id` the place of each chunk id in them,
    `documents` the documents of the folder's `metadata.json`, and `stamp` the SHA-256 of the bytes of
    the `manifest.json` they were loaded with."""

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

    @classmethod
    def open(cls, root: Path | str) -> "ServedFolder":
        """Load the folder's index. One that is missing, written by another version, unreadable or
        half-written raises FolderNotIndexed."""
        root = Path(root)
        state = root / STATE
        try:
            data = (state / "manifest.json").read_bytes()
        except FileNotFoundError:
            raise _not_indexed(root, f"no {STATE}/manifest.json") from None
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

    def document_page(self, path: str, from_line: int = 0, max_chars: int = 20_000) -> DocumentPage:
        """The document's lines from `from_line` (0 is the first) while their text fits in `max_chars`; a
        page holds at least one line, so a longer line comes whole, alone. Each line is (line id, text,
        cite), cited as a chunk of that line alone is. The lines are those its chunks draw on: accepted or
        flagged, not excluded, not blank. A path that is not a document of the folder raises ValueError."""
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
        page: list[tuple[str, str, str]] = []
        used = 0
        for number in range(from_line, len(lines)):
            line, text = lines[number], lines[number].text.strip()
            if page and used + len(text) > max_chars:
                return DocumentPage(path, page, number)
            cited = citation([line])
            page.append((line.id, text, f"{path}, {cited}" if cited else path))
            used += len(text)
        return DocumentPage(path, page, None)
