"""The folder's names pass: each document is named from its stored reading and the answer is cached per file."""

import errno
import json
import os
import shutil
import stat
from pathlib import Path

import pytest
from conftest import FakeNamer, reply
from folder_parts import inside, patch_inside
from test_folder import changes, chunks_of, count_reads, entries, master, run, small

import ragnaroq
from ragnaroq import Config, folder, readers
from ragnaroq.config import NamesSettings
from ragnaroq.folder import STATE, FileEntry, Manifest
from ragnaroq.model import Document
from ragnaroq.semantic.model import DocumentMetadata
from ragnaroq.semantic.places import places
from ragnaroq.semantic.stage import Cached, ReaderTimeout

# the execution line: a document makes parties only when its parties executed it (R33 rule 1 a)
EXECUTED = "\nIN WITNESS WHEREOF the parties have signed this Agreement.\n"
FILES = {
    "contract.md": "Services Agreement\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n"
    + EXECUTED,
    "notice.md": "Notice 7\n\nIssued by the Central Board of Direct Taxes.\n\nMore text here.\n",
    "unbacked.md": "Services Agreement\n\nAcme Ltd will supply the goods.\n",
    "plain.md": "Just some notes about cooking.\n",
}


def EVERY(text):
    """The model's reply: the names it can see in what it was shown."""
    issuer = [n for n in ("Acme Ltd", "Central Board of Direct Taxes") if n in text]
    return reply(issuer=issuer, parties=[n for n in ("Acme Ltd", "Beta Corp") if n in text])


OFF_NOTE = "ragnaroq.toml: [names], [confirm] and [reject] are not applied, because the names stage is off"


@pytest.fixture
def root(tmp_path):
    target = tmp_path / "root"
    target.mkdir()
    small(target, **FILES)
    return target


def entry_of(root, path) -> FileEntry:
    manifest = Manifest.model_validate_json((root / STATE / "manifest.json").read_text(encoding="utf8"))
    return next(entry for entry in manifest.files if entry.path == path)


def stored(root, path, name):
    return root / STATE / "files" / entry_of(root, path).file_id / name


def metadata_of(root, path) -> DocumentMetadata:
    return DocumentMetadata.model_validate_json(
        stored(root, path, "metadata.json").read_text(encoding="utf8")
    )


def documents_with_places(root) -> int:
    count = 0
    for item in (root / STATE / "files").iterdir():
        document = Document.model_validate_json((item / "document.json").read_text(encoding="utf8"))
        count += bool(places(document))
    return count


def texts(names) -> list[str]:
    return [n.text for n in names]


def rules_of(meta) -> list[str]:
    return [f.rule for f in meta.flags if f.rule.startswith("names.")]


def tree(root) -> dict[str, bytes]:
    """Every file in .ragnaroq with its bytes, except what differs between two runs by design."""
    found = {}
    for path in sorted((root / STATE).rglob("*")):
        if path.is_file() and path.name not in ("changes.json",):
            found[str(path.relative_to(root / STATE))] = path.read_bytes()
    return found


def timeout(text):
    raise ReaderTimeout("too slow")


def broken(text):
    raise RuntimeError("the model fell over")


# ---------------------------------------------------------------- the stage off


def test_with_the_stage_off_documents_have_no_names_and_chunks_have_empty_keys(root):
    report = run(root)
    for entry in report.manifest.files:
        assert entry.names == "" and entry.labels == ""
        meta = metadata_of(root, entry.path)
        assert (meta.issuers, meta.parties, meta.proposed, meta.aliases, meta.places) == ([], [], [], [], [])
        assert rules_of(meta) == []
        assert not stored(root, entry.path, "names.json").exists()
    assert {tuple(c["metadata"]["issuer"]) for c in chunks_of(root)} == {("",)}
    assert {tuple(c["metadata"]["parties"]) for c in chunks_of(root)} == {("",)}
    manifest = (root / STATE / "manifest.json").read_text(encoding="utf8")
    assert '"names"' not in manifest and '"labels"' not in manifest  # the bytes of an earlier run


def test_a_run_with_no_namer_is_not_changed_by_a_run_before_it_that_had_one(root):
    plain_root = root.parent / "plain"
    plain_root.mkdir()
    small(plain_root, **FILES)
    run(plain_root)
    run(root, namer=FakeNamer(EVERY))
    run(root)  # the stage off again: the names are taken off the metadata
    for path in FILES:
        assert (
            stored(root, path, "metadata.json").read_bytes()
            == stored(plain_root, path, "metadata.json").read_bytes()
        )


@pytest.mark.parametrize("jobs", [1, 4])
def test_the_answers_of_the_model_are_not_lost_for_want_of_descriptors(root, jobs, monkeypatch):
    """Taken for missing, the model would be asked again: minutes a file on a processor."""
    namer, config = FakeNamer(EVERY), Config(jobs=jobs)
    run(root, config, namer=namer)
    asked, real, full = len(namer.calls), os.open, [1]

    def open_(path, *args, **named):
        if path == "names.json" and full:
            full.pop()
            raise OSError(errno.EMFILE, "Too many open files")
        return real(path, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    again = Config(jobs=jobs, chunk_chars=500)
    if jobs == 1:
        with pytest.raises(OSError, match="Too many open files"):
            run(root, again, namer=namer)
    run(root, again, namer=namer)
    assert not full and len(namer.calls) == asked and entry_of(root, "contract.md").names


# ---------------------------------------------------------------- turning it on


def test_turning_the_stage_on_reads_no_file_and_asks_the_model_once_a_document(root, monkeypatch):
    run(root)
    reads = count_reads(monkeypatch)
    namer = FakeNamer(reply(issuer=["Acme Ltd"]))
    report = run(root, namer=namer)
    assert reads.paths == [] and len(namer.calls) == documents_with_places(root) == len(FILES)
    assert all(entry.names for entry in report.manifest.files)
    run(root, namer=namer)
    assert len(namer.calls) == documents_with_places(root)  # second run: the cache, no call
    assert reads.paths == []


def test_the_names_reach_the_metadata_with_their_backing_and_the_chunks_are_untouched(root):
    before = run(root)
    chunks_before = chunks_of(root)
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    meta = metadata_of(root, "contract.md")
    assert [(n.text, n.backed_by) for n in meta.parties] == [
        ("Acme Ltd", "party.between"),
        ("Beta Corp", "party.between"),
    ]
    assert [p.text for p in meta.proposed] == ["Acme Ltd"] and meta.proposed[0].role == "issuer"
    assert texts(metadata_of(root, "notice.md").issuers) == ["Central Board of Direct Taxes"]
    assert [r.kind for r in meta.places] == ["opening", "signature", "between"]
    # the document's metadata is also in the catalogue the folder writes
    by_path = {d["path"]: d for d in master(root)["documents"]}
    assert [n["text"] for n in by_path["contract.md"]["parties"]] == ["Acme Ltd", "Beta Corp"]
    # chunks: ids, text and embedding_text never change because of names; only the two keys do, and only
    # on the chunks of the files that now have a confirmed value
    after = chunks_of(root)
    assert [(c["id"], c["text"], c["embedding_text"]) for c in after] == [
        (c["id"], c["text"], c["embedding_text"]) for c in chunks_before
    ]
    assert [e.chunk_ids for e in report.manifest.files] == [e.chunk_ids for e in before.manifest.files]
    labelled = {c["metadata"]["path"]: (c["metadata"]["issuer"], c["metadata"]["parties"]) for c in after}
    assert labelled["contract.md"] == ([""], ["Acme Ltd", "Beta Corp"])
    assert labelled["notice.md"] == (["Central Board of Direct Taxes"], [""])
    assert labelled["unbacked.md"] == labelled["plain.md"] == ([""], [""])
    assert set(changes(root)["chunks_changed"]) == set(
        entry_of(root, "contract.md").chunk_ids + entry_of(root, "notice.md").chunk_ids
    )
    assert changes(root)["changed"] == []


def test_the_names_key_is_the_result_key_of_the_file(root):
    from ragnaroq.semantic.stage import names_key, reader_identity, result_key

    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    for entry in report.manifest.files:
        key = names_key(entry.sha256, entry.settings, reader_identity(namer))
        assert entry.names == result_key(key, None, None)
        assert json.loads(stored(root, entry.path, "entry.json").read_text())["names"] == entry.names
        cached = Cached.from_json(stored(root, entry.path, "names.json").read_bytes())
        assert cached.key == key and cached.model == "fake fake 1"
    assert entry_of(root, "contract.md").names == entries(report)["contract.md"].names


def test_a_new_model_version_asks_again_and_reads_nothing(root, monkeypatch):
    first = FakeNamer(EVERY)
    run(root, namer=first)
    reads = count_reads(monkeypatch)
    second = FakeNamer(EVERY, version="fake 2")
    run(root, namer=second)
    assert reads.paths == [] and len(second.calls) == len(first.calls)
    assert Cached.from_json(stored(root, "contract.md", "names.json").read_bytes()).model == "fake fake 2"
    third = FakeNamer("never asked", version="fake 2")
    run(root, namer=third)
    assert third.calls == []


def test_a_new_backing_version_names_every_file_again_from_its_kept_reply(root, monkeypatch):
    from ragnaroq.semantic import names as names_module
    from ragnaroq.semantic import stage
    from ragnaroq.semantic.stage import names_key, reader_identity, result_key

    # the index was made under older backing rules, which backed no party
    real_backers = names_module._Context.backers

    def older(self, role, *args, **kwargs):
        return [] if role == "party" else real_backers(self, role, *args, **kwargs)

    monkeypatch.setattr(names_module._Context, "backers", older)
    monkeypatch.setattr(stage, "BACKING_VERSION", "older")
    first = FakeNamer(EVERY)
    run(root, namer=first)
    assert texts(metadata_of(root, "contract.md").parties) == []
    kept = {path: stored(root, path, "names.json").read_bytes() for path in FILES}
    # a release changes the backing rules and the backing stamp, and nothing the model reads
    monkeypatch.undo()
    reads = count_reads(monkeypatch)
    named, real_one = [], inside._name_one

    def counting(held, entry, *args, **kwargs):
        named.append(entry.path)
        return real_one(held, entry, *args, **kwargs)

    patch_inside(monkeypatch, "_name_one", counting)
    second = FakeNamer("never asked")
    report = run(root, namer=second)
    assert sorted(named) == sorted(FILES)  # every file is named again ...
    assert second.calls == [] and reads.paths == []  # ... from its kept reply: no model call, no file read
    assert {path: stored(root, path, "names.json").read_bytes() for path in FILES} == kept
    for entry in report.manifest.files:
        key = names_key(entry.sha256, entry.settings, reader_identity(second))
        assert entry.names == result_key(key, None, None)
    # the labels follow the new rules
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]
    labelled = {c["metadata"]["path"]: c["metadata"]["parties"] for c in chunks_of(root)}
    assert labelled["contract.md"] == ["Acme Ltd", "Beta Corp"]
    # and the next run names nothing
    named.clear()
    run(root, namer=second)
    assert named == [] and second.calls == []


