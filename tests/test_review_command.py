"""`ragnaroq review`: what a person still has to look at, as text for `ragnaroq-review.toml`."""

import json
import re
import sys
import tomllib
import unicodedata
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from test_folder import entries, file_folder, run
from test_folder_decisions import PDF, READ, block, decide, right, sha
from test_folder_retry import a_root, register
from test_folder_steps import everything
from test_judging import ONE, scanner
from test_status import demo  # noqa: F401

from ragnaroq import policy, review, status
from ragnaroq.cli import main
from ragnaroq.decisions import REVIEW, load
from ragnaroq.folder import FolderError
from ragnaroq.model import Document
from ragnaroq.serve import FolderNotIndexed

NOT_RUN = "No independent reading was available to confirm it."


@pytest.fixture
def root(tmp_path):
    root = a_root(tmp_path, register_pdf=PDF)
    run(root, ONE)
    return root


def shown(root, *patterns, **options):
    return review.as_toml(review.look(root, patterns=patterns, **options))


def uncommented(text: str, also=()) -> str:
    """The text with every entry taken as it is, as a person would who found all of it right."""
    return re.sub(rf'^#(p[0-9]|"{"|seen" if also else ""})', r"\1", text, flags=re.MULTILINE)


def test_it_lists_each_open_item_as_an_entry_that_does_nothing_yet(root):
    text = shown(root)
    body = text[text.index("[[") :]
    assert body == (
        f'[["register.pdf"]]\nsha256 = "{sha(PDF)}"\n#seen = true\n\n'
        f'# p. 1: crosscheck.not-run. {NOT_RUN}\n#p1-l1 = {{ read = "{READ}", page = "{READ}" }}\n'
    )
    assert load(text).files == {} and load(text + text).files == {}
    head = text[: text.index("[[")]
    assert all(line.startswith("# ") for line in head.splitlines() if line)
    assert REVIEW in head and f"ragnaroq index {root}" in head and "1 file" in head


def test_what_it_prints_closes_everything_once_it_is_uncommented(demo, native_pdf, scanned_pdf):  # noqa: F811
    for path in (native_pdf, scanned_pdf):
        (demo / path.name).write_bytes(path.read_bytes())
    engines = [scanner("one"), scanner("two", "The due date is 81st July 2026.")]
    first = run(demo, ONE, engines=engines)
    assert first.needs_review
    text = shown(demo)
    kinds = {re.sub(r"[0-9]", "", key) for one in load(uncommented(text)).files.values() for key in one.items}
    assert {"p-l", "p-t", "p-f", "docx.comments"} <= kinds
    decide(demo, uncommented(text))
    assert shown(demo) == review.NOTHING  # the next run closes it all
    report = run(demo, ONE, engines=engines)
    assert not report.needs_review and report.notes == []
    assert shown(demo) == review.NOTHING


def test_it_may_be_appended_twice(root):
    decide(root, shown(root) + shown(root))
    assert run(root, ONE).needs_review
    decide(root, uncommented(shown(root)) + shown(root) + uncommented(shown(root)))
    assert not run(root, ONE).needs_review


def test_what_is_decided_already_is_left_out(tmp_path):
    root = a_root(tmp_path, register_pdf=register(3))
    run(root, ONE)
    decide(root, block(register(3), right()))
    for _ in range(2):  # before and after the run that applies it
        text = shown(root)
        assert "p1-l1" not in text and "p2-l1" in text and "p3-l1" in text
        run(root, ONE)
    decide(root, block(register(3), "seen = true"))
    assert shown(root) == review.NOTHING


def test_a_decision_that_does_not_hold_leaves_the_item_open_and_is_named(root):
    decide(root, block(PDF, right(read="Entry 9.")))
    run(root, ONE)
    found = review.look(root)
    assert [item.key for item in found.files[0].items] == ["p1-l1"]
    assert found.notes == [
        f'{REVIEW} line 3: p1-l1 was not applied: it reads "{READ}" now, and not "Entry 9.".'
    ]


