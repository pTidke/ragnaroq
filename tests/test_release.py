"""Release 0.4.2: the version, and the documents that describe the release, checked against the code and
the stored reports they quote. The changelog keeps the 0.4.1 and 0.4.0 entries, and their tests stay below."""

import json
import math
import re
import tomllib
import typing
from pathlib import Path

import pytest
import test_chunking_v2
import test_names
import test_names_stage

import ragnaroq
from ragnaroq import native
from ragnaroq.cli import main
from ragnaroq.config import NamesSettings
from ragnaroq.export.chunks import LIST_KEYS, METADATA_KEYS, NAME_KEYS
from ragnaroq.folder import MANIFEST_VERSION, READABLE_MANIFESTS
from ragnaroq.model import SCHEMA_VERSION, Document
from ragnaroq.nameeval import load_labels
from ragnaroq.readers import READING_VERSIONS
from ragnaroq.semantic import namer, names, overrides, places, rules, stage
from ragnaroq.semantic.model import METADATA_VERSION, PlaceKind
from ragnaroq.serve import embed, fusion
from ragnaroq.serve import search as serve_search

VERSION = "0.4.2"
NAMES_RELEASE = "0.4.1"  # the release of the names stage, whose changelog entry is kept as history
ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
# Every user doc, keyed by file name, so the guards on application names, rulings and links cover them all.
DOCS = {path.name: path.read_text(encoding="utf8") for path in sorted((ROOT / "docs").glob("*.md"))}
RESULTS = ROOT / "references" / "results"
GENERATED = (RESULTS / "2026-11-27-chunking-generated.md").read_text(encoding="utf8")
PUBLIC = (RESULTS / "2026-11-27-chunking-public.md").read_text(encoding="utf8")
PDF_TABLES = (RESULTS / "2026-12-03-pdf-tables.md").read_text(encoding="utf8")
# The three names reports the 0.4.1 documents quote: the held-out sets, each scored once, and the tuning set
# at the rules held-out set B was scored at.
NAMES_REPORTS = {
    "heldout-a": "2026-11-30-names-heldout-a.md",
    "heldout-b": "2026-12-03-names-heldout-b.md",
    "tuning": "2026-12-03-names-tuning.md",
}
# The tuning set at the rules of 0.4.2 (its reading of PDFs and its two definition guards), which the 0.4.2
# entry quotes. It is kept apart from the three above, whose numbers the 0.4.1 entry quotes.
TUNING_0_4_2 = "tuning-0.4.2"
NAMES_REPORT_FILES = {**NAMES_REPORTS, TUNING_0_4_2: "2026-12-04-names-tuning.md"}


def entry(version: str) -> str:
    """The text of one changelog entry."""
    found = re.search(rf"^## {re.escape(version)} .*?(?=^## |\Z)", CHANGELOG, re.S | re.M)
    assert found, version
    return found.group()


def section(text: str, title: str) -> str:
    found = re.search(rf"^### {re.escape(title)}\n(.*?)(?=^### |\Z)", text, re.S | re.M)
    assert found, title
    return found.group(1)


def flat(text: str) -> str:
    return " ".join(text.split())


# --- the version ---------------------------------------------------------------------------------------------


def test_the_version_is_0_4_2_everywhere_it_is_pinned():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["version"] == VERSION
    assert ragnaroq.__version__ == VERSION
    # the formats: document.json, the chunks (stamped with SCHEMA_VERSION), the metadata and the manifest
    assert SCHEMA_VERSION == METADATA_VERSION == MANIFEST_VERSION == VERSION
    # a 0.4.1 or 0.4.0 index is upgraded, not read again from scratch
    assert READABLE_MANIFESTS == ("0.3.0", "0.4.0", NAMES_RELEASE, VERSION)
    # the two keys that decide what the upgrade does again: every file is cut again, every PDF read again
    assert rules.CHUNKING_VERSION == "2"
    assert READING_VERSIONS["pdf"] == "2"


def test_no_document_or_version_names_a_release_after_0_4_2():
    texts = {"README.md": README, "CHANGELOG.md": CHANGELOG, **DOCS}
    for name, text in texts.items():
        assert "0.4.3" not in text, name


def test_a_0_4_0_document_still_loads_and_is_restamped():
    field = Document.model_fields["schema_version"]
    assert typing.get_args(field.annotation) == ("0.1.0", "0.2.0", "0.3.0", "0.4.0", NAMES_RELEASE, VERSION)
    assert field.description == (
        f'The contract version. A stored "0.1.0" to "{NAMES_RELEASE}" document loads, and is restamped '
        f'"{VERSION}".'
    )
    stored = json.loads(
        (ROOT / "tests" / "fixtures" / "index_0_4" / "state" / "files")
        .joinpath("6ed40384-6cdc-53c3-85be-e31563448005", "document.json")
        .read_text(encoding="utf8")
    )
    assert stored["schema_version"] == "0.4.0"
    assert Document.model_validate(stored).schema_version == VERSION


def test_the_notice_credits_the_third_party_data_and_ships_with_the_licence():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["license"] == "Apache-2.0"
    assert project["license-files"] == ["LICENSE", "NOTICE"]
    notice = " ".join((ROOT / "NOTICE").read_text(encoding="utf8").split())
    credit = (ROOT / "references" / "names" / "README.md").read_text(encoding="utf8")  # the names record
    for phrase in (
        "CUAD",
        "The Atticus Project",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0/",
    ):
        assert phrase in notice and phrase in credit, phrase
    assert "public domain" in notice


def test_the_command_line_says_the_version(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == VERSION


@pytest.mark.parametrize(
    ("flags", "name"), [([], "document.schema.json"), (["--metadata"], "metadata.schema.json")]
)
def test_the_schema_files_are_in_step_with_the_models(capsys, flags, name):
    assert main(["schema", *flags]) == 0
    stored = (ROOT / "schemas" / name).read_text(encoding="utf8")
    assert json.loads(capsys.readouterr().out) == json.loads(stored)
    assert json.loads(stored)["properties"]["schema_version"]["default"] == VERSION


# --- the changelog and the README: the 0.4.2 entry ----------------------------------------------------------

# What 0.4.1 read, described and cut from the documents of the reference sets that are not held out, and what
# 0.4.2 moved (tests/test_chunking_v2.py): the definition chunk ids removed and added, the definitions that are
# shorter, and the PDFs read otherwise.
CHUNKS_0_4_1 = json.loads((ROOT / "tests" / "golden" / "chunks-0.4.1.json").read_text(encoding="utf8"))
MOVED, SHORTER, READ_AGAIN = test_chunking_v2.MOVED, test_chunking_v2.SHORTER, test_chunking_v2.READ_AGAIN
SINCE_0_4_1 = tuple(map(sum, zip(*MOVED.values(), strict=True)))
# The chunks of the one PDF read otherwise, removed and added (measured on the upgrade; its chunks are digested
# in the golden, not counted).
READ_OTHERWISE = (22, 14)
_NUMBERS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 12: "twelve"}


def test_the_changelog_of_0_4_2_says_what_was_fixed():
    fixed = flat(section(entry(VERSION), "Fixed"))
    for phrase in (
        # unique chunk ids
        "No two chunks of a document share an id** (a known limit of 0.4.0 and 0.4.1)",
        "A definition chunk now stops before the sentence in which the paragraph's next definition begins",
        "Definitions that begin in one sentence are one chunk, or one set of pieces",
        '"Intellectual Property Rights" is now one chunk, 2.3 alone, not two pieces from 2.3 to 2.5',
        # a definition's own sentence
        "A definition's text stops at the end of its own sentence.",
        "a clause number (`developed. 2.4`, `homes. 1.2.`)",
        "unless the stop follows an abbreviation or an initial",
        "A semicolon still does not end a definition",
        "the `line_ids` of its entry in the folder's `glossary`",
        '"Commercial Rights" (2.1) no longer holds 2.2',
        "is still not read as a definition, by choice",
        "Finding definitions is linear in a paragraph's length",
        # one [confirm] entry for each file
        "A file with two proposals is confirmed with one entry** (a known limit of 0.4.1)",
        "The folder's `.ragnaroq/metadata.json` gains `confirm`",
        "A path that `[confirm]` or `[reject]` holds twice now stops the run with a message that names both "
        "lines and says to merge them",
        'when it is written under a `[confirm]` or `[reject]` header or in a `[confirm."path"]` table',
        "and other TOML errors, keep TOML's message",
        "A path with a dot that is not quoted (`notes.md = ...`) and is written twice gets the hint to quote it",
        "and so is `NAMES_VERSION`",
        # PDF tables
        "A page of prose in a PDF is no longer read as a table.",
        "A ruled region is now a table only when it sets text in columns",
        f"at least half of the text is in cells of {native.SENTENCE_WORDS} words or more",
        "Kept tables are numbered without gaps",
        "`cuad-supply-11.pdf` of the names tuning set had 95 of its 132 lines in seven one-column tables",
    ):
        assert phrase in fixed, phrase


def test_the_changelog_of_0_4_2_says_what_changed():
    changed = flat(section(entry(VERSION), "Changed"))
    for phrase in (
        f"`CHUNKING_VERSION` is `{rules.CHUNKING_VERSION}`.** It is part of every file's chunking key",
        f'The PDF reading is version {READING_VERSIONS["pdf"]}** (`READING_VERSIONS["pdf"]`)',
        "reads every PDF again, once, whether or not its ruled boxes change",
        "that run cross-checks every text-layer PDF page again",
        "No other format is read again",
        f"Format versions are `{VERSION}`",
        "the folder's `metadata.json` gains `confirm`",
        f"A 0.1 to {NAMES_RELEASE} `document.json` still loads and is restamped `{VERSION}`",
        f"A {NAMES_RELEASE} or 0.4.0 index is upgraded in place",
        '"Upgrading from 0.4.1"',
        "every file is in `changed`",
        "the old one is in `chunks_removed` and the new one in `chunks_added`",
        "Every other chunk keeps its id and is in `chunks_changed`",
        "unless its file is a PDF that the new reading reads otherwise",
        "On the upgrade, the names model is asked again for every PDF,** when the names stage is on",
        "A file's names key holds its reading key",
        "no longer keeps one chunk for each id",
        f"every document's `metadata.json` is stamped `{VERSION}`",
        "`chunking/marks.py`",
    ):
        assert phrase in changed, phrase


def test_the_changelog_measured_of_0_4_2_copies_the_golden_and_the_upgrade():
    measured = flat(section(entry(VERSION), "Measured"))
    documents = CHUNKS_0_4_1["documents"]
    moved = set(MOVED) | READ_AGAIN
    assert set(SHORTER) == set(MOVED) and len(READ_AGAIN) == 1
    assert all(label.startswith(f"{test_chunking_v2.TUNING}/") for label in moved)
    assert f"the names tuning set, {len(documents)} documents) was read, described and cut" in measured
    assert f"{len(documents) - len(moved)} documents give the same metadata and the same chunks" in measured
    assert f"{_NUMBERS[len(moved)].capitalize()} of the names tuning set change" in measured
    assert "`tests/golden/chunks-0.4.1.json`" in measured and "`tests/test_chunking_v2.py`" in measured

    def counts(name: str) -> tuple[int, int, int, int]:
        label = f"{test_chunking_v2.TUNING}/{name}"
        return SHORTER[label], len(documents[label]["metadata"]["definitions"]), *MOVED[label]

    shorter, of, removed, added = counts("cuad-sponsorship-11.pdf")
    old = [i for i, _ in documents[test_chunking_v2.SHARED]["definitions"]]
    assert len(old) - len(set(old)) == 1  # the one id that two 0.4.1 chunks shared, and that is gone
    assert (
        f"In `cuad-sponsorship-11.pdf` {shorter} of {of} definitions are shorter. 0.4.1 made 59 chunks under 58 "
        f"ids, and 0.4.2 makes 57 under 57: {_NUMBERS[removed + 1]} definition chunks under {_NUMBERS[removed]} ids "
        f"go and {_NUMBERS[added]} come" in measured
    )
    assert 58 - removed + added == 57 and 59 - (removed + 1) + added == 57
    shorter, of, removed, added = counts("cuad-reseller-11.pdf")
    assert removed == added == shorter
    assert (
        f"In `cuad-reseller-11.pdf` {shorter} of {of} definitions lose the number of the next clause (`1.2.`), "
        f"and so do their {added} chunks, which get new ids" in measured
    )
    shorter, of, removed, added = counts("cuad-ip-11.pdf")
    assert f"{shorter} definition of {of} and {added} chunk" in measured
    (supply,) = READ_AGAIN
    assert not documents[supply]["definitions"]
    assert (
        f"`{supply.rsplit('/', 1)[1]}` is read otherwise: its seven tables are text. Every line keeps its id and "
        f"text, and its {READ_OTHERWISE[0]} chunks (7 table chunks, 7 table summaries and 8 text chunks) are now "
        f"{READ_OTHERWISE[1]} text chunks, all with new ids" in measured
    )
    # the upgraded folder holds all four documents that moved, so it lists what moved in them and no more
    upgrade = measured[measured.index("**The upgrade.**") : measured.index("**PDF tables.**")]
    assert all(f"`{label.rsplit('/', 1)[1]}`" in upgrade for label in moved)
    removed, added = SINCE_0_4_1
    assert (
        f"6 files in `changed`, {added + READ_OTHERWISE[1]} chunks in `chunks_added` and "
        f"{removed + READ_OTHERWISE[0]} in `chunks_removed`" in upgrade
    )
    assert f"In `metadata.json`, {sum(SHORTER.values())} definitions have a shorter `text`" in upgrade
    assert f"and so do the `line_ids` of their {sum(SHORTER.values())} `glossary` entries" in upgrade
    assert "reads the four PDFs again and neither other file" in upgrade
    assert "Three of the PDFs read again give the same `document.json` but for its stamps" in upgrade
    # the names bullet is checked against its report and the names record below
    assert "- **Names.**" in section(entry(VERSION), "Measured")