def test_re_chunking_keeps_the_names_cache(root, monkeypatch):
    namer = FakeNamer(EVERY)
    first = run(root, namer=namer)
    calls = len(namer.calls)
    reads = count_reads(monkeypatch)
    second = run(root, Config(chunk_chars=300), namer=namer)
    assert reads.paths == [] and len(namer.calls) == calls  # re-cut from document.json, named from the cache
    assert [e.chunking for e in second.manifest.files] != [e.chunking for e in first.manifest.files]
    assert all(e.names for e in second.manifest.files)  # the entries were reset and the pass ran again
    assert [e.names for e in second.manifest.files] == [e.names for e in first.manifest.files]
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]


def test_fresh_reads_again_but_keeps_the_names_cache(root, monkeypatch):
    namer = FakeNamer(EVERY)
    first = run(root, namer=namer)
    calls = len(namer.calls)
    reads = count_reads(monkeypatch)
    second = run(root, namer=namer, fresh=True)
    assert sorted(reads.paths) == sorted(FILES) and len(namer.calls) == calls
    assert [e.names for e in second.manifest.files] == [e.names for e in first.manifest.files]
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]


def test_a_run_that_was_stopped_keeps_what_the_model_said(root, monkeypatch):
    """It read the files with another setting, and wrote no manifest: the one before it does not say under which key
    the answers are now."""
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    named, calls = [metadata_of(root, path) for path in FILES], len(namer.calls)
    real = inside._write_file

    def stopping(held, name, write_to):
        if name == "manifest.json":
            raise _Stopped
        real(held, name, write_to)

    with monkeypatch.context() as here:
        patch_inside(here, "_write_file", stopping)
        with pytest.raises(_Stopped):
            run(root, Config(max_bytes=10**6), namer=namer)
    run(root, namer=namer)
    assert len(namer.calls) == calls
    assert [metadata_of(root, path) for path in FILES] == named


def test_a_first_run_that_was_stopped_while_it_named_the_files_reads_none_of_them_again(root, monkeypatch):
    """Fault E4: the names are found before the manifest is written, so a first index that was killed there read
    every file again. Its readings are taken over, and the names it had found are kept."""
    whole = root.parent / "whole"
    shutil.copytree(root, whole)
    run(whole, namer=FakeNamer(EVERY))
    namer, real = FakeNamer(EVERY), inside._write_file

    def stopping(held, name, write_to):
        if name == "manifest.json":
            raise _Stopped
        real(held, name, write_to)

    with monkeypatch.context() as here:
        patch_inside(here, "_write_file", stopping)
        with pytest.raises(_Stopped):
            run(root, namer=namer)
    calls = len(namer.calls)
    assert calls == len(FILES) and not (root / STATE / "manifest.json").exists()
    reads = count_reads(monkeypatch)
    report = run(root, namer=namer)
    assert reads.paths == [] and {step.action for step in report.steps} == {"reused"}
    assert len(namer.calls) == calls  # what the model said is kept too
    assert [metadata_of(root, path) for path in FILES] == [metadata_of(whole, path) for path in FILES]
    assert (root / STATE / "chunks.jsonl").read_bytes() == (whole / STATE / "chunks.jsonl").read_bytes()
    assert (root / STATE / "metadata.json").read_bytes() == (whole / STATE / "metadata.json").read_bytes()
    assert changes(root) == changes(whole)


def test_a_changed_file_is_named_again_and_the_others_are_not(root):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    calls = len(namer.calls)
    (root / "plain.md").write_text("Just some notes about baking.\n", encoding="utf8")
    run(root, namer=namer)
    assert len(namer.calls) == calls + 1


def test_a_failed_file_has_no_names(root):
    (root / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    broken_entry = entries(report)["broken.pdf"]
    assert broken_entry.status == "failed" and broken_entry.names == ""
    assert not stored(root, "broken.pdf", "names.json").exists()
    assert len(namer.calls) == len(FILES)


def test_turning_the_stage_off_clears_the_names_and_keeps_the_cache(root, monkeypatch):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    cache = stored(root, "contract.md", "names.json").read_bytes()
    reads = count_reads(monkeypatch)
    report = run(root)
    assert reads.paths == []
    assert all(entry.names == "" for entry in report.manifest.files)
    meta = metadata_of(root, "contract.md")
    assert (meta.issuers, meta.parties, meta.proposed, meta.aliases, meta.places) == ([], [], [], [], [])
    assert stored(root, "contract.md", "names.json").read_bytes() == cache  # left as it was
    again = FakeNamer("never asked")
    run(root, namer=again)  # turning it back on costs nothing
    assert again.calls == [] and texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]


# ---------------------------------------------------------------- [confirm] and [reject]


def test_editing_confirm_re_grounds_without_asking_the_model_or_reading(root, monkeypatch):
    namer = FakeNamer(EVERY)
    first = run(root, namer=namer)
    assert metadata_of(root, "unbacked.md").issuers == []
    calls, reads = len(namer.calls), count_reads(monkeypatch)
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Acme Ltd"] }\n', encoding="utf8"
    )
    second = run(root, namer=namer)
    assert len(namer.calls) == calls and reads.paths == []
    assert entries(second)["unbacked.md"].names != entries(first)["unbacked.md"].names
    assert entries(second)["plain.md"].names == entries(first)["plain.md"].names
    meta = metadata_of(root, "unbacked.md")
    assert [(n.text, n.backed_by) for n in meta.issuers] == [("Acme Ltd", "ragnaroq.toml")]
    assert "Acme Ltd" not in [p.text for p in meta.proposed if p.role == "issuer"]
    assert second.notes == []
    # a [reject] removes a backed value from the file
    (root / "ragnaroq.toml").write_text(
        '[reject]\n"contract.md" = { parties = ["Beta Corp"] }\n', encoding="utf8"
    )
    run(root, namer=namer)
    assert len(namer.calls) == calls and reads.paths == []
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd"]
    assert metadata_of(root, "unbacked.md").issuers == []
    # no edit at all: nothing is done
    before = tree(root)
    run(root, namer=namer)
    assert tree(root) == before


def test_a_confirm_for_a_missing_or_failed_file_is_a_note_naming_its_line(root):
    (root / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Acme Ltd"] }\n"broken.pdf" = { issuer = ["Acme Ltd"] }\n'
        '"gone.md" = { parties = ["Acme Ltd"] }\n\n[reject]\n"ragnaroq.toml" = { parties = ["X Ltd"] }\n',
        encoding="utf8",
    )
    report = run(root, namer=FakeNamer(EVERY))
    assert (
        "ragnaroq.toml line 3: broken.pdf is not a file of the folder that was read; its [confirm] is not applied."
        in report.notes
    )
    assert (
        "ragnaroq.toml line 4: gone.md is not a file of the folder that was read; its [confirm] is not applied."
        in report.notes
    )
    assert (
        "ragnaroq.toml line 7: ragnaroq.toml is not a file of the folder that was read; its [reject] is not applied."
        in report.notes
    )
    assert len(report.notes) == 3  # the run went on and the file that is there was confirmed
    assert [n.text for n in metadata_of(root, "unbacked.md").issuers] == ["Acme Ltd"]
    assert report.failed == 1 and entries(report)["broken.pdf"].names == ""


def test_a_file_with_a_bracket_in_its_name_is_confirmed_by_the_line_its_proposal_gives(root):
    path = "contracts/Supply [signed].md"
    (root / "contracts").mkdir()
    (root / path).write_text(FILES["unbacked.md"], encoding="utf8")
    run(root, namer=FakeNamer(EVERY))
    (proposal,) = [p for p in master(root)["proposals"] if p["path"] == path and p["role"] == "issuer"]
    assert proposal["text"] == "Acme Ltd"
    assert issuers_on(root, path) == {("",)}
    # the line the folder gives is pasted as it is: the key is the file's own path, brackets and all
    (root / "ragnaroq.toml").write_text(f"[confirm]\n{proposal['confirm']}\n", encoding="utf8")
    report = run(root, namer=FakeNamer(EVERY))
    assert report.notes == []
    meta = metadata_of(root, path)
    assert [(n.text, n.backed_by) for n in meta.issuers] == [("Acme Ltd", "ragnaroq.toml")]
    assert issuers_on(root, path) == {("Acme Ltd",)}
    assert issuers_on(root, "unbacked.md") == {("",)}  # the same text in another file is not confirmed


# an unsigned contract makes no parties, so both parties the model gives are proposals
DRAFT = "Services Agreement\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n"


def PARTIES(text):
    return reply(parties=[n for n in ("Acme Ltd", "Beta Corp") if n in text])


def test_the_merged_entry_of_a_file_with_two_proposals_confirms_both_names(root):
    small(root, **{"draft.md": DRAFT})
    run(root, namer=FakeNamer(PARTIES))
    found = master(root)
    proposals = [(p["role"], p["text"]) for p in found["proposals"] if p["path"] == "draft.md"]
    assert proposals == [("party", "Acme Ltd"), ("party", "Beta Corp")]
    assert parties_on(root, "draft.md") == {("",)}
    (entry,) = [e for e in found["confirm"] if e["path"] == "draft.md"]
    assert entry["confirm"] == '"draft.md" = { parties = ["Acme Ltd", "Beta Corp"] }'
    # the folder's entry for the file is pasted as it is
    (root / "ragnaroq.toml").write_text(f"[confirm]\n{entry['confirm']}\n", encoding="utf8")
    report = run(root, namer=FakeNamer(PARTIES))
    assert report.notes == []
    meta = metadata_of(root, "draft.md")
    assert [(n.text, n.backed_by) for n in meta.parties] == [
        ("Acme Ltd", "ragnaroq.toml"),
        ("Beta Corp", "ragnaroq.toml"),
    ]
    assert meta.proposed == []
    assert parties_on(root, "draft.md") == {("Acme Ltd", "Beta Corp")}
    assert all(e["path"] != "draft.md" for e in master(root)["confirm"])  # nothing is left to confirm


