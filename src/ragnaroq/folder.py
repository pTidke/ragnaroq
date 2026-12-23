"""`ragnaroq index`: a folder of files made ready for retrieval, and kept ready.

Everything is written under `<folder>/.ragnaroq/`; the originals are only ever opened for
reading. A run reads each supported file, writes `files/<file_id>/` for it, and ends with
the folder's files: `chunks.jsonl` (every file's chunks, by path), `changes.json` (what differs
from the last run, for a vector database to follow), `metadata.json` (the catalogue, every
document's entry, the links between documents and the glossary), `chunking-plan.json` and
`chunking-plan.md`, and last `manifest.json` (so a run that is interrupted only costs the next
run some reading). `index/keyword.sqlite` is made from `chunks.jsonl`, for search (keyword.py).

One file's failure never stops the run. A file that is unchanged since the last run, read
with the same reading key, is not read again; when only its chunking key changed (the chunk
size, the override that applies to it, a new chunking rule) its metadata and chunks are made again
from the `document.json` it already has. A 0.3 index is upgraded this way: its xlsx and csv
readings are kept (its PDFs are read again, as the PDF reading is now version 2). `ragnaroq.toml`
at the folder's root may name a strategy for files.

A file of which a time or memory limit, or OCR that failed, left a page or an image unread is read
once more by the next run (`FileEntry.retry`), and then left alone until its bytes, its settings or
the limit change.

With a `namer` (a names reader, see semantic/stage.py) a last pass names each ok or review file from its
stored `document.json`: it never reads the original, never runs OCR and never re-cuts chunks. The model's
reply is kept in the file's `names.json`; `names` in the file's entry says what the metadata was made from
(the file, its reading, the model, the backing rules (`BACKING_VERSION`), and the file's `[confirm]` and
`[reject]`).

Up to `jobs` files are read or cut again at once (jobs.py), each in a private folder. Only the main thread
touches `.ragnaroq`: it puts a file's output in place as soon as the job is done, and records the files in the
order of the walk. What is written does not depend on the number of jobs.

Someone may be writing into the folder while it is indexed, so nothing here works by path
after a first open: `.ragnaroq` is opened once and its descriptor held; `files/` and `tmp/`
are opened from it; every write, rename and removal inside it names a file relative to one
of those descriptors. The folder is walked, and each original opened, relative to the
descriptor of the folder, never following a link. POSIX only (Linux, macOS).
"""

import contextlib
import errno
import hashlib
import importlib.metadata
import json
import os
import queue
import shutil
import stat
import tempfile
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from types import MappingProxyType

from pydantic import TypeAdapter, ValidationError, model_serializer

from . import __version__, figures, isolation, keyword, structure
from .config import RULE_VERSIONS, Config
from .export.chunks import NAME_KEYS, NAMESPACE, relabel_jsonl
from .isolation import (
    KILLED,
    NO_ROOM,
    NOT_STARTED,
    BudgetExceeded,
    FileReader,
    Packed,
    Writer,
    WriterFailed,
    no_room,
    say,
)
from .jobs import FILES_A_JOB, Line, Slots, free_files
from .jobs import count as jobs_for
from .model import Document, Flag, Model
from .ocr import LineReader, OcrEngine, available, data_of
from .pipeline import CROWDED_OUT, ConversionError, convert, ocr_data, ran_out_of_time, write
from .policy import VLM, needs_review, unchecked_pages
from .readers import (
    READER_VERSIONS,
    READING_VERSIONS,
    ReaderRefused,
    ReaderUnavailable,
    detect,
    refused_document,
)
from .semantic import overrides
from .semantic.describe import mentions as describe_mentions
from .semantic.folder import CatalogueEntry, PlanEntry, folder_metadata, plan_entries, plan_markdown
from .semantic.groups import Groups, group
from .semantic.model import DocumentMetadata, Grounded
from .semantic.overrides import Override, OverrideError, Settings
from .semantic.rules import CHUNK_LIST_LIMIT, CHUNKING_VERSION
from .semantic.stage import (
    Budget,
    Cached,
    NameReader,
    labels_key,
    names_key,
    reader_identity,
    result_key,
    run_stage,
)

MANIFEST_VERSION = "0.4.2"
READABLE_MANIFESTS = ("0.3.0", "0.4.0", "0.4.1", MANIFEST_VERSION)  # an older one is upgraded in place
STATE = ".ragnaroq"
OVERRIDES = "ragnaroq.toml"
OVERRIDES_LIMIT = 1 << 20  # a ragnaroq.toml larger than this is not a settings file
LEGACY_VERSION = "0.3.0"  # the package version 0.3's reading key held
READ_TRIES = 3  # a file that keeps changing while it is read is given up on
HEAD = 64 * 1024  # what is read to tell what a file is
NAMES_LIMIT = 1 << 26  # a names.json larger than this is not one
RETRY = "retry"  # `FileEntry.names` when the last attempt to name the file was not final, or was interrupted
TIMEOUT_TRIES = 2  # a file that timed out or was read in part is tried once more, then left as it is
UNSUPPORTED = "ragnaroq index works on Linux and macOS only in this version."

# Why a file is read, or only cut, again (`Step.why`).
NEW = "new"
CHANGED = "its content changed"
OTHER_SETTINGS = "an option, an OCR engine or a reader changed"
FRESH = "--fresh"
LOST = "its stored output is missing or damaged"
FAILED = "it failed last time"
PARTLY = "something in it was left unread last time"
RECUT = "the chunking settings or rules changed"

# A failure that may not happen again: the file is read again next run. A refusal (a zip bomb,
# a truncated file) and a crash or memory failure are the file's own, so they are carried over
# like any result; so, after TIMEOUT_TRIES, is a timeout.
TRANSIENT = frozenset({"file.unreadable", "file.changed", "reader.unavailable", NOT_STARTED})
# A failure that may have come from how busy the machine was. The file is tried once more, like a timeout.
BUSY = frozenset({"file.timeout", "budget.open-time", KILLED})
# The flags of a page or an image that another try may read, and what they say stopped this one. A page that
# breaks a limit by what it holds (`budget.page-glyphs`), or that crashes its reader, would do so again.
UNREAD = {
    "budget.page-time": "page time",
    "budget.open-time": "page time",
    "budget.page-memory": "page memory",
    NOT_STARTED: "page room",
    KILLED: "page room",
    "ocr.no-room": "ocr room",
    "ocr.timeout": "ocr time",
    "ocr.reader-failed": "ocr",  # "ocr time" when it ran out of time
}
# How a file fails for which this process has no memory. Another run may have it.
_NO_MEMORY = (KILLED, "Reading the file ran out of memory.")
# Seconds that are as good as no limit, some 23 days. No infinity is stored: JSON has none.
_NO_LIMIT = 2_000_000
# More rows, or columns, than a table without cells can have: each takes a byte of its file, and none over 100 MiB
# is read. One with cells may say more: a sheet's rows have the numbers that are written in it.
_MOST_ROWS = 2**27
# Up to 0.6.1 the Tesseract of the commands had this many seconds for a page, always, and a flag said only that they
# were over.
_OCR_LIMIT_IN_0_6_1, _LATE_IN_0_6_1 = 120.0, "TimeoutExpired"
# And it filed a reader that a limit or the system had stopped under rules for what is the file's own fault. Its
# words tell them apart.
_FAULTS_IN_0_6_1 = frozenset(
    {"page.crashed", "file.crashed", "file.memory", "pdf.unreadable", "pdf.open-failed"}
)
_WORDS_IN_0_6_1 = {
    "The PDF could not be opened within the time limit.": "budget.open-time",
    "The reader could not be started (": NOT_STARTED,
    " was killed by SIGKILL, ": KILLED,
    _NO_MEMORY[1]: _NO_MEMORY[0],
}
# Extensions whose files, when they are not what they say, fail instead of being "unsupported".
CLAIMED = frozenset("pdf docx xlsx pptx html htm xhtml md markdown json xml csv tsv".split())
OFFICE = ("docx", "xlsx", "pptx")  # a file starting with PK is one of these by its name, or nothing
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_PRIVATE_FILE, _PRIVATE_DIR = 0o600, 0o700


class FolderError(Exception):
    """The folder cannot be indexed at all (not a folder, locked, or a `.ragnaroq` that is not ours)."""


class FileEntry(Model):
    path: str
    file_id: str
    sha256: str = ""
    bytes: int = 0
    format: str = ""
    reader: str = ""
    settings: str = ""  # the reading key: what a file's reading depends on
    chunking: str = ""  # the chunking key: what its metadata and chunks depend on; "" for a 0.3 entry
    strategy: str = ""  # the strategy that cut its chunks
    status: str  # ok, review, failed or skipped
    counts: dict[str, int] = {}
    chunk_ids: list[str] = []
    error: str = ""
    skipped: str = ""
    rule: str = ""  # for a failed file, the rule of its blocking flag
    # How many times in a row it was read, unchanged, under the same limits. 0: once, and nothing was left unread.
    attempts: int = 0
    limit: float = 0  # for file.timeout the seconds, for file.memory the MB, it failed under
    # What was left unread of a file that was read: "page" when a page broke a time or memory limit, "ocr" when
    # OCR did not read a page or an image. `ocr_limit` is the OCR time limit in seconds, when it was not enough.
    retry: str = ""
    ocr_limit: float = 0
    names: str = ""  # the names key installed (see _name_files); "" when the file has no names
    labels: str = ""  # the key of the labels its chunks carry (the relabel pass)

    @model_serializer(mode="wrap")
    def _leave_out_empty_keys(self, handler):
        """A file with no names and no labels, of which nothing was left unread, is written as it was before
        these keys existed."""
        data = handler(self)
        for key in ("retry", "ocr_limit", "names", "labels"):
            if data.get(key) in ("", 0):
                del data[key]
        return data


class Manifest(Model):
    schema_version: str = MANIFEST_VERSION
    ragnaroq: str = __version__
    files: list[FileEntry] = []


class Changes(Model):
    """What differs from the last run. A vector database upserts `chunks_added` and
    `chunks_changed` (ids that stay, in files whose content or verdict changed), and deletes
    `chunks_removed`. On a `reset` there was no usable last run: keep only what is in
    chunks.jsonl."""

    added: list[str] = []  # file ids
    changed: list[str] = []
    removed: list[str] = []
    chunks_added: list[str] = []
    chunks_changed: list[str] = []
    chunks_removed: list[str] = []
    reset: bool = False


class Step(Model):
    """What a run did with one file, or what `plan` says it would do."""

    path: str
    # "read"; "cut", when its metadata and chunks were only made again from its stored reading; "reused", as the
    # last run left it; or "skipped".
    action: str
    why: str = ""  # why it was read or cut, one of the reasons below; for a skipped file, `FileEntry.skipped`
    seconds: float = 0  # that reading or cutting it took
    unchecked_pages: int = 0  # of a PDF that was read: the pages of which no second reader read anything


class IndexReport(Model):
    manifest: Manifest
    changes: Changes
    failed: int = 0
    needs_review: bool = False
    notes: list[str] = []
    steps: list[Step] = []  # one for each file of the manifest, in its order
    seconds: float = 0  # that the run took


class Plan(Model):
    """What `plan` found: a step for each file that is there, by path, and the files whose chunks would go,
    because the last run indexed them and now they are not there, or are skipped."""

    steps: list[Step]
    removed: list[str] = []
    notes: list[str] = []


def file_id(path: str) -> str:
    return str(uuid.uuid5(NAMESPACE, path))


# ---------------------------------------------------------------- the .ragnaroq folder, by descriptor


@dataclass
class _State:
    """The descriptors of `.ragnaroq` and what is in it. After they are opened, nothing there is
    reached by a path."""

    root: int
    state: int
    files: int
    tmp: int


def _remove_at(name: str, parent: int) -> None:
    """Delete a file, a link (never what it points to) or a folder, inside `parent`."""
    try:
        info = os.lstat(name, dir_fd=parent)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(info.st_mode):
        shutil.rmtree(name, dir_fd=parent)
    else:
        os.unlink(name, dir_fd=parent)


def _unless_full(error: Exception) -> Exception:
    """`error`, unless it says that this process can open no more files now. That is no fault of the file or folder
    it was to open: left out, or taken for lost, their chunks would leave the index. So it is raised."""
    if isinstance(error, OSError) and error.errno in (errno.EMFILE, errno.ENFILE, errno.ENOMEM):
        raise error
    return error


def _unless_short(error: Exception) -> None:
    """Raise `error` when it is no fault of the stored output that could not be used: this process can open no more
    files, or has no memory left. Beside other jobs the file is done again once they have ended; a run with one
    job stops, and leaves the index as it was. Taken for damaged, the file would be read again, OCR included, and
    find no room either: that failure would take the place of all that was read of it."""
    if isinstance(error, (MemoryError, OSError)) and no_room(error):
        raise error


def _open_dir(name: str, parent: int) -> int:
    """A real folder inside `parent`, made (private) if missing and put in the place of a link
    or file that stands there."""
    flags = os.O_RDONLY | _DIRECTORY | _NOFOLLOW
    for _ in range(5):
        try:
            return os.open(name, flags, dir_fd=parent)
        except FileNotFoundError:
            try:
                os.mkdir(name, _PRIVATE_DIR, dir_fd=parent)
            except FileExistsError:
                pass
        except OSError as error:
            if error.errno not in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
                raise
            _remove_at(name, parent)
    raise FolderError(f"{name} inside {STATE} keeps changing; run again.")


