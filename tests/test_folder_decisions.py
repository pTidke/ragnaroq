"""What a person decided, in the `ragnaroq-review.toml` of a folder: a run applies it to the files with that content,
from what is stored, and says which of it does not hold."""

import hashlib
import json
import sys
from dataclasses import replace

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from conftest import FakeLineReader, FakeNamer, reply
from folder_parts import inside
from pdf_cases import headings, labels
from test_folder import an_interrupt_after_installing, changes, count_reads, entries, run
from test_folder_retry import a_root, outputs, register
from test_folder_steps import steps_of, told
from test_judging import ONE, REUSED, a_release_that_doubts, document_of, lines_of, scanner, under
from test_third_stage import DUE

from ragnaroq import cli
from ragnaroq.decisions import REVIEW, load
from ragnaroq.folder import DECIDED, REJUDGED, STATE, FolderError, plan

READ = "Entry 1 of the register."
JUDGED = ("judged", DECIDED)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def block(data: bytes, text: str, path="register.pdf") -> str:
    return f'[["{path}"]]\nsha256 = "{sha(data)}"\n{text}\n'


def right(line="p1-l1", read=READ, page=READ) -> str:
    return f"{line} = {{ read = {json.dumps(read)}, page = {json.dumps(page)} }}"


def decide(root, text: str) -> None:
    (root / REVIEW).write_text(text, encoding="utf8")


@pytest.fixture
def root(tmp_path):
    """A folder with a PDF of one line, which no second reader has checked, and a note."""
    return a_root(tmp_path, register_pdf=register(1))


PDF = register(1)


# ---- it is applied


def test_a_decision_closes_a_file_without_reading_it(root, monkeypatch):
    first = run(root, ONE)
    assert first.needs_review and entries(first)["register.pdf"].status == "review"
    reads = count_reads(monkeypatch)
    decide(root, block(PDF, right()))
    assert steps_of(root, engines=[]) == {
        "note.md": REUSED,
        "register.pdf": JUDGED,
        REVIEW: ("skipped", "unsupported"),
    }
    report = run(root, ONE)
    assert reads.paths == [] and not report.needs_review and report.notes == []
    assert told(report.steps)["register.pdf"] == REUSED  # what the decisions say is in its key
    (line,) = lines_of(root, entries(report)["register.pdf"])
    assert (line["status"], line["resolution"]["rule"]) == ("accepted", "person.read")
    chunks = [json.loads(one) for one in (root / STATE / "chunks.jsonl").read_text("utf8").splitlines()]
    assert [one["metadata"]["status"] for one in chunks] == ["accepted"] * 2


def test_a_run_lists_the_chunks_that_a_decision_changed(root):
    ids = entries(run(root, ONE))["register.pdf"].chunk_ids
    decide(root, block(PDF, right()))
    report = run(root, ONE)
    assert entries(report)["register.pdf"].chunk_ids == ids and changes(root)["chunks_changed"] == ids
    decide(root, block(PDF, right(page="Entry 7 of the register.")))
    report = run(root, ONE)
    assert entries(report)["register.pdf"].chunk_ids == ids and changes(root)["chunks_changed"] == ids
    assert "Entry 7 of the register." in (root / STATE / "chunks.jsonl").read_text("utf8")


@pytest.mark.parametrize("jobs", [1, 4])
def test_a_first_run_and_a_fresh_one_give_what_a_later_one_gives(root, jobs):
    config = replace(ONE, jobs=jobs)
    for name in ("a.pdf", "b.pdf"):
        (root / name).write_bytes(register(2))
    run(root, config)
    text = block(
        register(2), f'{right()}\np2-l1 = {{ read = "Entry 2 of the register.", page = false }}', "a.pdf"
    )
    decide(root, text + block(PDF, "seen = true"))
    assert not run(root, config).needs_review
    judged = outputs(root)
    run(root, config, fresh=True)
    fresh = outputs(root)
    assert judged.keys() == fresh.keys() and [name for name in fresh if fresh[name] != judged[name]] == []


