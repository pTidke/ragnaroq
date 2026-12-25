"""A file in, an anchored document out: `convert` runs every stage of a PDF in order, and gives a file of another
format to its reader. `write` puts the outputs of a document in a folder, and `name_outputs` names its issuer and
parties there."""

import hashlib
import importlib.metadata
import io
import os
import platform
import stat
import tempfile
import unicodedata
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from . import __version__, forms, isolation, policy, properties, structure, third
from .anchors import Anchor, pdf_anchor
from .config import Config
from .crosscheck import columns_inside, lies_in, text_inside, to_points
from .export.chunks import to_chunks, to_jsonl
from .export.markdown import to_markdown
from .isolation import (
    KILLED,
    NO_ROOM,
    NOT_STARTED,
    BudgetExceeded,
    PageRead,
    PageReader,
    no_room,
    say,
    unless_short,
)
from .jobs import Pages, Slots
from .jobs import count as jobs_for
from .model import Box, Document, Engine, Flag, Line, Page, Properties, Reading, Source
from .native import PARTIAL_CHARACTERS, PARTIAL_TIMES, is_image_backed
from .ocr import EngineTimeout, LineReader, OcrEngine, OcrLine, available
from .readers import ReaderRefused, detect, read_as_pdf
from .semantic.overrides import Override
from .semantic.stage import Budget, Cached, NameReader, names_key, reader_identity, run_stage

LAYER_TIMES = 2  # a line of the text layer is at most so many times as high as what OCR read of it


class ConversionError(Exception):
    """The file could not be processed at all. `rule` names a failure that was not the file's own."""

    rule = "pdf.unreadable"


# The flags of what was not read because the system had no room for its reader or for an OCR engine.
CROWDED_OUT = frozenset({NOT_STARTED, KILLED, "ocr.no-room"})
_UNREAD_BY_OCR = frozenset({"ocr.no-room", "ocr.timeout", "ocr.reader-failed"})  # each an engine that failed
# Why a PDF could not be opened, when another try may open it.
_NOT_ITS_FAULT = frozenset({"budget.open-time", "budget.open-memory", NOT_STARTED, KILLED})


def _has(dictionary, key: str) -> bool:
    """Whether a PDF dictionary holds something under `key`. An entry that is null, or that names an object that is
    null or does not exist, is as good as left out (ISO 32000-1, 7.3.9 and 7.3.10)."""
    from pypdf.generic import is_null_or_none

    value = dictionary.get(key)
    try:
        return bool(value) and not is_null_or_none(value)
    except Exception as error:  # what it names cannot be read, but the entry is there
        unless_short(error)
        return True


def _failure(error: ReaderRefused | BudgetExceeded) -> ConversionError:
    """The error of a reader as the one that `convert` raises, with the reader's rule."""
    failure = ConversionError(error.message)
    failure.rule = error.rule
    return failure


def _name_of(data: bytes) -> str:
    """A name for bytes that came with none, from the format that their content shows."""
    fmt = detect("", data)
    if fmt is None:
        failure = ConversionError(
            "These bytes are not a PDF, a Word, Excel or PowerPoint file, or a whole web page. For another format, "
            'give the name of the file too: convert(data, filename="notes.md").'
        )
        failure.rule = "format.unknown"
        raise failure
    return f"document.{fmt}"