def _open_state(root: int, *, make: bool = True) -> int | None:
    """The folder's `.ragnaroq`, made when it is not there; None then without `make`."""
    flags = os.O_RDONLY | _DIRECTORY | _NOFOLLOW
    try:
        return os.open(STATE, flags, dir_fd=root)
    except FileNotFoundError:
        if not make:
            return None
        os.mkdir(STATE, _PRIVATE_DIR, dir_fd=root)
        return os.open(STATE, flags, dir_fd=root)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
            raise FolderError(
                f"{STATE} in this folder is not a folder, so nothing was written. Remove it and run again."
            ) from None
        raise


def _open_file(name: str, parent: int, *, single: bool = False) -> int:
    """A descriptor for a regular file (with one link, if `single`) that is not a link."""
    fd = os.open(name, os.O_RDONLY | _NOFOLLOW | _NONBLOCK, dir_fd=parent)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (single and info.st_nlink != 1):
            raise OSError(errno.EINVAL, "not a plain file")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _read_at(name: str, parent: int, limit: int = 1 << 30) -> bytes:
    with os.fdopen(_open_file(name, parent), "rb") as handle:
        # `read` sets aside at once all that it is asked for, so a limit of 1 GB would take that.
        return handle.read(min(limit, os.fstat(handle.fileno()).st_size + 1))


def _lock(state: int) -> int:
    for _ in range(3):
        try:
            fd = os.open("lock", os.O_RDWR | os.O_CREAT | _NOFOLLOW | _NONBLOCK, _PRIVATE_FILE, dir_fd=state)
        except OSError as error:
            if error.errno not in (errno.ELOOP, errno.EISDIR, errno.EMLINK):
                raise
            _remove_at("lock", state)  # a link or folder planted where the lock goes
            continue
        if stat.S_ISREG(os.fstat(fd).st_mode):
            break
        os.close(fd)
        _remove_at("lock", state)
    else:
        raise FolderError("The lock file could not be made.")
    return _flock(fd)


def _flock(fd: int) -> int:
    """Take the folder's lock on `fd`, the open lock file, and give `fd` back; the lock is held until it is
    closed. Every run that changes `.ragnaroq` takes it here. If the lock cannot be taken, `fd` is closed and
    FolderError raised."""
    try:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        os.close(fd)
        if error.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            raise FolderError(
                "Another ragnaroq index is already running on this folder; wait for it to finish."
            ) from None
        raise FolderError(f"The folder could not be locked ({error.strerror}).") from None
    return fd


def _write_file(held: _State, name: str, write_to: Callable) -> None:
    """Write `.ragnaroq/<name>` through a temporary file, so it is whole or not there."""
    os.replace(_write_part(held, name, write_to), name, src_dir_fd=held.tmp, dst_dir_fd=held.state)


def _write_part(held: _State, name: str, write_to: Callable) -> str:
    """Write a file whole in `tmp/`, synced to disk, and give the name it has there."""
    part = f"{name}.part"
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, _PRIVATE_FILE, dir_fd=held.tmp)
    with os.fdopen(fd, "wb") as handle:
        write_to(handle)
        handle.flush()
        os.fsync(handle.fileno())
    return part


def _rewrite_at(held: _State, file_id: str, name: str, data: bytes) -> None:
    """Replace `files/<file_id>/<name>` through a part file, so it is whole or as it was. The part is
    made in `tmp/` (which every run clears) and moved with both folders named by descriptor, inside
    `.ragnaroq`, so the move never leaves one file system and never follows a link."""
    folder = _existing_dir(file_id, held.files)
    if folder is None:
        raise FileNotFoundError(errno.ENOENT, f"the output of {file_id} is gone")
    part = f"{file_id}.{name}.part"
    try:
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, _PRIVATE_FILE, dir_fd=held.tmp)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(part, name, src_dir_fd=held.tmp, dst_dir_fd=folder)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(part, dir_fd=held.tmp)
            raise
    finally:
        os.close(folder)


def _kept_answer(held: _State, file_id: str) -> bytes | None:
    """The `names.json` of a file's last output, if there is a plain one: what the model said of the file, which
    a file that is read again or cut again keeps."""
    folder = _existing_dir(file_id, held.files)
    if folder is None:
        return None
    try:
        data = _read_at("names.json", folder, NAMES_LIMIT + 1)
    except OSError as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return data if len(data) <= NAMES_LIMIT else None


def _under_its_key(answer: bytes, entry: FileEntry, was: str) -> bytes:
    """A file's `names.json` (`answer`), moved to the file's reading key when it was kept under `was`, the key an
    older release made of the same settings. That key held every option: left there, the answer would count only
    until any of them changed."""
    cached = Cached.from_json(answer)
    if cached is None or not was:
        return answer
    reader = cached.model.split(" ", 1)  # its name and its version, as `run_stage` puts them together
    if cached.key != names_key(entry.sha256, was, reader):
        return answer
    return replace(cached, key=names_key(entry.sha256, entry.settings, reader)).to_json()


def _load_manifest(held: _State, notes: list[str]) -> Manifest | None:
    try:
        text = _read_at("manifest.json", held.state)
    except FileNotFoundError:
        return None
    except OSError as error:
        _unless_full(error)
        notes.append(
            f"The last manifest could not be read ({type(error).__name__}); reading every file again."
        )
        return None
    try:
        manifest = Manifest.model_validate_json(text)
    except (ValidationError, ValueError) as error:
        notes.append(
            f"The last manifest could not be read ({type(error).__name__}); reading every file again."
        )
        return None
    if manifest.schema_version not in READABLE_MANIFESTS:
        notes.append(
            f"The last manifest has schema {manifest.schema_version}, not {MANIFEST_VERSION}; "
            "reading every file again."
        )
        return None
    # An entry is only trusted for the id its path gives; a folder is only ever named by an id
    # computed here from a path.
    sound = [entry for entry in manifest.files if entry.file_id == file_id(entry.path)]
    if len(sound) != len(manifest.files):
        notes.append(
            f"{len(manifest.files) - len(sound)} entries of the last manifest were not sound; ignored."
        )
    manifest.files = sound
    return manifest


def _ids_in(handle) -> list[str] | None:
    ids = []
    try:
        for line in handle:
            chunk_id = json.loads(line)["id"]
            if not isinstance(chunk_id, str):
                return None
            ids.append(chunk_id)
    except (ValueError, KeyError, TypeError):
        return None
    return ids


def _chunk_ids_at(folder_fd: int) -> list[str] | None:
    """The ids in `chunks.jsonl` of a file's folder, or None if it is missing, a link, shared
    with another name, or not chunks."""
    try:
        fd = _open_file("chunks.jsonl", folder_fd, single=True)
    except OSError as error:
        _unless_full(error)
        return None
    with os.fdopen(fd, "rb") as handle:
        return _ids_in(handle)


def _existing_dir(name: str, parent: int) -> int | None:
    try:
        return os.open(name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=parent)
    except OSError as error:
        _unless_full(error)
        return None


def _leftover_ids(held: _State) -> set[str]:
    """The chunk ids of every file folder found, for a run with no usable last manifest."""
    found: set[str] = set()
    with os.scandir(held.files) as listing:
        names = [item.name for item in listing]
    for name in names:
        fd = _existing_dir(name, held.files)
        if fd is None:
            continue
        try:
            found.update(_chunk_ids_at(fd) or [])
        finally:
            os.close(fd)
    return found


# ---------------------------------------------------------------- walking the folder


@dataclass
class Found:
    path: str  # relative, POSIX, as shown
    dirfd: int = -1  # the folder it is in, open while this is the current file
    name: str = ""
    parts: tuple[str, ...] = ()  # its names below the folder
    skipped: str = ""


def _bad_name(name: str) -> bool:
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _shown(path: str) -> str:
    """A path that is not valid UTF-8, with its odd bytes written as \\xNN."""
    return os.fsencode(path).decode("utf-8", "backslashreplace")


def _is_link(name: str, dirfd: int) -> bool:
    try:
        return stat.S_ISLNK(os.lstat(name, dir_fd=dirfd).st_mode)
    except OSError:
        return False


def walk(root: int) -> Iterator[Found]:
    """Every file under the folder `root` (a descriptor), or the reason it is left out. Links to
    folders are not followed; hidden things and `.ragnaroq` are not entered."""
    ahead = ["."]  # the folders that the walk has still to come to, the next one last

    def passed_by(here: str | None) -> Iterator[Found]:
        """Those that it left out on its way to `here`, or to its end: it could not open them. The error that it
        gives to `onerror` has only the last name of the path."""
        while ahead and (missed := ahead.pop()) != here:
            yield Found(missed, skipped="unreadable folder")

    for here, names, files, dirfd in os.fwalk(".", dir_fd=root, follow_symlinks=False, onerror=_unless_full):
        relative = os.path.relpath(here, ".")
        yield from passed_by(relative)
        above = () if relative == "." else tuple(relative.split(os.sep))
        prefix = "".join(f"{part}/" for part in above)
        keep = []
        for name in sorted(names):
            if not above and name == STATE:
                continue
            if _bad_name(name):
                yield Found(_shown(prefix + name), skipped="unreadable name")
            elif name.startswith("."):
                yield Found(prefix + name, skipped="hidden")
            elif _is_link(name, dirfd):
                yield Found(prefix + name, skipped="symbolic link to a folder")
            else:
                keep.append(name)
        names[:] = keep
        ahead += [prefix + name for name in reversed(keep)]
        for name in sorted(files):
            if _bad_name(name):
                yield Found(_shown(prefix + name), skipped="unreadable name")
            elif name.startswith("."):
                yield Found(prefix + name, skipped="hidden")
            else:
                yield Found(prefix + name, dirfd, name, (*above, name))
    yield from passed_by(None)


def _checked(fd: int) -> tuple[int | None, str]:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None, "not a regular file"
    return fd, ""


def _open_found(found: Found, root: int, real_root: str) -> tuple[int | None, str, tuple[str, ...]]:
    """A descriptor for the regular file `found` is, or the reason it is left out, and its
    names below the folder. A file is opened where it was listed, never through a link. A link
    is resolved, must lead to a file inside the folder, and is then opened from the folder one
    name at a time, never through a link."""
    try:
        info = os.lstat(found.name, dir_fd=found.dirfd)
    except OSError:
        return None, "unreadable", ()
    flags = os.O_RDONLY | _NOFOLLOW | _NONBLOCK
    if stat.S_ISREG(info.st_mode):
        try:
            fd = os.open(found.name, flags, dir_fd=found.dirfd)
        except OSError as error:
            _unless_full(error)
            return None, "unreadable", ()
        return (*_checked(fd), found.parts)
    if not stat.S_ISLNK(info.st_mode):  # a fifo, a socket or a device is never opened
        return None, "not a regular file", ()
    try:
        resolved = os.path.realpath(os.path.join(real_root, *found.parts))
    except OSError:  # a name on the way changed while it was resolved (EINVAL on Python 3.12)
        return None, "unreadable", ()
    try:
        below = os.path.relpath(resolved, real_root).split(os.sep)
    except ValueError:
        return None, "outside the folder", ()
    if below[0] == "..":
        return None, "outside the folder", ()
    if below == ["."]:
        return None, "symbolic link to a folder", ()
    if any(part.startswith(".") for part in below):
        return None, "link to a hidden or internal file", ()
    held = [os.dup(root)]
    try:
        for name in below[:-1]:
            held.append(os.open(name, flags | _DIRECTORY, dir_fd=held[-1]))
        fd = os.open(below[-1], flags, dir_fd=held[-1])
    except FileNotFoundError:
        return None, "broken symbolic link", ()
    except OSError as error:
        _unless_full(error)
        return None, "unreadable", ()
    finally:
        for descriptor in held:
            os.close(descriptor)
    if stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        return None, "symbolic link to a folder", ()
    return (*_checked(fd), tuple(below))


def _kind(path: str, head: bytes) -> tuple[str, tuple[str, str] | None]:
    """What a file is, from its first bytes alone, and the failure if it says it is a format and
    is not. A zip is never opened here: by its name it is Word, Excel or PowerPoint, or nothing,
    and the worker finds out."""
    suffix = Path(path).suffix.lower().lstrip(".")
    if head.startswith(b"PK\x03\x04"):
        return (suffix, None) if suffix in OFFICE else ("", None)
    fmt = detect(path, head) or ""
    if fmt:
        return fmt, None
    if suffix in CLAIMED:  # it says what it is, and it is not
        return suffix, ("format.unknown", f"{path} is not a valid {suffix} file.")
    return "", None


@dataclass
class Read:
    data: bytes | None = None
    fmt: str = ""
    skip: str = ""
    size: int = 0
    base: tuple | None = None  # (folder, names below it) for the images a file names
    failure: tuple[str, str] | None = None


