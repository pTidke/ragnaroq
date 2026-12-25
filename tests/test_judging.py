"""A run whose trust rules, or their settings, are not those of the last run judges the files again from what is
stored: it reads none, and gives what a fresh reading would give."""

import json
import sys
from dataclasses import replace

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from conftest import FakeEngine, FakeLineReader, FakeNamer, reply
from folder_parts import inside, patch_inside
from test_folder import (
    an_interrupt_after_installing,
    changes,
    count_reads,
    demo,  # noqa: F401
    entries,
    file_folder,
    run,
)
from test_folder_retry import Late, a_root, outputs, register
from test_folder_steps import told
from test_third_stage import BOX_A, BOX_B, DUE, TITLE

from ragnaroq import Config, isolation, validators
from ragnaroq.config import RULE_VERSIONS, Policy
from ragnaroq.folder import LOST, NEW, PARTLY, RECUT, REJUDGED, STATE, plan
from ragnaroq.model import Flag
from ragnaroq.ocr import LineUnreadable
from ragnaroq.readers import read_bytes

ONE = Config(jobs=1)
DUC = "The duc date is 31st July 2026."
JUDGED, REUSED = ("judged", REJUDGED), ("reused", "")
NOTHING = {
    name: [] for name in ("added", "changed", "removed", "chunks_added", "chunks_changed", "chunks_removed")
}


def under(config=ONE, **policy):
    return replace(config, policy=Policy(**policy))


LATER = under(version="0.8")


@pytest.fixture
def here(monkeypatch):
    """Files that are not PDFs are read in this process, where a test can change a rule."""

    def read_file(data, name, config, *, base, reader=None):
        return read_bytes(data, name, config, base=base)

    monkeypatch.setattr(isolation, "read_file", read_file)


def a_release_that_doubts(monkeypatch, word, parts=tuple(RULE_VERSIONS)):
    """The next release: a check of its own flags each line that holds `word`, and `parts` of the rules rise."""
    real = validators.run

    def with_one_more(text, *args, **options):
        found = real(text, *args, **options)
        return [*found, Flag(rule="new.doubt", severity="review", message=word)] if word in text else found

    monkeypatch.setattr(validators, "run", with_one_more)
    for part in parts:
        monkeypatch.setitem(RULE_VERSIONS, part, "0.8")


def scanner(name="one", due=DUE):
    """An OCR engine that finds these lines in every image, and counts them."""
    engine = FakeEngine(name, [(TITLE, BOX_A), (due, BOX_B)])
    engine.images, read = 0, engine.read

    def counting(image, languages):
        engine.images += 1
        return read(image, languages)

    engine.read = counting
    return engine


def document_of(root, entry):
    return json.loads((file_folder(root, entry) / "document.json").read_bytes())


def lines_of(root, entry):
    return [line for page in document_of(root, entry)["pages"] for line in page["lines"]]


def texts(root):
    """What the runs wrote, without the stamps of the rules in each document.json: a file that no change of a rule
    concerns keeps the old ones."""
    found = outputs(root)
    for name in found:
        if name.endswith("document.json"):
            document = json.loads(found[name])
            document["engine"].update(policy_version="", config_sha256="")
            found[name] = json.dumps(document).encode()
    return found


def manifest_of(root):
    return outputs(root)[f"{STATE}/manifest.json"]


def pages_of(files):
    return [name.replace("_", ".") for name in files]


# ---------------------------------------------------------------- it is what a fresh reading gives


def test_a_new_rule_judges_every_file_and_gives_what_a_fresh_reading_gives(
    demo,  # noqa: F811
    here,
    monkeypatch,
    native_pdf,
    scanned_pdf,
):
    for path in (native_pdf, scanned_pdf):
        (demo / path.name).write_bytes(path.read_bytes())
    engines = [scanner("one"), scanner("two", "The due date is 81st July 2026.")]
    first = run(demo, ONE, engines=engines)
    seen, reads = [engine.images for engine in engines], count_reads(monkeypatch)
    a_release_that_doubts(monkeypatch, "e")
    planned = plan(demo, LATER, engines=engines)
    report = run(demo, LATER, engines=engines)
    assert reads.paths == [] and [engine.images for engine in engines] == seen and all(seen)
    failed = {entry.path for entry in first.manifest.files if entry.status == "failed"}
    steps = {path: step for path, step in told(report.steps).items() if step[0] != "skipped"}
    assert len(steps) > 10 and {path for path, step in steps.items() if step == REUSED} == failed
    assert set(steps.values()) - {REUSED} == {JUDGED} and told(planned.steps) == told(report.steps)
    was, now = entries(first), entries(report)
    assert {(was[path].status, now[path].status) for path in was} >= {("ok", "review"), ("review", "review")}
    assert document_of(demo, now["native.pdf"])["engine"]["policy_version"] == "0.8"
    judged = outputs(demo)
    run(demo, LATER, engines=engines, fresh=True)
    assert len(reads.paths) == len(steps)
    fresh = outputs(demo)
    assert judged.keys() == fresh.keys() and [name for name in judged if judged[name] != fresh[name]] == []


