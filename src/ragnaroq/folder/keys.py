"""When a file is read or cut again: its reading key, its chunking key, and the limits that it reached."""

import hashlib
import importlib.metadata
import json
from collections.abc import Sequence
from dataclasses import asdict, replace

from ..config import RULE_VERSIONS, Config
from ..isolation import KILLED, NOT_STARTED, not_now
from ..ocr import LineReader, OcrEngine, data_of
from ..readers import READER_VERSIONS, READING_VERSIONS
from ..semantic.overrides import Override
from ..semantic.rules import CHUNKING_VERSION
from .state import FileEntry

TIMEOUT_TRIES = 2  # a file that timed out or was read in part is tried once more, then left as it is

# A failure that may not happen again: the file is read again next run. A refusal (a zip bomb,
# a truncated file) and a crash or memory failure are the file's own, so they are carried over
# like any result; so, after TIMEOUT_TRIES, is a timeout.
TRANSIENT = frozenset({"file.unreadable", "file.changed", "reader.unavailable", NOT_STARTED})
# A failure that may have come from how busy the machine was. The file is tried once more, like a timeout.
BUSY = frozenset({"file.timeout", "budget.open-time", "budget.open-memory", KILLED})
# Seconds that are as good as no limit, some 23 days. No infinity is stored: JSON has none.
_NO_LIMIT = 2_000_000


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
        if not_now(error):
            raise  # it could at another moment: every file would be read again, and once more after that
        return [getattr(thing, "name", "?"), "unknown"]


# Where each setting goes in a reading key (see `_body`). One that none of these names is in every key, so a new
# setting that nobody placed makes every file be read again; left out, a change of it would go unseen.
_IN_NO_KEY = (
    "chunk_chars",  # in the chunking key
    "file_timeout_seconds",  # a failure records the limit it broke (FileEntry.limit)
    "ocr_timeout_seconds",  # so does a page or an image that OCR did not read in time (FileEntry.ocr_limit)
    "exclude",  # a file that it leaves out has no key, and no other file is read otherwise for it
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
    "drop_furniture",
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
    config: Config,
    engines: Sequence[OcrEngine],
    third_reader: LineReader | None,
    describer=None,
    data=data_of,
) -> dict:
    """What the reading keys of a run are made from: the settings that are in one, and what reads images. To the
    name and version of an OCR engine comes the `data` that it says it reads with: with other data it reads
    something else."""
    given = {**asdict(config), **asdict(config.policy)}
    return {
        "given": {name: value for name, value in given.items() if name not in _IN_NO_KEY},
        "ocr": [[*_identity(engine), *filter(None, [data(engine, config.languages)])] for engine in engines],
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


def _chunking_key(config: Config, override: Override | None) -> str:
    """What a file's metadata and chunks are a function of, besides its document: the chunk size,
    the override that applies to it, and the version of the chunking rules."""
    body = {
        "chunk_chars": config.chunk_chars,
        "override": (override.key() if override else "") or "",
        "version": CHUNKING_VERSION,
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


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
