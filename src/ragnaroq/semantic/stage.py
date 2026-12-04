"""The names stage: one model reads each document's places and answers with names, and a cache keeps the answer.

The stage reads only the stored document (never the original file). For one document it finds the places,
writes the model input, asks the reader (unless a cached answer for the same key and the same input holds)
and hands the reply to `name_document`, which grounds and backs it. Nothing here changes what is read or how
a file is cut: the keys are separate from the reading key and the chunking key, and `NamesSettings` is left
out of `Config.sha256()`.

The reader is a small protocol (`name`, `version()`, `read(places, seconds)`) so that tests use stand-ins and
a later backend plugs in behind it. The stage starts no thread: a reader enforces its own time limit and
raises `ReaderTimeout`.

What is cached, in the file's `names.json` (`Cached`):
  - an answer, whether or not it can be read (an unreadable one is flagged on every use);
  - a timeout, with the limit it was asked under, asked again only under a longer limit;
  - a document with no place, with no call.
A reader's exception and a spent budget are never cached. Every `names.*` flag has severity "review" and
none changes a file's status.
"""

import hashlib
import json
import math
import re
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from ..config import NamesSettings
from ..model import Document, Flag
from . import names as _names
from . import places as _places
from .names import DocumentNames, name_document, parse_reply
from .overrides import RoleValues
from .places import Place, model_input, places

# Two stamps, so that an upgrade asks the model again only when it must. NAMES_VERSION is in each file's
# names key, which keys `names.json` (the model's kept reply): bump it for a change to what the model reads or
# answers (the places, the reader's prompt, examples, recipe or token cap). BACKING_VERSION is only in the
# result key, which says what a file's names were made from: bump it for a change to how a kept reply is
# grounded and backed (the rules of `names.py`). Every file is then named again from its kept reply, and the
# model is not asked.
NAMES_VERSION = "1"
BACKING_VERSION = "2"

# Constants and cue lists whose change changes what the model reads or which names a rule backs. The
# reader's prompt, examples, recipe and token cap (namer.PROMPT, EXAMPLES, RECIPE, MAX_NEW_TOKENS) are added
# in `rules_digest`.
_PLACES_RULES = (
    "OPENING_LINES", "OPENING_CHARS", "OPENING_STOP_WORDS", "ISSUED_BY_SENTENCES", "BETWEEN_SENTENCES",
    "BETWEEN_SHARE", "BETWEEN_PAGES", "DEFINITIONS", "SIGNATURE_LINES", "SIGNATURE_CHARS",
    "MODEL_INPUT_CHARS", "ISSUING_CUES", "SIGNATURE_CUES", "NAME_WORDS", "NAME_CHARS", "TERM_CHARS", "LINKS",
    "PARTICLES", "SUFFIXES", "ABBREVIATIONS", "STOP_WORDS", "CAPS_STOPS", "OPENERS", "SOFT_OPENERS", "QUOTES",
    "_CLOSERS", "_WORD", "_ACRONYM", "_KIND_ORDER",
)  # fmt: skip
_NAMES_RULES = (
    "MAX_NAMES", "MIN_NAME_CHARS", "MAX_NAME_CHARS", "BACKING", "LETTERHEAD_REST_CHARS", "LETTERHEAD_WORDS",
    "LETTERHEAD_LINKS", "_NEXT_WORD", "_ENUMERATOR", "ROLE_WORDS", "ROLE_QUALIFIERS", "DOCUMENT_WORDS",
    "CONTRACT_WORDS", "INSTRUMENT_WORDS", "TITLE_LINKS", "FUNCTION_WORDS", "TRADE_MARKERS", "TRADE_PHRASES",
    "_ARTICLES",
    "_MARKER_LEFT", "_MARKER_RIGHT", "_QUOTE_PAIRS", "_CLOSING_QUOTES", "_BRACKETED_WORD", "_CUE_START",
    "_COMMA_LOWER", "_SENTENCE_KINDS", "_WINDOW", "_BEHALF_ALONE", "_FOR_AND_BEHALF", "_SENTENCE_MARK",
    "_NAME_CUE", "_SPAN_END", "_ACRONYM", "_ONE_WORD", "_PARTY_WORDS", "ORGANISATION_WORDS", "FORMATION_LINKS",
    "_ISSUING_START", "_EXECUTION", "_MARKS", "LIST_WORDS", "LIST_LINKS", "_PARTY_LABEL", "_ROLE_BRACKET",
    "_HEREINAFTER", "DESCRIPTOR_CHARS", "_REP_BEFORE", "_JOINT", "_REP_AFTER", "_JOINING_MARKS", "_FOLD_MARKS",
    "_FOLD_TABLE", "_PURSUANT", "_CLAUSE_END", "_HEREBY",
)  # fmt: skip


class ReaderTimeout(RuntimeError):
    """Raised by a reader that was not done within the seconds it was given."""