def _read_file(found: Found, root: int, real_root: str, config: Config) -> Read:
    """The file's bytes, read while it did not change, or why it is left out. Only the first
    64 KiB are read to tell what it is; a file that is not a format we read is not read further."""
    limit = config.max_bytes
    for _ in range(READ_TRIES):
        fd, skip, parts = _open_found(found, root, real_root)
        if skip:
            return Read(skip=skip)
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(fd)
            if before.st_size == 0:
                return Read(skip="empty")
            if before.st_size > limit:
                return Read(skip="over the size limit", size=before.st_size)
            head = handle.read(HEAD)
            fmt, failure = _kind(found.path, head)
            if not fmt:
                return Read(skip="unsupported", size=before.st_size)
            # `read` sets aside at once all that it is asked for. A file that has grown is noticed below.
            data = head + handle.read(max(1, before.st_size + 1 - len(head)))
            after = os.fstat(fd)
        if len(data) > limit:
            return Read(skip="over the size limit", size=len(data))
        if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns) and len(
            data
        ) == after.st_size:
            return Read(data=data, fmt=fmt, size=len(data), base=(real_root, parts[:-1]), failure=failure)
    message = f"The file could not be read (changed {READ_TRIES} times while it was being read)."
    return Read(failure=("file.changed", message))


# ---------------------------------------------------------------- reading one file


def _version(distribution: str) -> str:
    try:
        return f"{distribution} {importlib.metadata.version(distribution)}"
    except importlib.metadata.PackageNotFoundError:
        return ""


def _reader_name(fmt: str) -> str:
    if fmt == "pdf":
        return ", ".join(filter(None, (_version(name) for name in ("pdfplumber", "pypdf", "pypdfium2"))))
    return READER_VERSIONS.get(fmt, "")


def _identity(thing) -> list[str]:
    try:
        return [thing.name, thing.version()]
    except Exception as error:  # an engine that cannot say what it is changes nothing but is not trusted
        if no_room(error):
            raise  # it could at another moment: every file would be read again, and once more after that
        return [getattr(thing, "name", "?"), "unknown"]


def _engine_identity(engine: OcrEngine, languages: Sequence[str]) -> list:
    """An OCR engine's, with the data it reads the languages with where it says so: with other data it reads
    something else, whatever its version."""
    data = data_of(engine, languages)
    return [*_identity(engine), *([data] if data else [])]


# Where each setting goes in a reading key (see `_body`). One that none of these names is in every key, so a new
# setting that nobody placed makes every file be read again; left out, a change of it would go unseen.
_IN_NO_KEY = (
    "chunk_chars",  # in the chunking key
    "file_timeout_seconds",  # a failure records the limit it broke (FileEntry.limit)
    "ocr_timeout_seconds",  # so does a page or an image that OCR did not read in time (FileEntry.ocr_limit)
    "isolate_pages",
    "jobs",
    "names",
    "policy",  # its fields are placed below, all but its version, which each document.json records
    "third_reader",
    "version",
)
_OF_PDFS = (
    "dpi",
    "max_pages",
    "min_native_chars",
    "blank_dark_fraction",
    "native_crosscheck_engines",
    "low_res_source_dpi",
    "low_res_render_dpi",
    "min_render_dpi",
    "max_page_chars",
    # A PDF's pages are read under these, so a page may fail under one and not another. Any other file is read
    # whole under file_timeout_seconds and page_memory_mb, and a failure records the limit it broke.
    "page_timeout_seconds",
    "page_memory_mb",
    "accept_native_without_crosscheck",
)
_OF_OTHER_FILES = (
    "max_depth",
    "max_cells",
    "max_unzipped_bytes",
    "max_zip_entries",
    "max_image_bytes",
    "max_figure_ocr_lines",
)
_OF_IMAGES = ("languages", "max_render_pixels")
_OF_OCR = ("min_similarity", "same_letters", "accept_single_ocr_reading")
_OF_THIRD_READINGS = ("third_reader_letter_ratio", "third_reader_neighbour_words")
_PLACED = frozenset((*_IN_NO_KEY, *_OF_PDFS, *_OF_OTHER_FILES, *_OF_IMAGES, *_OF_OCR, *_OF_THIRD_READINGS))
_WITHOUT_IMAGES = {"csv", "json", "xml"}


def _settings(
    config: Config, engines: Sequence[OcrEngine], third_reader: LineReader | None, describer=None
) -> dict:
    """What the reading keys of a run are made from: the settings that are in one, and what reads images."""
    given = {**asdict(config), **asdict(config.policy)}
    return {
        "given": {name: value for name, value in given.items() if name not in _IN_NO_KEY},
        "ocr": [_engine_identity(engine, config.languages) for engine in engines],
        "third": _identity(third_reader) if third_reader is not None else None,
        "describe": _identity(describer) if describer is not None else None,
    }


def _body(settings: dict, fmt: str) -> dict:
    """What the reading of a file of format `fmt` depends on: the settings its reader and its trust rules use,
    the versions of both, and what reads its images. The settings and the rules for OCR, and for a third
    reader, are in it only when there is one."""
    given = settings["given"]

    def of(names: Sequence[str]) -> dict:
        return {name: given[name] for name in names}

    body = {
        "format": fmt,
        "reader": _reader_name(fmt),
        "reading_version": READING_VERSIONS.get(fmt, ""),
        "every": {name: value for name, value in given.items() if name not in _PLACED},
    }
    if fmt == "pdf":
        body["pdf"] = {**of(_OF_PDFS), "rules": RULE_VERSIONS["text layer"]}
        body["third"] = None
        if settings["third"] is not None:
            rules = RULE_VERSIONS["third reader"]
            body["third"] = {"reader": settings["third"], **of(_OF_THIRD_READINGS), "rules": rules}
    else:
        body["files"] = {**of(_OF_OTHER_FILES), "rules": RULE_VERSIONS["exact"]}
    if fmt not in _WITHOUT_IMAGES:
        body["images"] = of(_OF_IMAGES)
        body["ocr"] = None
        if settings["ocr"]:
            body["ocr"] = {"engines": settings["ocr"], **of(_OF_OCR), "rules": RULE_VERSIONS["image"]}
        if fmt != "pdf":
            body["describe"] = settings["describe"]
    return body


