"""Release 0.7.7, damaged files that say what is wrong with them, and a memory limit that holds on macOS. The version,
and the documents that describe the release, checked against the code and the stored reports they quote. The changelog
keeps the entries of 0.7.6, 0.7.5, 0.7.4, 0.7.3, 0.7.2, 0.7.1, 0.7.0, 0.6.2, 0.6.1, 0.6.0.post1, 0.6.0, 0.4.2, 0.4.1
and 0.4.0, and their tests stay below."""

import ast
import dataclasses
import io
import json
import math
import re
import shlex
import sys
import tomllib
import typing
from pathlib import Path

import pytest
import test_chunking_v2
import test_names
import test_names_stage
import test_readers_docx
import test_readers_pptx
from reportlab.pdfgen import canvas

import ragnaroq
from ragnaroq import (
    Config,
    Policy,
    decisions,
    folder,
    footnotes,
    furniture,
    jobs,
    keyword,
    native,
    pipeline,
    status,
)
from ragnaroq.chunkeval import bm25 as serve_bm25
from ragnaroq.cli import main
from ragnaroq.config import RULE_VERSIONS, NamesSettings
from ragnaroq.export.chunks import CHUNK_VERSION, LIST_KEYS, METADATA_KEYS, NAME_KEYS
from ragnaroq.folder import MANIFEST_VERSION, READABLE_MANIFESTS, Manifest
from ragnaroq.model import SCHEMA_VERSION, Document, Properties, Table
from ragnaroq.nameeval import load_labels
from ragnaroq.readers import READING_VERSIONS, _build
from ragnaroq.semantic import find, namer, names, overrides, places, rules, stage
from ragnaroq.semantic.model import METADATA_VERSION, PlaceKind
from ragnaroq.serve import embed, fusion
from ragnaroq.serve import filters as serve_filters
from ragnaroq.serve import index as serve_index
from ragnaroq.serve import mcp as serve_mcp
from ragnaroq.serve import search as serve_search
from ragnaroq.validators import check_dates

VERSION = "0.7.7"  # the package version, and the version the README and the status page give
DECIDED = "0.7.6"  # what a person decided, and large folders in less memory; its entry is kept as history
ONCE = "0.7.5"  # a repeated text once in a search; its entry is kept as history
MOVES = "0.7.4"  # files that move, copies, and the pictures of a page; its entry is kept as history
STAYS = "0.7.3"  # settings that stay, files left out, rules that judge again; its entry is kept as history
LOWERED = "0.7.2"  # the font Symbol and lowered numbers, not in PDFs; its entry is kept as history
RAISED = "0.7.1"  # raised numbers and Word's hyphen, in files that are no PDFs; its entry is kept as history
LAYOUT = "0.7.0"  # the text of a PDF in the order it is read; its entry is kept as history
FASTER = "0.6.2"  # the same output, read faster; its entry is kept as history
FIXES = "0.6.1"  # four fixes and the chunking rules version 3; its entry is kept as history
POST = "0.6.0.post1"  # the code of 0.6.0, uploaded again with the new README; its entry is kept as history
RELEASE = "0.6.0"  # the release of search, embeddings and the MCP server, whose entry the tests below check
# The stamp of the chunks, the metadata and the manifest. A format's stamp changes only when the format does, and
# these are still those of 0.4.2. That of document.json rose in 0.7.0, which added fields to it.
FORMAT = "0.4.2"
DOCUMENT_FORMAT = LAYOUT
PREVIOUS = "0.4.2"  # the release before, whose changelog entry is kept as history
NAMES_RELEASE = "0.4.1"  # the release of the names stage, whose changelog entry is kept as history
ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
# Every user doc, keyed by file name, so the guards on application names, rulings and links cover them all.
DOCS = {path.name: path.read_text(encoding="utf8") for path in sorted((ROOT / "docs").glob("*.md"))}
# The README is a user guide; the reference it held moved into these pages of docs/.
NAMES_DOC = DOCS.get("names.md", "")  # the names stage: issuer and parties
UPGRADING = DOCS.get("upgrading.md", "")  # each upgrade, newest first
STATUS = DOCS.get("status.md", "")  # the version and the state of every part
OUTPUT = DOCS.get("output.md", "")  # what it writes: the files of a document and every chunk key
CHUNKING = DOCS.get("chunking.md", "")  # the strategies, the rules that choose them, and the overrides
# The README's links that must work on PyPI too are absolute, to the repository's main branch.
BLOB = "https://github.com/pTidke/ragnaroq/blob/main/"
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


def test_the_version_is_0_7_7_everywhere_the_package_version_appears():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["version"] == ragnaroq.__version__ == VERSION
    # what records the version that wrote it: a document's engine, the manifest, a vector index and the server
    assert (
        _build.__version__
        == pipeline.__version__
        == serve_index.__version__
        == serve_mcp.__version__
        == VERSION
    )
    assert Manifest().ragnaroq == VERSION
    assert f"Version {VERSION}:" in README
    for version in (VERSION, DECIDED, ONCE, MOVES, STAYS, LOWERED, RAISED, LAYOUT, FASTER, FIXES, POST, RELEASE):
        assert entry(version).startswith(f"## {version} — ")


def test_a_format_is_stamped_anew_only_when_it_changes():
    # the chunks, the metadata and the manifest keep their form; document.json has new fields since 0.7.0
    assert CHUNK_VERSION == METADATA_VERSION == MANIFEST_VERSION == FORMAT
    assert SCHEMA_VERSION == DOCUMENT_FORMAT == LAYOUT
    assert Manifest().schema_version == FORMAT
    # a 0.4.2 index is read as it is; an older one is upgraded, and its last manifest still says what changed
    assert READABLE_MANIFESTS == ("0.3.0", "0.4.0", NAMES_RELEASE, FORMAT)
    # what decides that every file is read again: the PDF reader and every trust rule are new
    assert rules.CHUNKING_VERSION == "4"
    assert READING_VERSIONS["pdf"] == "3"
    assert set(RULE_VERSIONS.values()) == {"0.7"} and Config().policy.version == "0.7"
    # the vector index is a format of its own, with its own stamp
    assert serve_index.INDEX_VERSION == "1"
    # 0.7.1 and 0.7.2 changed what is read from five formats, and no format: every stamp stays
    for version in (LOWERED, RAISED):
        changed = flat(section(entry(version), "Changed"))
        assert (
            f"**The package version is {version}, and no format changes:** `document.json` stays "
            f"`{DOCUMENT_FORMAT}`, and the chunks, the metadata and the manifest `{FORMAT}`." in changed
        )
    # 0.7.3 and 0.7.4 added keys to the manifest and kept the stamp, as 0.6.2 did; 0.7.5 changed the keyword index
    # only, and 0.7.6 and 0.7.7 no form at all
    for version in (VERSION, DECIDED, ONCE, MOVES, STAYS):
        changed = flat(section(entry(version), "Changed"))
        assert (
            f"**The package version is {version}, and the format stamps stay:** `document.json` "
            f"`{DOCUMENT_FORMAT}`, and the chunks, the metadata and the manifest `{FORMAT}`." in changed
        )
    changed = flat(section(entry(LAYOUT), "Changed"))
    for phrase in (
        f"The versions of the PDF reading ({READING_VERSIONS['pdf']}), of the chunking rules "
        f"({rules.CHUNKING_VERSION}) and of all four trust rules ({Config().policy.version}) rise",
        f"`document.json` is versioned `{DOCUMENT_FORMAT}`; an older one still loads",
        f"The chunks, the metadata and the manifest keep their form and their stamp, `{FORMAT}`",
    ):
        assert phrase in changed, phrase
    assert len(RULE_VERSIONS) == 4
    changed = flat(section(entry(RELEASE), "Changed"))
    assert "A format's stamp changes only when the format does." in changed
    assert (
        f"The package version is {RELEASE}, and the format stamps stay `{FORMAT}`: the `document.json` schema, "
        "the chunk format, the metadata format and the manifest" in changed
    )
    assert f"The vector index has its own stamp, `index_version` `{serve_index.INDEX_VERSION}`" in changed
    # 0.6.2 added two keys to an entry of the manifest and kept the stamp: a last manifest with another stamp
    # lists every chunk as changed, and an entry with nothing to say in them is written without them
    changed = flat(section(entry(FASTER), "Changed"))
    assert (
        f"The package version is {FASTER}, and the format stamps stay `{FORMAT}`,** the manifest's included"
        in changed
    )
    assert "A manifest with another stamp would have listed every chunk of the folder" in changed
    written = folder.FileEntry(path="a.pdf", file_id="1", status="ok")
    assert not {"retry", "ocr_limit"} & written.model_dump().keys()


def test_no_document_or_version_names_a_release_that_is_not_out():
    """The next patch of every line of releases, and the next line. They are found from the changelog, so no
    release has to edit this test."""
    out = [tuple(map(int, found)) for found in re.findall(r"(?m)^## (\d+)\.(\d+)\.(\d+)\b", CHANGELOG)]
    assert max(out) == tuple(map(int, VERSION.split(".")))
    last: dict[tuple[int, int], int] = {}
    for major, minor, patch in out:
        last[major, minor] = max(patch, last.get((major, minor), 0))
    major, minor = max(last)
    later = [f"{major}.{minor + 1}.0", *(f"{line[0]}.{line[1]}.{patch + 1}" for line, patch in last.items())]
    assert len(later) == len(last) + 1 and later[0] not in later[1:]
    texts = {"README.md": README, "CHANGELOG.md": CHANGELOG, **DOCS}
    for name, text in texts.items():
        for one in later:
            assert not re.search(rf"(?<![\d.]){re.escape(one)}(?![\d])", text), (name, one)


def test_a_0_4_0_document_still_loads_and_is_restamped():
    field = Document.model_fields["schema_version"]
    older = ("0.1.0", "0.2.0", "0.3.0", "0.4.0", NAMES_RELEASE, FORMAT)
    assert typing.get_args(field.annotation) == (*older, DOCUMENT_FORMAT)
    assert field.description == (
        f'The contract version. A stored "0.1.0" to "{FORMAT}" document loads, and is restamped '
        f'"{DOCUMENT_FORMAT}".'
    )
    stored = json.loads(
        (ROOT / "tests" / "fixtures" / "index_0_4" / "state" / "files")
        .joinpath("6ed40384-6cdc-53c3-85be-e31563448005", "document.json")
        .read_text(encoding="utf8")
    )
    assert stored["schema_version"] == "0.4.0"
    assert Document.model_validate(stored).schema_version == DOCUMENT_FORMAT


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


def test_the_pypi_page_summary_is_the_readmes_opening_and_its_links_lead_somewhere():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    summary = project["description"]
    assert summary.startswith("Turn ") and summary.endswith(".") and "\n" not in summary
    # the summary under the title on PyPI says what the README's first paragraph says, without its aside
    opening = flat(README.split("\n\n")[2]).replace("**", "")
    assert opening.startswith("The end of bad RAG. RAGnaroq turns ")
    what, how = summary.removeprefix("Turn ").removesuffix(".").split(", with ")
    assert what in opening and f", with {how}." in opening
    urls = project["urls"]
    assert list(urls) == ["Documentation", "Repository", "Issues", "Changelog", "Roadmap"]
    repository = "https://github.com/pTidke/ragnaroq"
    assert urls["Repository"] == repository and urls["Issues"] == f"{repository}/issues"
    assert urls["Documentation"] == f"{repository}#documentation" and "\n## Documentation\n" in README
    for name in ("Changelog", "Roadmap"):
        assert urls[name].startswith(BLOB) and (ROOT / urls[name].removeprefix(BLOB)).is_file(), name
    # the classifiers say only what pyproject.toml says elsewhere: Python 3.12 and later, no licence classifier
    # beside the SPDX licence
    assert "Programming Language :: Python :: 3.12" in project["classifiers"]
    assert project["requires-python"] == ">=3.12"
    assert not any(c.startswith("License ::") for c in project["classifiers"])


def test_the_changelog_of_0_7_1_says_what_it_changed_and_fixed():
    changed, fixed, limits = (
        flat(section(entry(RAISED), title)) for title in ("Changed", "Fixed", "Known limits")
    )
    # a raised number, as the rule that the five readers share writes it, and as an amount is found in it
    for before, raised, written in (("5,000", "1", "5,000¹"), ("10", "6", "10⁶"), ("$5", "99", "$5⁹⁹")):
        assert footnotes.written([(before, False), (raised, True)]) == written
    assert "`5,000¹` and `10⁶`, not `5,0001` and `106`" in changed
    assert [found.value["amount"] for found in find.amounts("$5⁹⁹")] == [5.99]
    assert "a price written as `$5<sup>99</sup>` is 5.99 and no longer 599" in changed
    # whatever else is raised stays as the file has it
    for before, raised in (("2024", "a"), ("21", "st"), ("2024", "[1]"), ("2024 ", "1")):
        assert footnotes.written([(before, False), (raised, True)]) == before + raised
    assert "the letters of `2024a` and `21st`, a number in brackets and a number after a blank" in changed
    # the versions that make a file be read again: five rose, and the others are those of 0.7.0. Since then
    # the same five but that of PDFs have risen once more, for lowered numbers and for text in a font such as Symbol
    assert READING_VERSIONS == {
        "pdf": "3",
        **dict.fromkeys(("docx", "html", "md", "pptx"), "4"),
        "xlsx": "3",
        **dict.fromkeys(("json", "xml"), "2"),
        "csv": "1",
    }
    for phrase in (
        "`docx`, `html`, `md` and `pptx` from 2 to 3, and `xlsx` from 1 to 2",
        "reuses every PDF, CSV, JSON and XML file",
        "`ragnaroq index FOLDER --dry-run` says so beforehand",
        "goes from `ok` to `review`",
    ):
        assert phrase in changed, phrase
    # Word's hyphen, its tab and its symbols, read from a file as the entry says they are
    run, sym = test_readers_docx.run, test_readers_docx.sym
    body = (
        "<w:p><w:r><w:t>FY 2024</w:t><w:noBreakHyphen/><w:t>25 rate</w:t></w:r></w:p>"
        '<w:p><w:r><w:t>Total 2024</w:t><w:ptab w:relativeTo="margin" w:alignment="right" w:leader="none"/>'
        "<w:t>5,000</w:t></w:r></w:p>"
        "<w:p>" + run("5") + sym("Arial", "00D7") + run("6 boxes") + "</w:p>"
        "<w:p>" + run("5") + sym("Wingdings", "F0FC") + run("6 boxes") + "</w:p>"
    )
    lines = list(test_readers_docx.read_docx(test_readers_docx.docx_bytes(body)).document.lines())
    assert [line.text for line in lines] == ["FY 2024-25 rate", "Total 2024 5,000", "5×6 boxes", "5�6 boxes"]
    assert [line.status for line in lines] == ["accepted", "accepted", "accepted", "flagged"]
    assert [flag.rule for flag in lines[3].flags] == ["docx.symbol", "encoding.unmapped"]
    assert "Wingdings F0FC" in lines[3].flags[0].message
    assert [found.value for found in find.periods(lines[0].text)] == ["2024-04-01/2025-03-31"]
    for phrase in (
        "`FY 2024‑25 rate` read `FY 202425 rate`, accepted. It is read as a plain hyphen, `FY 2024-25 rate`",
        "`Total 2024` and `5,000` read `Total 20245,000`. It parts them as a tab does, `Total 2024 5,000`",
        "so `5×6 boxes` read `56 boxes`, accepted",
        "is written as `�`, and its line carries the new flag `docx.symbol`, which names the font and the code, "
        "and `encoding.unmapped`, and is not accepted",
        "`Mexico.1`. It ends in `Mexico.¹` now",
    ):
        assert phrase in fixed, phrase
    # what is still read wrongly, and accepted, is said beside the fixes
    for phrase in ("so `5 μg` reads `5 mg`", "is flagged and not read", "reads `21⁄2`", "(U+2011)"):
        assert phrase in limits, phrase
    assert "(docs/limits.md#other-files)" in section(entry(RAISED), "Known limits")
    assert "\n## Other files\n" in DOCS["limits.md"]