class NameReader(Protocol):
    name: str

    def version(self) -> str: ...

    def read(self, places: Sequence[Place], seconds: float) -> str:
        """The model's raw reply to the places. Raises `ReaderTimeout` when over `seconds`. A reader may also
        have `prepare()`, its one-time load, which the stage calls before it starts a document's clock."""
        ...


def reader_identity(reader: NameReader) -> list[str]:
    """`[name, version]`, or `[name, "unknown"]` when the reader cannot say its version (as
    `folder._identity` does for engines). Named so as not to clash with `_run`'s local `identity`."""
    name = getattr(reader, "name", "?")
    name = _clean(name) if isinstance(name, str) else "?"
    try:
        version = reader.version()
    except Exception:  # a reader that cannot say what it is changes nothing but is not trusted
        return [name, "unknown"]
    return [name, _clean(version) if isinstance(version, str) else "unknown"]


_LONE = re.compile("[\ud800-\udfff]")


def _clean(value: Any) -> Any:
    """A string with each lone surrogate replaced by U+FFFD (UTF-8 cannot hold one); anything else as is."""
    return _LONE.sub("\ufffd", value) if isinstance(value, str) else value


# --- keys ------------------------------------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    """A constant as JSON: sets and frozensets sorted, tuples as lists, patterns as their source and flags."""
    if isinstance(value, re.Pattern):
        return ["re", value.pattern, int(value.flags)]
    if isinstance(value, dict):
        return [[_plain(k), _plain(v)] for k, v in sorted(value.items(), key=lambda kv: repr(kv[0]))]
    if isinstance(value, (set, frozenset)):
        return sorted((_plain(v) for v in value), key=lambda v: json.dumps(v, ensure_ascii=False))
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return value