def _pdf_tables_row(label: str) -> tuple[str, str]:
    """A row of the CUAD table of the PDF tables report: before and after."""
    row = next(line for line in PDF_TABLES.splitlines() if line.startswith(f"| {label} |"))
    before, after = (cell.strip() for cell in row.strip("|").split("|")[1:])
    return before, after


def test_the_changelog_measured_of_0_4_2_copies_the_pdf_tables_report_and_the_generated_report():
    measured = flat(section(entry(VERSION), "Measured"))
    tables = measured[measured.index("**PDF tables.**") : measured.index("**Retrieval.**")]
    contracts = int(re.search(r"^## CUAD contracts \((\d+)\)$", PDF_TABLES, re.M).group(1))
    assert (
        f"{contracts} CUAD contracts" in tables and "`references/results/2026-12-03-pdf-tables.md`" in tables
    )
    lines_before, lines_after = _pdf_tables_row("Non-empty lines")
    assert lines_before == lines_after
    before, after = _pdf_tables_row("Table lines")
    share = before.replace(" (", f" of {lines_before} (")
    assert f"table lines fell from {share} to {after}" in tables
    over = [
        cells.split(" / ")[1]
        for cells in _pdf_tables_row("Contracts with table lines over 90% / 50% / 20% / any")
    ]
    assert f"contracts with more than half their lines in tables from {over[0]} to {over[1]}" in tables
    before, after = _pdf_tables_row("Tables")
    assert f"tables from {before} to {after}" in tables
    before, after = _pdf_tables_row("Contracts that need review")
    assert f"contracts that need review from {before} to {after}" in tables
    ok, back = re.search(
        r"(\d+) contracts went from review to ok and (\d+) from ok to review", PDF_TABLES
    ).groups()
    assert back == "0" and f"{ok} went from review to ok and none the other way" in tables
    real = PDF_TABLES.split("\n## Documents with real tables\n")[1].split("\n## ")[0]
    irs = r"\| `(?:f1040|fw4|p\d+)`"  # the five irs.gov PDFs; the other rows are CUAD contracts
    kept = [line for line in real.splitlines() if line.startswith("| `") and not re.match(irs, line)]
    assert f"Every table with text side by side in {_NUMBERS[len(kept)]} contracts" in tables
    forms = {}
    for line in PDF_TABLES.splitlines():
        form = re.match(r"\| `(f1040|fw4)`", line)
        if form:
            forms.setdefault(form.group(1), [cell.strip() for cell in line.split("|")[3:6]])
    share, again, (before, after) = forms["fw4"][0], forms["fw4"][1], forms["fw4"][2].split(" → ")
    assert share == again and before == after and "Form W-4 is unchanged" in tables
    share, again, (before, after) = forms["f1040"][0], forms["f1040"][1], forms["f1040"][2].split(" → ")
    assert share == again and before != after
    assert f"Form 1040 keeps its table lines ({share}) but its {before} tables become {after}" in tables
    # the report gives the counts only: the boxes that go took no table line with them, as the share holds
    gone = _NUMBERS.get(int(before) - int(after), str(int(before) - int(after)))
    assert f"as {gone} boxes go that took none of its table lines with them" in tables
    assert "one-column boxes that hold none of its lines" not in tables
    assert "Form 1040 and Form W-4 are unchanged" not in tables
    names_before = _pdf_tables_row("Names only on table lines")[0]
    count, held = re.match(r"(\d+) \((\d+) contracts\)", names_before).groups()
    assert f"{count} in {held} contracts stood only on table lines" in tables
    assert _pdf_tables_row("Names only on table lines")[1] == "0 (0 contracts)" and "none do now" in tables
    top1, top3, top10, mrr, _, chunks = numbers_of(GENERATED)["0.4"]
    for phrase in (
        f"{top1} in the top 1, {top3} in the top 3, {top10} in the top 10, MRR {mrr}, {chunks} chunks",
        f"the same `chunking.md` and `chunking.json` as {NAMES_RELEASE}, byte for byte",
        "The held-out public set was not scored again",
    ):
        assert phrase in measured, phrase


def test_the_changelog_known_limits_of_0_4_2_are_all_there():
    limits = flat(section(entry(VERSION), "Known limits"))
    for phrase in (
        "A definition still runs on where the finder reads no sentence end",
        "A full stop after an abbreviation before a capital still ends a definition",
        "A plain `Term means …` after a clause number inside a paragraph is not found",
        "Definitions that begin in one sentence share every piece",
        "A file's `confirm` entry holds every proposal of the file, and nothing else",
        "What counts as a PDF table.",
        "The upgrade reads every PDF again,** even one whose ruled boxes are read as before",
        "it asks the model again for each PDF",
        "An interrupted upgrade reads the PDFs again.",
        f"every other limit of the {NAMES_RELEASE} entry below still holds, but two that this release fixes: two "
        "chunks can no longer share an id, and a file's names are pasted under `[confirm]` as one entry",
    ):
        assert phrase in limits, phrase
    # the two limits of 0.4.1 that this release closes stay in its entry, kept as history
    kept = flat(section(entry(NAMES_RELEASE), "Known limits"))
    assert "Two chunks can share an id," in kept
    assert "Each proposal's line for `[confirm]` is a whole entry for its file." in kept


# a chunk of a PDF read otherwise that gets a new id: one whose lines changed, and a table summary whose table
# moved, as a summary's id is made from its table's number (chunking/additions.py, `what_key`)
_MOVED_SUMMARY = (
    "in a PDF whose ruled boxes are now read as text, a chunk whose lines changed (every chunk, for a PDF read "
    "wholly as tables) and the summary chunk of a table whose number on its page changed",
    "as a summary's id is made from its table's number on the page (`p1-t2`) and the tables kept are numbered "
    "without gaps",
)


def test_every_upgrade_doc_says_a_summary_whose_table_moved_changes_its_id():
    for text in (README, CHANGELOG, *DOCS.values(), NAMES_RECORD):
        assert "when the lines it holds changed" not in flat(text)
    intro = flat(entry(VERSION).split("\n### ")[0])
    assert (
        "Only a definition chunk whose cut changed gets a new id, and, in a PDF whose ruled boxes are now read "
        "as text, a chunk whose lines changed and the summary of a table whose number on its page changed, "
        "which can take the id another table's summary had." in intro
    )
    changed = flat(section(entry(VERSION), "Changed"))
    for phrase in (
        *_MOVED_SUMMARY,
        "Such a summary can take the id that another summary of its page had, of a box now read as text or of a "
        "table that moved too; that id is then in `chunks_changed`, with the new summary's `text` and "
        "`embedding_text`",
        "A store deletes `chunks_removed`, embeds `chunks_added`, and sets the payload of `chunks_changed` and "
        "keeps its vectors, except for a chunk of such a PDF whose `embedding_text` changed, which it embeds "
        "again",
    ):
        assert phrase in changed, phrase
    from_0_4_0 = flat(README.split("### Upgrading from 0.4.0")[1].split("\n### ")[0])
    assert (
        "and, in a PDF whose ruled boxes are now read as text, a chunk whose lines changed and the summary chunk "
        "of a table whose number on its page changed, has a new id, in `chunks_removed` and `chunks_added`, as "
        "from 0.4.1, and such a summary can take the id another summary of its page had, which is then in "
        "`chunks_changed`" in from_0_4_0
    )
    guide = flat(DOCS["vector-databases.md"])
    for phrase in (
        *_MOVED_SUMMARY,
        "Such a summary can take the id that another summary of its page had; that id is then in "
        "`chunks_changed`, with the new summary's `text` and `embedding_text`",
        "embed it again only when it is such a PDF's chunk whose `embedding_text` changed",
        "(for a table's summary chunk, its table's id, as `p1-t2`: the table's number on its page)",
        "So has a table's summary chunk when a new reading finds another number of tables before its table on "
        "the page",
        "and a table's summary can take the id another table's summary had",
    ):
        assert phrase in guide, phrase
    assert "(for a table's summary chunk, its table's id, as `p1-t2`)" in _row(README, "`id`")
    # the code the docs describe: a summary's id is made from its table's id
    source = (ROOT / "src" / "ragnaroq" / "chunking" / "additions.py").read_text(encoding="utf8")
    assert 'what_prefix="summary:",\n                what_key=para.table.id,' in source


def test_the_readme_says_how_to_upgrade_from_0_4_1():
    assert "### Upgrading from 0.4.2" not in README
    assert (
        README.index("### Upgrading from 0.4.1")
        < README.index("### Upgrading from 0.4.0")
        < README.index("### Upgrading from 0.3")
    )
    block = flat(README.split("### Upgrading from 0.4.1")[1].split("\n### ")[0])
    for phrase in (
        f"the manifest becomes `{VERSION}`",
        "Every PDF is read again, once, because what counts as a PDF table changed",
        f"the PDF reading is version {READING_VERSIONS['pdf']}",
        "No other file is read again",
        f"The chunking rules are version {rules.CHUNKING_VERSION}",
        "every file is in `changed`",
        "the names model is asked again for each PDF, once",
        "Every other file keeps the answer in its `names.json`",
        "its names are made again from that answer, with no file read, because the rules that back a name changed "
        f"(`BACKING_VERSION` is `{stage.BACKING_VERSION}`)",
        "becomes a proposal",
        "the first later run with it asks for the PDFs and names every other file again from its kept answer",
        f"Every chunk is stamped `{VERSION}` and listed once",
        "the old id is in `chunks_removed` and the new chunk in `chunks_added`",
        "Every other chunk keeps its id and is in `chunks_changed`",
        f"Of the {len(CHUNKS_0_4_1['documents'])} documents of the reference sets that are not held out, "
        f"{_NUMBERS[len(MOVED)]} have such definitions, with {SINCE_0_4_1[0]} ids removed and {SINCE_0_4_1[1]} "
        f"added, and {_NUMBERS[len(READ_AGAIN)]} PDF is read otherwise, with its {READ_OTHERWISE[0]} ids removed "
        f"and {READ_OTHERWISE[1]} added",
        f"the manifest stays `{NAMES_RELEASE}` until a run ends",
        "the next run reads the PDFs again and lists every chunk again",
        f"Every document's `metadata.json`, and the folder's, is made again and stamped `{VERSION}`",
        "The folder's file gains `confirm` ([What the stage writes](#what-the-stage-writes))",
        "unless its file is a PDF that the new reading reads otherwise",
        "picks none here",
        "that section gives the lines to use on this upgrade instead",
        "A path that `[confirm]` or `[reject]` holds twice still stops the run, now with a message that names "
        "both lines",
        'when the path is written under its `[confirm]` or `[reject]` header or in a `[confirm."path"]` table; '
        "written another way, it keeps TOML's message",
        "only the new chunks, and the chunks of such a PDF whose `embedding_text` changed, need embedding",
        *_MOVED_SUMMARY,
        "Such a summary can take the id that another summary of its page had; that id is then in "
        "`chunks_changed`, with the new summary's `text` and `embedding_text`",
    ):
        assert phrase in block, phrase
    assert (
        'The same path twice under the `[confirm]` or `[reject]` header, or in a `[confirm."path"]` table, stops '
        "the run with a message that names both lines"
    ) in flat(README)
    writes = flat(README.split("\n### What the stage writes\n")[1].split("\n### ")[0])
    assert "the model and the version of what the model reads (`NAMES_VERSION`)" in writes
    assert "The rules that back a name have their own version (`BACKING_VERSION`)" in writes
    assert "the version of the rules" not in writes
    guide = DOCS["vector-databases.md"]
    assert "(../README.md#upgrading-from-041)" in guide
    assert f"# the first run of {VERSION} on a {NAMES_RELEASE} or 0.4.0 folder only" in guide
    assert (
        'if by_id[i]["metadata"]["file_type"] != "pdf" or by_id[i]["embedding_text"] == embedded.get(i)'
        in guide
    )


