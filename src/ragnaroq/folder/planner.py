"""What is to be done with each file, and why: one planner, for a run and for `--dry-run`."""

import hashlib
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from pydantic import ValidationError

from ..config import Config
from ..model import Model
from ..semantic import overrides
from ..semantic.model import DocumentMetadata, Grounded
from ..semantic.overrides import Override, Settings, matches, nfc
from .files import OVERRIDES, Found, Pictures, Read, _leaves_out, _read_file
from .keys import _chunking_key, _hash, _hash_of_0_7, _judging_key, _tries, _try_again
from .reading import _Task
from .state import (
    FileEntry,
    _chunk_ids_at,
    _existing_dir,
    _load_outputs,
    _load_pictures,
    _one_reading,
    _open_file,
    _read_at,
    _State,
    _unless_full,
    file_id,
)

# Why a file is read, or only judged or cut, again (`Step.why`).
NEW = "new"
CHANGED = "its content changed"
PICTURES = "a picture that it shows was added, changed or removed"
OTHER_SETTINGS = "an option, an OCR engine or a reader changed"
FRESH = "--fresh"
LOST = "its stored output is missing or damaged"
FAILED = "it failed last time"
PARTLY = "something in it was left unread last time"
REJUDGED = "the trust rules or their settings changed"
RECUT = "the chunking settings or rules changed"


class Step(Model):
    """What a run did with one file, or what `plan` says it would do."""

    path: str
    # "read"; "judged", when it was only judged again from its stored reading, and cut; "cut", when only its metadata
    # and chunks were made again from that; "reused", as the last run left it; or "skipped".
    action: str
    # Why it was read, judged or cut, one of the reasons above; of a skipped file, `FileEntry.skipped`.
    why: str = ""
    seconds: float = 0  # that reading, judging or cutting it took
    unchecked_pages: int = 0  # of a PDF that was read: the pages of which no second reader read anything


class Plan(Model):
    """What `plan` found: a step for each file that is there, by path, and the files whose chunks would go,
    because the last run indexed them and now they are not there, or are skipped."""

    steps: list[Step]
    removed: list[str] = []
    changed_settings: list[str] = []  # a line for each setting that is not what it was in the last run
    notes: list[str] = []


@dataclass
class _Todo:
    """What a run is to do with a file, and what it needs for that."""

    action: str  # as in `Step`, with why
    why: str
    read: Read
    task: _Task | None = None  # unless the file is skipped
    carried: FileEntry | None = None  # of a file that is judged or cut again, or reused: its entry
    newer: bool = False  # whether that reading is of a run that ended before it wrote its manifest
    loaded: tuple[DocumentMetadata, list[Grounded]] | None = None  # of a reused file, unless it failed