def test_pasting_two_proposal_lines_of_one_file_stops_the_run_naming_both_lines(root):
    small(root, **{"draft.md": DRAFT})
    run(root, namer=FakeNamer(PARTIES))
    lines = [p["confirm"] for p in master(root)["proposals"] if p["path"] == "draft.md"]
    assert len(lines) == 2
    (root / "ragnaroq.toml").write_text("[confirm]\n" + "\n".join(lines) + "\n", encoding="utf8")
    with pytest.raises(folder.FolderError) as caught:
        run(root, namer=FakeNamer(PARTIES))
    assert str(caught.value) == (
        'ragnaroq.toml: line 3: "draft.md" is already in [confirm], at line 2; a file takes one entry, '
        'with all its names, as "draft.md" = { issuer = [...], parties = [...] } (the folder\'s '
        '.ragnaroq/metadata.json gives that entry for each file, under "confirm")'
    )


def test_a_key_that_looks_like_a_pattern_and_matches_no_file_says_a_key_is_an_exact_path(root):
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"*.md" = { issuer = ["Acme Ltd"] }\n"gone.md" = { parties = ["Acme Ltd"] }\n\n'
        '[reject]\n"contr?ct.md" = { parties = ["Beta Corp"] }\n"notes/[a-z].md" = { parties = ["X"] }\n',
        encoding="utf8",
    )
    report = run(root, namer=FakeNamer(EVERY))
    hint = " (a key is an exact path, not a pattern)"
    assert report.notes == [
        f"ragnaroq.toml line 2: *.md is not a file of the folder that was read; its [confirm] is not applied{hint}.",
        "ragnaroq.toml line 3: gone.md is not a file of the folder that was read; its [confirm] is not applied.",
        f"ragnaroq.toml line 6: contr?ct.md is not a file of the folder that was read; its [reject] is not "
        f"applied{hint}.",
        f"ragnaroq.toml line 7: notes/[a-z].md is not a file of the folder that was read; its [reject] is not "
        f"applied{hint}.",
    ]
    # a key is never matched as a pattern: "contr?ct.md" and "*.md" would match these files as globs
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]
    assert metadata_of(root, "unbacked.md").issuers == []


def test_a_value_that_cannot_be_confirmed_is_a_note_with_its_reason(root):
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Gamma plc"] }\n"contract.md" = { parties = ["Acme Ltd"] }\n',
        encoding="utf8",
    )
    report = run(root, namer=FakeNamer(EVERY))
    assert report.notes == [
        'ragnaroq.toml line 2: "Gamma plc" is not quoted in a place in unbacked.md; it is not confirmed.'
    ]


def test_a_value_on_a_flagged_line_is_a_note_with_its_reason(root):
    run(root, namer=FakeNamer(EVERY))
    path = stored(root, "unbacked.md", "document.json")  # the line is flagged in the stored reading
    document = json.loads(path.read_text(encoding="utf8"))
    flagged = 0
    for page in document["pages"]:
        for line in page["lines"]:
            if line["text"].startswith("Acme Ltd will"):
                line["status"], flagged = "flagged", flagged + 1
    assert flagged == 1
    path.write_text(json.dumps(document), encoding="utf8")
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Acme Ltd"] }\n', encoding="utf8"
    )
    report = run(root, namer=FakeNamer(EVERY))
    assert report.notes == [
        'ragnaroq.toml line 2: "Acme Ltd" is on a flagged line in unbacked.md; it is not confirmed.'
    ]
    assert metadata_of(root, "unbacked.md").issuers == []


def test_the_name_tables_with_the_stage_off_are_a_note(root):
    assert run(root).notes == []
    (root / "ragnaroq.toml").write_text(
        '[names]\n"Acme Limited" = ["Acme Ltd"]\n[confirm]\n"contract.md" = { parties = ["Acme Ltd"] }\n'
        '[reject]\n"contract.md" = { parties = ["Beta Corp"] }\n',
        encoding="utf8",
    )
    report = run(root)
    note = "ragnaroq.toml: [names], [confirm] and [reject] are not applied, because the names stage is off (pass --semantic)."
    assert report.notes == [note]
    only = '[confirm]\n"contract.md" = { parties = ["Acme Ltd"] }\n'
    (root / "ragnaroq.toml").write_text(only, encoding="utf8")
    assert run(root).notes == [
        "ragnaroq.toml: [confirm] is not applied, because the names stage is off (pass --semantic)."
    ]
    (root / "ragnaroq.toml").write_text('[chunking]\n"notice.md" = "single"\n', encoding="utf8")
    assert run(root).notes == []  # [chunking] is applied with the stage off, so nothing is said


def test_a_plan_says_when_the_names_would_go(root):
    """Such a run reads and cuts nothing, and yet changes chunks."""

    def notes(namer=None):
        return folder.plan(root, Config(), engines=[], namer=namer).notes

    assert notes() == []
    run(root, namer=FakeNamer(EVERY))
    labelled = [path for path in FILES if entry_of(root, path).labels]
    assert labelled == ["contract.md", "notice.md"] and notes(FakeNamer(EVERY)) == []
    taken = "have an issuer or parties on their chunks, which a run without --semantic takes off."
    assert notes() == [f"2 files {taken}"]
    (root / "notice.md").unlink()  # its chunks go altogether
    assert notes() == [
        "1 file has an issuer or parties on its chunks, which a run without --semantic takes off."
    ]
    table = '[confirm]\n"gone.md" = { parties = ["Acme Ltd"] }\n'
    (root / "ragnaroq.toml").write_text(table, encoding="utf8")
    assert (
        notes()[0]
        == f"{OFF_NOTE.replace('[names], [confirm] and [reject] are', '[confirm] is')} (pass --semantic)."
    )
    assert notes(FakeNamer(EVERY)) == [
        "ragnaroq.toml line 2: gone.md is not a file of the folder that was read; its [confirm] is not applied."
    ]
    run(root)
    assert len(notes()) == 1  # the names are gone


def test_the_name_tables_with_the_stage_on_are_not_a_note(root):
    (root / "ragnaroq.toml").write_text('[names]\n"Acme Limited" = ["Acme Ltd"]\n', encoding="utf8")
    assert run(root, namer=FakeNamer(EVERY)).notes == []


# ---------------------------------------------------------------- the model's failures


def test_a_budget_of_zero_asks_nothing_and_the_next_run_names_the_documents(root):
    namer = FakeNamer(EVERY)
    first = run(root, Config(names=NamesSettings(budget_seconds=0)), namer=namer)
    assert namer.calls == []
    assert all(entry.names == folder.RETRY for entry in first.manifest.files)  # R20: not final, so RETRY
    assert all(
        entry.status in ("ok", "review") for entry in first.manifest.files
    )  # a flag never fails a file
    meta = metadata_of(root, "contract.md")
    assert rules_of(meta) == ["names.budget"] and [
        f.severity for f in meta.flags if f.rule == "names.budget"
    ] == ["review"]
    assert "4 documents could not be read by the names model." in first.notes
    assert not stored(root, "contract.md", "names.json").exists()
    second = run(root, namer=namer)
    assert len(namer.calls) == len(FILES) and all(entry.names for entry in second.manifest.files)
    meta = metadata_of(root, "contract.md")
    assert rules_of(meta) == [] and texts(meta.parties) == ["Acme Ltd", "Beta Corp"]
    assert not any("could not be read by the names model" in note for note in second.notes)


def test_a_budget_that_runs_out_names_what_it_can_and_flags_the_rest(root):
    namer = FakeNamer(EVERY)
    # one document is asked, whatever it costs, and the budget is then spent
    config = Config(names=NamesSettings(budget_seconds=1e-9))
    report = run(root, config, namer=namer)
    named = [e for e in report.manifest.files if e.names not in ("", folder.RETRY)]
    assert len(named) == len(namer.calls) == 1 and entry_of(root, "contract.md").names  # path order
    assert "3 documents could not be read by the names model." in report.notes
    run(root, namer=namer)
    assert len(namer.calls) == len(FILES)  # each document asked once in all


def test_a_timeout_is_asked_again_only_under_a_longer_limit(root):
    namer = FakeNamer(timeout)
    one = Config(names=NamesSettings(seconds=1))
    first = run(root, one, namer=namer)
    assert len(namer.calls) == len(FILES) and all(e.names == folder.RETRY for e in first.manifest.files)
    assert all(e.status in ("ok", "review") for e in first.manifest.files)
    assert rules_of(metadata_of(root, "contract.md")) == ["names.timeout"]
    assert f"{len(FILES)} documents could not be read by the names model." in first.notes
    cached = Cached.from_json(stored(root, "contract.md", "names.json").read_bytes())
    assert (cached.failure, cached.limit, cached.reply) == ("timeout", 1.0, None)
    before = tree(root)
    run(root, one, namer=namer)  # the same limit: answered from names.json, no model call
    assert len(namer.calls) == len(FILES) and tree(root) == before


def test_a_timeout_then_a_longer_limit_names_the_documents(root):
    class Slow(FakeNamer):
        def __init__(self):
            super().__init__(EVERY)
            self.asked = []

        def read(self, found, seconds):
            self.asked.append(seconds)
            if seconds <= 1.0:
                raise ReaderTimeout("too slow")
            return super().read(found, seconds)

    namer = Slow()
    run(root, Config(names=NamesSettings(seconds=1)), namer=namer)
    assert namer.asked == [1] * len(FILES)
    run(root, Config(names=NamesSettings(seconds=1)), namer=namer)
    assert namer.asked == [1] * len(FILES)  # not asked again under seconds=1
    report = run(root, Config(names=NamesSettings(seconds=2)), namer=namer)
    assert namer.asked == [1] * len(FILES) + [2] * len(FILES)  # asked again under seconds=2
    assert all(entry.names for entry in report.manifest.files)
    assert rules_of(metadata_of(root, "contract.md")) == []
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]


