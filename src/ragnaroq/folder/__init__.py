"""`ragnaroq index`: a folder of files made ready for retrieval, and kept ready.

Everything is written under `<folder>/.ragnaroq/`, or in the folder that `state_dir` names (state.py); the
originals are only ever opened for reading. A run reads each supported file, writes `files/<file_id>/` for
it, and ends with the folder's files: `chunks.jsonl` (every file's chunks, by path), `changes.json` (what
differs from the last run, for a vector database to follow), `metadata.json` (the catalogue, every
document's entry, the links between documents and the glossary), `chunking-plan.json` and
`chunking-plan.md`, and last `manifest.json` (so a run that is interrupted only costs the next run some
reading). `index/keyword.sqlite` is made from `chunks.jsonl`, for search (keyword.py).

One file's failure never stops the run. A file that is unchanged since the last run, read with the same
reading key, is not read again, unless it is a page and a picture beside it is not what it was then
(`FileEntry.pictures`); when its judging key changed (a trust rule, or a setting of one) it is judged
again from the `document.json` it already has, and cut, and when only its chunking key changed (the chunk size,
the override that applies to it, a new chunking rule) its metadata and chunks are made again from that. A file
whose bytes were at another path in the last run, or are at another path of the folder too, is not read either:
its output is made from the `document.json` of that path. A file that `Config.exclude` leaves out is not read.
`ragnaroq.toml` at the folder's root may name a strategy for files, and hold options of the command (`[index]`).
The manifest records the settings of the run, so the next one can say which of them changed.

A file of which a time or memory limit, or OCR that failed, left a page or an image unread is read
once more by the next run (`FileEntry.retry`), and then left alone until its bytes, its settings or
the limit change.

With a `namer` (a names reader, see semantic/stage.py) a last pass names each ok or review file from its
stored `document.json`: it never reads the original, never runs OCR and never re-cuts chunks. The model's
reply is kept in the file's `names.json`; `names` in the file's entry says what the metadata was made from
(the file, its reading, the model, the backing rules (`BACKING_VERSION`), and the file's `[confirm]` and
`[reject]`).

Up to `jobs` files are read, judged or cut again at once (jobs.py), each in a private folder. Only the main thread
touches `.ragnaroq`: it puts a file's output in place as soon as the job is done, and records the files in the
order of the walk. What is written does not depend on the number of jobs.

Someone may be writing into the folder while it is indexed, so nothing here works by path
after a first open: `.ragnaroq` is opened once and its descriptor held; `files/` and `tmp/`
are opened from it; every write, rename and removal inside it names a file relative to one
of those descriptors. The folder is walked, and each original opened, relative to the
descriptor of the folder, never following a link. POSIX only (Linux, macOS).

The parts, each of which imports only from those above it:

    state.py     what is kept: `.ragnaroq`, by descriptor, and the entry of each file
    files.py     the files of the folder: the walk, their bytes, and `ragnaroq.toml`
    decided.py   what a person decided on them: `ragnaroq-review.toml`
    keys.py      when a file is read, judged or cut again: its three keys, and the limits it reached
    settings.py  the settings of a run as the manifest records them, and which of them changed
    reading.py   one file, read or cut again in a job
    planner.py   what is to be done with each file, and why
    outputs.py   what a run writes for the whole folder
    names.py     the names pass and the relabel pass
    run.py       `index` and `plan`
"""

from .decided import decisions_of, unapplied_notes, undecided_notes  # noqa: F401
from .names import RETRY  # noqa: F401
from .outputs import Changes, Move, compare
from .planner import (  # noqa: F401
    CHANGED,
    COPIED,
    DECIDED,
    FAILED,
    FRESH,
    LOST,
    MOVED,
    NEW,
    OTHER_SETTINGS,
    PARTLY,
    PICTURES,
    RECUT,
    REJUDGED,
    Plan,
    Step,
)
from .run import UNSUPPORTED, IndexReport, index, options, plan, supported  # noqa: F401
from .settings import options_line  # noqa: F401
from .state import (  # noqa: F401
    MANIFEST_VERSION,
    READABLE_MANIFESTS,
    STATE,
    FileEntry,
    FolderError,
    Manifest,
    Setting,
    file_id,
    marked,
    other_folder,
    state_of,
)

# What the module promises. The other names above are for the rest of the program and its tests.
__all__ = [
    "Changes",
    "FileEntry",
    "FolderError",
    "IndexReport",
    "Manifest",
    "Move",
    "Plan",
    "Step",
    "compare",
    "file_id",
    "index",
    "plan",
]