def test_the_docs_say_where_a_definition_ends():
    for text in (README, DOCS["chunking.md"]):
        flat_text = flat(text)
        assert "a semicolon does not" in flat_text
        assert "`developed. 2.4`" in flat_text


def test_the_docs_say_what_counts_as_a_pdf_table():
    decides = flat(README.split("\n## How it decides\n")[1].split("\n## ")[0])
    assert "A ruled region of a PDF page is a table only when it sets text in columns" in decides
    assert f"at least half of the text is in cells of {native.SENTENCE_WORDS} words or more" in decides
    before, after = (cell.split(" (")[1].rstrip(")") for cell in _pdf_tables_row("Table lines"))
    assert f"table lines fell from {before} of all lines to {after}" in decides
    assert "A ruled box on a PDF page is a table only when it sets text in columns (0.4.2)" in flat(
        DOCS["chunking.md"]
    )


def test_no_document_says_two_chunks_can_share_an_id_any_more():
    assert "Two chunks can share an id" not in README
    guide = DOCS["vector-databases.md"]
    assert '{chunk["id"]: chunk for chunk in chunks}.values()' not in guide
    assert "No two chunks of a file share an id" in guide
    assert "Two chunks can share an id" in entry(NAMES_RELEASE)  # the 0.4.1 entry is kept as history


# --- the 0.4.2 entry: the names measured again, and the two definition guards -------------------------------


def test_no_document_or_report_holds_a_placeholder():
    # a number left to be measured is held by an upper-case placeholder; none may reach a release
    texts = {"README.md": README, "CHANGELOG.md": CHANGELOG, **DOCS}
    for path in (
        ROOT / "references" / "README.md",
        ROOT / "references" / "names" / "README.md",
        *sorted(RESULTS.glob("*.md")),
    ):
        texts[str(path.relative_to(ROOT))] = path.read_text(encoding="utf8")
    for name, text in texts.items():
        assert "PLACEHOLDER" not in text, name


def _names_measured() -> str:
    """The names bullet of the 0.4.2 entry's Measured, with the bullets under it, on one line."""
    held = [
        bullet
        for bullet in _bullets(section(entry(VERSION), "Measured"))
        if bullet.startswith("- **Names.**")
    ]
    assert len(held) == 1
    return held[0]


def _cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip("|").split("|")][1:]


def test_the_changelog_measured_of_0_4_2_copies_the_names_report():
    new, old = names_report(TUNING_0_4_2), names_report("tuning")
    bullet = _names_measured()
    cited = f"`references/results/{new['file']}`"
    issuer, parties, seconds = new["issuer"], new["parties"], new["seconds"]
    assert (
        f"The tuning set (commit {new['commit']}; {cited}): issuer {_score(issuer)}, proposals "
        f"{issuer['proposals_right']} right and {issuer['proposals_wrong']} wrong; parties {_score(parties)}, "
        f"proposals {parties['proposals_right']} right and {parties['proposals_wrong']} wrong; {new['dropped']} names "
        f"dropped as not in the text; seconds, for {seconds['asked']} documents: median {seconds['median']}, 95th "
        f"percentile {seconds['p95']}, maximum {seconds['max']}." in bullet
    )
    # "All as at 0.4.1 but one party proposal": the two reports agree on everything else they count
    for role in ("issuer", "parties"):
        for key in ("right", "wrong", "labelled", "covered", "proposals_wrong"):
            assert new[role][key] == old[role][key], (role, key)
    assert new["issuer"]["proposals_right"] == old["issuer"]["proposals_right"]
    assert old["parties"]["proposals_right"] - new["parties"]["proposals_right"] == 1
    assert (new["dropped"], seconds["asked"]) == (old["dropped"], old["seconds"]["asked"])
    assert f"All as at {NAMES_RELEASE} but one party proposal: `cuad-supply-11.pdf`" in bullet
    # one document's model input changed (cuad-supply-11.pdf, read as text now); the seconds of 0.4.1 beside
    before = old["seconds"]
    assert (
        f"{seconds['asked'] - 1} of the {seconds['asked']} documents asked read the same input as at "
        f"{NAMES_RELEASE}, where the median was {before['median']} seconds (95th percentile {before['p95']}, "
        f"maximum {before['max']})" in bullet
    )
    assert "The held-out sets were not scored again." in bullet
    pin = namer.CANDIDATES[namer.DEFAULT]
    repo, revision, dtype, recipe = new["model"]
    assert (repo, dtype, recipe) == (pin.repo, pin.dtype, namer.RECIPE) and pin.revision.startswith(revision)
    # the README and docs/evaluating.md give the same report beside the 0.4.1 one
    timing = f"{seconds['median']}, {seconds['p95']}, {seconds['max']} ({seconds['asked']} documents)"
    assert _cells(_row(README, f"Tuning set, at the rules of {VERSION}")) == [
        _score(issuer),
        _score(parties),
        timing,
    ]
    evaluating = DOCS["evaluating.md"]
    row = next(line for line in evaluating.splitlines() if line.startswith("| ") and cited in line)
    assert _cells(row) == [_score(issuer), _score(parties), str(new["dropped"]), timing, cited]
    assert row.startswith(f"| The tuning set, at the rules of {VERSION} |")
    assert (
        f"{issuer['proposals_right']} right and {issuer['proposals_wrong']} wrong for issuer and "
        f"{parties['proposals_right']} right and {parties['proposals_wrong']} wrong for parties at {VERSION}"
        in flat(evaluating)
    )


def names_0_4_2() -> dict:
    """The rows of the measured table in the names record's 0.4.2 section, each role as its cell."""
    part = NAMES_RECORD.split("\n### 0.4.2: ")[1].split("\n## ")[0]
    rows = re.findall(r"^\| ((?:Tuning|Development) set, [^|]+?) \| ([^|]+?) \| ([^|]+?) \|$", part, re.M)
    return {label: {"issuer": issuer, "parties": parties} for label, issuer, parties in rows}


def test_the_development_set_numbers_of_0_4_2_are_copied_from_the_names_record():
    rows = names_0_4_2()
    new, old = names_report(TUNING_0_4_2), names_report("tuning")
    for label, report in ((f"Tuning set, {NAMES_RELEASE}", old), (f"Tuning set, {VERSION}", new)):
        assert rows[label] == {"issuer": _score(report["issuer"]), "parties": _score(report["parties"])}, (
            label
        )

    def counts(label: str) -> dict:
        return {role: _counts(cell.split(" (")[0]) for role, cell in rows[label].items()}

    before = counts(f"Development set, {NAMES_RELEASE}")
    unguarded = counts(f"Development set, {VERSION} reading without the guards")
    after = counts(f"Development set, {VERSION}")
    # 0.4.1's row is the whole development set of round 6, after its guard
    assert before == development()["halves"]["Whole development set, after the guard"]
    for role in ("issuer", "parties"):
        assert before[role][2] == unguarded[role][2] == after[role][2]  # the same labels
        assert unguarded[role][0] == after[role][0]  # the guards cost no right value
        assert before[role][1] == after[role][1] == 0  # and leave no wrong value
    assert unguarded["issuer"][1] == 0 and unguarded["parties"][1] == 2  # the two wrong values they remove
    for label in rows:
        if label.startswith("Development set"):
            right, _, labelled = counts(label)["parties"]
            assert rows[label]["parties"].endswith(f"({100 * right / labelled:.1f}%)"), label
    bullet = _names_measured()
    assert (
        f"The whole development set, {VERSION}: parties {_dev(*after['parties'])}, issuer "
        f"{_dev(*after['issuer'])}. At {NAMES_RELEASE}: parties {_dev(*before['parties'])}, issuer "
        f"{_dev(*before['issuer'])}." in bullet
    )
    right, wrong, labelled = unguarded["parties"]
    assert (
        f"Before the guards, the {VERSION} reading gave the whole development set parties {right} / {wrong} / "
        f"{labelled}: the {_NUMBERS[wrong]} wrong values of the remarketing agreement under Fixed, 'Lehman "
        "Brothers Inc.' and 'Banc of America Securities LLC'." in bullet
    )
    assert "The guards remove both wrong values, add none and cost no right value" in bullet
    assert "the two together could cost at most 2 right values" in bullet
    record = flat(NAMES_RECORD.split("\n### 0.4.2: ")[1])
    gained = after["parties"][0] - before["parties"][0]
    assert (
        f"The new reading covers {gained} more parties than {NAMES_RELEASE}, and the same issuer." in record
    )
    assert after["issuer"][0] == before["issuer"][0]

    def share(score: tuple[int, int, int]) -> str:
        return f"{100 * score[0] / score[2]:.1f}%"

    assert (
        f"On the development set it covers {share(after['parties'])} of the labelled parties with no wrong value, "
        f"against {share(before['parties'])} at {NAMES_RELEASE}." in flat(_names_section())
    )


def test_the_changelog_of_0_4_2_says_what_the_two_definition_guards_do():
    fixed = flat(section(entry(VERSION), "Fixed"))
    first = "**A role definition whose term names a document backs no party.**"
    second = "**The buyers in an earlier deal back no party.**"
    document, deal = fixed[fixed.index(first) : fixed.index(second)], fixed[fixed.index(second) :]
    # the words of each list, as the code has them
    contract, instruments, last = re.search(
        r"is a contract word \(([a-z, ]+)\) or one of ([a-z, ]+?) and ([a-z]+)\.", document
    ).groups()
    assert set(contract.split(", ")) == names.CONTRACT_WORDS
    assert {*instruments.split(", "), last} == names.INSTRUMENT_WORDS
    readme = flat(_row(README, "`party.definition`"))
    instruments, last = re.search(r"a contract word or one of ([a-z, ]+?) and ([a-z]+) \(", readme).groups()
    assert {*instruments.split(", "), last} == names.INSTRUMENT_WORDS
    record = flat(NAMES_RECORD.split("\n### 0.4.2: ")[1])
    assert (
        set(re.search(r"`CONTRACT_WORDS`: ([a-z, ]+)\)", record).group(1).split(", ")) == names.CONTRACT_WORDS
    )
    listed = re.search(r"one of `INSTRUMENT_WORDS` \(([a-z, ]+)\)", record).group(1)
    assert set(listed.split(", ")) == names.INSTRUMENT_WORDS
    for phrase in (
        "between the Company and Lehman Brothers Inc. (the “Original Remarketing Agreement”)",
        'A document word that only qualifies a role ("Contract Manufacturer") does not count',
        'nor a bracket after "hereinafter"',
        "the name becomes a proposal, as any unbacked name does",
    ):
        assert phrase in document, phrase
    for phrase in (
        "issued and sold to Lehman Brothers Inc. and Banc of America Securities LLC (the “Underwriters”) pursuant "
        "to the Underwriting Agreement, dated December 12, 2001",
        'the bracket is followed directly, a comma allowed, by "pursuant to", then "the", "a" or "an"',
        'the bracket\'s term ends in a plural in "s"',
        'the name is the last of a list of at least two names right after "to"',
        f'with that "to" in the {names._WINDOW} characters before the name',
        'back to the last semicolon or sentence end however far back, holds no "hereby"',
        'holds no "hereby"',
        'A single name after "to" is never refused',
        "This Agreement, dated as of March 1, 2020, is made between Acme Inc. (the “Seller”) and Beta LLC (the "
        "“Buyer”)",
        'an amendment made "pursuant to" an earlier agreement between its own parties are not touched',
    ):
        assert phrase in deal, phrase
    # the quotes are the agreement's own lines, as the tests of the guards hold them
    assert "between the Company and Lehman Brothers Inc. (the “Original Remarketing Agreement”)" in " ".join(
        test_names.REMARKETING
    )
    assert (
        "issued and sold to Lehman Brothers Inc. and Banc of America Securities LLC (the “Underwriters”) pursuant "
        "to the Underwriting Agreement, dated December 12, 2001" in " ".join(test_names.UNDERWRITING)
    )
    # the ordinary preamble keeps both its parties
    preamble = "This Agreement, dated as of March 1, 2020, is made between Acme Inc. (the “Seller”) and Beta LLC (the “Buyer”)."
    kept = test_names.named(
        f"LICENSE AGREEMENT\n\n{preamble}{test_names.EXECUTED}",
        test_names.Reply((), ("Acme Inc.", "Beta LLC")),
    )
    assert [name for name, _ in test_names.party_pairs(kept)] == ["Acme Inc.", "Beta LLC"]
    changed = flat(section(entry(VERSION), "Changed"))
    for phrase in (
        f"The rules that back a name have a stamp of their own, `BACKING_VERSION`, now `{stage.BACKING_VERSION}`.",
        f"which holds `NAMES_VERSION`, still `{stage.NAMES_VERSION}`",
        "names every file again from its kept answer, with no model call and no file read",
        "every ok or review file is named again: a PDF by asking the model, every other file from its kept answer",
        "its names are made again from that answer under the 0.4.2 rules",
    ):
        assert phrase in changed, phrase
    assert (
        "With `--semantic`, that run asks the names model again for every PDF and names every other file again "
        "from the answer it keeps, without the model." in flat(entry(VERSION))
    )


