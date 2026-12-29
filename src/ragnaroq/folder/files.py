"""The files of a folder: the walk, the bytes of each file, the settings in its `ragnaroq.toml`, and what a person
decided in its `ragnaroq-review.toml`. The originals are only ever opened for reading, relative to the descriptor of
the folder, and never through a link."""

import contextlib
import errno
import os
import stat
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from .. import decisions
from ..config import Config
from ..decisions import REVIEW, DecisionError, Reviewed
from ..readers import detect
from ..readers._images import TOO_LARGE, NotOpened, open_beside, state_by_content, state_by_size
from ..semantic import overrides
from ..semantic.overrides import IndexValue, OverrideError, Settings, matches
from .state import (
    _DIRECTORY,
    _NOFOLLOW,
    _NONBLOCK,
    STATE,
    FileEntry,
    FolderError,
    _open_file,
    _unless_full,
)

OVERRIDES = "ragnaroq.toml"
OVERRIDES_LIMIT = 1 << 20  # a ragnaroq.toml larger than this is not a settings file
REVIEW_LIMIT = 1 << 24  # nor is a ragnaroq-review.toml, with room for more than 100,000 entries
READ_TRIES = 3  # a file that keeps changing while it is read is given up on
HEAD = 64 * 1024  # what is read to tell what a file is
# Extensions whose files, when they are not what they say, fail instead of being "unsupported".
CLAIMED = frozenset("pdf docx xlsx pptx html htm xhtml md markdown json xml csv tsv".split())
EXCLUDED = "excluded"  # why a file is skipped that `--exclude` leaves out
OFFICE = ("docx", "xlsx", "pptx")  # a file starting with PK is one of these by its name, or nothing


@dataclass
class Found:
    path: str  # relative, POSIX, as shown
    dirfd: int = -1  # the folder it is in, open while this is the current file
    name: str = ""
    parts: tuple[str, ...] = ()  # its names below the folder
    skipped: str = ""


def _leaves_out(pattern: str, path: str) -> bool:
    """Whether a pattern of `--exclude` leaves out the file `path`, or, for a `path` that ends in "/", everything
    that folder can hold. The pattern "drafts/" stands for all that is in the folder "drafts"."""
    if pattern.endswith("/"):
        pattern += "*"
    if path.endswith("/") and not pattern.endswith("*"):
        return False  # a "*" at the end crosses folders: what it says of a folder it says of all below
    return matches(pattern, path)


def _left_out(path: str, exclude: Sequence[str]) -> bool:
    return any(_leaves_out(pattern, path) for pattern in exclude)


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


def walk(root: int, exclude: Sequence[str] = ()) -> Iterator[Found]:
    """Every file under the folder `root` (a descriptor), or the reason it is left out. Links to
    folders are not followed; hidden things, `.ragnaroq` and a folder that the patterns `exclude` leave out
    whole are not entered."""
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
            elif _left_out(f"{prefix}{name}/", exclude):
                yield Found(prefix + name, skipped=EXCLUDED)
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
            elif _left_out(prefix + name, exclude):
                yield Found(prefix + name, skipped=EXCLUDED)
            else:
                yield Found(prefix + name, dirfd, name, (*above, name))
    yield from passed_by(None)


@contextlib.contextmanager
def _reopened(found: Found, root: int) -> Iterator[Found]:
    """`found` with its folder open once more, after the walk went on: opened from the folder `root` one name at a
    time, never through a link. One that is not there any more is as a file that cannot be read."""
    held, dirfd = [], -1  # no folder: the file cannot be opened in it
    try:
        try:
            held.append(os.dup(root))
            for name in found.parts[:-1]:
                held.append(os.open(name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=held[-1]))
            dirfd = held[-1]
        except OSError as error:
            _unless_full(error)
        yield replace(found, dirfd=dirfd)
    finally:
        for descriptor in held:
            os.close(descriptor)


def _walk_order(path: str) -> list[tuple[bool, str]]:
    """A key that sorts paths as `walk` comes to them: the files of a folder before the folders in it."""
    *folders, name = path.split("/")
    return [*((True, folder) for folder in folders), (False, name)]


def _moves(before: Iterable[FileEntry], now: Mapping[str, str]) -> dict[str, str]:
    """The files that were at another path in the last run (`before`), as their path now to the one they had. `now`
    has the SHA-256 of each file by its path. A file has moved when its bytes are not at their old path any more,
    and are at one where they were not. When it was several files with the same bytes, or is now, the first is taken
    for the first, and what is left over is a copy, or gone."""
    last = {entry.path: entry.sha256 for entry in before if entry.sha256}
    gone: dict[str, list[str]] = {}
    come: dict[str, list[str]] = {}
    for path, sha in last.items():
        if now.get(path) != sha:
            gone.setdefault(sha, []).append(path)
    for path, sha in now.items():
        if sha in gone and last.get(path) != sha:
            come.setdefault(sha, []).append(path)
    return {
        new: old
        for sha, paths in come.items()
        for new, old in zip(sorted(paths, key=_walk_order), sorted(gone[sha], key=_walk_order), strict=False)
    }