def test_the_documents_say_how_text_in_a_font_with_codes_of_its_own_is_read():
    """Word and PowerPoint are read by the font since 0.7.2, and Excel and HTML are not: both are said."""
    from ragnaroq import symbols
    from ragnaroq.readers import read_bytes

    limits, works = flat(DOCS["limits.md"]), flat(DOCS["how-it-works.md"])
    run, sym, font = test_readers_docx.run, test_readers_docx.sym, test_readers_docx.font
    body = (
        "<w:p>" + run("5 ") + run("m", font("Symbol")) + run("g") + "</w:p>"
        "<w:p>" + run("5 ") + sym("Symbol", "F0B4") + run(" 6") + "</w:p>"
        "<w:p>" + run("Paid ") + run("\u00fc", font("Wingdings")) + "</w:p>"
        "<w:p>" + sym("Symbol", "F0D2") + run(" and ") + sym("Symbol", "F0E6") + "</w:p>"
    )
    lines = list(test_readers_docx.read_docx(test_readers_docx.docx_bytes(body)).document.lines())
    assert [line.text for line in lines] == ["5 \u03bcg", "5 \u00d7 6", "Paid \ufffd", "\ufffd and \ufffd"]
    assert [line.status for line in lines] == ["accepted", "accepted", "flagged", "flagged"]
    assert [flag.rule for flag in lines[2].flags] == ["docx.symbol", "encoding.unmapped"]
    assert "Wingdings 00FC" in lines[2].flags[0].message
    assert len(symbols.SYMBOL) == 160
    assert [symbols.SYMBOL[code] for code in (0x44, 0x57, 0x6D)] == ["\u0394", "\u03a9", "\u03bc"]
    assert symbols.shown("Symbol", "\u00a0") == "\u00a0"
    # what the file does not settle is marked: a hint in Word, and two fonts on a run of a slide
    hinted = '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol" w:hint="eastAsia"/></w:rPr>'
    unsure = "<w:p>" + run("2 \u00d7 3", hinted) + "</w:p>"
    (line,) = test_readers_docx.read_docx(test_readers_docx.docx_bytes(unsure)).document.lines()
    assert line.text == "2 \ufffd 3" and line.status == "flagged"
    deck = test_readers_pptx.new_deck("Steps")
    arrow = test_readers_pptx.set_in("\u00e0", sym="Wingdings")
    both = test_readers_pptx.set_in("m", "Arial", sym="Symbol")
    shape = test_readers_pptx.sp("Body", f"<a:p>{arrow}</a:p>", f"<a:p>{both}</a:p>")
    test_readers_pptx.add(deck.slides[0], shape)
    slide = list(test_readers_pptx.read_pptx(test_readers_pptx.save(deck)).document.lines())[1:]
    assert [line.text for line in slide] == ["\ufffd", "\ufffd"]
    assert all("pptx.symbol" in [flag.rule for flag in line.flags] for line in slide)
    for phrase in (
        "Three codes are the Greek letters `\u0394`, `\u03a9` and `\u03bc`",
        "A blank that never breaks, typed in such a font, is a blank",
        "a character beyond ASCII in a run with a hint (`w:hint`)",
        "on a slide a run that names one font for its Latin text and another for its symbols",
        "as PowerPoint names Wingdings for its own arrow and keeps the arrow as `\u00e0`",
        "the code of `m` draws `\u03bc` in Symbol",
        "which gives a character for 160 of its codes",
        "`5 mg` with its `m` in Symbol reads `5 \u03bcg`",
        "a `\u00d7` that Word takes from Symbol by its code (`w:sym`) reads `\u00d7`",
        "a tick of Wingdings, typed as `\u00fc`, reads `\ufffd`",
        "flagged `docx.symbol` or `pptx.symbol`, which names the font and the code, and `encoding.unmapped`, and "
        "is not accepted",
        "the pieces of tall brackets, and `\u00ae`, `\u00a9` and `\u2122`",
    ):
        assert phrase in limits, phrase
    for phrase in (
        "an `m` in Symbol is read as `\u03bc`",
        "its line is flagged `docx.symbol` or `pptx.symbol` and not accepted ([the limits](limits.md#other-files))",
    ):
        assert phrase in works, phrase
    # the versions that make Word and PowerPoint files be read again for it
    assert READING_VERSIONS["docx"] == READING_VERSIONS["pptx"] == "4"
    assert "| docx, html, md, pptx `4`; pdf, xlsx `3`; json, xml `2`; csv `1` |" in DOCS["architecture.md"]
    # where the font is not looked at, the letter is read and accepted: this is said as a limit
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active["A1"] = "\u00fc"
    book.active["A1"].font = openpyxl.styles.Font(name="Wingdings")
    buffer = io.BytesIO()
    book.save(buffer)
    page = b'<html><body><p>5 <font face="Symbol">m</font>g</p></body></html>'
    for data, name, text in ((buffer.getvalue(), "a.xlsx", "\u00fc"), (page, "a.html", "5 mg")):
        (line,) = read_bytes(data, name, Config()).document.lines()
        assert (line.text, line.status, line.flags) == (text, "accepted", [])
    for phrase in (
        "a cell in Wingdings that holds `\u00fc` reads `\u00fc`",
        '`<font face="Symbol">m</font>` reads `m`',
        "On a slide only the font that a run names for itself counts",
    ):
        assert phrase in limits, phrase


def test_the_documents_say_how_a_lowered_number_and_a_fraction_are_written():
    """Since 0.7.2 the readers of files write them as the file sets them. The page of a PDF is as it was."""
    import test_footnotes

    limits, works = flat(DOCS["limits.md"]), flat(DOCS["how-it-works.md"])
    low = footnotes.LOWERED
    for parts, written in (
        ([("5", False), ("10", low)], "5\u2081\u2080"),
        ([("log", False), ("2", low), ("8", False)], "log\u20828"),
        ([("H", False), ("2", low), ("O", False)], "H2O"),
        ([("2", False), ("1", True), ("\u2044", False), ("2", low)], "2\u00b9\u2044\u2082"),
        ([("1", True), ("\u2044", False), ("2", low)], "1\u20442"),
    ):
        assert footnotes.written(parts) == written
        assert f"`{written}`" in limits, written
    for parts in (
        [("2", False), ("1\u2044", True), ("2", low)],
        [("2", False), ("1", True), ("\u20442", low)],
    ):
        assert footnotes.written(parts) == "2\u00b9\u2044\u2082"
    for phrase in (
        "A lowered number is written in subscript digits where it would run into a number, right after a digit or "
        "right before one: `5\u2081\u2080` and `log\u20828`",
        "One that touches no digit stays where it is (`H2O`)",
        "A fraction right after a whole number is written with its halves as the file sets them, "
        "`2\u00b9\u2044\u2082`, whichever half its slash is set with; by itself it stays plain, `1\u20442`",
        "On the page of a PDF a lowered digit and the halves of a fraction are read in place",
    ):
        assert phrase in limits, phrase
    for phrase in (
        "it is written in subscript digits: `5\u2081\u2080`, not `510`",
        "keeps its halves raised and lowered: `2\u00b9\u2044\u2082`, not `21\u20442`",
    ):
        assert phrase in works, phrase
    # the page of a PDF, where the limit says what is read
    for parts, read in (
        (("5", ("10", 6, -2), " is"), "510"),
        (("2", ("1", 6, 4), "\u2044", "2"), "21\u20442"),
        (("10", ("6", 6, 4), "/s"), "106/s"),
    ):
        text, chars = test_footnotes.line(*parts)
        assert footnotes.marked(text, chars)[0].split()[0] == read
        assert f"`{read}`" in limits, read
    # the versions that make the files of these five formats be read again for it
    assert [READING_VERSIONS[name] for name in ("docx", "html", "md", "pptx", "xlsx")] == [
        "4",
        "4",
        "4",
        "4",
        "3",
    ]
    assert "| docx, html, md, pptx `4`; pdf, xlsx `3`; json, xml `2`; csv `1` |" in DOCS["architecture.md"]


def test_the_changelog_of_0_7_1_gives_the_upgrade_as_it_was_measured():
    measured = flat(section(entry(RAISED), "Measured"))
    # the folder: the demo files without their answer keys, the names tuning folder, and files made for it
    demo = [path for path in (ROOT / "references" / "demo").iterdir() if not path.name.endswith(".jsonl")]
    tuning = [path for path in (ROOT / "references" / "names" / "tuning").rglob("*") if path.is_file()]
    like_the_speed_set, made = 40, 5
    files = len(demo) + len(tuning) + like_the_speed_set + made
    read_again, pdfs, exact, pictures = 74, 25, 4, 2  # the two pictures of the demo folder are not read
    assert files == read_again + pdfs + exact + pictures == 105
    listed, differed = 966, 5
    for phrase in (
        f"A folder of {files} files that {LAYOUT} had indexed",
        f"{like_the_speed_set} files like those of the speed set, and five made with",
        f"read its {read_again} Word, HTML, Markdown, PowerPoint and Excel files again and reused the {pdfs} "
        f"PDFs and the {exact} CSV, JSON and XML files, in 3 seconds on 4 CPUs",
        f"listed the {read_again} files and their {listed} chunks, none added and none removed",
        f"Five chunks differed, one in each of the five files made for it, and the other {listed - differed} "
        "were the same to the byte",
        "the run after it reads nothing and lists nothing",
    ):
        assert phrase in measured, phrase
    block = flat(_upgrade(LAYOUT))
    assert (
        f"A folder of {files} files that {RAISED} upgraded listed the {listed} chunks of its {read_again} files "
        f"of those formats: none was added or removed, and {differed} differed" in block
    )


def test_the_changelog_of_0_7_7_says_what_it_added_changed_and_fixed():
    added, changed, fixed, limits = (
        flat(section(entry(VERSION), title)) for title in ("Added", "Changed", "Fixed", "Known limits")
    )
    for phrase in ("Python 3.13 and 3.14", "on macOS with Python 3.12 and 3.14", "`tests/test_fuzz_readers.py`"):
        assert phrase in added, phrase
    default = f"{Config().page_memory_mb:,} MB by default"
    for phrase in (
        "**On a Mac, `--page-memory-mb` now holds.**",
        default,
        "`budget.page-memory`, `file.memory` or `reader.killed`",
        "No version of the reading, of the trust rules, of the chunking or of the keyword index is raised",
        f"the first run of {VERSION} on a folder of {DECIDED} reads, judges and cuts no file again",
        "(docs/upgrading.md#upgrading-from-076)",
    ):
        assert phrase in changed, phrase
    for phrase in (
        # each rule that a damaged file now names, where the run gave the name of a Python error
        "`pptx.invalid`",
        "`xlsx.invalid`",
        "`file.zip-invalid`",
        "`xml.encoding`",
        "`json.half-character`",
        "`1e99999999999999999999`",
        "damaged or cut short",
        # a reader that needs more stack when its memory is full
        "The worker now takes the 8 MB of address space for its stack before the limit is set",
        # and a reader that the system ended, on every system
        "`reader.killed`",
        "raising `--page-memory-mb` reads it again",
    ):
        assert phrase in fixed, phrase
    for phrase in (
        "with `--fresh`",
        "On Windows nothing limits the memory",
        "GBK",
        "the square of its length",
        "Intel",
    ):
        assert phrase in limits, phrase
    assert "(docs/limits.md)" in section(entry(VERSION), "Known limits")


def test_the_changelog_of_0_7_7_gives_the_upgrade_as_it_was_measured():
    measured, block = flat(section(entry(VERSION), "Measured")), flat(_upgrade(DECIDED))
    for phrase in (
        f"The folder of 110 files of the measurement of {MOVES}",
        "reused all 108 files that are read, in 0.5 seconds on 4 CPUs",
        "left the 1,791 chunks, the metadata and the keyword index the same to the byte",
        "read again with `--fresh`, OCR included, they came out the same to the byte",
        f"{DECIDED} read nothing, in 0.5 seconds",
        # a new environment: a newer library that reads PDFs, and another Python
        "with pypdfium2 5.16.1 in place of 5.16.0",
        "From Python 3.12 to 3.14, with the same libraries",
        # seven files, one for each fault of the readers that is mended
        "reused the seven as they were, and with `--fresh` read two of them",
        "35,000 damaged files",
    ):
        assert phrase in measured, phrase
    for phrase in ("A folder of 110 files took 0.5 seconds", f"{DECIDED} read nothing, in 0.5 seconds"):
        assert phrase in block, phrase


def test_the_changelog_of_0_7_6_says_what_it_added_and_changed():
    added, changed, limits = (
        flat(section(entry(DECIDED), title)) for title in ("Added", "Changed", "Known limits")
    )
    for phrase in (
        "`ragnaroq review FOLDER`",
        f"`{decisions.REVIEW}`",
        "Each stands behind a `#`, so nothing is accepted by accident",
        "`seen = true`",
        "an entry is applied only while the item still reads as it did",
        f"a reading whose `source` is `{decisions.PERSON}`",
        "every other reading stays",
        "`decisions` and `decisions_error`",
        "(docs/commands.md#ragnaroq-review)",
        "(docs/output.md#what-a-person-decided)",
    ):
        assert phrase in added, phrase
    assert {"decisions", "decisions_error"} <= status.Status.model_fields.keys()
    for phrase in (
        "one document at a time",
        "to the byte",
        "`list_documents`",
        "No version of the reading, of the trust rules, of the chunking or of the keyword index is raised",
        f"the first run of {DECIDED} on a folder of {ONCE} reads, judges and cuts no file again",
        "(docs/upgrading.md#upgrading-from-075)",
    ):
        assert phrase in changed, phrase
    for phrase in (
        "A wrong cell of a table cannot be corrected",
        "can number its lines otherwise",
        "`chunks_changed` lists every chunk of a file",
        f"{ONCE} and older do not know the file",
        "There is no screen for it yet",
    ):
        assert phrase in limits, phrase
    assert "(docs/limits.md)" in section(entry(DECIDED), "Known limits")


def test_the_changelog_of_0_7_6_gives_the_upgrade_as_it_was_measured():
    measured, block = flat(section(entry(DECIDED), "Measured")), flat(_upgrade(ONCE))
    for phrase in (
        f"The folder of 110 files of the measurement of {MOVES}",
        "reused all 108 files that are read, in 0.5 seconds on 4 CPUs",
        "left the 1,791 chunks, the metadata and the keyword index the same to the byte",
        f"{ONCE} read nothing, in 0.6 seconds",
        # every entry taken as `ragnaroq review` prints it
        "45 of the 108 files need a person, with 522 items",
        "judged the 45 files in 1.7 seconds, read none",
        "1,791 chunks `accepted`, where 1,546 were",
        "gave the first chunks and metadata again, to the byte",
    ):
        assert phrase in measured, phrase
    for phrase in ("A folder of 110 files took 0.5 seconds", f"{ONCE} read nothing, in 0.6 seconds"):
        assert phrase in block, phrase


def test_the_changelog_of_0_7_6_copies_the_report_on_a_folder_of_20000_files():
    report = json.loads((RESULTS / "2026-12-large-folder.json").read_text(encoding="utf8"))["steps"]
    measured = flat(section(entry(DECIDED), "Measured"))
    before, after = (report[version]["20000"][0] for version in (ONCE, f"after {ONCE}"))  # seconds and MiB
    runs = ("first run", "nothing to do", "one file edited")
    for costs, low, high in ((before, 6.2, 6.3), (after, 0.6, 0.7)):
        memory = [round(costs[step][1] / 1024, 1) for step in runs]
        assert (min(memory), max(memory)) == (low, high)
    assert round(before["list_documents"][1] / 1024, 1) == 8.3 and after["list_documents"][1] / 1024 == 0.25
    idle = [f"{costs['nothing to do'][0]:.0f}" for costs in (after, before)]
    for phrase in (
        f"a run took 0.6 to 0.7 GiB of memory, where {ONCE} took 6.2 to 6.3",
        f"with nothing to do it took {idle[0]} seconds, where it took {idle[1]}",
        "`list_documents` took 0.25 GiB, where it took 8.3",
        "(references/results/2026-12-large-folder.md)",
    ):
        assert phrase in measured, phrase
    assert f"{after['one file edited'][0]:.0f} seconds" in flat(section(entry(DECIDED), "Known limits"))


def test_the_changelog_of_0_7_5_says_what_it_added_changed_and_fixed():
    added, changed, fixed, limits = (
        flat(section(entry(ONCE), title)) for title in ("Added", "Changed", "Fixed", "Known limits")
    )
    places = [field.name for field in dataclasses.fields(keyword.Place)]
    assert places == ["id", "cite", "status", "path"]
    for phrase in (
        "`also_at`",
        "the `id`, `cite`, `status` and `path` of every other place",
        "`--all-copies`",
        "`all_copies=True`",
        "(docs/serving.md#copies-and-repeated-text)",
        "(docs/vector-databases.md#showing-a-repeated-text-once)",
    ):
        assert phrase in added, phrase
    assert keyword.FORMAT == "2"
    for phrase in (
        "the same text under the same headings",
        f"at most {serve_mcp.PLACES_LIMIT} places, each with its `id`, `cite` and `status`, and `also_at_more`",
        f"The keyword index has another format, `{keyword.FORMAT}`",
        "with the same answer",
        "No version of the reading, of the trust rules or of the chunking is raised",
        f"the first run of {ONCE} on a folder of {MOVES} reads, judges and cuts no file again",
        "(docs/upgrading.md#upgrading-from-074)",
    ):
        assert phrase in changed, phrase
    for phrase in (
        "The source archive on PyPI held the held-out data",
        f"The archives of {MOVES} and older hold it still, and so does the public repository",
        "`.github/`",
    ):
        assert phrase in fixed, phrase
    for phrase in ("differ in a single character", "holds every copy", "begins with the path of its file"):
        assert phrase in limits, phrase
    assert "(docs/limits.md)" in section(entry(ONCE), "Known limits")


def test_the_changelog_of_0_7_5_gives_the_upgrade_as_it_was_measured():
    measured, block = flat(section(entry(ONCE), "Measured")), flat(_upgrade(MOVES))
    for phrase in (
        f"The folder of 110 files of the measurement of {MOVES}",
        "reused all 108 files that are read, in 0.8 seconds on 4 CPUs",
        "listed nothing, and left the 1,791 chunks and the metadata the same to the byte",
        f"{MOVES} read nothing, in 0.8 seconds",
        # what a search gives when every document is there twice, over the questions of the tuning set
        "77 questions",
        "385 different texts in 770 hits",
        "for 40 of the questions with 0.7.4 and for 44 with 0.7.5",
        "Without the copies both find it for 44 and for 37",
        "48 ms where 0.7.4 took 44",
        "42.5 MB where it took 40.0",
    ):
        assert phrase in measured, phrase
    for phrase in (
        "A folder of 110 files took 0.8 seconds",
        f"{MOVES} read nothing, in 0.8 seconds",
    ):
        assert phrase in block, phrase


