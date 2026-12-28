"""What a run writes for the whole folder, from the outputs of its files: `chunks.jsonl` with its keyword index,
what changed since the last run, the metadata and the chunking plan."""

import contextlib
import errno
import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

from pydantic import ConfigDict, Field, TypeAdapter

from .. import keyword
from ..export.chunks import NAME_KEYS
from ..model import Model
from ..semantic.folder import (
    CatalogueEntry,
    PlanEntry,
    brief,
    folder_metadata,
    master_json,
    plan_entries,
    plan_markdown,
)
from ..semantic.groups import Groups
from ..semantic.model import DocumentMetadata, Grounded
from .files import _moves, _walk_order
from .state import (
    FileEntry,
    Manifest,
    _differs,
    _existing_dir,
    _kept,
    _load_metadata,
    _one_reading,
    _open_dir,
    _open_file,
    _present,
    _read_at,
    _remove_at,
    _State,
    _write_file,
    _write_part,
)


class Move(Model):
    """A file whose bytes are at another path than in the last run, and not at the old one any more. `chunks` has a
    pair for each chunk that says the same as before, its old id and its new one: `text`, `embedding_text` and
    `anchors` are the same, so its vector is."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    chunks: list[tuple[str, str]] = []


class Changes(Model):
    """What differs from the last run. A vector database upserts `chunks_added` and
    `chunks_changed` (ids that stay, in files whose content or verdict changed), and deletes
    `chunks_removed`. On a `reset` there was no usable last run: keep only what is in
    chunks.jsonl. The file ids and chunk ids of a file in `moved` are in the other lists too, so a database that
    does not know of moves is right: it only embeds again what it could have kept.

    The lists lead from the chunks of the last run (`before`, the SHA-256 of its chunks.jsonl) to those of this one
    (`after`). So a database that keeps the `after` it applied last sees whether it missed a run: then `before` is
    not that, and it must do as on a `reset`. `run` says how many. It is no proof by itself: it starts again when
    this file is lost, and goes back with an index that is restored from a copy."""

    run: int = 0  # 1 for the first run, and one more for each run that came to write this file
    before: str = ""  # "" when it is not known: on a `reset`, and after a run of 0.7.2 or older
    after: str = ""
    added: list[str] = []  # file ids
    changed: list[str] = []
    removed: list[str] = []
    chunks_added: list[str] = []
    chunks_changed: list[str] = []
    chunks_removed: list[str] = []
    moved: list[Move] = []
    reset: bool = False


def _rows(chunks: bytes) -> list[dict]:
    """The chunks of a `chunks.jsonl` without the names they carry, which are given to them after a reading."""
    rows = [json.loads(line) for line in chunks.split(b"\n") if line]
    for row in rows:
        for key in NAME_KEYS:
            row["metadata"].pop(key, None)
    return rows


def _says_otherwise(held: _State, was: FileEntry, now: FileEntry, out: Path) -> bool:
    """Whether the chunks in `out` say something else than those of the last run (`was`), although they have the
    same ids and are made from the same bytes and settings. Another try that read a page does that. When the
    last run's chunks are not there any more, a file that was read otherwise counts as changed."""
    folder = _existing_dir(was.file_id, held.files)
    if folder is not None:
        try:
            stored = FileEntry.model_validate_json(_read_at("entry.json", folder, 1 << 26))
            if _one_reading(was, stored):  # else a run that was interrupted put it there
                return _rows(_read_at("chunks.jsonl", folder)) != _rows((out / "chunks.jsonl").read_bytes())
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        finally:
            os.close(folder)
    return bool(now.chunk_ids) and not _one_reading(was, now)


def compare(
    old: Manifest | None,
    new: Manifest,
    leftover: set[str] = frozenset(),
    relabelled: set[str] = frozenset(),
    altered: set[str] = frozenset(),
) -> Changes:
    """What differs. Without a last manifest everything is added, and `leftover` (ids found in
    the folders of an earlier run) that are not in the new set are the chunks removed. `relabelled`
    holds the chunks whose `issuer` or `parties` differ from the last run's: they are in
    `chunks_changed` unless they are new, though their file's content did not change. `altered` holds the
    ids of the files whose chunks say something else though none of this differs."""
    before, after = _present(old), _present(new)

    def differs(key: str) -> bool:
        return key in altered or _differs(before[key], after[key])

    changed = [key for key in after if key in before and differs(key)]
    old_ids = {c for e in before.values() for c in e.chunk_ids} if old else set(leftover)
    new_ids = {c for e in after.values() for c in e.chunk_ids}
    kept = {c for key in changed for c in set(before[key].chunk_ids) & set(after[key].chunk_ids)}
    chunks_added = sorted(new_ids if old is None else new_ids - old_ids)
    return Changes(
        added=[key for key in after if key not in before],
        changed=changed,
        removed=[key for key in before if key not in after],
        chunks_added=chunks_added,
        chunks_changed=sorted((kept | set(relabelled)) - set(chunks_added)),
        chunks_removed=sorted(old_ids - new_ids),
        reset=old is None,
    )


