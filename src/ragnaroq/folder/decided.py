"""What a person decided on the files of a folder, in `ragnaroq-review.toml`: where it is read from, and what a run says
of what does not hold any more. `decisions.py` reads the text, and `policy.decide` applies it."""

import contextlib
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from .. import decisions
from ..decisions import REVIEW, DecisionError, Reviewed, plain
from .files import _settings_text
from .state import _DIRECTORY, FolderError, _place_of

REVIEW_LIMIT = 1 << 24  # bytes: room for more than 100,000 entries
_MOST_NOTES = 10  # of each kind: a new version of a reader can end hundreds of entries


def load_decisions(root: int, place: Path | None = None) -> tuple[Reviewed, list[str]]:
    """What `ragnaroq-review.toml` holds, at the root of the folder that `root` is the descriptor of, or else in
    `place`, the folder of an index that is kept elsewhere: perhaps nothing can be written beside the files. With it
    come the notes on that. A mistake stops the run, naming the line."""
    text, beside = _settings_text(root, REVIEW, REVIEW_LIMIT), None
    if place is not None:
        with contextlib.suppress(FileNotFoundError, NotADirectoryError):
            folder = os.open(place, os.O_RDONLY | _DIRECTORY)
            try:
                beside = _settings_text(folder, REVIEW, REVIEW_LIMIT)
            finally:
                os.close(folder)
    notes = []
    if text is not None and beside is not None:
        notes.append(f"{place / REVIEW} was not read, as the folder has a {REVIEW} of its own.")
    try:
        return decisions.load((beside if text is None else text) or ""), notes
    except DecisionError as error:
        raise FolderError(f"{REVIEW}: {error}") from None


def decisions_of(root: Path | str, state_dir: Path | str | None = None) -> tuple[Reviewed, list[str]]:
    """The same for the folder `root`, whose index is in `state_dir` when `index` was given one."""
    try:
        opened = os.open(root, os.O_RDONLY | _DIRECTORY)
    except OSError:
        raise FolderError(f"{root} is not a folder.") from None
    try:
        return load_decisions(opened, _place_of(state_dir, Path(root)))
    finally:
        os.close(opened)


def undecided_notes(reviewed: Reviewed, shas: Mapping[str, str]) -> list[str]:
    """A note for each header of the file whose decisions are for content that no file has now (`shas` has that of
    each, by path). Not for one whose file was decided on again since."""
    there, paths = set(shas.values()), {plain(path) for path in shas}
    again = {plain(block.path) for block in reviewed.blocks if block.sha256 in there}
    notes = []
    for block in reviewed.blocks:
        path = plain(block.path)
        if not block.decisions or block.sha256 in there or path in again:
            continue
        if path in paths:
            why = f"{path} has changed since: what was decided on it is not applied."
        else:
            why = f"no file has the content that this is for ({path})."
        notes.append(f"{REVIEW} line {block.line}: {why}")
    return _shortened(notes, "headers are for content that no file has now")


def unapplied_notes(said: Iterable[str]) -> list[str]:
    """A note for each entry of the file that did not hold for a document (`said` of it, by `policy.decide`)."""
    in_order = sorted(set(said), key=lambda one: (int(one.split(" ", 2)[1].rstrip(":")), one))
    return _shortened([f"{REVIEW} {one}" for one in in_order], "entries were not applied")


def _shortened(notes: list[str], what: str) -> list[str]:
    more = len(notes) - _MOST_NOTES
    return [*notes[:_MOST_NOTES], *([f"{REVIEW}: {more:,} more {what}."] if more > 0 else [])]
