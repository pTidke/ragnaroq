"""One file, in a job: read, or only judged or cut again, and written to a private folder of its own."""

import contextlib
import errno
import hashlib
import json
import queue
import shutil
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import TypeAdapter

from .. import figures, isolation, policy, structure
from ..config import Config
from ..decisions import Decisions
from ..isolation import (
    KILLED,
    NO_ROOM,
    NOT_STARTED,
    BudgetExceeded,
    FileReader,
    Packed,
    Writer,
    WriterFailed,
    no_room,
)
from ..jobs import Slots
from ..model import Document, Flag
from ..ocr import LineReader, OcrEngine
from ..pipeline import CROWDED_OUT, ConversionError, convert, ocr_data, ran_out_of_time, write
from ..policy import VLM, needs_review, unchecked_pages
from ..readers import ReaderRefused, ReaderUnavailable, refused_document
from ..semantic.describe import mentions as describe_mentions
from ..semantic.model import DocumentMetadata, Grounded
from ..semantic.overrides import Override
from ..third import candidates
from .files import Found, Read
from .keys import TIMEOUT_TRIES, _chunking_key, _hash, _judging_key, _reader_name, _same_rules, _waits
from .state import PICTURES_FILE, FileEntry, _copy_stored, _ids_in, _State, _unless_short, file_id

# The flags of a page or an image that another try may read, and what they say stopped this one. A page that
# breaks a limit by what it holds (`budget.page-glyphs`), or that crashes its reader, would do so again.
UNREAD = {
    "budget.page-time": "page time",
    "budget.open-time": "page time",
    "budget.open-memory": "page memory",
    "budget.page-memory": "page memory",
    NOT_STARTED: "page room",
    KILLED: "page room",
    "ocr.no-room": "ocr room",
    "ocr.timeout": "ocr time",
    "ocr.reader-failed": "ocr",  # "ocr time" when it ran out of time
}
# How a file fails for which this process has no memory. Another run may have it.
_NO_MEMORY = (KILLED, "Reading the file ran out of memory.")
# More rows, or columns, than a table without cells can have: each takes a byte of its file, and none over 100 MiB
# is read. One with cells may say more: a sheet's rows have the numbers that are written in it.
_MOST_ROWS = 2**27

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

    def decided(self, data: bytes) -> Decisions | None:
        """What a person decided on a file with these bytes."""
        decided = self.settings.get("decided")
        return decided.get(hashlib.sha256(data).hexdigest()) if decided else None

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
    pictures: str = ""  # `FileEntry.pictures` of a page that was read
    # Of a document that was judged again: the lines that only these rules leave to a third reader, which it has
    # not seen.
    unsettled: int = 0
    unapplied: list[str] = field(default_factory=list)  # what a person decided that does not hold for it, and why


def _crowded_out(document: Document) -> str:
    """What the first flag of a document says for which the system had no room (`CROWDED_OUT`), or ""."""
    for page in document.pages:
        for flag in (*page.flags, *(flag for figure in page.figures for flag in figure.flags)):
            if flag.rule in CROWDED_OUT:
                return flag.message
    return ""


def _unread_in(document: Document) -> dict[str, list[int]]:
    """The pages of a document that a limit or OCR left unread, wholly or in part, by what stopped them (see
    `UNREAD`). 0 stands for an image of a file that has no pages."""

    def cause(flag: Flag) -> str:
        return "ocr time" if flag.rule in UNREAD and ran_out_of_time(flag) else UNREAD.get(flag.rule, "")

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
    document: Document,
    out: Path,
    config: Config,
    override: Override | None,
    path: str,
    failed: bool = False,
    decisions: Decisions | None = None,
) -> _Made:
    """Write what is made from a document that was just read into `out`, chunked as `override` (the one that matches
    its path, or None) says, once what a person decided on its content is applied: no reader knows of that."""
    _, unapplied = _judge(document, config, decisions) if decisions else (0, [])
    made = _write_judged(document, out, config, override, path, failed)
    made.unapplied = unapplied
    return made


def _write_judged(
    document: Document, out: Path, config: Config, override: Override | None, path: str, failed: bool
) -> _Made:
    """The same from a document that has its last verdicts."""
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


