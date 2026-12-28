"""The names pass, which asks a names reader for each document's issuer and parties, and the relabel pass, which
puts the names on the chunks. Both work from what is stored: no file is read here."""

import errno
import json
import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from ..config import Config
from ..export.chunks import relabel_jsonl
from ..model import Document, Flag
from ..semantic.groups import Groups
from ..semantic.model import DocumentMetadata, Grounded
from ..semantic.overrides import Settings, nfc
from ..semantic.rules import CHUNK_LIST_LIMIT
from ..semantic.stage import (
    Budget,
    Cached,
    NameReader,
    labels_key,
    names_key,
    result_key,
    run_stage,
)
from .state import (
    FileEntry,
    _existing_dir,
    _kept,
    _open_file,
    _read_at,
    _rewrite_at,
    _State,
    _unless_full,
)

NAMES_LIMIT = 1 << 26  # a names.json larger than this is not one
RETRY = "retry"  # `FileEntry.names` when the last attempt to name the file was not final, or was interrupted


def _kept_answer(held: _State, file_id: str, sha256: str = "") -> bytes | None:
    """The `names.json` of a file's last output, or of its output that is of the bytes with this SHA-256: what the
    model said of the file, which a file that is read again or cut again keeps."""
    return _kept(held, file_id, "names.json", NAMES_LIMIT, sha256)


def _under_its_key(answer: bytes, entry: FileEntry, beside: bytes | None) -> bytes:
    """A file's `names.json` (`answer`), moved to the reading key that the file has now when it was kept under the
    one of the output it is part of, whose `entry.json` is `beside`. The model reads a document's text, not its
    file: the answer counts as long as it would be asked the same, which `run_stage` tells from the text."""
    cached = Cached.from_json(answer)
    if cached is None or beside is None:
        return answer
    try:
        was = FileEntry.model_validate_json(beside).settings
    except ValueError:
        return answer
    reader = cached.model.split(" ", 1)  # its name and its version, as `run_stage` puts them together
    if cached.key != names_key(entry.sha256, was, reader):
        return answer
    return replace(cached, key=names_key(entry.sha256, entry.settings, reader)).to_json()


_TABLES_OFF = "ragnaroq.toml: {tables} not applied, because the names stage is off (pass --semantic)."
_NAMES_FAILURES = ("names.timeout", "names.failed", "names.budget")


def _names_go_note(before: Iterable[FileEntry]) -> str:
    """What a run with no names model takes off the chunks of the files `before`, or ""."""
    named = sum(bool(entry.labels) for entry in before)
    if not named:
        return ""
    have = "1 file has an issuer or parties on its chunks"
    if named > 1:
        have = f"{named:,} files have an issuer or parties on their chunks"
    return f"{have}, which a run without --semantic takes off."


def _stage_off_note(chosen: Settings, notes: list[str]) -> None:
    tables = [f"[{name}]" for name in ("names", "confirm", "reject") if getattr(chosen, name)]
    if not tables:
        return
    listed = tables[0] if len(tables) == 1 else f"{', '.join(tables[:-1])} and {tables[-1]}"
    notes.append(_TABLES_OFF.format(tables=f"{listed} {'is' if len(tables) == 1 else 'are'}"))


def _unapplied_notes(chosen: Settings, named: set[str], notes: list[str]) -> None:
    """A `[confirm]` or `[reject]` for a path that is not an ok or review file of this run. A key
    holding `*`, `?` or `[` is still the one path it spells, so its note says a key is not a pattern."""
    named = {nfc(path) for path in named}
    for table in ("confirm", "reject"):
        for path in getattr(chosen, table):
            if path not in named:
                hint = " (a key is an exact path, not a pattern)" if any(c in path for c in "*?[") else ""
                notes.append(
                    f"ragnaroq.toml line {chosen.line_of(table, path)}: {path} is not a file of the folder "
                    f"that was read; its [{table}] is not applied{hint}."
                )


