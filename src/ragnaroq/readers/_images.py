"""Where an image named by a web page or a Markdown file comes from, and what is refused.

Nothing here reaches the network, and nothing outside the file's folder is opened: a remote
image is kept as its URL, a `data:` URI is decoded in memory, and a relative path must stay
inside `base` after symlinks are followed. A `base` of (folder, names below it), as the folder
index gives, is stricter: the path is opened name by name from the folder, and a link met on the
way is resolved, must lead inside the folder, and is then opened the same way. Core only."""

import base64
import binascii
import errno
import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import unquote, unquote_to_bytes

from ..config import Config
from ..model import Flag

_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")


@dataclass
class Loaded:
    """What an `src` came to: its bytes, the URL kept for a remote image, and why not, if not."""

    data: bytes | None = None
    path: str = ""
    flag: Flag | None = None
    state: str = ""  # of an image beside the page: see `Images.states`


class NotOpened(Exception):
    """An image beside a page was not opened; `loaded` says why. It is raised from the error that was met."""

    def __init__(self, loaded: Loaded):
        super().__init__(loaded.flag.message)
        self.loaded = loaded


def _refused(rule: str, message: str) -> Loaded:
    return Loaded(flag=Flag(rule=rule, severity="review", message=message))


def _remote(src: str) -> Loaded:
    """Kept as its address; nothing is downloaded."""
    loaded = _refused("image.remote-not-fetched", "The image is on another site; it was not fetched.")
    loaded.path = src
    return loaded


def _outside() -> Loaded:
    return _refused("image.outside-folder", "The image is not inside the file's folder; it was not opened.")


TOO_LARGE = "image.too-large"


def _too_large(config: Config) -> Loaded:
    return _refused(TOO_LARGE, f"The image is larger than {config.max_image_bytes} bytes; not read.")


def _unreadable() -> Loaded:
    return _refused("image.unreadable", "The image data could not be read.")


def _not_found() -> Loaded:
    return _refused("image.not-found", "The image file was not found beside the file.")


_C0 = "".join(chr(code) for code in range(0x21))  # controls and the space, trimmed from a src
_LONG = 4096