# Each example the 0.4.2 known limits give of the two guards: the passage quoted, a sentence that holds it, the
# name the reply gives, and whether a role definition still backs it (True) or the name is only a proposal.
_GUARD_LIMITS = [
    ("Gamma plc (the 'Original Agreement')", "Acme Ltd licenses the marks under an agreement between it and {}.",
     "Gamma plc", True),
    ('(the "Original Agreement", as amended)',
     "Acme Ltd licenses the marks under an agreement between it and Gamma plc {}.", "Gamma plc", True),
    ('Gamma plc, hereinafter the "Original Agreement"',
     "Acme Ltd licenses the marks under an agreement between it and {}.", "Gamma plc", True),
    ('(the "Original Policy")', "Acme Ltd licenses the marks under an agreement between it and Gamma plc {}.",
     "Gamma plc", True),
    ('Gamma Health Plan (the "Plan")', "Acme Ltd provides the services to {}.", "Gamma Health Plan", False),
    ('sold the shares to Gamma plc (the "Purchaser") pursuant to the Share Purchase Agreement', "Acme Ltd {}.",
     "Gamma plc", True),
    ('(the "Underwriter")', "Acme Ltd sold the shares to Delta Inc and Gamma plc {} pursuant to the Old Deed.",
     "Gamma plc", True),
    ("pursuant to that certain",
     'Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Underwriters") {} Old Deed.', "Gamma plc", True),
    ('and Gamma plc, a Delaware corporation (the "Underwriters") pursuant to the',
     "Acme Ltd sold the shares to Delta Inc {} Old Deed.", "Gamma plc", True),
    ('to Delta Inc, a Delaware corporation, and Gamma plc (the "Underwriters") pursuant to the',
     "Acme Ltd sold the shares {} Old Deed.", "Gamma plc", True),
    ('hereinafter the "Underwriters", pursuant to the', "Acme Ltd sold the shares to Delta Inc and Gamma plc, {} Old Deed.",
     "Gamma plc", True),
    ("under the Underwriting Agreement",
     'Acme Ltd sold the shares to Delta Inc and Gamma plc (the "Underwriters") {}.', "Gamma plc", True),
    ('TO DELTA INC, A DELAWARE CORPORATION, AND GAMMA PLC (THE "UNDERWRITERS") PURSUANT TO THE',
     "ACME LTD SOLD THE SHARES {} OLD DEED.", "GAMMA PLC", False),
    ('This Warrant is issued to Delta Inc and Gamma plc (the "Holders") pursuant to the Purchase Agreement', "{}.",
     "Gamma plc", False),
    ('sold to Blue Cross and Blue Shield Association (the "Plans") pursuant to the', "Acme Ltd {} Old Deed.",
     "Blue Cross and Blue Shield Association", False),
]  # fmt: skip


@pytest.mark.parametrize(
    ("quoted", "sentence", "name", "backed"), _GUARD_LIMITS, ids=[q[:40] for q, *_ in _GUARD_LIMITS]
)
def test_each_known_limit_of_the_two_guards_is_true_of_the_code(quoted, sentence, name, backed):
    limits = flat(section(entry(VERSION), "Known limits"))
    assert quoted in limits
    text = f"LICENSE AGREEMENT\n\n{sentence.format(quoted)}{test_names.EXECUTED}"
    found = test_names.named(text, test_names.Reply((), (name,)))
    if backed:
        assert test_names.party_pairs(found) == [(name, "party.definition")]
    else:
        assert found.parties == [] and test_names.proposed(found) == [name]


def test_every_doc_gives_the_list_walk_its_window_as_the_code_has_it():
    window = names._WINDOW
    row = flat(_row(README, "`party.definition`"))
    assert (
        f"The list is read only in the {window} characters before the name, so a longer one is not refused"
        in row
    )
    record = flat(NAMES_RECORD.split("\n### 0.4.2: ")[1].split("\n## ")[0])
    for phrase in (
        f"The walk reads only the {window} characters before the name (`_WINDOW`), less a word their start cuts "
        '(the "to" of "into"), so a list whose "to" stands further back is not refused;',
        f'two lists after a "hereby" more than {window} characters back in the same clause',
        f"review found that the clause was read only in the {window} characters before the name",
        f'a word cut by the start of those {window} characters was read: the "to" of "into" exactly {window} '
        "characters back",
        f'a list whose "to" stands more than {window} characters before its last name, as the walk back reads '
        f"only those {window} characters.",
    ):
        assert phrase in record, phrase
    limits = flat(section(entry(VERSION), "Known limits"))
    assert f"as only those {window} characters are read for the list" in limits
    # no other count of characters stands beside the walk in these passages
    for text in (row, record, flat(entry(VERSION))):
        counts = {int(n) for n in re.findall(r"(\d+) characters (?:before|back|are read|was read)", text)}
        counts |= {int(n) for n in re.findall(r"(?:only|those) (?:the )?(\d+) characters", text)}
        assert counts == {window}, counts


def test_the_changelog_known_limits_of_0_4_2_name_the_guards_and_the_stamp():
    limits = flat(section(entry(VERSION), "Known limits"))
    for phrase in (
        "**A role definition that names a document is caught only in the shape above.**",
        "**The buyers in an earlier deal are caught only as a list in that shape.**",
        f'a list whose "to" stands more than {names._WINDOW} characters before its last name',
        "by choice, since a document made under an earlier agreement names its own party in the same words",
        "**A list that a document itself names in that shape loses its last name.**",
        "**`BACKING_VERSION` is bumped by hand.**",
        "A third is narrower: a page of prose is no longer read as a one-column PDF table",
    ):
        assert phrase in limits, phrase
    # the files the code pin covers, and the modules they use that it does not, as the limit says
    pinned = test_names_stage.RULE_CODE
    assert f"`{pinned[0]}`, `{pinned[1]}`, `{pinned[2]}` or `{pinned[3]}`" in limits and len(pinned) == 4
    assert (
        "It does not cover the modules those files use: `describe.py` and `paragraphs.py`, which `names.py` and "
        "`places.py` use to ground and back names and to find places, and `chunking/sentences.py` with "
        "`chunking/marks.py`, which `places.py` uses to cut the sentences the model reads"
    ) in limits
    assert {"describe.py", "paragraphs.py", "sentences.py", "marks.py"}.isdisjoint(pinned)
    semantic = ROOT / "src" / "ragnaroq" / "semantic"
    for name in ("names.py", "places.py"):
        source = (semantic / name).read_text(encoding="utf8")
        assert "from .describe import" in source and "from .paragraphs import" in source, name
    assert "from ..chunking.sentences import" in (semantic / "places.py").read_text(encoding="utf8")
    sentences = (ROOT / "src" / "ragnaroq" / "chunking" / "sentences.py").read_text(encoding="utf8")
    assert "from .marks import" in sentences


# --- the changelog: the 0.4.1 entry -------------------------------------------------------------------------


def test_the_changelog_opens_with_0_4_2_and_keeps_0_4_1_and_0_4_0():
    headings = re.findall(r"^## (.*)$", CHANGELOG, re.M)
    assert headings[:3] == [
        f"{VERSION} — 4 December 2026",
        f"{NAMES_RELEASE} — 3 December 2026",
        "0.4.0 — 29 November 2026",
    ]
    assert re.findall(r"^### (.*)$", entry(VERSION), re.M) == ["Fixed", "Changed", "Measured", "Known limits"]
    assert re.findall(r"^### (.*)$", entry(NAMES_RELEASE), re.M) == [
        "Added",
        "Changed",
        "Measured",
        "Known limits",
    ]


_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
_FRACTIONS = {0.2: "fifth", 0.25: "quarter", 0.5: "half"}


def _code(word: str) -> str:
    return f"`{word}`"


def _listed(words: list[str]) -> str:
    """Words as the documents list them: `a`, `b` and `c`."""
    return ", ".join(words[:-1]) + " and " + words[-1]


def test_the_changelog_added_names_every_new_thing_of_0_4_1():
    added = " ".join(section(entry(NAMES_RELEASE), "Added").split())
    pin = namer.CANDIDATES[namer.DEFAULT]
    for word in (
        *map(_code, NAME_KEYS),
        *(_code(f"[{table}]") for table in overrides.TABLES[1:]),
        "`--semantic`",
        "`ragnaroq[semantic]`",
        "`ragnaroq evaluate --names`",
        "`names.json`",
        "`--semantic-models DIR`",
        "`--semantic-download`",
        "`--semantic-seconds`",
        "`--semantic-budget`",
        *map(_code, ("names.unquoted", "names.unreadable", "names.timeout", "names.failed", "names.budget")),
        *map(_code, names.BACKING),
        *typing.get_args(PlaceKind),
        *map(_code, ("issuers", "proposed", "aliases", "places", "proposals", "backed_by")),
        "CC BY 4.0",
    ):
        assert word in added, word
    for phrase in (
        f"at most {places.MODEL_INPUT_CHARS:,} characters a document",
        f"more than {names.MAX_NAMES} names in a list",
        f"at most {namer.MAX_NEW_TOKENS} new tokens",
        f"A list holds at most {rules.CHUNK_LIST_LIMIT} values",
        f"(default {NamesSettings().seconds:g} seconds)",
        f"The model is Qwen3-1.7B (`{pin.repo}` at revision `{pin.revision[:12]}`, Apache-2.0, loaded in "
        f"{pin.dtype}, recipe `{namer.RECIPE}`), about {pin.size} of files",
    ):
        assert phrase in added, phrase


def test_the_changelog_changed_of_0_4_1_says_what_moved():
    changed = " ".join(section(entry(NAMES_RELEASE), "Changed").split())
    tables = [_code(f"[{table}]") for table in overrides.TABLES]
    for phrase in (
        f"Format versions are `{NAMES_RELEASE}`",
        f"restamped `{NAMES_RELEASE}`",
        f"Chunks have {len(METADATA_KEYS)} metadata keys",
        "two more than in 0.4.0",
        "`chunks_changed`",
        "no file is read again, no OCR runs and no chunk is cut again",
        "`embedding_text` never change",
        '"Upgrading from 0.4.0"',
        f"holds {_WORDS[len(tables)]} tables:** {_listed(tables)}",
    ):
        assert phrase in changed, phrase


def names_share(covered: int, labelled: int) -> str:
    """A coverage as the documents write it: a percentage to one decimal, without a trailing `.0`."""
    return f"{100 * covered / labelled:.1f}".removesuffix(".0") + "%"


def names_report(name: str) -> dict:
    """The numbers of one stored names report, parsed from its text as `evaluate --names` writes it."""
    text = (RESULTS / NAMES_REPORT_FILES[name]).read_text(encoding="utf8")
    report: dict = {"file": NAMES_REPORT_FILES[name]}
    for role in ("issuer", "parties"):
        block = re.search(rf"^## {role.capitalize()}\n(.*?)(?=^## |\Z)", text, re.S | re.M).group(1)
        fields = {
            key.replace(" ", "_"): value for key, value in re.findall(r"^- ([a-z ]+): (\S+)$", block, re.M)
        }
        score = {key: int(value) for key, value in fields.items() if key != "coverage"}
        assert set(score) == {"right", "wrong", "labelled", "covered", "proposals_right", "proposals_wrong"}
        assert fields["coverage"] == f"{score['covered'] / score['labelled']:.0%}"  # read as it was written
        report[role] = {**score, "share": names_share(score["covered"], score["labelled"])}
    report["dropped"] = int(re.search(r"^Names the model gave .*\(dropped\): (\d+)$", text, re.M).group(1))
    asked, median, p95, maximum = re.search(
        r"^Seconds per document asked \((\d+)\): median ([\d.]+), 95th percentile ([\d.]+), maximum ([\d.]+)$",
        text,
        re.M,
    ).groups()
    report["seconds"] = {"asked": int(asked), "median": median, "p95": p95, "max": maximum}
    report["commit"] = re.search(r" at commit ([0-9a-f]{7,40})\b", text).group(1)
    gate = re.search(r"\bGate \(.*?\): \*\*(passes|fails)\*\*", text)
    report["gate"] = gate.group(1) if gate else None
    report["model"] = re.search(
        r"^Model: namer (\S+)@([0-9a-f]+) (\S+) .*\brecipe=(\S+)$", text, re.M
    ).groups()
    return report


def _score(role: dict) -> str:
    return f"{role['right']} / {role['wrong']} / {role['labelled']} ({role['share']})"