def _sha(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _hash(settings: dict, fmt: str) -> str:
    """The reading key of a file of format `fmt`: when it changes, the file is read again."""
    return _sha(_body(settings, fmt))


def _form_0_6_1(settings: dict, fmt: str, **also_read) -> dict:
    """What 0.6.1 hashed into the reading key of a file of format `fmt`, written out with the fields it had,
    so that a setting added since does not change it."""
    given = settings["given"]

    def of(*names: str) -> dict:
        return {name: given[name] for name in names}

    reading = of("dpi", "languages", "max_bytes", "max_pages", "max_render_pixels", "min_native_chars")
    reading |= of("blank_dark_fraction", "exclude_scripts", "native_crosscheck_engines")
    reading |= of("low_res_source_dpi", "low_res_render_dpi", "max_page_chars")
    policy = of("min_similarity", "accept_native_without_crosscheck", "accept_single_ocr_reading")
    policy |= of("same_letters", "third_reader_letter_ratio", "third_reader_neighbour_words")
    limits = of("max_depth", "max_cells", "max_unzipped_bytes", "max_zip_entries", "max_image_bytes")
    limits |= of("max_figure_ocr_lines", "max_render_pixels")
    form = {
        "reading": _sha({**reading, **also_read}),
        "policy": {**policy, "version": "0.6"},
        "limits": limits,
        "ocr": [engine[:2] for engine in settings["ocr"]],  # their names and versions
        "third": settings["third"],
        "reader": _reader_name(fmt),
        "format": fmt,
        "reading_version": READING_VERSIONS.get(fmt, ""),
    }
    if fmt == "pdf":
        form["pages"] = of("page_timeout_seconds", "page_memory_mb")
    elif fmt not in _WITHOUT_IMAGES:
        form["describe"] = settings["describe"]
    return form


def _as_in_0_6_1(settings: dict, fmt: str) -> bool:
    """Whether a reading by 0.6.1 of a file of format `fmt` is up to date, as far as its key can tell: no trust
    rule that decided it has changed since, and OCR had no part in it with data that the key does not name."""
    parts = [part for part in _body(settings, fmt).values() if isinstance(part, dict)]
    named = not any(len(engine) > 2 for part in parts for engine in part.get("engines", ()))
    return named and all(part.get("rules", "0.6") == "0.6" for part in parts)


def _key_0_6_1(settings: dict, fmt: str) -> str:
    """The reading key 0.6.1 made of the same settings, which stands for this release's: a file that an older
    release read is not read again because its key is written another way. "", which matches nothing, when that
    reading is out of date."""
    return _sha(_form_0_6_1(settings, fmt)) if _as_in_0_6_1(settings, fmt) else ""


def _hash_0_3(settings: dict, config: Config, fmt: str) -> str:
    """The key 0.3.0 stored for the same settings: the package version and `chunk_chars` were in it, and no
    reading version. Used only to recognise a 0.3 entry whose reading later releases keep."""
    if not _as_in_0_6_1(settings, fmt):
        return ""
    form = {**_form_0_6_1(settings, fmt, chunk_chars=config.chunk_chars), "ragnaroq": LEGACY_VERSION}
    del form["reading_version"]
    return _sha(form)


def _chunking_key(config: Config, override: Override | None) -> str:
    """What a file's metadata and chunks are a function of, besides its document: the chunk size,
    the override that applies to it, and the version of the chunking rules."""
    body = {
        "chunk_chars": config.chunk_chars,
        "override": (override.key() if override else "") or "",
        "version": CHUNKING_VERSION,
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


WRITER_LINES = 1_000  # a job's first document is written in this process, unless it has more lines than this


@dataclass
class _Context:
    """What the jobs of a run share, and what one of them has for itself: its processes and its counts."""

    config: Config
    engines: Sequence[OcrEngine]
    third_reader: LineReader | None
    worker: FileReader
    settings: dict = field(default_factory=dict)  # what the reading keys are made of (`_settings`)
    describer: object = None  # writes a sentence for each image; None leaves images as they are
    slots: Slots = field(default_factory=lambda: Slots(1))
    writer: Writer | None = None  # None: every document is written in this process
    written: int = 0  # documents

    @property
    def models(self) -> list:
        """What reads images."""
        return [*self.engines, *([self.describer] if self.describer is not None else [])]

    def write(self, function: Callable, source, out: Path, *args, lines: int) -> "_Made":
        """`function(source, out, config, *args)`, one of the `_write_…` below, in the job's writer, so that the
        other jobs go on meanwhile. The job's first document is written in this process if it is short, as a
        process takes longer to start; so is every document when there is no writer, or when it fails: the error,
        if there is one, is then raised here."""
        self.written += 1
        if self.writer is not None and (self.written > 1 or lines > WRITER_LINES):
            with contextlib.suppress(WriterFailed), self.slots.watch(self.writer):
                return self.writer.call(function, source, out, self.config, *args)
        self.slots.check()
        return function(source, out, self.config, *args)

    def close(self) -> None:
        self.worker.close()
        if self.writer is not None:
            self.writer.close()


class _Contexts:
    """A context for each job of a run: a job takes a free one and gives it back, so a run starts no more
    processes than it needs."""

    def __init__(self, make: Callable[[], _Context]):
        self._make, self.all = make, []
        self._free: queue.LifoQueue = queue.LifoQueue()

    @contextlib.contextmanager
    def one(self) -> Iterator[_Context]:
        try:
            context = self._free.get_nowait()
        except queue.Empty:
            context = self._make()
            self.all.append(context)
        try:
            yield context
        finally:
            self._free.put(context)

    def restart(self) -> None:
        """Let go of every process, at a moment at which no job runs. The next job gets a new context."""
        self.close()
        self._free = queue.LifoQueue()

    def close(self) -> None:
        for context in self.all:
            context.close()


def _write_mentions(document: Document, out: Path) -> None:
    """`mentions.json`: the file names a document names, for the folder to link at the end of a run."""
    found = TypeAdapter(list[Grounded]).dump_json(describe_mentions(document), indent=2)
    (out / "mentions.json").write_bytes(found)


@dataclass
class _Made:
    """What a run has to know of a document that was written, perhaps in another process."""

    format: str
    counts: dict[str, int]  # of its lines
    review: bool  # whether a person must look at it
    chunk_ids: list[str]
    strategy: str
    unread: dict[str, list[int]]  # see `_unread_in`
    unchecked: int  # pages that no second reader read
    crowded: str = ""  # the first flag that says that the system had no room to read something of it
    undescribed: int = 0  # images the describer failed on


def _crowded_out(document: Document) -> str:
    """What the first flag of a document says for which the system had no room (`CROWDED_OUT`), or ""."""
    for page in document.pages:
        for flag in (*page.flags, *(flag for figure in page.figures for flag in figure.flags)):
            if flag.rule in CROWDED_OUT:
                return flag.message
    return ""


def _rule_of_0_6_1(rule: str, message: str) -> str:
    """The rule that a failure has now which 0.6.1 stored under `rule`."""
    found = (now for words, now in _WORDS_IN_0_6_1.items() if words in message)
    return next(found, rule) if rule in _FAULTS_IN_0_6_1 else rule


def _unread_in(document: Document, stored: bool = False) -> dict[str, list[int]]:
    """The pages of a document that a limit or OCR left unread, wholly or in part, by what stopped them (see
    `UNREAD`). 0 stands for an image of a file that has no pages. In a `stored` document, which 0.6.1 may have
    made, `page.failed` counts: there it stood for a page too large to draw, and for OCR that ran out of time."""
    rules = {**UNREAD, "page.failed": "page"} if stored else UNREAD

    def cause(flag: Flag) -> str:
        rule = _rule_of_0_6_1(flag.rule, flag.message) if stored else flag.rule
        if rule in rules and (ran_out_of_time(flag) or (stored and _LATE_IN_0_6_1 in flag.message)):
            return "ocr time"
        return rules.get(rule, "")

    found: dict[str, list[int]] = {}
    for page in document.pages:
        for number, flags in [(page.number, page.flags), *((0, figure.flags) for figure in page.figures)]:
            for why in {cause(flag) for flag in flags} - {""}:
                found.setdefault(why, []).append(number)
    return found


_NOTHING = (0, 0, 0)


def _amounts(document: Document) -> dict[tuple[int, int], tuple[int, int, int]]:
    """How much was read of each page, as (its number, 0), and of each picture on it, as (the page, which one): the
    larger of two amounts is more. A page that failed has nothing. Any other has 1, the engines that failed on it
    as a number below 0, and what the models added."""

    def failed(flags: Sequence[Flag]) -> int:
        return sum(flag.rule in UNREAD or flag.rule == "image.ocr-skipped" for flag in flags)

    found = {}
    for page in document.pages:
        third = sum(any(reading.source.startswith(VLM) for reading in line.readings) for line in page.lines)
        found[page.number, 0] = _NOTHING if page.kind == "failed" else (1, -failed(page.flags), third)
        for which, figure in enumerate(page.figures, 1):
            found[page.number, which] = (1, -failed(figure.flags), int(figure.model_description is not None))
    return found


def _lost(last: Document, now: Document) -> list[int]:
    """The pages, and as 0 the images, of a file of which the reading `now` has less than the one before."""
    has = _amounts(now)
    return [
        0 if which else page
        for (page, which), had in _amounts(last).items()
        if has.get((page, which), _NOTHING) < had
    ]


def _retry(unread: Mapping[str, object]) -> str:
    """What `FileEntry.retry` says of it: a page wins, as its lines are missing and not only unchecked."""
    if any(cause.startswith("page") for cause in unread):
        return "page"
    return "ocr" if unread else ""


def _write_document(
    document: Document, out: Path, config: Config, override: Override | None, path: str, failed: bool = False
) -> _Made:
    """Write what is made from a document into `out`, chunked as `override` (the one that matches its path, or
    None) says."""
    write(document, out, config, override=override, path=path, parents=False)
    if failed:
        (out / "metadata.json").unlink()  # a file that was not read has no metadata of its own
    _write_mentions(document, out)
    (out / "images").mkdir(exist_ok=True)
    strategy = "" if failed else _strategy_in(out)
    ids = _chunk_ids_in(out)
    return _Made(
        format=document.source.format,
        counts=document.summary,
        review=needs_review(document),
        chunk_ids=ids,
        strategy=strategy,
        unread=_unread_in(document),
        unchecked=unchecked_pages(document),
        crowded=_crowded_out(document),
    )


def _write_packed(
    packed: Packed, out: Path, config: Config, override: Override | None, path: str, seconds: float
) -> _Made:
    """The same from what a reader sent, when no model is to read its images. `seconds` are left of the file's
    time limit."""
    result = packed.load()
    if packed.figures:  # else both would only judge again what the reader has judged
        deadline = time.monotonic() + seconds
        figures.describe(result, [], config, deadline=deadline)
        figures.save(result, out, config, deadline=deadline, parents=False)
    return _write_document(result.document, out, config, override, path)


def _write_stored(
    data: bytes, out: Path, config: Config, override: Override | None, path: str, failed: bool
) -> _Made:
    """The same from a stored `document.json`. Raises if it is not valid."""
    document = Document.model_validate_json(data)
    empty = [table for page in document.pages for table in page.tables if not table.cells]
    if any(max(table.rows, table.columns) > _MOST_ROWS for table in empty):
        raise ValueError("a table is larger than a file can hold")  # to lay it out would take all the memory
    structure.levels(document)  # a 0.3 PDF's headings gain their levels from their font sizes
    return _write_document(document, out, config, override, path, failed)


def _read_images(context: _Context, result, out: Path, started: float) -> int:
    """Read the images of a file that is not a PDF, and save them. The file's time limit, which began when it
    was `started`, covers this, but not the time spent waiting for the OCR of other files. Returns how many the
    describer failed on."""
    config, slots = context.config, context.slots
    turn = slots.turn(*context.models) if result.images and context.models else contextlib.nullcontext(0.0)
    with turn as waited:
        deadline = started + waited + config.file_timeout_seconds
        engines = [slots.guard(engine) for engine in context.engines]
        describer = None if context.describer is None else slots.guard(context.describer)
        read = figures.describe(result, engines, config, deadline=deadline, describer=describer)
    slots.check()
    figures.save(result, out, config, deadline=deadline, parents=False)
    if read:
        result.document.engine.components |= ocr_data(context.engines, config, slots)
    return result.cache.get(figures.DESCRIBE_FAILED, 0)


def _make(context: _Context, found: Found, read: Read, out: Path, override: Override | None = None) -> tuple:
    """Read one file into `out` (a private folder), chunked as `override` (the one that matches its
    path, or None) says. Returns what was made, or the (rule, message) it failed with."""
    config, slots, worker = context.config, context.slots, context.worker
    started, undescribed = time.monotonic(), 0
    try:
        if read.fmt == "pdf":
            document = convert(
                read.data,
                config=config,
                engines=context.engines,
                filename=found.path,
                third_reader=context.third_reader,
                slots=slots,
            )
        else:
            with slots.watch(worker):
                result = isolation.read_file(read.data, found.path, config, base=read.base, reader=worker)
            if isinstance(result, Packed):
                if not (result.images and context.models):
                    left = started + config.file_timeout_seconds - time.monotonic()
                    done = context.write(
                        _write_packed, result, out, override, found.path, left, lines=result.lines
                    )
                    return done, None
                result = result.load()
            document = result.document
            if any(page.figures for page in document.pages):
                undescribed = _read_images(context, result, out, started)
        lines = sum(len(page.lines) for page in document.pages)
        made = context.write(_write_document, document, out, override, found.path, lines=lines)
        made.undescribed = undescribed
        return made, None
    except ReaderRefused as error:
        return None, (error.rule, error.message)
    except ReaderUnavailable as error:
        return None, ("reader.unavailable", str(error))
    except BudgetExceeded as error:
        return None, (error.rule, error.message)
    except ConversionError as error:
        return None, (error.rule, str(error))
    except MemoryError:
        return None, _NO_MEMORY
    except Exception as error:  # one file must not stop the run
        if no_room(error):  # for the program that says Tesseract's version, or a file to write
            return None, (NOT_STARTED, f"The file could not be read: {NO_ROOM} ({error}).")
        if isinstance(error, OSError):
            return None, ("file.unreadable", f"The file could not be read ({error.strerror or error}).")
        return None, ("file.failed", f"{type(error).__name__} while reading the file.")


def _chunk_ids_in(out: Path) -> list[str]:
    with open(out / "chunks.jsonl", "rb") as handle:  # in a private folder made by this run
        return _ids_in(handle) or []


def _strategy_in(out: Path) -> str:
    chunking = DocumentMetadata.model_validate_json((out / "metadata.json").read_bytes()).chunking
    return chunking.strategy if chunking else ""


def _entry_of(
    found: Found, data: bytes, fmt: str, settings: str, made: _Made | None, failure, chunking: str
) -> FileEntry:
    entry = FileEntry(
        path=found.path,
        file_id=file_id(found.path),
        sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        format=fmt,
        reader=_reader_name(fmt),
        settings=settings,
        chunking=chunking,
        status="ok",
    )
    if failure is not None:
        rule, message = failure
        entry.status, entry.error, entry.rule = "failed", message, rule
        return entry
    entry.chunk_ids, entry.strategy = made.chunk_ids, made.strategy
    entry.counts = {**made.counts, "chunks": len(made.chunk_ids)}
    entry.status = "review" if made.review else "ok"
    return entry


def _fail_output(
    found: Found, data: bytes, fmt: str, failure: tuple[str, str], config: Config, out: Path
) -> None:
    """What a failed file leaves: a document with one blocking flag, and no chunks. The file is
    not detected again here: that could be the very work that failed."""
    rule, message = failure
    document = refused_document(found.path, b"", ReaderRefused(rule, message))
    source = document.source
    source.sha256, source.bytes, source.format = (
        hashlib.sha256(data).hexdigest(),
        len(data),
        fmt or source.format,
    )
    shutil.rmtree(out, ignore_errors=True)
    _write_document(document, out, config, None, found.path, failed=True)


# ---------------------------------------------------------------- one file, in a job


@dataclass
class _Task:
    """A file that is read, or cut again, by a job."""

    found: Found
    read: Read
    hashed: str  # its reading key, for the format that its first bytes and its name tell
    tries: int  # how many times in a row it was read already (see `_tries`)
    override: Override | None
    # Of a file that is only read once more for what was left unread: its entry, with this run's reading key.
    last: FileEntry | None = None


@dataclass
class _Done:
    """What a job made of a file."""

    entry: FileEntry | None  # None: nothing, as there was no room
    cut: bool = False  # whether it was only cut again
    note: str = ""  # what the run says of it
    unchecked: int = 0  # pages that no second reader read
    undescribed: int = 0  # images the describer failed on
    # What the system had no room for, perhaps only because of the other jobs: the run then does the file again,
    # by itself.
    crowded: str = ""


def _read_one(context: _Context, task: _Task, out: Path) -> _Done:
    """Read a file and write its output into `out`, a private folder, or what says why it could not be read."""
    config, settings = context.config, context.settings
    found, read = task.found, task.read
    if read.failure is not None:
        made, failure = None, read.failure
    else:
        made, failure = _make(context, found, read, out, task.override)
    crowded = made.crowded if made is not None else ""
    if failure is not None:
        if failure[0] in CROWDED_OUT:
            crowded = failure[1]
            if context.slots.jobs > 1:
                return _Done(None, crowded=crowded)
        context.slots.check()
        _fail_output(found, read.data or b"", read.fmt, failure, config, out)
    chunking = _chunking_key(config, task.override)
    entry = _entry_of(found, read.data or b"", read.fmt, task.hashed, made, failure, chunking)
    if read.data is None:
        entry.sha256 = ""  # nothing was read, so nothing can match it
    if made is not None:  # what the reader that read it says it was, not its name
        used = made.format
        entry.format, entry.reader, entry.settings = used, _reader_name(used), _hash(settings, used)
    limits = {"file.timeout": config.file_timeout_seconds, "file.memory": config.page_memory_mb}
    if entry.rule in limits:
        entry.limit = float(limits[entry.rule])
    unread = made.unread if made is not None else {}
    entry.retry = _retry(unread)
    if "ocr time" in unread:
        entry.ocr_limit = float(config.ocr_timeout_seconds)
    # A file that this try read whole keeps the count: it tells its output from the one of the try before, some of
    # whose chunks have the same ids and other verdicts.
    if _waits(entry) or task.tries or task.last is not None:
        entry.attempts = task.tries + 1
    note = _partly_read(entry, unread, config, context.slots.jobs) if unread else ""
    if made is None:
        return _Done(entry, note=note, crowded=crowded)
    return _Done(entry, False, note, made.unchecked, made.undescribed, crowded)


def _read_again(context: _Context, held: _State, task: _Task, out: Path) -> _Done:
    """Read a file once more, of which the last run left something unread. A second try, perhaps on a machine
    that is busier now, must not take away what the first one read: when it has less of any page or image, or
    none of the file, the last reading stays, cut as this run cuts it, and counts as tried once more."""
    config, last = context.config, task.last
    done, aside = _read_one(context, task, out), out.with_name("last")
    if done.crowded and context.slots.jobs > 1:
        return done  # it is not the last word
    try:
        data = _copy_stored(held, last, aside)
        document = Document.model_validate_json(data)
        if done.entry.status == "failed":
            why = f"failed ({done.entry.error.rstrip('.')})"
        else:
            lost = _lost(document, Document.model_validate_json((out / "document.json").read_bytes()))
            why = f"read less of {_places(lost)}" if lost else ""
        if not why:
            return done
        entry = _rechunk(context, last, data, aside, task.override)
    except Exception as error:
        context.slots.check()
        if no_room(error) or getattr(error, "errno", None) in (errno.ENOSPC, errno.EDQUOT):
            raise  # that is no fault of the last reading, which must not be lost for it
        return done  # it cannot be used: this one is all there is
    shutil.rmtree(out)
    aside.rename(out)
    entry.attempts = task.tries + 1
    if last.ocr_limit:
        entry.ocr_limit = float(config.ocr_timeout_seconds)  # which was not enough either
    why = f"This try {why}, so the earlier reading is kept."
    unread = _unread_in(document, stored=True)
    note = _partly_read(entry, unread, config, context.slots.jobs, last.ocr_limit, why)
    return _Done(entry, note=note, unchecked=unchecked_pages(document))


def _cut_one(context: _Context, task: _Task, carried: FileEntry, data: bytes, out: Path) -> _Done:
    """Cut a file again from its stored document (`data`), or read it when that fails."""
    try:
        return _Done(_rechunk(context, carried, data, out, task.override), cut=True)
    except Exception as error:
        context.slots.check()
        _unless_short(error)
        shutil.rmtree(out, ignore_errors=True)
        return _read_one(context, task, out)


class _Private:
    """The private folders of a run, one for each file that is worked on. Leaving removes what is left. A job that
    a second Ctrl-C left running must not make its folder again: it would be open to every user, and nobody would
    remove it. So whatever writes into one makes no `parents`."""

    def __init__(self):
        self._made: set[Path] = set()

    def new(self) -> Path:
        made = Path(tempfile.mkdtemp(prefix="ragnaroq-"))  # private, and never inside the folder
        self._made.add(made)
        return made / "out"

    def drop(self, out: Path) -> None:
        """Remove one. It takes an open file: when there is none to be had, `clear` tries again."""
        shutil.rmtree(out.parent, ignore_errors=True)
        if not out.parent.exists():
            self._made.discard(out.parent)

    def clear(self) -> None:
        for made in list(self._made):
            self.drop(made / "out")

    def __enter__(self) -> "_Private":
        return self

    def __exit__(self, *exc) -> None:
        try:
            self.clear()
            for _ in range(20):
                if not self._made:
                    break
                time.sleep(0.1)  # until another part of this program closes a file
                self.clear()
        except BaseException:  # Ctrl-C once more
            self.clear()
            raise


# ---------------------------------------------------------------- what is to be done with a file


@dataclass
class _Todo:
    """What a run is to do with a file, and what it needs for that."""

    action: str  # as in `Step`, with why
    why: str
    read: Read
    task: _Task | None = None  # unless the file is skipped
    carried: FileEntry | None = None  # of a file that is cut again or reused: its entry, with this run's key
    was: str = ""  # the reading key that entry had
    newer: bool = False  # whether that reading is of a run that ended before it wrote its manifest
    loaded: tuple[DocumentMetadata, list[Grounded]] | None = None  # of a reused file, unless it failed


@dataclass
class _Planner:
    """Says what a run is to do with each file, from the file and from what the last run left. It only reads, so
    that `plan` can ask it too."""

    held: _State
    real_root: str
    config: Config
    settings: dict  # what the reading keys are made of (`_settings`)
    chosen: Settings
    before: dict[str, FileEntry]  # the last run's entries but the skipped ones, by file id
    fresh: bool
    ocr_limit_in_0_6_1: float  # see `_ocr_limit_in_0_6_1`

    def todo(self, found: Found) -> _Todo:
        config, settings = self.config, self.settings
        if found.path == OVERRIDES:  # the settings file is not a document
            read = Read(skip="unsupported")
        elif found.skipped:
            read = Read(skip=found.skipped)
        else:
            read = _read_file(found, self.held.root, self.real_root, config)
        if read.skip:
            return _Todo("skipped", read.skip, read)
        override = overrides.match(self.chosen.chunking, found.path)
        previous = self.before.get(file_id(found.path))
        # With no bytes, the file changed under every attempt to read it: it has no key and matches nothing.
        sha = hashlib.sha256(read.data).hexdigest() if read.data is not None else ""
        task = _Task(found, read, _hash(settings, read.fmt) if sha else "", 0, override)

        def again(why: str) -> _Todo:
            return _Todo("read", why, read, task)

        if previous is None:
            return again(NEW)
        if not previous.sha256:
            return again(FAILED)  # it could not even be opened
        if previous.sha256 != sha:
            return again(CHANGED)
        # What was recorded is settled for the format the reader found, which a name may not tell.
        recorded, older = task.hashed, set()
        if previous.format:
            recorded = _hash(settings, previous.format)
            older = {_key_0_6_1(settings, previous.format)}
            # a 0.3 entry (no chunking key) keeps its reading if its format's reading is unchanged
            if not previous.chunking and READING_VERSIONS.get(previous.format) == "1":
                older.add(_hash_0_3(settings, config, previous.format))
            older.discard("")
        if previous.settings not in {recorded, *older}:
            return again(OTHER_SETTINGS)
        carried = _stored(self.held, found, sha, recorded, older)
        newer = carried is not None and not _one_reading(previous, carried)
        if carried is not None and carried.settings != recorded:
            carried = _recalled(self.held, carried, self.ocr_limit_in_0_6_1)
        task.tries = _tries(carried or previous, config)
        if self.fresh:
            return again(FRESH)
        if carried is None:
            return again(LOST)
        was, carried.settings = carried.settings, recorded
        if _try_again(carried, config):
            if carried.status == "failed":
                return again(FAILED)
            task.last = carried
            return again(PARTLY)
        if carried.chunking != _chunking_key(config, override):
            return _Todo("cut", RECUT, read, task, carried, was, newer)
        loaded = None
        if carried.status != "failed":
            loaded = _load_outputs(self.held, carried)
            if loaded is None:
                return again(LOST)
        return _Todo("reused", "", read, task, carried, was, newer, loaded)


def _stored(held: _State, found: Found, sha: str, settings: str, former: set[str]) -> FileEntry | None:
    """The entry of a file's output that is still there, if it is the output of the same bytes under the same
    reading key, or under one of `former`, the keys that older releases made of the same settings. It is as it
    is stored: both its keys are for the caller to compare.

    `entry.json` is put in place with the output, so it says what that holds even when the run was interrupted
    before it wrote the manifest."""
    folder = _existing_dir(file_id(found.path), held.files)
    if folder is None:
        return None
    try:
        entry = FileEntry.model_validate_json(_read_at("entry.json", folder, 1 << 26))
        os.close(_open_file("document.json", folder))
        if (entry.path, entry.file_id, entry.sha256) != (found.path, file_id(found.path), sha):
            return None
        if entry.settings not in {settings, *former} or _chunk_ids_at(folder) != entry.chunk_ids:
            return None
    except (OSError, ValidationError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return entry


def _recalled(held: _State, stored: FileEntry, ocr_limit: float) -> FileEntry | None:
    """The `stored` entry of an older release, with what that did not record: what its document says was left
    unread, so that the file gets one more try, and the time limit that OCR had. None when the document cannot be
    read."""
    entry = stored.model_copy()
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        return None
    try:
        data = _read_at("document.json", folder)
        entry.rule = _rule_of_0_6_1(entry.rule, entry.error)
        if entry.rule != stored.rule:
            entry.attempts = 1
        if not any(f'"{rule}"'.encode() in data for rule in (*UNREAD, *_FAULTS_IN_0_6_1, "page.failed")):
            return entry  # nearly every file: its document is not parsed
        unread = _unread_in(Document.model_validate_json(data), stored=True)
    except (OSError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    if unread:
        entry.retry, entry.attempts = _retry(unread), 1
    if "ocr time" in unread:
        entry.ocr_limit = ocr_limit
    return entry


def _limits_of(engines: Sequence[OcrEngine]) -> list[tuple[OcrEngine, float]]:
    """The seconds after which engines stop by themselves. One without a limit, or that says nothing, is left out."""
    said = [(engine, getattr(engine, "timeout", None)) for engine in engines]
    return [(who, limit) for who, limit in said if isinstance(limit, (int, float)) and limit < _NO_LIMIT]


def _as_the_engines_allow(config: Config, engines: Sequence[OcrEngine]) -> Config:
    """The settings of a run, with the time that its engines really take for a page or an image at most: one that
    the caller made stops at its own `timeout`, whatever the setting says."""
    limit = max((limit for _, limit in _limits_of(engines)), default=config.ocr_timeout_seconds)
    if not limit < _NO_LIMIT:  # the setting itself
        limit = _NO_LIMIT
    if limit == config.ocr_timeout_seconds:
        return config
    return replace(config, ocr_timeout_seconds=float(limit))


def _ocr_limit_in_0_6_1(now: float, engines: Sequence[OcrEngine]) -> float:
    """The seconds that OCR had for a page or an image in 0.6.1, which did not store it: 120 for a Tesseract that
    has the time of the setting `now`, and what it has now for an engine of the caller's own."""
    if not any(getattr(engine, "by_setting", False) for engine in engines):
        return now
    own = [limit for who, limit in _limits_of(engines) if not getattr(who, "by_setting", False)]
    return max([_OCR_LIMIT_IN_0_6_1, *own])


def _waits(entry: FileEntry) -> bool:
    """Whether something of a file was left unread that another try may read."""
    return bool(entry.retry) or (entry.status == "failed" and entry.rule in BUSY)


def _allows_more(entry: FileEntry, config: Config) -> bool:
    """Whether this run allows more than the limit that a file reached when it was read."""
    now = {"file.timeout": config.file_timeout_seconds, "file.memory": config.page_memory_mb}
    if entry.status == "failed" and now.get(entry.rule, 0) > entry.limit:
        return True
    return 0 < entry.ocr_limit < config.ocr_timeout_seconds


def _allows_less(entry: FileEntry, config: Config) -> bool:
    """Whether this run allows less than the time limit that a file reached: it would only read less of it."""
    late = entry.limit if entry.status == "failed" and entry.rule == "file.timeout" else 0
    return late > config.file_timeout_seconds or entry.ocr_limit > config.ocr_timeout_seconds


def _try_again(entry: FileEntry, config: Config) -> bool:
    """Whether a file is read again although neither its bytes nor its reading key changed."""
    if entry.status == "failed" and entry.rule in TRANSIENT:
        return True
    if _allows_more(entry, config):
        return True
    return _waits(entry) and entry.attempts < TIMEOUT_TRIES and not _allows_less(entry, config)


def _tries(entry: FileEntry, config: Config) -> int:
    """How many times in a row a file that is read again, unchanged, was read already under the same limits
    and left something unread."""
    same = not _allows_more(entry, config) and not _allows_less(entry, config)
    return entry.attempts if _waits(entry) and same else 0


# ---------------------------------------------------------------- a run


def _places(pages: Sequence[int]) -> str:
    """The pages of a list as it is said ("pages 1-3, 7 and 9"), or how many images it holds."""
    if not any(pages):
        return f"{len(pages)} image{'s' if len(pages) > 1 else ''}"
    runs: list[list[int]] = []
    for page in sorted(set(pages)):
        if runs and page == runs[-1][-1] + 1:
            runs[-1].append(page)
        else:
            runs.append([page])
    parts = [part for run in runs for part in ([run] if len(run) > 2 else [[page] for page in run])]
    said = [f"{part[0]}-{part[-1]}" if len(part) > 1 else str(part[0]) for part in parts[:10]]
    more = sum(len(part) for part in parts[10:])
    said += [f"{more} more"] if more else []
    several = len(said) > 1 or "-" in said[0]
    return f"page{'s' if several else ''} {_listed(said, 'and')}"


def _listed(words: Sequence[str], last: str) -> str:
    """Words in a row, as in "a", "a and b" or "a, b and c", with `last` for "and"."""
    return f" {last} ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def _partly_read(
    entry: FileEntry,
    unread: Mapping[str, list[int]],
    config: Config,
    jobs: int,
    ocr_limit: float = 0,
    kept: str = "",
) -> str:
    """What a run says of a file that it read in part: what was left unread and why, whether the next run tries
    again, and what can help. When the reading of an earlier run is kept, `kept` says why, and `ocr_limit` is the
    time that OCR had then."""
    said, helps = [], []
    if pages := unread.get("page time"):
        said.append(
            f"{_places(pages)} ran out of time (--page-timeout is {config.page_timeout_seconds:g} seconds)"
        )
        helps.append("a longer --page-timeout (it reads every PDF again)")
    if pages := unread.get("page memory"):
        said.append(f"{_places(pages)} ran out of memory (--page-memory-mb is {config.page_memory_mb})")
        helps.append("a larger --page-memory-mb (it reads every PDF again)")
    if pages := unread.get("page"):
        said.append(f"{_places(pages)} failed (the flags in its document.json say why)")
    if pages := unread.get("page room"):
        said.append(f"the system had no room for the reader of {_places(pages)}, or killed it")
    if pages := unread.get("ocr time"):
        limit = ocr_limit or config.ocr_timeout_seconds
        is_ = "is" if limit == config.ocr_timeout_seconds else "was"
        said.append(f"OCR ran out of time on {_places(pages)} (--ocr-timeout {is_} {limit:g} seconds)")
        helps.append("a longer --ocr-timeout")
    if pages := unread.get("ocr"):
        said.append(f"OCR failed on {_places(pages)} (the flags in its document.json say why)")
    if pages := unread.get("ocr room"):
        said.append(f"the system had no room for the OCR of {_places(pages)}")
    what = f"{entry.path}: {'; '.join(said)}."
    if kept:
        what = f"{what} {kept}"
    if entry.attempts >= TIMEOUT_TRIES:
        only = _listed([*helps, "--fresh (it reads every file again)"], "or")
        return f"{what} After {entry.attempts} tries it is left as it is; only {only} tries again."
    if any(cause.endswith("room") for cause in unread):
        helps.append("a higher limit on processes, open files or memory")
    if jobs > 1 and any(cause.endswith("time") for cause in unread):
        helps.append("fewer --jobs")
    can_help = f"; {_listed(helps, 'or')} can help" if helps else ""
    return f"{what} The next run tries again{can_help}."


def _rekey(held: _State, entry: FileEntry, was: str, namer: NameReader | None, chosen: Settings) -> None:
    """Write the entry of a carried file whose stored reading key, `was`, an older release made: `entry` has
    this release's. The stamp of its names holds that key, so it gets its new form too, when it says that the
    names were made from what this run would make them from: they are not made again. What the model said is
    kept under that key as well, and is moved first. When the entry cannot be written the run goes on, as the
    next one accepts the old key too."""
    if namer is not None and entry.names:
        reader = reader_identity(namer)
        tables = chosen.confirm.get(entry.path), chosen.reject.get(entry.path)
        if entry.names == result_key(names_key(entry.sha256, was, reader), *tables):
            entry.names = result_key(names_key(entry.sha256, entry.settings, reader), *tables)
    with contextlib.suppress(OSError):
        answer = _kept_answer(held, entry.file_id)
        if answer is not None and (moved := _under_its_key(answer, entry, was)) != answer:
            _rewrite_at(held, entry.file_id, "names.json", moved)
        _rewrite_at(held, entry.file_id, "entry.json", entry.model_dump_json(indent=2).encode("utf8"))


def _copy_down(source: int, target: Path) -> None:
    """Copy the files and folders inside the folder `source` (a descriptor) into the folder
    `target`. A link is never followed."""
    with os.scandir(source) as listing:
        items = list(listing)
    for item in items:
        if item.is_symlink():
            continue
        if item.is_dir(follow_symlinks=False):
            inner = os.open(item.name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=source)
            try:
                (target / item.name).mkdir()
                _copy_down(inner, target / item.name)
            finally:
                os.close(inner)
        elif item.is_file(follow_symlinks=False):
            with os.fdopen(_open_file(item.name, source), "rb") as origin:
                with open(target / item.name, "wb") as copy:
                    shutil.copyfileobj(origin, copy)


def _copy_stored(held: _State, entry: FileEntry, out: Path) -> bytes:
    """Copy the images of a file's last output into `out`, a new private folder, and return its stored
    `document.json`: a job makes its metadata and chunks again from these. Raises if it is missing."""
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
    try:
        data = _read_at("document.json", folder)
        out.mkdir()
        images = _existing_dir("images", folder)
        if images is not None:
            try:
                (out / "images").mkdir()
                _copy_down(images, out / "images")
            finally:
                os.close(images)
        return data
    finally:
        os.close(folder)


def _rechunk(
    context: _Context, entry: FileEntry, data: bytes, out: Path, override: Override | None
) -> FileEntry:
    """Make a file's metadata and chunks again in `out` from its stored `document.json` (`data`), without
    reading the file. Raises if that is not valid: the file is then read again. Returns the entry with its new
    chunking key, strategy, chunk ids and counts."""
    failed, lines = entry.status == "failed", entry.counts.get("lines", 0)
    made = context.write(_write_stored, data, out, override, entry.path, failed, lines=lines)
    renewed = entry.model_copy(deep=True)
    renewed.names = renewed.labels = ""  # the new metadata has no names: the pass runs again
    renewed.chunking = _chunking_key(context.config, override)
    renewed.chunk_ids = made.chunk_ids
    if not failed:
        renewed.strategy = made.strategy
        renewed.counts = {**made.counts, "chunks": len(made.chunk_ids)}
    return renewed


def _load_outputs(held: _State, entry: FileEntry) -> tuple[DocumentMetadata, list[Grounded]] | None:
    """A file's metadata and file mentions, from its folder; None if either is missing or not valid."""
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        return None
    try:
        meta = DocumentMetadata.model_validate_json(_read_at("metadata.json", folder, 1 << 28))
        found = TypeAdapter(list[Grounded]).validate_json(_read_at("mentions.json", folder, 1 << 28))
    except (OSError, ValidationError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return meta, found


def _copy_into(source: str, destination: int) -> None:
    """Copy the files and folders of the private folder `source` into the folder `destination`
    (a descriptor), made private."""
    with os.scandir(source) as listing:
        for item in list(listing):
            if item.is_symlink():
                continue
            if item.is_dir(follow_symlinks=False):
                os.mkdir(item.name, _PRIVATE_DIR, dir_fd=destination)
                inner = os.open(item.name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=destination)
                try:
                    _copy_into(item.path, inner)
                finally:
                    os.close(inner)
            elif item.is_file(follow_symlinks=False):
                fd = os.open(
                    item.name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW,
                    _PRIVATE_FILE,
                    dir_fd=destination,
                )
                with open(item.path, "rb") as origin, os.fdopen(fd, "wb") as target:
                    shutil.copyfileobj(origin, target)


def _install(held: _State, out: Path, entry: FileEntry) -> None:
    """Put a file's output in `files/<id>`: copied into `tmp/`, then renamed over the old one."""
    (out / "entry.json").write_text(entry.model_dump_json(indent=2), encoding="utf8")
    _remove_at(entry.file_id, held.tmp)
    os.mkdir(entry.file_id, _PRIVATE_DIR, dir_fd=held.tmp)
    inner = os.open(entry.file_id, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=held.tmp)
    try:
        _copy_into(os.fspath(out), inner)
    finally:
        os.close(inner)
    _remove_at(entry.file_id, held.files)
    os.rename(entry.file_id, entry.file_id, src_dir_fd=held.tmp, dst_dir_fd=held.files)


def _sweep(held: _State, live: set[str]) -> None:
    """Remove what is in `files/` and is not a live file's folder."""
    with os.scandir(held.files) as listing:
        names = [item.name for item in listing]
    for name in names:
        if name not in live:
            _remove_at(name, held.files)


def _present(manifest: Manifest | None) -> dict[str, FileEntry]:
    """The entries of the files that were not skipped, by id. A skipped one can have the path of another, and so
    its id: a name that is not UTF-8 is shown as another file may be called."""
    return {e.file_id: e for e in manifest.files if e.status != "skipped"} if manifest else {}


def _differs(was: FileEntry, now: FileEntry, former: str = "") -> bool:
    """Whether what a file's chunks are made from, its status or their ids changed. `former` is the reading key
    that an older release made of this run's settings: it counts as the new one."""
    same_key = was.settings == now.settings or was.settings == (former or None)
    rest = (was.sha256, was.chunking, was.status, was.chunk_ids)
    return not same_key or rest != (now.sha256, now.chunking, now.status, now.chunk_ids)


def _one_reading(was: FileEntry, now: FileEntry) -> bool:
    """Whether two entries of a file tell of the same reading, cut in the same way: a file that is read again
    because something was left unread has another number of tries."""

    def told(entry: FileEntry) -> tuple:
        return entry.retry, entry.attempts, entry.ocr_limit, entry.counts

    return told(was) == told(now) and not _differs(was, now, former=was.settings)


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
    same: Mapping[str, str] = MappingProxyType({}),
    altered: set[str] = frozenset(),
) -> Changes:
    """What differs. Without a last manifest everything is added, and `leftover` (ids found in
    the folders of an earlier run) that are not in the new set are the chunks removed. `relabelled`
    holds the chunks whose `issuer` or `parties` differ from the last run's: they are in
    `chunks_changed` unless they are new, though their file's content did not change. `same` gives, by
    file id, the reading key that an older release made of this run's settings: it counts as the new one.
    `altered` holds the ids of the files whose chunks say something else though none of this differs."""
    before, after = _present(old), _present(new)

    def differs(key: str) -> bool:
        return key in altered or _differs(before[key], after[key], same.get(key, ""))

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


class _Hashed:
    """What is written to `handle`, with its SHA-256."""

    def __init__(self, handle):
        self._handle = handle
        self.sha256 = hashlib.sha256()

    def write(self, data: bytes) -> int:
        self.sha256.update(data)
        return self._handle.write(data)


def _write_chunks(held: _State, entries: list[FileEntry], notes: list[str]) -> None:
    """Write the folder's `chunks.jsonl`, and bring its keyword index up to date.

    The index is made while the chunks are still a part file. From when they are in place until the manifest is,
    the folder cannot be opened, and making the index of many chunks takes seconds."""
    copy, part = _copy_chunks(held, entries), None

    def write_to(handle) -> None:
        nonlocal part
        hashed = _Hashed(handle)
        copy(hashed)
        handle.flush()
        with _no_index_is_a_note(notes):
            part = _index_words(held, "chunks.jsonl.part", hashed.sha256.hexdigest())

    _write_file(held, "chunks.jsonl", write_to)
    if part is not None:
        with _no_index_is_a_note(notes):
            folder = _open_dir(keyword.INDEX, held.state)
            try:
                os.replace(part, keyword.NAME, src_dir_fd=held.tmp, dst_dir_fd=folder)
            finally:
                os.close(folder)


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


def _check_room() -> None:
    """Stop a run that could open hardly any more files before it judges one. The libraries that read would seem
    to be missing, so it would read every file again, and fail on each for want of a pipe to its reader."""
    free = free_files()
    if free is not None and free < FILES_A_JOB:
        raise FolderError(
            f"This process can open only {free} more files, and a run needs {FILES_A_JOB}. Nothing was read or "
            "written. Raise its limit on open files (ulimit -n), or close some."
        )


def _load_overrides(root: int, config: Config) -> Settings:
    """The overrides in `ragnaroq.toml` at the folder's root, opened from the folder's descriptor
    and never through a link. No file means no overrides; a link, anything that is not a plain
    file, text that is not UTF-8 or TOML, or a bad override stops the run, naming the line."""
    try:
        fd = _open_file(OVERRIDES, root)
    except FileNotFoundError:
        return Settings()
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK):
            raise FolderError(
                f"{OVERRIDES} is a symbolic link, so it was not read. Replace it with the file itself."
            ) from None
        raise FolderError(f"{OVERRIDES} is not a plain file, so it was not read.") from None
    with os.fdopen(fd, "rb") as handle:
        data = handle.read(OVERRIDES_LIMIT + 1)
    if len(data) > OVERRIDES_LIMIT:
        raise FolderError(f"{OVERRIDES} is larger than {OVERRIDES_LIMIT} bytes.")
    try:
        text = data.decode("utf-8-sig")  # a byte-order mark, as some editors write, is not text
    except UnicodeDecodeError:
        raise FolderError(f"{OVERRIDES} is not UTF-8 text.") from None
    try:
        return overrides.load_settings(text, chunk_chars=config.chunk_chars)
    except OverrideError as error:
        raise FolderError(f"{OVERRIDES}: {error}") from None


def supported() -> bool:
    """Whether `index` runs on this system: it needs os.fwalk and POSIX file locks (Linux and macOS)."""
    return os.name == "posix" and hasattr(os, "fwalk")


def index(
    root: Path | str,
    config: Config,
    *,
    engines: Sequence[OcrEngine] | None = None,
    third_reader: LineReader | None = None,
    describer=None,
    namer: NameReader | None = None,
    fresh: bool = False,
    progress: Callable[[str, str], None] | None = None,
    each: Callable[[FileEntry, Step], None] | None = None,
) -> IndexReport:
    """Index the folder `root` (see the module's docstring). `engines=None` uses the OCR
    engines installed here; `[]` reads text layers only. `describer` (off by default) writes a
    sentence for each image, kept as a label. `namer` (off by default) names each document's issuer
    and parties from its stored reading. `fresh` reads every file again. When a file is done, `each` is
    called with its entry and its step, and `progress` with its path and its status."""

    def tell(entry: FileEntry, step: Step) -> None:
        if progress:
            progress(entry.path, entry.status)
        if each:
            each(entry, step)

    if not supported():
        raise FolderError(UNSUPPORTED)
    _check_room()
    root = Path(root)
    with contextlib.ExitStack() as stack:
        try:
            root_fd = os.open(root, os.O_RDONLY | _DIRECTORY)
        except OSError:
            raise FolderError(f"{root} is not a folder.") from None
        stack.callback(os.close, root_fd)
        chosen = _load_overrides(root_fd, config)  # a mistake stops the run before anything is written
        state = _open_state(root_fd)
        stack.callback(os.close, state)
        stack.callback(os.close, _lock(state))  # the lock goes with it
        files = _open_dir("files", state)
        stack.callback(os.close, files)
        _remove_at("tmp", state)  # what an interrupted run left
        tmp = _open_dir("tmp", state)
        stack.callback(os.close, tmp)
        held = _State(root_fd, state, files, tmp)
        return _run(
            held,
            os.path.realpath(root),
            config,
            engines,
            third_reader,
            describer,
            fresh,
            tell,
            chosen,
            namer,
        )


def plan(
    root: Path | str,
    config: Config,
    *,
    engines: Sequence[OcrEngine] | None = None,
    third_reader: LineReader | None = None,
    describer=None,
    namer: NameReader | None = None,
    fresh: bool = False,
) -> Plan:
    """What `index` with the same options would do with each file of the folder `root`, and why. It reads every
    file, to tell whether it changed, and writes nothing: a folder that was never indexed gets no `.ragnaroq`,
    and a run that is under way goes on. Two things it cannot tell: that the stored reading of a file to be cut
    again is damaged, so that the file is read after all, and how much there is to name."""
    if not supported():
        raise FolderError(UNSUPPORTED)
    _check_room()
    root, notes = Path(root), []
    with contextlib.ExitStack() as stack:
        try:
            root_fd = os.open(root, os.O_RDONLY | _DIRECTORY)
        except OSError:
            raise FolderError(f"{root} is not a folder.") from None
        stack.callback(os.close, root_fd)
        chosen = _load_overrides(root_fd, config)
        held, old = _State(root_fd, -1, -1, -1), None
        state = _open_state(root_fd, make=False)
        if state is not None:
            stack.callback(os.close, state)
            held.state = state
            files = _existing_dir("files", state)
            if files is not None:
                stack.callback(os.close, files)
                held.files = files
            old = _load_manifest(held, notes)
        if engines is None:
            engines = available(config.languages, timeout=config.ocr_timeout_seconds)
        engines = list(engines)
        config = _as_the_engines_allow(config, engines)
        settings = _settings(config, engines, third_reader, describer)
        before = _present(old)
        had = _ocr_limit_in_0_6_1(config.ocr_timeout_seconds, engines)
        planner = _Planner(held, os.path.realpath(root), config, settings, chosen, before, fresh, had)
        steps = []
        for found in walk(root_fd):
            todo = planner.todo(found)
            steps.append(Step(path=found.path, action=todo.action, why=todo.why))
        steps.sort(key=lambda step: step.path)
        indexed = {step.path for step in steps if step.action != "skipped"}
        was = sorted(entry.path for entry in before.values())
        if namer is not None:
            _unapplied_notes(chosen, indexed, notes)
        else:
            _stage_off_note(chosen, notes)
            named = sum(bool(entry.labels) for entry in before.values() if entry.path in indexed)
            if named:
                have = "1 file has an issuer or parties on its chunks"
                if named > 1:
                    have = f"{named:,} files have an issuer or parties on their chunks"
                notes.append(f"{have}, which a run without --semantic takes off.")
    return Plan(steps=steps, removed=[path for path in was if path not in indexed], notes=notes)


def _write_folder_files(
    held: _State,
    entries: list[FileEntry],
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]],
    groups: Groups | None = None,
) -> None:
    """`metadata.json`, `chunking-plan.json` and `chunking-plan.md`, from every ok and review file's
    entry and file mentions. A failed or skipped file is in the catalogue only."""
    documents, mentions, catalogue = [], {}, []
    for entry in entries:  # in path order
        loaded = outputs.get(entry.file_id)
        title, kind = "", ""
        if loaded is not None:
            meta, found = loaded
            documents.append(meta)
            mentions[meta.path] = found
            title, kind = meta.title.text, meta.kind.value
        catalogue.append(CatalogueEntry(path=entry.path, title=title, kind=kind, status=entry.status))
    master = folder_metadata(documents, mentions, catalogue, groups)
    _write_file(
        held, "metadata.json", lambda h: h.write(master.model_dump_json(indent=2, by_alias=True).encode())
    )
    plan = TypeAdapter(list[PlanEntry]).dump_json(plan_entries(documents), indent=2)
    _write_file(held, "chunking-plan.json", lambda h: h.write(plan))
    _write_file(held, "chunking-plan.md", lambda h: h.write(plan_markdown(documents).encode()))