def _checked(fd: int) -> tuple[int | None, str]:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None, "not a regular file"
    return fd, ""


def _open_found(
    found: Found, root: int, real_root: str, exclude: Sequence[str] = ()
) -> tuple[int | None, str, tuple[str, ...]]:
    """A descriptor for the regular file `found` is, or the reason it is left out, and its
    names below the folder. A file is opened where it was listed, never through a link. A link
    is resolved, must lead to a file inside the folder that `exclude` does not leave out, and is then opened
    from the folder one name at a time, never through a link."""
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
    if _left_out("/".join(below), exclude):
        return None, EXCLUDED, ()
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
        fd, skip, parts = _open_found(found, root, real_root, config.exclude)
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


class Pictures:
    """The pictures beside the pages of a folder as they are now, for a run to tell whether another reading of a page
    would find what the last one found. Each is looked at once in a run: a logo can be on every page."""

    def __init__(self, real_root: str, config: Config):
        self._root, self._limit = real_root, config.max_image_bytes
        self._seen: dict[tuple[tuple[str, ...], bool], str] = {}

    def are(self, states: Mapping[str, str], below: tuple[str, ...]) -> bool:
        """Whether the pictures that a page names are what `states` says (`Images.states`), when it is in the folder
        with the names `below` the root."""
        return all(
            self._state((*below, *name.split("/")), was.startswith(TOO_LARGE)) == was
            for name, was in states.items()
        )

    def _state(self, names: tuple[str, ...], by_size: bool) -> str:
        """The state of a picture now. One that was not read for its size, which may have been for want of room beside
        the others of its page, is looked at in the same way, `by_size`."""
        key = names, by_size
        if key not in self._seen:
            self._seen[key] = self._look(names, by_size)
        return self._seen[key]

    def _look(self, names: tuple[str, ...], by_size: bool) -> str:
        try:
            fd, _ = open_beside(self._root, list(names))
            with os.fdopen(fd, "rb") as handle:
                size = os.fstat(fd).st_size
                if not by_size and size <= self._limit:
                    data = handle.read(self._limit + 1)  # as `Images` does
                    if len(data) <= self._limit:
                        return state_by_content(data)
                return state_by_size(size)
        except NotOpened as error:
            _unless_full(error.__cause__)
            return error.loaded.flag.rule
        except OSError as error:
            _unless_full(error)
            return "image.unreadable"


def _settings_text(root: int, name: str = OVERRIDES, most: int = OVERRIDES_LIMIT) -> str | None:
    """The text of `ragnaroq.toml` (or `name`) at the folder's root, opened from the folder's descriptor and never
    through a link. None when there is no such file; a link, anything that is not a plain file, or text that is not
    UTF-8 stops the run."""
    try:
        fd = _open_file(name, root)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK):
            raise FolderError(
                f"{name} is a symbolic link, so it was not read. Replace it with the file itself."
            ) from None
        raise FolderError(f"{name} is not a plain file, so it was not read.") from None
    with os.fdopen(fd, "rb") as handle:
        data = handle.read(most + 1)
    if len(data) > most:
        raise FolderError(f"{name} is larger than {most} bytes.")
    try:
        return data.decode("utf-8-sig")  # a byte-order mark, as some editors write, is not text
    except UnicodeDecodeError:
        raise FolderError(f"{name} is not UTF-8 text.") from None


def load_decisions(root: int, place: Path | None = None) -> tuple[Reviewed, list[str]]:
    """What a person decided, as `ragnaroq-review.toml` at the folder's root says it, or the one in `place`, the
    folder of an index that is kept elsewhere, when the folder has none: perhaps nothing can be written in it. With
    it come the notes on that. A mistake stops the run, naming the line."""
    text, beside = _settings_text(root, REVIEW, REVIEW_LIMIT), None
    if place is not None:
        with contextlib.suppress(FileNotFoundError, NotADirectoryError):
            folder = os.open(place, os.O_RDONLY | _DIRECTORY)
            try:
                beside = _settings_text(folder, REVIEW, REVIEW_LIMIT)
            finally:
                os.close(folder)
    notes = []
    if text is not None and beside is not None:
        notes.append(f"{place / REVIEW} was not read, as the folder has a {REVIEW} of its own.")
    try:
        return decisions.load((beside if text is None else text) or ""), notes
    except DecisionError as error:
        raise FolderError(f"{REVIEW}: {error}") from None


def _load_overrides(root: int, config: Config) -> Settings:
    """What `ragnaroq.toml` holds; no file means nothing. Text that is not TOML, or a mistake in it, stops the
    run, naming the line."""
    text = _settings_text(root)
    if text is None:
        return Settings()
    try:
        return overrides.load_settings(text, chunk_chars=config.chunk_chars)
    except OverrideError as error:
        raise FolderError(f"{OVERRIDES}: {error}") from None


def _load_options(root: int) -> dict[str, IndexValue]:
    """Its table `[index]`, which `ragnaroq index` applies before it makes the settings of the run."""
    try:
        return overrides.load_index(_settings_text(root) or "")
    except OverrideError as error:
        raise FolderError(f"{OVERRIDES}: {error}") from None
