"""What is to be done with each file, and why: one planner, for a run and for `--dry-run`."""

import hashlib
import html
import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from pydantic import ValidationError

from ..config import Config
from ..decisions import REVIEW, Reviewed
from ..model import Model
from ..semantic import overrides
from ..semantic.model import DocumentMetadata, Grounded
from ..semantic.overrides import Override, Settings, matches, nfc
from .files import HEAD, OVERRIDES, Found, Pictures, Read, _kind, _leaves_out, _moves, _read_file, _walk_order
from .keys import _chunking_key, _hash, _hash_of_0_7, _judging_key, _same_rules, _tries, _try_again
from .reading import _Task
from .state import (
    FileEntry,
    _chunk_ids_at,
    _load_outputs,
    _load_pictures,
    _one_reading,
    _open_file,
    _output_of,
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
DECIDED = f"{REVIEW} holds other decisions on it"
RECUT = "the chunking settings or rules changed"
# Why a file is not read, but takes the reading that is stored of another path.
MOVED = "its content was at another path"
COPIED = "its content is at another path too"
LATER = "later"  # `_Todo.action` of such a file until the walk is over: see `_Planner.rest`


class Step(Model):
    """What a run did with one file, or what `plan` says it would do."""

    path: str
    # "read"; "judged", when it was only judged again from its stored reading, and cut; "cut", when only its metadata
    # and chunks were made again from that; "moved" or "copied", when they were made from the stored reading of
    # another path; "reused", as the last run left it; or "skipped".
    action: str
    # Why it was read, judged or cut, moved or copied, one of the reasons above; of a skipped file,
    # `FileEntry.skipped`.
    why: str = ""
    source: str = ""  # of a file that has moved, the path that it had; of a copy, the path of the other file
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
    sha: str = ""  # of the bytes in `read`; "" for a file that is skipped, or changed while it was read
    source: str = ""  # as in `Step`
    otherwise: str = LOST  # why the file is read, when the stored reading cannot be used


@dataclass(frozen=True)
class _Place:
    """What the reading of a file depends on besides its bytes and the settings."""

    path: str
    fmt: str  # what its first bytes and its name tell
    base: tuple[str, ...]  # the names of the folder in which the pictures that it names are looked for
    # Of a file of this walk that is not read: the entry of its stored output.
    entry: FileEntry | None = None


_TITLE = re.compile(rb"<title[^>]*>(.*?)(?:</title|<body|\Z)", re.DOTALL | re.IGNORECASE)


def _bare(text: str) -> str:
    """Its letters, digits and signs of ASCII: what no encoding, and no reader that tidies the spaces, changes."""
    return "".join(c for c in text if "!" <= c <= "~")


@dataclass
class _Waiting:
    """A file whose bytes are those of another one, which has a reading, or is about to have one."""

    found: Found
    sha: str
    place: _Place
    pictures: bool  # whether it may name pictures, which are read with it
    title: str | None  # the title of a web page, which names its page in the place of its path, `_bare`
    why: str  # it is read, when no other file has its reading after all
    # Of the last run: an entry whose stored output is the reading of this file too.
    entry: FileEntry | None = None

    @classmethod
    def of(cls, found: Found, sha: str, place: _Place, data: bytes, why: str) -> "_Waiting":
        pictures, title = False, None
        if place.fmt in ("html", "md"):
            plain = data.replace(b"\0", b"")  # of UTF-16
            pictures = b"![" in plain or b"<img" in plain.lower()
            if place.fmt == "html" and (titles := _TITLE.findall(plain)):
                title = _bare(html.unescape(b" ".join(titles).decode("ascii", "ignore")))
        return cls(found, sha, place, pictures, title, why)

    def reads_as(self, other: _Place) -> bool:
        """Whether the reading of the same bytes at `other` is that of this file, but for its path and for the
        pictures that it may name. A page whose title may be the path of the other file does not tell which of the two
        it is named after."""
        if other.fmt != self.place.fmt:
            return False
        return self.title is None or _bare(other.path) not in self.title


@dataclass
class _Planner:
    """Says what a run is to do with each file, from the file and from what the last run left. It only reads, so
    that `plan` can ask it too.

    `todo` is asked for each file in the order of the walk. A file that would be read, and has the bytes of another
    one with a reading, is to wait: only at the end of the walk is it known whether it is a copy of that, or that
    file is not there any more. `rest` then says it."""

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
    shas: dict[str, str] = field(default_factory=dict)  # of the files of this walk, by path
    # By SHA-256, the files of this walk that have a reading of their own, or are about to.
    readings: dict[str, list[_Place]] = field(default_factory=dict)
    waiting: list[_Waiting] = field(default_factory=list)

    def __post_init__(self):
        self.pictures = Pictures(self.real_root, self.config)
        self._read: set[str] = set()  # the files of this walk whose own stored output is of no use
        # By SHA-256, `pictures.json` of the pages that others have the bytes of.
        self._records: dict[str, dict[str, str]] = {}
        # By SHA-256, the entries of the last run with a reading, and the folders that they are in.
        self._last: dict[str, tuple[list[FileEntry], set[tuple[str, ...]]]] = {}
        for entry in self.before.values():
            if entry.status != "failed" and entry.sha256:
                entries, folders = self._last.setdefault(entry.sha256, ([], set()))
                entries.append(entry)
                folders.add(_folder_of(entry.path))

    def todo(self, found: Found) -> _Todo:
        """What to do with the next file of the walk: `LATER` for one that `rest` tells of."""
        todo = self.alone(found)
        if not todo.sha:
            return todo
        read = todo.read
        if todo.action == "read":
            self._read.add(found.path)
        if read.failure is None:
            place = _Place(found.path, read.fmt, read.base[1], todo.carried)
            known = todo.sha in self.readings or todo.sha in self._last
            if known and todo.action == "read" and todo.why != PARTLY and not self.fresh:
                one = _Waiting.of(found, todo.sha, place, read.data, todo.why)
                if self._read_elsewhere(one, read.data[:HEAD]):
                    later = _Todo(LATER, todo.why, Read())  # its bytes are let go
                    self.shas[found.path] = todo.sha
                    self.waiting.append(one)  # last: without memory for one of these, this is asked again
                    return later
            if todo.carried is None or todo.carried.status != "failed":
                self.readings.setdefault(todo.sha, []).append(place)
        self.shas[found.path] = todo.sha
        return todo

    def _read_elsewhere(self, one: _Waiting, head: bytes) -> bool:
        """Whether another file has the reading of this one: one that this run came to before, or one of the last
        run whose output is still there, which is then the `entry` of `one`."""
        if any(self._gives(place, one) for place in self.readings.get(one.sha, ())):
            return True
        last, folders = self._last.get(one.sha, ((), ()))
        for entry in last:
            base = _folder_of(entry.path)
            if entry.path == one.place.path or self._replaced(entry) or not self._shows(one, base, entry):
                continue
            if one.pictures and not entry.pictures and len(folders) > 1:
                continue  # it may have been a link to another one, whose pictures were then read
            if not one.reads_as(_Place(entry.path, _kind(entry.path, head)[0], base)):
                continue  # asked last, as it takes the longest, and there can be thousands of copies
            for key in (_hash(self.settings, entry.format), _hash_of_0_7(self.settings, entry.format)):
                stored = _stored(self.held, entry.path, one.sha, key)
                if not stored or stored.status == "failed" or _try_again(stored, self.config):
                    continue
                if stored.pictures == entry.pictures:  # and not of a run that was killed
                    one.entry = stored
                    return True
        return False

    def _gives(self, place: _Place, one: _Waiting) -> bool:
        """Whether the reading of the file at `place` is that of `one`, which has the same bytes."""
        return one.reads_as(place) and self._shows(one, place.base, place.entry)

    def _shows(self, one: _Waiting, base: tuple[str, ...], entry: FileEntry | None) -> bool:
        """Whether `one` shows the pictures of the reading of the same bytes in the folder `base`, which `entry` is of.
        A page has to find them in its own folder, wherever that is. When nothing tells what they were, as of a page
        that is still to be read, that has to be the same folder."""
        if entry is None or not entry.pictures:
            return not one.pictures or base == one.place.base
        states = self._records.get(entry.pictures)
        if states is None:
            states = _load_pictures(self.held, entry)
            if states is None:
                return False  # it is damaged, as the same one of another page need not be
            self._records[entry.pictures] = states
        return self.pictures.are(states, one.place.base)

    def _replaced(self, entry: FileEntry) -> bool:
        """Whether this run puts another reading of the same bytes in the place of this stored one, of the last run.
        When it does depends on the jobs, so no other file may take what is there."""
        return entry.path in self._read and self.shas.get(entry.path) == entry.sha256

    def rest(self) -> Iterator[tuple[_Waiting, Step]]:
        """The files that wait, in the order of the walk, now that it is over, each with what to do with it. One that
        was to take a stored reading which this run replaces takes the new one, or is read when that is not its."""
        moves = _moves(self.before.values(), self.shas)
        same: dict[str, list[str]] = {one.sha: [] for one in self.waiting}
        for path in sorted(self.shas, key=_walk_order):
            if self.shas[path] in same:
                same[self.shas[path]].append(path)
        for one in self.waiting:
            path = one.place.path
            own = next((at.path for at in self.readings.get(one.sha, ()) if self._gives(at, one)), None)
            if one.entry is not None and self._replaced(one.entry):  # the walk came to that file later
                one.entry = None
                if own is None:
                    yield one, Step(path=path, action="read", why=one.why)
                    continue
            if path in moves:
                yield one, Step(path=path, action="moved", why=MOVED, source=moves[path])
                continue
            others = (other for other in same[one.sha] if other != path)
            # In the last run this file was a copy of another one, which is not there any more.
            source = own or next(others, None) or (one.entry.path if one.entry else "")
            yield one, Step(path=path, action="copied", why=COPIED, source=source)

    def reading_for(self, one: _Waiting, made: Mapping[str, FileEntry]) -> FileEntry | None:
        """The entry whose stored output is the reading of a file that waited. `made` has the entries of this run by
        path. None when the one that was to have it failed."""
        for place in self.readings.get(one.sha, ()):
            entry = made.get(place.path)
            there = entry is not None and entry.sha256 == one.sha and entry.status != "failed"
            if there and self._gives(replace(place, entry=entry), one):
                return entry
        return one.entry

    def alone(self, found: Found) -> _Todo:
        """What to do with a file when no other one is there that has its bytes."""
        config, settings = self.config, self.settings
        if found.path in (OVERRIDES, REVIEW):  # neither the settings nor the decisions are a document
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
            return _Todo("read", why, read, task, sha=sha)

        if previous is None or not previous.sha256 or previous.sha256 != sha:
            # FAILED: it could not even be opened
            why = NEW if previous is None else CHANGED if previous.sha256 else FAILED
            return self._left_by_a_run_that_did_not_end(found, read, task, sha, override) or again(why)
        # What was recorded is settled for the format the reader found, which a name may not tell.
        fmt = previous.format or read.fmt
        recorded, of_0_7 = _hash(settings, fmt), _hash_of_0_7(settings, fmt)
        carried = _stored(self.held, found.path, sha, recorded)
        if carried is None and of_0_7 != recorded:
            carried = _stored(self.held, found.path, sha, of_0_7)  # judged under the settings of now, by 0.7
        if previous.settings != recorded and carried is None:
            return again(OTHER_SETTINGS)
        newer = carried is not None and not _one_reading(previous, carried)
        task.tries = _tries(carried or previous, config)
        if self.fresh:
            return again(FRESH)
        if carried is None:
            return again(LOST)
        if why := self._not_as_read(carried, read.base[1]):
            task.tries = 0  # what was left unread may have been of a picture that is not there any more
            return again(why)
        if _try_again(carried, config):
            if carried.status == "failed":
                return again(FAILED)
            task.last = carried
            return again(PARTLY)
        judging = _judging_key(settings, carried.format, sha)
        if carried.status != "failed" and carried.judging != judging:
            why = DECIDED if _same_rules(carried.judging, judging) else REJUDGED
            return _Todo("judged", why, read, task, carried, newer, sha=sha)
        if carried.chunking != _chunking_key(config, override):
            return _Todo("cut", RECUT, read, task, carried, newer, sha=sha)
        loaded = None
        if carried.status != "failed":
            loaded = _load_outputs(self.held, carried)
            if loaded is None:
                return again(LOST)
        return _Todo("reused", "", read, task, carried, newer, loaded, sha)

    def _not_as_read(self, entry: FileEntry, below: tuple[str, ...]) -> str:
        """Why the stored reading of a page (`entry`), whose bytes and settings are the same, is not what another one
        would give, as the pictures in its folder (`below`) are not those that it showed then. "" when they are, and
        when nothing tells, as for a page that a version before the record read."""
        states = _load_pictures(self.held, entry)
        if states is None:
            return LOST
        return "" if self.pictures.are(states, below) else PICTURES

    def _left_by_a_run_that_did_not_end(
        self, found: Found, read: Read, task: _Task, sha: str, override: Override | None
    ) -> _Todo | None:
        """What to do with a file that the last manifest does not list with these bytes, when its whole output
        is there all the same: a run that was killed made it, and wrote no manifest. It is taken over as that run
        left it. Not when anything of it would have to be made again: then the file is read, as it was before."""
        if self.fresh or not self.resumes or not sha:
            return None
        carried = _stored(self.held, found.path, sha, task.hashed)
        if carried is None or _try_again(carried, self.config) or self._not_as_read(carried, read.base[1]):
            return None
        if carried.judging != _judging_key(self.settings, carried.format, sha) and carried.status != "failed":
            return None
        if carried.chunking != _chunking_key(self.config, override):
            return None
        loaded = None
        if carried.status != "failed":
            loaded = _load_outputs(self.held, carried)
            if loaded is None:
                return None
        return _Todo("reused", "", read, task, carried, True, loaded, sha)


def _folder_of(path: str) -> tuple[str, ...]:
    return tuple(path.split("/")[:-1])


def _stored(held: _State, path: str, sha: str, settings: str) -> FileEntry | None:
    """The entry of the output of the file `path` that is still there, if it is the output of the same bytes under
    the same reading key. It is as it is stored: its judging and chunking keys are for the caller to compare.

    `entry.json` is put in place with the output, so it says what that holds even when the run was interrupted
    before it wrote the manifest."""
    folder = _output_of(held, file_id(path), sha)
    if folder is None:
        return None
    try:
        entry = FileEntry.model_validate_json(_read_at("entry.json", folder, 1 << 26))
        os.close(_open_file("document.json", folder))
        if (entry.path, entry.file_id, entry.sha256) != (path, file_id(path), sha):
            return None
        if entry.settings != settings or _chunk_ids_at(folder) != entry.chunk_ids:
            return None
    except (OSError, ValidationError, ValueError) as error:
        _unless_full(error)
        return None
    finally:
        os.close(folder)
    return entry


_MOST_NOTES = 10  # on the decisions of a person: a new version of a reader can end hundreds of them


def _undecided_notes(reviewed: Reviewed, shas: Mapping[str, str]) -> list[str]:
    """A note for each header of `ragnaroq-review.toml` whose decisions are for content that no file has now (`shas`
    has the files of this run, by path). Not for one whose file was decided on again since."""
    there = set(shas.values())
    again = {block.path for block in reviewed.blocks if block.sha256 in there}
    notes = []
    for block in reviewed.blocks:
        if not block.decisions or block.sha256 in there or block.path in again:
            continue
        if block.path in shas:
            why = f"{block.path} has changed since: what was decided on it is not applied."
        else:
            why = f"no file has the content that this is for ({block.path})."
        notes.append(f"{REVIEW} line {block.line}: {why}")
    return _shortened(notes, "headers are for content that no file has now")


def _unapplied_decisions(said: Iterable[str]) -> list[str]:
    """A note for each entry of `ragnaroq-review.toml` that did not hold for a file (`said` of it, by `decide`)."""
    in_order = sorted(set(said), key=lambda one: (int(one.split(" ", 2)[1].rstrip(":")), one))
    return _shortened([f"{REVIEW} {one}" for one in in_order], "entries were not applied")


def _shortened(notes: list[str], what: str) -> list[str]:
    more = len(notes) - _MOST_NOTES
    return [*notes[:_MOST_NOTES], *([f"{REVIEW}: {more:,} more {what}."] if more > 0 else [])]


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