def _write_pictures(states: Mapping[str, str], out: Path) -> str:
    """`pictures.json` of a page: what each picture beside it was when it was read (`Images.states`). Returns its
    SHA-256, or "" and writes nothing for a file that names none."""
    if not states:
        return ""
    data = json.dumps(states, indent=2).encode()
    (out / PICTURES_FILE).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _write_packed(
    packed: Packed,
    out: Path,
    config: Config,
    override: Override | None,
    path: str,
    decisions: Decisions | None,
    seconds: float,
) -> _Made:
    """The same from what a reader sent, when no model is to read its images. `seconds` are left of the file's
    time limit."""
    result = packed.load()
    if packed.figures:  # else both would only judge again what the reader has judged
        deadline = time.monotonic() + seconds
        figures.describe(result, [], config, deadline=deadline)
        figures.save(result, out, config, deadline=deadline, parents=False)
    made = _write_document(result.document, out, config, override, path, decisions=decisions)
    made.pictures = _write_pictures(result.pictures, out)
    return made


def _judge(document: Document, config: Config, decisions: Decisions | None) -> tuple[int, list[str]]:
    """Judge a stored document again, so that it is what a fresh reading under the rules of now would give, with what
    a person decided on it. Returns how many of its lines only these rules leave to a third reader: it reads what two
    readers disagree on, so it has not seen them; and what a person decided that does not hold for it."""

    def for_a_third() -> set[str]:
        return {line.id for lines in candidates(document).values() for line in lines}

    before = for_a_third()
    unapplied = policy.decide(document, config.policy, decisions)
    # A line that a third reading settles may now carry other text, and so may one that a person read. The title is
    # made from that, and in a PDF the level of a heading, from its number: `describe` gives one to each without.
    document.title = structure.title(document)
    if document.source.format == "pdf":
        for line in document.lines():
            line.level = 0
    document.engine.policy_version, document.engine.config_sha256 = config.policy.version, config.sha256()
    return len(for_a_third() - before), unapplied


def _renamed(document: Document, path: str) -> None:
    """Give a stored document the path that its file has now, wherever a reader has written it: a page that is the
    whole file is named after it, unless it has a title, and so is a file of which a limit has cut the rest."""
    was, document.source.filename = document.source.filename, path
    for page in document.pages:
        if page.kind == "body" and page.name == was:
            page.name = path
        for flag in page.flags:
            if flag.message.startswith(f"{was} has more than "):
                flag.message = path + flag.message[len(was) :]


def _write_stored(
    data: bytes,
    out: Path,
    config: Config,
    override: Override | None,
    path: str,
    failed: bool,
    judge: bool,
    decisions: Decisions | None,
) -> _Made:
    """The same from a stored `document.json`, perhaps of a file with the same bytes at another path, which is judged
    again first if `judge` says so, with what a person decided on it. Raises if it is not valid."""
    document = Document.model_validate_json(data)
    empty = [table for page in document.pages for table in page.tables if not table.cells]
    if any(max(table.rows, table.columns) > _MOST_ROWS for table in empty):
        raise ValueError("a table is larger than a file can hold")  # to lay it out would take all the memory
    if document.source.filename != path:
        _renamed(document, path)
    unsettled, unapplied = _judge(document, config, decisions) if judge else (0, [])
    made = _write_judged(document, out, config, override, path, failed)
    made.unsettled, made.unapplied = unsettled, unapplied
    return made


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
    started, undescribed, pictures = time.monotonic(), 0, {}
    decisions = context.decided(read.data)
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
                        _write_packed, result, out, override, found.path, decisions, left, lines=result.lines
                    )
                    return done, None
                result = result.load()
            document, pictures = result.document, result.pictures
            if any(page.figures for page in document.pages):
                undescribed = _read_images(context, result, out, started)
        lines = sum(len(page.lines) for page in document.pages)
        made = context.write(
            _write_document, document, out, override, found.path, False, decisions, lines=lines
        )
        made.undescribed, made.pictures = undescribed, _write_pictures(pictures, out)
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


