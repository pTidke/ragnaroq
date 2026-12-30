"""What a run keeps: the `.ragnaroq` folder, and the entry of each file in it.

`.ragnaroq` is opened once and its descriptor held. `files/` and `tmp/` are opened from it, and every read, write,
rename and removal inside it names a file relative to one of those descriptors, never following a link.

With `--state-dir`, a folder elsewhere takes the place of `.ragnaroq`, and holds the same. Its `folder.json` says
which folder it is the index of."""

import contextlib
import errno
import hashlib
import json
import os
import shutil
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError, model_serializer

from .. import __version__
from ..decisions import REVIEW
from ..export.chunks import NAMESPACE
from ..isolation import no_room
from ..model import Model
from ..semantic.model import DocumentMetadata, Grounded

MANIFEST_VERSION = "0.4.2"
READABLE_MANIFESTS = ("0.3.0", "0.4.0", "0.4.1", MANIFEST_VERSION)  # an older one is upgraded in place
STATE = ".ragnaroq"
PICTURES_FILE = "pictures.json"  # of a page: what the pictures beside it were (`FileEntry.pictures`)
MARK = "folder.json"  # in an index that is not in its folder: `{"folder": the path of that folder}`
_MARK_PART = f".{MARK}.part"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_PRIVATE_FILE, _PRIVATE_DIR = 0o600, 0o700
_WAS = ".was"  # after the id of a file, in `tmp/`: its last output, of other bytes than it has now


# A setting of a run, as its option takes it (see settings.py).
Setting = bool | int | float | str | list[str] | None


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
    # The judging key: what its verdicts depend on besides. "" under the rules of 0.7 with the defaults, and in an
    # entry of a version before this key.
    judging: str = ""
    chunking: str = ""  # the chunking key: what its metadata and chunks depend on; "" for a 0.3 entry
    # Of a page that names pictures beside it: the SHA-256 of its `pictures.json`, which says what they were when it
    # was read. "" for any other file, and for a page that a version before this key read.
    pictures: str = ""
    strategy: str = ""  # the strategy that cut its chunks
    status: str  # ok, review, failed or skipped
    counts: dict[str, int] = {}
    chunk_ids: list[str] = []
    error: str = ""
    skipped: str = ""
    rule: str = ""  # for a failed file, the rule of its blocking flag
    # How many times in a row it was read, unchanged, under the same limits. 0: once, and nothing was left unread.
    attempts: int = 0
    limit: float = 0  # for file.timeout the seconds, for file.memory and reader.killed the MB, it failed under
    # What was left unread of a file that was read: "page" when a page broke a time or memory limit, "ocr" when
    # OCR did not read a page or an image. `ocr_limit` is the OCR time limit in seconds, when it was not enough.
    retry: str = ""
    ocr_limit: float = 0
    names: str = ""  # the names key installed (see _name_files); "" when the file has no names
    labels: str = ""  # the key of the labels its chunks carry (the relabel pass)
    # The path of the first of the files with the same bytes and format; "" for that one, and for a file that has
    # no copy. Only the manifest has it: an `entry.json` tells of its own file alone.
    duplicate_of: str = ""

    @model_serializer(mode="wrap")
    def _leave_out_empty_keys(self, handler):
        """A file with no names, no labels and no pictures beside it, of which nothing was left unread, that is judged
        as 0.7 did by default, and that is a copy of no other, is written as it was before these keys existed."""
        data = handler(self)
        for key in ("judging", "pictures", "retry", "ocr_limit", "names", "labels", "duplicate_of"):
            if data.get(key) in ("", 0):
                del data[key]
        return data


class Manifest(Model):
    schema_version: str = MANIFEST_VERSION
    ragnaroq: str = __version__
    settings: dict[str, Setting] = {}  # of the run that wrote it; empty in one of a version before this key
    chunks_sha256: str = ""  # of the chunks.jsonl of these files; "" in one of a version before this key
    files: list[FileEntry] = []

    @model_serializer(mode="wrap")
    def _leave_out_no_settings(self, handler):
        data = handler(self)
        if not data.get("settings"):
            data.pop("settings", None)
        return data


def file_id(path: str) -> str:
    return str(uuid.uuid5(NAMESPACE, path))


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


def state_of(root: Path | str, state_dir: Path | str | None = None) -> Path:
    """The folder that holds the index of `root`: its `.ragnaroq`, or `state_dir`."""
    return Path(root) / STATE if state_dir is None else Path(state_dir)


def _place_of(state_dir: Path | str | None, root: Path) -> Path | None:
    """`state_dir`, or None when it is where the index is without it. A place inside the folder `root` is refused:
    a run without `--state-dir` would read what is there as documents. So is the index of another folder."""
    if state_dir is None:
        return None
    where, real = Path(state_dir), Path(os.path.realpath(state_dir))
    if real.name == STATE and _same(real.parent, root):
        return None
    if any(_same(above, root) for above in (real, *real.parents)):
        raise FolderError(
            f"--state-dir {where} is inside {root}, where its files would be read as documents. Give a folder "
            "outside it."
        )
    if other := other_folder(where, root):
        raise _of_another(where, other, root)
    return where