def test_a_reader_that_fails_is_asked_again_next_run(root):
    namer = FakeNamer(broken)
    first = run(root, namer=namer)
    assert all(e.names == folder.RETRY for e in first.manifest.files) and len(namer.calls) == len(FILES)
    meta = metadata_of(root, "contract.md")
    assert rules_of(meta) == ["names.failed"] and "RuntimeError" in meta.flags[-1].message
    assert not stored(root, "contract.md", "names.json").exists()  # nothing was cached
    assert f"{len(FILES)} documents could not be read by the names model." in first.notes
    good = FakeNamer(EVERY)
    second = run(root, namer=good)
    assert len(good.calls) == len(FILES) and all(e.names for e in second.manifest.files)
    assert rules_of(metadata_of(root, "contract.md")) == []


def test_an_unreadable_reply_is_final_and_flagged(root):
    namer = FakeNamer("this is not json")
    report = run(root, namer=namer)
    assert all(e.names for e in report.manifest.files) and len(namer.calls) == len(FILES)
    meta = metadata_of(root, "contract.md")
    assert rules_of(meta) == ["names.unreadable"] and meta.parties == []
    assert entries(report)["contract.md"].status in ("ok", "review")
    assert not any("could not be read by the names model" in note for note in report.notes)
    run(root, namer=namer)
    assert len(namer.calls) == len(FILES)


def test_the_pass_replaces_only_the_names_flags(root):
    namer = FakeNamer("this is not json")
    run(root, namer=namer)
    path = stored(root, "contract.md", "metadata.json")
    meta = DocumentMetadata.model_validate_json(path.read_text(encoding="utf8"))
    other = {"rule": "other.rule", "severity": "review", "message": "kept"}
    data = json.loads(meta.model_dump_json())
    data["flags"] = [other, *data["flags"]]
    path.write_text(json.dumps(data), encoding="utf8")
    run(root, namer=FakeNamer(EVERY, version="fake 2"))  # another model: the pass runs again
    flags = metadata_of(root, "contract.md").flags
    assert [f.rule for f in flags] == ["other.rule"]
    data = json.loads(path.read_text(encoding="utf8"))
    data["flags"].append({"rule": "names.budget", "severity": "review", "message": "old"})
    path.write_text(json.dumps(data), encoding="utf8")
    (root / "ragnaroq.toml").write_text(
        '[reject]\n"contract.md" = { parties = ["Beta Corp"] }\n', encoding="utf8"
    )
    run(root, namer=FakeNamer(EVERY))
    assert [f.rule for f in metadata_of(root, "contract.md").flags] == ["other.rule"]
    run(root)  # the stage off takes the names flags off too
    assert [f.rule for f in metadata_of(root, "contract.md").flags] == ["other.rule"]


# ---------------------------------------------------------------- writing, safely


def test_an_oserror_naming_one_file_is_a_note_and_the_run_goes_on(root, monkeypatch):
    real = inside._rewrite_at

    def failing(held, file_id, name, data):
        if file_id == folder.file_id("contract.md") and name == "names.json":
            raise OSError(28, "No space left on device")
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", failing)
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    assert (
        "the names of contract.md could not be written (No space left on device); they are tried again next run"
        in report.notes
    )
    assert entries(report)["contract.md"].names == folder.RETRY  # stamped before names.json failed (R20)
    assert entry_of(root, "contract.md").names == folder.RETRY
    assert all(entries(report)[path].names for path in FILES if path != "contract.md")
    patch_inside(monkeypatch, "_rewrite_at", real)
    run(root, namer=namer)
    assert entry_of(root, "contract.md").names


def test_rewrite_at_replaces_a_file_atomically_inside_the_state_folder(tmp_path):
    state = tmp_path / ".ragnaroq"
    for sub in ("files", "tmp", "files/abc"):
        (state / sub).mkdir(parents=True, exist_ok=True)
    (state / "files" / "abc" / "names.json").write_bytes(b"old")
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"outside")
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = inside._State(fds[0], fds[0], fds[1], fds[2])
    try:
        os.symlink(outside, state / "tmp" / "abc.names.json.part")  # a planted part is never followed
        with pytest.raises(OSError):
            inside._rewrite_at(held, "abc", "names.json", b"new")
        assert outside.read_bytes() == b"outside" and (state / "files/abc/names.json").read_bytes() == b"old"
        os.unlink(state / "tmp" / "abc.names.json.part")
        inside._rewrite_at(held, "abc", "names.json", b"new")
        target = state / "files" / "abc" / "names.json"
        assert target.read_bytes() == b"new" and stat.S_IMODE(target.stat().st_mode) == 0o600
        assert list((state / "tmp").iterdir()) == []  # the part was moved, not copied
        with pytest.raises(OSError):  # no folder for that file: nothing is made
            inside._rewrite_at(held, "missing", "names.json", b"new")
        assert not (state / "files" / "missing").exists() and list((state / "tmp").iterdir()) == []
    finally:
        for fd in fds:
            os.close(fd)


def test_the_files_the_pass_writes_are_private_and_nothing_is_written_outside_the_state_folder(root):
    from test_folder import snapshot

    before, parent = snapshot(root), sorted(p.name for p in root.parent.iterdir())
    run(root, namer=FakeNamer(EVERY))
    assert snapshot(root) == before and sorted(p.name for p in root.parent.iterdir()) == parent
    for name in ("names.json", "metadata.json", "entry.json"):
        assert stat.S_IMODE(stored(root, "contract.md", name).stat().st_mode) == 0o600
    assert not (root / STATE / "tmp").exists()


def test_the_kept_answer_is_the_plain_names_json_of_the_file(tmp_path):
    state = tmp_path / ".ragnaroq"
    (state / "files" / "abc").mkdir(parents=True)
    (state / "tmp").mkdir()
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = inside._State(fds[0], fds[0], fds[1], fds[2])
    try:
        assert inside._kept_answer(held, "abc") is None  # no names.json
        assert inside._kept_answer(held, "zzz") is None  # no folder
        (state / "files" / "abc" / "names.json").write_bytes(b"cached bytes")
        assert inside._kept_answer(held, "abc") == b"cached bytes"
        (state / "files" / "abc" / "names.json").unlink()
        (tmp_path / "elsewhere").write_bytes(b"not ours")
        os.symlink(tmp_path / "elsewhere", state / "files" / "abc" / "names.json")
        assert inside._kept_answer(held, "abc") is None  # a link is not followed
    finally:
        for fd in fds:
            os.close(fd)


# ---------------------------------------------------------------- determinism


def test_two_runs_with_the_same_files_and_namer_write_the_same_bytes(root):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    first = tree(root)
    run(root, namer=namer)
    assert tree(root) == first  # names.json's seconds is written once and reused
    other = root.parent / "other"
    other.mkdir()
    small(other, **FILES)
    run(other, namer=FakeNamer(EVERY))

    def without_seconds(files):
        out = {}
        for name, data in files.items():
            if name.endswith("/document.json"):
                continue  # it holds the time it was made
            if name.endswith("names.json"):
                data = json.dumps({**json.loads(data), "seconds": 0}, sort_keys=True).encode()
            out[name] = data
        return out

    assert without_seconds(tree(other)) == without_seconds(first)


def test_index_takes_a_namer_and_the_names_pass_gets_it():
    import inspect

    assert "namer" in inspect.signature(folder.index).parameters
    assert inspect.signature(folder.index).parameters["namer"].default is None
    assert list(inspect.signature(inside._name_files).parameters) == [
        "held", "entries", "outputs", "chosen", "namer", "identity", "config", "notes"
    ]  # fmt: skip


# ---------------------------------------------------------------- the stamp says what metadata.json holds (R20)


class Stop(BaseException):
    """An interruption: not an Exception, so nothing in the run catches it."""


def never_named(root):
    """A copy of the folder's files, indexed with no namer: what a never-named folder holds."""
    other = root.parent / "never"
    other.mkdir(exist_ok=True)
    small(other, **FILES)
    run(other)
    return other


def same_metadata(root, other):
    for path in FILES:
        assert (
            stored(root, path, "metadata.json").read_bytes()
            == stored(other, path, "metadata.json").read_bytes()
        )


def recording(monkeypatch):
    """Every `_rewrite_at` of the run, as (file id, name, data) in order."""
    real, written = inside._rewrite_at, []

    def record(held, file_id, name, data):
        written.append((file_id, name, data))
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", record)
    return written


@pytest.mark.parametrize(
    ("failing", "config"),
    [
        (timeout, Config(names=NamesSettings(seconds=1))),
        (broken, Config()),
        (EVERY, Config(names=NamesSettings(budget_seconds=0))),
    ],
    ids=["timeout", "reader failure", "spent budget"],
)
def test_a_run_with_no_namer_after_a_non_final_attempt_leaves_a_never_named_folder(root, failing, config):
    first = run(root, config, namer=FakeNamer(failing))
    assert rules_of(metadata_of(root, "contract.md")) and all(
        e.names == folder.RETRY for e in first.manifest.files
    )
    second = run(root)
    assert all(e.names == "" for e in second.manifest.files)
    assert all(rules_of(metadata_of(root, path)) == [] for path in FILES)
    same_metadata(root, never_named(root))
    assert all(entry_of(root, path).names == "" for path in FILES)


def test_a_file_named_then_failed_under_another_key_is_named_again_from_its_names_json(root):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    named = metadata_of(root, "contract.md")
    cache = stored(root, "contract.md", "names.json").read_bytes()
    run(root, namer=FakeNamer(broken, version="fake 2"))  # key B: the reader fails
    assert rules_of(metadata_of(root, "contract.md")) == ["names.failed"]
    assert entry_of(root, "contract.md").names == folder.RETRY
    assert stored(root, "contract.md", "names.json").read_bytes() == cache  # A's answer is kept
    calls = len(namer.calls)
    report = run(root, namer=namer)  # key A again
    assert len(namer.calls) == calls  # names.json still holds A's answer: no model call
    assert metadata_of(root, "contract.md") == named and rules_of(metadata_of(root, "contract.md")) == []
    assert entries(report)["contract.md"].names not in ("", folder.RETRY)


def test_a_file_named_then_failed_under_another_key_is_asked_again_when_its_cache_is_gone(root):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    run(root, namer=FakeNamer(broken, version="fake 2"))
    stored(root, "contract.md", "names.json").unlink()
    calls = len(namer.calls)
    run(root, namer=namer)
    assert len(namer.calls) == calls + 1
    assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]


