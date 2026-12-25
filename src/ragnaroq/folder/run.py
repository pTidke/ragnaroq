"""The two ways in: `index`, which reads a folder and writes its `.ragnaroq`, and `plan`, which only says what
`index` would do."""

import contextlib
import errno
import os
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

from ..config import Config
from ..isolation import FileReader, Writer, no_room, say
from ..jobs import FILES_A_JOB, Line, Slots, free_files
from ..jobs import count as jobs_for
from ..model import Model
from ..ocr import LineReader, OcrEngine, available
from ..semantic.groups import group
from ..semantic.model import DocumentMetadata, Grounded
from ..semantic.overrides import Settings
from ..semantic.stage import NameReader, reader_identity
from .files import Found, _load_options, _load_overrides, walk
from .keys import _as_the_engines_allow, _settings
from .names import (
    _kept_answer,
    _name_files,
    _names_go_note,
    _relabel,
    _stage_off_note,
    _unapplied_notes,
    _under_its_key,
)
from .outputs import Changes, _says_otherwise, _write_chunks, _write_folder_files, compare
from .planner import LOST, Plan, Step, _Planner, _Todo, _unmatched_notes
from .reading import _Context, _Contexts, _cut_one, _Done, _Private, _read_again, _read_one, _Task
from .settings import _changed, _is_there, _recorded
from .state import (
    _DIRECTORY,
    MANIFEST_VERSION,
    FileEntry,
    FolderError,
    Manifest,
    _copy_stored,
    _differs,
    _existing_dir,
    _install,
    _kept,
    _leftover_ids,
    _load_manifest,
    _load_outputs,
    _lock,
    _open_dir,
    _open_state,
    _present,
    _remove_at,
    _State,
    _sweep,
    _unless_short,
    _write_file,
    file_id,
)

UNSUPPORTED = "ragnaroq index works on Linux and macOS only in this version."


class IndexReport(Model):
    manifest: Manifest
    changes: Changes
    failed: int = 0
    needs_review: bool = False
    changed_settings: list[str] = []  # a line for each setting that is not what it was in the last run
    notes: list[str] = []
    steps: list[Step] = []  # one for each file of the manifest, in its order
    seconds: float = 0  # that the run took


def _check_room() -> None:
    """Stop a run that could open hardly any more files before it judges one. The libraries that read would seem
    to be missing, so it would read every file again, and fail on each for want of a pipe to its reader."""
    free = free_files()
    if free is not None and free < FILES_A_JOB:
        raise FolderError(
            f"This process can open only {free} more files, and a run needs {FILES_A_JOB}. Nothing was read or "
            "written. Raise its limit on open files (ulimit -n), or close some."
        )


def supported() -> bool:
    """Whether `index` runs on this system: it needs os.fwalk and POSIX file locks (Linux and macOS)."""
    return os.name == "posix" and hasattr(os, "fwalk")


def options(root: Path | str) -> dict[str, str | int | bool]:
    """The table `[index]` of the folder's `ragnaroq.toml`: options of `ragnaroq index`, by their long names. The
    command takes them for its own; `index` and `plan` only check them, and go by their arguments."""
    if not supported():
        raise FolderError(UNSUPPORTED)
    _check_room()
    with _opened(Path(root)) as root_fd:
        return _load_options(root_fd)


@contextlib.contextmanager
def _opened(root: Path) -> Iterator[int]:
    try:
        root_fd = os.open(root, os.O_RDONLY | _DIRECTORY)
    except OSError:
        raise FolderError(f"{root} is not a folder.") from None
    try:
        yield root_fd
    finally:
        os.close(root_fd)