def _stamp(held: _State, entry: FileEntry, value: str) -> None:
    """Make `value` the file's `names`: in its `entry.json` first, then in the entry the run holds."""
    if entry.names != value:
        stamped = entry.model_copy(update={"names": value})
        _rewrite_at(held, entry.file_id, "entry.json", stamped.model_dump_json(indent=2).encode("utf8"))
        entry.names = value


def _name_files(
    held: _State,
    entries: list[FileEntry],
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]],
    chosen: Settings,
    namer: NameReader | None,
    identity: list[str] | None,
    config: Config,
    notes: list[str],
) -> None:
    """The names pass: after the files are read and before the folder's files are written, each ok or
    review file whose `names` is not what it should be is named again from its stored `document.json`
    (never the original), or, with no namer, has its names taken off. The model is asked only when
    `names.json` holds no answer for the file's names key; editing `[confirm]` or `[reject]` only
    grounds the cached answer again. `names` says what `metadata.json` was made from: a final outcome
    stamps the expected value, anything else (timeout, failure, spent budget, a file that could not be
    made, an interrupted run) leaves `RETRY`, so the next run acts on the file with or without a namer.
    Three tiers, path order within each: files not RETRY; RETRY files the budget skipped (their
    metadata holds only `names.budget`); every other RETRY file. A document that fails every run then
    alternates between the last two tiers and cannot spend the budget before the rest have been tried.
    Of several files with the same bytes the model is asked for one, and its answer is kept with each.
    `identity` is the name and the version of `namer` (`reader_identity`)."""
    named = {entry.path for entry in entries if entry.status in ("ok", "review")}
    if namer is None:
        _stage_off_note(chosen, notes)
    else:
        _unapplied_notes(chosen, named, notes)

    def turn(entry: FileEntry) -> int:
        """Tier 1: not RETRY. Tier 2: RETRY whose metadata holds only `names.budget` (skipped, never
        failed). Tier 3: every other RETRY."""
        if entry.names != RETRY:
            return 0
        rules = {flag.rule for flag in outputs[entry.file_id][0].flags if flag.rule.startswith("names.")}
        return 1 if rules == {"names.budget"} else 2

    todo = [e for e in entries if e.status in ("ok", "review") and e.file_id in outputs]
    todo.sort(key=turn)  # stable: path order within each turn
    budget = Budget(config.names.budget_seconds)
    copies = Counter(entry.sha256 for entry in todo)
    answers: dict[str, Cached] = {}  # by names key, what this run was told of files that have a copy
    unread = 0
    for entry in todo:
        expected = key = ""
        if namer is not None:
            key = names_key(entry.sha256, entry.settings, identity)
            path = nfc(entry.path)
            expected = result_key(key, chosen.confirm.get(path), chosen.reject.get(path))
        if entry.names == expected:
            continue
        try:
            shared = answers if copies[entry.sha256] > 1 else {}
            flags = _name_one(
                held, entry, outputs, chosen, namer, key, expected, config, budget, notes, shared
            )
        except OSError as error:  # one file's names never stop the run
            notes.append(
                f"the names of {entry.path} could not be written ({error.strerror or error}); "
                "they are tried again next run"
            )
            unread += namer is not None and _mark_failed(held, entry, outputs, error)
            continue
        except Exception as error:
            notes.append(
                f"the names of {entry.path} could not be made ({error}); they are tried again next run"
            )
            unread += namer is not None and _mark_failed(held, entry, outputs, error)
            continue
        unread += any(flag.rule in _NAMES_FAILURES for flag in flags)
    if unread:
        notes.append(f"{unread} documents could not be read by the names model.")