def test_the_changelog_of_0_7_4_says_what_it_added_and_changed():
    added, changed, fixed, limits = (
        flat(section(entry(MOVES), title)) for title in ("Added", "Changed", "Fixed", "Known limits")
    )
    # files that moved, and copies: the words of a run, and what it writes of them
    assert (folder.MOVED, folder.COPIED) == (
        "its content was at another path",
        "its content is at another path too",
    )
    assert "moved" in folder.Changes.model_fields and "duplicate_of" in folder.FileEntry.model_fields
    assert [field.alias or name for name, field in folder.Move.model_fields.items()] == [
        "from",
        "to",
        "chunks",
    ]
    for phrase in (
        "is not read again, OCR included",
        "`moved` and `copied`",
        "the names model is asked once for all copies, and not again for a file that moved",
        "`changes.json` has the new key `moved`",
        "the old path, the new one, and the old and the new id of each chunk that says the same",
        "`duplicate_of`",
        "the path of the first file with the same content",
        "(docs/commands.md#files-that-moved-and-copies)",
        "(docs/vector-databases.md#keeping-the-vectors-of-a-file-that-moved)",
        "such as a page that does not find the same pictures in its new folder",
        "`manifest.json` has the new key `pictures`",
    ):
        assert phrase in added, phrase
    for phrase in (
        "No version of the reading, of the trust rules or of the chunking is raised",
        f"the first run of {MOVES} on a folder of {STAYS} reads, judges and cuts no file again",
        f"{STAYS} cannot read the index of a folder that holds copies, or a page that shows pictures",
        "it refuses the keys `duplicate_of` and `pictures`",
        "An index without these two keys it reads as before",
        "(docs/upgrading.md#upgrading-from-073)",
    ):
        assert phrase in changed, phrase
    # a server that is behind: where it says so, and what it says of an index that a later version wrote
    for phrase in (
        "goes on with the last one that it could read, and says so now",
        "in the `note` of the answers of all four tools, in their errors and on stderr",
        "both versions",
        f"A server of {STAYS} or older that is running stays silent",
    ):
        assert phrase in fixed, phrase
    # the pictures of a page: the words of a run, and the flag of one that cannot be read
    assert folder.PICTURES == "a picture that it shows was added, changed or removed"
    assert "pictures" in folder.FileEntry.model_fields
    for phrase in (
        folder.PICTURES,
        "`image.not-found`",
        "is flagged `image.unreadable`",
        "(docs/commands.md#pages-and-their-pictures)",
    ):
        assert phrase in fixed, phrase
    for phrase in (
        "once for each copy",
        f"A page that {STAYS} or older read is not read again for its pictures",
    ):
        assert phrase in limits, phrase
    assert "is not read again when only a picture" not in limits  # the fault that this release mends
    assert "(docs/limits.md)" in section(entry(MOVES), "Known limits")


def test_the_changelog_of_0_7_4_gives_the_upgrade_as_it_was_measured():
    measured, block = flat(section(entry(MOVES), "Measured")), flat(_upgrade(STAYS))
    pictures, unreadable, with_pictures, copied = 2, 1, 2, 17
    files, chunks = 110, 1791
    read, in_all = files - pictures, files + copied - 2 * pictures
    moved = read - unreadable - with_pictures
    for phrase in (
        f"The folder of {files} files of the measurement of {STAYS}",
        f"reused all {read} files that it had read, in 0.3 seconds on 4 CPUs",
        f"listed nothing, and left the {chunks:,} chunks and the metadata the same to the byte",
        f"took {moved} files as moved and read {unreadable + with_pictures}, two pages with pictures and an XML file",
        f"{STAYS} read all {read}, in 73 seconds",
        f"paired {chunks - 1:,} of the {chunks:,} chunks, and the vector index embedded one text",
        f"with copies of {copied} of its files",
        f"reused all {in_all} files that are read, named {copied - pictures - unreadable} as copies",
        f"it read all {in_all} files again, in 73 seconds",
        "reused them all, in 0.2 seconds, and wrote the same chunks",
        # the pictures of a page: moved with them, one of them changed, and what going back then costs
        f"moved once more, {MOVES} read 1 file and took the other {read - unreadable} as moved",
        "had 1 page read again",
        f"it read those {with_pictures} pages and reused the other {read - with_pictures} files",
    ):
        assert phrase in measured, phrase
    for phrase in (
        f"{STAYS} read nothing, in 0.2 seconds",
        "In that folder with copies it took 73 seconds",
        "it read nothing there, in 0.2 seconds",
        f"it read {with_pictures} pages and reused the other {read - with_pictures} files",
    ):
        assert phrase in block, phrase


def test_the_changelog_of_0_7_3_says_what_it_added_and_changed(capsys):
    added, changed, fixed, limits = (
        flat(section(entry(STAYS), title)) for title in ("Added", "Changed", "Fixed", "Known limits")
    )
    # the settings that stay: every key of the table, and the switches that turn one off
    keys = [f"`{key}`" for key in overrides.INDEX_KEYS]
    assert f"{', '.join(keys[:-1])} and {keys[-1]}" in added
    with pytest.raises(SystemExit):
        main(["index", "--help"])
    options = capsys.readouterr().out
    for option in ("--no-trust-native", "--no-semantic", "--no-embed", "--exclude GLOB", "--state-dir DIR"):
        assert option in options and f"`{option}`" in added, option
    # Python: what the package gives, and that type checkers may use its hints
    for name in ("index", "IndexReport", "FolderError"):
        assert name in ragnaroq.__all__ and f"`{name}`" in added
    assert (Path(ragnaroq.__file__).parent / "py.typed").is_file() and "`py.typed`" in added
    assert "changed_settings" in folder.IndexReport.model_fields
    # what a store compares, and where it is
    new = {"run", "before", "after"}
    assert new <= folder.Changes.model_fields.keys() and "chunks_sha256" in Manifest.model_fields
    for phrase in (
        "`report.changed_settings`",
        "with the reason `excluded`",
        "`folder.json`",
        "`changes.json` has three new keys, `run`, `before` and `after`",
        "`chunks_sha256`",
        "(docs/commands.md#settings-that-stay-index)",
        "(docs/commands.md#files-left-out---exclude)",
        "(docs/commands.md#an-index-outside-the-folder---state-dir)",
        "(docs/vector-databases.md#seeing-that-a-run-was-missed)",
    ):
        assert phrase in added, phrase
    # no version that makes a file be read, judged or cut again is raised: they are those of the test below
    for phrase in (
        "No version of the reading, of the trust rules or of the chunking is raised",
        f"the first run of {STAYS} on a folder of {LOWERED} reads no file again",
        "`judged again`",
        "the count `judged`",
        "only when its status or its chunks say something else",
        "`convert()` read PDFs only, and raised `ConversionError` for every other file",
        "`--exclude` was accepted as short for `--exclude-script`",
        f"{LOWERED} and older cannot read an index that {STAYS} has written",
        "(docs/upgrading.md#upgrading-from-072)",
    ):
        assert phrase in changed, phrase
    assert "in the form NFC" in fixed
    assert "keeps the last index that it could read, and does not say so" in limits


def test_the_changelog_of_0_7_3_gives_the_upgrade_as_it_was_measured():
    measured, block = flat(section(entry(STAYS), "Measured")), flat(_upgrade(LOWERED))
    pdfs, others, pictures = 25, 83, 2
    files, chunks, of_pdfs = pdfs + others + pictures, "1,791", 814
    for phrase in (
        f"The folder of {files} files of the measurement of {LOWERED}",
        f"reused all {pdfs + others} files that it had read, in 0.3 seconds on 4 CPUs",
        f"listed nothing, and left the {chunks} chunks and the metadata the same to the byte",
        f"judged the {pdfs} PDFs again and reused the other {others} files, in 1.3 seconds",
        f"listed the {pdfs} files and their {of_pdfs} chunks, none of which differed",
        f"{LOWERED} read those {pdfs} PDFs again for the same switch, in 79 seconds",
        f"read all {pdfs + others} files again, in 77 seconds",
        f"reused all {pdfs + others}, in 0.2 seconds",
    ):
        assert phrase in measured, phrase
    for phrase in (
        f"the {pdfs} PDFs of the folder of {files} files took 1.3 seconds",
        f"none of the {of_pdfs} chunks that were listed differed",
        "In that folder it took 77 seconds",
        "it read nothing, in 0.2 seconds",
    ):
        assert phrase in block, phrase


def test_the_changelog_of_0_7_2_says_what_it_changed_and_fixed():
    from ragnaroq import symbols

    changed, fixed, limits = (
        flat(section(entry(LOWERED), title)) for title in ("Changed", "Fixed", "Known limits")
    )
    # a lowered number, a fraction and a power before a slash, as the rule that the five readers share writes them
    low = footnotes.LOWERED
    for parts, written in (
        ([("5", False), ("10", low)], "5\u2081\u2080"),
        ([("log", False), ("2", low), ("8", False)], "log\u20828"),
        ([("2", False), ("1", True), ("\u2044", False), ("2", low)], "2\u00b9\u2044\u2082"),
        ([("10", False), ("6", True), ("/s", False)], "10\u2076/s"),
        ([("H", False), ("2", low), ("O", False)], "H2O"),
    ):
        assert footnotes.written(parts) == written
        assert f"`{written}`" in changed, written
    assert (
        "not `510` and `log28`" in changed
        and "not `21\u20442`" in changed
        and "where 0.7.1 gave `106/s`" in changed
    )
    # text in Symbol and in another font with codes of its own, read from a file as the entry says it is
    run, sym, font = test_readers_docx.run, test_readers_docx.sym, test_readers_docx.font
    body = (
        "<w:p>" + run("5 ") + run("m", font("Symbol")) + run("g") + "</w:p>"
        "<w:p>" + run("5 ") + sym("Symbol", "F0B4") + run(" 6") + "</w:p>"
        "<w:p>" + run("Paid ") + run("\u00fc", font("Wingdings")) + "</w:p>"
        "<w:p>" + sym("Symbol", "F0D2") + run(" and ") + sym("Symbol", "F0E6") + "</w:p>"
    )
    lines = list(test_readers_docx.read_docx(test_readers_docx.docx_bytes(body)).document.lines())
    assert [line.text for line in lines] == ["5 \u03bcg", "5 \u00d7 6", "Paid \ufffd", "\ufffd and \ufffd"]
    assert [line.status for line in lines] == ["accepted", "accepted", "flagged", "flagged"]
    assert [flag.rule for flag in lines[2].flags] == ["docx.symbol", "encoding.unmapped"]
    assert len(symbols.SYMBOL) == 160
    for phrase in (
        "`5 mg` with its `m` in Symbol reads `5 \u03bcg`",
        "a `\u00d7` that Word takes from Symbol by its code (`w:sym`) reads `\u00d7` and is accepted, where "
        f"{RAISED} gave `\ufffd` and a flag",
        "gives a character for 160 of the font's codes",
        "a test compares it with the copies that pypdf, reportlab and pdfminer carry",
        "A tick of Wingdings, typed as `\u00fc`, reads `\ufffd`",
        "flagged `docx.symbol` or the new `pptx.symbol`, which names the font and the code, and "
        "`encoding.unmapped`, and is not accepted",
        "the pieces of tall brackets, and `\u00ae`, `\u00a9` and `\u2122`",
        "goes from `ok` to `review`",
        "goes from `review` to `ok`",
    ):
        assert phrase in changed, phrase
    # the versions that make a file be read again: the five that 0.7.1 raised rise once more
    assert READING_VERSIONS == {
        "pdf": "3",
        **dict.fromkeys(("docx", "html", "md", "pptx"), "4"),
        "xlsx": "3",
        **dict.fromkeys(("json", "xml"), "2"),
        "csv": "1",
    }
    for phrase in (
        "`docx`, `html`, `md` and `pptx` from 3 to 4, and `xlsx` from 2 to 3",
        f"the first run of {LOWERED} on a folder of {RAISED} or of {LAYOUT} reads them again",
        "reuses every PDF, CSV, JSON and XML file",
        "`ragnaroq index FOLDER --dry-run` says so beforehand",
        "(docs/upgrading.md#upgrading-from-071)",
    ):
        assert phrase in changed, phrase
    # a run that was killed: what the next one does, as the planner gives it
    assert folder.FRESH == "--fresh"
    for phrase in (
        "The next run takes them over, also in a first index of the folder and for new and changed files, and "
        "reports them as `reused`",
        "when its content or a setting changed after the kill, when something in it was left unread, and with "
        "`--fresh`",
        "no longer makes every file be read again: `--fresh` does",
    ):
        assert phrase in changed, phrase
    # the fixes name the rules that the code gives
    for phrase in (
        "The file is read, and the picture is flagged `image.not-found`",
        "(`docx.invalid`, `xlsx.invalid`, `pptx.invalid` or `html.invalid`)",
        "It says `file.memory` now, and the higher limit reads it",
        f"The version of the PDF reading stays `{READING_VERSIONS['pdf']}`",
        "is read again only with `--fresh`",
        "What is written is the same",
    ):
        assert phrase in fixed, phrase
    # what is still read wrongly, and accepted, is said beside the fixes
    for phrase in (
        "a cell in Wingdings that holds `\u00fc` reads `\u00fc`",
        '`<font face="Symbol">m</font>` reads `m`',
        "`510`, `21\u20442`, and `106/s`",
        "(U+2011)",
        "`file.crashed`",
    ):
        assert phrase in limits, phrase
    assert "(docs/limits.md#other-files)" in section(entry(LOWERED), "Known limits")


def test_the_changelog_of_0_7_2_gives_the_upgrade_as_it_was_measured():
    measured = flat(section(entry(LOWERED), "Measured"))
    # the folder: that of the measurement of 0.7.1, and the files of the answer keys without the keys
    signs = [path for path in (ROOT / "references" / "signs").iterdir() if not path.name.endswith(".jsonl")]
    before, of_the_formats = 105, 74
    files, read_again, pdfs, exact, pictures = before + len(signs), of_the_formats + len(signs), 25, 4, 2
    assert len(signs) == 5 and files == read_again + pdfs + exact + pictures == 110
    listed, differed = 972, 6
    for phrase in (
        f"A folder of {files} files that {RAISED} had indexed",
        f"the {before} files of the measurement of {RAISED}, and the five of `references/signs`",
        f"read its {read_again} Word, HTML, Markdown, PowerPoint and Excel files again and reused the {pdfs} "
        f"PDFs and the {exact} CSV, JSON and XML files, in 3 seconds on 4 CPUs",
        f"listed the {read_again} files and their {listed} chunks, none added and none removed",
        f"Six chunks differed, one in each of the five files of `references/signs` and one in a Word file with a "
        f"`\u00d7` of Symbol, and the other {listed - differed} were the same to the byte",
        "One Word file went from `review` to `ok`, and one deck from `ok` to `review`",
        "the run after it reads nothing and lists nothing",
        "`ragnaroq evaluate references/signs` scores all five `ok`",
    ):
        assert phrase in measured, phrase
    block = flat(_upgrade(RAISED))
    assert f"A folder of {files} files, {read_again} of them of those formats, took 3 seconds" in block
    assert (
        f"In that folder {listed} chunks were listed, none was added or removed, and {differed} differed"
        in block
    )


def test_the_changelog_of_0_7_0_says_what_it_added_changed_and_fixed():
    added, changed, fixed = (flat(section(entry(LAYOUT), title)) for title in ("Added", "Changed", "Fixed"))
    # every rule that is new is named, as the code spells it
    source = "".join(
        path.read_text(encoding="utf8") for path in sorted((ROOT / "src" / "ragnaroq").rglob("*.py"))
    )
    for rule in (
        "layout.merged-columns",
        "table.borderless",
        "pdf.form-fields",
        "form.xfa",
        "form.inside-line",
        "form.empty-on-scan",
        "form.shown-otherwise",
        "native.text-implausible",
        "native.partial-text-layer",
        "pdf.headers-footers",
        "chunk.joined-word",
        "text.superscript",
    ):
        assert f'"{rule}"' in source and f"`{rule}`" in added + changed, rule
    assert Config().drop_furniture and "`--keep-furniture`" in added and "`Config.drop_furniture`" in added
    for name in ("borderless", "continues"):
        assert name in Table.model_fields and f"`{name}`" in added, name
    said = {"title", "author", "subject", "created", "modified", "language", "producer"}
    assert set(Properties.model_fields) == said
    assert "title, author, subject, dates, language and producer, in `source.properties`" in added
    assert f"with a set of {25 + 26 + 26} pages in `references/layout/`" in added
    for phrase in (
        "are left out** of the chunks, `document.md` and the metadata",
        "`2024⁴` instead of `20244`",
        "The names model is asked less.",
        "An interrupted run goes on where it stopped,",
    ):
        assert phrase in changed, phrase
    # the two dates of the entry, as the check judges them now
    for date, rules_now in (("31⁴ May 2020", []), ("2 May 2520⁴", ["date.year-implausible"])):
        assert f"`{date}`" in fixed and [flag.rule for flag in check_dates(date)] == rules_now
    assert serve_bm25.tokens("in 2024⁴") == ["in", "2024", "4"]