_TABLES_OFF = "ragnaroq.toml: {tables} not applied, because the names stage is off (pass --semantic)."
_NAMES_FAILURES = ("names.timeout", "names.failed", "names.budget")


def _stage_off_note(chosen: Settings, notes: list[str]) -> None:
    tables = [f"[{name}]" for name in ("names", "confirm", "reject") if getattr(chosen, name)]
    if not tables:
        return
    listed = tables[0] if len(tables) == 1 else f"{', '.join(tables[:-1])} and {tables[-1]}"
    notes.append(_TABLES_OFF.format(tables=f"{listed} {'is' if len(tables) == 1 else 'are'}"))


def _unapplied_notes(chosen: Settings, named: set[str], notes: list[str]) -> None:
    """A `[confirm]` or `[reject]` for a path that is not an ok or review file of this run. A key
    holding `*`, `?` or `[` is still the one path it spells, so its note says a key is not a pattern."""
    for table in ("confirm", "reject"):
        for path in getattr(chosen, table):
            if path not in named:
                hint = " (a key is an exact path, not a pattern)" if any(c in path for c in "*?[") else ""
                notes.append(
                    f"ragnaroq.toml line {chosen.line_of(table, path)}: {path} is not a file of the folder "
                    f"that was read; its [{table}] is not applied{hint}."
                )