@pytest.mark.parametrize("later", ["without a namer", "with a namer"])
def test_an_interruption_between_metadata_and_the_final_entry_is_repaired_by_the_next_run(
    root, monkeypatch, later
):
    run(root)  # the manifest says the files have no names
    real, victim = inside._rewrite_at, folder.file_id("contract.md")

    def interrupting(held, file_id, name, data):
        if file_id == victim and name == "entry.json" and json.loads(data)["names"] != folder.RETRY:
            raise Stop
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", interrupting)
    with pytest.raises(Stop):
        run(root, namer=FakeNamer(EVERY))
    patch_inside(monkeypatch, "_rewrite_at", real)
    assert texts(metadata_of(root, "contract.md").parties) == [
        "Acme Ltd",
        "Beta Corp",
    ]  # metadata was written
    assert json.loads(stored(root, "contract.md", "entry.json").read_text())["names"] == folder.RETRY
    if later == "without a namer":
        report = run(root)
        assert entries(report)["contract.md"].names == ""
        same_metadata(root, never_named(root))
    else:
        namer = FakeNamer(EVERY)
        report = run(root, namer=namer)
        assert len(namer.calls) == len(FILES) - 1  # contract.md's answer was on disk
        assert all(e.names not in ("", folder.RETRY) for e in report.manifest.files)
        assert texts(metadata_of(root, "contract.md").parties) == ["Acme Ltd", "Beta Corp"]
        assert (
            json.loads(stored(root, "contract.md", "entry.json").read_text())["names"]
            == entries(report)["contract.md"].names
        )


def test_the_stamp_is_written_retry_first_then_names_json_and_metadata_then_the_final_value(
    root, monkeypatch
):
    run(root)
    written = recording(monkeypatch)
    run(root, namer=FakeNamer(EVERY))
    mine = [(name, json.loads(data)["names"] if name == "entry.json" else None)
            for file_id, name, data in written if file_id == folder.file_id("contract.md")]  # fmt: skip
    # the names pass, then the relabel pass: labels retry, the chunks, then the labels key in entry.json
    assert [name for name, _ in mine] == [
        "entry.json",
        "names.json",
        "metadata.json",
        "entry.json",
        "entry.json",
        "chunks.jsonl",
        "entry.json",
    ]
    assert mine[0][1] == folder.RETRY and mine[3][1] == entry_of(root, "contract.md").names


# ---------------------------------------------------------------- budget fairness (R20(c))


def test_a_document_that_fails_every_run_does_not_starve_the_others_of_the_budget(root):
    def picky(text):
        if "Acme Ltd and Beta Corp" in text:  # contract.md, the first path
            raise RuntimeError("the model fell over")
        return EVERY(text)

    namer = FakeNamer(picky)
    config = Config(names=NamesSettings(budget_seconds=1e-9))  # one document a run
    for _ in range(2 * len(FILES)):  # contract.md takes every other run (R22(b))
        report = run(root, config, namer=namer)
    stamps = {e.path: e.names for e in report.manifest.files}
    assert stamps["contract.md"] == folder.RETRY
    assert all(stamp not in ("", folder.RETRY) for path, stamp in stamps.items() if path != "contract.md")


def test_documents_not_yet_tried_go_before_those_whose_last_attempt_was_not_final(root):
    config = Config(names=NamesSettings(budget_seconds=1e-9))
    run(root, config, namer=FakeNamer(EVERY))  # contract.md is named; the rest are RETRY (budget)
    run(root)  # no namer: everything is "" again
    run(root, config, namer=FakeNamer(broken, version="fake 3"))  # contract.md fails, the rest are RETRY
    namer = FakeNamer(EVERY, version="fake 3")
    run(root, config, namer=namer)  # one document a run: a not-yet-tried one first, not contract.md
    assert len(namer.calls) == 1 and "Acme Ltd and Beta Corp" not in namer.calls[0]


# ---------------------------------------------------------------- a run that changes nothing


def test_a_run_with_nothing_changed_reads_no_stored_file_and_writes_nothing(root, monkeypatch):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    opened, real = [], inside._read_at

    def counting(name, *args, **kwargs):
        opened.append(name)
        return real(name, *args, **kwargs)

    patch_inside(monkeypatch, "_read_at", counting)
    written = recording(monkeypatch)
    run(root, namer=namer)
    assert "document.json" not in opened and "names.json" not in opened and written == []


# ---------------------------------------------------------------- rules that nothing else tested


def test_with_no_namer_the_names_and_their_flags_are_taken_off_and_names_json_stays(root):
    run(root, namer=FakeNamer(EVERY))
    cache = stored(root, "contract.md", "names.json").read_bytes()
    path = stored(root, "contract.md", "metadata.json")
    data = json.loads(path.read_text(encoding="utf8"))
    data["flags"] += [{"rule": "names.failed", "severity": "review", "message": "old"}]
    path.write_text(json.dumps(data), encoding="utf8")
    run(root, Config(names=NamesSettings(seconds=3)), namer=FakeNamer(EVERY))  # same key: nothing to do
    assert "names.failed" in rules_of(metadata_of(root, "contract.md"))
    stored(root, "contract.md", "entry.json")  # the stamp still says named
    run(root)
    meta = metadata_of(root, "contract.md")
    assert rules_of(meta) == [] and (meta.issuers, meta.parties, meta.proposed, meta.places) == (
        [],
        [],
        [],
        [],
    )
    assert stored(root, "contract.md", "names.json").read_bytes() == cache


def test_rewrite_at_removes_its_part_after_a_failed_write(tmp_path, monkeypatch):
    state = tmp_path / ".ragnaroq"
    for sub in ("files", "tmp", "files/abc"):
        (state / sub).mkdir(parents=True, exist_ok=True)
    (state / "files" / "abc" / "names.json").write_bytes(b"old")
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = inside._State(fds[0], fds[0], fds[1], fds[2])
    try:

        def failing(*args, **kwargs):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "replace", failing)
        with pytest.raises(OSError):
            inside._rewrite_at(held, "abc", "names.json", b"new")
        assert list((state / "tmp").iterdir()) == []  # no part left behind
        assert (state / "files/abc/names.json").read_bytes() == b"old"
    finally:
        for fd in fds:
            os.close(fd)


def test_the_kept_answer_has_a_limit(tmp_path, monkeypatch):
    state = tmp_path / ".ragnaroq"
    (state / "files" / "abc").mkdir(parents=True)
    (state / "tmp").mkdir()
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = inside._State(fds[0], fds[0], fds[1], fds[2])
    patch_inside(monkeypatch, "NAMES_LIMIT", 10)
    try:
        (state / "files" / "abc" / "names.json").write_bytes(b"x" * 11)
        assert inside._kept_answer(held, "abc") is None  # one byte over: not a names.json
        (state / "files" / "abc" / "names.json").write_bytes(b"x" * 10)
        assert inside._kept_answer(held, "abc") == b"x" * 10
    finally:
        for fd in fds:
            os.close(fd)


def test_editing_confirm_writes_metadata_but_not_names_json_and_an_edit_that_changes_nothing_writes_neither(
    root, monkeypatch
):
    namer = FakeNamer(EVERY)
    run(root, namer=namer)
    written = recording(monkeypatch)
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Acme Ltd"] }\n', encoding="utf8"
    )
    run(root, namer=namer)
    names = {(file_id, name) for file_id, name, _ in written}
    victim = folder.file_id("unbacked.md")
    assert (victim, "metadata.json") in names and (victim, "names.json") not in names
    assert not any(name == "names.json" for _, name in names)
    written.clear()
    # a [reject] of a value the file does not hold: the stamp changes, the metadata does not
    (root / "ragnaroq.toml").write_text(
        '[confirm]\n"unbacked.md" = { issuer = ["Acme Ltd"] }\n[reject]\n"contract.md" = { parties = ["Zeta Corp"] }\n',
        encoding="utf8",
    )
    before = stored(root, "contract.md", "metadata.json").read_bytes()
    run(root, namer=namer)
    assert [(i, n) for i, n, _ in written if n != "entry.json"] == []
    assert [n for i, n, _ in written if i == folder.file_id("contract.md")] == ["entry.json", "entry.json"]
    assert stored(root, "contract.md", "metadata.json").read_bytes() == before


# ---------------------------------------------------------------- one identity, and a file that cannot be made


def test_the_reader_identity_is_computed_once_a_run_and_passed_down(root, monkeypatch):
    real, count = inside.reader_identity, []

    def counting(reader):
        count.append(1)
        return real(reader)

    patch_inside(monkeypatch, "reader_identity", counting)
    run(root, namer=FakeNamer(EVERY))
    assert len(count) == 1


def test_a_stored_document_that_does_not_validate_is_a_note_and_the_stamp_is_retry(root):
    run(root)
    stored(root, "contract.md", "document.json").write_text('{"not": "a document"}', encoding="utf8")
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    notes = [n for n in report.notes if n.startswith("the names of contract.md could not be made (")]
    assert len(notes) == 1 and notes[0].endswith("); they are tried again next run")
    assert entries(report)["contract.md"].names == folder.RETRY
    assert all(entries(report)[p].names not in ("", folder.RETRY) for p in FILES if p != "contract.md")


# ---------------------------------------------------------------- R22: three tiers, names.budget, guards


def test_a_failure_after_the_model_call_goes_in_the_last_tier_and_keeps_no_untried_document_from_the_budget(
    root, monkeypatch
):
    config = Config(names=NamesSettings(budget_seconds=1e-9))  # one document a run
    real, victim = inside._rewrite_at, folder.file_id("contract.md")

    def failing(held, file_id, name, data):
        if file_id == victim and name == "names.json":
            raise OSError(errno.EIO, "disk")
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", failing)
    namer = FakeNamer(EVERY)
    run(root, config, namer=namer)  # contract.md is asked, spends the budget, and cannot be written
    assert len(namer.calls) == 1 and rules_of(metadata_of(root, "contract.md")) == ["names.failed"]
    assert entry_of(root, "contract.md").names == folder.RETRY
    run(root, config, namer=namer)  # the others were skipped by the budget: they go first
    assert len(namer.calls) == 2 and "Acme Ltd and Beta Corp" not in namer.calls[1]
    assert entry_of(root, "notice.md").names not in ("", folder.RETRY)


def test_a_document_skipped_by_the_budget_holds_names_budget_only(root):
    config = Config(names=NamesSettings(budget_seconds=1e-9))
    run(root, config, namer=FakeNamer(EVERY))  # contract.md named; the rest skipped
    run(root)  # no namer
    run(root, config, namer=FakeNamer(broken, version="fake 3"))  # contract.md fails
    assert rules_of(metadata_of(root, "contract.md")) == ["names.failed"]
    run(root, config, namer=FakeNamer(EVERY, version="fake 3"))  # others go first; contract.md skipped
    assert rules_of(metadata_of(root, "contract.md")) == ["names.budget"]
    assert entry_of(root, "contract.md").names == folder.RETRY


