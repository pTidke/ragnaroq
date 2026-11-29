"""Release 0.4.0: the version, and the documents that describe the release, checked against the code and
the stored reports they quote."""

import json
import re
import tomllib
from pathlib import Path

import pytest

import ragnaroq
from ragnaroq.cli import main
from ragnaroq.export.chunks import LIST_KEYS, METADATA_KEYS
from ragnaroq.semantic import overrides, rules

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf8")
DOCS = {
    name: (ROOT / "docs" / name).read_text(encoding="utf8")
    for name in (
        "chunking.md",
        "vector-databases.md",
        "roadmap.md",
        "evaluating.md",
    )
}
RESULTS = ROOT / "references" / "results"
GENERATED = (RESULTS / "2026-11-27-chunking-generated.md").read_text(encoding="utf8")
PUBLIC = (RESULTS / "2026-11-27-chunking-public.md").read_text(encoding="utf8")


def entry(version: str) -> str:
    """The text of one changelog entry."""
    found = re.search(rf"^## {re.escape(version)} .*?(?=^## |\Z)", CHANGELOG, re.S | re.M)
    assert found, version
    return found.group()


def section(text: str, title: str) -> str:
    found = re.search(rf"^### {re.escape(title)}\n(.*?)(?=^### |\Z)", text, re.S | re.M)
    assert found, title
    return found.group(1)


# --- the version ---------------------------------------------------------------------------------------------


def test_the_version_is_0_4_0_everywhere_it_is_pinned():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
    assert project["version"] == "0.4.0"
    assert ragnaroq.__version__ == "0.4.0"


def test_the_command_line_says_the_version(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip() == "0.4.0"


@pytest.mark.parametrize(
    ("flags", "name"), [([], "document.schema.json"), (["--metadata"], "metadata.schema.json")]
)
def test_the_schema_files_are_in_step_with_the_models(capsys, flags, name):
    assert main(["schema", *flags]) == 0
    stored = (ROOT / "schemas" / name).read_text(encoding="utf8")
    assert json.loads(capsys.readouterr().out) == json.loads(stored)


# --- the changelog -------------------------------------------------------------------------------------------


def test_the_changelog_opens_with_0_4_0_dated_29_november_2026():
    first = re.search(r"^## (.*)$", CHANGELOG, re.M).group(1)
    assert first == "0.4.0 — 29 November 2026"
    assert [t for t in re.findall(r"^### (.*)$", entry("0.4.0"), re.M)] == [
        "Added",
        "Changed",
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
        "max_chars - 1",
        "1.5",
        "repeated number",
        "single",
        "1,500",
        "table captions",
        "POSIX",
    ):
        assert phrase in limits, phrase


# --- the README ----------------------------------------------------------------------------------------------


def test_the_readme_is_about_0_4():
    assert "Version 0.4" in README
    assert "versioned `0.4.0`" in README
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


def test_the_readme_has_a_note_on_the_timing_tests():
    for text in (README, DOCS["evaluating.md"]):
        assert "garbage collector" in text and "ratios" in text


# --- docs/chunking.md ----------------------------------------------------------------------------------------


def test_chunking_md_says_what_is_built():
    text = DOCS["chunking.md"]
    assert "1,200" in text
    assert "2,000" not in text
    assert "All About Tax" not in text
    assert "Ollama" not in text.split("## Next release")[0]
    assert "## Next release" in text
    assert "whole sentences" in text
    assert "kept" in text and "blocked" in text and "excluded" in text
    for name in rules.STRATEGIES:
        assert f"**{name}**" in text, name
    assert "include_flagged" not in text
    assert "ragnaroq plan --accept" not in text.split("## Next release")[0]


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
    assert "re-chunked" in text
    assert "no nulls" in text or "never null" in text


# --- docs/roadmap.md and docs/evaluating.md ------------------------------------------------------------------


def test_the_roadmap_marks_0_4_done_by_rule_and_puts_the_model_next():
    text = DOCS["roadmap.md"]
    row = next(line for line in text.splitlines() if line.startswith("| **0.4**"))
    assert "✓" in row and "by rule" in row
    assert "LangExtract" in text and "second opinion" in text
    assert "| 0.5 |" in text or "| **0.5**" in text
    assert "0.4.1" in text or "next release" in text.lower()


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
    for text in (README, CHANGELOG, *DOCS.values()):
        assert "All About Tax" not in text
        assert "allabouttax" not in text.lower()


def test_the_demo_folder_scores_ok_on_every_exact_file(tmp_path, capsys):
    code = main(["evaluate", str(ROOT / "references" / "demo"), "--out", str(tmp_path / "demo")])
    printed = json.loads(capsys.readouterr().out)
    assert code == 0
    assert printed["exact"]["failed"] == [] and printed["exact"]["ok"] == printed["exact"]["files"]