def _moved(held: _State, before: dict[str, FileEntry], entries: list[FileEntry]) -> list[Move]:
    """The files that are at another path than in the last run (`before`), however this run came to what it has of
    them, and which of their chunks say the same. The last output of each is still there: `_sweep` comes later."""
    was = {entry.path: entry for entry in before.values()}
    now = {entry.path: entry for entry in entries if entry.status != "skipped" and entry.sha256}
    moves = _moves(before.values(), {path: entry.sha256 for path, entry in now.items()})
    return [
        Move(from_=old, to=new, chunks=_same_chunks(held, was[old], now[new]))
        for new, old in sorted(moves.items())
    ]


def _same_chunks(held: _State, was: FileEntry, now: FileEntry) -> list[tuple[str, str]]:
    """The ids of the chunks of two outputs of the same bytes that say the same, in pairs, in the order of `now`. Of
    several chunks that say the same, the first is taken for the first. Nothing when one of the two is not there
    any more, which costs no more than to embed them again."""

    def said(entry: FileEntry) -> list[tuple[str, str]]:
        data = _kept(held, entry.file_id, "chunks.jsonl", 1 << 30, entry.sha256) or b""
        rows = [json.loads(line) for line in data.split(b"\n") if line]
        ids = set(entry.chunk_ids)  # a killed run may have cut it in another way than the last run
        return [
            (json.dumps([row["text"], row["embedding_text"], row["anchors"]], sort_keys=True), row["id"])
            for row in rows
            if row["id"] in ids
        ]

    try:
        last: dict[str, list[str]] = {}
        for text, chunk_id in reversed(said(was)):
            last.setdefault(text, []).append(chunk_id)
        return [(last[text].pop(), chunk_id) for text, chunk_id in said(now) if last.get(text)]
    except (ValueError, KeyError, TypeError, RecursionError):
        return []


def _mark_copies(entries: list[FileEntry], before: dict[str, FileEntry]) -> None:
    """Record of each file that has the bytes and the format of another which of them is the first (`duplicate_of`).
    The first stays the first as long as it is there, so nothing that is stored of it has to change when a copy
    comes; else it is the one that the walk comes to first."""

    def later(entry: FileEntry) -> tuple:
        last = before.get(entry.file_id)
        first = last is not None and last.sha256 == entry.sha256 and not last.duplicate_of
        return not first, _walk_order(entry.path)

    alike: dict[tuple[str, str], list[FileEntry]] = {}
    for entry in entries:
        entry.duplicate_of = ""
        if entry.status in ("ok", "review"):
            alike.setdefault((entry.sha256, entry.format), []).append(entry)
    for same in alike.values():
        first = min(same, key=later)
        for entry in same:
            if entry is not first:
                entry.duplicate_of = first.path


class _Hashed:
    """What is written to `handle`, with its SHA-256."""

    def __init__(self, handle):
        self._handle = handle
        self.sha256 = hashlib.sha256()

    def write(self, data: bytes) -> int:
        self.sha256.update(data)
        return self._handle.write(data)


def _last_number(held: _State) -> int:
    """The number in the folder's `changes.json`; 0 without one. It is not kept in the manifest: a run that changes
    nothing leaves that as it is, and a run that was killed after it wrote its lists has used up its number."""
    try:
        return Changes.model_validate_json(_read_at("changes.json", held.state)).run
    except (OSError, ValueError):
        return 0


def _write_chunks(held: _State, entries: list[FileEntry], notes: list[str]) -> str:
    """Write the folder's `chunks.jsonl`, and bring its keyword index up to date. Returns the SHA-256 of the chunks.

    The index is made while the chunks are still a part file. From when they are in place until the manifest is,
    the folder cannot be opened, and making the index of many chunks takes seconds."""
    copy, part, sha256 = _copy_chunks(held, entries), None, ""

    def write_to(handle) -> None:
        nonlocal part, sha256
        hashed = _Hashed(handle)
        copy(hashed)
        handle.flush()
        sha256 = hashed.sha256.hexdigest()
        with _no_index_is_a_note(notes):
            part = _index_words(held, "chunks.jsonl.part", sha256)

    _write_file(held, "chunks.jsonl", write_to)
    if part is not None:
        with _no_index_is_a_note(notes):
            folder = _open_dir(keyword.INDEX, held.state)
            try:
                os.replace(part, keyword.NAME, src_dir_fd=held.tmp, dst_dir_fd=folder)
            finally:
                os.close(folder)
    return sha256