def _preflight(
    data: bytes, config: Config
) -> tuple[int, list[Flag], list[tuple[float, float]], Properties | None]:
    from pypdf import PdfReader
    from pypdf.generic import is_null_or_none

    if len(data) > config.max_bytes:
        raise ConversionError("The file is larger than the byte budget.")
    if not data.startswith(b"%PDF-"):
        raise ConversionError("The file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ConversionError("The PDF is encrypted.")
        count = len(reader.pages)
        sizes = []
        for page in reader.pages:
            try:
                sizes.append((float(page.cropbox.width), float(page.cropbox.height)))
            except Exception:  # a page whose size cannot be read still gets a place
                sizes.append((0.0, 0.0))
        root = reader.trailer["/Root"]
        names = root.get("/Names")
        names = {} if is_null_or_none(names) else names.get_object()  # as good as left out: see `_has`
        active = _has(root, "/OpenAction") or _has(root, "/AA") or _has(names, "/JavaScript")
        attached = _has(names, "/EmbeddedFiles")
    except ConversionError:
        raise
    except Exception as error:  # on a damaged file pypdf raises more than its own errors
        unless_short(error)
        raise ConversionError("The PDF could not be parsed.") from error
    flags = []
    if active:
        flags.append(
            Flag(
                rule="pdf.active-content", severity="review", message="Has actions or scripts; none are run."
            )
        )
    if attached:
        flags.append(
            Flag(rule="pdf.embedded-files", severity="review", message="Has attachments that were not read.")
        )
    flags += forms.of_document(reader)
    return count, flags, sizes, properties.of_pdf(reader)


def _ocr(engine: OcrEngine, image, config: Config, points: bool = True) -> list[tuple]:
    """The engine's lines with their boxes: in PDF points for a rendered page, else in the
    image's own pixels."""
    if not points:
        return [
            (Box(x0=line.box[0], top=line.box[1], x1=line.box[2], bottom=line.box[3]), line)
            for line in engine.read(image, config.languages)
        ]
    dpi = image.info.get("dpi", (config.dpi,))[0]
    return [(to_points(line, dpi), line) for line in engine.read(image, config.languages)]


def reader_failed(engine: OcrEngine, what: str, error: Exception) -> Flag:
    """The flag of a page or an image (`what`) that `engine` could not read."""
    rule, message = "ocr.reader-failed", f"ocr:{engine.name} could not read this {what} ({say(error)})."
    if no_room(error):
        rule = "ocr.no-room"
        message = (
            f"The system had no room for ocr:{engine.name} to read this {what}: {NO_ROOM} ({say(error)})."
        )
    return Flag(rule=rule, severity="review", message=message)


def ran_out_of_time(flag: Flag) -> bool:
    """Whether a flag says that an engine was stopped at its time limit."""
    late = f"({EngineTimeout.__name__}:" in flag.message
    return flag.rule == "ocr.timeout" or (flag.rule == "ocr.reader-failed" and late)


def _others(
    flags: list[Flag],
    image,
    engines: Sequence[OcrEngine],
    config: Config,
    *,
    points: bool = True,
    what: str = "page",
) -> list[tuple[str, list[tuple]]]:
    """Readings from the confirming engines. One failing on a page costs that page its
    confirmation, flagged, never the page: the first engine's lines stand."""
    readings = []
    for engine in engines:
        try:
            readings.append((engine.name, _ocr(engine, image, config, points)))
        except Exception as error:
            flags.append(reader_failed(engine, what, error))
    return readings


def ocr_lines(
    image,
    engines: Sequence[OcrEngine],
    config: Config,
    *,
    page: int,
    anchor: Anchor | None = None,
    prefix: str | None = None,
    flags: list[Flag] | None = None,
    points: bool = True,
    what: str = "page",
) -> list[Line]:
    """Lines from the first engine, each carrying the readings of the others.

    A rendered page (`points`) has boxes in PDF points, ids `p{page}-l{n}` and a PDF anchor
    for each line. A picture inside another kind of file has boxes in its own pixels, ids
    `{prefix}-l{n}` and the `anchor` of the picture. A confirming engine that fails is noted in
    `flags`; the first engine's failure is raised, for the caller to place."""
    first, *rest = engines
    others = _others(flags if flags is not None else [], image, rest, config, points=points, what=what)
    found = _ocr(first, image, config, points)
    lines = [_ocr_line(first.name, box, read, others, page, anchor) for box, read in found]
    return _in_rows(lines, prefix or f"p{page}", 4 if points else 12)


def _ocr_line(
    engine: str,
    box: Box,
    read: OcrLine,
    others: list[tuple[str, list[tuple]]],
    page: int,
    anchor: Anchor | None = None,
) -> Line:
    """A line that `engine` read, with what the others read there. `_in_rows` numbers it."""
    line = Line(
        id="",
        page=page,
        order=0,
        box=box,
        anchor=anchor or pdf_anchor(page, box.x0, box.top, box.x1, box.bottom),
        raw=read.text,
        text=unicodedata.normalize("NFC", read.text),
        source=f"ocr:{engine}",
    )
    _attach(line, others, read)
    return line


def _in_rows(lines: list[Line], prefix: str, row: int = 4) -> list[Line]:
    """The lines from top to bottom and from left to right, numbered in this order."""
    lines = sorted(lines, key=lambda line: (round(line.box.top / row), line.box.x0))
    for order, line in enumerate(lines):
        line.id, line.order = f"{prefix}-l{order + 1}", order
    return lines


def _scanned(page: Page, image, engines: Sequence[OcrEngine], config: Config) -> None:
    """Lines come from the first engine. Later engines only add comparison readings. The page has only the values
    of its form so far, and they are put among those lines."""
    if not engines:
        page.flags.append(
            Flag(rule="ocr.unavailable", severity="blocking", message="A scanned page and no OCR engine.")
        )
        return
    read = ocr_lines(image, engines, config, page=page.number, flags=page.flags)
    if not read:
        page.flags.append(
            Flag(
                rule="ocr.no-text", severity="blocking", message="The page has ink but OCR returned no lines."
            )
        )
    page.lines = forms.woven(read, page.lines, page.number, page.flags)


def _checked(page: Page, image, engines: Sequence[OcrEngine], config: Config) -> None:
    """Check the text layer of a page with the first engine. When this shows that the layer holds only a little of
    a scan's text, such as a stamp, the page is a scan: its other lines are those that OCR read. What the text
    layer has is kept as it is, and checked."""
    checking = engines[: config.native_crosscheck_engines]
    readings = _others(page.flags, image, checking, config)
    unread = _unread(page, readings[0][1]) if readings and readings[0][0] == engines[0].name else []
    if unread:
        readings += _others(page.flags, image, engines[len(checking) :], config)
    typed = [line for line in page.lines if line.source == forms.SOURCE]  # the page was drawn without them
    layer = [line for line in page.lines if line.source != forms.SOURCE]
    apart = [(name, forms.apart(page.lines, read)) for name, read in readings]
    for line in layer:
        # What stands under a watermark is a line of its own now, and no reading of it.
        own = [(name, [pair for pair in read if _reads(pair[0], line.box)]) for name, read in apart]
        _attach(line, own if unread else apart)
    if unread:
        read = [_ocr_line(engines[0].name, *pair, readings[1:], page.number) for pair in unread]
        lines = _in_rows(layer + read, f"p{page.number}")
        page.lines = forms.woven(lines, typed, page.number, page.flags) if typed else lines
        page.kind = "scanned"
        page.flags.append(
            Flag(
                rule="native.partial-text-layer",
                severity="review",
                message=f"The text layer holds only {page.metrics['native_characters']:.0f} characters of this "
                f"scanned page. OCR read the other {_characters(unread)}.",
            )
        )


def _characters(found: list[tuple[Box, OcrLine]]) -> int:
    return sum(len(read.text.strip()) for _, read in found)


def _reads(read: Box, line: Box) -> bool:
    """Whether what OCR read in the box `read` can be `line` of the text layer: it stands in the line and is about as
    high. The box of a watermark or a stamp, in large or turned type, holds whole lines of the scan."""
    return lies_in(read, line) and line.bottom - line.top <= LAYER_TIMES * (read.bottom - read.top)


def _unread(page: Page, found: list[tuple[Box, OcrLine]]) -> list[tuple[Box, OcrLine]]:
    """What OCR found on a page outside its text layer, when that is most of the text of a scan, else nothing."""
    if not is_image_backed(page):
        return []
    layer = [line.box for line in page.lines if line.source != forms.SOURCE]
    outside = [pair for pair in found if not any(_reads(pair[0], box) for box in layer)]
    enough = max(PARTIAL_CHARACTERS, PARTIAL_TIMES * page.metrics["native_characters"])
    return outside if _characters(outside) >= enough else []


def _attach(line: Line, readings: list[tuple[str, list[tuple]]], own: OcrLine | None = None) -> None:
    if own is not None:
        line.readings.append(Reading(source=line.source, text=own.text, confidence=own.confidence))
    for name, lines in readings:
        other = text_inside(line.box, lines)
        line.readings.append(
            Reading(
                source=f"ocr:{name}",
                text=other.text if other else "",
                confidence=other.confidence if other else None,
                columns=columns_inside(line.box, lines),
            )
        )


def _read_image(
    got: PageRead, size, engines: Sequence[OcrEngine], config: Config, done: Callable[[], None]
) -> Page:
    """The page once its image is read: a scan's lines, or what the engines say of its text layer. The image
    is let go here, and `done` frees its place for the next one."""
    page, image, got.image = got.page, got.image, None
    try:
        if page.kind == "scanned":
            _scanned(page, image, engines, config)
        else:
            _checked(page, image, engines, config)
        return page
    except EngineTimeout as error:  # of the first engine, on a scan: only there is it raised
        message = f"ocr:{engines[0].name} did not read the page: {error}."
        return _failed(size, page.number, "ocr.timeout", message)
    except Exception as error:  # the same, for any other reason: one bad page must not lose the others
        flag = reader_failed(engines[0], "page", error)
        return _failed(size, page.number, flag.rule, flag.message)
    finally:
        del image
        done()


def _start_page(
    number: int,
    size: tuple[float, float],
    reader: PageReader,
    crosscheck: bool,
    engines: Sequence[OcrEngine],
    config: Config,
    pages: Pages,
) -> Callable[[], Page]:
    """Read page `number` in the worker, once there is a place for its image, and start reading the image.
    What it returns waits for the page."""
    if number > config.max_pages:
        page = _failed(size, number, "budget.page-limit", "Beyond the page budget; not read.")
        return lambda: page
    done = pages.image()
    try:
        got = reader.read(number, crosscheck)
        page = got.page
    except BudgetExceeded as error:
        got, page = None, _failed(size, number, error.rule, error.message)
    except MemoryError:  # of this process, which other pages use too
        got, page = None, _without_memory(size, number)
    except Exception as error:  # one bad page must not lose the others
        got, page = None, _failed(size, number, "page.failed", str(error) or say(error, " while reading"))
    if got is not None and got.hidden:
        page.flags.append(
            Flag(
                rule="page.hidden-text",
                severity="review",
                message=f"{got.hidden} characters lie outside the visible page area. They "
                "are not shown by PDF viewers and were left out.",
            )
        )
    if got is None or got.image is None:
        done()
        return lambda: page
    try:
        result = pages.run(_read_image, got, size, engines, config, done)
    except MemoryError:  # not even for `_read_image` to say so: with one job it was read here
        done()
        return lambda: _without_memory(size, number)

    def its_image_read() -> Page:
        try:
            return result()
        except MemoryError:  # the same, or its thread ended
            done()
            return _without_memory(size, number)

    return its_image_read


def _missing(page: Page) -> tuple[bool, int]:
    """What a reading of a page lacks: the page itself, or what so many engines read of it."""
    return page.kind == "failed", sum(flag.rule in _UNREAD_BY_OCR for flag in page.flags)


def ocr_data(engines: Sequence[OcrEngine], config: Config, slots: Slots) -> dict[str, str]:
    """For `Engine.components`: the data that each engine which says so reads the languages with."""
    return {
        f"ocr:{engine.name}:{language}": said
        for engine in engines
        for language, said in slots.data(engine, config.languages).items()
    }


def convert(
    source: str | Path | bytes,
    *,
    config: Config | None = None,
    engines: Sequence[OcrEngine] | None = None,
    filename: str | None = None,
    third_reader: LineReader | None = None,
    third_cache: str | Path | None = None,
    slots: Slots | None = None,
) -> Document:
    """Convert one file of any format that RAGnaroq reads: a path, or its bytes with its name as `filename` (a
    PDF, an Office file and most web pages are told by their bytes alone). `write` saves the document, with the
    pictures of a file that is not a PDF.

    Raises `ConversionError` for a file that cannot be read, with its `rule`, and `ReaderUnavailable` (of
    `ragnaroq.readers`) when the library of its format is not installed.

    The rest is for PDFs. `engines=None` uses whatever OCR engines are installed; pass `[]` to read the text
    layer only. A `third_reader` reads the scanned lines the first two readers disagree on, and the verdict is
    decided again with its reading. `config.jobs` pages are read at once, in threads; the result does not depend
    on it. `slots` is the share that an `index` run gives each of its files (see jobs.py)."""
    config = config or Config()
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    name = filename or (_name_of(data) if isinstance(source, bytes) else Path(source).name)
    try:
        if not read_as_pdf(name, data):
            read = isolation.read_file(data, name, config, base=None)
            read.document._pictures = read.images
            return read.document
    except (ReaderRefused, BudgetExceeded) as error:
        raise _failure(error) from error
    count, flags, sizes, claims = _preflight(data, config)
    if engines is None:
        engines = available(config.languages, timeout=config.ocr_timeout_seconds)
    engines = list(engines)
    slots = slots or Slots(jobs_for(config, [*engines, *filter(None, [third_reader])]))
    # Asked before any page is read, so a third reader that cannot run (no torch) fails
    # now; its model is still loaded only when a crop needs it.
    third_version = slots.version(third_reader) if third_reader is not None else None
    data_read = ocr_data(engines, config, slots)  # now too: without room for it nothing is read in vain
    crosscheck = bool(engines and config.native_crosscheck_engines)
    turns = [slots.share(engine) for engine in engines]

    def start(number: int, at_once: Pages) -> Callable[[], Page]:
        return _start_page(number, sizes[number - 1], reader, crosscheck, turns, config, at_once)

    try:
        reader = PageReader(data, config)
    except BudgetExceeded as error:
        raise (_failure(error) if error.rule in _NOT_ITS_FAULT else ConversionError(error.message)) from error
    with reader, slots.watch(reader):  # at once: what failed before it would leave the process behind
        with slots.pages() as at_once:
            waiting = [start(number, at_once) for number in range(1, count + 1)]
            pages = [page() for page in waiting]
        if slots.jobs > 1:  # what found no room beside the other pages may find it when they are done
            with slots.pages(1) as one_by_one:
                for at, page in enumerate(pages):
                    if any(flag.rule in CROWDED_OUT for flag in page.flags):
                        again = start(page.number, one_by_one)()
                        pages[at] = min(again, page, key=_missing)  # a second try takes nothing away
        readable = reader.page_count
    components = {
        package: importlib.metadata.version(package)
        for package in ("pdfplumber", "pypdf", "pypdfium2", "pydantic", "Pillow")
    }
    components["python"] = platform.python_version()
    for engine in engines:
        components[f"ocr:{engine.name}"] = slots.version(engine)
    components |= data_read
    if third_reader is not None:
        components[f"vlm:{third_reader.name}"] = third_version
    document = Document(
        source=Source(
            sha256=hashlib.sha256(data).hexdigest(),
            bytes=len(data),
            filename=name,
            pages=count,
            properties=claims,
        ),
        engine=Engine(
            name="ragnaroq",
            version=__version__,
            policy_version=config.policy.version,
            config_sha256=config.sha256(),
            components=components,
        ),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        pages=pages,
        flags=flags,
    )
    if readable is not None and readable != count:
        document.flags.append(
            Flag(
                rule="pdf.page-count-mismatch", severity="blocking", message="Readers disagree on page count."
            )
        )
    structure.apply(document, config)
    policy.decide(document, config.policy)
    if third_reader is not None:
        with slots.turn(third_reader):  # its time budget starts when its turn has come
            third.read_disputed(document, data, config, slots.guard(third_reader), third_cache)
        policy.decide(document, config.policy)
    document.title = structure.title(document)  # a settled line may now carry other text
    return document


def _failed(size: tuple[float, float], number: int, rule: str, message: str) -> Page:
    return Page(
        number=number,
        width=size[0],
        height=size[1],
        kind="failed",
        flags=[Flag(rule=rule, severity="blocking", message=message)],
    )


def _without_memory(size: tuple[float, float], number: int) -> Page:
    return _failed(size, number, KILLED, "No memory was left to read this page.")


def write(
    document: Document,
    out: str | Path,
    config: Config | None = None,
    images: dict[str, bytes] | None = None,
    *,
    override: Override | None = None,
    path: str | None = None,
    parents: bool = True,
) -> dict[str, Path]:
    """Write the four output files and return their paths. With `images` (a reader's
    figure id to bytes; default: those of the file that `convert` read), each distinct image
    is saved under `images/` first, so the files carry the saved paths. `metadata.json` holds
    what `describe` found and the chunking the rules chose (or `override` made); the chunks
    are cut by exactly that choice. `path` is the file's path for matching overrides and naming chunks (default: the document's filename).
    `out` is made when it is missing, and so are the folders above it, unless `parents` is off."""
    from . import figures
    from .readers import ReadResult
    from .semantic.describe import describe
    from .semantic.rules import choose

    config = config or Config()
    out = Path(out)
    out.mkdir(parents=parents, exist_ok=True)
    images = document._pictures if images is None else images
    if images is not None:
        figures.save(ReadResult(document, images), out, config)
    path = path or document.source.filename
    meta = describe(document, path=path)
    choice = choose(meta, config, override)
    meta.chunking = choice
    chunks = to_chunks(document, config, path=path, choice=choice, meta=meta)
    files = {
        "document": out / "document.json",
        "markdown": out / "document.md",
        "chunks": out / "chunks.jsonl",
        "metadata": out / "metadata.json",
    }
    files["document"].write_text(document.model_dump_json(indent=2), encoding="utf8")
    files["markdown"].write_text(to_markdown(document), encoding="utf8")
    files["chunks"].write_text(to_jsonl(chunks), encoding="utf8")
    files["metadata"].write_text(meta.model_dump_json(indent=2), encoding="utf8")
    return files


NAMES_CACHE_LIMIT = 1 << 26  # a names.json larger than this is not one (folder.NAMES_LIMIT)


def _replace_file(path: Path, data: bytes) -> None:
    """Write `data` to `path` through a temporary file in the same folder, so a reader sees the old file or
    the new one and an interruption leaves no half-written file."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        umask = os.umask(0)
        os.umask(umask)
        os.fchmod(handle, 0o666 & ~umask)  # as a plain write makes it, not mkstemp's 0600
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _write_if_changed(path: Path, data: bytes) -> None:
    try:
        if path.read_bytes() == data:
            return
    except OSError:
        pass
    _replace_file(path, data)


def name_outputs(out: Path, document: Document, namer: NameReader, config: Config) -> None:
    """Name one converted document and label its chunks: the names stage of `convert --semantic`.

    It runs after `write`, from the stored `document` and the files in `out` only: the source file is not
    read again and no OCR runs. The model's reply is kept in `out/names.json` under the key of the file, how
    it was read and the reader, so a second run with the same reader asks nothing. The names are put in
    `out/metadata.json` (`[confirm]` and `[reject]` do not apply to one file), grouped as the one document's
    own names, and set on every chunk of `out/chunks.jsonl`. A file is written only when its bytes change;
    `document.json`, `document.md` and the chunks' text and ids never change."""
    from .export.chunks import relabel_jsonl
    from .semantic.groups import group
    from .semantic.model import DocumentMetadata

    out = Path(out)
    # the folder's reading key, without chunk_chars: a change of chunk size asks the model nothing (spec 8)
    key = names_key(document.source.sha256, config.folder_reading_sha256(), reader_identity(namer))
    cached = None
    try:
        state = (out / "names.json").lstat()
        if stat.S_ISREG(state.st_mode) and state.st_size <= NAMES_CACHE_LIMIT:  # never a FIFO or a link
            cached = Cached.from_json((out / "names.json").read_bytes())
    except OSError:  # none there, or not a file: nothing is cached
        pass
    names, written = run_stage(
        document, namer, config.names, key=key, cached=cached, budget=Budget(config.names.budget_seconds)
    )
    if written is not None and written != cached:
        _replace_file(out / "names.json", written.to_json())
    meta = DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))
    kept = [flag for flag in meta.flags if not flag.rule.startswith("names.")]
    meta = meta.model_copy(
        update={
            "issuers": names.issuers,
            "parties": names.parties,
            "proposed": names.proposed,
            "aliases": names.aliases,
            "places": names.places,
            "flags": [*kept, *names.flags],
        }
    )
    _write_if_changed(out / "metadata.json", meta.model_dump_json(indent=2).encode("utf8"))
    issuer, parties = group([meta], {}).labels(meta)
    chunks = (out / "chunks.jsonl").read_bytes().decode("utf8")
    relabelled, _ = relabel_jsonl(chunks, issuer, parties)
    _write_if_changed(out / "chunks.jsonl", relabelled.encode("utf8"))
