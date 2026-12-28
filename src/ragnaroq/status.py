"""What `ragnaroq status` says of an indexed folder: how its files are, which of them need a person and why,
and what its search indexes cover. It reads what `ragnaroq index` wrote, never the documents, and writes
nothing."""

import os
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from .folder import FileEntry, Setting, options_line
from .keyword import INDEX, NAME
from .model import Document, Model
from .policy import review_reasons
from .serve.embed import DEFAULT, candidate_keys
from .serve.folder import ServedFolder, folder_arguments, index_command
from .serve.index import load_index


class VectorIndexStatus(Model):
    key: str  # the name of its folder
    model: str = ""  # as --embed-model takes it; "" for a model that this version does not have
    covered: int | None = None  # the chunks it has a vector of; None when it cannot be read


class Status(Model):
    folder: str
    state_dir: str | None = None  # where its index is, when that is not in the folder
    indexed_at: str  # when the last run ended, in ISO 8601 and UTC
    ragnaroq: str  # the version that made the index
    # The settings of the last run, by the names of the options; those that only Python can set by the names of
    # their fields. Empty for an index of a version that did not record them.
    settings: dict[str, Setting] = {}
    files: dict[str, int]  # by status
    skipped: dict[str, int]  # by reason
    chunks: dict[str, int]  # by status
    # "whole" covers every chunk. "stale" is damaged, not of these chunks, or made by another version of ragnaroq
    # or Python. Without a whole one, a search reads every chunk.
    keyword_index: Literal["whole", "stale", "missing"]
    vector_indexes: list[VectorIndexStatus] = []
    failed: dict[str, str] = {}  # by path: why the file could not be read
    # By path, of a file that needs a person: how many of its lines, tables, images and flags each rule holds
    # back. None when its document.json cannot be read, and empty when a run that has not ended read the file
    # again and nothing holds it back now.
    review: dict[str, dict[str, int] | None] = {}


def look(root: Path | str, state_dir: Path | str | None = None) -> Status:
    """The status of the indexed folder `root`, whose index is in `state_dir` when `index` was given one. Raises
    FolderNotIndexed when it has no index that this version can read."""
    served, manifest = ServedFolder.with_manifest(root, state_dir)
    state = served.state
    ended = datetime.fromtimestamp((state / "manifest.json").stat().st_mtime, UTC)
    states = Counter(entry.status for entry in manifest.files)
    chunks = Counter()
    for (_, status), count in served.counts().items():
        chunks[status] += count
    if served.on_disk:
        keyword_index = "whole"
    else:
        keyword_index = "stale" if (state / INDEX / NAME).exists() else "missing"
    return Status(
        folder=str(Path(root)),
        state_dir=None if served.state_dir is None else str(served.state_dir),
        indexed_at=ended.isoformat(timespec="seconds").replace("+00:00", "Z"),
        ragnaroq=manifest.ragnaroq,
        settings=manifest.settings,
        files={status: states[status] for status in ("ok", "review", "failed", "skipped")},
        skipped=dict(Counter(entry.skipped for entry in manifest.files if entry.skipped).most_common()),
        chunks={status: chunks[status] for status in ("accepted", "flagged", "blocked")},
        keyword_index=keyword_index,
        vector_indexes=_vector_indexes(served),
        failed={entry.path: entry.error for entry in manifest.files if entry.status == "failed"},
        review={entry.path: _reasons(state, entry) for entry in manifest.files if entry.status == "review"},
    )


def _vector_indexes(served: ServedFolder) -> list[VectorIndexStatus]:
    names, found = candidate_keys(), []
    try:
        keys = sorted(path.name for path in (served.state / INDEX).iterdir() if path.is_dir())
    except OSError:
        return []
    for key in keys:
        if key.startswith("."):  # what an update is writing, or left
            continue
        index = load_index(served.root, key, vectors=False, state_dir=served.state_dir)
        covered = None if index is None else len(index.covered(served, range(len(served.ids)))[0])
        found.append(VectorIndexStatus(key=key, model=names.get(key, ""), covered=covered))
    return found


def _reasons(state: Path, entry: FileEntry) -> dict[str, int] | None:
    try:
        stored = (state / "files" / entry.file_id / "document.json").read_bytes()
        rules = review_reasons(Document.model_validate_json(stored))
    except (OSError, ValueError):
        return None
    return dict(sorted(rules.items(), key=lambda item: (-item[1], item[0])))


def status_command(root: str | os.PathLike, state_dir: str | os.PathLike | None = None) -> str:
    """`ragnaroq status` on the folder `root`, as one line to type."""
    return f"ragnaroq status {folder_arguments(root, state_dir)}"


def lines(status: Status, now: float | None = None) -> list[str]:
    """The status in words. `now` is the time, in seconds since 1970, that its age is told from."""
    root, again = status.folder, index_command(status.folder, state_dir=status.state_dir)
    ended = datetime.fromisoformat(status.indexed_at)
    age = _ago((time.time() if now is None else now) - ended.timestamp())
    skipped = f" ({_counted(status.skipped)})" if status.skipped else ""
    keyword = {
        "whole": "covers every chunk",
        "stale": f"of another version, damaged, or not of these chunks, so each search reads them all; run: {again}",
        "missing": f"none, so each search reads every chunk; run: {again}",
    }
    settings = (
        options_line(status.settings) if status.settings else f"not recorded by ragnaroq {status.ragnaroq}"
    )
    said = [
        f"{root}: indexed {age} ({ended:%Y-%m-%d %H:%M} UTC) by ragnaroq {status.ragnaroq}",
        f"files: {_counted(status.files)}{skipped}",
        f"chunks: {_counted(status.chunks)}",
        f"settings: {settings}",
        f"keyword index: {keyword[status.keyword_index]}",
    ]
    said += [_vectors_said(status, index) for index in status.vector_indexes] or ["vector index: none"]
    said += [f"{'failed':8} {path}: {why}" for path, why in status.failed.items()]
    for path, rules in status.review.items():
        if rules is None:
            why = "its document.json cannot be read"
        elif not rules:
            why = "nothing any more: it was read again, by a run that has not ended"
        else:
            why = ", ".join(f"{rule} {count:,}" for rule, count in rules.items())
        said.append(f"{'review':8} {path}: {why}")
    return said


def _vectors_said(status: Status, index: VectorIndexStatus) -> str:
    total = sum(status.chunks.values())
    flags = ["--embed-model", index.model] if index.model != DEFAULT else []
    command = index_command(status.folder, "--embed", *flags, state_dir=status.state_dir)
    run = f"; run: {command}" if index.model else ""
    if index.covered is None:
        covers = f"cannot be read{run}"
    elif index.covered == total:
        covers = "covers every chunk"
    else:
        covers = f"covers {index.covered:,} of {total:,} chunks{run}"
    return f"vector index of {index.model or index.key}: {covers}"


def _counted(counts: dict[str, int]) -> str:
    return ", ".join(f"{count:,} {what}" for what, count in counts.items())


def _ago(seconds: float) -> str:
    for size, unit in ((86_400, "day"), (3_600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count:,} {unit}{'' if count == 1 else 's'} ago"
    return "just now"


__all__ = ["Status", "VectorIndexStatus", "lines", "look", "status_command"]