@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize(
    "policy",
    [
        {"accept_native_without_crosscheck": True},
        {"accept_single_ocr_reading": True},
        {"same_letters": True, "min_similarity": 0.99},
    ],
    ids=["trust-native", "single-reading", "letters"],
)
def test_a_switch_of_the_rules_judges_again_and_back(tmp_path, monkeypatch, scanned_pdf, policy, jobs):
    pages = {"register_pdf": register(2), "second_pdf": register(1), "scan_pdf": scanned_pdf.read_bytes()}
    root, engines = a_root(tmp_path, **pages), [Late(2)]
    if "accept_native_without_crosscheck" not in policy:
        engines = [scanner(), scanner("two", DUC)][: 1 + ("same_letters" in policy)]
    plain = replace(ONE, jobs=jobs)
    run(root, plain, engines=engines)
    run(root, plain, engines=engines)  # what the first run left unread is tried once more
    before = outputs(root)
    reads = count_reads(monkeypatch)
    report = run(root, under(plain, **policy), engines=engines)
    assert reads.paths == [] and changes(root)["changed"]
    # A Markdown file may hold pictures, so the rules for text read from one are in its key, too.
    note = REUSED if "accept_native_without_crosscheck" in policy else JUDGED
    assert told(report.steps) == dict.fromkeys(pages_of(pages), JUDGED) | {"note.md": note}
    judged = texts(root)
    run(root, plain, engines=engines)
    assert reads.paths == [] and outputs(root) == before
    run(root, under(plain, **policy), engines=engines, fresh=True)
    assert texts(root) == judged


def test_the_same_rules_under_another_version_change_no_chunk(tmp_path, monkeypatch, scanned_pdf):
    """Only what says something else is listed, so a store of vectors has nothing to do."""
    root = a_root(tmp_path, register_pdf=register(2), scan_pdf=scanned_pdf.read_bytes())
    engines = [scanner(), scanner("two", "The due date is 81st July 2026.")]
    run(root, ONE, engines=engines)
    before = outputs(root)
    monkeypatch.setitem(RULE_VERSIONS, "text layer", "0.8")
    report = run(root, ONE, engines=engines)
    assert told(report.steps) == {"note.md": REUSED, "register.pdf": JUDGED, "scan.pdf": JUDGED}
    assert report.changes.model_dump() == {**NOTHING, "reset": False}
    after = outputs(root)
    others = {name for name in before if before[name] != after[name]}
    judged = [entries(report)[path].file_id for path in ("register.pdf", "scan.pdf")]
    assert others == {f"{STATE}/manifest.json", *(f"{STATE}/files/{one}/entry.json" for one in judged)}
    assert told(run(root, ONE, engines=engines).steps) == dict.fromkeys(told(report.steps), REUSED)


def test_only_a_file_whose_chunks_say_something_else_is_listed(tmp_path, here, monkeypatch):
    root = a_root(tmp_path, other_md=b"# Another\n\nWords of its own.\n")
    run(root, ONE)
    a_release_that_doubts(monkeypatch, "never", ["exact"])
    report = run(root, ONE)
    assert told(report.steps) == {"note.md": JUDGED, "other.md": JUDGED}
    note = entries(report)["note.md"]
    assert report.changes.changed == [note.file_id] and report.changes.chunks_changed == sorted(
        note.chunk_ids
    )


def test_a_file_is_judged_and_cut_in_one_step(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(3))
    run(root, ONE)
    reads, config = (
        count_reads(monkeypatch),
        under(replace(ONE, chunk_chars=300), accept_native_without_crosscheck=True),
    )
    report = run(root, config)
    assert told(report.steps) == {"note.md": ("cut", RECUT), "register.pdf": JUDGED} and not reads.paths
    both = texts(root)
    run(root, config, fresh=True)
    assert texts(root) == both and told(run(root, config).steps) == {
        "note.md": REUSED,
        "register.pdf": REUSED,
    }


# ---------------------------------------------------------------- when that is not possible


@pytest.mark.parametrize("damage", ["{", None])
def test_a_file_whose_document_is_damaged_is_read(tmp_path, monkeypatch, damage):
    root = a_root(tmp_path, register_pdf=register(1))
    stored = file_folder(root, entries(run(root, ONE))["register.pdf"]) / "document.json"
    stored.write_text(damage) if damage else stored.unlink()
    reads = count_reads(monkeypatch)
    report = run(root, under(accept_native_without_crosscheck=True))
    assert told(report.steps)["register.pdf"] == ("read", LOST) and reads.paths == ["register.pdf"]