def test_other_decisions_than_those_of_the_last_run_are_named(root):
    decide(root, block(PDF, right()))
    said = "1 file has other decisions than in the last run"
    assert [said in note for note in review.look(root).notes] == [True]
    run(root, ONE)
    assert review.look(root).notes == []
    decide(root, "")
    assert [said in note for note in review.look(root).notes] == [True]


@pytest.mark.parametrize(
    "text",
    [
        'She said "no" \\ C:\\temp',
        "it''s '''quoted''' and \"\"\"so\"\"\"",
        "किराया ₹१,५०,००० है",
        "Cafe\u0301 \u202e13\u202c \x9b31m",
        "a # b = [c] {d}",
        "a\u0085b\u2028c",
        "tab\there, \x7f and \x1b[31m",
        "two\nlines",
    ],
)
def test_any_text_comes_back_as_it_was(root, text):
    """The text of a stored line is taken for another one, as no format gives them all."""
    where = file_folder(root, entries(run(root, ONE))["register.pdf"]) / "document.json"
    document = Document.model_validate_json(where.read_bytes())
    line = document.pages[0].lines[0]
    line.raw = line.text = text
    where.write_text(document.model_dump_json(), encoding="utf8")
    said = shown(root)
    assert not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2028]", said)
    decisions = load(uncommented(said)).files[sha(PDF)]
    assert policy.decide(document, ONE.policy, decisions) == []
    assert line.status == "accepted" and line.text == unicodedata.normalize("NFC", text)


def test_a_line_shows_what_the_other_readers_made_of_it(tmp_path, scanned_pdf):
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    run(root, ONE, engines=[scanner("one"), scanner("two", "The due date is 81st July 2026.")])
    text = shown(root)
    assert '# p. 1: crosscheck.disagreement. ocr:two reads "The due date is 81st July 2026." (' in text


def test_a_table_is_shown_with_its_cells_and_what_is_wrong_in_it(tmp_path, native_pdf):
    root = a_root(tmp_path, native_pdf=native_pdf.read_bytes())
    run(root, ONE)
    text = shown(root)
    table = text[text.index("table.structure-unverified") :]
    assert "\n#   | Individual | 1,50,000 |\n" in table
    assert re.search(r'^#p2-t1 = \{ read = "3 rows, 2 columns, [0-9a-f]{8}", page = true \}$', table, re.M)
    keys = [item.key for item in review.look(root).files[0].items]
    assert [key for key in keys if key.startswith("p2-")] == ["p2-l1", "p2-t1"]  # its lines go with it


def test_a_long_table_is_cut(tmp_path):
    rows = "".join(f"<tr><td>{n}</td><td>31* March, 2025</td></tr>" for n in range(200))
    root = a_root(tmp_path, page_html=f"<html><body><table>{rows}</table></body></html>".encode())
    run(root, ONE)
    text = shown(root)
    assert "more rows" in text and "more lines" in text and len(text) < 5_000
    assert 'read = "200 rows, 2 columns, ' in text


def test_a_page_that_was_not_read_can_only_be_seen(tmp_path, scanned_pdf):
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    run(root, ONE)
    text = shown(root)
    assert (
        "# p. 1: ocr.unavailable. A scanned page and no OCR engine. Only seen = true closes this.\n" in text
    )
    assert load(uncommented(text)).files == {}
    decide(root, uncommented(text, also="seen"))
    assert not run(root, ONE).needs_review


def test_files_with_the_same_content_are_listed_once(root):
    (root / "copy.pdf").write_bytes(PDF)
    run(root, ONE)
    (only,) = review.look(root).files
    assert (only.path, only.same) == ("copy.pdf", ["register.pdf"])
    assert "# The same content: register.pdf\n" in shown(root)
    (only,) = review.look(root, patterns=["reg*"]).files
    assert (only.path, only.same) == ("register.pdf", ["copy.pdf"])  # its entries hold for that one too


