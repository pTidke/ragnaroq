"""The folder's names pass: each document is named from its stored reading and the answer is cached per file."""

import errno
import json
import os
import stat

import pytest
from conftest import FakeNamer, reply
from test_folder import changes, chunks_of, count_reads, entries, master, run, small

from ragnaroq import Config, folder
from ragnaroq.config import NamesSettings
from ragnaroq.folder import STATE, FileEntry, Manifest
from ragnaroq.model import Document
from ragnaroq.semantic.model import DocumentMetadata
from ragnaroq.semantic.places import places
from ragnaroq.semantic.stage import Cached, ReaderTimeout

FILES = {
    "contract.md": "Services Agreement\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n",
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
    chunks_before = (root / STATE / "chunks.jsonl").read_bytes()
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
    # chunks: ids, text, embedding_text and the bytes of chunks.jsonl never change because of names
    assert (root / STATE / "chunks.jsonl").read_bytes() == chunks_before
    assert {tuple(c["metadata"]["issuer"]) for c in chunks_of(root)} == {("",)}
    assert [e.chunk_ids for e in report.manifest.files] == [e.chunk_ids for e in before.manifest.files]
    assert changes(root)["chunks_changed"] == [] and changes(root)["changed"] == []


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
    real = folder._rewrite_at

    def failing(held, file_id, name, data):
        if file_id == folder.file_id("contract.md") and name == "names.json":
            raise OSError(28, "No space left on device")
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", failing)
    namer = FakeNamer(EVERY)
    report = run(root, namer=namer)
    assert (
        "the names of contract.md could not be written (No space left on device); they are tried again next run"
        in report.notes
    )
    assert entries(report)["contract.md"].names == folder.RETRY  # stamped before names.json failed (R20)
    assert entry_of(root, "contract.md").names == folder.RETRY
    assert all(entries(report)[path].names for path in FILES if path != "contract.md")
    monkeypatch.setattr(folder, "_rewrite_at", real)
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
    held = folder._State(fds[0], fds[0], fds[1], fds[2])
    try:
        os.symlink(outside, state / "tmp" / "abc.names.json.part")  # a planted part is never followed
        with pytest.raises(OSError):
            folder._rewrite_at(held, "abc", "names.json", b"new")
        assert outside.read_bytes() == b"outside" and (state / "files/abc/names.json").read_bytes() == b"old"
        os.unlink(state / "tmp" / "abc.names.json.part")
        folder._rewrite_at(held, "abc", "names.json", b"new")
        target = state / "files" / "abc" / "names.json"
        assert target.read_bytes() == b"new" and stat.S_IMODE(target.stat().st_mode) == 0o600
        assert list((state / "tmp").iterdir()) == []  # the part was moved, not copied
        with pytest.raises(OSError):  # no folder for that file: nothing is made
            folder._rewrite_at(held, "missing", "names.json", b"new")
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


def test_keep_names_cache_copies_the_cache_and_ignores_what_is_not_one(tmp_path):
    state = tmp_path / ".ragnaroq"
    (state / "files" / "abc").mkdir(parents=True)
    (state / "tmp").mkdir()
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = folder._State(fds[0], fds[0], fds[1], fds[2])
    out = tmp_path / "out"
    out.mkdir()
    try:
        folder._keep_names_cache(held, "abc", out)  # no names.json: nothing
        folder._keep_names_cache(held, "zzz", out)  # no folder: nothing
        assert list(out.iterdir()) == []
        (state / "files" / "abc" / "names.json").write_bytes(b"cached bytes")
        folder._keep_names_cache(held, "abc", out)
        assert (out / "names.json").read_bytes() == b"cached bytes"
        (out / "names.json").unlink()
        (state / "files" / "abc" / "names.json").unlink()
        os.symlink(tmp_path / "elsewhere", state / "files" / "abc" / "names.json")
        folder._keep_names_cache(held, "abc", out)  # a link is not followed
        assert list(out.iterdir()) == []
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


def test_index_takes_a_namer_and_a_context_carries_it():
    import inspect

    assert "namer" in inspect.signature(folder.index).parameters
    assert inspect.signature(folder.index).parameters["namer"].default is None
    assert "namer" in {f.name for f in folder._Context.__dataclass_fields__.values()}
    assert list(inspect.signature(folder._name_files).parameters) == [
        "held", "entries", "outputs", "chosen", "namer", "config", "notes"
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
    real, written = folder._rewrite_at, []

    def record(held, file_id, name, data):
        written.append((file_id, name, data))
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", record)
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
    real, victim = folder._rewrite_at, folder.file_id("contract.md")

    def interrupting(held, file_id, name, data):
        if file_id == victim and name == "entry.json" and json.loads(data)["names"] != folder.RETRY:
            raise Stop
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", interrupting)
    with pytest.raises(Stop):
        run(root, namer=FakeNamer(EVERY))
    monkeypatch.setattr(folder, "_rewrite_at", real)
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
    assert [name for name, _ in mine] == ["entry.json", "names.json", "metadata.json", "entry.json"]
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
    opened, real = [], folder._read_at

    def counting(name, *args, **kwargs):
        opened.append(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(folder, "_read_at", counting)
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
    held = folder._State(fds[0], fds[0], fds[1], fds[2])
    try:

        def failing(*args, **kwargs):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(folder.os, "replace", failing)
        with pytest.raises(OSError):
            folder._rewrite_at(held, "abc", "names.json", b"new")
        assert list((state / "tmp").iterdir()) == []  # no part left behind
        assert (state / "files/abc/names.json").read_bytes() == b"old"
    finally:
        for fd in fds:
            os.close(fd)


def test_keep_names_cache_honours_its_limit(tmp_path, monkeypatch):
    state = tmp_path / ".ragnaroq"
    (state / "files" / "abc").mkdir(parents=True)
    (state / "tmp").mkdir()
    flags = os.O_RDONLY | os.O_DIRECTORY
    fds = [os.open(state, flags)]
    fds += [os.open(name, flags, dir_fd=fds[0]) for name in ("files", "tmp")]
    held = folder._State(fds[0], fds[0], fds[1], fds[2])
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(folder, "NAMES_LIMIT", 10)
    try:
        (state / "files" / "abc" / "names.json").write_bytes(b"x" * 11)
        folder._keep_names_cache(held, "abc", out)
        assert list(out.iterdir()) == []  # one byte over: not a names.json
        (state / "files" / "abc" / "names.json").write_bytes(b"x" * 10)
        folder._keep_names_cache(held, "abc", out)
        assert (out / "names.json").read_bytes() == b"x" * 10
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
    real, count = folder.reader_identity, []

    def counting(reader):
        count.append(1)
        return real(reader)

    monkeypatch.setattr(folder, "reader_identity", counting)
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
    real, victim = folder._rewrite_at, folder.file_id("contract.md")

    def failing(held, file_id, name, data):
        if file_id == victim and name == "names.json":
            raise OSError(errno.EIO, "disk")
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", failing)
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
    real = folder._load_outputs

    def loading(held, entry):
        return None if entry.path == "notice.md" else real(held, entry)

    monkeypatch.setattr(folder, "_load_outputs", loading)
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
    real, victim = folder._rewrite_at, folder.file_id("contract.md")

    def failing(held, file_id, name, data):
        if file_id == victim and name == "names.json":
            raise OSError(errno.EIO, "disk")
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", failing)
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
