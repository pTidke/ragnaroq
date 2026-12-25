"""The vector index of an indexed folder: one vector per chunk of `chunks.jsonl`, made by one embedding
model, kept beside the chunks in `.ragnaroq/index/<key>/`. The key names the model, so a second model gets a
folder of its own and the vectors of two models never mix.

- `vectors.f32`: the vectors, raw little-endian float32, one row per chunk in the order of `chunks.jsonl`;
- `rows.jsonl`: for each row, `{"id": the chunk's id, "text_sha256": the SHA-256 of its embedding_text}`;
- `index.json`: the format's version, the model (its key, and for a pinned model its repository, revision,
  pooling, prefixes and token cap), the dimensions, the row count, the SHA-256 of the `chunks.jsonl` it was
  made from, and the ragnaroq version.

An update embeds only the texts the last index has no vector for, so a chunk whose id changed and whose
`embedding_text` did not keeps its vector, and the rows of texts that no chunk has any more are dropped. It
holds the folder's lock, as an index run does, so no run changes the chunks meanwhile, and it writes nothing
outside `.ragnaroq/index/`. The new index is written whole in a folder beside the old one, then swapped in
at once: renamed into place when there was none, else exchanged with the old one (renameat2 on Linux,
renameatx_np on macOS). On a file system that cannot exchange two folders, the files are moved in one by
one, with `index.json` taken out first and put back last: a reader finds no index between, never a mix, and
a run killed there leaves no index, so the next update embeds every text. A run killed anywhere else leaves
the last index as it was.

`load_index` reads `index.json` first and checks, once it has read the other files, that the same
`index.json` is still there; if not, an update went in meanwhile and it reads them all again. numpy
(`ragnaroq[embed]`) is imported by the first load or update, not before."""

import contextlib
import errno
import hashlib
import json
import os
import re
import stat
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .. import __version__
from ..folder.state import FolderError, _flock, _open_dir, _remove_at, state_of
from ..keyword import INDEX
from ..ocr import EngineUnavailable
from .embed import BATCH, NEEDS, Embedder, EmbedPin
from .folder import ServedFolder, _named, _not_indexed

if TYPE_CHECKING:
    import numpy as np

INDEX_VERSION = "1"
# The files of an index, in the order they are moved in where folders cannot be exchanged.
FILES = ("rows.jsonl", "vectors.f32", "index.json")
STEP = 32 * BATCH  # texts per call to the embedder: whole batches, so the batches are those of one call
PINNED = ("repo", "revision", "pooling", "query_prefix", "passage_prefix", "max_tokens")  # from the pin
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # a key is a name inside index/, never a path
_EXCHANGE = 2  # RENAME_EXCHANGE of renameat2 (Linux), RENAME_SWAP of renameatx_np (macOS)
_READS = 3  # reads of an index that an update keeps replacing, before it counts as missing
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIRECTORY = getattr(os, "O_DIRECTORY", 0)


@dataclass
class IndexUpdate:
    """What an update did: `embedded` chunks have a text the last index had no vector for, `reused` chunks
    kept the vector of their text, and `dropped` rows of the last index were of texts no chunk has now."""

    key: str
    embedded: int
    reused: int
    dropped: int
    seconds: float


@dataclass
class VectorIndex:
    """Row `i` is the vector `vectors[i]` of the chunk `ids[i]`, made from a text whose SHA-256 is
    `text_sha[i]`; `row_of` is the row of each chunk id. A row is of use for a chunk only while its digest is
    the digest of the chunk's `embedding_text` (`text_sha256`)."""

    key: str
    ids: list[str]
    text_sha: list[str]
    vectors: "np.ndarray | None"
    row_of: dict[str, int] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.row_of = {chunk_id: row for row, chunk_id in enumerate(self.ids)}

    def covered(self, served: ServedFolder, places: Iterable[int]) -> tuple[list[int], list[int]]:
        """The chunks of `served` at `places` that have a vector here, and the row of each."""
        covered, rows = [], []
        ids, text_sha = served.ids, served.text_sha
        for place in places:
            row = self.row_of.get(ids[place])
            if row is not None and self.text_sha[row] == text_sha[place]:
                covered.append(place)
                rows.append(row)
        return covered, rows