def rules_digest() -> str:
    """The SHA-256 of the place and backing constants and cue lists and of the reader's prompt, examples and
    recipe, serialised in a fixed order. It does not depend on hash seeds. It fails
    `test_the_names_version_pins_the_rules` whenever a rule changes."""
    from . import namer as _namer  # here, not at the top: namer imports ReaderTimeout from this module

    rules = {
        "places": [[name, _plain(getattr(_places, name))] for name in _PLACES_RULES],
        "names": [[name, _plain(getattr(_names, name))] for name in _NAMES_RULES],
        "reader": [
            [name, _plain(getattr(_namer, name))]
            for name in ("PROMPT", "EXAMPLES", "RECIPE", "MAX_NEW_TOKENS")
        ],
    }
    return _sha(json.dumps(rules, ensure_ascii=False, separators=(",", ":")))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _key(payload: dict) -> str:
    return _sha(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def names_key(sha256: str, reading: str, identity: Sequence[str]) -> str:
    """The key of one file's `names.json`: the file's content, how it was read, the reader and the version.
    It is not the chunking key, so a change of chunk size never asks the model again."""
    return _key({"file": sha256, "reading": reading, "model": list(identity), "version": NAMES_VERSION})


def _values(values: RoleValues | None) -> list[list[str]]:
    values = values or RoleValues()
    return [list(values.issuer), list(values.parties)]


def result_key(names: str, confirm: RoleValues | None, reject: RoleValues | None) -> str:
    """What the file's names (and so its chunk labels) were made from: the names key, the backing rules
    (`BACKING_VERSION`) and the `[confirm]` and `[reject]` values for the file. `None` and empty are the
    same."""
    return _key(
        {"names": names, "backing": BACKING_VERSION, "confirm": _values(confirm), "reject": _values(reject)}
    )


def labels_key(issuer: list[str], parties: list[str]) -> str:
    """The two lists a chunk file carries, in order."""
    return _key({"issuer": list(issuer), "parties": list(parties)})


# --- names.json ------------------------------------------------------------------------------------------------


def _number(value: object) -> float | None:
    """The value as a finite float, or None (a bool, a non-number, an int too large for a float, NaN, inf)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _encodable(*values: str | None) -> bool:
    return all(v is None or _LONE.search(v) is None for v in values)


@dataclass
class Cached:
    """`names.json`: the model's raw reply for one file. `limit` is the time limit it was asked under and
    `seconds` the wall-clock time of the read, stored once and reused on a hit (the one difference allowed
    between two runs). `reply` is None for a timeout and for a document with no place."""

    key: str
    model: str
    input_sha256: str
    reply: str | None
    failure: str | None
    limit: float
    seconds: float

    def to_json(self) -> bytes:
        return (json.dumps(asdict(self), sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf8")

    @staticmethod
    def from_json(data: bytes) -> "Cached | None":
        """None for anything that is not exactly this shape; never raises."""
        try:
            raw = json.loads(data.decode("utf8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None
        fields = ("key", "model", "input_sha256", "reply", "failure", "limit", "seconds")
        if not isinstance(raw, dict) or set(raw) != set(fields):
            return None
        if not all(isinstance(raw[k], str) for k in ("key", "model", "input_sha256")):
            return None
        if not (raw["reply"] is None or isinstance(raw["reply"], str)):
            return None
        if not _encodable(raw["key"], raw["model"], raw["input_sha256"], raw["reply"]):
            return None  # a lone surrogate cannot be written back as UTF-8
        if raw["failure"] not in (None, "timeout"):
            return None
        limit, seconds = _number(raw["limit"]), _number(raw["seconds"])
        if limit is None or seconds is None:
            return None
        return Cached(
            raw["key"], raw["model"], raw["input_sha256"], raw["reply"], raw["failure"], limit, seconds
        )


# --- the budget ------------------------------------------------------------------------------------------------


class Budget:
    """Wall-clock seconds the stage may spend on the model in one run; None is no limit."""

    def __init__(self, seconds: float | None):
        self.seconds = seconds
        self.spent = 0.0

    def left(self) -> bool:
        return self.seconds is None or self.spent < self.seconds

    def spend(self, seconds: float) -> None:
        self.spent += seconds


# --- the stage -------------------------------------------------------------------------------------------------


def _flag(rule: str, message: str) -> Flag:
    return Flag(rule=rule, severity="review", message=message)


def _timeout_flag(limit: float) -> Flag:
    return _flag("names.timeout", f"The model took longer than {limit:g} seconds; no names were taken.")


def _failed(error: Exception) -> Flag:
    return _flag(
        "names.failed", _clean(f"The model failed and no names were taken ({type(error).__name__}: {error}).")
    )


def run_stage(
    document: Document,
    reader: NameReader,
    settings: NamesSettings,
    *,
    key: str,
    cached: Cached | None,
    budget: Budget,
    confirm: RoleValues | None = None,
    reject: RoleValues | None = None,
) -> tuple[DocumentNames, Cached | None]:
    """The document's names, and the `names.json` to write (None when nothing is to be written: a failing
    reader or a spent budget is never cached, and the previous file, if any, is kept by the caller)."""
    found = places(document)
    text = model_input(found)
    digest = _sha(text)
    model = " ".join(reader_identity(reader))

    def build(reply: str | None, flags: list[Flag]) -> DocumentNames:
        names = name_document(
            document, found, parse_reply(reply) if reply is not None else None,
            model=model, confirm=confirm, reject=reject,
        )  # fmt: skip
        names.flags.extend(flags)
        if reply is not None and parse_reply(reply) is None:
            names.flags.append(
                _flag("names.unreadable", "The model's reply was not the expected JSON; no names were taken.")
            )
        return names

    # the key already names the model; comparing it again keeps a key reused for another reader from a hit
    hit = cached is not None and cached.key == key and cached.input_sha256 == digest and cached.model == model
    limit = float(settings.seconds)
    if not found:  # nothing to read: no call, and the answer is empty
        if cached is not None and hit and cached.reply is None and cached.failure is None:
            return build(None, []), cached  # the same entry, so a changed limit does not change its bytes
        return build(None, []), Cached(key, model, digest, None, None, limit, 0.0)

    earlier: list[Flag] = []
    if hit:
        assert cached is not None
        if cached.failure != "timeout":
            return build(cached.reply, []), cached
        earlier = [_timeout_flag(cached.limit)]
        if not settings.seconds > cached.limit:  # a timeout is asked again only under a longer limit
            return build(None, earlier), cached
    kept = cached if hit else None  # a cached timeout survives a retry that does not give an answer

    if not budget.left():
        message = (
            f"The names budget of {budget.seconds:g} seconds is spent; this document was not sent to the "
            "model and has no names from it."
        )
        return build(None, [*earlier, _flag("names.budget", message)]), kept

    prepare = getattr(reader, "prepare", None)
    if callable(prepare):
        # the one-time model load is no part of a document's recorded seconds: the reader is prepared, only for a
        # document that asks it, before the clock starts (R33 f). A model that will not load, whatever it raises
        # (a load that runs out of time is no timeout of this document's read), fails the document as a failing
        # read does: flagged, not cached, and the seconds the attempt took are spent from the budget
        start = time.monotonic()
        try:
            prepare()
        except Exception as error:
            budget.spend(time.monotonic() - start)
            return build(None, [*earlier, _failed(error)]), kept
    start = time.monotonic()
    try:
        raw = reader.read(found, settings.seconds)
        if not isinstance(raw, str):
            raise TypeError(f"the reader's reply was {type(raw).__name__}, not str")
    except ReaderTimeout:
        elapsed = float(time.monotonic() - start)
        budget.spend(elapsed)
        entry = Cached(key, model, digest, None, "timeout", limit, elapsed)
        return build(None, [_timeout_flag(settings.seconds)]), entry
    except Exception as error:  # a broken reader must not stop the run; it is asked again next time
        budget.spend(time.monotonic() - start)
        return build(None, [*earlier, _failed(error)]), kept
    elapsed = float(time.monotonic() - start)
    budget.spend(elapsed)
    raw = _clean(raw)
    entry = Cached(key, model, digest, raw, None, limit, elapsed)
    return build(raw, []), entry