def _bullets(text: str) -> list[str]:
    """The top-level bullets of a section, each with what is indented under it, on one line."""
    return [
        " ".join(part.split()) for part in re.split(r"^(?=- )", text, flags=re.M) if part.startswith("- ")
    ]


@pytest.mark.parametrize("name", NAMES_REPORTS)
def test_the_changelog_measured_copies_every_number_of_the_names_reports(name):
    report = names_report(name)
    cited = f"`references/results/{report['file']}`"
    held = [bullet for bullet in _bullets(section(entry(NAMES_RELEASE), "Measured")) if cited in bullet]
    assert len(held) == 1, cited
    bullet = held[0]
    for role in ("issuer", "parties"):
        score = report[role]
        assert (
            f"{role} {_score(score)}, proposals {score['proposals_right']} right and "
            f"{score['proposals_wrong']} wrong;" in bullet
        ), role
    assert re.search(rf"(?<![\d.]){report['dropped']} names (?:the model gave|dropped)", bullet)
    seconds = report["seconds"]
    assert (
        f"seconds, for {seconds['asked']} documents: median {seconds['median']}, 95th percentile "
        f"{seconds['p95']}, maximum {seconds['max']}." in bullet
    )
    assert f"(commit {report['commit']}; {cited}" in bullet
    if report["gate"] is not None:
        verdict = {"passes": "passed", "fails": "failed"}[report["gate"]]
        assert re.match(rf"- \*\*Held-out set [AB] {verdict}\.\*\*", bullet)


@pytest.mark.parametrize("name", NAMES_REPORTS)
def test_every_report_was_made_with_the_pinned_model(name):
    pin = namer.CANDIDATES[namer.DEFAULT]
    repo, revision, dtype, recipe = names_report(name)["model"]
    assert (repo, dtype, recipe) == (pin.repo, pin.dtype, namer.RECIPE)
    assert pin.revision.startswith(revision)
    measured = " ".join(section(entry(NAMES_RELEASE), "Measured").split())
    assert f"`{repo}` at revision `{revision}`, {dtype}, recipe `{recipe}`" in measured


def test_the_changelog_states_the_gate_and_how_set_b_came_to_be_scored():
    measured = " ".join(section(entry(NAMES_RELEASE), "Measured").split())
    a, b = names_report("heldout-a"), names_report("heldout-b")
    assert (a["gate"], b["gate"]) == ("fails", "passes")
    for phrase in (
        "Zero wrong values on chunks, for issuer and parties alike, and at least half the labelled parties covered",
        "Issuer coverage is reported, with no floor",
        "Why set B was needed",
        "scored once",
        "re-backed from the model's kept replies",
        "It is not an independent estimate",
        f"{b['parties']['share']} of the parties: the gate passes",
        "The development set:",
    ):
        assert phrase in measured, phrase


def test_the_changelog_known_limits_of_0_4_1_are_all_there():
    limits = " ".join(section(entry(NAMES_RELEASE), "Known limits").split())
    tuning = names_report("tuning")["seconds"]
    for phrase in (
        "Names given only outside the places are missed",
        "Names from a text-layer PDF reach chunks only when its lines are accepted: cross-checked by OCR, "
        "or under `--trust-native`",
        "Gemma 4 E2B and Qwen3-4B were not compared",
        "only when quantised",
        "8 GB",
        "English only is measured",
        "The model's choice, and its RAM and time on the build machine",
        f"a median of {tuning['median']} seconds (95th percentile {tuning['p95']}, maximum {tuning['max']}) "
        "on the tuning set",
        "The cache is per machine",
        "`evaluate --names` is POSIX-only",
        "An upgraded document keeps its metadata stamp",
        "Wrong values that can still reach chunks",
        "They come later",
        "From 0.4.0",
    ):
        assert phrase in limits, phrase


# --- the README's names section, built from the constants ---------------------------------------------------


def _names_section() -> str:
    return README.split("\n## Names: issuer and parties\n")[1].split("\n## ")[0]


def _row(text: str, first: str) -> str:
    return next((line for line in text.splitlines() if line.startswith(f"| {first} |")), "")


def _names_problems(text: str) -> list[str]:
    """What the README's names section does not state as the code has it."""
    flat = " ".join(text.split())
    pin = namer.CANDIDATES[namer.DEFAULT]
    tables = [_code(f"[{table}]") for table in overrides.TABLES]
    phrases = [
        f"at most {places.MODEL_INPUT_CHARS:,} characters a document",
        f"A list holds at most {rules.CHUNK_LIST_LIMIT} values",
        f"more than {names.MAX_NAMES} names in a list",
        f"at most {namer.MAX_NEW_TOKENS} new tokens",
        f"shorter than {names.MIN_NAME_CHARS} characters or longer than {names.MAX_NAME_CHARS}",
        f"(default {NamesSettings().seconds:g})",
        f"(`{pin.repo}`, Apache-2.0), loaded in {pin.dtype}: about {pin.size} of files",
        f"### `ragnaroq.toml`: {_listed(tables[1:])}",
        f"{_WORDS[len(tables) - 1].capitalize()} tables join {tables[0]}",
    ]
    problems = [phrase for phrase in phrases if phrase not in flat]
    problems += [f"no [{table}] example" for table in overrides.TABLES[1:] if f"\n[{table}]\n" not in text]
    caps = {
        "opening": f"{places.OPENING_LINES} lines, {places.OPENING_CHARS:,} characters",
        "issued-by": f"{places.ISSUED_BY_SENTENCES} sentences",
        "between": f"{places.BETWEEN_SENTENCES} sentences",
        "definition": f"{places.DEFINITIONS}",
        "signature": f"{places.SIGNATURE_LINES} lines, {places.SIGNATURE_CHARS:,} characters",
    }
    assert set(caps) == set(typing.get_args(PlaceKind))
    problems += [kind for kind, cap in caps.items() if not _row(text, f"`{kind}`").endswith(f"| {cap} |")]
    inside = {
        "opening": [f"more than {places.OPENING_STOP_WORDS} words"],
        "issued-by": [f'"{cue}"' for cue in places.ISSUING_CUES],
        "between": [
            f"on the first {_WORDS.get(places.BETWEEN_PAGES, places.BETWEEN_PAGES)} pages or in the first "
            f"{_FRACTIONS.get(places.BETWEEN_SHARE, places.BETWEEN_SHARE)} of the document"
        ],
    }
    problems += [
        phrase
        for kind, needed in inside.items()
        for phrase in needed
        if phrase not in _row(text, f"`{kind}`")
    ]
    backing = re.findall(r"^\| `((?:issuer|party)\.[a-z-]+)` \|", text, re.M)
    if backing != list(names.BACKING):
        problems.append(f"the backing rules table lists {backing}")
    problems += [key for key in NAME_KEYS if not _row(text, f"`{key}`")]
    return problems


def test_the_readme_names_section_is_written_from_the_constants():
    assert _names_problems(_names_section()) == []
    default = NamesSettings().seconds
    measured = float(
        re.search(r"three times the 95th percentile .*? \(([\d.]+) seconds\), rounded up", README).group(1)
    )
    assert math.ceil(3 * measured) == default


_NAMES_CONSTANTS = [
    (places, "MODEL_INPUT_CHARS", 3000),
    (rules, "CHUNK_LIST_LIMIT", 40),
    (names, "MAX_NAMES", 12),
    (namer, "MAX_NEW_TOKENS", 256),
    (names, "MIN_NAME_CHARS", 3),
    (names, "MAX_NAME_CHARS", 150),
    (places, "OPENING_LINES", 10),
    (places, "OPENING_CHARS", 1200),
    (places, "OPENING_STOP_WORDS", 40),
    (places, "ISSUED_BY_SENTENCES", 2),
    (places, "BETWEEN_SENTENCES", 4),
    (places, "BETWEEN_PAGES", 2),
    (places, "BETWEEN_SHARE", 0.25),
    (places, "DEFINITIONS", 8),
    (places, "SIGNATURE_LINES", 12),
    (places, "SIGNATURE_CHARS", 800),
    (places, "ISSUING_CUES", (*places.ISSUING_CUES, "signed by")),
    (names, "BACKING", (*names.BACKING, "party.cover")),
    (overrides, "TABLES", (*overrides.TABLES, "aliases")),
]


@pytest.mark.parametrize(
    ("module", "constant", "other"), _NAMES_CONSTANTS, ids=[c for _, c, _ in _NAMES_CONSTANTS]
)
def test_changing_a_names_constant_makes_the_readme_check_fail(monkeypatch, module, constant, other):
    assert _names_problems(_names_section()) == []
    monkeypatch.setattr(module, constant, other)
    assert _names_problems(_names_section()) != []


def test_the_readme_gives_the_held_out_and_tuning_numbers():
    flat = " ".join(README.split())
    a, b, tuning = (names_report(name) for name in NAMES_REPORTS)
    assert b["issuer"]["right"] == b["issuer"]["wrong"] == b["parties"]["wrong"] == 0
    status = _row(
        README,
        "Issuer and parties: a small local model reads the places where a document names them, "
        "rules back each name, and the names are two filter keys on every chunk",
    )
    assert f"no wrong value on a chunk, {b['parties']['share']} of the parties covered, no issuer" in status
    assert (
        f"no value on a chunk was wrong, {b['parties']['share']} of the labelled parties reached the chunks and "
        "no issuer did" in flat
    )
    t, s = tuning["seconds"], b["seconds"]
    assert (
        f"median of {t['median']} seconds on the tuning set (95th percentile {t['p95']}, maximum {t['max']}), "
        f"and {s['median']} seconds on held-out set B (95th percentile {s['p95']}, maximum {s['max']})"
        in flat
    )
    rows = {"heldout-a": "Held-out set A", "heldout-b": "Held-out set B", "tuning": "Tuning set"}
    for name, report in zip(NAMES_REPORTS, (a, b, tuning), strict=True):
        row = next(line for line in README.splitlines() if line.startswith(f"| {rows[name]}, "))
        seconds = report["seconds"]
        assert [cell.strip() for cell in row.strip("|").split("|")][1:] == [
            _score(report["issuer"]),
            _score(report["parties"]),
            f"{seconds['median']}, {seconds['p95']}, {seconds['max']} ({seconds['asked']} documents)",
        ], name


# --- the bake-off and the development set, parsed from the stored reports and the names record ------------

NAMES_RECORD = (ROOT / "references" / "names" / "README.md").read_text(encoding="utf8")
BAKEOFF = "2026-11-30-names-bakeoff-round5.md"  # the bake-off at the rules of round 5, which chose the model


def bakeoff(name: str = BAKEOFF) -> dict:
    """Each candidate's summary row of a stored bake-off report, and the chosen model's 95th percentile."""
    text = (RESULTS / name).read_text(encoding="utf8")
    rows = {}
    for candidate, wrong, coverage, memory in re.findall(
        r"^\| (qwen3-[\d.]+b) \| (\d+, \d+) \| ([\d.]+%, [\d.]+%) \| \d+, \d+ \| [\d.]+ \| ([\d.]+ GiB) \|",
        text,
        re.M,
    ):
        issuer, parties = coverage.split(", ")
        rows[candidate] = {"wrong": wrong, "issuer": issuer, "parties": parties, "memory": memory}
    chosen = text.split("\n## qwen3-1.7b\n")[1].split("\n## ")[0]
    rows["qwen3-1.7b"]["p95"] = re.search(
        r"^\| Seconds per document, 95th percentile \| ([\d.]+) \|$", chosen, re.M
    ).group(1)
    rows["machine"] = re.search(r"^Machine: (\d+) CPUs, ([\d.]+) GiB RAM,", text, re.M).groups()
    return rows


def test_the_model_choice_is_written_from_the_bakeoff_report():
    report = bakeoff()
    chosen, other = report["qwen3-1.7b"], report["qwen3-0.6b"]
    assert chosen["wrong"] == other["wrong"] == "0, 0"
    cpus, ram = report["machine"]
    memories = sorted(
        float(bakeoff(path.name)["qwen3-1.7b"]["memory"].split()[0])
        for path in RESULTS.glob("2026-11-30-names-bakeoff*.md")
    )
    assert len(memories) == 6
    measured = " ".join(section(entry(NAMES_RELEASE), "Measured").split())
    assert (
        f"Qwen3-1.7B covered more (issuer {chosen['issuer']} against {other['issuer']}, parties "
        f"{chosen['parties']} against {other['parties']})" in measured
    )
    assert (
        f"On the build machine ({cpus} CPUs, {ram} GiB of RAM, no GPU) its peak resident memory was "
        f"{chosen['memory']} in that bake-off ({memories[0]:.2f} to {memories[-1]:.2f} GiB over the "
        f"{_WORDS[len(memories)]} bake-off runs)" in measured
    )
    default = NamesSettings().seconds
    assert math.ceil(3 * float(chosen["p95"])) == default
    assert (
        f"The per-document limit of {default:g} seconds is three times its 95th percentile there "
        f"({chosen['p95']} seconds), rounded up" in measured
    )
    limits = " ".join(section(entry(NAMES_RELEASE), "Known limits").split())
    assert (
        f"On {cpus} CPUs, {ram} GiB of RAM and no GPU it peaked at {chosen['memory']} of resident memory"
        in (limits)
    )
    readme = " ".join(_names_section().split())
    assert (
        f"On the build machine ({cpus} CPUs, {ram} GiB of RAM, no GPU) it peaked at {chosen['memory']} of "
        "resident memory in the bake-off that chose it" in readme
    )
    assert (
        f"The default limit of {default:g} seconds is three times the 95th percentile measured when the model "
        f"was chosen ({chosen['p95']} seconds), rounded up" in readme
    )