def text_sha256(text: str) -> str:
    """The SHA-256 of a chunk's `embedding_text`, as `rows.jsonl` keeps it."""
    return hashlib.sha256(text.encode("utf8", "surrogatepass")).hexdigest()


def _numpy():
    try:
        import numpy
    except ImportError as error:
        raise EngineUnavailable(NEEDS) from error
    return numpy


# ------------------------------------------------------------------------------------------------- reading


class _Replaced(Exception):
    """An update replaced the index while it was read."""


def load_index(
    root: Path, key: str, *, vectors: bool = True, state_dir: Path | str | None = None
) -> "VectorIndex | None":
    """The vector index of the model `key` in the indexed folder `root`. None when there is none, when it is
    of another index version or key, or when it is not whole (a file missing, cut, or not what an update
    writes); never a mix of two updates. A missing numpy raises EngineUnavailable. Without `vectors` it holds
    none, and needs no numpy: it then says only which chunks have one. `state_dir` is where the folder's index is,
    when that is not in the folder."""
    if not _KEY.fullmatch(key):
        return None
    where = state_of(root, state_dir) / INDEX / key
    for _ in range(_READS):
        try:
            return _read(where, key, vectors)
        except (FileNotFoundError, _Replaced):  # missing, or an update went in while it was read
            continue
        except OSError:
            return None
    return None


def _count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _read(where: Path, key: str, vectors: bool) -> "VectorIndex | None":
    """One read of the index in `where`. `index.json` is held open until the end, so a new one cannot take
    its inode: a different file there at the end means an update went in, and raises _Replaced."""
    with open(where / "index.json", "rb") as handle:
        try:
            meta = json.loads(handle.read())
        except ValueError:
            return None
        if not (
            isinstance(meta, dict) and meta.get("index_version") == INDEX_VERSION and meta.get("key") == key
        ):
            return None
        rows, dims = meta.get("rows"), meta.get("dims")
        if not (_count(rows) and _count(dims) and dims > 0):
            return None
        lines = (where / "rows.jsonl").read_bytes().splitlines()
        data = (where / "vectors.f32").read_bytes() if vectors else None
        size = len(data) if vectors else (where / "vectors.f32").stat().st_size
        first, last = os.fstat(handle.fileno()), os.stat(where / "index.json")
        if (first.st_dev, first.st_ino) != (last.st_dev, last.st_ino):
            raise _Replaced
    ids, text_sha = [], []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            return None
        if not (
            isinstance(row, dict)
            and isinstance(row.get("id"), str)
            and isinstance(row.get("text_sha256"), str)
        ):
            return None
        ids.append(row["id"])
        text_sha.append(row["text_sha256"])
    if len(ids) != rows or size != rows * dims * 4:
        return None
    if not vectors:
        return VectorIndex(key, ids, text_sha, None)
    np = _numpy()
    return VectorIndex(key, ids, text_sha, np.frombuffer(data, dtype="<f4").reshape(rows, dims))


# ------------------------------------------------------------------------------------------------ updating