def _same(one: Path | str, other: Path | str) -> bool:
    """Whether two paths lead to one folder, also where case does not count or it is mounted twice."""
    try:
        return os.path.samefile(one, other)
    except (OSError, ValueError):
        return False


def _of_another(where: Path, folder: str, root: Path) -> FolderError:
    return FolderError(
        f"--state-dir {where} is the index of {folder}, not of {root}. Give each folder a place of its own."
    )


def _open_place(where: Path, root: Path, *, make: bool = True) -> int | None:
    """The folder `where`, which holds the index of `root` instead of its `.ragnaroq`: made when it is not there,
    None then without `make`. It is the user's own path, so links on the way to it are followed."""
    try:
        if make:
            os.makedirs(where, _PRIVATE_DIR, exist_ok=True)
        state = os.open(where, os.O_RDONLY | _DIRECTORY)
    except FileNotFoundError:
        return None
    except (FileExistsError, NotADirectoryError):
        raise FolderError(f"--state-dir {where} is not a folder.") from None
    try:
        _check_place(state, where, root)
    except BaseException:
        os.close(state)
        raise
    return state


def _check_place(state: int, where: Path, root: Path) -> None:
    """Stop a run that would write over the index of another folder, or into a folder with other files: it removes
    `tmp/`, and what it does not know in `files/`."""
    if other := other_folder(where, root):
        raise _of_another(where, other, root)
    foreign = sorted(set(os.listdir(state)) - {"lock", _MARK_PART, REVIEW})
    if foreign and marked(where) is None and not _is_an_index(state):
        raise FolderError(
            f"--state-dir {where} holds files that are not of an index ({_shown_name(foreign[0])}), and a run could "
            "remove them. Give a new or an empty folder."
        )


def _shown_name(name: str) -> str:
    return os.fsencode(name).decode("utf-8", "backslashreplace")


def _is_an_index(state: int) -> bool:
    """Whether a folder without `folder.json` holds a manifest of ours: a `.ragnaroq` that was moved there."""
    try:
        manifest = json.loads(_read_at("manifest.json", state))
    except (OSError, ValueError) as error:
        _unless_full(error)
        return False
    return isinstance(manifest, dict) and {"schema_version", "ragnaroq", "files"} <= set(manifest)


def marked(where: Path) -> str | None:
    """The path of the folder that the index in `where` is of, as its `folder.json` has it; None without one."""
    try:
        mark = json.loads((where / MARK).read_bytes())
    except (OSError, ValueError) as error:
        _unless_full(error)
        return None
    ours = isinstance(mark, dict) and set(mark) == {"folder"} and isinstance(mark["folder"], str)
    return mark["folder"] if ours and os.path.isabs(mark["folder"]) else None


def other_folder(where: Path, root: Path) -> str | None:
    """The path of the folder that the index in `where` is of, when that is another one than `root`. Two paths of one
    folder are one, and a folder that is no longer where it was is taken for `root`: it was moved, or this is a
    container, where it has another path."""
    real = os.path.realpath(where)
    folder = marked(where) or (os.path.dirname(real) if os.path.basename(real) == STATE else None)
    if folder is None or not os.path.isdir(folder) or _same(folder, root):
        return None
    return folder


def _mark(state: int, where: Path, root: Path) -> None:
    """Record in the index `where`, whose lock this run holds, that it is of the folder `root`."""
    folder = os.path.realpath(root)
    if marked(where) == folder:
        return
    fd = os.open(_MARK_PART, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _NOFOLLOW, _PRIVATE_FILE, dir_fd=state)
    with os.fdopen(fd, "wb") as handle:
        handle.write(json.dumps({"folder": folder}).encode())
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(_MARK_PART, MARK, src_dir_fd=state, dst_dir_fd=state)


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


def _kept(held: _State, file_id: str, name: str, limit: int, sha256: str = "") -> bytes | None:
    """The file `name` of a file's last output, or of the one that is of the bytes with this SHA-256, if there is a
    plain one with at most `limit` bytes."""
    folder = _output_of(held, file_id, sha256) if sha256 else _existing_dir(file_id, held.files)
    if folder is None:
        return None
    try:
        data = _read_at(name, folder, limit + 1)
    except OSError as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return data if len(data) <= limit else None


def _load_manifest(held: _State, notes: list[str]) -> Manifest | None:
    """The manifest of the last run that ended, or None: when there is none yet, and when the one that is there
    cannot be used, which a note says."""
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
        manifest.chunks_sha256 = ""  # the chunks of the others are not those of that run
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


def _sha_of(folder: int) -> str:
    """The SHA-256 of the bytes that the output in `folder` is of, as its `entry.json` has it; "" without one."""
    try:
        return FileEntry.model_validate_json(_read_at("entry.json", folder, 1 << 26)).sha256
    except (OSError, ValueError) as error:
        _unless_full(error)
        return ""