def _counts(text: str) -> tuple[int, int, int]:
    """`right / wrong / labelled`, the labelled count written with or without a thousands comma."""
    right, wrong, labelled = (int(part.replace(",", "")) for part in text.split(" / "))
    return right, wrong, labelled


def _dev(right: int, wrong: int, labelled: int) -> str:
    """A development-set count as the changelog writes it: the coverage always to one decimal."""
    return f"{right} / {wrong} / {labelled:,} ({100 * right / labelled:.1f}%)"


def development() -> dict:
    """The development set's numbers, from the names record's tables and lists."""
    record = " ".join(NAMES_RECORD.split())
    kinds = dict(
        (kind, int(count))
        for kind, count in re.findall(
            r"^\| `(cuad|fr-matched|fr-random|irs)` \| (\d+) \|", NAMES_RECORD, re.M
        )
    )
    fitting = re.search(
        r"\*\*Fitting half:\*\* (\d+) documents \(cuad (\d+), fr-matched (\d+), fr-random (\d+), irs (\d+)\)\. "
        r"They hold (\d+) labelled parties, all in contracts, and (\d+) labelled issuers",
        record,
    ).groups()
    checking = int(re.search(r"\*\*Checking half:\*\* (\d+) documents\.", record).group(1))
    row = re.search(
        r"^\| all \| (\d+) \| ([\d /.()%]+?) \| \*\*([\d /.()%]+?)\*\* \| ([\d /.()%]+?) \| \*\*([\d /.()%]+?)\*\* \|$",
        NAMES_RECORD,
        re.M,
    ).groups()
    halves = {}
    for label in (
        "Checking half, frozen rules",
        "Checking half, after the guard",
        "Whole development set, after the guard",
    ):
        issuer, parties = re.search(
            rf"^\| {re.escape(label)} \| ([\d /]+?) \| ([\d /]+?)(?: \([\d.]+%\))? \|$", NAMES_RECORD, re.M
        ).groups()
        halves[label] = {"issuer": _counts(issuer), "parties": _counts(parties)}

    def strip(cell: str) -> tuple[int, int, int]:
        return _counts(cell.split(" (")[0])

    a = re.search(
        r"re-backed from the model's kept replies without asking it again, gives parties (\d+) of (\d+) "
        r"\((\d+)%\) with no wrong value and issuer (\d+) of (\d+)\.",
        record,
    ).groups()
    missed = re.search(r"It gave (\d+) of the (\d+) missed parties right", record).groups()
    return {
        "kinds": kinds,
        "fitting": [int(n) for n in fitting],
        "checking": checking,
        "round5": {"parties": strip(row[1]), "issuer": strip(row[3])},
        "final": {"parties": strip(row[2]), "issuer": strip(row[4])},
        "documents": int(row[0]),
        "halves": halves,
        "a": [int(n) for n in a],
        "missed": [int(n) for n in missed],
    }


def test_the_development_set_numbers_add_up():
    dev = development()
    kinds = dev["kinds"]
    total = sum(kinds.values())
    fitting, cuad, matched, random, irs, parties, issuers = dev["fitting"]
    assert total == fitting + dev["checking"] == 1202
    assert fitting == dev["documents"] == cuad + matched + random + irs
    whole = dev["halves"]["Whole development set, after the guard"]
    checked = dev["halves"]["Checking half, after the guard"]
    frozen = dev["halves"]["Checking half, frozen rules"]
    final = dev["final"]
    assert (final["parties"][2], final["issuer"][2]) == (parties, issuers)
    for role in ("parties", "issuer"):
        assert whole[role][2] == final[role][2] + checked[role][2]  # labelled: fitting plus checking
        assert whole[role][0] == final[role][0] + checked[role][0]  # right: fitting plus checking
        assert whole[role][1] == final[role][1] + checked[role][1] == 0
    assert frozen["parties"][0] == checked["parties"][0] and frozen["parties"][1] == 1
    assert dev["a"][2] == round(100 * dev["a"][0] / dev["a"][1])
    a = names_report("heldout-a")["parties"]
    assert dev["missed"][1] == a["labelled"] - a["covered"]


def test_the_development_set_and_set_a_numbers_are_copied_from_the_names_record():
    dev = development()
    kinds = dev["kinds"]
    fitting, cuad, matched, random, irs, _, _ = dev["fitting"]
    measured = " ".join(section(entry(NAMES_RELEASE), "Measured").split())
    total = sum(kinds.values())
    assert (
        f"{total:,} real documents from outside every reference set ({kinds['cuad']} CUAD contracts, "
        f"{kinds['fr-matched'] + kinds['fr-random']} Federal Register notices and {kinds['irs']} irs.gov documents)"
        in measured
    )
    assert f"a fitting half ({fitting} documents) and a checking half ({dev['checking']})" in measured
    for label, rules_ in (("at the rules of round 5", dev["round5"]), ("at the final rules", dev["final"])):
        assert (
            f"Fitting half, {label}: parties {_dev(*rules_['parties'])}, issuer {_dev(*rules_['issuer'])}."
            in measured
        ), label
    frozen = dev["halves"]["Checking half, frozen rules"]
    checked = dev["halves"]["Checking half, after the guard"]
    whole = dev["halves"]["Whole development set, after the guard"]
    issuer = "{} / {} / {:,}"
    assert (
        f"Checking half, scored once at the frozen rules: parties {_dev(*frozen['parties'])}, "
        f"issuer {issuer.format(*frozen['issuer'])}." in measured
    )
    assert (
        f"After the guard: parties {_dev(*checked['parties'])}, issuer {issuer.format(*checked['issuer'])}"
        in measured
    )
    assert (
        f"The whole development set, after the guard: parties {_dev(*whole['parties'])}, "
        f"issuer {issuer.format(*whole['issuer'])}." in measured
    )
    limits = " ".join(section(entry(NAMES_RELEASE), "Known limits").split())
    assert (
        f"{cuad} real CUAD contracts, {matched + random} Federal Register notices and {irs} irs.gov documents"
        in limits
    )
    right, labelled, share, issuer_right, issuer_labelled = dev["a"]
    assert issuer_right == 0
    assert (
        f"Set A under the final rules,** re-backed from the model's kept replies without asking it again: "
        f"parties {right} / 0 / {labelled} ({share}%), issuer 0 / 0 / {issuer_labelled}." in measured
    )
    missed, of = dev["missed"]
    assert f"it gave {missed} of the {of} missed parties right" in measured
    evaluating = " ".join(DOCS["evaluating.md"].split())
    assert f"a development set of {total:,} real documents" in evaluating
    assert (
        f"gives parties {right} / 0 / {labelled} ({share}%) and issuer 0 / 0 / {issuer_labelled}"
        in evaluating
    )
    assert f"it gave {missed} of the {of} missed parties right" in evaluating


def test_the_readme_says_how_to_upgrade_from_0_4_0():
    assert README.index("### Upgrading from 0.4.0") < README.index("### Upgrading from 0.3")
    block = README.split("### Upgrading from 0.4.0")[1].split("\n### ")[0]
    flat = " ".join(block.split())
    for phrase in (
        f"the manifest becomes `{VERSION}`",
        f"Every PDF is read again, once, and no other file, as in the upgrade from {NAMES_RELEASE}",
        "Every other file is cut again from its stored `document.json`, so every file is in `changed`",
        f"stamped `{VERSION}`, so the first run lists every chunk of the folder once",
        "every other chunk keeps its id and is in `chunks_changed`",
        "the next run reads the PDFs again and lists every chunk again: the manifest stays `0.4.0` until a "
        "run ends",
        "Every document's `metadata.json`, its entry in the folder's `documents` and the folder's "
        f"`metadata.json` are stamped `{VERSION}`, and change as on the upgrade from {NAMES_RELEASE}",
        "only the new chunks, and the chunks of a PDF read otherwise whose `embedding_text` changed, need "
        "embedding",
        "keep its vector ([Payload-only updates](docs/vector-databases.md#payload-only-updates) shows how for "
        "each store), except for a chunk of a PDF read otherwise whose `embedding_text` changed, which you "
        "embed again",
        '`[""]`',
        "`--semantic`",
        _listed([_code(f"[{table}]") for table in overrides.TABLES[1:]]),
    ):
        assert phrase in flat, phrase
    assert "keeps the stamp `0.4.0`" not in flat and "The chunks are not cut again" not in flat
    assert "No file is read again" not in flat  # every PDF is, since the PDF reading is version 2
    assert "(../README.md#upgrading-from-040)" in DOCS["vector-databases.md"]


def test_the_readme_upgrade_from_0_3_lands_on_0_4_2():
    block = " ".join(README.split("### Upgrading from 0.3")[1].split("\n### ")[0].split())
    golden = sorted((ROOT / "tests" / "golden" / "baseline-0.3").glob("*.jsonl"))[0]
    keys_0_3 = json.loads(golden.read_text(encoding="utf8").splitlines()[0])["metadata"]
    added = [key for key in METADATA_KEYS if key not in keys_0_3]
    assert set(NAME_KEYS) <= set(added)
    assert f"the manifest becomes `{VERSION}`" in block
    assert (
        f"the format is `{VERSION}` ({len(added)} new metadata keys, `issuer` and `parties` among them)"
        in block
    )
    tables = [_code(f"[{table}]") for table in overrides.TABLES]
    assert f"one that holds any table other than {_listed(tables)} is refused" in block


def test_the_readme_is_about_0_4_2():
    assert f"Version {VERSION}:" in README
    assert f"versioned `{VERSION}`; a 0.1 to {NAMES_RELEASE} `document.json` still loads" in README
    assert "versioned `0.4.0`" not in README and f"versioned `{NAMES_RELEASE}`" not in README
    assert f"lists every limit of {VERSION}, with its cost" in README
    assert "## Names: issuer and parties" in README and "### Measuring the names" in README
    assert "(#names-issuer-and-parties)" in README


# --- the retrieval choices, made on the tuning set and written down in its report --------------------------

RETRIEVAL_TUNING = "2026-12-08-retrieval-tuning"


def test_the_retrieval_choices_follow_the_rule_from_the_tuning_report():
    """The embedding model, the fusion constant and whether hybrid is the default are what the report's rule
    gives from the report's numbers, with its speed key set aside as the report's decision says, and the report
    says so."""
    report = json.loads((RESULTS / f"{RETRIEVAL_TUNING}.json").read_text(encoding="utf8"))
    text = (RESULTS / f"{RETRIEVAL_TUNING}.md").read_text(encoding="utf8")
    assert report["sets"]["tuning"]["questions"] == 77
    # The regression check, and BM25 the same in every model's run.
    bm25 = report["bm25"]
    assert f"{bm25['generated']['mrr']:.3f}" == "0.830"
    for candidate in report["candidates"].values():
        assert (candidate["tuning"]["bm25"], candidate["generated"]["bm25"]) == (
            bm25["tuning"],
            bm25["generated"],
        )
    # The small candidates within 0.01 of the best hybrid MRR at k = 60. The large model is a reference only.
    small = {name: c for name, c in report["candidates"].items() if not c["reference"]}
    (reference,) = set(report["candidates"]) - set(small)
    hybrid = {name: c["tuning"]["hybrid"]["mrr"] for name, c in small.items()}
    near = [name for name in small if max(hybrid.values()) - hybrid[name] <= 0.01 + 1e-9]
    trials = {
        name: {int(k): trial["mrr"] for k, trial in report["rrf_trials"][name].items()} for name in near
    }

    def best(mrrs: dict[int, float]) -> int:
        """The fusion constant for a model: the best of 20, 60 and 100; a tie keeps 60, else the smaller."""
        tied = [k for k in sorted(mrrs) if max(mrrs.values()) - mrrs[k] <= 1e-9]
        return 60 if 60 in tied else tied[0]

    for name in near:
        assert sorted(trials[name]) == [20, 60, 100] and trials[name][60] == hybrid[name]
    # The rule's speed key could not tell them apart, so it was set aside: at the constant that is the best for
    # each of them, the default model has the best hybrid MRR, more than 0.01 ahead of each of the others.
    (k,) = {best(trials[name]) for name in near}
    default = max(near, key=lambda name: trials[name][k])
    assert all(trials[default][k] - trials[name][k] > 0.01 for name in near if name != default)
    assert embed.DEFAULT == default == report["choice"]["default"]
    # Kept: the default, the alternative for text not in English, and the reference.
    kept = {default, "multilingual-e5-small", reference}
    assert set(embed.CANDIDATES) == set(report["choice"]["kept"]) == kept
    # The fusion constant: the best of the three for the default model.
    assert fusion.RRF_K == k == best(trials[default]) == report["choice"]["rrf_k"]
    # Hybrid by default only if it beat BM25 on the tuning set (until the held-out set is scored, which may
    # turn it off but never on).
    wins = trials[default][k] > bm25["tuning"]["mrr"]
    assert serve_search.HYBRID_DEFAULT is wins is report["choice"]["hybrid_default"]
    assert f"| Default model | **{default}** |" in text
    assert f"| Fusion constant (`RRF_K`) | **{k}** |" in text
    assert f"| Hybrid by default (`HYBRID_DEFAULT`) | **{wins}** |" in text
    # The rule as written chose the fastest of them, and the report says so beside the decision.
    fastest = min(near, key=lambda name: (small[name]["speed"]["seconds_per_1000"], -hybrid[name], name))
    assert fastest == report["choice"]["by_the_rule_as_written"] != default
    assert f"The rule as written chose **{fastest}**" in text and "a decision recorded after the runs" in text


