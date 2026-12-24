"""0.4.2 against what 0.4.1 read, described and cut, on the reference sets.

0.4.2 changes three things that an index keeps of a file. The chunking rules are version 2: a definition chunk
stops before the sentence in which the paragraph's next definition begins, so no two chunks of a document share
an id. The definition finder ends a definition at the end of its own sentence, a full stop before a clause
number included, so a definition's `text` in `metadata.json` no longer runs on to the paragraph's end. And the
PDF reading is version 2: a ruled box on a page is a table only when it sets text in columns.

The upgrade from 0.4.1 reads every PDF again and cuts every file again, so `changes.json` lists every chunk
once. Its note to a vector database is that a chunk that keeps its id keeps its `text` and `embedding_text` (a
payload update, no new embedding), and that only definition chunks change their cut, but in a PDF whose ruled
boxes are now read otherwise. These tests hold today's code to that, against `tests/golden/chunks-0.4.1.json`:
what the 0.4.1 release (commit 5cc21b4, tag v0.4.1) read, described and cut from the same documents, made by
running this file as a script under that code (a worktree of the commit on `PYTHONPATH`).

Each document is recorded as:

- its chunks: a digest of the id, `text` and `embedding_text` of every chunk that is not a definition, in
  order, and the id and a digest of the two texts of each definition chunk;
- its metadata (`describe`): a digest of every value but the definitions and the format stamp, and each
  definition's term with a digest of its `text`, `line_ids`, `cite` and `status` and the length of its `text`;
- its reading: a digest of every line's page, id, text and status, and one of every table and of the role,
  paragraph, table and flags of every line.

Chunking rules 3 (0.6.1) cite Markdown lines as one range, `line 5` or `lines 7–9`, where 0.4.1 gave
`lines 5–5` and `lines 7–7–lines 9–9`, so the cites in the metadata of Markdown documents, and the text of the
summary of a Markdown table, which names the table's range of lines, differ from 0.4.1's in that alone.

PDF reading 3 (0.7.0) finds other headings, joins the paragraphs of a PDF otherwise and leaves its running headers
out, so its chunks and metadata are new, and only its lines are compared. They are read with `drop_furniture` off,
since a line that is left out has a status of its own: all are as 0.4.1 read them, but for the marks of footnotes,
which are now read as such. A document in another format is compared whole.

The sets are the demo folder, the generated chunking set, the gates fixtures and the names tuning set: every
document the reference sets hold except the held-out ones (`references/chunking/public`,
`references/names/heldout-*`), which are not read here.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from ragnaroq import Config
from ragnaroq.export.chunks import to_chunks
from ragnaroq.readers import ReaderRefused, detect, read_bytes
from ragnaroq.semantic.describe import describe

ROOT = Path(__file__).parent.parent
SETS = {
    "demo": ROOT / "references" / "demo",
    "generated": ROOT / "references" / "chunking" / "generated",
    "gates": ROOT / "tests" / "fixtures" / "gates",
    "names-tuning": ROOT / "references" / "names" / "tuning",
}
GOLDEN = ROOT / "tests" / "golden" / "chunks-0.4.1.json"
TUNING = "names-tuning/real"
SHARED = f"{TUNING}/cuad-sponsorship-11.pdf"  # the one document to which 0.4.1 gave two chunks with one id
# What 0.4.2 changed in the PDFs, as its changelog and upgrade notes say (`test_release.py`). It was counted with
# 0.4.2's reading of them; 0.7.0 reads them otherwise.
#
# The documents whose definitions 0.4.1 ran on past their own sentence, with the definition chunk ids that are
# gone and that are new. In SHARED "Intellectual Property Rights" ran on through 2.4 and 2.5 and was cut in two,
# and its second piece was "Newegg Marks" exactly: seven chunks under six ids go, five come, and "Intellectual
# Property Rights" keeps its id and text, now whole (2.3 alone). "Commercial Rights" held 2.2 and "Venue" the
# "3." after it.
MOVED = {
    f"{TUNING}/cuad-ip-11.pdf": (1, 1),  # "Patents" held the next clause's number, "2"
    f"{TUNING}/cuad-reseller-11.pdf": (7, 7),  # seven definitions each held the next number, "1.2." ...
    SHARED: (6, 5),
}
# The same documents, and how many of their definitions are shorter in `metadata.json`.
SHORTER = {
    f"{TUNING}/cuad-ip-11.pdf": 1,
    f"{TUNING}/cuad-reseller-11.pdf": 7,
    SHARED: 6,
}
# The PDFs that the PDF reading version 2 reads otherwise: pdfplumber found ruled boxes of one column on their
# pages (SEC EDGAR's page background and rules), which 0.4.1 read as tables and 0.4.2 reads as text. Their
# lines keep their ids and text; every chunk that is not a definition may change.
READ_AGAIN = {f"{TUNING}/cuad-supply-11.pdf"}
# The PDFs with footnotes: 0.4.1 read the mark of one as a digit of the text ("fuel.1"), 0.7.0 as "fuel.¹".
MARKED = {
    f"{TUNING}/irs-n-26-01.pdf",
    f"{TUNING}/irs-rp-25-06.pdf",
    f"{TUNING}/irs-rp-25-08.pdf",
    f"{TUNING}/irs-rp-25-09.pdf",
}
# The contracts with two places to sign or two addresses side by side, which 0.4.1 read straight across, line by
# line ("Name: Mitesh Patel Name: Judson Hannigan"), and 0.7.0 one after the other.
SIDE_BY_SIDE = {
    f"{TUNING}/cuad-{name}-11.pdf"
    for name in (
        "agency-agreements",
        "co-branding",
        "development",
        "distributor",
        "hosting",
        "license-agreements",
        "outsourcing",
        "sponsorship",
    )
}
# The Markdown documents whose metadata holds a cite of one line or of a run of blocks, which chunking rules 3
# give as one range ("line 1", where 0.4.1 gave "lines 1–1"), and of them the one with a table, whose summary
# chunk names the table's range of lines so in its `text` and `embedding_text` (rules 3; not a PDF's).
RECITED_METADATA = {
    "demo/readme.md",
    "gates/faq.md",
    "gates/notice.md",
    "generated/essay.md",
    "generated/manual.md",
    "names-tuning/generated/circular-clinics.md",
    "names-tuning/generated/guidance-filing.md",
    "names-tuning/generated/licence-brandt.md",
    "names-tuning/generated/mou-port.md",
    "names-tuning/generated/notice-opening-hours.md",
}
RECITED_CHUNKS = {"demo/readme.md"}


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


def reading(document) -> dict:
    """A document's reading as the golden records it: its lines, and what of them is a table."""
    lines = [[page.number, line.id, line.text, line.status] for page in document.pages for line in page.lines]
    tables = [
        [table.id, table.page, table.rows, table.columns] for page in document.pages for table in page.tables
    ]
    members = [
        [line.id, line.role, line.paragraph, line.table_id, sorted(flag.rule for flag in line.flags)]
        for page in document.pages
        for line in page.lines
    ]
    return {
        "lines": _digest(json.dumps(lines, ensure_ascii=False)),
        "tables": _digest(json.dumps([tables, members])),
    }