def _labels_of(groups: Groups, meta: DocumentMetadata) -> tuple[list[str], list[str], str]:
    """The two lists a document's chunks carry (after the `CHUNK_LIST_LIMIT` cut) and their key; `""`
    for two empty lists, as a file that was never named has no `names`."""
    issuer, parties = (values[:CHUNK_LIST_LIMIT] for values in groups.labels(meta))
    return issuer, parties, labels_key(issuer, parties) if issuer or parties else ""


def _carries_the_keys(held: _State, entry: FileEntry) -> bool:
    """Whether the first chunk of the file's `chunks.jsonl` has the `issuer` and `parties` keys: a
    0.4.0 chunk has neither, and a file with no labels is told apart from one of those by this."""
    folder = _existing_dir(entry.file_id, held.files)
    if folder is None:
        raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
    try:
        with os.fdopen(_open_file("chunks.jsonl", folder, single=True), "rb") as source:
            first = json.loads(source.readline() or b"{}")
    finally:
        os.close(folder)
    meta = first.get("metadata") if isinstance(first, dict) else None
    return isinstance(meta, dict) and "issuer" in meta and "parties" in meta


def _relabel(
    held: _State,
    entries: list[FileEntry],
    outputs: dict[str, tuple[DocumentMetadata, list[Grounded]]],
    groups: Groups,
    before: dict[str, FileEntry],
    carried: set[str],
    notes: list[str],
) -> set[str]:
    """The relabel pass: each ok or review file whose chunks do not carry the group names of its
    confirmed values has the `issuer` and `parties` keys of its `chunks.jsonl` set (nothing else in
    a chunk changes, and no file is read), then its `labels` stamped in `entry.json`. Returns the
    ids of the chunks to list as changed: every chunk of a file whose labels in the last manifest
    (`""` for a file new to it) differ from its labels now, and, for a file in `carried` (neither read,
    judged nor cut again by this run, so its chunk bytes are a run's output, possibly an interrupted one),
    every chunk whose bytes this pass changed. For any other file the chunks start fresh, and only the
    comparison with the last manifest says what consumers hold.
    The writes: `labels` `RETRY` in `entry.json`, then `chunks.jsonl` (only if its bytes change), then
    `entry.json` with the key, so an interruption anywhere leaves `RETRY` and the next run acts."""
    relabelled: set[str] = set()
    for entry in entries:
        if entry.status not in ("ok", "review") or entry.file_id not in outputs or not entry.chunk_ids:
            continue
        issuer, parties, digest = _labels_of(groups, outputs[entry.file_id][0])
        try:
            if entry.labels != digest or (digest == "" and not _carries_the_keys(held, entry)):
                folder = _existing_dir(entry.file_id, held.files)
                if folder is None:
                    raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
                try:
                    with os.fdopen(_open_file("chunks.jsonl", folder, single=True), "rb") as source:
                        text = source.read().decode("utf8")
                finally:
                    os.close(folder)
                text, changed = relabel_jsonl(text, list(issuer), list(parties))
                retry = entry.model_copy(update={"labels": RETRY})
                _rewrite_at(held, entry.file_id, "entry.json", retry.model_dump_json(indent=2).encode("utf8"))
                if entry.file_id in carried:
                    relabelled.update(changed)
                if changed:
                    _rewrite_at(held, entry.file_id, "chunks.jsonl", text.encode("utf8"))
                stamped = entry.model_copy(update={"labels": digest})
                _rewrite_at(
                    held, entry.file_id, "entry.json", stamped.model_dump_json(indent=2).encode("utf8")
                )
                entry.labels = digest
        except (OSError, ValueError) as error:
            notes.append(
                f"the chunks of {entry.path} could not be relabelled ({getattr(error, 'strerror', None) or error}); "
                "they are tried again next run"
            )
            # what its chunks.jsonl now holds is not known, so the manifest says RETRY (the next run acts on
            # it) and every chunk is listed: listing a chunk that did not change is safe, missing one is not
            entry.labels = RETRY
            relabelled.update(entry.chunk_ids)
            continue
        last = before[entry.file_id].labels if entry.file_id in before else ""
        if last != entry.labels:
            relabelled.update(entry.chunk_ids)
    return relabelled


