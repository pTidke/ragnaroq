"""When a file is read, judged or cut again: its reading key, its judging key, its chunking key, and the limits that
it reached."""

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


# Where each setting goes in a reading key (see `_body`), and where each of the trust rules goes in a judging key (see
# `_judging_key`). One that none of these names is in every key of its kind, so a new setting that nobody placed makes
# every file be read again, or judged again if it is one of `Policy`; left out, a change of it would go unseen.
_IN_NO_KEY = (
    "chunk_chars",  # in the chunking key
    "file_timeout_seconds",  # a failure records the limit it broke (FileEntry.limit)
    "ocr_timeout_seconds",  # so does a page or an image that OCR did not read in time (FileEntry.ocr_limit)
    "exclude",  # a file that it leaves out has no key, and no other file is read otherwise for it
    "isolate_pages",
    "jobs",
    "names",
    "policy",  # its fields are in the judging keys
    "third_reader",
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
_PLACED = frozenset((*_IN_NO_KEY, *_OF_PDFS, *_OF_OTHER_FILES, *_OF_IMAGES))
# The settings of the trust rules, by the kind of text that they judge, as in `RULE_VERSIONS`.
_JUDGES = {
    "text layer": ("accept_native_without_crosscheck",),
    "image": ("min_similarity", "same_letters", "accept_single_ocr_reading"),
    "third reader": ("third_reader_letter_ratio", "third_reader_neighbour_words"),
    "exact": (),
}
_JUDGING = frozenset(name for names in _JUDGES.values() for name in names)
_WITHOUT_IMAGES = {"csv", "json", "xml"}
# Up to 0.7.2 there was no judging key: a reading key held the versions of the rules and their settings, too. These,
# the versions of 0.7 and its defaults, stay in every reading key, so that the keys of such an index still hold.
# They say nothing any more, and never change.
_FIRST_VERSION = "0.7"
_FIRST_RULES = {
    "accept_native_without_crosscheck": False,
    "min_similarity": 0.9,
    "same_letters": False,
    "accept_single_ocr_reading": False,
    "third_reader_letter_ratio": 1.15,
    "third_reader_neighbour_words": 4,
}


def _settings(
    config: Config,
    engines: Sequence[OcrEngine],
    third_reader: LineReader | None,
    describer=None,
    data=data_of,
) -> dict:
    """What the reading and the judging keys of a run are made from: the settings that are in one, and what reads
    images. To the name and version of an OCR engine comes the `data` that it says it reads with: with other data
    it reads something else."""
    return {
        "given": {name: value for name, value in asdict(config).items() if name not in _IN_NO_KEY},
        "policy": {name: value for name, value in asdict(config.policy).items() if name != "version"},
        "ocr": [[*_identity(engine), *filter(None, [data(engine, config.languages)])] for engine in engines],
        "third": _identity(third_reader) if third_reader is not None else None,
        "describe": _identity(describer) if describer is not None else None,
    }


def _body(settings: dict, fmt: str, rules: dict = _FIRST_RULES) -> dict:
    """What the reading of a file of format `fmt` depends on: the settings its reader uses, its version, and what
    reads its images. What it holds of the trust rules is always the same (see `_FIRST_RULES`); only the key that
    0.7.2 made has other `rules`."""
    given = settings["given"]

    def of(names: Sequence[str]) -> dict:
        return {name: given[name] for name in names}

    def judged(kind: str) -> dict:
        return {**{name: rules[name] for name in _JUDGES[kind]}, "rules": _FIRST_VERSION}

    body = {
        "format": fmt,
        "reader": _reader_name(fmt),
        "reading_version": READING_VERSIONS.get(fmt, ""),
        "every": {name: value for name, value in given.items() if name not in _PLACED},
    }
    if fmt == "pdf":
        body["pdf"] = {**of(_OF_PDFS), **judged("text layer")}
        body["third"] = None
        if settings["third"] is not None:
            body["third"] = {"reader": settings["third"], **judged("third reader")}
    else:
        body["files"] = {**of(_OF_OTHER_FILES), **judged("exact")}
    if fmt not in _WITHOUT_IMAGES:
        body["images"] = of(_OF_IMAGES)
        body["ocr"] = None
        if settings["ocr"]:
            body["ocr"] = {"engines": settings["ocr"], **judged("image")}
        if fmt != "pdf":
            body["describe"] = settings["describe"]
    return body


def _sha(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _hash(settings: dict, fmt: str) -> str:
    """The reading key of a file of format `fmt`: when it changes, the file is read again."""
    return _sha(_body(settings, fmt))


def _hash_of_0_7(settings: dict, fmt: str) -> str:
    """The reading key that 0.7.0 to 0.7.2 gave such a file, whatever the settings of the trust rules: it held them."""
    return _sha(_body(settings, fmt, settings["policy"]))


def _judging_key(settings: dict, fmt: str, sha: str = "") -> str:
    """What the verdicts on a file of format `fmt` with the content `sha` depend on, besides its reading: the trust
    rules for the kinds of text that it may hold, by version, and their settings; then, after a "+", what a person
    decided on that content, if anything (`decided` in the settings). When it changes, the file is judged again from
    its stored document. It is "" under the rules of 0.7 with the defaults and with nothing decided, as in an entry
    of 0.7.2 or older, which has none."""
    decided = settings.get("decided", {}).get(sha)
    return _rules_key(settings, fmt) + (f"+{decided.key()}" if decided else "")


def _same_rules(one: str, other: str) -> bool:
    """Whether two judging keys differ in nothing but what a person decided."""
    return one.partition("+")[0] == other.partition("+")[0]


def _rules_key(settings: dict, fmt: str) -> str:
    """The part of a judging key that the trust rules make."""
    kinds = ["text layer" if fmt == "pdf" else "exact"]
    if settings["ocr"] and fmt not in _WITHOUT_IMAGES:
        kinds.append("image")
    if settings["third"] is not None and fmt == "pdf":
        kinds.append("third reader")

    def body(rules: dict, versions: dict) -> dict:
        found = {"every": {name: value for name, value in rules.items() if name not in _JUDGING}}
        for kind in kinds:
            found[kind] = {**{name: rules[name] for name in _JUDGES[kind]}, "rules": versions[kind]}
        return found

    now = body(settings["policy"], RULE_VERSIONS)
    return "" if now == body(_FIRST_RULES, dict.fromkeys(kinds, _FIRST_VERSION)) else _sha(now)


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
    if entry.limit:  # a manifest of 0.7.6 or older names none for a reader that was killed
        now[KILLED] = config.page_memory_mb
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