def test_the_changelog_of_0_6_2_says_what_it_added_changed_and_fixed():
    added, changed, fixed = (flat(section(entry(FASTER), title)) for title in ("Added", "Changed", "Fixed"))
    assert (jobs.MOST, Config().ocr_timeout_seconds, Config().min_render_dpi) == (4, 120, 100)
    assert Config().max_render_pixels == 16_000_000
    for phrase in (
        f"one for each processor the process may use and each {jobs.MEMORY_A_JOB // 1024**2} MB of memory",
        f"up to {jobs.MOST}",
        "it is in no key and no hash",
        "`parallel = True`, as Tesseract's now does",
        "`ragnaroq index FOLDER --dry-run`",
        "`ragnaroq status FOLDER`",
        f"`.ragnaroq/index/{keyword.NAME}`",
        "The hits, their order and their scores are the same to the bit",
        f"the time Tesseract may take for one page or image, {Config().ocr_timeout_seconds:g} by default",
    ):
        assert phrase in added, phrase
    for phrase in (
        "The next run now reads such a file once more",
        "the versions of the trust rules for that kind of file (`RULE_VERSIONS`)",
        "in grey when the page has no colour",
    ):
        assert phrase in changed, phrase
    for phrase in (
        "A page of more than 16 million pixels at the resolution in use",
        "`render.reduced`",
        f"Where even {Config().min_render_dpi} dots per inch is too much, it is not drawn",
        "`render.too-large`",
        "`ocr.timeout`",
    ):
        assert phrase in fixed, phrase


def test_the_changelog_of_0_6_1_says_what_it_fixed_and_changed():
    fixed, changed = (flat(section(entry(FIXES), title)) for title in ("Fixed", "Changed"))
    # the error of a query that is not UTF-8 text, as the code words it
    source = (ROOT / "src" / "ragnaroq" / "serve" / "search.py").read_text(encoding="utf8")
    assert 'f"the query is not UTF-8 text: character {error.start + 1} is an undecodable byte"' in source
    for phrase in (
        "(`notes.md, lines 1–7`), and a single line as `line 5`",
        '("the query is not UTF-8 text: character 2 is an undecodable byte")',
        "Only a model that fails is dropped now",
        '`pip install -e ".[test,serve]" numpy`',
    ):
        assert phrase in fixed, phrase
    for phrase in (
        "**`CHUNKING_VERSION` is `3`.** It is part of every file's chunking key",
        f"The package version is {FIXES}, and the format stamps stay `{FORMAT}`",
        "5 of the 911 chunks listed, in a run of 3 seconds",
    ):
        assert phrase in changed, phrase


def test_the_post_release_changed_only_the_page_on_pypi():
    changed = flat(section(entry(POST), "Changed"))
    assert f"Only the manifest's `ragnaroq` field, the version that wrote it, becomes `{POST}`" in changed
    assert f"the code is that of {RELEASE}, file for file" in flat(entry(POST))


@pytest.mark.parametrize(
    ("flags", "name", "version"),
    [([], "document.schema.json", DOCUMENT_FORMAT), (["--metadata"], "metadata.schema.json", FORMAT)],
)
def test_the_schema_files_are_in_step_with_the_models(capsys, flags, name, version):
    assert main(["schema", *flags]) == 0
    stored = (ROOT / "schemas" / name).read_text(encoding="utf8")
    assert json.loads(capsys.readouterr().out) == json.loads(stored)
    assert json.loads(stored)["properties"]["schema_version"]["default"] == version


# --- the 0.6.0 entry: search, embeddings and a local MCP server ----------------------------------------------

SERVE_SCALE = "2026-12-08-serve-scale"  # the 50,000-chunk timing, the memory and the vector index's size
SERVING = DOCS.get("serving.md", "")  # the guide to search and the server


def _report(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf8"))


def _retrieval_row(retriever: str, shown: str, scores: dict, total: int) -> str:
    """A row of a retrieval table, as the held-out report writes it."""
    shares = " | ".join(f"{scores[top]} ({scores[top] / total:.0%})" for top in ("top1", "top3", "top10"))
    return f"| {retriever} | {shown} | {shares} | {scores['mrr']:.3f} |"


def _retrieval_rows() -> list[str]:
    """The rows of the 0.6.0 entry's retrieval table: the held-out and tuning sets as the held-out report gives
    them, then the generated set as the tuning report gives it, for the default model."""
    held, tuning = _report(RETRIEVAL_HELDOUT), _report(RETRIEVAL_TUNING)
    rows = []
    for retriever in ("bm25", "vector", "hybrid"):
        for key, shown in (("heldout", "held-out"), ("tuning", "tuning")):
            rows.append(
                _retrieval_row(
                    retriever, shown, held["scores"][key][retriever], held["sets"][key]["questions"]
                )
            )
    generated = tuning["candidates"][embed.DEFAULT]["generated"]
    for retriever in ("bm25", "vector", "hybrid"):
        rows.append(
            _retrieval_row(
                retriever, "generated", generated[retriever], tuning["sets"]["generated"]["questions"]
            )
        )
    return rows


def _scale_line(row: dict) -> str:
    """How the 0.6.0 entry gives one row of the 50,000-chunk timing."""
    return (
        f"{row['folder'].capitalize()}, {row['retriever']}: load {row['load_seconds']:.2f} s, first search "
        f"{row['first_search_seconds']:.2f} s, query {row['query_ms_median']:.1f} ms, slowest query "
        f"{row['query_ms_max']:,.1f} ms, peak resident memory {row['peak_resident_mib']:,} MiB"
    )


def _bm25_mib(row: dict) -> int:
    """What the BM25 of a folder of 50,000 chunks added to the resident memory: built by the first search."""
    return row["resident_after_first_search_mib"] - row["resident_after_load_mib"]


def _loaded_mib(row: dict) -> int:
    """What the loaded chunks of a folder of 50,000 chunks took: the resident memory after the load, less that
    after the imports."""
    return row["resident_after_load_mib"] - row["resident_after_imports_mib"]


def _multilingual_on_the_tuning_set() -> str:
    """What the known limits say of multilingual-e5-small: its hybrid MRR on the tuning set at the chosen k = 20,
    against the default model's, and its download, as the tuning report gives them."""
    tuning = _report(RETRIEVAL_TUNING)
    trials, model = tuning["rrf_trials"], "multilingual-e5-small"
    return (
        f"(hybrid MRR {trials[model]['20']['mrr']:.3f} at k = 20, against {trials[embed.DEFAULT]['20']['mrr']:.3f}) "
        f"and is a {tuning['candidates'][model]['speed']['size_mb']} MB download"
    )


def _hybrid_ms() -> str:
    """The median hybrid query over 50,000 chunks, as the scale report gives it."""
    (row,) = [row for row in _report(SERVE_SCALE)["timings"] if row["retriever"] == "hybrid"]
    return f"{row['query_ms_median']:.1f} ms over 50,000 chunks, the median of 20"


def _hybrid_tail() -> str:
    """The hybrid queries over 50,000 chunks that took over 1 s, as the scale report gives them: as many in each
    of the three runs, and the slowest of them."""
    (row,) = [row for row in _report(SERVE_SCALE)["timings"] if row["retriever"] == "hybrid"]
    assert {run["queries_over_1_s"] for run in row["runs"]} == {row["queries_over_1_s"]}
    return (
        f"{row['queries_over_1_s']} of the 20 queries took over 1 s in each of three runs, up to "
        f"{row['query_ms_max'] / 1000:.2f} s"
    )


def test_the_changelog_of_0_6_0_copies_both_retrieval_reports():
    measured = section(entry(RELEASE), "Measured")
    lines = measured.splitlines()
    rows = _retrieval_rows()
    start = lines.index("| Retriever | Set | Top 1 | Top 3 | Top 10 | MRR |")
    assert lines[start + 2 : start + 2 + len(rows)] == rows
    assert not lines[start + 2 + len(rows)].startswith("|")
    held, tuning = _report(RETRIEVAL_HELDOUT), _report(RETRIEVAL_TUNING)
    sets = held["sets"]
    text = flat(measured)
    assert (
        f"split at random into a tuning half of {sets['tuning']['questions']} questions and a held-out half of "
        f"{sets['heldout']['questions']}" in text
    )
    assert (sets["tuning"]["questions"], sets["heldout"]["questions"]) == (77, 78)
    assert f"the {sets['heldout']['chunks']} chunks of the 48 documents of the names tuning set" in text
    assert f"bge-small-en-v1.5 and k = {fusion.RRF_K}" in text and embed.DEFAULT == "bge-small-en-v1.5"
    # the comparison of hybrid with BM25, in the held-out report's words, with what each row ranks
    scores, tuned = held["scores"]["heldout"], held["scores"]["tuning"]
    report = flat((RESULTS / f"{RETRIEVAL_HELDOUT}.md").read_text(encoding="utf8"))
    for phrase in (
        f"Hybrid's held-out MRR, {scores['hybrid']['mrr']:.3f}, is above BM25's, {scores['bm25']['mrr']:.3f}.",
        f"by {scores['hybrid']['mrr'] - scores['bm25']['mrr']:.3f} MRR on the held-out set, against "
        f"{tuned['hybrid']['mrr'] - tuned['bm25']['mrr']:.3f} on the tuning set",
        f"Vector alone still ranks better than hybrid** by MRR ({scores['vector']['mrr']:.3f} against "
        f"{scores['hybrid']['mrr']:.3f}), as on the tuning set ({tuned['vector']['mrr']:.3f} against "
        f"{tuned['hybrid']['mrr']:.3f}), while hybrid puts the most answers in the top 10 "
        f"({scores['hybrid']['top10']} of {sets['heldout']['questions']})",
    ):
        assert phrase.replace("**", "") in report.replace("**", ""), phrase
        assert phrase.replace("**", "") in text.replace("**", ""), phrase
    for phrase in (
        "the bm25 row ranks every chunk by its BM25 score for the question (`BM25.rank`)",
        "hybrid fuses BM25's ranking of only the chunks that hold a word of the question (`BM25.top`) with the "
        "vector ranking of every chunk",
        "The generated set's rows are those of the tuning report, where hybrid fused at k = 60",
    ):
        assert phrase in text, phrase
    # the regression check: BM25 on the generated set is where it was, and hybrid ranked best there
    generated = tuning["candidates"][embed.DEFAULT]["generated"]
    assert f"{generated['bm25']['mrr']:.3f}" == "0.830"
    assert max(generated, key=lambda name: generated[name]["mrr"]) == "hybrid"


def test_the_changelog_of_0_6_0_copies_the_speed_size_and_memory():
    text = flat(section(entry(RELEASE), "Measured"))
    speed = _report(RETRIEVAL_TUNING)["candidates"][embed.DEFAULT]["speed"]
    for phrase in (
        f"{embed.DEFAULT} embeds 1,000 chunks in {speed['seconds_per_1000']:.1f} s",
        f"a hybrid query over the {speed['chunks']} chunks takes {speed['query_ms_median']:.1f} ms (the median of "
        f"{speed['queries']}; {speed['embed_query_ms_median']:.1f} ms of it embedding the query)",
        f"the model loads in {speed['load_seconds']:.1f} s",
        f"its files are {speed['size_mb']} MB",
        f"peaked at {speed['peak_rss_mib']:,.0f} MiB",
        f"batches of {embed.BATCH}, {embed.THREADS} torch threads",
    ):
        assert phrase in text, phrase
    assert embed.CANDIDATES[embed.DEFAULT].size == f"{speed['size_mb']} MB"
    scale = _report(SERVE_SCALE)
    index = scale["vector_index"]
    for size in (index["chunks_911"], index["chunks_50000"]):
        assert size["bytes"] == sum(size["files"].values())
        assert size["files"]["vectors.f32"] == size["chunks"] * embed.CANDIDATES[embed.DEFAULT].dims * 4
        assert size["mb_per_1000_chunks"] == round(size["bytes"] / size["chunks"] * 1000 / 1e6, 2)
    assert (
        f"The vector index takes {index['chunks_50000']['mb_per_1000_chunks']} MB per 1,000 chunks: "
        f"{index['chunks_911']['bytes']:,} bytes for the {index['chunks_911']['chunks']} chunks of the tuning "
        f"folder and {index['chunks_50000']['bytes']:,} for 50,000" in text
    )


def test_the_50000_chunk_timing_is_in_its_report_and_the_changelog_within_the_targets():
    scale = _report(SERVE_SCALE)
    report = (RESULTS / f"{SERVE_SCALE}.md").read_text(encoding="utf8")
    text = flat(section(entry(RELEASE), "Measured"))
    assert f"Commit: {scale['commit']}" in report and re.fullmatch(r"[0-9a-f]{40}", scale["commit"])
    assert [(row["folder"], row["retriever"]) for row in scale["timings"]] == [
        ("demo copies", "bm25"),
        ("tuning copies", "bm25"),
        ("tuning copies", "hybrid"),
    ]
    keys = ("load_seconds", "first_search_seconds", "query_ms_median", "peak_resident_mib")
    for row in scale["timings"]:
        assert row["chunks"] == 50_000 and len(row["runs"]) == 3
        for key in (*keys, "resident_after_imports_mib", "resident_after_first_search_mib"):
            assert row[key] == sorted(run[key] for run in row["runs"])[1], (row["folder"], key)  # the median
        # the slowest query of each run and how many took over 1 s, from its times; the row has the worst run's
        for run in row["runs"]:
            assert len(run["query_seconds"]) == 20
            assert run["query_ms_max"] == round(max(run["query_seconds"]) * 1000, 1), row["folder"]
            assert run["queries_over_1_s"] == sum(seconds > 1 for seconds in run["query_seconds"])
        assert row["query_ms_max"] == max(run["query_ms_max"] for run in row["runs"])
        assert row["queries_over_1_s"] == max(run["queries_over_1_s"] for run in row["runs"])
        # the targets: a load under 15 s and a median query under 1 s
        assert row["load_seconds"] < scale["targets"]["load_seconds_under"] == 15
        assert row["query_ms_median"] < scale["targets"]["query_seconds_under"] * 1000 == 1000
        assert _scale_line(row) in text, row
        cells = [
            row["folder"],
            row["retriever"],
            f"{row['load_seconds']:.2f}",
            f"{row['first_search_seconds']:.2f}",
            f"{row['query_ms_median']:.1f}",
            f"{row['query_ms_max']:,.1f}",
            f"{row['queries_over_1_s']}",
            "" if row["resident_after_load_mib"] is None else f"{row['resident_after_load_mib']:,}",
            f"{row['resident_after_first_search_mib']:,}",
            f"{row['peak_resident_mib']:,}",
        ]
        assert any(_cells("| x " + line) == cells for line in report.splitlines() if line.startswith("| ")), (
            row
        )
    bm25 = [row for row in scale["timings"] if row["retriever"] == "bm25"]
    assert [_bm25_mib(row) for row in bm25] == [93, 337]
    for where in (report, text):
        assert all(f"{_bm25_mib(row)} MiB" in flat(where) for row in bm25)
    assert {row["resident_after_imports_mib"] for row in scale["timings"]} == {37}
    assert f"keeps its index in memory ({_bm25_mib(bm25[1])} MiB for 50,000 chunks" in flat(DOCS["limits.md"])
    assert "After the imports, before the load, it was 37 MiB." in flat(report)
    # the targets are on the median of the 20 queries, and the docs say how many hybrid queries took over 1 s
    bm25_slowest = max(row["query_ms_max"] for row in bm25)
    assert [row["queries_over_1_s"] for row in scale["timings"]] == [0, 0, 4]
    for where in (flat(report), text):
        assert "a load under 15 s and a median query under 1 s" in where
        assert "The targets are on the median of the 20 queries" in where
        assert _hybrid_tail() in where
    assert f"the slowest BM25 query took {bm25_slowest:.1f} ms" in flat(report)


def test_the_changelog_of_0_6_0_says_what_it_adds_and_its_limits():
    added = flat(section(entry(RELEASE), "Added"))
    for phrase in (
        "`ragnaroq search FOLDER QUERY`",
        "`from ragnaroq import search`",
        "`ragnaroq index FOLDER --embed`",
        "`ragnaroq serve FOLDER`",
        *(f"`{name}`" for name in _tools()),
        "`--embed-model multilingual-e5-small`",
        "`ragnaroq[serve]`",
        "`ragnaroq[embed]`",
        "`--retriever bm25`, `--retriever vector` and `--retriever hybrid`",
        "references/retrieval/",
    ):
        assert phrase in added, phrase
    assert all(f"`{key}`" in added for key in serve_filters.KEYS)
    limits = flat(section(entry(RELEASE), "Known limits"))
    scale = _report(SERVE_SCALE)
    tuned = [
        row for row in scale["timings"] if row["folder"] == "tuning copies" and row["retriever"] == "bm25"
    ]
    for phrase in (
        "Devanagari",
        "vowel signs",
        f"{_bm25_mib(tuned[0])} MiB",
        f"on top of the {_loaded_mib(tuned[0])} MiB the loaded chunks take",
        _hybrid_ms(),
        _hybrid_tail(),
        "need `ragnaroq[embed]` and a vector index made by `ragnaroq index FOLDER --embed`",
        "Local only.",
        _multilingual_on_the_tuning_set(),
    ):
        assert phrase in limits, phrase
    # the tokeniser that splits at a vowel sign: a word character class without the combining marks
    assert serve_bm25.tokens("किताब") == ["क", "त", "ब"]
    assert "`किताब` is searched as `क`, `त` and `ब`" in limits
    intro = flat(entry(RELEASE).split("\n### ")[0])
    assert "reads no file and lists no chunk in `changes.json`" in intro


def _tools() -> dict[str, list[str]]:
    """The tools `build_server` registers, in order, each with its parameters: read from the source, so the
    check needs no MCP SDK."""
    tree = ast.parse((ROOT / "src" / "ragnaroq" / "serve" / "mcp.py").read_text(encoding="utf8"))
    build = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "build_server"
    )
    return {
        node.name: [argument.arg for argument in node.args.args]
        for node in build.body
        if isinstance(node, ast.FunctionDef)
        and any(
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr == "tool"
            for decorator in node.decorator_list
        )
    }