def _stamp(held: _State, entry: FileEntry, value: str) -> None:
    """Make `value` the file's `names`: in its `entry.json` first, then in the entry the run holds."""
    if entry.names != value:
        stamped = entry.model_copy(update={"names": value})
        _rewrite_at(held, entry.file_id, "entry.json", stamped.model_dump_json(indent=2).encode("utf8"))
        entry.names = value


def _name_files(
    held: _State,
    entries: list[FileEntry],
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]],
    chosen: Settings,
    namer: NameReader | None,
    config: Config,
    notes: list[str],
    former: Mapping[str, str] = MappingProxyType({}),
) -> None:
    """The names pass: after the files are read and before the folder's files are written, each ok or
    review file whose `names` is not what it should be is named again from its stored `document.json`
    (never the original), or, with no namer, has its names taken off. The model is asked only when
    `names.json` holds no answer for the file's names key; editing `[confirm]` or `[reject]` only
    grounds the cached answer again. `names` says what `metadata.json` was made from: a final outcome
    stamps the expected value, anything else (timeout, failure, spent budget, a file that could not be
    made, an interrupted run) leaves `RETRY`, so the next run acts on the file with or without a namer.
    Three tiers, path order within each: files not RETRY; RETRY files the budget skipped (their
    metadata holds only `names.budget`); every other RETRY file. A document that fails every run then
    alternates between the last two tiers and cannot spend the budget before the rest have been tried.
    `former` gives, by file id, the reading key an older release made of the same settings: an answer kept
    under it still counts."""
    named = {entry.path for entry in entries if entry.status in ("ok", "review")}
    if namer is None:
        _stage_off_note(chosen, notes)
    else:
        _unapplied_notes(chosen, named, notes)
    identity = reader_identity(namer) if namer is not None else None

    def turn(entry: FileEntry) -> int:
        """Tier 1: not RETRY. Tier 2: RETRY whose metadata holds only `names.budget` (skipped, never
        failed). Tier 3: every other RETRY."""
        if entry.names != RETRY:
            return 0
        rules = {flag.rule for flag in outputs[entry.file_id][0].flags if flag.rule.startswith("names.")}
        return 1 if rules == {"names.budget"} else 2

    todo = [e for e in entries if e.status in ("ok", "review") and e.file_id in outputs]
    todo.sort(key=turn)  # stable: path order within each turn
    budget = Budget(config.names.budget_seconds)
    unread = 0
    for entry in todo:
        expected = ""
        if namer is not None:
            key = names_key(entry.sha256, entry.settings, identity)
            expected = result_key(key, chosen.confirm.get(entry.path), chosen.reject.get(entry.path))
        if entry.names == expected:
            continue
        try:
            was = former.get(entry.file_id, "")
            flags = _name_one(
                held, entry, outputs, chosen, namer, identity, expected, config, budget, notes, was
            )
        except OSError as error:  # one file's names never stop the run
            notes.append(
                f"the names of {entry.path} could not be written ({error.strerror or error}); "
                "they are tried again next run"
            )
            unread += namer is not None and _mark_failed(held, entry, outputs, error)
            continue
        except Exception as error:
            notes.append(
                f"the names of {entry.path} could not be made ({error}); they are tried again next run"
            )
            unread += namer is not None and _mark_failed(held, entry, outputs, error)
            continue
        unread += any(flag.rule in _NAMES_FAILURES for flag in flags)
    if unread:
        notes.append(f"{unread} documents could not be read by the names model.")


