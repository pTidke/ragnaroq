"""CHUNKING_VERSION 3 (0.4.3) against what 0.4.2 cut and described, on the reference sets.

0.4.3 ends a definition at the end of its own sentence, a full stop before a clause number included, where the
finder of 0.4.2 ran it on to the paragraph's end. The upgrade from 0.4.2 cuts every file again from its stored
`document.json`, so `changes.json` lists every chunk once. Its note to a vector database is that a chunk that
keeps its id keeps its `text` and `embedding_text` (a payload update, no new embedding), and that only
definition chunks change their cut. These tests hold the chunks and the metadata of today's code to that, and
the metadata to changing in its definitions alone, against `tests/golden/chunks-0.4.2.json`: what the 0.4.2
code (commit d0dff67, the head of the 0.4.2 release) made from the same documents, written once by running this
file as a script under that code. It is not made again: the code it records is gone.

Each document's chunks are recorded as `test_chunking_v2.py` records them. Its metadata (`describe`) is a
digest of every value but the definitions and the format stamp, and each definition's term with a digest of
its `text`, `line_ids`, `cite` and `status` and the length of its `text`. The sets are those of
`test_chunking_v2.py`: every document the reference sets hold except the held-out ones
(`references/chunking/public`, `references/names/heldout-*`), which are not read here.
"""

import json
import sys
from pathlib import Path

import pytest
from test_chunking_v2 import SETS, _digest, summary

from ragnaroq import Config
from ragnaroq.export.chunks import to_chunks
from ragnaroq.readers import ReaderRefused, detect, read_bytes
from ragnaroq.semantic.describe import describe

ROOT = Path(__file__).parent.parent
GOLDEN = ROOT / "tests" / "golden" / "chunks-0.4.2.json"
TUNING = "names-tuning/real"
# The documents whose definitions 0.4.2's finder ran on past their sentence, and how many of each moved:
# definition chunks gone and come, and definitions whose metadata text changed.
MOVED = {
    f"{TUNING}/cuad-ip-11.pdf": (1, 1),  # "Patents" held the next clause's number, "2"
    f"{TUNING}/cuad-reseller-11.pdf": (7, 7),  # seven definitions each held the next number, "1.2." ...
    f"{TUNING}/cuad-sponsorship-11.pdf": (2, 2),  # "Commercial Rights" held 2.2, "Venue" the "3." after it
}
REWRITTEN = {
    f"{TUNING}/cuad-ip-11.pdf": 1,
    f"{TUNING}/cuad-reseller-11.pdf": 7,
    f"{TUNING}/cuad-sponsorship-11.pdf": 6,
}


def described(document, path: str) -> dict:
    """A document's metadata as the golden records it."""
    meta = json.loads(describe(document, path=path).model_dump_json())
    definitions = meta["structure"].pop("definitions")
    meta.pop("schema_version")
    return {
        "others": _digest(json.dumps(meta, ensure_ascii=False, sort_keys=True)),
        "definitions": [
            [d["term"], _digest(d["text"], *d["line_ids"], d["cite"], d["status"]), len(d["text"])]
            for d in definitions
        ],
    }


def summaries() -> dict[str, dict]:
    """Every document of the sets, read with no OCR engine and cut with the default `Config`."""
    config = Config()
    found = {}
    for name, base in SETS.items():
        for path in sorted(base.rglob("*")):
            relative = path.relative_to(base)
            if not path.is_file() or any(part.startswith(".") for part in relative.parts):
                continue
            data = path.read_bytes()
            if detect(relative.as_posix(), data) is None:
                continue
            try:
                document = read_bytes(data, relative.as_posix(), config, engines=[], base=base).document
            except ReaderRefused:
                continue  # the XML bomb of the demo folder is refused by design
            chunks = summary(to_chunks(document, config, path=relative.as_posix()))
            found[f"{name}/{relative.as_posix()}"] = {
                **chunks,
                "metadata": described(document, relative.as_posix()),
            }
    return found


@pytest.fixture(scope="module")
def pairs() -> list[tuple[str, dict, dict]]:
    before = json.loads(GOLDEN.read_text(encoding="utf8"))["documents"]
    now = summaries()
    assert now.keys() == before.keys()
    assert len(now) >= 70
    return [(label, before[label], now[label]) for label in sorted(now)]


def test_every_chunk_that_is_not_a_definition_is_as_0_4_2_cut_it(pairs):
    # the same ids, in the same order, with the same text to show and to embed
    for label, before, now in pairs:
        assert now["others"] == before["others"], label


def test_only_the_definition_chunks_that_ran_on_move(pairs):
    moved = {}
    for label, before, now in pairs:
        old, new = dict(map(tuple, before["definitions"])), dict(map(tuple, now["definitions"]))
        for kept in old.keys() & new.keys():
            assert old[kept] == new[kept], (label, kept)
        assert len({i for i, _ in now["definitions"]}) == len(now["definitions"]), label  # one chunk each
        if old.keys() != new.keys():
            moved[label] = (len(old.keys() - new.keys()), len(new.keys() - old.keys()))
    assert moved == MOVED


def test_metadata_changes_only_in_the_text_of_definitions_that_ran_on(pairs):
    rewritten = {}
    for label, before, now in pairs:
        assert now["metadata"]["others"] == before["metadata"]["others"], label
        old, new = before["metadata"]["definitions"], now["metadata"]["definitions"]
        assert [term for term, _, _ in new] == [term for term, _, _ in old], label  # the same terms, in order
        changed = [(o, n) for o, n in zip(old, new, strict=True) if o != n]
        assert all(n[2] < o[2] for o, n in changed), label  # each one only shorter: it no longer runs on
        if changed:
            rewritten[label] = len(changed)
    assert rewritten == REWRITTEN


if __name__ == "__main__":  # made once, under the 0.4.2 code: python tests/test_chunking_v3.py
    import ragnaroq

    made = {
        "made_by": f"ragnaroq {ragnaroq.__version__} (commit d0dff67), default Config, no OCR",
        "documents": summaries(),
    }
    GOLDEN.write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    print(f"{len(made['documents'])} documents written to {GOLDEN} by {ragnaroq.__file__}", file=sys.stderr)