RETRIEVAL_HELDOUT = "2026-12-08-retrieval-heldout"


def test_the_heldout_set_scored_once_can_only_turn_hybrid_off():
    """The held-out report scores the frozen choices once (the default model at its pinned revision, the fusion
    constant of the code) on 78 questions, beside the tuning report's numbers for the same choices. Hybrid is
    the default only if it ranked above BM25 on both sets, and the report's tables hold its JSON's numbers."""
    tuning = json.loads((RESULTS / f"{RETRIEVAL_TUNING}.json").read_text(encoding="utf8"))
    report = json.loads((RESULTS / f"{RETRIEVAL_HELDOUT}.json").read_text(encoding="utf8"))
    text = (RESULTS / f"{RETRIEVAL_HELDOUT}.md").read_text(encoding="utf8")
    assert re.fullmatch(r"[0-9a-f]{40}", report["commit"]) and f"Commit: {report['commit']}" in text
    pin = embed.CANDIDATES[embed.DEFAULT]
    assert report["model"] == {"name": embed.DEFAULT, "repo": pin.repo, "revision": pin.revision}
    assert report["rrf_k"] == fusion.RRF_K == tuning["choice"]["rrf_k"]
    held, tuned = report["sets"]["heldout"], report["sets"]["tuning"]
    assert tuned == tuning["sets"]["tuning"] and tuned["questions"] == 77
    assert (held["questions"], held["chunks"], held["missing"], held["unread"]) == (78, tuned["chunks"], 0, 0)
    # Beside them, the tuning report's numbers for the default model, hybrid at the fusion constant that ships.
    chosen = tuning["candidates"][embed.DEFAULT]["tuning"]
    assert report["scores"]["tuning"] == {
        "bm25": chosen["bm25"],
        "vector": chosen["vector"],
        "hybrid": tuning["rrf_trials"][embed.DEFAULT][str(fusion.RRF_K)],
    }
    # The held-out set could only turn hybrid off: it stays the default only if it ranked above BM25 there too,
    # the bm25 row ranking every chunk and hybrid fusing only the chunks that hold a word of the question.
    scores = report["scores"]["heldout"]
    assert list(scores) == ["bm25", "vector", "hybrid"]
    wins = scores["hybrid"]["mrr"] > scores["bm25"]["mrr"]
    assert (
        serve_search.HYBRID_DEFAULT
        is (tuning["choice"]["hybrid_default"] and wins)
        is report["hybrid_default"]
    )
    assert f"| Hybrid by default (`HYBRID_DEFAULT`) | **{serve_search.HYBRID_DEFAULT}** |" in text
    assert "the bm25 row ranks every chunk" in text
    for key, shown in (("heldout", "held-out"), ("tuning", "tuning")):
        total = report["sets"][key]["questions"]
        for retriever, s in report["scores"][key].items():
            shares = " | ".join(f"{s[top]} ({s[top] / total:.0%})" for top in ("top1", "top3", "top10"))
            assert f"| {retriever} | {shown} | {shares} | {s['mrr']:.3f} |" in text


# --- the roadmap and docs/evaluating.md for 0.4.1 -----------------------------------------------------------


def test_the_roadmap_marks_issuer_and_parties_done_and_the_rest_later():
    text = DOCS["roadmap.md"]
    done = next(line for line in text.splitlines() if line.startswith("| **0.4** ✓"))
    assert "by rule" in done
    row = next(line for line in text.splitlines() if line.startswith("| 0.4.x |"))
    now, later = row.split("Later:")
    assert "Issuer and parties done in 0.4.1" in now
    for field in ("type", "topics", "main date", "second opinion"):
        assert field in later, field
    b = names_report("heldout-b")
    issuer, parties = b["issuer"], b["parties"]
    assert (
        f"parties {parties['right']} of {parties['labelled']} ({parties['share']}), "
        f"issuer {issuer['right']} of {issuer['labelled']}" in now
    )
    a = names_report("heldout-a")["parties"]
    assert f"({a['wrong']} wrong parties, {a['share']} of the parties)" in now
    assert "| 0.5 |" in text


def test_evaluating_md_describes_evaluate_names(tmp_path, capsys):
    part = DOCS["evaluating.md"].split("\n## Evaluating the names\n")[1].split("\n## ")[0]
    flat = " ".join(part.split())
    for needle in (
        "ragnaroq evaluate FOLDER --names LABELS --out",
        "`--semantic-models`",
        "`--semantic-download`",
        "`--semantic-seconds`",
        "`--semantic-budget`",
        "`--trust-native`",
        "**Coverage**",
        "**Proposals**",
        "`names.md` and `names.json`",
        "The exit code is `1` when any value on a chunk is wrong",
        "Linux and macOS only",
        "Held-out sets A and B",
        "The gate:",
    ):
        assert needle in flat, needle
    examples = [line for line in part.splitlines() if line.startswith('{"path"')]
    labels = tmp_path / "labels.jsonl"
    labels.write_text("\n".join(examples) + "\n", encoding="utf8")
    assert len(load_labels(labels)) == len(examples) == 2  # the labels shown are labels the command reads
    with pytest.raises(SystemExit):
        main(["evaluate", "--help"])
    assert "--names" in capsys.readouterr().out
    for name in NAMES_REPORTS:
        report = names_report(name)
        cited = f"`references/results/{report['file']}`"
        row = next(line for line in part.splitlines() if line.startswith("| ") and cited in line)
        seconds = report["seconds"]
        assert [cell.strip() for cell in row.strip("|").split("|")][1:] == [
            _score(report["issuer"]),
            _score(report["parties"]),
            str(report["dropped"]),
            f"{seconds['median']}, {seconds['p95']}, {seconds['max']} ({seconds['asked']} documents)",
            cited,
        ], name
        issuer, parties = report["issuer"], report["parties"]
        assert (
            f"{issuer['proposals_right']} right and {issuer['proposals_wrong']} wrong for issuer and "
            f"{parties['proposals_right']} right and {parties['proposals_wrong']} wrong for parties" in flat
        ), name


def test_no_document_for_readers_names_a_ruling_or_a_plan_task():
    texts = {"README.md": README, "CHANGELOG.md": CHANGELOG}
    texts |= {path.name: path.read_text(encoding="utf8") for path in sorted((ROOT / "docs").glob("*.md"))}
    for name, text in texts.items():
        assert not re.findall(r"(?<![\w-])R[1-9]\d?(?![\w-])", text), name
        assert not re.findall(r"\b(?:Task|Step) \d+\b", text), name


# --- the changelog: the 0.4.0 entry, kept -------------------------------------------------------------------


def test_the_changelog_keeps_the_0_4_0_entry():
    assert [t for t in re.findall(r"^### (.*)$", entry("0.4.0"), re.M)] == [
        "Added",
        "Changed",
        "Fixed",
        "Measured",
        "Known limits",
    ]


def test_the_changelog_added_names_every_new_thing():
    added = section(entry("0.4.0"), "Added")
    for word in (
        "metadata.json",
        "catalogue",
        "documents",
        "links",
        "glossary",
        "files",
        "chunking-plan.json",
        "chunking-plan.md",
        "ragnaroq.toml",
        "max_chars",
        "min_chars",
        "--strategy",
        "evaluate --chunking",
        "mentions.json",
        "strategy",
        "parent_id",
        "parent_cite",
        "heading_path",
        "date_first",
        "date_last",
        "part_of",
        "terms",
        "scripts",
        "definition",
        "summary",
        "schema --metadata",
        *rules.STRATEGIES,
        "spreadsheet",
        "slides",
        "data",
        "faq",
        "numbered",
        "sectioned",
        "prose",
    ):
        assert word in added, word
    assert "200 to 4,000" in added


def test_the_changelog_changed_says_what_moved():
    changed = section(entry("0.4.0"), "Changed")
    for phrase in (
        "CHUNKING_VERSION",
        "Line.level",
        "font_size",
        "chunk_chars",
        "without reading again",
        "no PDF, xlsx or csv",
        "name their line",
        "0.4.0",
    ):
        assert phrase in changed, phrase


def numbers_of(report: str) -> dict[str, list[str]]:
    rows = {}
    for line in report.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("| 0.") and len(cells) == 7:
            rows[cells[0]] = cells[1:]
    return rows


@pytest.mark.parametrize("report", [GENERATED, PUBLIC], ids=["generated", "public"])
def test_the_changelog_copies_both_reports_numbers(report):
    measured = section(entry("0.4.0"), "Measured")
    rows = numbers_of(report)
    assert set(rows) == {"0.3", "0.4"}
    for chunker, cells in rows.items():
        top1, top3, top10, mrr, mean_chars, chunks = cells
        for value in (top1.split()[0], top3.split()[0], top10.split()[0], mrr, mean_chars, chunks):
            assert re.search(rf"(?<![\d.]){re.escape(value)}(?![\d.])", measured), (chunker, value)


def test_the_changelog_states_the_gate_and_the_unmoved_pdf_numbers():
    measured = section(entry("0.4.0"), "Measured")
    for phrase in (
        "0.760",
        "0.701",
        "53",
        "51",
        "scored once",
        "PDF",
        "do not move",
        "61 questions",
        "64 questions",
    ):
        assert phrase in measured, phrase


def test_the_changelog_known_limits_are_all_there():
    limits = section(entry("0.4.0"), "Known limits")
    for phrase in (
        "PDF tables",
        "LangExtract",
        "second opinion",
        "committed",
        "p501",
        "Revenue Procedure 2024-40",
        "table rows written as running text",
        "12 characters",
        "1.5",
        "repeated number",
        "single",
        "1,500",
        "table captions",
        "POSIX",
    ):
        assert phrase in limits, phrase


def test_the_changelog_names_the_limits_and_changes_of_the_fix_wave():
    version = entry("0.4.0")
    limits = section(version, "Known limits")
    for phrase in (
        "whole lines it touches",
        "plan B. Next",
        "`etc.`",
        "lines 5–5–lines 8–8",
        "Ordered-list numbers",
        "`X means …`",
        "5th of January 2026",
        "`A$`",
        "does not OCR or describe",
        "without a bound",
        "Give that file a larger `max_chars`",
    ):
        assert phrase in limits, phrase
    changed = section(version, "Changed")
    for phrase in (
        "200 to 4,000",
        "`[chunkin]`",
        "other than `[chunking]`",
        "`。！？｡؟۔`",
        "last whitespace",
        "Upgrading from 0.3",
        "pictures with no alt text or caption",
    ):
        assert phrase in changed or phrase in section(version, "Added"), phrase
    assert "override: --strategy NAME" in version
    assert "Files not read" in version


def test_the_readme_has_an_upgrade_section_and_the_vector_guide_points_to_it():
    assert "### Upgrading from 0.3" in README
    block = README.split("### Upgrading from 0.3")[1].split("\n### ")[0]
    for phrase in ("chunks_removed", "read once more", "OCR", "200 to 4,000", "embed the whole folder again"):
        assert phrase in block, phrase
    assert "(../README.md#upgrading-from-03)" in DOCS["vector-databases.md"]


def test_the_docs_say_which_schema_the_command_prints_and_which_scripts_a_chunk_names():
    assert "schema of one document's entry" in README
    assert "schema of one document's entry" in section(entry("0.4.0"), "Added")
    for text in (README, DOCS["chunking.md"]):
        assert "union of the scripts of the whole lines" in text
    row = next(line for line in DOCS["chunking.md"].splitlines() if line.startswith("| `scripts`"))
    assert "one script to a chunk" not in row and "usually one" in row
    assert "one script to a chunk" not in DOCS["roadmap.md"]


