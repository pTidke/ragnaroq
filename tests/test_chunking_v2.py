"""The chunks of today's code (CHUNKING_VERSION 2 of 0.4.2, then 3 of 0.4.3) against those of 0.4.1, on the
reference sets.

The upgrade from 0.4.1 cuts every file again from its stored `document.json`, so `changes.json` lists every
chunk once. Its note to a vector database is that a chunk that keeps its id keeps its `text` and
`embedding_text` (a payload update, no new embedding), and that only definition chunks change their cut. These
tests hold the chunks of today's code to that, against `tests/golden/chunks-0.4.1.json`: what the 0.4.1 code
(commit 4b88f32, the head of the 0.4.1 release) cut from the same documents, made once by running this file
as a script under that code. It is not made again: the code it records is gone.

Each document is recorded as a digest of the id, `text` and `embedding_text` of every chunk that is not a
definition, in order, and the id and a digest of the two texts of each definition chunk. The sets are the
demo folder, the generated chunking set, the gates fixtures and the names tuning set: every document the
reference sets hold except the held-out ones (`references/chunking/public`, `references/names/heldout-*`),
which are not read here.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from ragnaroq import Config
from ragnaroq.export.chunks import to_chunks
from ragnaroq.readers import ReaderRefused, detect, read_bytes

ROOT = Path(__file__).parent.parent
SETS = {
    "demo": ROOT / "references" / "demo",
    "generated": ROOT / "references" / "chunking" / "generated",
    "gates": ROOT / "tests" / "fixtures" / "gates",
    "names-tuning": ROOT / "references" / "names" / "tuning",
}
GOLDEN = ROOT / "tests" / "golden" / "chunks-0.4.1.json"
CHANGED = "names-tuning/real/cuad-sponsorship-11.pdf"  # the one document whose definition chunks 0.4.2 moved
# Definition chunk ids gone and come since 0.4.1. 0.4.2 removed six of CHANGED's chunks under five ids and
# made four ("Intellectual Property Rights" kept its id and text, now whole). 0.4.3 ends a definition before
# the next clause number: in CHANGED it moves "Venue" too and cuts "Commercial Rights" once more, and it
# moves definitions of two more documents (tests/test_chunking_v3.py).
MOVED = {
    "names-tuning/real/cuad-ip-11.pdf": (1, 1),
    "names-tuning/real/cuad-reseller-11.pdf": (7, 7),
    CHANGED: (6, 5),
}


def _digest(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:16]


def summary(chunks: list[dict]) -> dict:
    """A document's chunks as the golden records them."""
    others = hashlib.sha256()
    definitions = []
    for chunk in chunks:
        if chunk["metadata"]["kind"] == "definition":
            definitions.append([chunk["id"], _digest(chunk["text"], chunk["embedding_text"])])
        else:
            line = json.dumps([chunk["id"], chunk["text"], chunk["embedding_text"]], ensure_ascii=False)
            others.update(line.encode() + b"\n")
    return {"others": others.hexdigest()[:16], "definitions": definitions}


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
            found[f"{name}/{relative.as_posix()}"] = summary(
                to_chunks(document, config, path=relative.as_posix())
            )
    return found


@pytest.fixture(scope="module")
def pairs() -> list[tuple[str, dict, dict]]:
    before = json.loads(GOLDEN.read_text(encoding="utf8"))["documents"]
    now = summaries()
    assert now.keys() == before.keys()
    assert len(now) >= 70
    return [(label, before[label], now[label]) for label in sorted(now)]


def test_every_chunk_that_is_not_a_definition_is_as_0_4_1_cut_it(pairs):
    # the same ids, in the same order, with the same text to show and to embed
    for label, before, now in pairs:
        assert now["others"] == before["others"], label


def test_a_definition_chunk_that_keeps_its_id_keeps_its_text_and_embedding_text(pairs):
    moved = {}
    for label, before, now in pairs:
        old, new = dict(map(tuple, before["definitions"])), dict(map(tuple, now["definitions"]))
        for kept in old.keys() & new.keys():
            assert old[kept] == new[kept], (label, kept)
        assert len({i for i, _ in now["definitions"]}) == len(now["definitions"]), label  # one chunk each
        if old.keys() != new.keys():
            moved[label] = (len(old.keys() - new.keys()), len(new.keys() - old.keys()))
    assert moved == MOVED


def test_0_4_1_gave_one_document_two_chunks_with_one_id():
    before = json.loads(GOLDEN.read_text(encoding="utf8"))["documents"]
    shared = {
        label
        for label, found in before.items()
        if len({i for i, _ in found["definitions"]}) < len(found["definitions"])
    }
    assert shared == {CHANGED}


if __name__ == "__main__":  # made once, under the 0.4.1 code: python tests/test_chunking_v2.py
    made = {"made_by": "ragnaroq 0.4.1 (commit 4b88f32), default Config, no OCR", "documents": summaries()}
    GOLDEN.write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    print(f"{len(made['documents'])} documents written to {GOLDEN}", file=sys.stderr)