@contextlib.contextmanager
def _no_index_is_a_note(notes: list[str]) -> Iterator[None]:
    """A search does without the keyword index, so the run goes on when it cannot be written."""
    try:
        yield
    except Exception as error:
        why = (error.strerror if isinstance(error, OSError) else str(error)) or type(error).__name__
        notes.append(
            f"The keyword index could not be written ({why}), so each search reads every chunk. "
            "The next run tries again."
        )


def _index_words(held: _State, chunks: str, chunks_sha256: str) -> str | None:
    """The name in `tmp/` of a keyword index made of the file `chunks` there, which has this SHA-256; None when
    the folder's index is of these chunks already. SQLite works by path, so the index is made in a private folder
    and copied in."""
    if _has_index_of(held, chunks_sha256):
        return None
    with tempfile.TemporaryDirectory(prefix="ragnaroq-") as made:
        target = Path(made) / keyword.NAME
        with os.fdopen(_open_file(chunks, held.tmp), "rb") as source:
            keyword.write(source, target)
        with open(target, "rb") as source:
            return _write_part(held, keyword.NAME, lambda handle: shutil.copyfileobj(source, handle))


def _has_index_of(held: _State, chunks_sha256: str) -> bool:
    """Whether the folder's keyword index is of the `chunks.jsonl` with this SHA-256. Anything but a plain file in
    its place is removed."""
    folder = _open_dir(keyword.INDEX, held.state)
    try:
        fd = _open_file(keyword.NAME, folder)
    except FileNotFoundError:
        return False
    except OSError:
        _remove_at(keyword.NAME, folder)
        return False
    else:
        try:
            return keyword.is_of(Path(f"/dev/fd/{fd}"), chunks_sha256)
        finally:
            os.close(fd)
    finally:
        os.close(folder)


def _copy_chunks(held: _State, entries: list[FileEntry]):
    def write_to(handle) -> None:
        for entry in entries:
            if not entry.chunk_ids:
                continue
            folder = _existing_dir(entry.file_id, held.files)
            if folder is None:
                raise OSError(errno.ENOENT, f"the output of {entry.path} is gone")
            try:
                with os.fdopen(_open_file("chunks.jsonl", folder, single=True), "rb") as source:
                    shutil.copyfileobj(source, handle)
            finally:
                os.close(folder)

    return write_to


class _Outputs:
    """The metadata and the file mentions of the ok and review files whose metadata can be read, by file id. A run
    has those of every file in the end, and with 20,000 files it took 6.4 GiB of memory for them. So of each only its
    `brief` is kept, and `whole` reads the rest again from the file's own `metadata.json`, which a run that changes them
    writes first."""

    def __init__(self, held: _State) -> None:
        self._held = held
        self._kept: dict[str, tuple[DocumentMetadata, list[Grounded]]] = {}

    def __contains__(self, file_id: str) -> bool:
        return file_id in self._kept

    def keep(self, file_id: str, meta: DocumentMetadata, mentions: list[Grounded]) -> None:
        self._kept[file_id] = brief(meta), mentions

    def brief(self, file_id: str) -> DocumentMetadata:
        return self._kept[file_id][0]

    def mentions(self, file_id: str) -> list[Grounded]:
        return self._kept[file_id][1]

    def whole(self, entry: FileEntry) -> DocumentMetadata:
        meta = _load_metadata(self._held, entry)
        if meta is None:
            raise OSError(errno.ENOENT, f"the metadata of {entry.path} is gone")
        return meta


def _write_folder_files(
    held: _State, entries: list[FileEntry], outputs: _Outputs, groups: Groups | None = None
) -> None:
    """`metadata.json`, `chunking-plan.json` and `chunking-plan.md`, from every ok and review file's
    entry and file mentions. A failed or skipped file is in the catalogue only."""
    documents, mentions, catalogue = [], {}, []
    by_path = {entry.path: entry for entry in entries}
    for entry in entries:  # in path order
        title, kind = "", ""
        if entry.file_id in outputs:
            meta = outputs.brief(entry.file_id)
            documents.append(meta)
            mentions[meta.path] = outputs.mentions(entry.file_id)
            title, kind = meta.title.text, meta.kind.value
        catalogue.append(CatalogueEntry(path=entry.path, title=title, kind=kind, status=entry.status))
    master = folder_metadata(documents, mentions, catalogue, groups)
    _write_file(
        held,
        "metadata.json",
        lambda h: h.writelines(master_json(master, lambda path: outputs.whole(by_path[path]))),
    )
    plan = TypeAdapter(list[PlanEntry]).dump_json(plan_entries(documents), indent=2)
    _write_file(held, "chunking-plan.json", lambda h: h.write(plan))
    _write_file(held, "chunking-plan.md", lambda h: h.write(plan_markdown(documents).encode()))