def test_an_ok_file_whose_metadata_could_not_be_read_at_make_time_is_not_named(root, monkeypatch):
    real = inside._load_outputs

    def loading(held, entry):
        return None if entry.path == "notice.md" else real(held, entry)

    patch_inside(monkeypatch, "_load_outputs", loading)
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    assert len(namer.calls) == len(FILES) - 1
    assert entries(report)["notice.md"].names == ""
    assert any("The metadata of notice.md could not be read" in note for note in report.notes)
    assert not any("could not be made" in note or "KeyError" in note for note in report.notes)


def test_a_file_whose_last_attempt_was_not_final_is_stamped_retry_once_not_every_run(root, monkeypatch):
    run(root)
    written = recording(monkeypatch)
    run(root, namer=FakeNamer(broken))
    victim = folder.file_id("contract.md")
    stamps = [json.loads(d)["names"] for i, n, d in written if i == victim and n == "entry.json"]
    assert stamps == [folder.RETRY]
    del written[:]
    run(root, namer=FakeNamer(broken))  # still failing, already RETRY: no second write of the stamp
    assert [1 for i, n, d in written if i == victim and n == "entry.json"] == []


def test_a_names_json_that_can_never_be_written_does_not_starve_the_others(root, monkeypatch):
    config = Config(names=NamesSettings(budget_seconds=1e-9))  # one document a run
    real, victim = inside._rewrite_at, folder.file_id("contract.md")

    def failing(held, file_id, name, data):
        if file_id == victim and name == "names.json":
            raise OSError(errno.EIO, "disk")
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", failing)
    namer = FakeNamer(EVERY)
    for _ in range(2 * len(FILES)):
        report = run(root, config, namer=namer)
    stamps = {e.path: e.names for e in report.manifest.files}
    assert stamps["contract.md"] == folder.RETRY
    assert all(stamp not in ("", folder.RETRY) for path, stamp in stamps.items() if path != "contract.md")


def test_a_changed_file_goes_before_files_the_budget_skipped(root):
    config = Config(names=NamesSettings(budget_seconds=1e-9))  # one document a run
    run(root, config, namer=FakeNamer(EVERY))  # contract.md named; the other three skipped (budget only)
    assert rules_of(metadata_of(root, "notice.md")) == ["names.budget"]
    (root / "unbacked.md").write_text(
        "Services Agreement\n\nAcme Ltd will supply the parts.\n", encoding="utf8"
    )
    namer = FakeNamer(EVERY)
    run(
        root, config, namer=namer
    )  # unbacked.md is new again (tier 1), before notice.md and plain.md (tier 2)
    assert len(namer.calls) == 1 and "supply the parts" in namer.calls[0]


# ---------------------------------------------------------------- groups, the relabel pass and changes.json

FULL = "Central Board of Direct Taxes"
GROUPS = {
    "a.md": f"Notice 1\n\nIssued by the {FULL} (CBDT).\n\nThe first notice.\n",
    "b.md": "Notice 2\n\nIssued by the CBDT.\n\nThe second notice.\n",
}


def CBDT(text):
    """The model's reply: the issuer as the document spells it."""
    if FULL in text:
        return reply(issuer=[FULL])
    return reply(issuer=["CBDT"] if "CBDT" in text else [])


def issuers_on(root, path) -> set[tuple[str, ...]]:
    found = entry_of(root, path)
    return {tuple(c["metadata"]["issuer"]) for c in chunks_of(root) if c["id"] in set(found.chunk_ids)}


def parties_on(root, path) -> set[tuple[str, ...]]:
    found = entry_of(root, path)
    return {tuple(c["metadata"]["parties"]) for c in chunks_of(root) if c["id"] in set(found.chunk_ids)}


@pytest.fixture
def named(tmp_path):
    target = tmp_path / "named"
    target.mkdir()
    small(target, **GROUPS)
    return target


def test_files_share_a_group_name_on_their_chunks(named):
    run(named, namer=FakeNamer(CBDT))
    assert issuers_on(named, "a.md") == {(FULL,)}
    assert issuers_on(named, "b.md") == {(FULL,)}  # "CBDT" in b.md, the group's name on its chunks
    assert [n.text for n in metadata_of(named, "b.md").issuers] == ["CBDT"]  # the document keeps its own text
    assert parties_on(named, "a.md") == {("",)}
    for found in chunks_of(named):
        assert FULL in found["text"] or "CBDT" in found["text"]  # only the two keys carry the group


def test_a_new_file_that_spells_out_an_acronym_relabels_another_file(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "a.md": "Notice 1\n\nIssued by the Central Board of Direct Taxes.\n\nThe first.\n",
            **{"b.md": GROUPS["b.md"]},
        },
    )
    namer = FakeNamer(CBDT)
    run(root, namer=namer)
    assert issuers_on(root, "b.md") == {("CBDT",)} and issuers_on(root, "a.md") == {(FULL,)}
    small(root, **{"c.md": GROUPS["a.md"].replace("Notice 1", "Notice 3")})  # spells it out
    run(root, namer=namer)
    assert issuers_on(root, "b.md") == {(FULL,)}
    assert set(changes(root)["chunks_changed"]) == set(entry_of(root, "b.md").chunk_ids)
    assert changes(root)["changed"] == [] and changes(root)["added"] == [folder.file_id("c.md")]
    assert set(changes(root)["chunks_added"]) == set(entry_of(root, "c.md").chunk_ids)


