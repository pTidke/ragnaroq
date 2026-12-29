"""The settings of a run, as its manifest records them: what each was in the last run and is in this one, and how
many files that makes a run read, judge or cut again."""

import math
import os
import shlex
from collections.abc import Iterable
from dataclasses import asdict, replace

from ..config import Config
from .files import _left_out
from .keys import _allows_more, _hash, _judging_key
from .state import FileEntry, Manifest, Setting, _kept, _State

# The option of `ragnaroq index` that sets each field of `Config` and `Policy`. One without an option, which only
# Python can set, is recorded by the name of its field.
_OPTIONS = {
    "languages": "lang",
    "dpi": "dpi",
    "exclude_scripts": "exclude-script",
    "exclude": "exclude",
    "drop_furniture": "keep-furniture",  # its opposite
    "chunk_chars": "chunk-chars",
    "max_cells": "max-cells",
    "page_timeout_seconds": "page-timeout",
    "page_memory_mb": "page-memory-mb",
    "file_timeout_seconds": "file-timeout",
    "ocr_timeout_seconds": "ocr-timeout",
    "accept_native_without_crosscheck": "trust-native",
    "same_letters": "same-letters",
    "third_reader.budget_seconds": "third-reader-budget",
    "names.seconds": "semantic-seconds",
    "names.budget_seconds": "semantic-budget",
}
# These change nothing that is written. The version of the policy is no setting: each document.json records it.
_NOT_RECORDED = ("jobs", "isolate_pages", "version")
_MODELS = ("third-reader", "describe-images", "semantic")
_NAMED = frozenset((*_OPTIONS.values(), *_MODELS))
_READERS = {"ocr": "ocr", "third-reader": "third", "describe-images": "describe"}  # as `_settings` has them
# The limits that a file may have reached. More of one reads it again although its reading key is the same.
_LIMITS = ("file_timeout_seconds", "page_memory_mb", "ocr_timeout_seconds")


def _fields(config: Config, *, third: bool, names: bool) -> dict:
    """Every setting by the name of its field, with those of the optional models that are on."""
    given = asdict(config)
    parts = {"third_reader.": given.pop("third_reader"), "names.": given.pop("names")}
    found = {**given, **given.pop("policy")}
    del found["policy"]
    for prefix, on in (("third_reader.", third), ("names.", names)):
        if on:
            found |= {f"{prefix}{name}": value for name, value in parts[prefix].items()}
    return {name: value for name, value in found.items() if name not in _NOT_RECORDED}


def _as_option(name: str, value) -> Setting:
    """The value of a field as its option takes it."""
    if name == "languages":
        return "+".join(value)
    if name == "drop_furniture":
        return not value
    if name == "exclude":
        return sorted(set(value))  # neither their order nor a repeat leaves out another file
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)  # JSON has no infinity
    return list(value) if isinstance(value, tuple) else value


def _as_field(name: str, value: Setting):
    """And back: what the reading keys hold of it."""
    if name == "languages":
        return str(value).split("+")
    return not value if name == "drop_furniture" else value


def _options_of(config: Config, *, third: bool, names: bool) -> dict[str, Setting]:
    found = _fields(config, third=third, names=names)
    return {_OPTIONS.get(name, name): _as_option(name, value) for name, value in found.items()}


def _recorded(config: Config, settings: dict, namer: list[str] | None) -> dict[str, Setting]:
    """What the manifest records of a run's settings: all that change what is written. The OCR engines, the models
    (`settings`, see `keys._settings`, holds both) and the names model (`namer`) are recorded by name and version,
    and one that is off as "" (`ocr` as an empty list)."""

    def who(reader: list | None) -> str:
        return " ".join(reader[:2]) if reader else ""

    return {
        **_options_of(config, third=settings["third"] is not None, names=namer is not None),
        "ocr": [who(engine) for engine in settings["ocr"]],
        "third-reader": who(settings["third"]),
        "describe-images": who(settings["describe"]),
        "semantic": who(namer),
    }


def _in_words(name: str, value: Setting) -> str:
    if name == "ocr":
        return f"by {' and '.join(value)}" if value else "off"
    if name in _MODELS and not value:
        return "off"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (int, float)):
        return f"{value:,}" if isinstance(value, int) else f"{value:g}"
    if isinstance(value, list):
        return " and ".join(value) or "none"
    return "none" if value is None else value


def _change(name: str, was: Setting, now: Setting) -> str:
    """One setting, as it was in the last run and as it is in this one."""
    label = "OCR" if name == "ocr" else f"--{name}" if name in _NAMED else name
    before, after = _in_words(name, was), _in_words(name, now)
    if name in _MODELS and not (was and now):  # which model it is matters only where one follows another
        before, after = "on" if was else "off", "on" if now else "off"
    return f"{label} was {before} in the last run and is {after} now"