def update_index(
    root: Path,
    embedder: Embedder,
    progress: Callable[[str], None] | None = None,
    *,
    state_dir: Path | str | None = None,
) -> IndexUpdate:
    """Bring the vector index of `embedder` in the indexed folder `root` up to date with its chunks, and say
    what it did. A chunk whose text has a vector in the last index keeps it; the other texts are embedded in
    chunk order, each once, and `progress` is told how many so far. The whole index is then written and
    swapped in (see the module's docstring). A pinned model (`pinned`, as LocalEmbedder has) is recorded
    in `index.json` by its pin; another embedder by its key alone. `state_dir` is where the folder's index is, when
    that is not in the folder.

    Raises FolderNotIndexed when the folder is not indexed, FolderError while an index run holds it or
    when its lock cannot be taken, EngineUnavailable when the model cannot run, ValueError when it gives
    vectors of another shape than one row of `dims` numbers per text, and OSError when the index cannot be
    written; the last index is then as it was. Each message is one line."""
    started = time.monotonic()
    root, key = Path(root), embedder.key
    state = state_of(root, state_dir)
    if os.name != "posix":
        raise FolderError("The vector index is kept on Linux and macOS only in this version.")
    if not _KEY.fullmatch(key):
        raise ValueError(f"{key!r} is not a name a vector index can be kept under")
    np = _numpy()
    with contextlib.ExitStack() as stack:
        stack.callback(os.close, _hold_lock(root, state_dir))
        served = ServedFolder.open(root, state_dir)
        chunks_sha256 = hashlib.sha256((state / "chunks.jsonl").read_bytes()).hexdigest()
        texts = [chunk["embedding_text"] for chunk in served.chunks]
        digests = [text_sha256(text) for text in texts]
        old = load_index(root, key, state_dir=state_dir)
        # A vector is reused by its text's digest, from any row that has it. Its last bits are those of the
        # batch it was made in (a vector's last bits can depend on the other texts of its batch, through the
        # padding), so an updated index may differ in those bits from one built from scratch.
        kept: dict[str, int] = {}
        for row, sha in enumerate(old.text_sha if old else ()):
            kept.setdefault(sha, row)
        asked: dict[str, str] = {}  # the texts to embed by digest, each once, in chunk order
        for text, sha in zip(texts, digests, strict=True):
            if sha not in kept:
                asked.setdefault(sha, text)
        made = _embed(embedder, list(asked.values()), progress, np)
        place = {sha: row for row, sha in enumerate(asked)}
        vectors = np.empty((len(texts), embedder.dims), dtype="<f4")
        for row, sha in enumerate(digests):
            vectors[row] = old.vectors[kept[sha]] if sha in kept else made[place[sha]]
        pin = getattr(embedder, "pinned", None)
        meta = {
            "index_version": INDEX_VERSION,
            "key": key,
            **{name: getattr(pin, name) if isinstance(pin, EmbedPin) else None for name in PINNED},
            "dims": embedder.dims,
            "rows": len(texts),
            "chunks_sha256": chunks_sha256,
            "ragnaroq": __version__,
        }
        rows = "".join(
            json.dumps({"id": chunk["id"], "text_sha256": sha}) + "\n"
            for chunk, sha in zip(served.chunks, digests, strict=True)
        )
        _write(
            state,
            key,
            {
                "vectors.f32": vectors.tobytes(),
                "rows.jsonl": rows.encode(),
                "index.json": json.dumps(meta, indent=2).encode(),
            },
            follow=state_dir is not None,
        )
        present = set(digests)
        embedded = sum(sha not in kept for sha in digests)
        dropped = sum(sha not in present for sha in old.text_sha) if old else 0
    return IndexUpdate(key, embedded, len(texts) - embedded, dropped, time.monotonic() - started)


def _embed(embedder: Embedder, texts: Sequence[str], progress, np) -> "np.ndarray":
    """The vectors of `texts`, made STEP texts to a call. What a call gives is kept only if it is one row of
    `dims` numbers for each text."""
    made = np.empty((len(texts), embedder.dims), dtype="<f4")
    for start in range(0, len(texts), STEP):
        asked = texts[start : start + STEP]
        rows = np.asarray(embedder.embed_passages(asked))
        if rows.shape != (len(asked), embedder.dims):
            raise ValueError(
                f"The embedding model {embedder.key} gave an array of shape {rows.shape}, not "
                f"({len(asked)}, {embedder.dims}): one row of {embedder.dims} numbers for each of the "
                f"{len(asked)} texts. The vector index was not changed."
            )
        made[start : start + len(asked)] = rows
        if progress:
            progress(f"embedded {start + len(asked):,} of {len(texts):,} texts")
    return made