def _serving_section(title: str) -> str:
    found = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", SERVING, re.S | re.M)
    assert found, title
    return found.group(1)


def test_serving_md_names_the_four_tools_as_the_server_registers_them():
    tools = _tools()
    assert list(tools) == ["search", "list_documents", "get_document", "get_chunk"]
    part = _serving_section("The tools")
    assert re.findall(r"^### `(\w+)`$", part, re.M) == list(tools)
    for name, parameters in tools.items():
        block = flat(section(part, f"`{name}`"))
        for parameter in parameters:
            assert f"`{parameter}`" in block, (name, parameter)
    search_block = flat(section(part, "`search`"))
    hit = [field.name for field in dataclasses.fields(serve_search.Hit) if field.name != "ranks"]
    result = [field.name for field in dataclasses.fields(serve_search.SearchResult) if field.name != "hits"]
    assert all(f"`{name}`" in search_block for name in (*hit, *result))
    assert f"1 to {serve_search.MAX_K}" in search_block
    assert f"{serve_mcp.HIT_CHARS:,} characters" in search_block
    assert f"others, at most {serve_mcp.PLACES_LIMIT}, and `also_at_more`" in search_block
    assert f"{serve_search.MAX_QUERY_CHARS:,} characters" in search_block
    assert f"at most {serve_mcp.LIST_LIMIT}" in flat(section(part, "`list_documents`"))
    assert f"at most {serve_mcp.MAX_PAGE_CHARS:,}" in flat(section(part, "`get_document`"))
    assert f"at most {serve_mcp.CONTEXT_LIMIT} chunks" in flat(section(part, "`get_chunk`"))
    # every tool is read-only, and the server never downloads a model
    source = (ROOT / "src" / "ragnaroq" / "serve" / "mcp.py").read_text(encoding="utf8")
    assert source.count("annotations=read_only") == len(tools) == 4
    assert "LocalEmbedder(download=False, serving=root, state_dir=state_dir)" in source


def test_serving_md_gives_the_filters_trust_index_files_determinism_and_limits():
    filters = flat(_serving_section("Filters"))
    assert all(f"`{key}`" in filters for key in serve_filters.KEYS)
    assert "`status=all`" in filters and "blocked" in filters
    trust = flat(_serving_section("Trust"))
    assert "so treat it as unverified and say so when you use it" in serve_mcp.TRUST
    assert "treat it as unverified" in trust and "`cite`" in trust
    files = flat(_serving_section("The vector index"))
    assert all(f"`{name}`" in files for name in serve_index.FILES)
    assert f"`index_version` `{serve_index.INDEX_VERSION}`" in files
    assert "`.ragnaroq/index/<key>/`" in files
    same = flat(_serving_section("Determinism"))
    for phrase in (
        "a vector's last bits can depend on the other texts in its batch, through the padding",
        "A vector is reused by the digest of its text",
        f"batches of {embed.BATCH}",
        f"{embed.THREADS} torch threads",
    ):
        assert phrase in same, phrase
    limits = flat(_serving_section("Limits"))
    scale = _report(SERVE_SCALE)
    tuned = next(
        row for row in scale["timings"] if row["folder"] == "tuning copies" and row["retriever"] == "bm25"
    )
    for phrase in (
        "Devanagari",
        "vowel signs",
        f"{_bm25_mib(tuned)} MiB",
        f"beside {_loaded_mib(tuned)} MiB for the loaded chunks",
        f"about {tuned['first_search_seconds']:.0f} s, and a query {tuned['query_ms_median']:.0f} ms",
        _hybrid_ms(),
        _hybrid_tail(),
        "`ragnaroq[embed]`",
        "`ragnaroq index FOLDER --embed`",
    ):
        assert phrase in limits, phrase


def _generated_k() -> int:
    """The fusion constant hybrid ran at on the generated set, as the tuning report gives it: the constant of the
    code when the models ran, not the one hybrid ships with."""
    report = (RESULTS / f"{RETRIEVAL_TUNING}.md").read_text(encoding="utf8")
    found = re.search(r"^## The generated set\b.*?\n\nHybrid at k = (\d+)\.$", report, re.S | re.M)
    assert found
    return int(found.group(1))


def _models_paragraph_numbers() -> list[str]:
    """What docs/measuring.md and docs/serving.md say of the models, from the reports: the tuning set's vector and
    hybrid MRR, the held-out set's, both with hybrid at the k it ships with, and the generated set's hybrid MRR,
    the best there, at the k it was scored at."""
    held, tuning = _report(RETRIEVAL_HELDOUT), _report(RETRIEVAL_TUNING)
    tuned, scores = held["scores"]["tuning"], held["scores"]["heldout"]
    generated = tuning["candidates"][embed.DEFAULT]["generated"]
    assert tuned["hybrid"] == tuning["rrf_trials"][embed.DEFAULT][str(fusion.RRF_K)]
    return [
        f"vector alone ranked better than hybrid (fused at k = {fusion.RRF_K}) on the tuning set "
        f"({tuned['vector']['mrr']:.3f} against {tuned['hybrid']['mrr']:.3f} MRR) and on the held-out set "
        f"({scores['vector']['mrr']:.3f} against {scores['hybrid']['mrr']:.3f})",
        f"On the generated set, whose questions share their answers' words, hybrid ranked best at "
        f"k = {_generated_k()}, the constant when the models ran ({generated['hybrid']['mrr']:.3f}, against "
        f"{generated['vector']['mrr']:.3f} for vector and {generated['bm25']['mrr']:.3f} for BM25); hybrid at "
        f"k = {fusion.RRF_K}, the constant it ships with, was not scored on that set.",
        f"Hybrid stays the default because it ranks above BM25 ({scores['hybrid']['mrr']:.3f} against "
        f"{scores['bm25']['mrr']:.3f} on the held-out set)",
    ]


def test_every_doc_that_says_hybrid_ranked_best_on_the_generated_set_gives_its_k():
    """Hybrid was scored on the generated set only at the fusion constant of the code when the models ran, not at
    the one it ships with, so each sentence that says it ranked best there names the k it ran at."""
    generated_k = _generated_k()
    assert generated_k != fusion.RRF_K
    claims = [
        (name, sentence)
        for name, text in (
            ("README.md", README),
            ("measuring.md", DOCS["measuring.md"]),
            ("serving.md", SERVING),
            ("CHANGELOG.md", entry(RELEASE)),
        )
        for sentence in re.split(r"(?<=\.)\s+", flat(text))
        if "generated set" in sentence and "best" in sentence
    ]
    # the README gives no such claim; the pages that give the numbers do
    assert {name for name, _ in claims} == {"measuring.md", "serving.md", "CHANGELOG.md"}
    for name, sentence in claims:
        assert f"k = {generated_k}" in sentence, (name, sentence)


@pytest.mark.parametrize("name", ["measuring.md", "serving.md"])
def test_the_docs_name_the_default_model_and_the_one_for_text_not_in_english(name):
    text = flat(DOCS[name])
    assert f"`{embed.DEFAULT}`" in text and "English" in text
    assert "`--embed-model multilingual-e5-small`" in text and "multilingual-e5-small" in embed.CANDIDATES
    for phrase in _models_paragraph_numbers():
        assert phrase in text, (name, phrase)


def _upgrade(version: str) -> str:
    """One section of docs/upgrading.md."""
    return UPGRADING.split(f"\n## Upgrading from {version}\n")[1].split("\n## ")[0]


def _readme_part(title: str) -> str:
    found = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", README, re.S | re.M)
    assert found, title
    return found.group(1)


def test_the_readme_names_the_default_model_and_the_one_for_text_not_in_english():
    text = flat(README)
    assert f"`{embed.DEFAULT}`" in text and "English" in text
    assert "`--embed-model multilingual-e5-small`" in text and "multilingual-e5-small" in embed.CANDIDATES
    scores = _report(RETRIEVAL_HELDOUT)["scores"]["heldout"]
    assert f"MRR {scores['hybrid']['mrr']:.3f} against {scores['bm25']['mrr']:.3f}" in text


def test_the_readme_says_how_to_search_and_serve(tmp_path, monkeypatch):
    text = flat(README)
    for phrase in (
        "ragnaroq search ./my-docs",
        "ragnaroq index ./my-docs --embed",
        'pip install "ragnaroq[serve]"',
        'pip install "ragnaroq[embed]"',
        f"]({BLOB}docs/serving.md)",
        "Local only.",
    ):
        assert phrase in text, phrase
    assert "ragnaroq serve ./my-folder" in flat(SERVING)
    served = []
    monkeypatch.setattr(serve_mcp, "run_stdio", lambda where, **given: served.append(where))
    # Claude Code: the command after `--` is `ragnaroq serve FOLDER`, both given by their full paths
    # the quick start and the section on assistants give the same line
    [line] = {line for line in README.splitlines() if line.startswith("claude mcp add ragnaroq -- ")}
    command, *args = shlex.split(line.split(" -- ", 1)[1])
    assert command == "$PWD/.venv/bin/ragnaroq" and args == ["serve", "$PWD/my-docs"]
    assert main(args) == 0
    # Claude Desktop, and the generic host settings of docs/serving.md
    [desktop] = [
        json.loads(snippet)
        for snippet in re.findall(r"```json\n(.*?)```", README, re.S)
        if '"mcpServers"' in snippet
    ]
    server = desktop["mcpServers"]["ragnaroq"]
    assert Path(server["command"]).is_absolute() and Path(server["command"]).name == "ragnaroq"
    assert server["args"][0] == "serve" and Path(server["args"][1]).is_absolute()
    generic = json.loads(re.findall(r"```json\n(.*?)```", SERVING, re.S)[0])
    assert generic == {"command": "ragnaroq", "args": ["serve", "/path/to/folder"]}
    for config in (server, generic):
        assert main(config["args"]) == 0
    assert served == [Path("$PWD/my-docs"), Path(server["args"][1]), Path("/path/to/folder")]


def test_ci_installs_the_serve_extra_and_numpy_and_the_readme_says_so():
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf8")
    test_job = workflow.split("\n  test:\n")[1].split("\n  timing:\n")[0]
    assert '- run: pip install -e ".[test,serve]" numpy' in test_job
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["optional-dependencies"]["serve"] == ["mcp>=2.3,<3"]
    assert 'CI installs them with `pip install -e ".[test,serve]" numpy`' in flat(_readme_part("Development"))


def test_ci_tests_every_system_and_every_python_that_the_package_names():
    """A classifier says that a system or a version is supported, and only a run on it shows that."""
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf8")
    test_job = workflow.split("\n  test:\n")[1].split("\n  timing:\n")[0]
    tested = re.findall(r'- \{ system: (\w+)-latest, python: "([\d.]+)"(?:, coverage: "[^"]+")? \}', test_job)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    named = project["classifiers"]
    pythons = [version for one in named if (version := one.partition("Python :: ")[2]) and "." in version]
    systems = {one.rpartition(" :: ")[2] for one in named if one.startswith("Operating System")}
    assert sorted({python for _, python in tested}) == pythons == ["3.12", "3.13", "3.14"]
    assert {{"ubuntu": "Linux", "macos": "MacOS"}[system] for system, _ in tested} == systems
    assert project["requires-python"] == f">={pythons[0]}"  # the oldest that is tested
    assert "runs-on: ${{ matrix.system }}" in test_job and "python-version: ${{ matrix.python }}" in test_job
    said = flat((ROOT / "docs" / "architecture.md").read_text(encoding="utf8"))
    for system, python in tested:
        name = {"ubuntu": "Ubuntu", "macos": "macOS"}[system]
        assert re.search(rf"{name}, Python [\d., and]*{re.escape(python)}", said), (system, python)


def _commands(job: str) -> list[str]:
    """The shell commands of a workflow job, one a line, whether `run:` gives them inline or as a block."""
    commands, block = [], None
    for line in job.splitlines():
        text, indent = line.strip(), len(line) - len(line.lstrip())
        if block is not None and text and indent > block:
            commands.append(text)
            continue
        block = None
        found = re.match(r"(?:- )?run: (.*)$", text)
        if found and found.group(1) == "|":
            block = indent
        elif found:
            commands.append(found.group(1))
    return commands


def test_a_release_runs_every_command_of_the_ci_test_jobs():
    """A release is tested as a pull request is on Linux, with the same OCR program, extras, lint and tests, so the
    server's tests and the vector index's are not skipped before an upload. The other systems and versions of Python
    were tested when what is released was merged."""
    checks = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf8")
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf8")
    test, timing = checks.split("\n  test:\n")[1].split("\n  easyocr:\n")[0].split("\n  timing:\n")
    build = _commands(release.split("\n  build:\n")[1].split("\n  publish:\n")[0])
    install = [
        "sudo apt-get update -q && sudo apt-get install -y -q tesseract-ocr tesseract-ocr-hin",
        'pip install -e ".[test,serve]" numpy',
    ]
    # between them, the two jobs run every test
    several = 'python -m pytest -q -n 4 --dist worksteal -m "not timing"'
    # one of them also measures how much of the code the tests run, which says nothing of what is released
    told = [command.removesuffix(" ${{ matrix.coverage }}") for command in _commands(test)]
    on_linux = [command for command in told if not command.startswith("brew ")]
    assert on_linux == [*install, "ruff check .", several]
    assert _commands(timing) == [*install, "python -m pytest -q -m timing"]
    for command in {*on_linux, *_commands(timing)}:
        assert command in build, command
    # it does all that CI does and builds, so with less time it could be stopped where CI passed
    ci_limit, limit = (
        int(re.search(r"\n    timeout-minutes: (\d+)\n", text.split(f"\n  {job}:\n")[1]).group(1))
        for text, job in ((checks, "test"), (release, "build"))
    )
    assert limit >= ci_limit


def test_the_docs_say_how_to_upgrade_from_0_7_6_and_what_going_back_costs():
    block = flat(_upgrade(DECIDED))
    for phrase in (
        "That run reads, judges and cuts no file again",
        f"`document.json` stays `{DOCUMENT_FORMAT}`, and the chunks, the metadata and the manifest `{FORMAT}`",
        "`ragnaroq index FOLDER --dry-run` says beforehand",
        # a newer reading library is in the reading key, so a new environment can have files read again
        "as long as the libraries that read your files keep their versions",
        "`pip install --upgrade ragnaroq` leaves them as they are",
        "In a folder with 27 PDFs, the chunks came out the same to the byte",
        # another Python: CSV and JSON are read by Python itself, and the keyword index holds its Unicode version
        "**Another Python.**",
        "reads the CSV and JSON files again, once",
        "writes the keyword index again",
        "Run the server on the Python that indexes the folder",
        # a file that failed is not tried again by itself, and how to have it read without reading the rest
        "`file.failed`",
        "`format.unknown`",
        "is not read again by itself",
        "leave them out for one run with `--exclude`",
        # the Mac
        "**On a Mac.**",
        "`budget.page-memory`, `file.memory` or `reader.killed`",
        "raise `--page-memory-mb`",
        f"{DECIDED} and {VERSION} read each other's index, the keyword index and the vector index among it",
        "the vector index stays as it is",
        "Run the `ragnaroq index` of 0.7.6",
    ):
        assert phrase in block, phrase