def index(
    root: Path | str,
    config: Config | None = None,
    *,
    engines: Sequence[OcrEngine] | None = None,
    third_reader: LineReader | None = None,
    describer=None,
    namer: NameReader | None = None,
    fresh: bool = False,
    progress: Callable[[str, str], None] | None = None,
    each: Callable[[FileEntry, Step], None] | None = None,
    notice: Callable[[str], None] | None = None,
) -> IndexReport:
    """Index the folder `root` as `ragnaroq index` does: what it writes is in `.ragnaroq/`, and the report says
    how the run went (`failed` files, and whether something `needs_review`). Raises `FolderError` when the folder
    cannot be indexed. `config` holds the settings (default: those of the command). `engines=None` uses the OCR
    engines installed here; `[]` reads text layers only. `describer` (off by default) writes a
    sentence for each image, kept as a label. `namer` (off by default) names each document's issuer
    and parties from its stored reading. `fresh` reads every file again. When a file is done, `each` is
    called with its entry and its step, and `progress` with its path and its status. Before any file is read,
    `notice` is called with a line for each setting that is not what it was in the last run
    (`changed_settings`). The options in the table `[index]` of the folder's `ragnaroq.toml` are those of the
    command: they are not used here."""

    def tell(entry: FileEntry, step: Step) -> None:
        if progress:
            progress(entry.path, entry.status)
        if each:
            each(entry, step)

    if not supported():
        raise FolderError(UNSUPPORTED)
    _check_room()
    config = config or Config()
    root = Path(root)
    with contextlib.ExitStack() as stack:
        root_fd = stack.enter_context(_opened(root))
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
            notice,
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
        root_fd = stack.enter_context(_opened(root))
        chosen = _load_overrides(root_fd, config)
        held, old, noted = _State(root_fd, -1, -1, -1), None, len(notes)
        state = _open_state(root_fd, make=False)
        if state is not None:
            stack.callback(os.close, state)
            held.state = state
            files = _existing_dir("files", state)
            if files is not None:
                stack.callback(os.close, files)
                held.files = files
            old = _load_manifest(held, notes)
        resumes = old is not None or len(notes) == noted  # a note here says that the manifest cannot be used
        if engines is None:
            engines = available(config.languages, timeout=config.ocr_timeout_seconds)
        engines = list(engines)
        config = _as_the_engines_allow(config, engines)
        settings = _settings(config, engines, third_reader, describer)
        before = _present(old)
        recorded = _recorded(config, settings, reader_identity(namer) if namer is not None else None)
        changed = _changed(held, old, recorded, settings, before.values(), config)
        planner = _Planner(held, os.path.realpath(root), config, settings, chosen, before, fresh, resumes)
        steps = []
        for found in walk(root_fd):
            todo = planner.todo(found)
            steps.append(Step(path=found.path, action=todo.action, why=todo.why))
        steps.sort(key=lambda step: step.path)
        indexed = {step.path for step in steps if step.action != "skipped"}
        was = sorted(entry.path for entry in before.values())
        notes += _unmatched_notes(chosen, steps)
        if namer is not None:
            _unapplied_notes(chosen, indexed, notes)
        else:
            _stage_off_note(chosen, notes)
            if go := _names_go_note(entry for entry in before.values() if entry.path in indexed):
                notes.append(go)
    removed = [path for path in was if path not in indexed]
    return Plan(steps=steps, removed=removed, changed_settings=changed, notes=notes)


def _tell(notice: Callable[[str], None] | None, line: str) -> None:
    if notice:
        with contextlib.suppress(OSError):  # a closed pipe, a full disk: reporting is not the work
            notice(line)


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
    notice: Callable[[str], None] | None = None,
) -> IndexReport:
    started, notes = time.monotonic(), []
    if engines is None:
        engines = available(config.languages, timeout=config.ocr_timeout_seconds)
    engines = list(engines)
    config = _as_the_engines_allow(config, engines)
    noted = len(notes)
    old = _load_manifest(held, notes)
    resumes = old is not None or len(notes) == noted  # a note here says that the manifest cannot be used
    leftover = set() if old else _leftover_ids(held)
    before = _present(old)
    readers = [reader for reader in (*engines, third_reader, describer) if reader is not None]
    slots = Slots(jobs_for(config, readers))
    settings = _settings(config, engines, third_reader, describer, slots.data)
    identity = reader_identity(namer) if namer is not None else None
    recorded = _recorded(config, settings, identity)
    changed = _changed(held, old, recorded, settings, before.values(), config)
    for line in changed:
        _tell(notice, line)
    if namer is None and (go := _names_go_note(e for e in before.values() if _is_there(held, e.path))):
        _tell(notice, go)
    planner = _Planner(held, real_root, config, settings, chosen, before, fresh, resumes)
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
            was = before.get(entry.file_id)
            if was is not None and not _differs(was, entry):
                if _says_otherwise(held, was, entry, out):
                    altered.add(entry.file_id)
            answer = _kept_answer(held, entry.file_id)
            if answer is not None:
                beside = _kept(held, entry.file_id, "entry.json", 1 << 26)
                (out / "names.json").write_bytes(_under_its_key(answer, entry, beside))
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
    notes += _unmatched_notes(chosen, steps)
    _name_files(held, entries, outputs, chosen, namer, identity, config, notes)
    # Confirmed values and [names] only; with no namer there are no values, and [names] does nothing.
    ordered = [outputs[entry.file_id][0] for entry in entries if entry.file_id in outputs]
    groups = group(ordered, chosen.names if namer is not None else {})
    relabelled = _relabel(held, entries, outputs, groups, before, kept, notes)
    if old is not None and old.schema_version != MANIFEST_VERSION:
        # An upgrade: every chunk gains keys. The manifest is written last, so a run that resumes an
        # interrupted upgrade still finds the old version here, and lists every chunk again, those it had
        # already relabelled too (their bytes no longer change). Listing a chunk twice is safe.
        relabelled |= {chunk_id for entry in entries for chunk_id in entry.chunk_ids}
    manifest = Manifest(settings=recorded, files=entries)
    changes = compare(old, manifest, leftover, relabelled, altered)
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
        changed_settings=changed,
        notes=notes,
        steps=steps,
        seconds=time.monotonic() - started,
    )