def summaries() -> dict[str, dict]:
    """Every document of the sets, read with no OCR engine, cut with the default sizes and described."""
    config = Config(drop_furniture=False)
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
            found[f"{name}/{relative.as_posix()}"] = {
                **summary(to_chunks(document, config, path=relative.as_posix())),
                "metadata": described(document, relative.as_posix()),
                "reading": reading(document),
            }
    return found


@pytest.fixture(scope="module")
def pairs() -> list[tuple[str, dict, dict]]:
    before = json.loads(GOLDEN.read_text(encoding="utf8"))["documents"]
    now = summaries()
    assert now.keys() == before.keys()
    assert len(now) >= 70
    return [(label, before[label], now[label]) for label in sorted(now)]


@pytest.fixture
def others(pairs) -> list[tuple[str, dict, dict]]:
    """The documents that are no PDFs."""
    return [pair for pair in pairs if not pair[0].endswith(".pdf")]


def test_every_line_is_as_0_4_1_read_it_but_for_footnotes_and_blocks_side_by_side(pairs):
    differ = {label for label, before, now in pairs if now["reading"]["lines"] != before["reading"]["lines"]}
    assert differ == MARKED | SIDE_BY_SIDE
    assert sum(label.endswith(".pdf") for label, _, _ in pairs) >= 27


def test_the_tables_and_roles_of_other_formats_are_as_in_0_4_1(others):
    for label, before, now in others:
        assert now["reading"]["tables"] == before["reading"]["tables"], label


def test_every_chunk_that_is_not_a_definition_is_as_0_4_1_cut_it(others):
    # the same ids, in the same order, with the same text to show and to embed, but in the Markdown document
    # whose table summary names its range of lines as one range
    differ = {label for label, before, now in others if now["others"] != before["others"]}
    assert differ == RECITED_CHUNKS <= RECITED_METADATA


def test_every_definition_chunk_is_as_0_4_1_cut_it(others):
    for label, before, now in others:
        assert now["definitions"] == before["definitions"], label


def test_no_two_definition_chunks_share_an_id(pairs):
    for label, _, now in pairs:
        assert len({i for i, _ in now["definitions"]}) == len(now["definitions"]), label


def test_the_metadata_of_other_formats_is_as_in_0_4_1(others):
    assert all(label.endswith(".md") for label in RECITED_METADATA)
    differ = set()
    for label, before, now in others:
        assert now["metadata"]["definitions"] == before["metadata"]["definitions"], label
        # a Markdown cite of one line is now `line N`
        if now["metadata"]["others"] != before["metadata"]["others"]:
            differ.add(label)
    assert differ == RECITED_METADATA


def test_0_4_1_gave_one_document_two_chunks_with_one_id():
    before = json.loads(GOLDEN.read_text(encoding="utf8"))["documents"]
    shared = {
        label
        for label, found in before.items()
        if len({i for i, _ in found["definitions"]}) < len(found["definitions"])
    }
    assert shared == {SHARED}


if (
    __name__ == "__main__"
):  # made under the 0.4.1 code: PYTHONPATH=<a worktree of v0.4.1>/src python <this file>
    import ragnaroq

    made = {
        "made_by": f"ragnaroq {ragnaroq.__version__} (commit 5cc21b4), default Config, no OCR",
        "documents": summaries(),
    }
    GOLDEN.write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    print(f"{len(made['documents'])} documents written to {GOLDEN} by {ragnaroq.__file__}", file=sys.stderr)