def test_the_level_of_a_heading_follows_what_a_person_read(tmp_path):
    data = headings("numbered")
    root = a_root(tmp_path, notice_pdf=data)
    entry = entries(run(root, ONE))["notice.pdf"]
    before = outputs(root)
    numbered = {one["text"]: one for one in lines_of(root, entry) if one["role"] == "heading"}
    text, one = next((text, one) for text, one in numbered.items() if one["level"] == 2)
    decide(root, block(data, right(one["id"], text, "1. " + text.split(" ", 1)[1]), "notice.pdf"))
    run(root, ONE)
    judged = outputs(root)
    (heading,) = [now for now in lines_of(root, entry) if now["id"] == one["id"]]
    assert heading["level"] == 1
    run(root, ONE, fresh=True)
    assert outputs(root) == judged
    (root / REVIEW).unlink()
    run(root, ONE)
    assert outputs(root) == before


def test_a_name_on_a_line_that_a_person_settled_reaches_the_chunks(tmp_path):
    data = labels(
        "Services Agreement",
        "This Agreement is made between Acme Ltd and Bela Corp.",
        "IN WITNESS WHEREOF the parties have signed this Agreement.",
    )
    root = a_root(tmp_path, contract_pdf=data)

    def names(config=ONE):
        namer = FakeNamer(lambda text: reply(parties=[n for n in ("Acme Ltd", "Beta Corp") if n in text]))
        entry = entries(run(root, config, namer=namer))["contract.pdf"]
        rows = (root / STATE / "chunks.jsonl").read_text("utf8").splitlines()
        found = [json.loads(one)["metadata"] for one in rows]
        return entry, {tuple(one["parties"]) for one in found if one["path"] == "contract.pdf"}, namer.calls

    entry, parties, asked = names()
    assert parties == {("",)} and asked
    lines = {one["id"]: one["text"] for one in lines_of(root, entry)}
    as_read = [right(key, text, text) for key, text in lines.items()]
    decide(root, block(data, "\n".join(as_read), "contract.pdf"))
    _, parties, asked = names()
    assert parties == {("Acme Ltd",)} and not asked  # it was shown the same text
    corrected = [
        one.replace(
            'page = "This Agreement is made between Acme Ltd and Bela',
            'page = "This Agreement is made between Acme Ltd and Beta',
        )
        for one in as_read
    ]
    decide(root, block(data, "\n".join(corrected), "contract.pdf"))
    _, parties, asked = names()
    assert parties == {("Acme Ltd", "Beta Corp")} and asked


def test_a_decision_that_is_taken_out_leaves_the_folder_as_it_was(root, monkeypatch):
    run(root, ONE)
    before = outputs(root)
    decide(root, block(PDF, right(page="Entry 7 of the register.")))
    run(root, ONE)
    assert outputs(root) != before
    (root / REVIEW).unlink()
    reads = count_reads(monkeypatch)
    report = run(root, ONE)
    assert reads.paths == [] and told(report.steps)["register.pdf"] == JUDGED
    assert outputs(root) == before


def test_a_corrected_heading_is_the_title(tmp_path):
    root = a_root(tmp_path)
    data = (root / "note.md").read_bytes()
    run(root, ONE)
    decide(root, block(data, right(read="A note", page="A note on rent"), "note.md"))
    note = entries(run(root, ONE))["note.md"]
    assert document_of(root, note)["title"] == "A note on rent"
    (root / REVIEW).unlink()
    assert document_of(root, entries(run(root, ONE))["note.md"])["title"] == "A note"


def test_a_file_that_was_seen_is_ok_and_its_chunks_stay_flagged(root):
    run(root, ONE)
    decide(root, block(PDF, "seen = true"))
    report = run(root, ONE)
    entry = entries(report)["register.pdf"]
    assert not report.needs_review and (entry.status, entry.counts["flagged"]) == ("ok", 1)
    assert '"status": "flagged"' in (root / STATE / "chunks.jsonl").read_text("utf8")


