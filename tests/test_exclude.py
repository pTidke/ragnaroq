"""Files left out of an index: `--exclude`, and `exclude` in the `[index]` table of `ragnaroq.toml`."""

import json
import sys
import unicodedata

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from folder_parts import inside
from test_folder import run

from ragnaroq import folder, status
from ragnaroq.cli import main
from ragnaroq.config import Config
from ragnaroq.folder import STATE, FolderError
from ragnaroq.readers import READING_VERSIONS

FILES = ("note.md", "drafts/a.md", "drafts/old/b.md", "old/drafts/c.md", "Plan [x].md", "Café.md")


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    for name in FILES:
        path = root / unicodedata.normalize("NFC", name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# The file\n\nIt is {name}.\n", encoding="utf8")
    return root


def leaving_out(*patterns):
    return Config(exclude=patterns)


def left_out(report):
    return [entry.path for entry in report.manifest.files if entry.skipped == "excluded"]


def indexed(root):
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return sorted({json.loads(line)["metadata"]["path"] for line in lines})


def test_an_excluded_file_is_skipped_and_says_why(root, capsys):
    (root / ".hidden.md").write_text("hidden", encoding="utf8")
    options = ["--ocr", "none", "--exclude", "drafts/", "--exclude", "Plan*"]
    assert main(["index", str(root), *options, "--dry-run"]) == 0
    assert "3 skipped (2 excluded, 1 hidden)" in capsys.readouterr().err
    assert main(["index", str(root), *options, "--verbose"]) == 0
    said = capsys.readouterr().err
    assert "skipped  Plan [x].md (excluded)" in said and "3 skipped (2 excluded, 1 hidden)" in said
    entries = {e["path"]: e for e in json.loads((root / STATE / "manifest.json").read_text())["files"]}
    assert entries["Plan [x].md"]["status"] == entries["drafts"]["status"] == "skipped"
    assert entries["Plan [x].md"]["skipped"] == entries["drafts"]["skipped"] == "excluded"
    assert indexed(root) == ["Café.md", "note.md", "old/drafts/c.md"]


@pytest.mark.parametrize(
    ("pattern", "gone"),
    [
        ("note.md", ["note.md"]),
        ("drafts/", ["drafts"]),  # a folder left out whole is one entry, as a hidden one is
        ("drafts/*", ["drafts"]),
        ("draft*", ["drafts"]),
        ("*/drafts/", ["old/drafts"]),
        ("drafts/*.md", ["drafts/a.md", "drafts/old/b.md"]),  # a file named otherwise would stay
        ("*.md", sorted(FILES)),
        ("*", ["Café.md", "Plan [x].md", "drafts", "note.md", "old"]),
        ("Plan [[]x].md", ["Plan [x].md"]),
        (unicodedata.normalize("NFD", "Café.md"), ["Café.md"]),
        ("drafts", []),
        ("Drafts/", []),
    ],
)
def test_what_a_pattern_leaves_out(root, pattern, gone):
    assert left_out(run(root, leaving_out(pattern))) == gone
    planned = folder.plan(root, leaving_out(pattern), engines=[])
    assert [step.path for step in planned.steps if step.why == "excluded"] == gone


def test_a_folder_that_is_left_out_is_not_entered(root, monkeypatch):
    entered = []
    real = inside.os.fwalk

    def fwalk(*args, **options):
        for found in real(*args, **options):
            entered.append(found[0])
            yield found

    monkeypatch.setattr(inside.os, "fwalk", fwalk)
    run(root, leaving_out("drafts/"))
    assert sorted(entered) == [".", "./old", "./old/drafts"]


def test_a_link_to_a_file_that_is_left_out_is_left_out(root):
    (root / "link.md").symlink_to("drafts/a.md")
    (root / "drafts/link.md").symlink_to("../note.md")
    report = run(root, leaving_out("drafts/"))
    assert left_out(report) == ["drafts", "link.md"]
    assert "drafts/a.md" not in (root / STATE / "chunks.jsonl").read_text(encoding="utf8")


def test_a_file_left_out_later_loses_its_chunks_and_is_new_when_it_comes_back(root):
    run(root)
    told = []
    planned = folder.plan(root, leaving_out("drafts/"), engines=[])
    report = run(root, leaving_out("drafts/"), notice=told.append)
    said = "--exclude was none in the last run and is drafts/ now: 2 files are left out for it."
    assert told == report.changed_settings == planned.changed_settings == [said]
    assert planned.removed == ["drafts/a.md", "drafts/old/b.md"]
    assert sorted(report.changes.removed) == sorted(map(folder.file_id, planned.removed))
    assert all("drafts/a.md" not in path for path in indexed(root))
    assert len(list((root / STATE / "files").iterdir())) == 4
    report = run(root)
    assert report.changed_settings == ["--exclude was drafts/ in the last run and is none now."]
    assert [step.path for step in report.steps if step.why == "new"] == ["drafts/a.md", "drafts/old/b.md"]


def test_a_file_that_is_left_out_is_not_counted_as_read_again(root):
    run(root)
    config = Config(exclude=("drafts/",), exclude_scripts=("Deva",))
    assert folder.plan(root, config, engines=[]).changed_settings == [
        "--exclude-script was none in the last run and is Deva now: 4 files are read again for it.",
        "--exclude was none in the last run and is drafts/ now: 2 files are left out for it.",
    ]


def test_the_order_of_the_patterns_and_a_repeat_are_no_change(root):
    run(root, leaving_out("drafts/", "Plan*"))
    assert run(root, leaving_out("Plan*", "drafts/", "Plan*")).changed_settings == []


def test_the_patterns_are_in_no_key():
    plain, other = Config(), leaving_out("drafts/")
    assert other.sha256() == plain.sha256()  # which each document.json records
    assert other.reading_sha256() == plain.reading_sha256()
    assert other.folder_reading_sha256() == plain.folder_reading_sha256()
    for fmt in READING_VERSIONS:
        keys = {inside._hash(inside._settings(config, [], None), fmt) for config in (plain, other)}
        assert len(keys) == 1, fmt


@pytest.mark.parametrize("wrong", ["drafts/", ("",), ("drafts/", 3)])
def test_patterns_that_are_not_a_list_of_text_are_refused(wrong):
    """A single string would be taken letter by letter, and its "*" would leave everything out."""
    with pytest.raises(ValueError, match="exclude must be patterns"):
        Config(exclude=wrong)


# ---------------------------------------------------------------- the table, and the command line


def test_the_command_line_adds_to_the_patterns_of_the_table(root):
    (root / "ragnaroq.toml").write_text('[index]\nocr = "none"\nexclude = ["drafts/"]\n', encoding="utf8")
    for options, patterns in (([], ["drafts/"]), (["--exclude", "Plan*"], ["Plan*", "drafts/"])):
        assert main(["index", str(root), *options]) == 0
        manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
        assert manifest["settings"]["exclude"] == patterns
    assert indexed(root) == ["Café.md", "note.md", "old/drafts/c.md"]


@pytest.mark.parametrize("value", ['"drafts/"', "[1]", '["drafts/", ""]', "true"])
def test_a_mistake_in_the_patterns_of_the_table_names_its_line(root, value):
    (root / "ragnaroq.toml").write_text(f"[index]\ndpi = 200\nexclude = {value}\n", encoding="utf8")
    with pytest.raises(
        FolderError, match='line 3: exclude must be a list of patterns, such as \\["drafts/"\\]'
    ):
        folder.options(root)


def test_an_empty_pattern_on_the_command_line_is_refused(root, capsys):
    with pytest.raises(SystemExit):
        main(["index", str(root), "--exclude", ""])
    assert "--exclude: must not be empty" in capsys.readouterr().err


def test_from_python_a_run_says_that_the_table_leaves_files_out_and_it_does_not(root):
    (root / "ragnaroq.toml").write_text('[index]\nexclude = ["drafts/", "Plan*"]\n', encoding="utf8")
    note = (
        "ragnaroq.toml line 2: exclude is for the command, and this run did not leave out drafts/. "
        "Give it Config(exclude=('Plan*', 'drafts/'))."
    )
    assert run(root, leaving_out("Plan*")).notes == [note]
    assert folder.plan(root, leaving_out("Plan*"), engines=[]).notes == [note]
    assert run(root, leaving_out("Plan*", "drafts/")).notes == []


# ---------------------------------------------------------------- patterns that leave nothing out

DEAD = {
    "a folder without its slash": ("drafts", ' drafts is a folder: write "drafts/".'),
    "another case": ("Drafts/*", " Case counts: drafts/a.md would match in another case."),
    "brackets in a name": (
        "Plan [x].md",
        ' [ ] stands for one character of those inside: for the brackets of a name write "Plan [[]x].md".',
    ),
    "a file at the root": (
        "**/note.md",
        ' **/ stands for at least one folder: without one write "note.md".',
    ),
    "a path from elsewhere": (
        "root/note.md",
        " A pattern is matched against the path from the folder's root.",
    ),
}


@pytest.mark.parametrize("kind", DEAD)
def test_a_pattern_that_leaves_nothing_out_gets_a_note(root, kind):
    pattern, why = DEAD[kind]
    note = f'--exclude "{pattern}" leaves nothing out.{why}'
    assert run(root, leaving_out(pattern, "old/")).notes == [note]
    assert folder.plan(root, leaving_out(pattern, "old/"), engines=[]).notes == [note]


def test_a_pattern_below_a_folder_that_is_left_out_gets_no_note(root):
    """Nobody looks there, so nobody can say that it matches nothing."""
    assert run(root, leaving_out("drafts/", "drafts/a.md", "drafts/gone/")).notes == []


def test_the_files_of_the_folder_are_still_read_by_its_own_settings_file(root):
    text = '[index]\nexclude = ["*.toml"]\n[chunking]\n"note.md" = "single"\n'
    (root / "ragnaroq.toml").write_text(text, encoding="utf8")
    report = run(root, leaving_out("*.toml"))
    assert next(e.strategy for e in report.manifest.files if e.path == "note.md") == "single"


def test_status_shows_the_patterns_as_they_are_typed(root):
    run(root, leaving_out("drafts/", "Plan [[]x].md", "*.tmp"))
    assert "settings: --exclude '*.tmp' --exclude 'Plan [[]x].md' --exclude drafts/; OCR off" in status.lines(
        status.look(root)
    )