def test_a_file_that_an_older_version_failed_over_is_read_again_after_a_run_without_it(tmp_path):
    """What the upgrade page says to do, so that not every file has to be read again with `--fresh`."""
    (tmp_path / "half.json").write_bytes(b'{"note": "Cut here \\ud83d"}')
    (tmp_path / "plain.md").write_bytes(b"# Rates\n\nThe rate is 5.\n")
    folder.index(tmp_path, Config(), engines=[])
    state = tmp_path / ".ragnaroq"
    # the entry that 0.7.6 left: a failure, under the keys that this version gives the file too
    failed = {
        **{"status": "failed", "rule": "file.failed", "strategy": "", "counts": {}, "chunk_ids": []},
        "error": "PydanticSerializationError while reading the file.",
    }
    manifest = json.loads((state / "manifest.json").read_bytes())
    for one in manifest["files"]:
        if one["path"] == "half.json":
            one.update(failed)
    (state / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    entry_file = state / "files" / folder.file_id("half.json") / "entry.json"
    stored = json.loads(entry_file.read_bytes())
    entry_file.write_text(json.dumps({**stored, **failed}), encoding="utf8")
    (entry_file.parent / "chunks.jsonl").write_bytes(b"")

    def status_of(patterns=()):
        folder.index(tmp_path, Config(exclude=patterns), engines=[])
        files = json.loads((state / "manifest.json").read_bytes())["files"]
        return {one["path"]: one["status"] for one in files}

    assert status_of() == {"half.json": "failed", "plain.md": "ok"}
    assert status_of(("half.json",)) == {"half.json": "skipped", "plain.md": "ok"}
    assert status_of() == {"half.json": "review", "plain.md": "ok"}


def test_the_docs_say_how_to_upgrade_from_0_7_5_and_what_going_back_costs():
    block = flat(_upgrade(ONCE))
    for phrase in (
        f"As from {DECIDED} (above)",
        "that run reads, judges and cuts no file again",
        # no verdict changes until a person decides
        "(commands.md#ragnaroq-review)",
        "Until you write that file, every verdict is the one that you had",
        f"{ONCE} and {DECIDED} read each other's index, the keyword index and the vector index among it",
        "(vector-databases.md#payload-only-updates)",
        "`person.unreadable`",
        # and the way back, with decisions in the folder and without
        "Run the `ragnaroq index` of 0.7.5",
        f"take `{decisions.REVIEW}` away and run the `ragnaroq index` of {DECIDED} once more first",
        "or give 0.7.5 `--fresh`",
        "goes on leaving out the lines that a person left out",
    ):
        assert phrase in block, phrase


def test_the_docs_say_how_to_upgrade_from_0_7_4_and_what_going_back_costs():
    block = flat(_upgrade(MOVES))
    for phrase in (
        f"As from {ONCE} (above)",
        "that run reads, judges and cuts no file again",
        # what a search gives, and how to have what it gave
        "is one hit",
        "`--all-copies`",
        "(serving.md#copies-and-repeated-text)",
        # the keyword index: both versions answer from the index of the other, but slowly
        "The keyword index is written again, once, which takes 5 to 7 seconds for 50,000 chunks",
        "Restart every server",
        f"{MOVES} and {ONCE} read each other's index",
        "neither uses the other's keyword index",
        # a store, and code
        "(vector-databases.md#showing-a-repeated-text-once)",
        "`also_at_more`",
        "Run the `ragnaroq index` of 0.7.4",
    ):
        assert phrase in block, phrase


def test_the_docs_say_how_to_upgrade_from_0_7_3_and_what_going_back_costs():
    block = flat(_upgrade(STAYS))
    for phrase in (
        f"As from {MOVES} (above)",
        "that run reads, judges and cuts no file again",
        # the servers: those of an older release say nothing, so the page must
        "Restart every server",
        f"A server of {STAYS} or older that is running",
        "goes on answering from the chunks that it had, and does not say so",
        f"{STAYS} cannot read the manifest of a folder that holds copies, two files with the same content, or a page",
        f"A folder with neither {STAYS} reads as before",
        "seems to work, until the first copy is in its folder or the first such page is read",
        # the pictures of a page: what an upgrade leaves, and how to have them recorded
        "Pages that show pictures",
        "(commands.md#pages-and-their-pictures)",
        # a store
        "is taken as moved by this run",
        "a store that leaves `moved` aside is still right",
        "(vector-databases.md#keeping-the-vectors-of-a-file-that-moved)",
        # going back
        "A folder without copies, in which no page that shows pictures was read since, goes back as it is",
        "reads every file again and lists every chunk in `chunks_added`, with `reset` `true`",
        "Remove `.ragnaroq/manifest.json` before that run",
        "takes over what is stored in `.ragnaroq/files/`",
    ):
        assert phrase in block, phrase


def test_the_docs_say_how_to_upgrade_from_0_7_2_and_what_going_back_costs():
    block = flat(_upgrade(LOWERED))
    for phrase in (
        "that run reads no file again",
        # an index that 0.7.2 made with one of the two switches
        "with `--trust-native` or `--same-letters`",
        "are judged again, once, from their stored `document.json`",
        "Without the switch those files are read again",
        # a store
        'Its `before` is `""`',
        "apply the lists of this run as they are, and save its `after`",
        "(vector-databases.md#seeing-that-a-run-was-missed)",
        # what an older release makes of the index: it stops, but a server that is running does not
        f"{LOWERED} and older cannot read the manifest that {STAYS} and later write",
        "goes on answering from the chunks that it had, and does not say so",
        "`--exclude` was accepted as short for `--exclude-script`",
        "`convert()` raised `ConversionError` for a file that is not a PDF",
        # going back
        "which it refuses",
        "reads every file again and lists every chunk in `chunks_added`, with `reset` `true`",
        "Remove `.ragnaroq/manifest.json` before that run",
        "takes over what is stored in `.ragnaroq/files/`",
    ):
        assert phrase in block, phrase


def test_an_entry_of_a_run_with_the_default_rules_holds_no_key_that_0_7_2_does_not_know(tmp_path):
    """So 0.7.2 takes over what is stored when the manifest is removed, as the upgrade page says of going back, and so
    does 0.7.3. Each refuses a key that it does not know. `judging` is new in 0.7.3. New in 0.7.4 are `pictures`, which
    only a page that names a picture beside it has, and `duplicate_of`, which only the manifest holds."""
    root = tmp_path / "folder"
    root.mkdir()
    (root / "harbours.pdf").write_bytes(harbours())
    (root / "same.pdf").write_bytes(harbours())
    known = set(
        "attempts bytes chunk_ids chunking counts error file_id format labels limit names ocr_limit path reader "
        "retry rule settings sha256 skipped status strategy".split()
    )
    assert folder.FileEntry.model_fields.keys() - known == {"judging", "pictures", "duplicate_of"}
    for config, new in (
        (Config(), set()),
        (Config(policy=Policy(accept_native_without_crosscheck=True)), {"judging"}),
    ):
        report = folder.index(root, config, engines=[])
        assert [entry.duplicate_of for entry in report.manifest.files] == ["", "harbours.pdf"]
        stored = [*(root / ".ragnaroq" / "files").glob("*/entry.json")]
        assert len(stored) == 2
        for path in stored:
            assert json.loads(path.read_bytes()).keys() - known == new
    (root / "plain.md").write_text("Berth 4 is closed.\n\n![Far](https://example.org/x.png)\n")
    (root / "page.md").write_text("Berth 4 is closed.\n\n![Plan](plan.png)\n")
    folder.index(root, Config(), engines=[])
    keys = {
        path: json.loads((root / ".ragnaroq" / "files" / folder.file_id(path) / "entry.json").read_bytes()).keys()
        for path in ("harbours.pdf", "same.pdf", "plain.md", "page.md")
    }
    assert {path: found - known for path, found in keys.items()} == {
        "harbours.pdf": set(),
        "same.pdf": set(),
        "plain.md": set(),
        "page.md": {"pictures"},
    }


def test_the_docs_say_how_to_upgrade_from_0_7_1_and_from_0_7_0():
    older = (
        *(DECIDED, ONCE, MOVES, STAYS, LOWERED, RAISED, LAYOUT, FASTER, FIXES),
        *(f"{RELEASE} or {POST}", PREVIOUS, NAMES_RELEASE),
        *("0.4.0", "0.3"),
    )
    assert re.findall(r"^## Upgrading from (.*)$", UPGRADING, re.M) == [*older]
    block = flat(_upgrade(RAISED))
    for phrase in (
        "that run reads the Word, HTML, Markdown, PowerPoint and Excel files again, once, and reuses every other "
        "file",
        "`ragnaroq index FOLDER --dry-run` says beforehand which files the run would read",
        "If it is interrupted, the next run goes on with the files that it did not come to",
        "Each file that is read again is in `changed`, and each of its chunks in `chunks_changed`, or in "
        "`chunks_added` or `chunks_removed` where the cut moved",
        f"(`5 \u03bcg`, where {RAISED} gave `5 mg`)",
        f"(`log\u20828`, where {RAISED} gave `log28`)",
        "embed again only those of `chunks_changed` whose `embedding_text` is not the one you embedded",
        "goes from `ok` to `review`",
        "on a line that is flagged `docx.symbol` or `pptx.symbol`",
        "goes from `review` to `ok`",
        "the names model is asked again only about a file whose text it would now read otherwise",
        "is read again only with `--fresh`",
        "The next run takes over the files that a killed run finished",
        f"{RAISED} reads every file again, once, and lists every chunk as added",
    ):
        assert phrase in block, phrase
    # from 0.7.0 the same files are read again, once, and what 0.7.1 changed comes with it
    block = flat(_upgrade(LAYOUT))
    for phrase in (
        f"(`5,000¹`, where {LAYOUT} gave `5,0001`)",
        f"(`FY 2024-25`, where {LAYOUT} gave `FY 202425`)",
        "goes from `ok` to `review`",
        "on a line that is flagged `docx.symbol`",
        f"{LAYOUT} reads every file again, once, and lists every chunk as added",
    ):
        assert phrase in block, phrase
    # from 0.6.2 every file is read again, as 0.7.0 did it
    block = flat(_upgrade(FASTER))
    for phrase in (
        "that run reads every file again, once",
        f"The chunks, the metadata and the manifest keep their format, `{FORMAT}`; `document.json` becomes "
        f"`{DOCUMENT_FORMAT}`",
        "Every file is in `changed`, and every chunk in one of three lists",
        "The chunks of files other than PDFs are the same as before, unless they hold a raised digit",
        "`--keep-furniture`",
        "the names model is asked again only about a file whose text it would now read otherwise",
        "`furniture:header`, `furniture:footer` or `furniture:page-number`",
        "its `source` can be `pdf-form`",
        f"{FASTER} reads every file again, once, and lists every chunk",
    ):
        assert phrase in block, phrase
    assert furniture.REASON == "furniture:"
    guide = DOCS["vector-databases.md"]
    for release in older:
        anchor = f"upgrading-from-{release.replace('.', '').replace(' ', '-')}"
        assert f"(upgrading.md#{anchor})" in guide, release
    assert f"# the first run of {VERSION} on a folder of an older release only\n" in guide
    assert (
        f"The first run of {VERSION} on a folder of {DECIDED}, of {ONCE}, of {MOVES}, of {STAYS} or of {LOWERED} "
        "reads no file again"
        in guide
    )


def test_the_docs_say_what_an_older_release_adds_to_the_upgrade():
    """Each section says from which one the reader goes on, and only what is new since its own release."""
    for release, after, phrases in (
        (LOWERED, STAYS, (f"{STAYS} brought these changes, too:", "`run`, `before` and `after`")),
        (
            RAISED,
            LOWERED,
            (f"{LOWERED} brought these changes, too:", "takes over the files that a killed run"),
        ),
        (LAYOUT, RAISED, (f"{RAISED} brought these changes, too:", "Word's hyphen that never breaks")),
        (FASTER, LAYOUT, (f"{LAYOUT} brought these changes, too:", "[Options](commands.md#options)")),
        (
            FIXES,
            FASTER,
            (
                "every file is read again, once",
                "[read once more](commands.md#what-was-left-unread)",
                "copy it beside the old one, then rename it",
                f"`.ragnaroq/index/{keyword.NAME}`",
                "`--jobs 1` reads one at a time",
                f"{FIXES} reads every file again as well",
            ),
        ),
        (
            f"{RELEASE} or {POST}",
            FIXES,
            (
                "a Markdown chunk cites the lines it runs over as one range, `lines 1–7`, and a single line as "
                "`line 5`, where 0.6.0 gave `lines 1–1–lines 7–7` and `lines 5–5`",
                "Most of them differ only in `cite` and `parent_cite`",
                "as do those of a Markdown file that `ragnaroq.toml` cuts with `records`",
            ),
        ),
        (PREVIOUS, RELEASE, ("`ragnaroq index ./my-folder --embed`", "`.ragnaroq/index/`")),
    ):
        block = flat(_upgrade(release))
        assert block.startswith(f"As from {after} (above)"), release
        for phrase in phrases:
            assert phrase in block, (release, phrase)


def harbours() -> bytes:
    """Three pages with a running header and a page number, and a divided word in the middle of the text."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(300, 400), invariant=1)
    for number in range(1, 4):
        rows = [f"Berth {number}.{row} is let to the owner of the ship that lies there," for row in range(14)]
        rows[6:8] = ["and the rent of it is due to the har-", "bour each spring."]
        page.setFont("Helvetica", 8)
        page.drawString(20, 385, "Register of harbours")
        for row, text in enumerate(rows):
            page.drawString(20, 350 - 12 * row, text)
        page.drawString(150, 12, str(number))
        page.showPage()
    page.save()
    return out.getvalue()


@pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")
def test_a_store_that_follows_the_upgrade_notes_holds_what_the_folder_holds(tmp_path, monkeypatch):
    """The lines that docs/vector-databases.md gives for the first run of this release, run as they are printed,
    on a folder whose PDF an older release read with its headers and page numbers, and with its divided words
    divided. Its chunks are then new, gone, and changed with the same or with another text to embed."""
    root = tmp_path / "folder"
    root.mkdir()
    (root / "notes.md").write_text("# Returns\n\nReturns are due by the end of July.\n", encoding="utf8")
    (root / "rates.csv").write_text("item,rate\nfood,5%\nfuel,18%\n", encoding="utf8")
    (root / "harbours.pdf").write_bytes(harbours())
    state, config = root / ".ragnaroq", Config(chunk_chars=300)
    with monkeypatch.context() as as_in_0_6_2:
        as_in_0_6_2.setattr(
            sys.modules["ragnaroq.semantic.paragraphs"],
            "joined",
            lambda lines, words: [(one, 0, len(one.text), " " if at else "") for at, one in enumerate(lines)],
        )
        report = folder.index(root, dataclasses.replace(config, drop_furniture=False), engines=[])
    for file in report.manifest.files:
        file.settings = "a key of 0.6.2"
        (state / "files" / file.file_id / "entry.json").write_text(file.model_dump_json(), encoding="utf8")
    (state / "manifest.json").write_text(report.manifest.model_dump_json(), encoding="utf8")

    def rows():
        return {c["id"]: c for c in map(json.loads, (state / "chunks.jsonl").read_text("utf8").splitlines())}

    store = rows()
    embedded = {i: chunk["embedding_text"] for i, chunk in store.items()}
    folder.index(root, config, engines=[])
    by_id, changes = rows(), json.loads((state / "changes.json").read_text("utf8"))
    assert len(changes["changed"]) == 3  # every file is read again
    [lines] = [
        code
        for code in re.findall(r"```python\n(.*?)```", DOCS["vector-databases.md"], re.S)
        if code.startswith(f"# the first run of {VERSION} on a folder of an older release only\n")
    ]
    names = {"changes": changes, "by_id": by_id, "embedded": embedded}
    exec(lines, names)
    relabelled, again = names["relabelled"], {*changes["chunks_changed"]} - {*names["relabelled"]}
    assert relabelled and again and changes["chunks_added"] and changes["chunks_removed"]
    assert {by_id[i]["metadata"]["path"] for i in again} == {"harbours.pdf"}
    for i in relabelled:
        store[i] = {**store[i], "metadata": by_id[i]["metadata"], "text": by_id[i]["text"]}  # its payload
    for i in {*again, *changes["chunks_added"]}:
        store[i] = by_id[i]
    for i in changes["chunks_removed"]:
        del store[i]
    assert store == by_id and any("the harbour each spring" in chunk["text"] for chunk in store.values())


@pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")
@pytest.mark.parametrize("release", [LAYOUT, RAISED])
def test_a_store_that_follows_the_upgrade_notes_from_0_7_holds_what_the_folder_holds(
    release, tmp_path, monkeypatch
):
    """The same lines on a folder as 0.7.0 left it, with a raised number run into the number before it, and as
    0.7.1 left it, with a lowered one run into the number after it. The web page and the Markdown file are read
    again and the CSV file is not. One chunk has another text to embed, and the others of the two files want only
    their payload set."""
    root = tmp_path / "folder"
    root.mkdir()
    # long enough to be cut: a document of under 1,500 characters is one chunk
    rent = "is let to the owner of the ship that lies there, and the rent of it is due to the harbour each spring. "
    berths = "".join(f"<h2>Berth {n}</h2><p>Berth {n} {rent * 3}</p>" for n in range(1, 9))
    page = f"<h1>Fees</h1><p>The fee is 5,000<sup>1</sup> for each licence, as log<sub>2</sub>8 is 3.</p>{berths}"
    (root / "fees.html").write_text(f"<html><body>{page}</body></html>", encoding="utf8")
    (root / "notes.md").write_text("# Returns\n\nReturns are due by the end of July.\n", encoding="utf8")
    (root / "rates.csv").write_text("item,rate\nfood,5%\nfuel,18%\n", encoding="utf8")
    state, config = root / ".ragnaroq", Config(chunk_chars=300)
    real = footnotes.written
    older, was, now = {
        # 0.7.0 wrote every part where it stands; 0.7.1 wrote a raised number raised, and a lowered one in place
        LAYOUT: (
            lambda parts: "".join(text for text, _ in parts),
            "The fee is 5,0001 for",
            "The fee is 5,000¹ for",
        ),
        RAISED: (
            lambda parts: real([(text, set_ is True) for text, set_ in parts]),
            "as log28 is 3",
            "as log₂8 is 3",
        ),
    }[release]
    with monkeypatch.context() as as_it_was:
        as_it_was.setattr(footnotes, "written", older)
        # in this process, where the reading of the older release is in place; that is in no key
        report = folder.index(root, dataclasses.replace(config, isolate_pages=False), engines=[])
    read_again = {file.file_id for file in report.manifest.files if not file.path.endswith(".csv")}
    for file in report.manifest.files:
        if file.file_id in read_again:
            file.settings = f"a key of {release}"
            (state / "files" / file.file_id / "entry.json").write_text(
                file.model_dump_json(), encoding="utf8"
            )
    (state / "manifest.json").write_text(report.manifest.model_dump_json(), encoding="utf8")

    def rows():
        return {c["id"]: c for c in map(json.loads, (state / "chunks.jsonl").read_text("utf8").splitlines())}

    store = rows()
    assert any(was in chunk["text"] for chunk in store.values())
    embedded = {i: chunk["embedding_text"] for i, chunk in store.items()}
    folder.index(root, config, engines=[])
    by_id, changes = rows(), json.loads((state / "changes.json").read_text("utf8"))
    assert len(read_again) == 2 and set(changes["changed"]) == read_again
    assert {by_id[i]["metadata"]["path"] for i in changes["chunks_changed"]} == {"fees.html", "notes.md"}
    assert not changes["chunks_added"] and not changes["chunks_removed"]
    [lines] = [
        code
        for code in re.findall(r"```python\n(.*?)```", DOCS["vector-databases.md"], re.S)
        if code.startswith(f"# the first run of {VERSION} on a folder of an older release only\n")
    ]
    names = {"changes": changes, "by_id": by_id, "embedded": embedded}
    exec(lines, names)
    relabelled, again = names["relabelled"], {*changes["chunks_changed"]} - {*names["relabelled"]}
    assert len(relabelled) > 1 and len(again) == 1
    for i in relabelled:
        store[i] = {**store[i], "metadata": by_id[i]["metadata"], "text": by_id[i]["text"]}  # its payload
    for i in again:
        store[i] = by_id[i]
    assert store == by_id and any(now in chunk["text"] for chunk in store.values())


def test_the_roadmap_marks_0_6_done_locally_with_remote_next_and_0_5_still_to_come():
    text = DOCS["roadmap.md"]
    lines = text.splitlines()
    done = next(line for line in lines if line.startswith("| **0.6** ✓ |"))
    for phrase in ("Done in 0.6.0", "local", "Next, as 0.6.x", "remote"):
        assert phrase in done, phrase
    review = next(line for line in lines if line.startswith("| 0.5 |"))
    assert "✓" not in review and "review UI" in review
    assert "0.6 came before 0.5" in flat(text)
    assert lines.index(review) < lines.index(done)
    assert f"`{embed.DEFAULT}`" in flat(text.split("## Open questions")[1])
    assert "(serving.md)" in text
    # the roadmap's row and the status table give the held-out MRR as the held-out report does
    scores = _report(RETRIEVAL_HELDOUT)["scores"]["heldout"]
    measured = f"hybrid MRR {scores['hybrid']['mrr']:.3f} against BM25's {scores['bm25']['mrr']:.3f}"
    assert measured in done
    assert measured in next(line for line in STATUS.splitlines() if "ragnaroq index --embed" in line)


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
    fixed = flat(section(entry(PREVIOUS), "Fixed"))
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
    changed = flat(section(entry(PREVIOUS), "Changed"))
    for phrase in (
        "`CHUNKING_VERSION` is `2`.** It is part of every file's chunking key",
        'The PDF reading is version 2** (`READING_VERSIONS["pdf"]`)',
        "reads every PDF again, once, whether or not its ruled boxes change",
        "that run cross-checks every text-layer PDF page again",
        "No other format is read again",
        f"Format versions are `{PREVIOUS}`",
        "the folder's `metadata.json` gains `confirm`",
        f"A 0.1 to {NAMES_RELEASE} `document.json` still loads and is restamped `{PREVIOUS}`",
        f"A {NAMES_RELEASE} or 0.4.0 index is upgraded in place",
        '"Upgrading from 0.4.1"',
        "every file is in `changed`",
        "the old one is in `chunks_removed` and the new one in `chunks_added`",
        "Every other chunk keeps its id and is in `chunks_changed`",
        "unless its file is a PDF that the new reading reads otherwise",
        "On the upgrade, the names model is asked again for every PDF,** when the names stage is on",
        "A file's names key holds its reading key",
        "no longer keeps one chunk for each id",
        f"every document's `metadata.json` is stamped `{PREVIOUS}`",
        "`chunking/marks.py`",
    ):
        assert phrase in changed, phrase


def test_the_changelog_measured_of_0_4_2_copies_the_golden_and_the_upgrade():
    measured = flat(section(entry(PREVIOUS), "Measured"))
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
    assert "- **Names.**" in section(entry(PREVIOUS), "Measured")


def _pdf_tables_row(label: str) -> tuple[str, str]:
    """A row of the CUAD table of the PDF tables report: before and after."""
    row = next(line for line in PDF_TABLES.splitlines() if line.startswith(f"| {label} |"))
    before, after = (cell.strip() for cell in row.strip("|").split("|")[1:])
    return before, after


def test_the_changelog_measured_of_0_4_2_copies_the_pdf_tables_report_and_the_generated_report():
    measured = flat(section(entry(PREVIOUS), "Measured"))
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
    limits = flat(section(entry(PREVIOUS), "Known limits"))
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
    intro = flat(entry(PREVIOUS).split("\n### ")[0])
    assert (
        "Only a definition chunk whose cut changed gets a new id, and, in a PDF whose ruled boxes are now read "
        "as text, a chunk whose lines changed and the summary of a table whose number on its page changed, "
        "which can take the id another table's summary had." in intro
    )
    changed = flat(section(entry(PREVIOUS), "Changed"))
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
    guide = flat(DOCS["vector-databases.md"])
    for phrase in (
        "embed and upsert the rest of `chunks_changed` with `chunks_added`",
        "(for a table's summary chunk, its table's id, as `p1-t2`: the table's number on its page)",
        "So has a table's summary chunk when a new reading finds another number of tables before its table on "
        "the page",
    ):
        assert phrase in guide, phrase
    assert "(for a table's summary chunk, its table's id, as `p1-t2`)" in _row(OUTPUT, "`id`")
    # the code the docs describe: a summary's id is made from its table's id
    source = (ROOT / "src" / "ragnaroq" / "chunking" / "additions.py").read_text(encoding="utf8")
    assert 'what_prefix="summary:",\n                what_key=para.table.id,' in source


def test_the_docs_say_how_to_upgrade_from_0_4_1():
    block = flat(_upgrade(NAMES_RELEASE))
    assert block.startswith(f"As from {PREVIOUS} (above): every file is read again, once")
    for phrase in (
        f"the manifest becomes `{FORMAT}`",
        f"Every chunk is stamped `{FORMAT}`",
        "the old one is in `chunks_removed` and the new one in `chunks_added`",
        "The folder's file gains `confirm` ([What the stage writes](names.md#what-the-stage-writes))",
        "every name is made again from the model's answer, because the rules that back a name changed "
        f"(`BACKING_VERSION` is `{stage.BACKING_VERSION}`)",
        "becomes a proposal",
        "A path that `[confirm]` or `[reject]` holds twice still stops the run, now with a message that names "
        "both lines",
        'when the path is written under its `[confirm]` or `[reject]` header or in a `[confirm."path"]` table; '
        "written another way, it keeps TOML's message",
    ):
        assert phrase in block, phrase
    assert (
        'The same path twice under the `[confirm]` or `[reject]` header, or in a `[confirm."path"]` table, stops '
        "the run with a message that names both lines"
    ) in flat(NAMES_DOC)
    writes = flat(NAMES_DOC.split("\n## What the stage writes\n")[1].split("\n## ")[0])
    assert "the model and the version of what the model reads (`NAMES_VERSION`)" in writes
    assert "The rules that back a name have their own version (`BACKING_VERSION`)" in writes
    assert "the version of the rules" not in writes


def test_the_docs_say_where_a_definition_ends():
    flat_text = flat(CHUNKING)
    assert "a semicolon does not" in flat_text
    assert "`developed. 2.4`" in flat_text


def test_the_docs_say_what_counts_as_a_pdf_table():
    decides = flat(DOCS["how-it-works.md"].split("\n## How it decides\n")[1].split("\n## ")[0])
    assert "A ruled region of a PDF page is a table only when it sets text in columns" in decides
    assert f"at least half of the text is in cells of {native.SENTENCE_WORDS} words or more" in decides
    before, after = (cell.split(" (")[1].rstrip(")") for cell in _pdf_tables_row("Table lines"))
    assert f"table lines fell from {before} of all lines to {after}" in decides
    assert "A ruled box on a PDF page is a table only when it sets text in columns (0.4.2)" in flat(
        DOCS["chunking.md"]
    )


def test_no_document_says_two_chunks_can_share_an_id_any_more():
    for text in (README, *DOCS.values()):
        assert "Two chunks can share an id" not in text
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
        for bullet in _bullets(section(entry(PREVIOUS), "Measured"))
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
    # docs/names.md and docs/evaluating.md give the same report beside the 0.4.1 one
    timing = f"{seconds['median']}, {seconds['p95']}, {seconds['max']} ({seconds['asked']} documents)"
    assert _cells(_row(NAMES_DOC, f"Tuning set, at the rules of {PREVIOUS}")) == [
        _score(issuer),
        _score(parties),
        timing,
    ]
    evaluating = DOCS["evaluating.md"]
    row = next(line for line in evaluating.splitlines() if line.startswith("| ") and cited in line)
    assert _cells(row) == [_score(issuer), _score(parties), str(new["dropped"]), timing, cited]
    assert row.startswith(f"| The tuning set, at the rules of {PREVIOUS} |")
    assert (
        f"{issuer['proposals_right']} right and {issuer['proposals_wrong']} wrong for issuer and "
        f"{parties['proposals_right']} right and {parties['proposals_wrong']} wrong for parties at {PREVIOUS}"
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
    for label, report in ((f"Tuning set, {NAMES_RELEASE}", old), (f"Tuning set, {PREVIOUS}", new)):
        assert rows[label] == {"issuer": _score(report["issuer"]), "parties": _score(report["parties"])}, (
            label
        )

    def counts(label: str) -> dict:
        return {role: _counts(cell.split(" (")[0]) for role, cell in rows[label].items()}

    before = counts(f"Development set, {NAMES_RELEASE}")
    unguarded = counts(f"Development set, {PREVIOUS} reading without the guards")
    after = counts(f"Development set, {PREVIOUS}")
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
        f"The whole development set, {PREVIOUS}: parties {_dev(*after['parties'])}, issuer "
        f"{_dev(*after['issuer'])}. At {NAMES_RELEASE}: parties {_dev(*before['parties'])}, issuer "
        f"{_dev(*before['issuer'])}." in bullet
    )
    right, wrong, labelled = unguarded["parties"]
    assert (
        f"Before the guards, the {PREVIOUS} reading gave the whole development set parties {right} / {wrong} / "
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
    fixed = flat(section(entry(PREVIOUS), "Fixed"))
    first = "**A role definition whose term names a document backs no party.**"
    second = "**The buyers in an earlier deal back no party.**"
    document, deal = fixed[fixed.index(first) : fixed.index(second)], fixed[fixed.index(second) :]
    # the words of each list, as the code has them
    contract, instruments, last = re.search(
        r"is a contract word \(([a-z, ]+)\) or one of ([a-z, ]+?) and ([a-z]+)\.", document
    ).groups()
    assert set(contract.split(", ")) == names.CONTRACT_WORDS
    assert {*instruments.split(", "), last} == names.INSTRUMENT_WORDS
    readme = flat(_row(NAMES_DOC, "`party.definition`"))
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
    changed = flat(section(entry(PREVIOUS), "Changed"))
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
        "from the answer it keeps, without the model." in flat(entry(PREVIOUS))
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
    limits = flat(section(entry(PREVIOUS), "Known limits"))
    assert quoted in limits
    text = f"LICENSE AGREEMENT\n\n{sentence.format(quoted)}{test_names.EXECUTED}"
    found = test_names.named(text, test_names.Reply((), (name,)))
    if backed:
        assert test_names.party_pairs(found) == [(name, "party.definition")]
    else:
        assert found.parties == [] and test_names.proposed(found) == [name]


def test_every_doc_gives_the_list_walk_its_window_as_the_code_has_it():
    window = names._WINDOW
    row = flat(_row(NAMES_DOC, "`party.definition`"))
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
    limits = flat(section(entry(PREVIOUS), "Known limits"))
    assert f"as only those {window} characters are read for the list" in limits
    # no other count of characters stands beside the walk in these passages
    for text in (row, record, flat(entry(PREVIOUS))):
        counts = {int(n) for n in re.findall(r"(\d+) characters (?:before|back|are read|was read)", text)}
        counts |= {int(n) for n in re.findall(r"(?:only|those) (?:the )?(\d+) characters", text)}
        assert counts == {window}, counts


def test_the_changelog_known_limits_of_0_4_2_name_the_guards_and_the_stamp():
    limits = flat(section(entry(PREVIOUS), "Known limits"))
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


def test_the_changelog_opens_with_0_7_7_and_keeps_the_entries_before_it():
    headings = re.findall(r"^## (.*)$", CHANGELOG, re.M)
    assert headings[:15] == [
        f"{VERSION} — 31 December 2026",
        f"{DECIDED} — 29 December 2026",
        f"{ONCE} — 28 December 2026",
        f"{MOVES} — 28 December 2026",
        f"{STAYS} — 25 December 2026",
        f"{LOWERED} — 25 December 2026",
        f"{RAISED} — 25 December 2026",
        f"{LAYOUT} — 24 December 2026",
        f"{FASTER} — 23 December 2026",
        f"{FIXES} — 10 December 2026",
        f"{POST} — 8 December 2026",
        f"{RELEASE} — 8 December 2026",
        f"{PREVIOUS} — 4 December 2026",
        f"{NAMES_RELEASE} — 3 December 2026",
        "0.4.0 — 29 November 2026",
    ]
    assert re.findall(r"^### (.*)$", entry(DECIDED), re.M) == ["Added", "Changed", "Measured", "Known limits"]
    for version in (VERSION, ONCE, MOVES, STAYS):
        assert re.findall(r"^### (.*)$", entry(version), re.M) == [
            "Added",
            "Changed",
            "Fixed",
            "Measured",
            "Known limits",
        ]
    for version in (LOWERED, RAISED):
        assert re.findall(r"^### (.*)$", entry(version), re.M) == [
            "Changed",
            "Fixed",
            "Measured",
            "Known limits",
        ]
    for version in (LAYOUT, FASTER):
        assert re.findall(r"^### (.*)$", entry(version), re.M) == ["Added", "Changed", "Fixed", "Measured"]
    assert re.findall(r"^### (.*)$", entry(FIXES), re.M) == ["Fixed", "Changed"]
    assert re.findall(r"^### (.*)$", entry(POST), re.M) == ["Changed"]
    assert re.findall(r"^### (.*)$", entry(RELEASE), re.M) == ["Added", "Changed", "Measured", "Known limits"]
    assert re.findall(r"^### (.*)$", entry(PREVIOUS), re.M) == [
        "Fixed",
        "Changed",
        "Measured",
        "Known limits",
    ]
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
        *(_code(f"[{table}]") for table in overrides.NAME_TABLES),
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
    tables = [_code(f"[{table}]") for table in ("chunking", *overrides.NAME_TABLES)]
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


# --- docs/names.md, built from the constants ----------------------------------------------------------------


def _names_section() -> str:
    return NAMES_DOC.split("# Names: issuer and parties\n", 1)[1]


def _row(text: str, first: str) -> str:
    return next((line for line in text.splitlines() if line.startswith(f"| {first} |")), "")


def _names_problems(text: str) -> list[str]:
    """What docs/names.md does not state as the code has it."""
    flat = " ".join(text.split())
    pin = namer.CANDIDATES[namer.DEFAULT]
    tables = [_code(f"[{table}]") for table in overrides.NAME_TABLES]
    phrases = [
        f"at most {places.MODEL_INPUT_CHARS:,} characters a document",
        f"A list holds at most {rules.CHUNK_LIST_LIMIT} values",
        f"more than {names.MAX_NAMES} names in a list",
        f"at most {namer.MAX_NEW_TOKENS} new tokens",
        f"shorter than {names.MIN_NAME_CHARS} characters or longer than {names.MAX_NAME_CHARS}",
        f"(default {NamesSettings().seconds:g})",
        f"(`{pin.repo}`, Apache-2.0), loaded in {pin.dtype}: about {pin.size} of files",
        f"## `ragnaroq.toml`: {_listed(tables)}",
        f"{_WORDS[len(tables)].capitalize()} tables join `[chunking]`",
    ]
    problems = [phrase for phrase in phrases if phrase not in flat]
    problems += [f"no [{table}] example" for table in overrides.NAME_TABLES if f"\n[{table}]\n" not in text]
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


def test_the_names_page_is_written_from_the_constants():
    assert NAMES_DOC.startswith("# Names: issuer and parties\n")
    assert "\n## `ragnaroq.toml`: `[names]`, `[confirm]` and `[reject]`\n" in NAMES_DOC
    assert _names_problems(_names_section()) == []
    default = NamesSettings().seconds
    measured = float(
        re.search(r"three times the 95th percentile .*? \(([\d.]+) seconds\), rounded up", NAMES_DOC).group(1)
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
    (overrides, "NAME_TABLES", (*overrides.NAME_TABLES, "aliases")),
]


@pytest.mark.parametrize(
    ("module", "constant", "other"), _NAMES_CONSTANTS, ids=[c for _, c, _ in _NAMES_CONSTANTS]
)
def test_changing_a_names_constant_makes_the_names_page_check_fail(monkeypatch, module, constant, other):
    assert _names_problems(_names_section()) == []
    monkeypatch.setattr(module, constant, other)
    assert _names_problems(_names_section()) != []


def test_the_docs_give_the_held_out_and_tuning_numbers():
    flat = " ".join(NAMES_DOC.split())
    a, b, tuning = (names_report(name) for name in NAMES_REPORTS)
    assert b["issuer"]["right"] == b["issuer"]["wrong"] == b["parties"]["wrong"] == 0
    status = _row(
        STATUS,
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
        row = next(line for line in NAMES_DOC.splitlines() if line.startswith(f"| {rows[name]}, "))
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


def test_the_docs_say_how_to_upgrade_from_0_4_0():
    block = flat(_upgrade("0.4.0"))
    assert block.startswith(f"As from {NAMES_RELEASE} (above): every file is read again, once")
    for phrase in (
        f"the manifest becomes `{FORMAT}`",
        'Every chunk gains the two keys `issuer` and `parties`, which hold `[""]` without `--semantic`',
        "Add `--semantic` to that run or a later one",
        _listed([_code(f"[{table}]") for table in overrides.NAME_TABLES]),
    ):
        assert phrase in block, phrase


def test_the_upgrade_from_0_3_lands_on_the_0_4_2_format():
    block = " ".join(_upgrade("0.3").split())
    golden = sorted((ROOT / "tests" / "golden" / "baseline-0.3").glob("*.jsonl"))[0]
    keys_0_3 = json.loads(golden.read_text(encoding="utf8").splitlines()[0])["metadata"]
    added = [key for key in METADATA_KEYS if key not in keys_0_3]
    assert set(NAME_KEYS) <= set(added)
    assert f"the manifest becomes `{FORMAT}`" in block
    assert (
        f"the format is `{FORMAT}` ({len(added)} new metadata keys, `issuer` and `parties` among them)"
        in block
    )
    tables = [_code(f"[{table}]") for table in overrides.TABLES]
    assert f"one that holds any table other than {_listed(tables)} is refused" in block


def test_the_readme_and_the_status_page_are_about_0_7_7():
    for text in (README, STATUS):
        assert f"Version {VERSION}:" in text
        for version in (DECIDED, ONCE, MOVES, STAYS, LOWERED, RAISED, LAYOUT, FASTER):
            assert f"Version {version}:" not in text
        assert "versioned `0.4.0`" not in text and f"versioned `{NAMES_RELEASE}`" not in text
    assert f"versioned `{DOCUMENT_FORMAT}`; a 0.1 to {FASTER} `document.json` still loads" in STATUS
    assert f"The chunks and the metadata are versioned `{FORMAT}`" in STATUS
    # the limits of the names, which 0.4.2 was the last to change
    assert f"lists every limit of {PREVIOUS}, with its cost" in NAMES_DOC
    assert NAMES_DOC.startswith("# Names: issuer and parties\n") and "\n## Measuring the names\n" in NAMES_DOC
    assert f"]({BLOB}docs/names.md)" in README and f"]({BLOB}docs/status.md)" in README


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


# The documents of references/ that the docs link or quote: the sets' READMEs, the names record and the
# reports. Never the held-out folders, which stay closed.
REFERENCE_DOCS = [
    "references/README.md",
    "references/chunking/README.md",
    *(str(path.relative_to(ROOT)) for path in sorted((ROOT / "references" / "retrieval").glob("*.md"))),
    "references/names/README.md",
    "references/layout/README.md",
    *(str(path.relative_to(ROOT)) for path in sorted(RESULTS.glob("*.md"))),
]
# A row of a reading report that quotes a line of a document as read (`| p1-l5 | ...`): a form's own
# "Step 1:" is the document's text, not a plan's step.
_QUOTED_LINE = re.compile(r"^\| p\d+-l\d+ \|.*$", re.M)


def test_no_document_for_readers_names_a_ruling_or_a_plan_task():
    texts = {"README.md": README, "CHANGELOG.md": CHANGELOG}
    texts |= {path.name: path.read_text(encoding="utf8") for path in sorted((ROOT / "docs").glob("*.md"))}
    texts |= {name: _QUOTED_LINE.sub("", (ROOT / name).read_text(encoding="utf8")) for name in REFERENCE_DOCS}
    assert "references/names/README.md" in texts and "references/results/2026-12-03-names-tuning.md" in texts
    for name, text in texts.items():
        assert not re.findall(r"(?<![\w-])R[1-9]\d?(?![\w-])", text), name
        assert not re.findall(r"\b(?:Task|Step)s? \d+", text), name
        assert not re.findall(r"plan deviation|\b[Rr]uling R", text), name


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


def test_the_docs_have_an_upgrade_section_and_the_vector_guide_points_to_it():
    assert "\n## Upgrading from 0.3\n" in UPGRADING
    assert f"]({BLOB}docs/upgrading.md)" in README
    block = _upgrade("0.3")
    for phrase in ("chunks_removed", "read again, once", "200 to 4,000", "embed the whole folder again"):
        assert phrase in block, phrase


@pytest.mark.skipif(sys.platform == "win32", reason="ragnaroq index works on Linux and macOS only")
def test_the_limits_page_lists_only_file_types_that_are_skipped(tmp_path):
    """Its entry goes when a type gets its reader."""
    import docx

    part = DOCS["limits.md"].split("\n## Files it does not read\n")[1].split("\n## ")[0]
    suffixes = set(re.findall(r"`(\.[a-z]+)`", part))
    assert len(suffixes) == 40
    docx.Document().save(tmp_path / "package")
    package = (tmp_path / "package").read_bytes()
    (tmp_path / "package").unlink()
    root = tmp_path / "root"
    root.mkdir()
    for number, suffix in enumerate(["", *sorted(suffixes)]):
        for kind, data in {"text": b"The council keeps the register.\n", "package": package}.items():
            (root / f"{number}-{kind}{suffix}").write_bytes(data)
    steps = folder.plan(root, Config(), engines=[]).steps
    assert len(steps) == 82 and {(step.action, step.why) for step in steps} == {("skipped", "unsupported")}


def test_every_page_that_explains_trust_native_says_that_an_engine_still_checks(capsys):
    """The policy is read only for a line that has no other reading (`policy.decide_line`), as
    `test_trust_native_with_an_engine_still_cross_checks` shows."""
    with pytest.raises(SystemExit):
        main(["index", "--help"])
    told = {"--help": capsys.readouterr().out, "README.md": README}
    told |= {name: DOCS[name] for name in ("ocr.md", "how-it-works.md")}
    for where, text in told.items():
        assert "still checks every page" in flat(text), where


def test_the_docs_say_which_schema_the_command_prints_and_which_scripts_a_chunk_names():
    assert "schema of one document's entry" in DOCS["metadata.md"]
    assert "schema of one document's entry" in section(entry("0.4.0"), "Added")
    assert "union of the scripts of the whole lines" in CHUNKING
    row = next(line for line in DOCS["chunking.md"].splitlines() if line.startswith("| `scripts`"))
    assert "one script to a chunk" not in row and "usually one" in row
    assert "one script to a chunk" not in DOCS["roadmap.md"]


# --- the 0.4 sections, now in docs/ ----------------------------------------------------------------------------


def test_the_docs_keep_the_0_4_sections():
    for text in (README, STATUS):
        assert "versioned `0.3.0`" not in text
        assert "works on Linux and macOS only in 0.3" not in text
    assert DOCS["metadata.md"].startswith("# Metadata: `metadata.json`\n")
    for page, heading in (
        ("chunking.md", "## Chunking strategies"),
        ("chunking.md", "## Overrides: `ragnaroq.toml`"),
        ("measuring.md", "## Measuring the chunks"),
    ):
        assert f"\n{heading}\n" in DOCS[page], heading
    assert "evaluate references/chunking/generated --chunking" in DOCS["measuring.md"]


def test_the_chunking_page_lists_the_strategies_with_the_rules_that_choose_them():
    for name in rules.STRATEGIES:
        assert f"`{name}`" in CHUNKING, name
    for number in (
        f"{rules.SINGLE_MAX_CHARS:,}",
        str(rules.FAQ_MIN_PAIRS),
        f"{rules.FAQ_MIN_SHARE:.0%}",
        str(rules.NUMBERED_MIN),
        f"{rules.SECTIONED_MIN_CHARS:,}",
        f"{rules.TABLE_SHARE:.0%}",
    ):
        assert number in CHUNKING, number
    for kind in ("spreadsheet", "slides", "data", "faq", "numbered", "sectioned", "prose"):
        assert f"`{kind}`" in CHUNKING, kind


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


# The rules and their limits, as the docs give them: the chunking page, and the chunk keys of the output page,
# which give the list limit.
RULES_DOCS = CHUNKING + "\n" + OUTPUT


@pytest.mark.parametrize("name", ["chunking.md and output.md", "chunking.md"])
def test_every_threshold_is_written_in_the_rules_tables_as_the_code_has_it(name):
    if name == "chunking.md":  # the list limit is written in the output page and the vector guide
        assert [p for p in _missing_phrases(CHUNKING) if "values" not in p] == []
    else:
        assert _missing_phrases(RULES_DOCS) == []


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
    assert _missing_phrases(RULES_DOCS) == []
    monkeypatch.setattr(rules, constant, other)
    assert _missing_phrases(RULES_DOCS) != []


def test_the_chunking_page_gives_the_override_keys_and_limits():
    for word in ("strategy", "max_chars", "min_chars", "200 to 4,000", "half of", "--strategy", "fnmatch"):
        assert word in CHUNKING, word
    assert set(overrides.KEYS) == {"strategy", "max_chars", "min_chars"}
    assert rules.MAX_CHARS_LIMITS == (200, 4000)


def test_the_docs_list_every_chunk_key_and_the_list_limits():
    for key in METADATA_KEYS:
        assert f"`{key}`" in OUTPUT, key
    assert f"at most {rules.CHUNK_LIST_LIMIT} values" in OUTPUT
    assert f"A list field holds at most {rules.DOC_LIST_LIMIT:,} values" in DOCS["metadata.md"]
    assert '[""]' in OUTPUT and '[""]' in README


def test_the_chunking_page_says_how_scripts_and_headings_are_kept():
    for phrase in ("Deva+Latn", "dominant script", "heading-only", "never cut by script"):
        assert phrase in CHUNKING, phrase


@pytest.mark.parametrize(
    "text", [DOCS["measuring.md"], DOCS["evaluating.md"]], ids=["measuring", "evaluating"]
)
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


def test_the_docs_have_a_note_on_the_timing_tests():
    for text in (DOCS["development.md"], DOCS["evaluating.md"]):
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


_FENCED = re.compile(r"^```.*?^```", re.S | re.M)


def _anchors(text: str) -> set[str]:
    """The anchors GitHub makes of a page's headings: lower case, every character but letters, digits, `_`,
    `-` and spaces dropped, spaces made hyphens, and a repeated heading numbered `-1`, `-2`."""
    seen: dict[str, int] = {}
    anchors = set()
    for heading in re.findall(r"^#{1,6} (.+)$", _FENCED.sub("", text), re.M):
        slug = re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")
        anchors.add(f"{slug}-{seen[slug]}" if seen.get(slug) else slug)
        seen[slug] = seen.get(slug, 0) + 1
    return anchors


def _links(text: str) -> list[str]:
    return re.findall(r"\]\(([^)\s]+)\)", _FENCED.sub("", text))


TREE = "https://github.com/pTidke/ragnaroq/tree/main/"
# The pages whose links are checked: the README, the changelog, docs/ and the READMEs of references/.
LINKED_PAGES = [
    "README.md",
    "CHANGELOG.md",
    *(f"docs/{name}" for name in DOCS),
    "references/README.md",
    "references/chunking/README.md",
    "references/retrieval/README.md",
    "references/names/README.md",
    "references/layout/README.md",
]


@pytest.mark.parametrize("name", LINKED_PAGES)
def test_every_link_and_anchor_resolves(name):
    """Each relative link of the README, the changelog, docs/ and the READMEs of references/, each absolute
    link into this repository's main branch, and each `#anchor` of them names a file, and a heading of it,
    that exist."""
    path = ROOT / name
    for target in _links(path.read_text(encoding="utf8")):
        if target.startswith((BLOB, TREE)):
            prefix = BLOB if target.startswith(BLOB) else TREE
            where = ROOT / target[len(prefix) :].split("#")[0]
        elif re.match(r"https?:|mailto:", target):
            continue
        else:
            where = path.parent / target.split("#")[0] if not target.startswith("#") else path
        assert where.exists(), (name, target)
        if "#" in target and where.suffix == ".md":
            assert target.split("#", 1)[1] in _anchors(where.read_text(encoding="utf8")), (name, target)


def test_the_anchor_check_knows_a_heading_from_a_missing_one():
    names_page = _anchors(NAMES_DOC)
    assert {"ragnaroqtoml-names-confirm-and-reject", "what-the-stage-writes"} <= names_page
    assert "overrides-ragnaroqtoml" in _anchors(CHUNKING)
    assert "upgrading-from-041" in _anchors(UPGRADING) and "upgrading-from-0.4.1" not in _anchors(UPGRADING)
    assert "names-issuer-and-parties" not in _anchors(README)  # the names moved to docs/names.md
    assert _anchors("# A\n\n## A\n\n```\n# not a heading\n```\n") == {"a", "a-1"}


def test_the_readme_links_work_on_pypi_too():
    """The README is the package's description on PyPI, where a relative link leads nowhere: every link of it
    is absolute, or an anchor of the README itself."""
    assert len(_links(README)) > 20
    for target in _links(README):
        assert target.startswith(("https://", "#")), target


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


SIGNS = ROOT / "references" / "signs"


def test_the_signs_folder_holds_a_key_for_each_file_and_scores_ok_on_each(tmp_path, capsys):
    """Numbers set above and below the line, Word's own hyphen and fonts with codes of their own, each as a
    person reads it off the page. They are beside the demo folder and not in it: tests count the files of that
    one, and compare them with what earlier versions read."""
    files = sorted(path.name for path in SIGNS.iterdir() if not path.name.endswith(".expected.jsonl"))
    assert files == ["signs.docx", "signs.html", "signs.md", "signs.pptx", "signs.xlsx"]
    assert sorted(path.name for path in SIGNS.glob("*.jsonl")) == [f"{name}.expected.jsonl" for name in files]
    code = main(["evaluate", str(SIGNS), "--out", str(tmp_path / "signs")])
    assert code == 0 and json.loads(capsys.readouterr().out)["exact"] == {"files": 5, "ok": 5, "failed": []}


def test_the_signs_keys_say_what_a_person_reads_and_which_line_must_be_flagged():
    def keyed(name: str) -> list[dict]:
        return [
            json.loads(line) for line in (SIGNS / f"{name}.expected.jsonl").read_text("utf8").splitlines()
        ]

    word = keyed("signs.docx")
    assert [item.get("text") for item in word] == [
        "Notes on Rates",
        "For FY 2024-25 the limit is 5,000¹ rupees.",  # Word's hyphen that never breaks, and a raised number
        "The cap is 1.2 × 10⁶ rupees.",  # the sign is a `w:sym` of the font Symbol
        "Income ≤ 7 lakh pays no tax.",  # typed as £ and set in Symbol
        "Interest runs for 2¹⁄₂ years.",
        "A doubling takes log₂8 = 3 periods.",
        None,  # a tick of Wingdings: the reader does not know the font, and must say so
    ]
    assert word[-1]["flag"] == "docx.symbol" and keyed("signs.pptx")[-1] == {
        "anchor": {"type": "pptx", "slide": 1, "shape": "Content 2", "paragraph": 3},
        "flag": "pptx.symbol",
    }
    for name, lines in {"signs.pptx": 3, "signs.xlsx": 3, "signs.html": 3, "signs.md": 2}.items():
        texts = [item["text"] for item in keyed(name) if "text" in item]
        assert sum(any(sign in text for sign in "¹₂≤") for text in texts) == lines, name
    for text in (DOCS["evaluating.md"], (ROOT / "references" / "README.md").read_text(encoding="utf8")):
        assert "ragnaroq evaluate references/signs --out results/signs" in text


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
    size = re.search(r"\*\*(?:Size|Maximum)\.\*\*.*", CHUNKING).group()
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
    for text in (CHUNKING, entry("0.4.0")):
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
    for text in (README, entry("0.4.0"), *DOCS.values()):
        assert "These are the only chunks that name more than one" not in text
        assert "Tables and heading-led chunks are the only chunks that name more than one" not in text
        assert "No other chunk mixes scripts" not in text
    for text in (CHUNKING, entry("0.4.0")):
        assert "trails the last run" in text