def test_a_new_rule_and_a_decision_judge_a_file_once(root, monkeypatch):
    run(root, ONE)
    decide(root, block(PDF, right()))
    a_release_that_doubts(monkeypatch, "register")
    assert told(run(root, ONE).steps)["register.pdf"] == ("judged", REJUDGED)
    report = run(root, ONE)
    assert told(report.steps)["register.pdf"] == REUSED and not report.needs_review


# ---- it follows the content


def test_a_decision_follows_a_file_that_moves_and_holds_for_its_copies(root, monkeypatch):
    run(root, ONE)
    decide(root, block(PDF, right()))
    run(root, ONE)
    reads = count_reads(monkeypatch)
    (root / "register.pdf").rename(root / "moved.pdf")
    (root / "copy.pdf").write_bytes(PDF)
    report = run(root, ONE)
    assert reads.paths == [] and not report.needs_review and report.notes == []
    assert {entries(report)[path].status for path in ("moved.pdf", "copy.pdf")} == {"ok"}


def test_a_decision_and_a_move_in_one_run(root):
    run(root, ONE)
    (root / "register.pdf").rename(root / "moved.pdf")
    decide(root, block(PDF, right()))
    report = run(root, ONE)
    assert told(report.steps)["moved.pdf"][0] == "moved" and not report.needs_review


def test_a_decision_for_content_that_is_not_there_is_named(root):
    run(root, ONE)
    decide(root, block(PDF, right()))
    run(root, ONE)
    (root / "register.pdf").write_bytes(register(2))
    said = f"{REVIEW} line 1: register.pdf has changed since: what was decided on it is not applied."
    assert plan(root, ONE, engines=[]).notes == [said]
    report = run(root, ONE)
    assert report.notes == [said] and report.needs_review
    decide(root, (root / REVIEW).read_text("utf8") + block(register(2), "seen = true"))
    assert run(root, ONE).notes == []  # it was decided on again
    (root / "register.pdf").unlink()
    first = f"{REVIEW} line 1: no file has the content that this is for (register.pdf)."
    assert run(root, ONE).notes == [first, first.replace("line 1", "line 4")]


def test_an_entry_that_does_not_hold_is_named_once(root):
    (root / "copy.pdf").write_bytes(PDF)
    run(root, ONE)
    decide(root, block(PDF, f"{right(read='Entry 9.')}\n{right('p7-l1')}"))
    report = run(root, ONE)
    assert report.notes == [
        f'{REVIEW} line 3: p1-l1 was not applied: it reads "{READ}" now, and not "Entry 9.".',
        f"{REVIEW} line 4: p7-l1 was not applied: the file has no such item now.",
    ]
    assert report.needs_review
    assert run(root, ONE, fresh=True).notes == report.notes


def test_of_many_entries_that_do_not_hold_ten_are_named(root):
    run(root, ONE)
    decide(root, block(PDF, "\n".join(right(f"p7-l{n}") for n in range(1, 31))))
    notes = run(root, ONE).notes
    assert len(notes) == 11 and notes[-1] == f"{REVIEW}: 20 more entries were not applied."


# ---- the file itself


def test_a_mistake_in_the_file_stops_the_run_and_leaves_the_index(root):
    run(root, ONE)
    before = outputs(root)
    decide(root, block(PDF, 'p1-l1 = { read = "a" }'))
    for go in (run, lambda *args: plan(*args, engines=[])):
        with pytest.raises(FolderError, match=f"^{REVIEW}: line 3: p1-l1 needs page"):
            go(root, ONE)
    assert outputs(root) == before


def test_the_file_is_never_read_through_a_link(root, tmp_path):
    (tmp_path / "elsewhere.toml").write_text("", encoding="utf8")
    (root / REVIEW).symlink_to(tmp_path / "elsewhere.toml")
    with pytest.raises(FolderError, match="symbolic link"):
        run(root, ONE)