def _labels_of(groups: Groups, meta: DocumentMetadata) -> tuple[list[str], list[str], str]:
    """The two lists a document's chunks carry (after the `CHUNK_LIST_LIMIT` cut) and their key; `""`
    for two empty lists, as a file that was never named has no `names`."""
    issuer, parties = (values[:CHUNK_LIST_LIMIT] for values in groups.labels(meta))
    return issuer, parties, labels_key(issuer, parties) if issuer or parties else ""


def _carries_the_keys(held: _State, entry: FileEntry) -> bool:
    """Whether the first chunk of the file's `chunks.jsonl` has the `issuer` and `parties` keys: a
    0.4.0 chunk has neither, and a file with no labels is told apart from one of those by this."""
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
    try:
        with os.fdopen(_open_file("chunks.jsonl", folder, single=True), "rb") as source:
            first = json.loads(source.readline() or b"{}")
    finally:
        os.close(folder)
    meta = first.get("metadata") if isinstance(first, dict) else None
    return isinstance(meta, dict) and "issuer" in meta and "parties" in meta


def _relabel(
    held: _State,
    entries: list[FileEntry],
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]],
    groups: Groups,
    before: dict[str, FileEntry],
    carried: set[str],
    notes: list[str],
) -> set[str]:
    """The relabel pass: each ok or review file whose chunks do not carry the group names of its
    confirmed values has the `issuer` and `parties` keys of its `chunks.jsonl` set (nothing else in
    a chunk changes, and no file is read), then its `labels` stamped in `entry.json`. Returns the
    ids of the chunks to list as changed: every chunk of a file whose labels in the last manifest
    (`""` for a file new to it) differ from its labels now, and, for a file in `carried` (neither read
    again nor re-chunked this run, so its chunk bytes are a run's output, possibly an interrupted one),
    every chunk whose bytes this pass changed. For any other file the chunks start fresh, and only the
    comparison with the last manifest says what consumers hold.
    The writes: `labels` `RETRY` in `entry.json`, then `chunks.jsonl` (only if its bytes change), then
    `entry.json` with the key, so an interruption anywhere leaves `RETRY` and the next run acts."""
    relabelled: set[str] = set()
    for entry in entries:
        if entry.status not in ("ok", "review") or entry.file_id not in outputs or not entry.chunk_ids:
            continue
        issuer, parties, digest = _labels_of(groups, outputs[entry.file_id][0])
        try:
            if entry.labels != digest or (digest == "" and not _carries_the_keys(held, entry)):
                folder = _existing_dir(entry.file_id, held.files)
                if folder is None:
                    raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
                try:
                    with os.fdopen(_open_file("chunks.jsonl", folder, single=True), "rb") as source:
                        text = source.read().decode("utf8")
                finally:
                    os.close(folder)
                text, changed = relabel_jsonl(text, list(issuer), list(parties))
                retry = entry.model_copy(update={"labels": RETRY})
                _rewrite_at(held, entry.file_id, "entry.json", retry.model_dump_json(indent=2).encode("utf8"))
                if entry.file_id in carried:
                    relabelled.update(changed)
                if changed:
                    _rewrite_at(held, entry.file_id, "chunks.jsonl", text.encode("utf8"))
                stamped = entry.model_copy(update={"labels": digest})
                _rewrite_at(
                    held, entry.file_id, "entry.json", stamped.model_dump_json(indent=2).encode("utf8")
                )
                entry.labels = digest
        except (OSError, ValueError) as error:
            notes.append(
                f"the chunks of {entry.path} could not be relabelled ({getattr(error, 'strerror', None) or error}); "
                "they are tried again next run"
            )
            # what its chunks.jsonl now holds is not known, so the manifest says RETRY (the next run acts on
            # it) and every chunk is listed: listing a chunk that did not change is safe, missing one is not
            entry.labels = RETRY
            relabelled.update(entry.chunk_ids)
            continue
        last = before[entry.file_id].labels if entry.file_id in before else ""
        if last != entry.labels:
            relabelled.update(entry.chunk_ids)
    return relabelled


def _mark_failed(held, entry, outputs, error: Exception) -> bool:
    """After a failure while naming `entry`, record it in `metadata.json` as best it can: the names go and
    a `names.failed` flag says why, so the next run puts the file in the last tier (R22 b) even when its
    `names.json` can never be written. The stamp stays `RETRY`. True when the flag was written."""
    meta, found = outputs[entry.file_id]
    reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
    flag = Flag(
        rule="names.failed",
        severity="review",
        message=f"The names could not be stored ({type(error).__name__}: {reason}); they are tried again next run.",
    )
    keep = [f for f in meta.flags if not f.rule.startswith("names.")]
    update = {
        "issuers": [],
        "parties": [],
        "proposed": [],
        "aliases": [],
        "places": [],
        "flags": [*keep, flag],
    }
    renewed = meta.model_copy(update=update)
    try:
        _rewrite_at(held, entry.file_id, "metadata.json", renewed.model_dump_json(indent=2).encode("utf8"))
    except OSError:
        return False
    outputs[entry.file_id] = (renewed, found)
    return True