def test_editing_names_relabels_without_reading_or_asking(named, monkeypatch):
    small(named, **{"c.md": "Notice 3\n\nIssued by the CBDT.\n\nThe third.\n"})
    (named / "a.md").write_text("Notice 1\n\nIssued by the Central Board of Direct Taxes.\n", encoding="utf8")
    namer = FakeNamer(CBDT)
    first = run(named, namer=namer)
    assert issuers_on(named, "b.md") == {("CBDT",)} == issuers_on(named, "c.md")
    calls, reads = len(namer.calls), count_reads(monkeypatch)
    (named / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")
    second = run(named, namer=namer)
    assert reads.paths == [] and len(namer.calls) == calls
    assert issuers_on(named, "b.md") == {(FULL,)} == issuers_on(named, "c.md")
    assert set(changes(named)["chunks_changed"]) == set(
        entry_of(named, "b.md").chunk_ids + entry_of(named, "c.md").chunk_ids
    )
    assert changes(named)["changed"] == [] and changes(named)["added"] == []
    assert {e.path: e.names for e in second.manifest.files if e.path != "ragnaroq.toml"} == {
        e.path: e.names for e in first.manifest.files
    }
    assert entry_of(named, "a.md").labels == entries(first)["a.md"].labels
    assert (
        json.loads(stored(named, "b.md", "entry.json").read_text())["labels"]
        == entry_of(named, "b.md").labels
    )
    assert (named / STATE / "chunks.jsonl").read_text().count('"issuer": ["Central Board') == len(
        chunks_of(named)
    )
    before = tree(named)
    run(named, namer=namer)  # nothing edited: nothing is written again
    assert tree(named) == before and changes(named)["chunks_changed"] == []


def test_chunk_ids_and_embedding_text_never_change_because_of_names(named):
    run(named)
    before = {c["id"]: (c["text"], c["embedding_text"]) for c in chunks_of(named)}
    run(named, namer=FakeNamer(CBDT))
    after = {c["id"]: (c["text"], c["embedding_text"]) for c in chunks_of(named)}
    assert after == before and {tuple(c["metadata"]["issuer"]) for c in chunks_of(named)} == {(FULL,)}
    (named / "ragnaroq.toml").write_text(
        '[names]\n"Direct Tax Board" = ["CBDT", "' + FULL + '"]\n', encoding="utf8"
    )
    run(named, namer=FakeNamer(CBDT))
    assert {c["id"]: (c["text"], c["embedding_text"]) for c in chunks_of(named)} == before
    assert {tuple(c["metadata"]["issuer"]) for c in chunks_of(named)} == {("Direct Tax Board",)}


def test_the_relabel_pass_hands_lists_of_strings_to_relabel_jsonl(named, monkeypatch):
    seen = []
    real = inside.relabel_jsonl

    def spy(text, issuer, parties):
        seen.append((issuer, parties))
        return real(text, issuer, parties)

    patch_inside(monkeypatch, "relabel_jsonl", spy)
    run(named, namer=FakeNamer(CBDT))
    assert seen
    for issuer, parties in seen:
        for values in (issuer, parties):
            assert type(values) is list and all(type(v) is str for v in values)
    assert (([FULL], [])) in seen


def test_a_file_whose_labels_did_not_change_is_not_opened_again(named, monkeypatch):
    namer = FakeNamer(CBDT)
    run(named, namer=namer)
    seen = []
    real = inside.relabel_jsonl
    patch_inside(monkeypatch, "relabel_jsonl", lambda *a: seen.append(a) or real(*a))
    (named / "ragnaroq.toml").write_text("[chunking]\n", encoding="utf8")
    run(named, namer=namer)
    assert seen == []


def test_the_labels_are_stamped_in_the_entry_and_a_never_labelled_file_has_none(named):
    from ragnaroq.semantic.stage import labels_key

    report = run(named, namer=FakeNamer(CBDT))
    for entry in report.manifest.files:
        assert entry.labels == labels_key([FULL], [])
    manifest = json.loads((named / STATE / "manifest.json").read_text(encoding="utf8"))
    assert all(item["labels"] == labels_key([FULL], []) for item in manifest["files"])
    plain = named.parent / "plain"
    plain.mkdir()
    small(plain, **{"x.md": "Just notes.\n"})
    report = run(plain, namer=FakeNamer(CBDT))
    assert report.manifest.files[0].labels == ""
    assert '"labels"' not in (plain / STATE / "manifest.json").read_text(encoding="utf8")


def test_without_a_namer_names_alone_do_nothing(named):
    (named / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")
    run(named)
    assert {tuple(c["metadata"]["issuer"]) for c in chunks_of(named)} == {("",)}
    assert master(named)["names"] == [] and master(named)["proposals"] == []


def test_the_master_file_lists_names_and_proposals(root):
    (root / "ragnaroq.toml").write_text('[names]\n"Acme Limited" = ["Acme Ltd"]\n', encoding="utf8")
    small(root, **{"b.md": "Notice 2\n\nIssued by the CBDT.\n"})
    (root / "notice.md").write_text(
        f"Notice 7\n\nIssued by the {FULL} (CBDT).\n\nMore text here.\n", encoding="utf8"
    )
    run(root, namer=FakeNamer(lambda t: EVERY(t) if "CBDT" not in t else CBDT(t)))
    found = master(root)
    by_name = {g["name"]: g for g in found["names"]}
    assert set(by_name) == {"Acme Limited", "Beta Corp", FULL}
    assert by_name[FULL]["roles"] == ["issuer"] and by_name[FULL]["variants"] == ["CBDT", FULL]
    assert {(d["path"], d["text"]) for d in by_name[FULL]["documents"]} == {
        ("notice.md", FULL),
        ("b.md", "CBDT"),
    }
    proposed = {(p["path"], p["role"], p["text"]) for p in found["proposals"]}
    assert ("contract.md", "issuer", "Acme Ltd") in proposed
    assert all(p["path"] != "b.md" for p in found["proposals"])
    documents = {d["path"]: d for d in found["documents"]}
    assert [(n["text"], n["value"]) for n in documents["b.md"]["issuers"]] == [("CBDT", FULL)]
    assert [(n["text"], n["value"]) for n in documents["contract.md"]["parties"]] == [
        ("Acme Ltd", "Acme Limited"),
        ("Beta Corp", "Beta Corp"),
    ]
    assert [n.text for n in metadata_of(root, "b.md").issuers] == ["CBDT"]
    assert metadata_of(root, "b.md").issuers[0].value != FULL  # the per-file copy keeps what it had


def test_a_proposal_never_reaches_a_chunk(root):
    run(root, namer=FakeNamer(EVERY))
    # unbacked.md names Acme Ltd without a rule behind it: a proposal, listed for review only
    assert {p.text for p in metadata_of(root, "unbacked.md").proposed} == {"Acme Ltd"}
    assert issuers_on(root, "unbacked.md") == {("",)} and parties_on(root, "unbacked.md") == {("",)}
    assert any(p["path"] == "unbacked.md" and p["text"] == "Acme Ltd" for p in master(root)["proposals"])
    # a [names] table cannot make a proposal into a value or merge it with a group
    (root / "ragnaroq.toml").write_text('[names]\n"Acme Limited" = ["Acme Ltd"]\n', encoding="utf8")
    run(root, namer=FakeNamer(EVERY))
    assert issuers_on(root, "unbacked.md") == {("",)}
    assert not any(p["path"] == "unbacked.md" for g in master(root)["names"] for p in g["documents"])
    for found in chunks_of(root):
        if found["metadata"]["path"] == "unbacked.md":
            assert found["metadata"]["issuer"] == [""] and found["metadata"]["parties"] == [""]


def test_two_runs_with_the_stage_on_write_identical_folder_files(named, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    small(other, **GROUPS)
    run(named, namer=FakeNamer(CBDT))
    run(other, namer=FakeNamer(CBDT))
    run(other, namer=FakeNamer(CBDT))  # an incremental run writes the same again
    for name in ("metadata.json", "chunks.jsonl", "chunking-plan.json", "chunking-plan.md"):
        assert (named / STATE / name).read_bytes() == (other / STATE / name).read_bytes(), name
    for path in GROUPS:
        for name in ("chunks.jsonl", "metadata.json", "entry.json"):
            assert stored(named, path, name).read_bytes() == stored(other, path, name).read_bytes()


def test_an_interrupted_relabel_is_listed_by_the_next_run(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "x1.md": "Notice 1\n\nIssued by the CBDT.\n\nOne.\n",
            "x2.md": "Notice 2\n\nIssued by the CBDT.\n\nTwo.\n",
            "x3.md": f"Notice 3\n\nIssued by the {FULL}.\n\nThree.\n",
        },
    )
    namer = FakeNamer(CBDT)
    run(root, namer=namer)
    assert issuers_on(root, "x1.md") == {("CBDT",)}
    (root / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")

    class Interrupted(BaseException):
        pass

    real, victim = inside._rewrite_at, folder.file_id("x1.md")

    def stop_after_the_first_chunks(held, file_id, name, data):
        real(held, file_id, name, data)
        if name == "chunks.jsonl":
            assert file_id == victim  # path order: x1.md is relabelled first
            raise Interrupted

    patch_inside(monkeypatch, "_rewrite_at", stop_after_the_first_chunks)
    with pytest.raises(Interrupted):
        run(root, namer=namer)
    patch_inside(monkeypatch, "_rewrite_at", real)
    assert issuers_on(root, "x1.md") == {("CBDT",)}  # the folder file is the last run's
    first = [json.loads(line) for line in stored(root, "x1.md", "chunks.jsonl").read_text().splitlines()]
    assert {tuple(c["metadata"]["issuer"]) for c in first} == {(FULL,)}  # but x1's own file was written
    reads = count_reads(monkeypatch)
    run(root, namer=namer)
    assert reads.paths == []
    ids = entry_of(root, "x1.md").chunk_ids + entry_of(root, "x2.md").chunk_ids
    assert set(changes(root)["chunks_changed"]) == set(ids)  # x1's too, though its bytes were already new
    assert issuers_on(root, "x1.md") == issuers_on(root, "x2.md") == {(FULL,)}


def index_0_4(tmp_path):
    """A copy of the 0.4.0 index fixture, as (root, its manifest, the ids of its chunks, each chunk's text and
    embedded text by id)."""
    source = Path(__file__).parent / "fixtures" / "index_0_4"
    root = tmp_path / "root"
    shutil.copytree(source / "source", root)
    shutil.copytree(source / "state", root / STATE)
    manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    assert manifest["ragnaroq"] == manifest["schema_version"] == "0.4.0"
    assert (
        json.loads((root / STATE / "metadata.json").read_text(encoding="utf8"))["schema_version"] == "0.4.0"
    )
    old_ids, embedded = set(), {}
    for item in manifest["files"]:
        old_ids.update(item["chunk_ids"])
        if item["chunk_ids"]:
            lines = (root / STATE / "files" / item["file_id"] / "chunks.jsonl").read_text().splitlines()
            assert all("issuer" not in json.loads(line)["metadata"] for line in lines)
            for chunk in map(json.loads, lines):
                assert chunk["metadata"]["schema_version"] == "0.4.0"
                embedded[chunk["id"]] = (chunk["text"], chunk["embedding_text"])
    assert len(old_ids) >= 4
    return root, manifest, old_ids, embedded


@pytest.mark.parametrize("stage", ["off", "on"])
def test_upgrading_a_0_4_0_index_reads_every_file_again_and_lists_every_chunk(stage, tmp_path, monkeypatch):
    root, manifest, old_ids, embedded = index_0_4(tmp_path)
    reads = count_reads(monkeypatch)
    namer = FakeNamer(CBDT) if stage == "on" else None
    report = run(root, namer=namer)
    assert sorted(reads.paths) == sorted(item["path"] for item in manifest["files"])
    assert sorted(changes(root)["changed"]) == sorted(item["file_id"] for item in manifest["files"])
    assert changes(root)["added"] == changes(root)["removed"] == []
    # nothing in the fixture reads otherwise now, so every chunk keeps its id
    assert changes(root)["chunks_changed"] == sorted(old_ids)
    assert changes(root)["chunks_added"] == changes(root)["chunks_removed"] == []
    found = chunks_of(root)
    assert {c["id"] for c in found} == old_ids
    assert all(
        isinstance(c["metadata"]["issuer"], list) and isinstance(c["metadata"]["parties"], list)
        for c in found
    )
    if stage == "off":
        assert {tuple(c["metadata"]["issuer"]) for c in found} == {("",)}
    else:
        assert (FULL,) in {tuple(c["metadata"]["issuer"]) for c in found}
    assert report.manifest.files
    # every chunk, in the folder's file and in each file's own, is stamped 0.4.2 with the same text to embed
    assert {c["id"]: (c["text"], c["embedding_text"]) for c in found} == embedded
    own_chunks = [
        json.loads(line)
        for item in manifest["files"]
        if item["chunk_ids"]
        for line in (root / STATE / "files" / item["file_id"] / "chunks.jsonl").read_text().splitlines()
    ]
    assert len(own_chunks) == len(found)
    assert {c["metadata"]["schema_version"] for c in [*found, *own_chunks]} == {"0.4.2"}
    stored = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    # the manifest's format is stamped 0.4.2; its `ragnaroq` field is the version that wrote it, which is not a
    # format's stamp and moves with every release
    assert stored["schema_version"] == report.manifest.schema_version == "0.4.2"
    assert stored["ragnaroq"] == report.manifest.ragnaroq == ragnaroq.__version__
    master = json.loads((root / STATE / "metadata.json").read_text(encoding="utf8"))
    assert master["schema_version"] == "0.4.2"
    # each document's own metadata.json, and its entry in the folder's, is made again with its chunks
    assert {entry["schema_version"] for entry in master["documents"]} == {"0.4.2"}
    own_metadata = [
        json.loads((root / STATE / "files" / item["file_id"] / "metadata.json").read_text(encoding="utf8"))
        for item in manifest["files"]
    ]
    assert {metadata["schema_version"] for metadata in own_metadata} == {"0.4.2"}
    reads.paths.clear()
    run(root, namer=FakeNamer(CBDT) if stage == "on" else None)
    assert changes(root)["chunks_changed"] == changes(root)["changed"] == [] and reads.paths == []


def test_new_rules_name_every_file_again_from_what_the_model_said(tmp_path, monkeypatch):
    """A release raises the versions of its readers and rules, and with them a key of every file. Each is read or
    judged again, and named again, but the model is asked only when what it would be shown has changed."""
    from ragnaroq import config
    from ragnaroq.semantic import stage

    root = tmp_path / "root"
    root.mkdir()
    source = Path(__file__).parent / "fixtures" / "index_0_4" / "source"
    files = ("circular.pdf", "contract.docx", "notice.md", "ruling.md")
    for name in files:
        shutil.copy(source / name, root / name)
    namer = FakeNamer(reply(issuer=["CBDT"]))
    with monkeypatch.context() as before:
        before.setitem(readers.READING_VERSIONS, "pdf", "1")
        before.setitem(config.RULE_VERSIONS, "exact", "0.6")
        patch_inside(before, "CHUNKING_VERSION", "1")
        before.setattr(stage, "BACKING_VERSION", "1")
        run(root, namer=namer)
    first = list(namer.calls)
    assert len(first) == 4 and first[0].startswith("[opening]\nCircular 12\n")  # every file has places
    reads = count_reads(monkeypatch)
    named, real_one = [], inside._name_one

    def counting(held, entry, *args, **kwargs):
        named.append(entry.path)
        return real_one(held, entry, *args, **kwargs)

    patch_inside(monkeypatch, "_name_one", counting)
    report = run(root, namer=namer)
    assert [step.action for step in report.steps] == ["read", "judged", "judged", "judged"]
    assert reads.paths == ["circular.pdf"] and sorted(named) == sorted(files) and namer.calls == first
    for entry in report.manifest.files:  # under the backing rules of this release
        key = stage.names_key(entry.sha256, entry.settings, stage.reader_identity(namer))
        assert entry.names == stage.result_key(key, None, None)
    assert len(changes(root)["changed"]) == len(files)  # every file is in `changed`, by its id
    reads.paths.clear()
    named.clear()
    run(root, namer=namer)
    assert reads.paths == named == [] and namer.calls == first


class _Stopped(BaseException):
    pass


@pytest.mark.parametrize("stage", ["off", "on"])
@pytest.mark.parametrize("stop", ["chunks", "manifest"])
def test_an_interrupted_upgrade_from_0_4_0_lists_every_chunk_on_the_next_run(
    stop, stage, tmp_path, monkeypatch
):
    # The upgrade run stops after the first file is read again and installed, or at the manifest's write (its
    # changes.json, already written, is not applied by a consumer of a run that failed). The manifest is still
    # 0.4.0, so the next run, which reads only what that one did not come to, lists every chunk again.
    root, _, old_ids, embedded = index_0_4(tmp_path)
    namer = FakeNamer(CBDT) if stage == "on" else None
    installed = []  # any file can be the first, as several are read at once
    if stop == "chunks":
        real = inside._install

        def stopping(held, out, entry):
            real(held, out, entry)
            installed.append(entry.path)
            raise _Stopped

        patch_inside(monkeypatch, "_install", stopping)
    else:
        real = inside._write_file

        def stopping(held, name, write_to):
            if name == "manifest.json":
                raise _Stopped
            real(held, name, write_to)

        patch_inside(monkeypatch, "_write_file", stopping)
    with pytest.raises(_Stopped):
        run(root, namer=namer)
    monkeypatch.undo()
    stamped = [
        json.loads(line)["metadata"].get("schema_version")
        for own in (root / STATE / "files").glob("*/chunks.jsonl")
        for line in own.read_text(encoding="utf8").splitlines()
    ]
    assert "0.4.2" in stamped  # some chunks were cut again and stamped before the stop
    manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    assert manifest["schema_version"] == "0.4.0"
    reads = count_reads(monkeypatch)
    run(root, namer=namer)
    files = {"circular.pdf", "contract.docx", "notice.md", "ruling.md"}
    assert len(installed) == (stop == "chunks")
    assert sorted(reads.paths) == (sorted(files - {*installed}) if stop == "chunks" else [])
    assert changes(root)["chunks_changed"] == sorted(old_ids)
    assert changes(root)["chunks_added"] == changes(root)["chunks_removed"] == []
    assert len(changes(root)["changed"]) == 4  # every file, the one read before the stop too
    found = chunks_of(root)
    assert {c["id"]: (c["text"], c["embedding_text"]) for c in found} == embedded
    assert {c["metadata"]["schema_version"] for c in found} == {"0.4.2"}
    reads.paths.clear()
    run(root, namer=namer)  # the manifest is 0.4.2 now: nothing more to list
    assert changes(root)["chunks_changed"] == changes(root)["changed"] == [] and reads.paths == []


# ---------------------------------------------------------------- fix round 1 (R23)


class Interrupted(BaseException):
    pass


def stop_after_chunks_of(monkeypatch, victim):
    """Hook `_rewrite_at` to raise once `victim`'s chunks.jsonl is written."""
    real = inside._rewrite_at

    def hook(held, file_id, name, data):
        real(held, file_id, name, data)
        if name == "chunks.jsonl" and file_id == victim:
            raise Interrupted

    patch_inside(monkeypatch, "_rewrite_at", hook)
    return real


def test_an_interrupted_relabel_is_acted_on_again_whatever_the_groups_are_then(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "x1.md": "Notice 1\n\nIssued by the CBDT.\n\nOne.\n",
            "x3.md": f"Notice 3\n\nIssued by the {FULL}.\n\nThree.\n",
        },
    )
    namer = FakeNamer(CBDT)
    run(root, namer=namer)
    assert issuers_on(root, "x1.md") == {("CBDT",)}
    (root / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")
    real = stop_after_chunks_of(monkeypatch, folder.file_id("x1.md"))
    with pytest.raises(Interrupted):
        run(root, namer=namer)
    patch_inside(monkeypatch, "_rewrite_at", real)
    own = json.loads(stored(root, "x1.md", "entry.json").read_text())
    assert own["labels"] == folder.RETRY  # chunks.jsonl was written while the stamp said retry
    (root / "ragnaroq.toml").unlink()  # the groups are the first run's again
    reads = count_reads(monkeypatch)
    run(root, namer=namer)
    assert reads.paths == []
    assert (
        issuers_on(root, "x1.md")
        == {("CBDT",)}
        == {
            tuple(c["metadata"]["issuer"])
            for c in map(json.loads, stored(root, "x1.md", "chunks.jsonl").open())
        }
    )
    assert set(entry_of(root, "x1.md").chunk_ids) <= set(changes(root)["chunks_changed"])
    assert entry_of(root, "x1.md").labels not in ("", folder.RETRY)


def test_the_labels_stamp_is_retry_before_the_chunks_and_the_digest_after(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "x1.md": "Notice 1\n\nIssued by the CBDT.\n\nOne.\n",
            "x3.md": f"Notice 3\n\nIssued by the {FULL}.\n\nThree.\n",
        },
    )
    run(root, namer=FakeNamer(CBDT))
    (root / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")
    written = recording(monkeypatch)
    run(root, namer=FakeNamer(CBDT))
    mine = [
        (name, json.loads(data).get("labels") if name == "entry.json" else None)
        for file_id, name, data in written
        if file_id == folder.file_id("x1.md")
    ]
    assert [name for name, _ in mine] == ["entry.json", "chunks.jsonl", "entry.json"]
    assert mine[0][1] == folder.RETRY and mine[2][1] == entry_of(root, "x1.md").labels


def test_fresh_on_an_unchanged_named_folder_lists_no_chunk(named):
    namer = FakeNamer(CBDT)
    run(named, namer=namer)
    run(named, namer=namer, fresh=True)
    assert changes(named)["chunks_changed"] == []
    assert changes(named)["chunks_added"] == changes(named)["chunks_removed"] == []


def test_a_carried_file_whose_stored_output_is_unusable_and_re_made_lists_no_chunk(named):
    namer = FakeNamer(CBDT)
    run(named, namer=namer)
    stored(named, "b.md", "document.json").unlink()  # not carried: read again
    run(named, namer=namer)
    assert changes(named)["chunks_changed"] == []
    assert issuers_on(named, "b.md") == {(FULL,)}


class Capped:
    """The real groups, with the parties of every document replaced by `names()`."""

    def __init__(self, real, names):
        self._real, self._names = real, names

    def labels(self, meta):
        return [], list(self._names())

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_a_change_past_the_chunk_list_limit_lists_no_chunk_and_relabels_nothing(root, monkeypatch):
    parties = [f"Party {n} Ltd" for n in range(60)]
    run(root)
    real = inside.group
    patch_inside(monkeypatch, "group", lambda docs, aliases: Capped(real(docs, aliases), lambda: parties))
    run(root)
    assert changes(root)["chunks_changed"]  # the first labels: every chunk of the files
    assert len(chunks_of(root)[0]["metadata"]["parties"]) == 50
    parties[54] = "Another Ltd"  # only the 55th, which no chunk carries
    written = recording(monkeypatch)
    run(root)
    assert changes(root)["chunks_changed"] == []
    assert [name for _, name, _ in written if name in ("chunks.jsonl", "entry.json")] == []


def test_a_relabel_whose_bytes_do_not_change_writes_no_chunks_jsonl(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "x1.md": "Notice 1\n\nIssued by the CBDT.\n\nOne.\n",
            "x3.md": f"Notice 3\n\nIssued by the {FULL}.\n\nThree.\n",
        },
    )
    namer = FakeNamer(CBDT)
    run(root, namer=namer)
    (root / "ragnaroq.toml").write_text(f'[names]\n"{FULL}" = ["CBDT"]\n', encoding="utf8")
    real = stop_after_chunks_of(monkeypatch, folder.file_id("x1.md"))
    with pytest.raises(Interrupted):
        run(root, namer=namer)
    patch_inside(monkeypatch, "_rewrite_at", real)
    written = recording(monkeypatch)
    run(root, namer=namer)  # x1's chunks already hold the new labels: stamped, not rewritten
    mine = [name for file_id, name, _ in written if file_id == folder.file_id("x1.md")]
    assert mine == ["entry.json", "entry.json"]
    assert issuers_on(root, "x1.md") == {(FULL,)}


def test_a_relabel_that_fails_lists_every_chunk_of_the_file_and_the_next_run_acts(named, monkeypatch):
    namer = FakeNamer(CBDT)
    run(named, namer=namer)  # the labels are published
    real, victim = inside._rewrite_at, folder.file_id("b.md")

    def failing(held, file_id, name, data):
        if file_id == victim and name == "chunks.jsonl":
            raise OSError(errno.EIO, "disk")
        return real(held, file_id, name, data)

    patch_inside(monkeypatch, "_rewrite_at", failing)
    report = run(named, namer=namer, fresh=True)  # b.md starts fresh, its relabel fails
    ids = set(entry_of(named, "b.md").chunk_ids)
    assert ids <= set(changes(named)["chunks_changed"])
    assert entries(report)["b.md"].labels == folder.RETRY
    patch_inside(monkeypatch, "_rewrite_at", real)
    run(named, namer=namer)  # the next run acts on it and restores the labels
    assert issuers_on(named, "b.md") == {(FULL,)}
    assert entry_of(named, "b.md").labels not in ("", folder.RETRY)