@dataclass
class _Task:
    """A file that is read, or judged or cut again, by a job."""

    found: Found
    read: Read
    hashed: str  # its reading key, for the format that its first bytes and its name tell
    tries: int  # how many times in a row it was read already (see `_tries`)
    override: Override | None
    # Of a file that is only read once more for what was left unread: its entry, whose reading this run's settings
    # would give.
    last: FileEntry | None = None


@dataclass
class _Done:
    """What a job made of a file."""

    entry: FileEntry | None  # None: nothing, as there was no room
    stored: bool = False  # whether it was made from the stored document: only judged or cut again
    damaged: bool = False  # whether it was read because that could not be used
    note: str = ""  # what the run says of it
    unchecked: int = 0  # pages that no second reader read
    undescribed: int = 0  # images the describer failed on
    unapplied: Sequence[str] = ()  # what a person decided that does not hold for it, and why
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
        entry.judging, entry.pictures = _judging_key(settings, used, entry.sha256), made.pictures
    memory = config.page_memory_mb
    limits = {"file.timeout": config.file_timeout_seconds, "file.memory": memory, KILLED: memory}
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
    return _Done(
        entry,
        note=note,
        unchecked=made.unchecked,
        undescribed=made.undescribed,
        unapplied=made.unapplied,
        crowded=crowded,
    )


def _read_again(context: _Context, held: _State, task: _Task, out: Path) -> _Done:
    """Read a file once more, of which the last run left something unread. A second try, perhaps on a machine
    that is busier now, must not take away what the first one read: when it has less of any page or image, or
    none of the file, the last reading stays, judged and cut as this run does it, and counts as tried once more."""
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
        entry, again = _from_stored(context, last, data, aside, task.override)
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
    unread = _unread_in(document)
    note = _partly_read(entry, unread, config, context.slots.jobs, last.ocr_limit, why)
    return _Done(entry, note=note, unchecked=unchecked_pages(document), unapplied=again.unapplied)


def _make_again(context: _Context, task: _Task, carried: FileEntry, data: bytes, out: Path) -> _Done:
    """Judge a file again, if need be, and cut it, from its stored document (`data`). It is read when that fails, and
    when the rules now leave a line to the third reader that it has not seen."""
    damaged = False
    try:
        entry, made = _from_stored(context, carried, data, out, task.override)
        if not made.unsettled or context.third_reader is None:
            return _Done(entry, stored=True, unapplied=made.unapplied)
    except Exception as error:
        context.slots.check()
        _unless_short(error)
        damaged = True
    shutil.rmtree(out, ignore_errors=True)
    done = _read_one(context, task, out)
    done.damaged = damaged
    return done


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


def _from_stored(
    context: _Context, entry: FileEntry, data: bytes, out: Path, override: Override | None
) -> tuple[FileEntry, _Made]:
    """Make a file's metadata and chunks again in `out` from its stored `document.json` (`data`), without reading
    the file, and first its verdicts, when it was judged under other rules, or with other decisions of a person, than
    those of now. Raises if that is not valid: the file is then read again. Returns the entry with its new keys,
    status, strategy, chunk ids and counts, and what was made."""
    failed, lines = entry.status == "failed", entry.counts.get("lines", 0)
    judging = _judging_key(context.settings, entry.format, entry.sha256)
    decisions = context.settings.get("decided", {}).get(entry.sha256)
    judge = entry.judging != judging and not failed  # a file that was not read has nothing to judge
    made = context.write(_write_stored, data, out, override, entry.path, failed, judge, decisions, lines=lines)
    if _same_rules(entry.judging, judging):
        made.unsettled = 0  # what a person had decided is not of the rules: a third reader has seen all it is to see
    renewed = entry.model_copy(deep=True)
    renewed.names = renewed.labels = ""  # the new metadata has no names: the pass runs again
    renewed.settings = _hash(context.settings, entry.format)  # 0.7.2 had the rules in it
    renewed.chunking = _chunking_key(context.config, override)
    renewed.chunk_ids = made.chunk_ids
    if not failed:
        renewed.judging = judging
        renewed.status = "review" if made.review else "ok"
        renewed.strategy = made.strategy
        renewed.counts = {**made.counts, "chunks": len(made.chunk_ids)}
    return renewed, made