def _name_one(
    held, entry, outputs, chosen, namer, identity, expected, config, budget, notes, former=""
) -> list:
    """Name one file (see `_name_files`); returns the flags its metadata now carries. The writes go in
    this order: `entry.json` with `RETRY`, then `names.json` and `metadata.json` (each only if it
    changed), then `entry.json` with the final value, so an interruption anywhere leaves `RETRY`."""
    confirm, reject = chosen.confirm.get(entry.path), chosen.reject.get(entry.path)
    meta, found = outputs[entry.file_id]
    keep = [flag for flag in meta.flags if not flag.rule.startswith("names.")]
    _stamp(held, entry, RETRY)
    final = True
    written = cached = stored = None
    if namer is None:  # the stage is off: the names go, `names.json` stays for when it is on again
        update = {"issuers": [], "parties": [], "proposed": [], "aliases": [], "places": [], "flags": keep}
    else:
        folder = _existing_dir(entry.file_id, held.files)
        if folder is None:
            raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
        try:
            document = Document.model_validate_json(_read_at("document.json", folder, 1 << 30))
            try:
                cached = Cached.from_json(_read_at("names.json", folder, NAMES_LIMIT))
            except OSError as error:  # none there, or not a plain file: nothing is cached
                _unless_full(error)
                cached = None
        finally:
            os.close(folder)
        key = names_key(entry.sha256, entry.settings, identity)
        stored = cached
        if cached is not None and former and cached.key == names_key(entry.sha256, former, identity):
            cached = replace(cached, key=key)  # the same reading, under the key an older release gave it
        names, written = run_stage(
            document,
            namer,
            config.names,
            key=key,
            cached=cached,
            budget=budget,
            confirm=confirm,
            reject=reject,
        )
        for _, text, reason in names.unconfirmed:
            line = chosen.line_of("confirm", entry.path)
            notes.append(
                f'ragnaroq.toml line {line}: "{text}" is {reason} in {entry.path}; it is not confirmed.'
            )
        update = {
            "issuers": names.issuers,
            "parties": names.parties,
            "proposed": names.proposed,
            "aliases": names.aliases,
            "places": names.places,
            "flags": [*keep, *names.flags],
        }
        final = written is not None and written.failure is None
        if written is not None and written != stored:
            _rewrite_at(held, entry.file_id, "names.json", written.to_json())
    renewed = meta.model_copy(update=update)
    if renewed != meta:
        _rewrite_at(held, entry.file_id, "metadata.json", renewed.model_dump_json(indent=2).encode("utf8"))
        outputs[entry.file_id] = (renewed, found)
    if final:
        _stamp(held, entry, expected)
    return renewed.flags


def _run(
    held: _State,
    real_root,
    config,
    engines,
    third_reader,
    describer,
    fresh,
    each,
    chosen: Settings,
    namer: NameReader | None = None,
) -> IndexReport:
    started, notes = time.monotonic(), []
    if engines is None:
        engines = available(config.languages, timeout=config.ocr_timeout_seconds)
    engines = list(engines)
    config = _as_the_engines_allow(config, engines)
    old = _load_manifest(held, notes)
    leftover = set() if old else _leftover_ids(held)
    before = _present(old)
    settings = _settings(config, engines, third_reader, describer)
    had = _ocr_limit_in_0_6_1(config.ocr_timeout_seconds, engines)
    planner = _Planner(held, real_root, config, settings, chosen, before, fresh, had)
    entries: list[FileEntry] = []
    steps: list[Step] = []
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]] = {}  # of the ok and review files
    kept: set[str] = set()  # files carried from the last run, neither read again nor re-chunked
    altered: set[str] = set()  # files whose chunks say something else than the last run's (see `compare`)
    said: dict[str, list[str]] = {}  # by file id, what to note of a file
    crowded: list[tuple[int, str]] = []  # how many jobs the system had no room for, and what it said
    undescribed = 0  # images the describer failed on

    def done(made: tuple[FileEntry, Step]) -> None:  # in the order of the walk
        entry, step = made
        entries.append(entry)
        steps.append(step)
        notes.extend(said.pop(entry.file_id, ()))
        if each:
            with contextlib.suppress(OSError):  # a closed pipe, a full disk: reporting is not the work
                each(entry, step)

    def settled(entry: FileEntry, *, required: bool) -> FileEntry:
        """Keep the metadata of an ok or review file that was just made for the folder's files. One that was
        only cut again and cannot be read back (`required`) is read by the caller; one that was read is left
        out of them, with a note."""
        if entry.status in ("ok", "review"):
            loaded = _load_outputs(held, entry)
            if loaded is not None:
                outputs[entry.file_id] = loaded
            elif required:
                raise OSError(errno.EIO, f"the metadata of {entry.path} cannot be read")
            else:
                note = f"The metadata of {entry.path} could not be read; it is not in metadata.json."
                said.setdefault(entry.file_id, []).append(note)
        return entry

    readers = [reader for reader in (*engines, third_reader, describer) if reader is not None]
    slots = Slots(jobs_for(config, readers))
    # With isolation off, PDFs are read in this process, by a library that takes one thread at a time.
    jobs = slots.jobs if config.isolate_pages else 1

    def context() -> _Context:
        writer = Writer() if line.jobs > 1 else None
        worker = FileReader(config, packed=line.jobs > 1)
        return _Context(config, engines, third_reader, worker, settings, describer, slots, writer)

    contexts = _Contexts(context)
    # The processes go before the private folders: they hold open files, and to remove a folder takes one.
    with (
        _Private() as private,
        contextlib.closing(contexts),
        Line(jobs, slots, "ragnaroq-file", done) as line,
    ):

        def install(entry: FileEntry, out: Path, *, required: bool = False) -> FileEntry:
            was, former = before.get(entry.file_id), _key_0_6_1(settings, entry.format)
            if was is not None and not _differs(was, entry, former):
                if _says_otherwise(held, was, entry, out):
                    altered.add(entry.file_id)
            answer = _kept_answer(held, entry.file_id)
            if answer is not None:
                (out / "names.json").write_bytes(_under_its_key(answer, entry, former))
            _install(held, out, entry)
            private.drop(out)
            return settled(entry, required=required)

        def timed(step: Step, work: Callable[[_Context], _Done]) -> Callable[[], _Done]:
            jobs = slots.jobs

            def timing() -> _Done:
                began = time.monotonic()
                try:
                    with contexts.one() as context:
                        made = work(context)
                except Exception as error:
                    if jobs == 1 or not no_room(error):
                        raise
                    made = _Done(None, crowded=say(error))
                step.seconds = time.monotonic() - began
                return made

            return timing

        def make_room(jobs: int, why: str) -> None:
            """Wait for the other jobs, let go of their processes, and go on with fewer than `jobs`."""
            crowded.append((jobs, why.rstrip(".")))
            line.narrow(jobs)
            contexts.restart()
            private.clear()

        def install_read(step: Step, done: _Done, out: Path) -> tuple[FileEntry, Step]:
            nonlocal undescribed
            step.unchecked_pages = done.unchecked
            if done.note:
                said[done.entry.file_id] = [done.note]
            entry = install(done.entry, out)
            undescribed += done.undescribed
            return entry, step

        # The three below give the work that a job does for a file, and what finishes it in this thread.

        def reading(task: _Task, step: Step) -> tuple[Callable[[], _Done], Callable]:
            out = private.new()

            def work(context: _Context) -> _Done:
                if task.last is None:
                    return _read_one(context, task, out)
                return _read_again(context, held, task, out)

            return timed(step, work), lambda made: install_read(step, made, out)

        def cutting(
            task: _Task, step: Step, carried: FileEntry, data: bytes, out: Path
        ) -> tuple[Callable[[], _Done], Callable]:
            def finish(made: _Done) -> tuple[FileEntry, Step]:
                if made.cut:
                    try:
                        return install(made.entry, out, required=True), step
                    except Exception as error:
                        _unless_short(error)
                        # what was just written cannot be used: read the file, here and now
                        again = private.new()
                        made = timed(step, lambda context: _read_one(context, task, again))()
                        if made.entry is None:  # nor is there room for that
                            raise MemoryError(made.crowded) from None
                else:  # the stored document was not valid
                    again = out
                step.action, step.why = "read", LOST
                return install_read(step, made, again)

            return timed(step, lambda context: _cut_one(context, task, carried, data, out)), finish

        def begun(path: str, todo: _Todo) -> tuple[Callable[[], _Done] | None, object]:
            """Or None and the result, when the file needs no work."""
            identity, task, carried = file_id(path), todo.task, todo.carried
            step = Step(path=path, action=todo.action, why=todo.why)
            said.pop(identity, None)  # of an earlier try, which found no room
            if todo.action == "skipped":
                size = todo.read.size
                left = FileEntry(path=path, file_id=identity, bytes=size, status="skipped", skipped=todo.why)
                return None, (left, step)
            if todo.action == "read":
                return reading(task, step)
            try:
                if todo.action == "cut":
                    out = private.new()
                    data = _copy_stored(held, carried, out)
                else:
                    if todo.was != carried.settings:
                        _rekey(held, carried, todo.was, namer, chosen)
                    if todo.loaded is not None:
                        outputs[identity] = todo.loaded
                    kept.add(identity)
                    if carried.chunk_ids and todo.newer:
                        altered.add(identity)  # by a run that was interrupted before it could list it
            except Exception as error:  # its stored output cannot be used: the file is read again
                _unless_short(error)
                step.action, step.why = "read", LOST
                return reading(task, step)
            if todo.action == "cut":
                return cutting(task, step, carried, data, out)
            return None, (carried, step)

        def begin(path: str, todo: _Todo) -> tuple[Callable[[], _Done] | None, object]:
            """The same, for a run whose jobs may leave each other no room. When the system had none for this
            file, it is begun again once the other jobs have ended, and done by itself in this thread."""
            jobs = slots.jobs
            try:
                work, finish = begun(path, todo)
            except (MemoryError, OSError) as error:
                if jobs == 1 or not no_room(error):
                    raise
                make_room(jobs, say(error))
                return begin(path, todo)
            if work is None or jobs == 1:
                return work, finish

            def finish_or_again(made: _Done | MemoryError) -> tuple[FileEntry, Step]:
                crowded = say(made) if isinstance(made, MemoryError) else made.crowded
                if not crowded:
                    try:
                        return finish(made)
                    except (MemoryError, OSError) as error:
                        if not no_room(error):
                            raise
                        crowded = say(error)
                make_room(jobs, crowded)
                work, again = begin(path, todo)
                return again(work()) if work else again

            return work, finish_or_again

        def listed() -> Iterator[Found]:
            """`walk`, begun again when a folder cannot be opened beside the files of the other jobs. (An error that
            comes of a file it gives is not raised in here.)"""
            given: Counter[tuple[str, str]] = Counter()  # two files can be shown as one path: see `_shown`
            while True:
                before = given.copy()
                try:
                    for found in walk(held.root):
                        one = found.path, found.skipped
                        if before[one]:
                            before[one] -= 1
                        else:
                            given[one] += 1
                            yield found
                    return
                except OSError as error:
                    if slots.jobs == 1 or not no_room(error):
                        raise
                    make_room(slots.jobs, say(error))

        def look_at(found: Found) -> _Todo:
            while True:
                try:
                    return planner.todo(found)
                except (MemoryError, OSError) as error:
                    if slots.jobs == 1 or not no_room(error):
                        raise
                    make_room(slots.jobs, say(error))

        def start(found: Found) -> None:
            work, finish = begin(found.path, look_at(found))
            if work is None:
                line.put(finish)
            else:
                line.add(work, finish)

        for found in listed():
            line.room()  # before its bytes are read, so no more files are held than are worked on
            start(found)

    if crowded:
        most, why = crowded[0]
        notes.append(
            f"The system had no room for {most} jobs at once ({why}). The run went on with {slots.jobs}, which "
            "gives the same result, only later."
        )
    if undescribed:
        notes.append(f"{undescribed} images could not be described by the model.")
    entries.sort(key=lambda entry: entry.path)
    steps.sort(key=lambda step: step.path)
    former = {entry.file_id: _key_0_6_1(settings, entry.format) for entry in entries if entry.format}
    _name_files(held, entries, outputs, chosen, namer, config, notes, former)
    # Confirmed values and [names] only; with no namer there are no values, and [names] does nothing.
    ordered = [outputs[entry.file_id][0] for entry in entries if entry.file_id in outputs]
    groups = group(ordered, chosen.names if namer is not None else {})
    relabelled = _relabel(held, entries, outputs, groups, before, kept, notes)
    if old is not None and old.schema_version != MANIFEST_VERSION:
        # An upgrade: every chunk gains keys. The manifest is written last, so a run that resumes an
        # interrupted upgrade still finds the old version here, and lists every chunk again, those it had
        # already relabelled too (their bytes no longer change). Listing a chunk twice is safe.
        relabelled |= {chunk_id for entry in entries for chunk_id in entry.chunk_ids}
    manifest = Manifest(files=entries)
    changes = compare(old, manifest, leftover, relabelled, former, altered)
    _write_chunks(held, entries, notes)
    _write_file(held, "changes.json", lambda h: h.write(changes.model_dump_json(indent=2).encode()))
    _write_folder_files(held, entries, outputs, groups)
    _write_file(held, "manifest.json", lambda h: h.write(manifest.model_dump_json(indent=2).encode()))
    _sweep(held, {entry.file_id for entry in entries if entry.status != "skipped"})
    _remove_at("tmp", held.state)
    failed = sum(entry.status == "failed" for entry in entries)
    review = any(entry.status == "review" for entry in entries)
    return IndexReport(
        manifest=manifest,
        changes=changes,
        failed=failed,
        needs_review=review,
        notes=notes,
        steps=steps,
        seconds=time.monotonic() - started,
    )


__all__ = [
    "Changes",
    "FileEntry",
    "FolderError",
    "IndexReport",
    "Manifest",
    "Plan",
    "Step",
    "compare",
    "file_id",
    "index",
    "plan",
]