def _mark_failed(held, entry, outputs, error: Exception) -> bool:
    """After a failure while naming `entry`, record it in `metadata.json` as best it can: the names go and
    a `names.failed` flag says why, so the next run puts the file in the last tier (R22 b) even when its
    `names.json` can never be written. The stamp stays `RETRY`. True when the flag was written."""
    meta, found = outputs[entry.file_id]
    reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
    flag = Flag(
        rule="names.failed",
        severity="review",
        message=f"The names could not be stored ({type(error).__name__}: {reason}); they are tried again next run.",
    )
    keep = [f for f in meta.flags if not f.rule.startswith("names.")]
    update = {
        "issuers": [],
        "parties": [],
        "proposed": [],
        "aliases": [],
        "places": [],
        "flags": [*keep, flag],
    }
    renewed = meta.model_copy(update=update)
    try:
        _rewrite_at(held, entry.file_id, "metadata.json", renewed.model_dump_json(indent=2).encode("utf8"))
    except OSError:
        return False
    outputs[entry.file_id] = (renewed, found)
    return True


def _name_one(held, entry, outputs, chosen, namer, key, expected, config, budget, notes, answers) -> list:
    """Name one file (see `_name_files`); returns the flags its metadata now carries. The writes go in
    this order: `entry.json` with `RETRY`, then `names.json` and `metadata.json` (each only if it
    changed), then `entry.json` with the final value, so an interruption anywhere leaves `RETRY`. `answers`
    has the answers for the files with the same bytes, by names key, and gets this one."""
    confirm, reject = chosen.confirm.get(nfc(entry.path)), chosen.reject.get(nfc(entry.path))
    meta, found = outputs[entry.file_id]
    keep = [flag for flag in meta.flags if not flag.rule.startswith("names.")]
    _stamp(held, entry, RETRY)
    final = True
    written = cached = None
    if namer is None:  # the stage is off: the names go, `names.json` stays for when it is on again
        update = {"issuers": [], "parties": [], "proposed": [], "aliases": [], "places": [], "flags": keep}
    else:
        folder = _existing_dir(entry.file_id, held.files)
        if folder is None:
            raise FileNotFoundError(errno.ENOENT, f"the output of {entry.path} is gone")
        try:
            document = Document.model_validate_json(_read_at("document.json", folder, 1 << 30))
            try:
                cached = Cached.from_json(_read_at("names.json", folder, NAMES_LIMIT))
            except OSError as error:  # none there, or not a plain file: nothing is cached
                _unless_full(error)
                cached = None
        finally:
            os.close(folder)
        names, written = run_stage(
            document,
            namer,
            config.names,
            key=key,
            cached=cached if cached is not None and cached.key == key else answers.get(key, cached),
            budget=budget,
            confirm=confirm,
            reject=reject,
        )
        for _, text, reason in names.unconfirmed:
            line = chosen.line_of("confirm", entry.path)
            notes.append(
                f'ragnaroq.toml line {line}: "{text}" is {reason} in {entry.path}; it is not confirmed.'
            )
        update = {
            "issuers": names.issuers,
            "parties": names.parties,
            "proposed": names.proposed,
            "aliases": names.aliases,
            "places": names.places,
            "flags": [*keep, *names.flags],
        }
        final = written is not None and written.failure is None
        if written is not None:
            answers[key] = written
            if written != cached:
                _rewrite_at(held, entry.file_id, "names.json", written.to_json())
    renewed = meta.model_copy(update=update)
    if renewed != meta:
        _rewrite_at(held, entry.file_id, "metadata.json", renewed.model_dump_json(indent=2).encode("utf8"))
        outputs[entry.file_id] = (renewed, found)
    if final:
        _stamp(held, entry, expected)
    return renewed.flags