def _open_below(folder: str, names: list[str]) -> int:
    """A descriptor for the file `names` below `folder`, opened one name at a time from the
    folder's own descriptor, never through a link (OSError ELOOP if one is met)."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    held = [os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))]
    try:
        for name in names[:-1]:
            held.append(os.open(name, flags | getattr(os, "O_DIRECTORY", 0), dir_fd=held[-1]))
        return os.open(names[-1], flags | getattr(os, "O_NONBLOCK", 0), dir_fd=held[-1])
    finally:
        for descriptor in held:
            os.close(descriptor)


def open_beside(folder: str, names: list[str]) -> tuple[int, str]:
    """A descriptor for the image `names` below `folder`, and the path it has there. The folder is opened, then
    each name from the one before, never following a link. A link inside the folder is resolved, must lead to a
    file inside the folder, and is then opened the same way from the folder; one that leaves the folder is
    `image.outside-folder`. Raises `NotOpened`."""
    try:
        fd = _open_below(folder, names)
    except OSError as error:
        if error.errno not in (errno.ELOOP, errno.ENOTDIR):  # a link, or a file where a folder was
            raise NotOpened(
                _not_found() if isinstance(error, FileNotFoundError) else _unreadable()
            ) from error
        try:
            inside = os.path.relpath(os.path.realpath(os.path.join(folder, *names)), folder).split(os.sep)
        except (OSError, ValueError, RuntimeError) as unresolved:
            raise NotOpened(_outside()) from unresolved
        if inside[0] == ".." or any(part.startswith(".") for part in inside):
            raise NotOpened(_outside()) from None
        names = inside
        try:
            fd = _open_below(folder, names)
        except (FileNotFoundError, NotADirectoryError) as again:
            raise NotOpened(_not_found()) from again
        except OSError as again:
            raise NotOpened(_outside() if again.errno == errno.ELOOP else _unreadable()) from again
    if not stat.S_ISREG(os.fstat(fd).st_mode):  # a folder, which is no file to open, or a device
        os.close(fd)
        raise NotOpened(_not_found())
    return fd, "/".join(names)


def state_by_content(data: bytes) -> str:
    """The state of an image that was read (`Images.states`)."""
    return hashlib.sha256(data).hexdigest()


def state_by_size(size: int) -> str:
    """The state of an image of which only the size was looked at, since it was too large."""
    return f"{TOO_LARGE} {size}"


class Images:
    """Loads the images one file names. Bytes are held once per real file, and the distinct
    bytes of a document together stay under `max_unzipped_bytes`.

    With a `base` as the folder index gives it, `states` says what each image beside the file was: by its path from
    the file's folder, the SHA-256 of the bytes that were read, or the rule that says why none were. So a later run
    can tell whether another reading would find the same (`Pictures` in folder/files.py). An `src` that does not name
    a path below that folder is not there: what comes of it depends on the file alone."""

    def __init__(self, base: "Path | tuple[str, tuple[str, ...]] | None", config: Config):
        self.base = base
        self.config = config
        self.files: dict[str, Loaded] = {}  # by real path
        self.states: dict[str, str] = {}
        self.total = 0
        self.seen: dict[str, Loaded] = {}  # a short src -> what it came to

    def _room(self, size: int) -> bool:
        return self.total + size <= self.config.max_unzipped_bytes

    def _data_uri(self, src: str) -> Loaded:
        config = self.config
        header, comma, payload = src[5:].partition(",")
        if not comma:
            return _unreadable()
        # The limit is on the encoded length, so nothing large is ever decoded.
        if len(payload) > config.max_image_bytes or not self._room(len(payload)):
            return _too_large(config)
        try:
            if header.rstrip().lower().endswith(";base64"):
                text = "".join(unquote(payload).split())
                data = base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
            else:
                data = unquote_to_bytes(payload)
        except (binascii.Error, ValueError):
            return _unreadable()
        if not data:
            return _unreadable()
        self.total += len(data)
        return Loaded(data=data)

    def _local(self, src: str) -> Loaded:
        config = self.config
        relative = unquote(re.split(r"[?#]", src, maxsplit=1)[0])
        if not relative.strip():
            return _not_found()
        if "\0" in relative or PurePosixPath(relative).is_absolute() or PureWindowsPath(relative).anchor:
            return _outside()
        if self.base is None:
            return _not_found()
        if isinstance(self.base, tuple):
            return self._local_below(relative)
        try:
            root = os.path.realpath(self.base)
            path = os.path.realpath(os.path.join(root, relative))
            inside = os.path.commonpath([root, path]) == root
        except (OSError, ValueError, RuntimeError):  # a symlink loop, or a path the system cannot hold
            return _outside()
        if not inside:
            return _outside()
        if path in self.files:
            return self.files[path]
        try:
            if not os.path.isfile(path):
                return _not_found()
            size = os.stat(path).st_size
            if size > config.max_image_bytes or not self._room(size):
                return _too_large(config)
            with open(path, "rb") as handle:
                data = handle.read(config.max_image_bytes + 1)
        except OSError:
            return _unreadable()
        if len(data) > config.max_image_bytes or not self._room(len(data)):
            return _too_large(config)
        self.total += len(data)
        self.files[path] = Loaded(data=data)
        return self.files[path]

    def _local_below(self, relative: str) -> Loaded:
        """A file next to the one being read, for a base given as (folder, names below it): see `open_beside`."""
        folder, below = self.base
        found: list[str] = []
        for part in relative.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not found:
                    return _outside()
                found.pop()
            else:
                found.append(part)
        if not found:
            return _not_found()
        loaded = self._beside(folder, [*below, *found])
        # The first look counts. If the file changed before another one, a later run finds it so too.
        self.states.setdefault("/".join(found), loaded.state or loaded.flag.rule)
        return loaded

    def _beside(self, folder: str, names: list[str]) -> Loaded:
        key = "/".join(names)
        if key in self.files:
            return self.files[key]
        try:
            fd, key = open_beside(folder, names)
        except NotOpened as error:
            return error.loaded
        most = self.config.max_image_bytes
        try:
            with os.fdopen(fd, "rb") as handle:
                if key in self.files:
                    return self.files[key]
                size, data = os.fstat(fd).st_size, None
                if size <= most and self._room(size):
                    data = handle.read(most + 1)
        except OSError:
            return _unreadable()
        if data is None or len(data) > most or not self._room(len(data)):
            loaded = _too_large(self.config)
            loaded.state = state_by_size(size)
            return loaded
        self.total += len(data)
        self.files[key] = Loaded(data=data, state=state_by_content(data))
        return self.files[key]

    def load(self, src: str | None) -> Loaded:
        """The image `src` names, as a page or Markdown file at `base` would see it."""
        src = (src or "").strip(_C0)
        if not src:
            return _not_found()
        if src in self.seen:
            return self.seen[src]
        loaded = self._load(src)
        if len(src) <= _LONG:
            self.seen[src] = loaded
        return loaded

    def _load(self, src: str) -> Loaded:
        scheme = _SCHEME.match(src)
        name = scheme.group(1).lower() if scheme and len(scheme.group(1)) > 1 else ""
        if name == "data":
            return self._data_uri(src)
        if src.startswith("//") or name in ("http", "https"):
            if len(src) > _LONG:
                loaded = _refused(
                    "image.remote-not-fetched",
                    "The image is on another site; it was not fetched, and its address is too long to keep.",
                )
                return loaded
            return _remote(src)
        if len(src) > _LONG:  # no real path is this long
            return _unreadable()
        if name or src.startswith(("/", "\\")):  # a single letter is a drive, not a scheme
            return _outside()
        return self._local(src)