@dataclass
class _Planner:
    """Says what a run is to do with each file, from the file and from what the last run left. It only reads, so
    that `plan` can ask it too."""

    held: _State
    real_root: str
    config: Config
    settings: dict  # what the reading and the judging keys are made of (`_settings`)
    chosen: Settings
    before: dict[str, FileEntry]  # the last run's entries but the skipped ones, by file id
    fresh: bool
    # Whether the output of a file that the last manifest does not know may be taken over from a run that did not
    # end. Not beside a manifest that cannot be read: then every file is read again, as the note says.
    resumes: bool = True
    pictures: Pictures = field(init=False)  # as they are now

    def __post_init__(self):
        self.pictures = Pictures(self.config)

    def todo(self, found: Found) -> _Todo:
        config, settings = self.config, self.settings
        if found.path == OVERRIDES:  # the settings file is not a document
            read = Read(skip="unsupported")
        elif found.skipped:
            read = Read(skip=found.skipped)
        else:
            read = _read_file(found, self.held.root, self.real_root, config)
        if read.skip:
            return _Todo("skipped", read.skip, read)
        override = overrides.match(self.chosen.chunking, found.path)
        previous = self.before.get(file_id(found.path))
        # With no bytes, the file changed under every attempt to read it: it has no key and matches nothing.
        sha = hashlib.sha256(read.data).hexdigest() if read.data is not None else ""
        task = _Task(found, read, _hash(settings, read.fmt) if sha else "", 0, override)

        def again(why: str) -> _Todo:
            return _Todo("read", why, read, task)

        if previous is None or not previous.sha256 or previous.sha256 != sha:
            # FAILED: it could not even be opened
            why = NEW if previous is None else CHANGED if previous.sha256 else FAILED
            return self._left_by_a_run_that_did_not_end(found, read, task, sha, override) or again(why)
        # What was recorded is settled for the format the reader found, which a name may not tell.
        fmt = previous.format or read.fmt
        recorded, of_0_7 = _hash(settings, fmt), _hash_of_0_7(settings, fmt)
        carried = _stored(self.held, found, sha, recorded)
        if carried is None and of_0_7 != recorded:
            carried = _stored(self.held, found, sha, of_0_7)  # judged under the settings of now, by 0.7
        if previous.settings != recorded and carried is None:
            return again(OTHER_SETTINGS)
        newer = carried is not None and not _one_reading(previous, carried)
        task.tries = _tries(carried or previous, config)
        if self.fresh:
            return again(FRESH)
        if carried is None:
            return again(LOST)
        if why := self._not_as_read(carried, read):
            task.tries = 0  # what was left unread may have been of a picture that is not there any more
            return again(why)
        if _try_again(carried, config):
            if carried.status == "failed":
                return again(FAILED)
            task.last = carried
            return again(PARTLY)
        if carried.status != "failed" and carried.judging != _judging_key(settings, carried.format):
            return _Todo("judged", REJUDGED, read, task, carried, newer)
        if carried.chunking != _chunking_key(config, override):
            return _Todo("cut", RECUT, read, task, carried, newer)
        loaded = None
        if carried.status != "failed":
            loaded = _load_outputs(self.held, carried)
            if loaded is None:
                return again(LOST)
        return _Todo("reused", "", read, task, carried, newer, loaded)

    def _not_as_read(self, entry: FileEntry, read: Read) -> str:
        """Why the stored reading of a page (`entry`), whose bytes and settings are the same, is not what another one
        would give, as the pictures beside it are not those that it showed then. "" when they are, and when nothing
        tells, as for a page that a version before the record read."""
        states = _load_pictures(self.held, entry)
        if states is None:
            return LOST
        return "" if self.pictures.are(states, read.base) else PICTURES

    def _left_by_a_run_that_did_not_end(
        self, found: Found, read: Read, task: _Task, sha: str, override: Override | None
    ) -> _Todo | None:
        """What to do with a file that the last manifest does not list with these bytes, when its whole output
        is there all the same: a run that was killed made it, and wrote no manifest. It is taken over as that run
        left it. Not when anything of it would have to be made again: then the file is read, as it was before."""
        if self.fresh or not self.resumes or not sha:
            return None
        carried = _stored(self.held, found, sha, task.hashed)
        if carried is None or _try_again(carried, self.config) or self._not_as_read(carried, read):
            return None
        if carried.judging != _judging_key(self.settings, carried.format) and carried.status != "failed":
            return None
        if carried.chunking != _chunking_key(self.config, override):
            return None
        loaded = None
        if carried.status != "failed":
            loaded = _load_outputs(self.held, carried)
            if loaded is None:
                return None
        return _Todo("reused", "", read, task, carried, True, loaded)