# --- the README ----------------------------------------------------------------------------------------------


def test_the_readme_keeps_its_0_4_sections():
    assert "versioned `0.3.0`" not in README
    assert "works on Linux and macOS only in 0.3" not in README
    for heading in (
        "## Metadata: `metadata.json`",
        "## Chunking strategies",
        "## Overrides: `ragnaroq.toml`",
        "## Measuring the chunks",
    ):
        assert heading in README, heading
    assert "evaluate references/chunking/generated --chunking" in README or "evaluate --chunking" in README


def test_the_readme_lists_the_strategies_with_the_rules_that_choose_them():
    for name in rules.STRATEGIES:
        assert f"`{name}`" in README, name
    for number in (
        f"{rules.SINGLE_MAX_CHARS:,}",
        str(rules.FAQ_MIN_PAIRS),
        f"{rules.FAQ_MIN_SHARE:.0%}",
        str(rules.NUMBERED_MIN),
        f"{rules.SECTIONED_MIN_CHARS:,}",
        f"{rules.TABLE_SHARE:.0%}",
    ):
        assert number in README, number
    for kind in ("spreadsheet", "slides", "data", "faq", "numbered", "sectioned", "prose"):
        assert f"`{kind}`" in README, kind


def _rule_phrases() -> list[str]:
    """The sentences of the rules tables, built from the constants, as the documents write them."""
    low, high = rules.MAX_CHARS_LIMITS
    return [
        f"at least {rules.FAQ_MIN_PAIRS} question-answer pairs, holding at least {rules.FAQ_MIN_SHARE:.0%} of the body text",
        f"at least {rules.NUMBERED_MIN} numbered paragraphs, or a proviso or an explanation with at least "
        f"{rules.NUMBERED_WITH_NOTE_MIN} numbered paragraphs",
        f"headings {rules.SECTIONED_MIN_DEPTH} or more levels deep, or at least {rules.SECTIONED_MIN_HEADINGS} headings "
        f"over at least {rules.SECTIONED_MIN_CHARS:,} characters",
        f"tables hold at least {rules.TABLE_SHARE:.0%} of the text",
        f"under {rules.SINGLE_MAX_CHARS:,} characters",
        f"a single table holding at least {rules.ONE_TABLE_SHARE:.0%} of the text",
        f"stretched up to {1 + rules.REFERENCE_OVERRUN} times",
        f"at most {rules.CHUNK_LIST_LIMIT} values",
        f"{low:,} to {high:,}",
        f"{rules.DEFAULT_MIN_CHARS}, or half of `max_chars` when that is less",
    ]


def _missing_phrases(text: str) -> list[str]:
    flat = " ".join(text.lower().split())
    return [phrase for phrase in _rule_phrases() if phrase not in flat]


@pytest.mark.parametrize("name", ["README.md", "chunking.md"])
def test_every_threshold_is_written_in_the_rules_tables_as_the_code_has_it(name):
    text = README if name == "README.md" else DOCS[name]
    if name == "chunking.md":  # the list limit is written in the README and the vector guide
        assert [p for p in _missing_phrases(text) if "values" not in p] == []
    else:
        assert _missing_phrases(text) == []


_THRESHOLDS = [
    ("SINGLE_MAX_CHARS", 1600),
    ("FAQ_MIN_PAIRS", 4),
    ("FAQ_MIN_SHARE", 0.5),
    ("NUMBERED_MIN", 4),
    ("NUMBERED_WITH_NOTE_MIN", 1),
    ("SECTIONED_MIN_DEPTH", 3),
    ("SECTIONED_MIN_HEADINGS", 5),
    ("SECTIONED_MIN_CHARS", 3500),
    ("TABLE_SHARE", 0.7),
    ("DEFAULT_MIN_CHARS", 150),
    ("MAX_CHARS_LIMITS", (100, 4000)),
    ("REFERENCE_OVERRUN", 0.3),
    ("CHUNK_LIST_LIMIT", 40),
    ("ONE_TABLE_SHARE", 0.9),
]


@pytest.mark.parametrize(("constant", "other"), _THRESHOLDS)
def test_changing_a_threshold_makes_the_doc_check_fail(monkeypatch, constant, other):
    assert _missing_phrases(README) == []
    monkeypatch.setattr(rules, constant, other)
    assert _missing_phrases(README) != []


def test_the_readme_gives_the_override_keys_and_limits():
    for word in ("strategy", "max_chars", "min_chars", "200 to 4,000", "half of", "--strategy", "fnmatch"):
        assert word in README, word
    assert set(overrides.KEYS) == {"strategy", "max_chars", "min_chars"}
    assert rules.MAX_CHARS_LIMITS == (200, 4000)


def test_the_readme_lists_every_chunk_key_and_the_list_limits():
    for key in METADATA_KEYS:
        assert f"`{key}`" in README, key
    assert f"{rules.CHUNK_LIST_LIMIT}" in README
    assert f"{rules.DOC_LIST_LIMIT:,}" in README
    assert '[""]' in README


def test_the_readme_and_chunking_say_how_scripts_and_headings_are_kept():
    for text in (README, DOCS["chunking.md"]):
        assert "Deva+Latn" in text
        assert "dominant script" in text
        assert "heading-only" in text
        assert "never cut by script" in text


@pytest.mark.parametrize("text", [README, DOCS["evaluating.md"]], ids=["README", "evaluating"])
def test_the_example_question_is_a_line_of_the_generated_questions_file(text):
    questions = [
        json.loads(line)
        for line in (ROOT / "references" / "chunking" / "generated.questions.jsonl")
        .read_text(encoding="utf8")
        .splitlines()
    ]
    shown = [json.loads(line) for line in text.splitlines() if line.startswith('{ "question"')]
    assert shown
    for example in shown:
        assert example in questions, example


def test_the_readme_has_a_note_on_the_timing_tests():
    for text in (README, DOCS["evaluating.md"]):
        assert "garbage collector" in text and "ratios" in text


# --- docs/chunking.md ----------------------------------------------------------------------------------------


def test_chunking_md_says_what_is_built():
    text = DOCS["chunking.md"]
    assert "1,200" in text
    assert "2,000" not in text
    assert "All About Tax" not in text
    built = text.split("\n## Later releases\n")[0]
    assert "## Next release" not in text and built != text
    assert "Ollama" not in built
    assert "whole sentences" in text
    assert "kept" in text and "blocked" in text and "excluded" in text
    for name in rules.STRATEGIES:
        assert f"**{name}**" in text, name
    assert "include_flagged" not in text
    assert "ragnaroq plan --accept" not in built
    later = " ".join(text.split("\n## Later releases\n")[1].split("\n## ")[0].split())
    for phrase in (
        "0.4.1 took the first part",
        "`issuer`, `parties`",
        "A second opinion on the plan",
        "comes later",
    ):
        assert phrase in later, phrase


# --- docs/vector-databases.md --------------------------------------------------------------------------------


def test_the_vector_database_guide_names_every_key_and_each_filter():
    text = DOCS["vector-databases.md"]
    for key in METADATA_KEYS:
        assert f"`{key}`" in text, key
    for needle in (
        "$in",
        "$contains",
        "MatchAny",
        "?|",
        '[""]',
        "jsonb",
        "trychroma.com/changelog/metadata-arrays",
    ):
        assert needle in text, needle
    for key in LIST_KEYS:
        assert key in text
    assert f"at most {rules.CHUNK_LIST_LIMIT} values" in text
    assert "re-chunked" in text
    assert "no nulls" in text or "never null" in text


# --- docs/roadmap.md and docs/evaluating.md ------------------------------------------------------------------


def test_evaluating_md_describes_the_chunking_evaluation():
    text = DOCS["evaluating.md"]
    for needle in (
        "evaluate --chunking",
        "BM25",
        "k1",
        "1.2",
        "b 0.75",
        "whitespace",
        "top 1",
        "MRR",
        "held-out",
    ):
        assert needle in text, needle


# --- the documents are true of the code ---------------------------------------------------------------------


@pytest.mark.parametrize("name", ["README.md", "CHANGELOG.md", *DOCS])
def test_relative_links_resolve(name):
    path = ROOT / name if name in ("README.md", "CHANGELOG.md") else ROOT / "docs" / name
    for target in re.findall(r"\]\(((?!https?:|#|mailto:)[^)\s]+)\)", path.read_text(encoding="utf8")):
        assert (path.parent / target.split("#")[0]).exists(), (name, target)


def test_no_document_names_an_application():
    references = (ROOT / "references" / "README.md").read_text(encoding="utf8")  # linked from the docs
    for text in (README, CHANGELOG, references, *DOCS.values()):
        assert "All About Tax" not in text
        assert "allabouttax" not in text.lower()


def test_the_demo_folder_scores_ok_on_every_exact_file(tmp_path, capsys):
    code = main(["evaluate", str(ROOT / "references" / "demo"), "--out", str(tmp_path / "demo")])
    printed = json.loads(capsys.readouterr().out)
    assert code == 0
    assert printed["exact"]["failed"] == [] and printed["exact"]["ok"] == printed["exact"]["files"]


# --- fix round 1: the docs state what the code does -----------------------------------------------------------


def _strategy_helpers():
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    import test_strategies

    return test_strategies.chunks_of_md


def test_a_chunk_can_run_over_max_chars_in_three_more_ways_and_the_docs_say_so():
    chunks_of_md = _strategy_helpers()
    sentence = "The officer reviews each claim carefully. "
    table = "| a | b |\n|---|---|\n| 1 | 2 |\n"
    kwargs = {"max_chars": 300, "min_chars": 0}
    # headings that trail the last piece
    trailing = chunks_of_md("# One\n\n" + sentence * 7 + "\n\n## " + "T" * 100, "sentences", **kwargs)
    # headings carried onto a table piece
    onto_table = chunks_of_md("# One\n\n## " + "H" * 290 + "\n\n## Next\n\n" + table, "sentences", **kwargs)
    # a lead (the carried heading) with its first sentence, which does not fit beside it
    lead = chunks_of_md("# A\n\n## " + "H" * 280 + "\n\n" + sentence * 3, "sections", **kwargs)
    assert any(c["metadata"]["chars"] > 300 for c in trailing)
    assert any(c["metadata"]["chars"] > 300 and c["metadata"]["kind"] == "table" for c in onto_table)
    assert any(c["metadata"]["chars"] > 300 and c["metadata"]["kind"] == "text" for c in lead)
    for text in (README, DOCS["chunking.md"]):
        size = re.search(r"\*\*(?:Size|Maximum)\.\*\*.*", text).group()
        assert "trailing headings" in size or "trail the last piece" in size
        assert "table piece" in size
        assert "first sentence" in size and "lead" in size
        assert "own length" in size
    assert "trail the last piece" in entry("0.4.0")


def test_the_default_min_chars_is_200_or_half_of_a_small_max_chars():
    _strategy_helpers()
    import test_strategies as ts

    assert rules.DEFAULT_MIN_CHARS == 200
    document = ts.md("# A\n\nWord. " * 100)
    assert ts.plan(document, "sentences", max_chars=200).parameters["min_chars"] == 100
    assert ts.plan(document, "sentences", max_chars=800).parameters["min_chars"] == 200
    for text in (README, DOCS["chunking.md"], entry("0.4.0")):
        assert "200, or half of `max_chars` when that is less" in text


def test_the_vector_guide_gives_normalised_references_as_the_code_writes_them():
    from ragnaroq.semantic.find import references

    values = [m.value for m in references("under section 10(46) and Notification No. 1/2026")]
    assert values == ["section 10(46)", "notification 1/2026"]
    row = next(line for line in DOCS["vector-databases.md"].splitlines() if line.startswith("| `references`"))
    for value in values:
        assert f"`{value}`" in row, value
    assert "Notification No." not in row


def test_a_trailing_heading_in_another_script_makes_a_two_script_chunk_and_the_docs_say_so():
    chunks_of_md = _strategy_helpers()
    sentence = "The officer reviews each claim carefully. "
    chunks = chunks_of_md("# One\n\n" + sentence * 8 + "\n\n## नमस्ते दुनिया", "sentences", max_chars=400)
    mixed = [c for c in chunks if c["metadata"]["scripts"] == "Deva+Latn"]
    assert len(mixed) == 1 and mixed[0]["metadata"]["kind"] == "text"
    assert mixed[0]["text"].endswith("नमस्ते दुनिया")
    for text in (README, DOCS["chunking.md"], entry("0.4.0"), DOCS["vector-databases.md"]):
        assert "These are the only chunks that name more than one" not in text
        assert "Tables and heading-led chunks are the only chunks that name more than one" not in text
        assert "No other chunk mixes scripts" not in text
    for text in (README, DOCS["chunking.md"], entry("0.4.0")):
        assert "trails the last run" in text