def test_patterns_choose_the_files(root):
    (root / "other.pdf").write_bytes(register(2))
    run(root, ONE)
    assert [one.path for one in review.look(root, patterns=["o*.pdf"]).files] == ["other.pdf"]
    assert len(review.look(root, patterns=["o*.pdf", "register.pdf"]).files) == 2
    with pytest.raises(FolderError, match=re.escape("No indexed file matches x*.pdf.")):
        review.look(root, patterns=["o*.pdf", "x*.pdf"])
    assert shown(root, "note.md") == review.NOTHING


# ---- the command


def test_the_command_prints_toml_or_json_and_writes_nothing(root, capsys):
    before = everything(root)
    assert main(["review", str(root)]) == 0
    out, err = capsys.readouterr()
    assert out == shown(root) and err == ""
    assert main(["review", str(root), "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["files"][0]["path"] == "register.pdf" and found["files"][0]["sha256"] == sha(PDF)
    assert found["files"][0]["items"] == [
        {
            "key": "p1-l1",
            "kind": "line",
            "where": "p. 1",
            "read": READ,
            "rules": ["crosscheck.not-run"],
            "why": [NOT_RUN],
            "closes": True,
            "shows": [],
            "lines": [],
        }
    ]
    assert everything(root) == before


def test_the_command_says_when_there_is_nothing(root, capsys):
    decide(root, block(PDF, right()))
    run(root, ONE)
    assert main(["review", str(root)]) == 0
    out, _ = capsys.readouterr()
    assert out == review.NOTHING and tomllib.loads(out) == {}


def test_the_command_names_what_is_wrong(root, tmp_path, capsys):
    (tmp_path / "bare").mkdir()
    for args, said in (
        ([str(tmp_path / "bare")], "ragnaroq index"),
        ([str(root), "x.pdf"], "No indexed file matches x.pdf."),
    ):
        assert main(["review", *args]) == 1
        assert said in json.loads(capsys.readouterr().err)["error"]
    decide(root, "[[")
    assert main(["review", str(root)]) == 1
    assert json.loads(capsys.readouterr().err)["error"].startswith(f"{REVIEW}: line 1: ")
    with pytest.raises(FolderNotIndexed):
        review.look(tmp_path / "bare")


def test_the_command_takes_an_index_that_is_elsewhere(root, tmp_path, capsys):
    state = tmp_path / "index"
    run(root, ONE, state_dir=state)
    decide(state, block(PDF, right()))
    assert main(["review", str(root), "--state-dir", str(state)]) == 0
    out, err = capsys.readouterr()
    assert out == review.NOTHING and "other decisions than in the last run" in err


# ---- status


def test_it_names_the_file_that_a_person_can_write(root, tmp_path, monkeypatch):
    state = tmp_path / "state"
    run(root, ONE, state_dir=state)
    assert f"end of {root / REVIEW}" in review.as_toml(review.look(root, state))
    monkeypatch.setattr(review.os, "access", lambda path, mode: Path(path) != root)
    assert f"end of {state / REVIEW}" in review.as_toml(review.look(root, state))


def test_status_counts_the_decisions_and_names_the_command(root):
    found = status.look(root)
    assert found.decisions == {"entries": 0, "seen": 0} and found.decisions_error == ""
    assert not any(line.startswith("decisions") for line in status.lines(found))
    assert status.lines(found)[-1] == f"ragnaroq review {root} lists what to compare with the page"
    decide(root, block(PDF, f"seen = true\n{right()}") + block(b"gone", right()))
    run(root, ONE)
    found = status.look(root)
    assert found.decisions == {"entries": 2, "seen": 1}
    assert f"decisions: 2 entries and 1 file marked as seen in {REVIEW}" in status.lines(found)
    assert not any("ragnaroq review" in line for line in status.lines(found))
    decide(root, "[[")
    found = status.look(root)
    assert found.decisions_error.startswith("line 1: ")
    assert any(
        line.startswith(f"decisions: {REVIEW} cannot be read: line 1: ") for line in status.lines(found)
    )