def _hold_lock(root: Path, state_dir: Path | str | None) -> int:
    """The folder's lock, held as an index run holds it, until the descriptor returned is closed. The lock
    file is the one an index run made: it is opened, never created, and nothing is written to it, or
    anywhere outside index/. It is opened for writing all the same, because an NFS client takes an
    exclusive flock only on a file open for writing. A lock that is not a file raises FolderError."""
    lock = _named(state_dir, "lock")
    try:
        fd = os.open(state_of(root, state_dir) / "lock", os.O_RDWR | _NOFOLLOW | _NONBLOCK)
    except FileNotFoundError:
        ServedFolder.open(root, state_dir)  # says why the folder is not indexed
        raise _not_indexed(root, f"no {lock}", state_dir) from None
    except OSError as error:
        if error.errno not in (errno.ELOOP, errno.EISDIR, errno.EMLINK):
            raise
        raise FolderError(f"The folder could not be locked ({lock} is not a file).") from None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise FolderError(f"The folder could not be locked ({lock} is not a file).")
    return _flock(fd)


def _write(where: Path, key: str, files: dict[str, bytes], *, follow: bool) -> None:
    """Write `files` whole in `index/.<key>.part/` of the folder's index, `where`, each synced to disk, then swap
    that folder in as `<key>`. Whatever stops it before the swap leaves the last index as it was. `where` may be a
    link with `follow`, as only a path that the user gave may be."""
    state = os.open(where, os.O_RDONLY | _DIRECTORY | (0 if follow else _NOFOLLOW))
    try:
        parent = _open_dir(INDEX, state)
    finally:
        os.close(state)
    part = f".{key}.part"
    try:
        _remove_at(part, parent)  # what a killed update left
        os.mkdir(part, 0o700, dir_fd=parent)
        try:
            folder = os.open(part, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=parent)
            try:
                for name, data in files.items():
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600, dir_fd=folder)
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
            finally:
                os.close(folder)
            _swap(parent, part, key)
        except BaseException:
            with contextlib.suppress(OSError):
                _remove_at(part, parent)
            raise
    finally:
        os.close(parent)


def _swap(parent: int, part: str, name: str) -> None:
    """Put the folder `part` in the place of the folder `name`, both in `parent`, in one step: renamed when
    there is no `name`, else exchanged with it, the old index then being removed. Where folders cannot be
    exchanged, the files are moved in one by one (see `_move_in`)."""
    try:
        found = os.lstat(name, dir_fd=parent)
    except FileNotFoundError:
        found = None
    if found is not None and not stat.S_ISDIR(found.st_mode):
        _remove_at(name, parent)  # a file or a link in its place holds no index
        found = None
    if found is None:
        os.replace(part, name, src_dir_fd=parent, dst_dir_fd=parent)
    elif _exchange(parent, part, name):
        _remove_at(part, parent)  # the last index, now under the part's name
    else:
        _move_in(parent, part, name)


def _exchange(parent: int, first: str, second: str) -> bool:
    """Exchange the entries `first` and `second` of the folder `parent` in one step. False where the system
    or its file system cannot; any other failure raises OSError."""
    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
    except (ImportError, OSError):
        return False
    call = getattr(libc, "renameat2", None) or getattr(libc, "renameatx_np", None)
    if call is None:
        return False
    call.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    call.restype = ctypes.c_int
    if call(parent, os.fsencode(first), parent, os.fsencode(second), _EXCHANGE) == 0:
        return True
    code = ctypes.get_errno()
    if code in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP):
        return False
    raise OSError(code, os.strerror(code), second)


def _move_in(parent: int, part: str, name: str) -> None:
    """Move the files of the folder `part` into the folder `name` one by one, `index.json` taken out first and
    put back last, so a reader finds no index between them, never a mix."""
    source = os.open(part, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=parent)
    try:
        target = os.open(name, os.O_RDONLY | _DIRECTORY | _NOFOLLOW, dir_fd=parent)
        try:
            with contextlib.suppress(FileNotFoundError):
                os.unlink("index.json", dir_fd=target)
            for file in FILES:
                os.replace(file, file, src_dir_fd=source, dst_dir_fd=target)
        finally:
            os.close(target)
    finally:
        os.close(source)
    _remove_at(part, parent)
