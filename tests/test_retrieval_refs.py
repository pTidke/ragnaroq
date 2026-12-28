"""Checks on the paraphrase retrieval set in references/retrieval/.

The held-out file stays closed until it is scored once. These tests read it to check it, but they only
count: no assertion, message or output here shows a held-out question or answer.
"""

from __future__ import annotations

import functools
import json
import random
from pathlib import Path

import pytest

from ragnaroq.chunkeval import is_hit, load_questions
from ragnaroq.config import Config
from ragnaroq.export.chunks import to_chunks
from ragnaroq.readers import read_bytes

ROOT = Path(__file__).resolve().parent.parent
RETRIEVAL = ROOT / "references" / "retrieval"
CORPUS = ROOT / "references" / "names" / "tuning"
SETS = ("tuning", "heldout")
KINDS = ("generated", "cuad", "fr", "irs")


def kind_of(path: str) -> str:
    """The source kind of a corpus path: generated, cuad (CUAD), fr (Federal Register) or irs (irs.gov)."""
    if path.startswith("generated/"):
        return "generated"
    return path.removeprefix("real/").split("-")[0]


@functools.cache
def chunks_of(path: str) -> tuple[dict, ...]:
    """The chunks of one corpus file, read as `ragnaroq evaluate --chunking` reads it."""
    data = (CORPUS / path).read_bytes()
    document = read_bytes(data, path, Config(), engines=[], base=CORPUS).document
    return tuple(to_chunks(document, Config(), path=path))


def corpus_paths() -> set[str]:
    return {p.relative_to(CORPUS).as_posix() for p in CORPUS.rglob("*") if p.is_file()}


def split(rows: list[tuple[str, str, str]], seed: int) -> tuple[set, set]:
    """The split, made again from the pooled questions and the seed.

    For each kind in KINDS order, the kind's questions are sorted by (path, question, answer), shuffled
    with one random.Random(seed) shared across the kinds, and the first half (rounded down) goes to
    tuning, the rest to held-out.
    """
    rng = random.Random(seed)
    tuning, heldout = set(), set()
    for kind in KINDS:
        group = sorted(
            (row for row in rows if kind_of(row[1]) == kind), key=lambda row: (row[1], row[0], row[2])
        )
        rng.shuffle(group)
        half = len(group) // 2
        tuning.update(group[:half])
        heldout.update(group[half:])
    return tuning, heldout


def questions_of(name: str) -> list:
    file = RETRIEVAL / f"{name}.questions.jsonl"
    if name == "heldout" and not file.exists():
        pytest.skip("the held-out questions are left out of this checkout")
    return load_questions(file)


def rows_of(name: str) -> list[tuple[str, str, str]]:
    return [(q.question, q.path, q.answer) for q in questions_of(name)]


@pytest.mark.parametrize("name", SETS)
def test_every_answer_is_in_a_chunk_of_the_corpus(name):
    questions = questions_of(name)
    assert questions
    paths = corpus_paths()
    missed = [
        number
        for number, q in enumerate(questions, start=1)
        if q.path not in paths or not any(is_hit(chunk, q) for chunk in chunks_of(q.path))
    ]
    if name == "heldout":  # count only: never show a held-out question
        assert not missed, f"{len(missed)} held-out answers are in no chunk of their file"
    else:
        assert not missed, [(n, questions[n - 1].path, questions[n - 1].question) for n in missed]


@pytest.mark.parametrize("name", SETS)
def test_each_question_keeps_the_size_rules(name):
    questions = questions_of(name)
    long_answers = [n for n, q in enumerate(questions, start=1) if len(" ".join(q.answer.split())) > 300]
    if name == "heldout":
        assert not long_answers, f"{len(long_answers)} held-out answers are over 300 characters"
    else:
        assert not long_answers, long_answers


def test_no_document_has_more_than_six_questions():
    per_document: dict[str, int] = {}
    for name in SETS:
        for _, path, _ in rows_of(name):
            per_document[path] = per_document.get(path, 0) + 1
    crowded = sorted(path for path, count in per_document.items() if count > 6)
    assert not crowded, crowded


def test_the_split_is_disjoint_and_seeded():
    recorded = json.loads((RETRIEVAL / "split.json").read_text(encoding="utf-8"))
    assert isinstance(recorded["seed"], int)
    rows = {name: rows_of(name) for name in SETS}
    for name in SETS:
        counts = {kind: sum(kind_of(path) == kind for _, path, _ in rows[name]) for kind in KINDS}
        counts["total"] = len(rows[name])
        assert recorded[name] == counts, name
        n_rows, n_distinct = len(rows[name]), len(set(rows[name]))  # integers only, so a failure shows no row
        assert n_distinct == n_rows, f"{name} repeats a question"
    for kind in KINDS:  # stratified: each kind is halved
        assert 0 <= recorded["heldout"][kind] - recorded["tuning"][kind] <= 1, kind
    tuning_questions = {question for question, _, _ in rows["tuning"]}
    shared = sum(question in tuning_questions for question, _, _ in rows["heldout"])
    assert shared == 0, f"{shared} questions are in both files"
    tuning, heldout = split(rows["tuning"] + rows["heldout"], recorded["seed"])
    follows = tuning == set(rows["tuning"]) and heldout == set(rows["heldout"])
    assert follows, "the files are not the split the recorded seed gives"