def _count(files: int) -> str:
    return {0: "no file is", 1: "1 file is"}.get(files, f"{files:,} files are")


def _changed(
    held: _State,
    last: Manifest | None,
    now: dict[str, Setting],
    settings: dict,
    before: Iterable[FileEntry],
    config: Config,
) -> list[str]:
    """A line for each setting that is not what it was in the last run: which, and how many of the files that the
    last run read (`before`) it makes this one read, judge or cut again, or leave out. A run of an older version,
    which recorded no settings, is compared with nothing, and so is a setting that only one of the two runs knows.
    `settings` is what the reading and the judging keys of this run are made from."""
    was = last.settings if last is not None else {}
    names = [name for name in now if name in was and was[name] != now[name]]
    if not names:
        return []
    last_read = [entry for entry in before if _is_there(held, entry.path)]
    stay = [entry for entry in last_read if not _left_out(entry.path, config.exclude)]
    there = [(entry, _as_stored(held, entry)) for entry in stay]
    fields = {_OPTIONS.get(name, name): name for name in settings["given"]}
    rules = {_OPTIONS.get(name, name): name for name in settings["policy"]}
    formats = {entry.format for entry, _ in there if entry.format}

    def again(name: str) -> set[str]:
        """The files that this setting alone makes the run read again: their key would be another with its last
        value, or they ran into a limit that is now higher. Not those that a killed run has read again."""
        other = settings
        if name in _READERS:
            other = {**settings, _READERS[name]: was[name] or None}
        elif name in fields:
            value = _as_field(fields[name], was[name])
            other = {**settings, "given": {**settings["given"], fields[name]: value}}
        moved = {fmt for fmt in formats if _hash(settings, fmt) != _hash(other, fmt)}
        limits = [field for field in _LIMITS if _OPTIONS[field] == name]
        only = replace(config, **{field: 0 for field in _LIMITS if field not in limits})
        return {
            entry.path
            for entry, stored in there
            if (entry.format in moved and stored.settings != _hash(settings, entry.format))
            or (limits and _allows_more(stored, only))
        }

    def judged(name: str) -> set[str]:
        """The files that this setting makes the run only judge again. Not those that a killed run has judged."""
        policy = {**settings["policy"], rules[name]: _as_field(rules[name], was[name])}
        other = {**settings, "policy": policy}
        moved = {fmt for fmt in formats if _judging_key(settings, fmt) != _judging_key(other, fmt)}
        return {
            entry.path
            for entry, stored in there
            if entry.format in moved and entry.status != "failed" and entry.path not in whole
            if stored.judging != _judging_key(settings, entry.format, entry.sha256)
        }

    read = {name: again(name) for name in names if name not in rules}
    whole = set().union(*read.values())
    judge = {name: judged(name) for name in names if name in rules}
    more = whole.union(*judge.values())  # than to be cut
    # What a run that was killed has cut again is not cut once more: it has another chunking key already.
    cut = [one for one, stored in there if one.path not in more and stored.chunking == one.chunking]
    lines = []
    for name in names:
        line = _change(name, was[name], now[name])
        if name == "chunk-chars":
            line += f": {_count(len(cut))} cut again for it"
        elif name == "exclude":
            if gone := len(last_read) - len(stay):
                line += f": {_count(gone)} left out for it"
        elif name in rules:
            line += f": {_count(len(judge[name]))} judged again for it"
        elif not name.startswith("semantic"):
            line += f": {_count(len(read[name]))} read again for it"
        lines.append(f"{line}.")
    return lines


def _as_stored(held: _State, entry: FileEntry) -> FileEntry:
    """A file's entry beside its output, which a run that was killed may have made after the manifest."""
    try:
        return FileEntry.model_validate_json(_kept(held, entry.file_id, "entry.json", 1 << 26) or b"")
    except ValueError:
        return entry


def _is_there(held: _State, path: str) -> bool:
    try:
        os.stat(path, dir_fd=held.root, follow_symlinks=False)
    except OSError:
        return False
    return True


def options_line(settings: dict[str, Setting]) -> str:
    """The recorded settings of a run in one line: those that are not the default, as options where there is one,
    and what read the images."""
    plain = _options_of(Config(), third=True, names=True)
    options, others = [], []
    for name, value in settings.items():
        if name == "ocr" or value in (plain.get(name), "", None):
            continue
        if name not in _NAMED:
            others.append(f"{name} {_in_words(name, value)}")
        elif value is True or name in _MODELS:
            options.append(f"--{name}")
        else:
            values = value if isinstance(value, list) else [value]
            options += [
                f"--{name} {one:g}" if isinstance(one, float) else f"--{name} {shlex.quote(str(one))}"
                for one in values
            ]
    said = ", ".join(filter(None, [" ".join(options), *others])) or "the defaults"
    return f"{said}; OCR {_in_words('ocr', settings.get('ocr', []))}"