def test_a_file_beside_the_index_counts_when_the_folder_has_none(root, tmp_path):
    state = tmp_path / "index"
    run(root, ONE, state_dir=state)
    decide(state, block(PDF, right()))
    assert told(plan(root, ONE, engines=[], state_dir=state).steps)["register.pdf"] == JUDGED
    assert not run(root, ONE, state_dir=state).needs_review
    decide(root, "")
    said = f"{state / REVIEW} was not read, as the folder has a {REVIEW} of its own."
    assert plan(root, ONE, engines=[], state_dir=state).notes == [said]
    report = run(root, ONE, state_dir=state)
    assert report.needs_review and report.notes == [said]


def test_an_index_can_be_made_again_beside_its_decisions(root, tmp_path):
    state = tmp_path / "index"
    state.mkdir()
    decide(state, block(PDF, right()))
    assert not run(root, ONE, state_dir=state).needs_review


def test_a_folder_without_the_file_gets_no_other_key(root):
    entry = entries(run(root, ONE))["register.pdf"]
    assert entry.judging == ""
    decide(root, block(PDF, "# seen = true"))
    report = run(root, ONE)
    assert entries(report)["register.pdf"].judging == "" and report.notes == []
    decide(root, block(PDF, right()))
    held = load((root / REVIEW).read_text("utf8")).files[sha(PDF)]
    assert entries(run(root, ONE))["register.pdf"].judging == f"+{held.key()}"


def test_a_run_that_was_interrupted_keeps_what_it_has_judged(root, monkeypatch):
    run(root, ONE)
    decide(root, block(PDF, right()))
    with monkeypatch.context() as patched:
        an_interrupt_after_installing(patched, {"register.pdf"})
        with pytest.raises(KeyboardInterrupt):
            run(root, ONE)
    report = run(root, ONE)
    assert told(report.steps)["register.pdf"] == REUSED and not report.needs_review


# ---- with a third reader


def test_a_decision_that_is_taken_out_asks_no_third_reader(tmp_path, scanned_pdf, monkeypatch):
    data = scanned_pdf.read_bytes()
    root = a_root(tmp_path, scan_pdf=data)
    third = FakeLineReader(["The due date is 31st August 2026."])
    engines = [scanner("one"), scanner("two", "The due date is 81st July 2026.")]
    options = {"engines": engines, "third_reader": third}
    first = run(root, ONE, **options)
    assert entries(first)["scan.pdf"].status == "review" and len(third.crops) == 1
    before = outputs(root)
    decide(root, block(data, right("p1-l2", DUE, DUE), "scan.pdf"))
    reads = count_reads(monkeypatch)
    assert not run(root, ONE, **options).needs_review
    (root / REVIEW).unlink()
    report = run(root, ONE, **options)
    assert told(report.steps)["scan.pdf"] == JUDGED and reads.paths == [] and len(third.crops) == 1
    assert outputs(root) == before


# ---- the command


def test_the_command_ends_with_0_once_everything_is_decided(root, capsys):
    options = ["index", str(root), "--ocr", "none"]
    assert cli.main(options) == 2
    decide(root, block(PDF, right()))
    assert cli.main([*options, "--dry-run"]) == 0
    assert f"judged   register.pdf ({DECIDED})" in capsys.readouterr().err
    assert cli.main(options) == 0


def test_a_judging_key_holds_the_rules_and_then_the_decisions(root):
    settings = inside._settings(under(accept_native_without_crosscheck=True), [], None)
    rules = inside._judging_key(settings, "pdf")
    assert rules
    held = load(block(PDF, "seen = true")).files
    settings["decided"] = held
    assert inside._judging_key(settings, "pdf", "0" * 64) == rules
    assert inside._judging_key(settings, "pdf", sha(PDF)) == f"{rules}+{held[sha(PDF)].key()}"