def _output_of(held: _State, file_id: str, sha256: str) -> int | None:
    """The folder of a file's output that is of the bytes with this SHA-256, or None: the one in place, or the one
    that this run has put away (`_put_away`)."""
    for name, parent in ((file_id, held.files), (f"{file_id}{_WAS}", held.tmp)):
        folder = _existing_dir(name, parent)
        if folder is None:
            continue
        try:
            if _sha_of(folder) == sha256:
                return folder
        except BaseException:
            os.close(folder)
            raise
        os.close(folder)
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
    """Copy the images of a file's output, and the record of those beside it, into `out`, a new private folder, and
    return its stored `document.json`: a job judges it again, or only makes its metadata and chunks again, for this
    file or for another one with the same bytes. Raises if one is missing."""
    folder = _output_of(held, entry.file_id, entry.sha256)
    if folder is None:
        raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
    try:
        data = _read_at("document.json", folder)
        out.mkdir()
        if entry.pictures:
            (out / PICTURES_FILE).write_bytes(_read_at(PICTURES_FILE, folder))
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


def _load_pictures(held: _State, entry: FileEntry) -> dict[str, str] | None:
    """What the pictures beside a page were when it was read (`Images.states`): {} when its entry has no record of
    them. None if that is missing or not the one that the entry tells of."""
    if not entry.pictures:
        return {}
    data = _kept(held, entry.file_id, PICTURES_FILE, 1 << 30, entry.sha256)
    if data is None or hashlib.sha256(data).hexdigest() != entry.pictures:
        return None
    try:
        states = TypeAdapter(dict[str, str]).validate_json(data)
    except (ValidationError, ValueError):
        return None
    # The names are opened, so none may lead out of the page's folder, whoever wrote both files.
    sound = all("\0" not in name and not {"", ".", ".."} & {*name.split("/")} for name in states)
    return states if sound else None


_METADATA = TypeAdapter(DocumentMetadata)
_MENTIONS = TypeAdapter(list[Grounded])  # made once, not for each file


def _load_output(held: _State, entry: FileEntry, name: str, form: TypeAdapter):
    """What the file `name` in a file's folder holds; None if it is missing or not valid."""
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        return None
    try:
        return form.validate_json(_read_at(name, folder, 1 << 28))
    except (OSError, ValidationError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)


def _load_metadata(held: _State, entry: FileEntry) -> DocumentMetadata | None:
    return _load_output(held, entry, "metadata.json", _METADATA)


def _load_outputs(held: _State, entry: FileEntry) -> tuple[DocumentMetadata, list[Grounded]] | None:
    """A file's metadata and file mentions, from its folder; None if either is missing or not valid."""
    meta = _load_metadata(held, entry)
    found = None if meta is None else _load_output(held, entry, "mentions.json", _MENTIONS)
    return None if found is None else (meta, found)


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
    """Put a file's output in `files/<id>`: copied into `tmp/`, then renamed to the place of the old one."""
    (out / "entry.json").write_text(entry.model_dump_json(indent=2), encoding="utf8")
    _remove_at(entry.file_id, held.tmp)
    os.mkdir(entry.file_id, _PRIVATE_DIR, dir_fd=held.tmp)
    inner = os.open(entry.file_id, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=held.tmp)
    try:
        _copy_into(os.fspath(out), inner)
    finally:
        os.close(inner)
    _put_away(held, entry)
    os.rename(entry.file_id, entry.file_id, src_dir_fd=held.tmp, dst_dir_fd=held.files)


def _put_away(held: _State, entry: FileEntry) -> None:
    """Take the last output of a file out of the place of its new one. One that is of other bytes stays in `tmp/`
    until the run ends: a file may have come, or may yet come, that has those bytes now."""
    folder, aside = _existing_dir(entry.file_id, held.files), f"{entry.file_id}{_WAS}"
    if folder is not None:
        try:
            of_other_bytes = _sha_of(folder) not in ("", entry.sha256)
        finally:
            os.close(folder)
        if of_other_bytes:
            try:
                os.rename(entry.file_id, aside, src_dir_fd=held.files, dst_dir_fd=held.tmp)
            except OSError as error:
                if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):  # the last run's is there already
                    raise
    _remove_at(entry.file_id, held.files)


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


def _differs(was: FileEntry, now: FileEntry) -> bool:
    """Whether what a file's chunks are made from, its status or their ids changed."""

    def told(entry: FileEntry) -> tuple:
        return entry.sha256, entry.settings, entry.chunking, entry.status, entry.chunk_ids

    return told(was) != told(now)


def _one_reading(was: FileEntry, now: FileEntry) -> bool:
    """Whether two entries of a file tell of the same reading, judged and cut in the same way: a file that is read
    again because something was left unread has another number of tries."""

    def told(entry: FileEntry) -> tuple:
        return entry.judging, entry.pictures, entry.retry, entry.attempts, entry.ocr_limit, entry.counts

    return told(was) == told(now) and not _differs(was, now)