def test_a_failed_file_has_nothing_to_judge(tmp_path, monkeypatch):
    root = a_root(tmp_path, bomb_xml=b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    failed = entries(run(root, ONE))["bomb.xml"]
    monkeypatch.setitem(RULE_VERSIONS, "exact", "0.8")
    report = run(root, ONE)
    assert failed.status == "failed" and entries(report)["bomb.xml"] == failed
    assert told(report.steps) == {"bomb.xml": REUSED, "note.md": JUDGED}
    monkeypatch.setitem(RULE_VERSIONS, "exact", "0.9")
    before, shorter = document_of(root, failed), replace(ONE, chunk_chars=300)
    report = run(root, shorter)
    assert told(report.steps) == {"bomb.xml": ("cut", RECUT), "note.md": JUDGED}
    assert document_of(root, failed) == before and "judging" not in entries(report)["bomb.xml"].model_dump()
    assert set(told(run(root, shorter).steps).values()) == {REUSED}


def test_a_last_reading_that_a_second_try_leaves_in_place_is_judged_too(tmp_path):
    root = a_root(tmp_path, register_pdf=register(3))
    first = entries(run(root, ONE, engines=[Late(2)]))["register.pdf"]
    assert (first.retry, first.counts["accepted"]) == ("ocr", 2)
    trusting = under(accept_native_without_crosscheck=True)
    report = run(root, trusting, engines=[Late(2, 3)])  # it reads less: the first reading stays
    now = entries(report)["register.pdf"]
    assert (
        told(report.steps)["register.pdf"] == ("read", PARTLY)
        and "the earlier reading is kept" in report.notes[0]
    )
    assert (now.attempts, now.counts["accepted"]) == (2, 3)
    assert told(run(root, trusting, engines=[Late(2, 3)]).steps)["register.pdf"] == REUSED


# ---------------------------------------------------------------- the third reader


def test_a_line_that_is_now_for_the_third_reader_has_its_file_read(tmp_path, scanned_pdf):
    """It reads only what two readers disagree on, so it never saw a line that only the new rules dispute."""
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    engines, third = [scanner(due=DUC), scanner("two")], FakeLineReader([DUE])
    report = run(root, ONE, engines=engines, third_reader=third)
    assert third.crops == [] and lines_of(root, entries(report)["scan.pdf"])[1]["text"] == DUC
    report = run(root, under(same_letters=True), engines=engines, third_reader=third)
    assert told(report.steps)["scan.pdf"] == ("read", REJUDGED) and len(third.crops) == 1
    line = lines_of(root, entries(report)["scan.pdf"])[1]
    assert (line["text"], line["status"]) == (DUE, "accepted")


@pytest.mark.parametrize("answer", [DUE, "Nothing of the kind.", LineUnreadable("too long")])
def test_what_the_third_reader_said_is_judged_again(tmp_path, monkeypatch, scanned_pdf, answer):
    """A line that it could not read is still not read, and it is not asked again."""
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    engines, third = (
        [scanner(due="The due date is 31st July 2028."), scanner("two")],
        FakeLineReader([answer]),
    )
    run(root, ONE, engines=engines, third_reader=third)
    before, reads = outputs(root), count_reads(monkeypatch)
    ratio = under(third_reader_letter_ratio=1.5)
    report = run(root, ratio, engines=engines, third_reader=third)
    assert told(report.steps)["scan.pdf"] == JUDGED and reads.paths == [] and len(third.crops) == 1
    assert not report.changes.chunks_changed
    run(root, ONE, engines=engines, third_reader=third)
    assert outputs(root) == before and len(third.crops) == 1


def test_a_title_that_the_third_reader_no_longer_settles_is_the_first_readers_again(tmp_path, scanned_pdf):
    """The title is made of lines, whose text a verdict can change."""
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    title, misread = "CIRCULAR NO. 7 OF 2026", "CIRCULAR NO. 7 OF 2028"
    engines = [
        FakeEngine(name, [(text, BOX_A), (DUE, BOX_B)]) for name, text in (("one", misread), ("two", title))
    ]
    first = run(root, ONE, engines=engines, third_reader=FakeLineReader([title]))
    assert document_of(root, entries(first)["scan.pdf"])["title"] == title
    none = under(third_reader_letter_ratio=0.1)  # every other reading has more text than that
    report = run(root, none, engines=engines, third_reader=FakeLineReader([]))
    assert told(report.steps)["scan.pdf"] == JUDGED
    assert document_of(root, entries(report)["scan.pdf"])["title"] == misread
    judged = texts(root)
    run(root, none, engines=engines, third_reader=FakeLineReader([title]), fresh=True)
    assert texts(root) == judged


# ---------------------------------------------------------------- an index that an older release made


def as_0_7_2_left_it(root, config, engines):
    """Give every entry the reading key that 0.7.2 made, which held the rules and their settings, and no other."""
    settings = inside._settings(config, engines, None)

    def older(entry):
        entry.pop("judging", None)
        entry["settings"] = inside._hash_of_0_7(settings, entry["format"])
        return entry

    for path in (root / STATE / "files").glob("*/entry.json"):
        path.write_text(json.dumps(older(json.loads(path.read_bytes()))), encoding="utf8")
    manifest = json.loads((root / STATE / "manifest.json").read_bytes())
    del manifest["settings"]
    manifest["files"] = [older(entry) for entry in manifest["files"]]
    (root / STATE / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")


def test_an_index_of_0_7_2_is_reused(tmp_path):
    root = a_root(tmp_path, register_pdf=register(2))
    run(root, ONE, engines=[Late()])
    before = manifest_of(root)
    as_0_7_2_left_it(root, ONE, [Late()])
    report = run(root, ONE, engines=[Late()])
    assert set(told(report.steps).values()) == {REUSED}
    assert manifest_of(root) == before and b"judging" not in before


def test_an_index_that_0_7_2_made_under_other_rules_is_judged_and_not_read(tmp_path, monkeypatch):
    """Its reading key held them. The names model is not asked again either."""
    root, trusting = a_root(tmp_path, register_pdf=register(2)), under(accept_native_without_crosscheck=True)
    namer = FakeNamer(reply())
    run(root, trusting, namer=namer)
    before, asked = manifest_of(root), len(namer.calls)
    as_0_7_2_left_it(root, trusting, [])
    reads = count_reads(monkeypatch)
    report = run(root, trusting, namer=namer)
    assert told(report.steps) == {"note.md": REUSED, "register.pdf": JUDGED} and reads.paths == []
    assert manifest_of(root) == before and len(namer.calls) == asked
    assert set(told(run(root, trusting, namer=namer).steps).values()) == {REUSED}


# ---------------------------------------------------------------- what else a run keeps


def test_the_names_model_is_not_asked_again(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(2))
    namer = FakeNamer(reply(issuer=("Entry 1",)))
    first = entries(run(root, ONE, namer=namer))
    asked = len(namer.calls)
    trusting = under(accept_native_without_crosscheck=True)
    report = run(root, trusting, namer=namer)
    assert told(report.steps)["register.pdf"] == JUDGED and asked and len(namer.calls) == asked
    assert entries(report)["register.pdf"].names == first["register.pdf"].names != ""
    judged = texts(root)
    run(root, trusting, namer=namer, fresh=True)
    assert texts(root) == judged


def test_what_a_killed_run_judged_is_not_judged_again_and_is_listed(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(2), second_pdf=register(1))
    before = entries(run(root, ONE))
    trusting = under(accept_native_without_crosscheck=True)
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, trusting)
    patch_inside(monkeypatch, "_install", real)
    report = run(root, trusting)
    assert told(report.steps) == {"note.md": REUSED, "register.pdf": REUSED, "second.pdf": JUDGED}
    both = sorted(before[path].file_id for path in ("register.pdf", "second.pdf"))
    assert sorted(report.changes.changed) == both


def test_what_a_killed_run_judged_is_listed_although_it_counts_the_same(tmp_path, monkeypatch):
    """A flagged line may be flagged for another reason, and its chunk says for which."""
    root = a_root(tmp_path, register_pdf=register(2), second_pdf=register(1))
    before = entries(run(root, ONE))
    a_release_that_doubts(monkeypatch, "Entry", ["text layer"])
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE)
    patch_inside(monkeypatch, "_install", real)
    report = run(root, ONE)
    now = entries(report)["register.pdf"]
    assert (now.counts, now.chunk_ids) == (before["register.pdf"].counts, before["register.pdf"].chunk_ids)
    assert told(report.steps)["register.pdf"] == REUSED and now.file_id in report.changes.changed


def test_a_new_file_that_a_killed_run_judged_otherwise_is_read(tmp_path, monkeypatch):
    """No manifest lists it, so there is nothing to compare it with: it is read, as when it was cut otherwise."""
    root = a_root(tmp_path)
    run(root, ONE)
    (root / "register.pdf").write_bytes(register(1))
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE)
    patch_inside(monkeypatch, "_install", real)
    trusting = under(accept_native_without_crosscheck=True)
    assert told(plan(root, trusting, engines=[]).steps)["register.pdf"] == ("read", NEW)
    assert told(plan(root, ONE, engines=[]).steps)["register.pdf"] == REUSED