def _stored(held: _State, found: Found, sha: str, settings: str) -> FileEntry | None:
    """The entry of a file's output that is still there, if it is the output of the same bytes under the same
    reading key. It is as it is stored: its judging and chunking keys are for the caller to compare.

    `entry.json` is put in place with the output, so it says what that holds even when the run was interrupted
    before it wrote the manifest."""
    folder = _existing_dir(file_id(found.path), held.files)
    if folder is None:
        return None
    try:
        entry = FileEntry.model_validate_json(_read_at("entry.json", folder, 1 << 26))
        os.close(_open_file("document.json", folder))
        if (entry.path, entry.file_id, entry.sha256) != (found.path, file_id(found.path), sha):
            return None
        if entry.settings != settings or _chunk_ids_at(folder) != entry.chunk_ids:
            return None
    except (OSError, ValidationError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return entry


def _unmatched_notes(chosen: Settings, steps: Sequence[Step]) -> list[str]:
    """A note for each pattern of `[chunking]` that no file of the run was cut by, with what may be wrong."""
    read = [nfc(step.path) for step in steps if step.action != "skipped"]
    patterns = chosen.chunking
    used = {one.pattern for one in (overrides.match(patterns, path) for path in read) if one is not None}
    return [
        f"{OVERRIDES} line {chosen.line_of('chunking', one.pattern)}: {_why_unmatched(one, chosen, read, steps)}"
        for one in patterns
        if one.pattern not in used
    ]


def _why_unmatched(one: Override, chosen: Settings, read: Sequence[str], steps: Sequence[Step]) -> str:
    pattern = one.pattern
    taken = next((path for path in read if matches(pattern, path)), None)
    if taken is not None:  # as all that it matches, else it would have been used
        first = overrides.match(chosen.chunking, taken).pattern
        line = chosen.line_of("chunking", first)
        return (
            f'"{pattern}" is never used: "{first}" in line {line} comes first for every file that it matches. '
            "Put it above that line."
        )
    said = f'"{pattern}" matches no file that was read.'
    skipped = next((s for s in steps if s.action == "skipped" and matches(pattern, s.path)), None)
    if skipped is not None:
        return f"{said} It matches {skipped.path}, which is skipped ({skipped.why})."
    return " ".join(filter(None, [said, _hint(pattern, read, matches)]))


def _hint(pattern: str, paths: Sequence[str], match: Callable[[str, str], bool]) -> str:
    """What may be wrong with a pattern that matches none of `paths`, by `match`; "" when nothing shows it."""
    literal = pattern.replace("[", "[[]")
    if literal != pattern and any(match(literal, path) for path in paths):
        return f'[ ] stands for one character of those inside: for the brackets of a name write "{literal}".'
    below = pattern.replace("**/", "")
    if below != pattern and any(match(below, path) for path in paths):
        return f'**/ stands for at least one folder: without one write "{below}".'
    folded = next((path for path in paths if match(pattern.casefold(), path.casefold())), None)
    return f"Case counts: {folded} would match in another case." if folded is not None else ""


def _exclude_notes(chosen: Settings, exclude: Sequence[str], steps: Sequence[Step]) -> list[str]:
    """A note for each pattern of `--exclude` that leaves nothing out, with what may be wrong. And one for a caller
    from Python who did not give a pattern that `[index]` holds: the command would have left those files out."""
    notes = []
    if not_given := [one for one in chosen.index.get("exclude", ()) if one not in exclude]:
        notes.append(
            f"{OVERRIDES} line {chosen.line_of('index', 'exclude')}: exclude is for the command, and this run did "
            f"not leave out {' and '.join(not_given)}. Give it Config(exclude={(*exclude, *not_given)!r})."
        )
    paths = [nfc(step.path) for step in steps]
    skipped = [nfc(step.path) for step in steps if step.action == "skipped"]
    for pattern in dict.fromkeys(exclude):
        start = nfc(re.split(r"[*?[]", pattern)[0])  # below a folder that was not entered, nobody looked
        if any(
            _leaves_out(pattern, path) or _leaves_out(pattern, f"{path}/") or start.startswith(f"{path}/")
            for path in skipped
        ):
            continue
        if any(path.startswith(f"{nfc(pattern)}/") for path in paths):
            why = f'{pattern} is a folder: write "{pattern}/".'
        else:
            why = _hint(pattern, paths, _leaves_out)
        why = why or "A pattern is matched against the path from the folder's root."
        notes.append(f'--exclude "{pattern}" leaves nothing out. {why}')
    return notes
