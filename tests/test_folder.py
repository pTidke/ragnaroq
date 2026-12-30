"""`ragnaroq index`: the folder, the manifest and incremental runs."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest
from folder_parts import inside, patch_inside
from test_chunks import assert_flat

from ragnaroq import Config, folder, isolation, readers
from ragnaroq.cli import main
from ragnaroq.folder import STATE, FolderError, Manifest, file_id
from ragnaroq.model import SCHEMA_VERSION

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

DEMO = Path(__file__).parents[1] / "references" / "demo"


@pytest.fixture
def demo(tmp_path):
    target = tmp_path / "demo"
    shutil.copytree(DEMO, target)
    return target


def run(root, config=None, **kwargs):
    kwargs.setdefault("engines", [])
    return folder.index(root, config or Config(), **kwargs)


def entries(report):
    return {entry.path: entry for entry in report.manifest.files}


def snapshot(root):
    """Every file under root outside .ragnaroq, with its bytes' hash."""
    found = {}
    for path in sorted(root.rglob("*")):
        if STATE in path.relative_to(root).parts or path.is_symlink() or not path.is_file():
            continue
        found[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def state_files(root):
    return sorted(str(p.relative_to(root / STATE)) for p in (root / STATE).rglob("*"))


def small(root, **files):
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf8")


def chunks_of(root):
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return [json.loads(line) for line in lines]


# ---------------------------------------------------------------- the plan's tests


def test_index_writes_the_folder_layout(demo):
    before = snapshot(demo)
    report = run(demo)
    state = demo / STATE
    for name in ("manifest.json", "changes.json", "chunks.jsonl"):
        assert (state / name).is_file()
    ok = [e for e in report.manifest.files if e.status in ("ok", "review")]
    assert {e.path for e in ok} >= {"guide.docx", "rates.xlsx", "deck.pptx", "notice.html", "readme.md"}
    for entry in ok:
        folder_ = state / "files" / entry.file_id
        for name in ("document.json", "document.md", "chunks.jsonl", "images"):
            assert (folder_ / name).exists(), (entry.path, name)
        assert (folder_ / "images").is_dir()
    assert entry.file_id == file_id(entry.path)
    stored = Manifest.model_validate_json((state / "manifest.json").read_text())
    assert stored == report.manifest and stored.schema_version == "0.4.2"
    assert snapshot(demo) == before  # the originals are byte-identical, and nothing else is new
    assert sorted(p.name for p in demo.iterdir() if p.name != STATE) == sorted(before)


def test_a_second_run_reads_nothing_and_reports_no_changes(demo, monkeypatch):
    first = run(demo)
    manifest = (demo / STATE / "manifest.json").read_text()

    def refuse(*args, **kwargs):
        raise AssertionError("a file was read again")

    monkeypatch.setattr(readers, "read_bytes", refuse)
    monkeypatch.setattr(isolation, "read_file", refuse)
    patch_inside(monkeypatch, "convert", refuse)
    second = run(demo)
    assert changes(demo) == {
        "added": [],
        "changed": [],
        "removed": [],
        "chunks_added": [],
        "chunks_changed": [],
        "chunks_removed": [],
        "reset": False,
    }
    assert second.manifest == first.manifest
    assert (demo / STATE / "manifest.json").read_text() == manifest


def test_an_edited_file_is_read_again_and_its_chunks_replaced(demo):
    first = run(demo)
    old = entries(first)["readme.md"]
    (demo / "readme.md").write_text("# Changed\n\nA brand new paragraph about the rate.\n", encoding="utf8")
    second = run(demo)
    new = entries(second)["readme.md"]
    assert new.sha256 != old.sha256 and new.file_id == old.file_id
    changes = second.changes
    assert changes.changed == [old.file_id] and not changes.added and not changes.removed
    assert set(changes.chunks_removed) == set(old.chunk_ids) and set(changes.chunks_added) == set(
        new.chunk_ids
    )
    assert not set(old.chunk_ids) & {c["id"] for c in chunks_of(demo)}
    others = [e for p, e in entries(first).items() if p != "readme.md" and e.status != "skipped"]
    assert all(entries(second)[e.path] == e for e in others)


def test_a_deleted_file_is_removed_with_its_chunks(demo):
    first = run(demo)
    gone = entries(first)["rates.csv"]
    assert gone.chunk_ids
    (demo / "rates.csv").unlink()
    second = run(demo)
    assert second.changes.removed == [gone.file_id] and second.changes.chunks_removed == sorted(
        gone.chunk_ids
    )
    assert "rates.csv" not in entries(second)
    assert not (demo / STATE / "files" / gone.file_id).exists()
    assert not set(gone.chunk_ids) & {c["id"] for c in chunks_of(demo)}


def test_a_renamed_file_removes_old_chunks_and_adds_new(demo):
    first = run(demo)
    old = entries(first)["rates.csv"]
    (demo / "sub").mkdir()
    (demo / "rates.csv").rename(demo / "sub" / "rates-2026.csv")
    second = run(demo)
    new = entries(second)["sub/rates-2026.csv"]
    assert second.changes.removed == [old.file_id] and second.changes.added == [new.file_id]
    assert new.sha256 == old.sha256 and new.file_id != old.file_id
    assert set(second.changes.chunks_removed) == set(old.chunk_ids)
    assert set(second.changes.chunks_added) == set(new.chunk_ids) and not set(old.chunk_ids) & set(
        new.chunk_ids
    )
    assert not (demo / STATE / "files" / old.file_id).exists()
    now = {c["id"] for c in chunks_of(demo)}
    assert set(new.chunk_ids) <= now and not set(old.chunk_ids) & now


def bombs(root):
    data = (DEMO / "guide.docx").read_bytes()
    (root / "truncated.docx").write_bytes(data[: len(data) // 2])
    names = {"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<workbook/>"}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in names.items():
            archive.writestr(name, body)
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * 3_000_000)
    (root / "bomb.xlsx").write_bytes(buffer.getvalue())
    many = io.BytesIO()
    with zipfile.ZipFile(many, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("xl/workbook.xml", b"<workbook/>")
        for number in range(10_100):
            archive.writestr(f"xl/x{number}", b"")
    (root / "many.xlsx").write_bytes(many.getvalue())


def test_one_bad_file_fails_alone(demo, capsys):
    (demo / "bomb.xml").unlink()
    bombs(demo)
    config = replace(Config(), max_unzipped_bytes=1_000_000)
    report = run(demo, config)
    found = entries(report)
    for name in ("truncated.docx", "bomb.xlsx", "many.xlsx"):
        entry = found[name]
        assert entry.status == "failed" and entry.error and entry.rule and not entry.chunk_ids, name
        document = json.loads((demo / STATE / "files" / entry.file_id / "document.json").read_text())
        assert [f["severity"] for f in document["flags"]] == ["blocking"]
        assert document["flags"][0]["rule"] == entry.rule
        assert (demo / STATE / "files" / entry.file_id / "chunks.jsonl").read_text() == ""
    assert found["bomb.xlsx"].rule == "file.zip-limits" and found["many.xlsx"].rule == "file.zip-limits"
    fine = [
        e for e in report.manifest.files if e.path in ("guide.docx", "rates.xlsx", "readme.md", "notice.xml")
    ]
    assert len(fine) == 4 and all(e.status in ("ok", "review") and e.chunk_ids for e in fine)
    assert report.failed == 3
    assert main(["index", str(demo), "--ocr", "none"]) == 1
    capsys.readouterr()


def test_unsupported_hidden_and_escaping_files_are_listed_as_skipped(demo):
    (demo / "notes.txt").write_text("plain notes", encoding="utf8")
    (demo / ".secret.json").write_text('{"k": 1}', encoding="utf8")
    (demo / ".hidden").mkdir()
    (demo / ".hidden" / "inside.json").write_text("{}", encoding="utf8")
    (demo / "link").symlink_to("/etc/passwd")
    (demo / "empty.json").write_bytes(b"")
    report = run(demo)
    found = entries(report)
    assert found["notes.txt"].skipped == "unsupported" and found["notes.txt"].status == "skipped"
    assert found[".secret.json"].skipped == "hidden"
    assert found[".hidden"].skipped == "hidden" and ".hidden/inside.json" not in found
    assert found["link"].skipped == "outside the folder"
    assert found["empty.json"].skipped == "empty"
    assert not any(path.startswith(STATE) for path in found)
    small_limit = run(demo, replace(Config(), max_bytes=100))
    assert entries(small_limit)["deck.pptx"].skipped == "over the size limit"
    assert not (demo / STATE / "files" / file_id("link")).exists()


def test_combined_chunks_hold_every_file_and_pass_the_vector_database_rules(demo):
    report = run(demo)
    chunks = chunks_of(demo)
    assert chunks
    for chunk in chunks:
        assert_flat(chunk)
    assert len({c["id"] for c in chunks}) == len(chunks)
    paths = [c["metadata"]["path"] for c in chunks]
    assert paths == sorted(paths)
    expected = [i for e in report.manifest.files for i in e.chunk_ids]
    assert [c["id"] for c in chunks] == expected
    for entry in report.manifest.files:
        if entry.chunk_ids:
            lines = (demo / STATE / "files" / entry.file_id / "chunks.jsonl").read_text().splitlines()
            assert [json.loads(line)["id"] for line in lines] == entry.chunk_ids
            assert {c["metadata"]["file_id"] for c in chunks if c["metadata"]["path"] == entry.path} == {
                entry.file_id
            }


def test_the_combined_chunks_load_into_qdrant_twice_without_duplicates(demo):
    """Loading twice replaces; checked on a real store when it is installed (skipped alone without it)."""
    qdrant = pytest.importorskip("qdrant_client", reason="no qdrant")
    from qdrant_client.models import Distance, PointStruct, VectorParams

    run(demo)
    chunks = chunks_of(demo)
    client = qdrant.QdrantClient(":memory:")
    client.create_collection("c", vectors_config=VectorParams(size=3, distance=Distance.COSINE))
    points = [
        PointStruct(id=c["id"], vector=[1.0, 0.0, 1.0], payload={"text": c["text"], **c["metadata"]})
        for c in chunks
    ]
    client.upsert("c", points)
    client.upsert("c", points)
    assert client.count("c").count == len(chunks)


def test_the_vector_database_follows_changes_json_exactly(demo):
    """Keep a dict as the database: apply changes.json each run and it ends equal to chunks.jsonl."""
    database = {}

    def apply():
        changes = json.loads((demo / STATE / "changes.json").read_text())
        wanted = {c["id"]: c for c in chunks_of(demo)}
        for chunk_id in changes["chunks_removed"]:
            del database[chunk_id]
        for chunk_id in changes["chunks_added"]:
            database[chunk_id] = wanted[chunk_id]
        assert set(database) == set(wanted)

    run(demo)
    apply()
    (demo / "readme.md").write_text("# New\n\nText.\n", encoding="utf8")
    (demo / "rates.csv").rename(demo / "taxes.csv")
    (demo / "deck.pptx").unlink()
    run(demo)
    apply()


def test_index_command_exit_codes(tmp_path, capsys):
    ok = tmp_path / "ok"
    ok.mkdir()
    shutil.copy(DEMO / "notice.xml", ok)
    assert main(["index", str(ok), "--ocr", "none"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["files"]["ok"] == 1 and out["changes"]["added"] == 1
    review = tmp_path / "review"
    review.mkdir()
    shutil.copy(DEMO / "rates.csv", review)
    assert main(["index", str(review), "--ocr", "none"]) == 2
    failing = tmp_path / "failing"
    failing.mkdir()
    shutil.copy(DEMO / "rates.csv", failing)
    shutil.copy(DEMO / "bomb.xml", failing)
    assert main(["index", str(failing), "--ocr", "none"]) == 1
    assert main(["index", str(tmp_path / "nowhere"), "--ocr", "none"]) == 1
    capsys.readouterr()


def test_a_failed_file_has_no_metadata_json_of_its_own(demo):
    report = run(demo)
    bomb = entries(report)["bomb.xml"]
    assert bomb.status == "failed"
    own = demo / STATE / "files" / bomb.file_id
    assert (own / "document.json").exists() and not (own / "metadata.json").exists()
    master = json.loads((demo / STATE / "metadata.json").read_text(encoding="utf8"))
    assert "bomb.xml" not in json.dumps(master["documents"])
    ok = entries(report)["notice.xml"]
    assert (demo / STATE / "files" / ok.file_id / "metadata.json").exists()


def test_a_file_that_goes_from_ok_to_failed_loses_its_metadata_json(tmp_path):
    root = tmp_path / "f"
    root.mkdir()
    (root / "a.json").write_text('{"a": 1}', encoding="utf8")
    first = entries(run(root))["a.json"]
    own = root / STATE / "files" / first.file_id
    assert first.status == "ok" and (own / "metadata.json").exists()
    (root / "a.json").write_bytes(b'{"a": ' + b"[" * 100_000)  # not valid, so the file fails
    second = entries(run(root))["a.json"]
    assert second.status == "failed" and second.file_id == first.file_id
    assert not (own / "metadata.json").exists()


def test_a_failed_file_stays_without_metadata_json_when_rechunked(demo):
    run(demo)
    bomb = entries(run(demo, replace(Config(), chunk_chars=600)))[
        "bomb.xml"
    ]  # re-chunks from the stored output
    assert bomb.status == "failed"
    assert not (demo / STATE / "files" / bomb.file_id / "metadata.json").exists()


# ---------------------------------------------------------------- R21


def test_a_second_run_at_the_same_time_fails_clearly(demo, capsys):
    run(demo)
    import fcntl

    handle = os.open(demo / STATE / "lock", os.O_RDWR)
    fcntl.flock(handle, fcntl.LOCK_EX)
    try:
        with pytest.raises(FolderError, match="already running"):
            run(demo)
        assert main(["index", str(demo), "--ocr", "none"]) == 1
        assert "already running" in capsys.readouterr().err
    finally:
        os.close(handle)
    run(demo)  # the lock is free again


def test_a_fifo_is_never_opened(tmp_path):
    root = tmp_path / "f"
    root.mkdir()
    small(root, **{"a.json": '{"a": 1}'})
    os.mkfifo(root / "pipe.csv")
    os.symlink("pipe.csv", root / "alias.csv")
    done = []
    thread = threading.Thread(target=lambda: done.append(run(root)), daemon=True)
    thread.start()
    thread.join(60)
    assert done, "the run blocked on a fifo"
    found = entries(done[0])
    assert found["pipe.csv"].skipped == "not a regular file"
    assert found["alias.csv"].skipped == "not a regular file"
    assert found["a.json"].status in ("ok", "review")


def test_a_symbolic_link_to_a_folder_is_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    small(outside, **{"secret.json": '{"s": 1}'})
    root = tmp_path / "f"
    root.mkdir()
    (root / "inner").mkdir()
    small(root / "inner", **{"x.json": '{"x": 1}'})
    (root / "elsewhere").symlink_to(outside, target_is_directory=True)
    (root / "alias").symlink_to(root / "inner", target_is_directory=True)
    (root / "up").symlink_to(tmp_path, target_is_directory=True)  # its own parent
    (root / "inner" / "self").symlink_to(root, target_is_directory=True)  # and a loop
    report = run(root)
    found = entries(report)
    for name in ("elsewhere", "alias", "up", "inner/self"):
        assert found[name].skipped == "symbolic link to a folder", name
    assert [p for p, e in found.items() if e.status != "skipped"] == ["inner/x.json"]
    assert snapshot(outside) == {"secret.json": snapshot(outside)["secret.json"]}
    assert not (outside / STATE).exists() and not (tmp_path / STATE).exists()


def test_a_symbolic_link_to_a_file_inside_is_read_under_its_own_path(tmp_path):
    root = tmp_path / "f"
    root.mkdir()
    small(root, **{"real.json": '{"a": 1}'})
    (root / "alias.json").symlink_to("real.json")
    found = entries(run(root))
    assert found["alias.json"].status in ("ok", "review") and found["real.json"].status in ("ok", "review")
    assert found["alias.json"].file_id != found["real.json"].file_id
    assert found["alias.json"].sha256 == found["real.json"].sha256


def test_a_path_that_is_not_utf8_is_skipped_and_named_safely(tmp_path):
    root = tmp_path / "f"
    root.mkdir()
    small(root, **{"a.json": '{"a": 1}'})
    try:
        fd = os.open(os.fsencode(root) + b"/bad\xff.json", os.O_CREAT | os.O_WRONLY)
        os.close(fd)
        os.mkdir(os.fsencode(root) + b"/dir\xfe")
        fd = os.open(os.fsencode(root) + b"/dir\xfe/x.json", os.O_CREAT | os.O_WRONLY)
        os.close(fd)
    except OSError:
        pytest.skip("this filesystem does not allow such names")
    report = run(root)
    found = entries(report)
    assert found["bad\\xff.json"].skipped == "unreadable name"
    assert found["dir\\xfe"].skipped == "unreadable name" and len(found) == 3
    text = (root / STATE / "manifest.json").read_bytes().decode("utf-8")  # valid UTF-8, strictly
    assert "bad\\\\xff.json" in text
    assert found["a.json"].status in ("ok", "review")


def test_a_file_named_as_another_is_shown_is_read_only_once(tmp_path, monkeypatch):
    """A name that is not UTF-8 is shown with a backslash, and a file can have just that name."""
    root = tmp_path / "f"
    root.mkdir()
    small(root, **{"bad\\xff.json": '{"a": 1}'})
    try:
        os.close(os.open(os.fsencode(root) + b"/bad\xff.json", os.O_CREAT | os.O_WRONLY))
    except OSError:
        pytest.skip("this filesystem does not allow such names")
    was, name = run(root).manifest, "bad\\xff.json"
    assert sorted((e.path, e.status) for e in was.files) == [(name, "ok"), (name, "skipped")]
    reads = count_reads(monkeypatch)
    assert run(root).manifest == was and reads.paths == []


def test_an_interrupted_run_leaves_the_last_manifest_and_the_next_run_recovers(demo):
    first = run(demo)
    manifest = (demo / STATE / "manifest.json").read_bytes()
    chunks = (demo / STATE / "chunks.jsonl").read_bytes()
    (demo / "readme.md").write_text("# One\n\nEdited once.\n", encoding="utf8")
    (demo / "rates.csv").write_text("a,b\n1,2\n", encoding="utf8")
    seen = []

    def stop(path, status):
        seen.append(path)
        if path == "rates.csv":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(demo, progress=stop)
    assert (demo / STATE / "manifest.json").read_bytes() == manifest  # never half-written
    assert (demo / STATE / "chunks.jsonl").read_bytes() == chunks
    assert not list((demo / STATE).glob("*.part"))
    second = run(demo)
    # The interrupted run changed nothing the manifest knows: the changes are against the first run.
    assert set(second.changes.changed) == {
        entries(first)["readme.md"].file_id,
        entries(first)["rates.csv"].file_id,
    }
    clean = demo.parent / "clean"
    shutil.copytree(demo, clean, ignore=shutil.ignore_patterns(STATE))
    run(clean)
    assert (demo / STATE / "chunks.jsonl").read_text() == (clean / STATE / "chunks.jsonl").read_text()
    assert not (demo / STATE / "tmp").exists()


def test_a_run_killed_after_installing_a_file_reads_it_again_if_it_changes_back(demo):
    run(demo)
    original = (demo / "readme.md").read_bytes()
    (demo / "readme.md").write_text("# Edited\n\nSomething else.\n", encoding="utf8")

    def stop(path, status):
        if path == "readme.md":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(demo, progress=stop)  # readme's new output is installed; the manifest is still the old one
    (demo / "readme.md").write_bytes(original)
    after = run(demo)
    entry = entries(after)["readme.md"]
    document = json.loads((demo / STATE / "files" / entry.file_id / "document.json").read_text())
    assert document["source"]["sha256"] == hashlib.sha256(original).hexdigest()


# The worker is a new interpreter: a `sitecustomize` on its path makes one reader misbehave.
SITE = """
import os, time
import ragnaroq.readers.csv_reader as csv_reader

_read = csv_reader.read


def read(data, name, config, *args, **kwargs):
    if b"SLOW" in data:
        time.sleep(60)
    if b"CRASH" in data:
        os._exit(7)
    if b"HUNGRY" in data:
        keep = bytearray(1_500_000_000)
    return _read(data, name, config, *args, **kwargs)


csv_reader.read = read
"""


@pytest.fixture
def misbehaving(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(SITE)
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join([str(site), *filter(None, [os.environ.get("PYTHONPATH")])])
    )


def mixed(tmp_path, *names):
    root = tmp_path / "m"
    root.mkdir()
    every = {
        "a.json": '{"a": 1}',
        "slow.csv": "SLOW,1\n",
        "crash.csv": "CRASH,1\n",
        "hungry.csv": "HUNGRY,1\n",
        "z.json": '{"z": 2}',
        "ok.csv": "x,y\n1,2\n",
    }
    small(root, **{name: every[name] for name in names})
    return root


def test_a_file_that_takes_too_long_fails_alone(tmp_path, misbehaving):
    root = mixed(tmp_path, "a.json", "slow.csv", "z.json", "ok.csv")
    report = run(root, replace(Config(), file_timeout_seconds=6))  # the sleep is 60: no load can fool it
    found = entries(report)
    assert found["slow.csv"].status == "failed" and found["slow.csv"].rule == "file.timeout"
    assert "6 seconds" in found["slow.csv"].error and found["slow.csv"].attempts == 1
    for name in ("a.json", "z.json", "ok.csv"):  # before and after it, with a new worker
        assert found[name].status in ("ok", "review") and found[name].chunk_ids, name
    assert report.failed == 1


def test_a_file_that_needs_too_much_memory_or_crashes_the_reader_fails_alone(tmp_path, misbehaving):
    root = mixed(tmp_path, "a.json", "crash.csv", "hungry.csv", "z.json", "ok.csv")
    found = entries(run(root, replace(Config(), page_memory_mb=700, file_timeout_seconds=30)))
    crash = found["crash.csv"]
    assert crash.rule == "file.crashed" and "exited with code 7" in crash.error
    assert "reader for csv files" in crash.error and "PDF" not in crash.error
    assert found["hungry.csv"].rule == "file.memory"
    assert all(found[n].status in ("ok", "review") for n in ("a.json", "z.json", "ok.csv"))


def test_what_is_the_files_own_is_carried_over_and_a_timeout_is_tried_once_more(
    tmp_path, misbehaving, monkeypatch
):
    root = mixed(tmp_path, "a.json", "slow.csv", "crash.csv", "hungry.csv")
    shutil.copy(DEMO / "bomb.xml", root)
    config = replace(Config(), page_memory_mb=700, file_timeout_seconds=4)
    first = run(root, config)
    assert {n: e.rule for n, e in entries(first).items() if e.status == "failed"} == {
        "bomb.xml": entries(first)["bomb.xml"].rule,
        "slow.csv": "file.timeout",
        "crash.csv": "file.crashed",
        "hungry.csv": "file.memory",
    }
    calls = []
    real = isolation.read_file

    def spy(data, name, *args, **kwargs):
        calls.append(name)
        return real(data, name, *args, **kwargs)

    monkeypatch.setattr(isolation, "read_file", spy)
    second = run(root, config)
    assert calls == [
        "slow.csv"
    ]  # the timeout once more; the crash, the memory and the bomb are the file's own
    assert entries(second)["slow.csv"].attempts == 2
    calls.clear()
    third = run(root, config)
    assert calls == [] and entries(third) == entries(second)  # and now it is left alone
    (root / "slow.csv").write_text("SLOW,2\n")  # a change of the file starts again
    calls.clear()
    assert entries(run(root, config))["slow.csv"].attempts == 1 and calls == ["slow.csv"]
    calls.clear()
    run(root, config, fresh=True)
    assert sorted(calls) == ["a.json", "bomb.xml", "crash.csv", "hungry.csv", "slow.csv"], calls


def test_a_missing_library_fails_the_file_and_the_hint_is_printed_once(demo, monkeypatch, capsys):
    hint = "pip install 'ragnaroq[formats]'"

    def missing(data, name, config, **kwargs):
        raise readers.ReaderUnavailable(f"The docx reader needs docx: {hint}")

    monkeypatch.setattr(isolation, "read_file", missing)
    for number in range(3):
        (demo / f"more{number}.docx").write_bytes((DEMO / "guide.docx").read_bytes() + bytes(number + 1))
    report = run(demo)
    docx = [e for e in report.manifest.files if e.format == "docx"]
    assert len(docx) == 4 and all(e.status == "failed" and hint in e.error for e in docx)
    assert all(e.rule == "reader.unavailable" for e in docx)
    capsys.readouterr()
    assert main(["index", str(demo), "--ocr", "none"]) == 1
    assert capsys.readouterr().err.count(hint) == 1


def test_the_settings_decide_whether_a_file_is_read_again(demo):
    first = run(demo)
    assert run(demo, Config(), fresh=False).changes.changed == []
    again = run(demo, replace(Config(), max_cells=1_000))
    read = entries(again)
    assert read["rates.csv"].settings != entries(first)["rates.csv"].settings  # a format limit counts
    assert run(demo, replace(Config(), max_cells=1_000), fresh=True).changes.changed == []  # same output

    # The OCR engines count for a file that may hold images, and the timeout does not.
    class Engine:
        name = "fake"

        def version(self):
            return "1"

    other = run(demo, replace(Config(), max_cells=1_000), engines=[Engine()])
    assert entries(other)["rates.xlsx"].settings != read["rates.xlsx"].settings
    assert entries(other)["rates.csv"].settings == read["rates.csv"].settings
    same = run(demo, replace(Config(), max_cells=1_000, file_timeout_seconds=5), engines=[Engine()])
    assert entries(same)["rates.xlsx"].settings == entries(other)["rates.xlsx"].settings


def test_progress_is_called_once_for_every_file(demo):
    seen = []
    report = run(demo, progress=lambda path, status: seen.append((path, status)))
    assert sorted(seen) == sorted((e.path, e.status) for e in report.manifest.files)


def test_a_file_renamed_and_edited_in_one_run(demo):
    first = run(demo)
    old = entries(first)["readme.md"]
    (demo / "readme.md").rename(demo / "about.md")
    (demo / "about.md").write_text("# About\n\nCompletely new words.\n", encoding="utf8")
    second = run(demo)
    new = entries(second)["about.md"]
    assert second.changes.removed == [old.file_id] and second.changes.added == [new.file_id]
    assert set(second.changes.chunks_removed) == set(old.chunk_ids)
    assert set(second.changes.chunks_added) == set(new.chunk_ids)


def test_a_file_that_changes_while_it_is_read_is_not_indexed_torn(demo, monkeypatch):
    target = (demo / "rates.csv").stat()
    real = os.fstat
    state = {"calls": 0}

    def growing(fd):
        info = real(fd)
        if (info.st_dev, info.st_ino) == (target.st_dev, target.st_ino):
            state["calls"] += 1
            if state["calls"] % 2 == 0:  # the after-read stat: it grew since the first
                return os.stat_result((*info[:6], info.st_size + 1, *info[7:]))
        return info

    monkeypatch.setattr(os, "fstat", growing)
    report = run(demo)
    entry = entries(report)["rates.csv"]
    assert entry.status == "failed" and entry.rule == "file.changed" and entry.sha256 == ""
    # It could not be read last time: that is why it is read, whatever else is true of it. Also when it cannot be
    # read now either, with `--fresh`, and after its stored failure is gone.
    plain = folder.plan(demo, Config(), engines=[])
    fresh = folder.plan(demo, Config(), engines=[], fresh=True)
    shutil.rmtree(demo / STATE / "files" / entry.file_id)
    gone = folder.plan(demo, Config(), engines=[])
    for planned in (plain, fresh, gone):
        step = next(step for step in planned.steps if step.path == "rates.csv")
        assert (step.action, step.why) == ("read", folder.FAILED)
    monkeypatch.undo()
    assert entries(run(demo))["rates.csv"].status in ("ok", "review")  # tried again, and fine


# ---------------------------------------------------------------- a folder whose .ragnaroq was tampered with


def test_a_tampered_manifest_cannot_reach_outside_the_state_folder(demo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    run(demo)
    path = demo / STATE / "manifest.json"
    manifest = json.loads(path.read_text())
    real = manifest["files"][0]
    manifest["files"] += [
        {**real, "path": "../outside", "file_id": "../../outside", "status": "ok"},
        {**real, "path": "../../x", "file_id": file_id("../../x"), "status": "ok"},
        {**real, "path": "ghost.json", "file_id": "../outside", "status": "ok"},
        {**real, "path": "ghost2.json", "file_id": str(outside), "status": "ok"},
    ]
    path.write_text(json.dumps(manifest))
    report = run(demo)
    assert (outside / "keep.txt").read_text() == "keep" and list(outside.iterdir()) == [outside / "keep.txt"]
    assert len(report.notes) == 1 and "not sound" in report.notes[0]
    assert [p for p in entries(report) if p.startswith(("..", "ghost"))] == []
    # An entry that is sound (its id is its path's) but names a file that is not there is removed by id.
    manifest = json.loads(path.read_text())
    manifest["files"].append({**real, "path": "../../x", "file_id": file_id("../../x"), "status": "ok"})
    path.write_text(json.dumps(manifest))
    assert run(demo).changes.removed == [file_id("../../x")]
    assert list(outside.iterdir()) == [outside / "keep.txt"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[1, 2]",
        '{"schema_version": "9.9.9", "files": []}',
        '{"files": [{"nonsense": 1}]}',
        "\x00" * 100,
    ],
)
def test_a_manifest_that_cannot_be_read_is_treated_as_none(demo, text):
    first = run(demo)
    (demo / STATE / "manifest.json").write_text(text)
    report = run(demo)
    assert len(report.notes) == 1
    assert len(report.changes.added) == len([e for e in first.manifest.files if e.status != "skipped"])
    assert Manifest.model_validate_json((demo / STATE / "manifest.json").read_text())


def test_a_files_folder_replaced_by_a_symlink_is_not_read_through_or_written_through(demo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "chunks.jsonl").write_text(
        json.dumps({"id": "00000000-0000-0000-0000-000000000000", "text": "FORGED"}) + "\n"
    )
    (outside / "keep.txt").write_text("keep")
    first = run(demo)
    entry = entries(first)["readme.md"]
    target = demo / STATE / "files" / entry.file_id
    shutil.rmtree(target)
    target.symlink_to(outside, target_is_directory=True)
    second = run(demo)
    assert not target.is_symlink() and (target / "document.json").is_file()
    assert sorted(p.name for p in outside.iterdir()) == ["chunks.jsonl", "keep.txt"]
    assert "FORGED" not in (demo / STATE / "chunks.jsonl").read_text()
    assert entries(second)["readme.md"].chunk_ids == entry.chunk_ids
    # The same for a single file inside it.
    chunks = target / "chunks.jsonl"
    chunks.unlink()
    chunks.symlink_to(outside / "chunks.jsonl")
    run(demo)
    assert not chunks.is_symlink() and "FORGED" not in (demo / STATE / "chunks.jsonl").read_text()
    assert "FORGED" in (outside / "chunks.jsonl").read_text()  # never written


def test_a_state_folder_that_is_a_link_is_refused(demo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (demo / STATE).symlink_to(outside, target_is_directory=True)
    with pytest.raises(FolderError, match="not a folder"):
        run(demo)
    assert list(outside.iterdir()) == []
    (demo / STATE).unlink()
    (demo / STATE).write_text("a file")
    with pytest.raises(FolderError):
        run(demo)


def test_planted_links_inside_the_state_folder_are_replaced_not_followed(demo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    run(demo)
    for name in ("manifest.json", "chunks.jsonl", "changes.json"):
        (demo / STATE / name).unlink()
        (demo / STATE / name).symlink_to(outside / "target")
    shutil.rmtree(demo / STATE / "files")
    (demo / STATE / "files").symlink_to(outside, target_is_directory=True)
    (demo / STATE / "tmp").symlink_to(outside, target_is_directory=True)
    run(demo)
    assert list(outside.iterdir()) == []
    assert not (demo / STATE / "manifest.json").is_symlink() and not (demo / STATE / "files").is_symlink()


def test_the_originals_are_never_changed(demo):
    before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in demo.iterdir() if p.is_file()}
    run(demo)
    run(demo, fresh=True)
    (demo / "x.json").write_text("{}", encoding="utf8")
    run(demo)
    for path, (mtime, data) in before.items():
        assert path.read_bytes() == data and path.stat().st_mtime_ns == mtime


def locked(patched):
    """No folder of this name can be opened, wherever it is."""
    real = os.open

    def opening(path, *args, **kwargs):
        if path == "locked":
            raise PermissionError(13, "Permission denied", path)
        return real(path, *args, **kwargs)

    patched.setattr(os, "open", opening)


def test_folders_that_cannot_be_opened_are_skipped_and_named_with_their_whole_paths(demo, monkeypatch):
    """`os.fwalk` says only the last name of such a path."""
    for name in ("a/locked", "a/open", "b/c/locked/d", "locked", "z/locked"):
        (demo / name).mkdir(parents=True)
        (demo / name / "note.md").write_text("# Note\n\nWords.\n", encoding="utf8")
    locked(monkeypatch)
    found = entries(run(demo))
    left_out = sorted(path for path, entry in found.items() if entry.skipped == "unreadable folder")
    assert left_out == ["a/locked", "b/c/locked", "locked", "z/locked"]
    assert [path for path in found if path.endswith("note.md")] == ["a/open/note.md"]
    assert found["readme.md"].status in ("ok", "review")


# ---------------------------------------------------------------- fix round 1 (R29)

FLIPPER = """
import ctypes, os, sys, time
libc = ctypes.CDLL(None, use_errno=True)
here, exchange = (-2, libc.renameatx_np) if sys.platform == "darwin" else (-100, libc.renameat2)
a, b = os.fsencode(sys.argv[1]), os.fsencode(sys.argv[2])
end = time.time() + float(sys.argv[3])
while time.time() < end:
    if exchange(here, a, here, b, 2) != 0:
        raise OSError(ctypes.get_errno(), "the exchange")
"""


def outside_folder(tmp_path):
    victim = tmp_path / "outside"
    (victim / "Documents").mkdir(parents=True)
    (victim / "Documents" / "thesis.txt").write_text("years of work")
    (victim / "chunks.jsonl").write_text("not ours")
    return victim


def contents(victim):
    return sorted(
        (str(p.relative_to(victim)), p.read_bytes() if p.is_file() else b"") for p in victim.rglob("*")
    )


def swap_files(demo, victim):
    state = demo / STATE
    os.rename(state / "files", state / "files.moved")
    os.symlink(victim, state / "files")


def swap_state(demo, victim):
    os.rename(demo / STATE, demo / "moved-state")
    os.symlink(victim, demo / STATE)


@pytest.mark.parametrize("hook", ["_install", "_write_file", "_sweep", "after_manifest"])
@pytest.mark.parametrize("swap", [swap_files, swap_state])
def test_swapping_the_state_folders_for_links_at_a_write_point_reaches_nothing_outside(
    demo, tmp_path, monkeypatch, hook, swap
):
    victim = outside_folder(tmp_path)
    run(demo)
    (demo / "readme.md").write_text("# Edited\n\nSo it is installed.\n", encoding="utf8")
    (demo / "rates.csv").unlink()  # and something is swept
    before = contents(victim)
    after = hook == "after_manifest"  # the swap comes just after manifest.json is written
    real = getattr(inside, "_write_file" if after else hook)
    calls = []

    def swapping(*args, **kwargs):
        if after:
            done = real(*args, **kwargs)
            if args[1] == "manifest.json":
                calls.append(1)
                swap(demo, victim)
            return done
        if not calls:
            calls.append(1)
            swap(demo, victim)
        return real(*args, **kwargs)

    patch_inside(monkeypatch, "_write_file" if after else hook, swapping)
    run(demo)
    assert calls and contents(victim) == before


def test_a_thread_swapping_the_state_folders_all_the_time_reaches_nothing_outside(demo, tmp_path):
    victim = outside_folder(tmp_path)
    run(demo)
    before = contents(victim)
    stop = threading.Event()

    def flip():
        state = demo / STATE
        while not stop.is_set():
            try:
                os.rename(state / "files", state / "files.m")
                os.symlink(victim, state / "files")
                os.unlink(state / "files")
                os.rename(state / "files.m", state / "files")
            except OSError:
                pass

    thread = threading.Thread(target=flip, daemon=True)
    thread.start()
    try:
        for number in range(3):
            (demo / "readme.md").write_text(f"# Edit {number}\n\nWords {number}.\n", encoding="utf8")
            (demo / "gone.json").write_text('{"a": 1}', encoding="utf8")
            try:
                run(demo)
            except (OSError, FolderError):  # the flipper may break a run; it must not break out
                pass
            (demo / "gone.json").unlink()
    finally:
        stop.set()
        thread.join()
    assert contents(victim) == before


def test_a_folder_swapped_with_a_link_while_it_is_read_never_gets_outside_text_in(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "notes.md").write_text("# Secret\n\nSECRET-TOKEN-123 from outside\n", encoding="utf8")
    (root / "sub").mkdir()
    (root / "sub" / "notes.md").write_text("# Inside\n\nharmless words\n", encoding="utf8")
    (root / "sub.x").symlink_to(outside, target_is_directory=True)
    (root / "link.md").symlink_to("sub/notes.md")
    flipper = subprocess.Popen([sys.executable, "-c", FLIPPER, str(root / "sub"), str(root / "sub.x"), "40"])
    try:
        leaked = 0
        for _ in range(12):
            run(root, fresh=True)
            leaked += "SECRET-TOKEN" in (root / STATE / "chunks.jsonl").read_text(encoding="utf8")
    finally:
        flipper.kill()
    assert leaked == 0


def test_a_link_whose_path_changes_while_it_is_resolved_is_skipped_and_the_run_goes_on(tmp_path, monkeypatch):
    """On Python 3.12, realpath raises EINVAL when a name it saw as a link is a folder by the time it
    reads the link (the race above, met in CI). That error stopped the whole run."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "real.md").write_text("# Real\n\nwords\n", encoding="utf8")
    (root / "alias.md").symlink_to("real.md")
    real = os.path.realpath

    def racing(path, *args, **kwargs):
        if str(path).endswith("alias.md"):
            raise OSError(22, "Invalid argument", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", racing)
    report = run(root)
    monkeypatch.undo()
    found = entries(report)
    assert (found["alias.md"].status, found["alias.md"].skipped) == ("skipped", "unreadable")
    assert found["real.md"].status == "ok"


def test_a_link_that_is_swapped_for_a_file_outside_after_the_check_is_not_read(tmp_path, monkeypatch):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.md").write_text("# Secret\n\nSECRET-TOKEN-123\n", encoding="utf8")
    (root / "real.md").write_text("# Real\n\nwords\n", encoding="utf8")
    (root / "alias.md").symlink_to("real.md")
    real = os.path.realpath

    def swapped(path, *args, **kwargs):
        found = real(path, *args, **kwargs)
        if str(path).endswith("alias.md"):  # after the check, the target is replaced by a link outside
            (root / "real.md").unlink()
            (root / "real.md").symlink_to(outside / "secret.md")
        return found

    monkeypatch.setattr(os.path, "realpath", swapped)
    report = run(root)
    monkeypatch.undo()
    assert "SECRET-TOKEN" not in (root / STATE / "chunks.jsonl").read_text(encoding="utf8")
    assert entries(report)["alias.md"].status == "skipped" or entries(report)["alias.md"].chunk_ids == []


def test_an_image_path_swapped_for_a_link_is_not_followed(tmp_path):
    from ragnaroq.readers import _images

    root, outside = tmp_path / "root", tmp_path / "outside"
    (root / "pics").mkdir(parents=True)
    outside.mkdir()
    png = (DEMO / "logo.png").read_bytes()
    (outside / "a.png").write_bytes(png)
    (root / "pics" / "a.png").write_bytes(png)
    images = _images.Images((str(root), ()), Config())
    assert images.load("pics/a.png").data == png and images.load("pics/../pics/a.png").data == png
    assert images.load("../a.png").flag is not None or images.load("../a.png").data is None
    (root / "pics").rename(root / "pics.real")
    (root / "pics").symlink_to(outside, target_is_directory=True)
    again = _images.Images((str(root), ()), Config())
    assert again.load("pics/a.png").data is None  # a link is never followed
    (root / "pics").unlink()
    (root / "pics.real").rename(root / "pics")
    (root / "pics" / "a.png").unlink()
    (root / "pics" / "a.png").symlink_to(outside / "a.png")
    assert _images.Images((str(root), ()), Config()).load("pics/a.png").data is None


def one_line_pdf(root):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    root.mkdir()
    page = canvas.Canvas(str(root / "native.pdf"), pagesize=A4)
    page.setFont("Helvetica", 11)
    page.drawString(72, 730, "This notification shall come into force on the 1st day of April, 2026.")
    page.save()


def test_a_changed_file_that_keeps_its_chunk_ids_is_listed_in_chunks_changed(tmp_path):
    root = tmp_path / "pdfs"
    one_line_pdf(root)
    trusting = replace(Config(), policy=replace(Config().policy, accept_native_without_crosscheck=True))
    first = run(root, Config())
    before = {c["id"]: c["metadata"]["status"] for c in chunks_of(root)}
    second = run(root, trusting)
    old, new = entries(first)["native.pdf"], entries(second)["native.pdf"]
    assert old.chunk_ids == new.chunk_ids and old.chunk_ids
    changes = second.changes
    assert changes.changed == [new.file_id] and not changes.chunks_added and not changes.chunks_removed
    assert changes.chunks_changed == sorted(new.chunk_ids) and not changes.reset
    after = {c["id"]: c["metadata"]["status"] for c in chunks_of(root)}
    assert before != after and before.keys() == after.keys()  # the verdict moved, the ids did not


def test_a_store_that_follows_upserts_and_deletes_matches_chunks_even_when_ids_stay(tmp_path):
    root = tmp_path / "pdfs"
    one_line_pdf(root)
    trusting = replace(Config(), policy=replace(Config().policy, accept_native_without_crosscheck=True))
    store = {}
    for config in (Config(), trusting, Config()):
        run(root, config)
        changes = json.loads((root / STATE / "changes.json").read_text())
        wanted = {c["id"]: c for c in chunks_of(root)}
        for chunk_id in changes["chunks_removed"]:
            del store[chunk_id]
        for chunk_id in changes["chunks_added"] + changes["chunks_changed"]:
            store[chunk_id] = wanted[chunk_id]
        assert store == wanted


def test_the_parent_never_opens_a_zip(demo, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the parent opened a zip")

    first = run(demo)  # to know what is there
    bombs(demo)
    monkeypatch.setattr(zipfile, "ZipFile", refuse)
    (demo / "plain.zip").write_bytes(b"PK\x03\x04" + b"0" * 100)
    (demo / "named.docx").write_text("not a zip at all", encoding="utf8")
    report = run(demo, fresh=True)
    found = entries(report)
    assert found["plain.zip"].skipped == "unsupported"
    assert found["named.docx"].rule == "format.unknown"
    assert found["truncated.docx"].status == "failed" and found["many.xlsx"].rule == "file.zip-limits"
    assert found["guide.docx"].status in ("ok", "review") and entries(first)["guide.docx"].chunk_ids


def test_only_the_head_of_a_file_that_is_not_read_is_read(tmp_path, monkeypatch):
    root = tmp_path / "f"
    root.mkdir()
    (root / "big.bin").write_bytes(os.urandom(8_000_000))
    small(root, **{"a.json": '{"a": 1}'})
    amounts = []
    real = os.fdopen

    class Counting:
        def __init__(self, handle):
            self.handle = handle

        def read(self, *args):
            data = self.handle.read(*args)
            amounts.append(len(data))
            return data

        def __getattr__(self, name):
            return getattr(self.handle, name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.handle.close()

    monkeypatch.setattr(os, "fdopen", lambda *a, **k: Counting(real(*a, **k)))
    found = entries(run(root))
    assert found["big.bin"].skipped == "unsupported" and found["big.bin"].bytes == 8_000_000
    assert max(amounts) <= 64 * 1024


def test_the_state_folder_and_everything_in_it_is_private(demo):
    for path in demo.iterdir():
        path.chmod(0o600) if path.is_file() else None
    run(demo)
    state = demo / STATE
    assert state.stat().st_mode & 0o777 == 0o700
    for path in state.rglob("*"):
        mode = path.stat().st_mode & 0o777
        assert mode == (0o700 if path.is_dir() else 0o600), (path, oct(mode))
    # An existing .ragnaroq keeps its mode; what is made in it is private all the same.
    state.chmod(0o755)
    (demo / "readme.md").write_text("# New\n\nwords\n", encoding="utf8")
    run(demo)
    assert state.stat().st_mode & 0o777 == 0o755
    new = state / "files" / file_id("readme.md") / "document.json"
    assert new.stat().st_mode & 0o777 == 0o600
    assert (state / "manifest.json").stat().st_mode & 0o777 == 0o600


def test_progress_output_that_fails_never_stops_the_run(demo):
    def broken(path, status):
        raise BrokenPipeError(errno_pipe, "Broken pipe")

    errno_pipe = 32
    report = run(demo, progress=broken)
    assert len(report.manifest.files) >= 20 and (demo / STATE / "manifest.json").is_file()


def test_names_are_printed_without_control_characters(tmp_path, capsys):
    root = tmp_path / "f"
    root.mkdir()
    small(root, **{"a\x1b[31mred.json": '{"a": 1}', "b\x85c.json": '{"b": 1}', "d\x7f.json": "{}"})
    assert main(["index", str(root), "--ocr", "none"]) in (0, 2)
    err = capsys.readouterr().err
    assert "\x1b" not in err and "\x85" not in err and "\x7f" not in err
    assert "a\\x1b[31mred.json" in err and "b\\x85c.json" in err and "d\\x7f.json" in err


def test_a_link_to_a_hidden_or_internal_file_is_skipped(demo):
    run(demo)
    (demo / ".hid").mkdir()
    (demo / ".hid" / "x.json").write_text('{"x": 1}', encoding="utf8")
    (demo / "to-hidden.json").symlink_to(".hid/x.json")
    (demo / "to-state.json").symlink_to(".ragnaroq/changes.json")
    (demo / "sub").mkdir()
    (demo / "sub" / "to-dot.json").symlink_to("../.ragnaroq/manifest.json")
    found = entries(run(demo))
    for name in ("to-hidden.json", "to-state.json", "sub/to-dot.json"):
        assert found[name].skipped == "link to a hidden or internal file", name


def test_a_planted_lock_link_is_removed_and_the_lock_made(demo, tmp_path):
    run(demo)
    target = tmp_path / "target"
    target.write_text("keep")
    (demo / STATE / "lock").unlink()
    (demo / STATE / "lock").symlink_to(target)
    run(demo)
    assert target.read_text() == "keep" and (demo / STATE / "lock").is_file()
    assert not (demo / STATE / "lock").is_symlink()


def test_a_files_output_that_does_not_match_the_manifest_is_read_again(demo, tmp_path):
    first = run(demo)
    entry = entries(first)["rates.csv"]
    folder_ = demo / STATE / "files" / entry.file_id
    forged = json.dumps({"id": "00000000-0000-0000-0000-000000000000", "text": "FORGED"}) + "\n"
    with open(folder_ / "chunks.jsonl", "a") as handle:  # a chunk the manifest does not know
        handle.write(forged)
    second = run(demo)
    assert "FORGED" not in (demo / STATE / "chunks.jsonl").read_text()
    assert entries(second)["rates.csv"].chunk_ids == entry.chunk_ids and second.changes.changed == []
    outside = tmp_path / "other"
    outside.write_text("shared")
    (folder_ / "chunks.jsonl").unlink()
    os.link(outside, folder_ / "chunks.jsonl")  # a second name for it: not what this run wrote
    run(demo)
    assert outside.read_text() == "shared" and (folder_ / "chunks.jsonl").stat().st_nlink == 1


def test_fresh_reads_every_file_again(demo, monkeypatch):
    run(demo)
    calls = []
    real = isolation.read_file

    def spy(data, name, *args, **kwargs):
        calls.append(name)
        return real(data, name, *args, **kwargs)

    monkeypatch.setattr(isolation, "read_file", spy)
    run(demo)
    assert calls == []
    report = run(demo, fresh=True)
    assert {"guide.docx", "rates.xlsx", "deck.pptx", "notice.html", "readme.md"} <= set(calls)
    assert report.changes.changed == [] and report.changes.added == []


def test_nested_folders_are_listed_in_path_order(tmp_path):
    root = tmp_path / "f"
    for name in ("b", "a/b", "a", "Z", "a-b"):  # no "B": macOS takes it for "b"
        (root / name).mkdir(parents=True, exist_ok=True)
        small(root / name, **{"z.json": '{"z": 1}', "A.json": '{"a": 1}'})
    small(root, **{"top.json": '{"t": 1}'})
    report = run(root)
    paths = [e.path for e in report.manifest.files]
    assert paths == sorted(paths) and len(paths) == 11
    in_chunks = [c["metadata"]["path"] for c in chunks_of(root)]
    assert in_chunks == sorted(in_chunks)


def test_the_manifest_is_written_last_and_an_interrupted_run_leaves_the_old_one(demo, monkeypatch):
    run(demo)
    old = (demo / STATE / "manifest.json").read_bytes()
    (demo / "readme.md").write_text("# Edited\n\nSo that a run has something to do.\n", encoding="utf8")
    order = []
    real = inside._write_file

    def writing(held, name, write_to):
        order.append(name)
        if name == "manifest.json":
            raise KeyboardInterrupt
        return real(held, name, write_to)

    patch_inside(monkeypatch, "_write_file", writing)
    with pytest.raises(KeyboardInterrupt):
        run(demo)
    assert order == [
        "chunks.jsonl",
        "changes.json",
        "metadata.json",
        "chunking-plan.json",
        "chunking-plan.md",
        "manifest.json",
    ]
    assert (demo / STATE / "manifest.json").read_bytes() == old
    monkeypatch.undo()
    report = run(demo)  # the next run is judged against the last whole run
    assert [entries(report)["readme.md"].file_id] == report.changes.changed


def test_with_no_usable_manifest_the_chunks_of_the_folders_left_are_removed_and_it_is_a_reset(demo):
    first = run(demo)
    assert first.changes.reset  # the first run has no last manifest either
    gone = entries(first)["rates.csv"]
    (demo / STATE / "manifest.json").write_text("garbage")
    (demo / "rates.csv").unlink()
    second = run(demo)
    changes = second.changes
    assert changes.reset and set(gone.chunk_ids) <= set(changes.chunks_removed)
    assert set(changes.chunks_removed).isdisjoint({c["id"] for c in chunks_of(demo)})
    assert set(changes.chunks_added) == {c["id"] for c in chunks_of(demo)}
    assert not run(demo).changes.reset


def test_index_says_plainly_that_it_is_for_linux_and_macos(demo, monkeypatch):
    monkeypatch.setattr(os, "name", "nt")
    with pytest.raises(FolderError, match="Linux and macOS"):
        run(demo)


# ---------------------------------------------------------------- fix round 2 (R30)


def test_a_raised_limit_reads_a_file_again_that_failed_under_the_old_one(tmp_path, misbehaving, monkeypatch):
    root = mixed(tmp_path, "a.json", "slow.csv", "hungry.csv")
    calls = []
    real = isolation.read_file

    def spy(data, name, *args, **kwargs):
        calls.append(name)
        return real(data, name, *args, **kwargs)

    monkeypatch.setattr(isolation, "read_file", spy)
    tight = replace(Config(), file_timeout_seconds=2, page_memory_mb=700)
    for _ in range(2):  # a timeout is tried twice
        found = entries(run(root, tight))
    assert found["slow.csv"].attempts == 2 and found["slow.csv"].limit == 2
    assert found["hungry.csv"].rule == "file.memory" and found["hungry.csv"].limit == 700
    calls.clear()
    assert entries(run(root, tight))["slow.csv"].rule == "file.timeout" and calls == []  # carried over
    calls.clear()
    # A higher time limit reads the file again (and, here, it still times out under the new limit).
    found = entries(run(root, replace(tight, file_timeout_seconds=4)))
    assert calls == ["slow.csv"] and found["slow.csv"].limit == 4 and found["slow.csv"].attempts == 1
    assert "4 seconds" in found["slow.csv"].error
    calls.clear()
    # A higher memory limit reads the memory failure again; the same or a lower one does not.
    run(root, replace(tight, file_timeout_seconds=4, page_memory_mb=500))
    assert "hungry.csv" not in calls
    found = entries(run(root, replace(tight, file_timeout_seconds=4, page_memory_mb=3000)))
    assert "hungry.csv" in calls and found["hungry.csv"].status in ("ok", "review")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
def test_a_raised_limit_reads_a_file_again_whose_reader_the_system_killed(tmp_path, monkeypatch):
    """It may have been for memory: macOS ends a reader that has none left, before it can say so."""
    root = mixed(tmp_path, "a.json")
    config = replace(Config(), page_memory_mb=700)
    with monkeypatch.context() as patched:
        dies = "import json, os, sys; sys.path[:] = json.loads(sys.argv[1]); import ragnaroq.isolation as i; "
        dies += "i._read_file = lambda *a: os.kill(os.getpid(), 9); i._serve(i._answer_files)"
        patched.setattr(isolation, "_FILES_BOOTSTRAP", dies)
        for _ in range(2):  # it is tried twice
            [entry] = run(root, config).manifest.files
    assert (entry.rule, entry.attempts, entry.limit) == ("reader.killed", 2, 700)
    for limit in (700, 500):
        assert run(root, replace(config, page_memory_mb=limit)).manifest.files == [entry]
    manifest, beside = (
        root / STATE / name for name in ("manifest.json", f"files/{entry.file_id}/entry.json")
    )
    whole = json.loads(manifest.read_bytes())
    for limit, allowed, status in ((0, 701, "failed"), (700, 701, "ok")):  # 0.7.6 and older named no limit: 0
        whole["files"][0]["limit"] = limit
        manifest.write_text(json.dumps(whole), encoding="utf8")
        beside.write_text(json.dumps(whole["files"][0]), encoding="utf8")
        [entry] = run(root, replace(config, page_memory_mb=allowed)).manifest.files
        assert entry.status == status and (status == "ok" or (entry.limit, entry.attempts) == (0, 2))


def test_a_file_is_recorded_as_the_format_it_was_read_as_and_is_not_read_again(demo, monkeypatch):
    shutil.copy(DEMO / "guide.docx", demo / "really-a-docx.xlsx")
    first = run(demo)
    entry = entries(first)["really-a-docx.xlsx"]
    assert entry.status in ("ok", "review") and entry.format == "docx"
    assert entry.reader == readers.READER_VERSIONS["docx"] and "openpyxl" not in entry.reader
    document = json.loads((demo / STATE / "files" / entry.file_id / "document.json").read_text())
    assert document["source"]["format"] == "docx"

    def refuse(*args, **kwargs):
        raise AssertionError("read again")

    monkeypatch.setattr(isolation, "read_file", refuse)
    second = run(demo)
    assert second.changes.changed == [] and entries(second)["really-a-docx.xlsx"] == entry


def test_images_behind_links_inside_the_folder_load_and_links_out_do_not(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    (root / "assets").mkdir(parents=True)
    outside.mkdir()
    png = (DEMO / "diagram.png").read_bytes()
    (root / "assets" / "d.png").write_bytes(png)
    (outside / "o.png").write_bytes(png)
    (root / "pics").mkdir()
    (root / "pics" / "d.png").symlink_to("../assets/d.png")
    (root / "pics" / "out.png").symlink_to(outside / "o.png")
    (root / "alias").symlink_to("assets", target_is_directory=True)
    (root / "away").symlink_to(outside, target_is_directory=True)
    (root / "page.md").write_text(
        "# Page\n\n![a](pics/d.png)\n\n![b](alias/d.png)\n\n![c](assets/d.png)\n\n"
        "![d](pics/out.png)\n\n![e](away/o.png)\n",
        encoding="utf8",
    )
    report = run(root)
    entry = entries(report)["page.md"]
    document = json.loads((root / STATE / "files" / entry.file_id / "document.json").read_text())
    figures = [f for page in document["pages"] for f in page["figures"]]
    rules = {f["description"]: [x["rule"] for x in f["flags"]] for f in figures}
    for name in "abc":
        assert "image.outside-folder" not in rules[name] and "image.not-found" not in rules[name], name
    assert figures[0]["path"].startswith("images/") and figures[1]["path"] == figures[0]["path"]
    assert "image.outside-folder" in rules["d"] and "image.outside-folder" in rules["e"]


# --- final review I4: index takes convert's output options ---------------------------------------


def test_index_passes_convert_options_and_max_cells_to_the_run(tmp_path, monkeypatch):
    seen = {}

    def fake_index(root, config, **kwargs):
        seen["config"] = config
        raise folder.FolderError("stop here")

    monkeypatch.setattr(folder, "index", fake_index)
    options = [
        "--chunk-chars",
        "300",
        "--trust-native",
        "--same-letters",
        "--page-timeout",
        "30",
        "--page-memory-mb",
        "4096",
        "--max-cells",
        "5000",
        "--file-timeout",
        "9",
        "--keep-furniture",
    ]
    assert main(["index", str(tmp_path), "--ocr", "none", *options]) == 1
    config = seen["config"]
    assert (config.chunk_chars, config.page_timeout_seconds, config.page_memory_mb) == (300, 30, 4096)
    assert (config.max_cells, config.file_timeout_seconds) == (5000, 9)
    assert config.policy.accept_native_without_crosscheck and config.policy.same_letters
    assert not config.drop_furniture and Config().drop_furniture


# --- Task 16: the chunking key, re-chunking, the 0.3 upgrade and the folder's files ---------------

GENERATED = Path(__file__).parents[1] / "references" / "chunking" / "generated"
FIXTURE_0_3 = Path(__file__).parent / "fixtures" / "index_0_3"
GENERATED_SUBSET = {name: (GENERATED / name).read_text(encoding="utf8") for name in ("essay.md", "manual.md")}


class Reads:
    """What `_make` was asked to read."""

    def __init__(self):
        self.paths: list[str] = []

    def __call__(self) -> int:
        return len(self.paths)


def count_reads(monkeypatch) -> Reads:
    reads, real = Reads(), inside._make

    def counting(context, found, read, out, *args, **kwargs):
        reads.paths.append(found.path)
        return real(context, found, read, out, *args, **kwargs)

    patch_inside(monkeypatch, "_make", counting)
    return reads


def changes(root):
    """The lists of `changes.json` and its `reset`. test_following.py and test_moves.py are about what else is in
    it."""
    found = json.loads((root / STATE / "changes.json").read_text(encoding="utf8"))
    return {key: value for key, value in found.items() if key not in ("run", "before", "after", "moved")}


def master(root):
    return json.loads((root / STATE / "metadata.json").read_text(encoding="utf8"))


def file_folder(root, entry):
    return root / STATE / "files" / entry.file_id


def test_a_run_writes_the_master_metadata_and_the_plan(tmp_path):
    from ragnaroq.semantic.folder import FolderMetadata, PlanEntry

    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    (root / "notes.txt").write_text("not a supported file", encoding="utf8")
    (root / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
    report = run(root)
    state = root / STATE
    for name in ("metadata.json", "chunking-plan.json", "chunking-plan.md", "manifest.json"):
        assert (state / name).is_file(), name
    folder_metadata = FolderMetadata.model_validate_json((state / "metadata.json").read_text(encoding="utf8"))
    assert folder_metadata.schema_version == "0.4.2"
    found = entries(report)
    live = sorted(path for path, entry in found.items() if entry.status in ("ok", "review"))
    assert live == ["essay.md", "manual.md"]
    assert [d.path for d in folder_metadata.documents] == live
    # Failed and skipped files are in the catalogue only.
    assert [c.path for c in folder_metadata.catalogue] == sorted(found)
    by_path = {c.path: c for c in folder_metadata.catalogue}
    assert by_path["broken.pdf"].status == "failed" and by_path["notes.txt"].status == "skipped"
    assert by_path["essay.md"].kind and by_path["essay.md"].title and by_path["broken.pdf"].kind == ""
    assert "broken.pdf" not in {d.path for d in folder_metadata.documents}
    raw = json.loads((state / "chunking-plan.json").read_text(encoding="utf8"))
    plan = [PlanEntry.model_validate(item) for item in raw]
    assert [p.path for p in plan] == live  # one plan entry per ok/review file, in path order
    assert set(raw[0]) == {"path", "strategy", "chosen_by", "parameters", "reasons", "filters"}
    for item in plan:
        assert item.strategy == found[item.path].strategy and item.chosen_by == "rules"
    text = (state / "chunking-plan.md").read_text(encoding="utf8")
    assert "## essay.md" in text and "## manual.md" in text and "broken.pdf" not in text
    for strategy in {p.strategy for p in plan}:
        count = sum(p.strategy == strategy for p in plan)
        assert f"| {strategy} | {count} |" in text
    for path in live:
        own = json.loads((file_folder(root, found[path]) / "metadata.json").read_text(encoding="utf8"))
        assert own["path"] == path and own["chunking"]["strategy"] == found[path].strategy


def test_changing_chunk_chars_rechunks_without_reading_again(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    first = run(root)
    calls = count_reads(monkeypatch)

    def refuse(*args, **kwargs):
        raise AssertionError("a file was read again")

    monkeypatch.setattr(isolation, "read_file", refuse)
    patch_inside(monkeypatch, "convert", refuse)
    second = run(root, replace(Config(), chunk_chars=600))
    assert calls() == 0  # nothing read again
    moved = changes(root)
    assert moved["chunks_added"] and moved["chunks_removed"]  # new chunks replace the old ones
    assert sorted(moved["changed"]) == sorted(e.file_id for e in first.manifest.files)
    for path, entry in entries(second).items():
        before = entries(first)[path]
        assert entry.settings == before.settings and entry.chunking != before.chunking
        assert entry.chunk_ids != before.chunk_ids
        stored = chunks_of(root)
        assert {c["id"] for c in stored if c["metadata"]["path"] == path} == set(entry.chunk_ids)
        assert max(len(c["text"]) for c in stored if c["metadata"]["path"] == path) <= 650
    before_ids = {c for e in first.manifest.files for c in e.chunk_ids}
    after_ids = {c for e in second.manifest.files for c in e.chunk_ids}
    assert set(moved["chunks_removed"]) == before_ids - after_ids
    assert set(moved["chunks_added"]) == after_ids - before_ids
    # And back again: still no reading.
    run(root)
    assert calls() == 0 and changes(root)["chunks_added"]


def test_an_index_cut_by_chunking_rules_2_is_cut_again_with_its_markdown_cites_as_one_range(
    tmp_path, monkeypatch
):
    """Chunking rules 3 cite a Markdown chunk as one range of lines, where rules 2 gave `lines 1–1–lines 5–6`.
    An index cut by rules 2 is cut again from its stored documents, with no file read again: every file is
    changed, and every chunk keeps its id and is listed as changed, for its payload to be updated."""
    root = tmp_path / "root"
    root.mkdir()
    (root / "notes.md").write_text(
        "# Rates\n\nInterest applies to late payments.\n\nPay on time,\nby the due date.\n", encoding="utf8"
    )
    (root / "rates.csv").write_text("item,rate\nfood,5%\nfuel,18%\n", encoding="utf8")
    first = run(root)
    state = root / STATE
    # The index as rules 2 left it: each file's chunking key made with version "2", and the old cites.
    with monkeypatch.context() as patched:
        patch_inside(patched, "CHUNKING_VERSION", "2")
        old_key = inside._chunking_key(Config(), None)
    manifest = Manifest.model_validate_json((state / "manifest.json").read_bytes())
    for entry in manifest.files:
        entry.chunking = old_key
        (state / "files" / entry.file_id / "entry.json").write_text(entry.model_dump_json(), encoding="utf8")
    (state / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf8")
    for path in [state / "chunks.jsonl", *state.glob("files/*/chunks.jsonl")]:
        text = path.read_text(encoding="utf8")
        path.write_text(text.replace("notes.md, lines 1–6", "notes.md, lines 1–1–lines 5–6"), encoding="utf8")
    assert "lines 1–1–lines 5–6" in (state / "chunks.jsonl").read_text(encoding="utf8")
    calls, cuts, rechunk = count_reads(monkeypatch), [], inside._from_stored
    patch_inside(
        monkeypatch,
        "_from_stored",
        lambda *args, **kwargs: cuts.append(args[1].path) or rechunk(*args, **kwargs),
    )
    second = run(root)
    assert calls() == 0 and sorted(cuts) == ["notes.md", "rates.csv"]
    moved = changes(root)
    ids = sorted(c for entry in first.manifest.files for c in entry.chunk_ids)
    assert sorted(c for entry in second.manifest.files for c in entry.chunk_ids) == ids
    assert sorted(moved["changed"]) == sorted(entry.file_id for entry in first.manifest.files)
    assert (moved["chunks_added"], moved["chunks_removed"], moved["chunks_changed"]) == ([], [], ids)
    [notes] = [c for c in chunks_of(root) if c["metadata"]["path"] == "notes.md"]
    assert notes["metadata"]["cite"] == notes["metadata"]["parent_cite"] == "notes.md, lines 1–6"


def test_an_override_rechunks_only_the_files_it_matches(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    first = run(root)
    calls = count_reads(monkeypatch)
    small(root, **{"ragnaroq.toml": '[chunking]\n"manual.*" = "single"\n"*.md" = "sentences"\n'})
    second = run(root)
    assert calls() == 0
    found = entries(second)
    assert found["manual.md"].strategy == "single"  # the first match in file order wins
    assert found["essay.md"].strategy == "sentences"
    assert found["ragnaroq.toml"].status == "skipped" and found["ragnaroq.toml"].skipped == "unsupported"
    plan = {
        p["path"]: p for p in json.loads((root / STATE / "chunking-plan.json").read_text(encoding="utf8"))
    }
    assert plan["manual.md"]["chosen_by"] == "override" and plan["manual.md"]["strategy"] == "single"
    # Only a file whose own override changed is made again.
    small(root, **{"ragnaroq.toml": '[chunking]\n"manual.*" = "single"\n"*.md" = "sentences"\n# a comment\n'})
    third = run(root)
    assert third.changes.changed == [] and entries(third) == found
    small(root, **{"ragnaroq.toml": '[chunking]\n"manual.*" = "single"\n'})
    fourth = run(root)
    assert fourth.changes.changed == [found["essay.md"].file_id]
    assert entries(fourth)["manual.md"] == found["manual.md"]
    assert entries(fourth)["essay.md"].chunking == entries(first)["essay.md"].chunking
    assert calls() == 0


def test_an_override_that_sets_max_chars_changes_only_its_files_chunks(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    first = run(root)
    small(root, **{"ragnaroq.toml": '[chunking]\n"essay.md" = { strategy = "sentences", max_chars = 400 }\n'})
    second = run(root)
    assert second.changes.changed == [entries(first)["essay.md"].file_id]
    lengths = [len(c["text"]) for c in chunks_of(root) if c["metadata"]["path"] == "essay.md"]
    assert max(lengths) <= 450 and len(lengths) > len(entries(first)["essay.md"].chunk_ids)


def test_the_run_passes_chunk_chars_to_the_overrides(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    small(root, **{"ragnaroq.toml": '[chunking]\n"*.md" = { strategy = "sentences", min_chars = 500 }\n'})
    run(root)  # 500 is at most half of 1200
    with pytest.raises(FolderError, match="line 2.*min_chars"):
        run(root, replace(Config(), chunk_chars=800))  # half of 800 is 400


def test_a_bad_ragnaroq_toml_stops_the_run_with_its_line(tmp_path, capsys):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    small(root, **{"ragnaroq.toml": '[chunking]\n"a.md" = "sentences"\n"b.md" = "nonsense"\n'})
    with pytest.raises(FolderError, match=r"line 3.*nonsense"):
        run(root)
    assert not (root / STATE / "manifest.json").exists()  # stopped before any file was read
    assert main(["index", str(root), "--ocr", "none"]) == 1
    assert "line 3" in capsys.readouterr().err
    small(root, **{"ragnaroq.toml": "[chunking\n"})
    with pytest.raises(FolderError, match="line 1"):
        run(root)
    small(root, **{"ragnaroq.toml": '[names]\n"A" = ["X"]\n"B" = ["X"]\n'})
    with pytest.raises(FolderError, match=r'^ragnaroq.toml: line 3: "X" is listed under two names'):
        run(root)
    small(root, **{"ragnaroq.toml": "[aliases]\nx = 1\n"})
    with pytest.raises(FolderError, match=r"line 1: unknown table \[aliases\].*\[reject\]$"):
        run(root)
    (root / "ragnaroq.toml").write_bytes(b"\xff\xfe\x00 not utf-8 \xff")
    with pytest.raises(FolderError, match="ragnaroq.toml"):
        run(root)


def test_a_symlinked_ragnaroq_toml_is_refused(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    outside = tmp_path / "outside.toml"
    outside.write_text('[chunking]\n"*.md" = "single"\n', encoding="utf8")
    os.symlink(outside, root / "ragnaroq.toml")
    with pytest.raises(FolderError, match="symbolic link"):
        run(root)
    assert not (root / STATE / "manifest.json").exists()
    (root / "ragnaroq.toml").unlink()
    (root / "ragnaroq.toml").mkdir()  # not a file either
    with pytest.raises(FolderError, match=r"^ragnaroq.toml is not a plain file, so it was not read\.$"):
        run(root)


def test_a_ragnaroq_toml_with_a_byte_order_mark_is_read(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    (root / "ragnaroq.toml").write_bytes(b"\xef\xbb\xbf" + b'[chunking]\n"*.md" = "single"\n')
    run(root)
    manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    strategies = {entry["path"]: entry["strategy"] for entry in manifest["files"]}
    assert {strategies[path] for path in strategies if path.endswith(".md")} == {"single"}


def test_load_overrides_gives_settings_with_the_text_and_empty_settings_without_a_file(tmp_path):
    from ragnaroq.semantic.overrides import RoleValues, Settings

    root = tmp_path / "root"
    root.mkdir()
    fd = os.open(root, os.O_RDONLY)
    try:
        assert inside._load_overrides(fd, Config()) == Settings()
        text = '[chunking]\n"a.md" = "single"\n[confirm]\n"a.md" = { issuer = ["X"] }\n'
        (root / "ragnaroq.toml").write_text(text)
        got = inside._load_overrides(fd, Config())
    finally:
        os.close(fd)
    assert got.text == text and got.line_of("confirm", "a.md") == 4
    assert got.confirm == {"a.md": RoleValues(issuer=("X",))}
    assert [o.pattern for o in got.chunking] == ["a.md"]


def test_the_name_tables_change_neither_the_chunking_key_nor_the_files(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    plain = entries(run(root))
    small(root, **{"ragnaroq.toml": '[names]\n"A" = ["B"]\n[confirm]\n"x.md" = { issuer = ["A"] }\n'})
    again = entries(run(root))
    for path, entry in plain.items():
        assert (again[path].chunking, again[path].sha256) == (entry.chunking, entry.sha256), path
    assert inside._chunking_key(Config(), None) == plain[next(iter(plain))].chunking


def test_the_chunking_key_holds_chunk_chars_the_override_and_the_version(monkeypatch):
    from ragnaroq.semantic import overrides, rules

    override = overrides.load('[chunking]\n"a.md" = "single"\n')[0]

    def key(chunk_chars, override, version=rules.CHUNKING_VERSION):
        body = {
            "chunk_chars": chunk_chars,
            "override": override.key() if override else "",
            "version": version,
        }
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    assert inside._chunking_key(Config(), None) == key(1200, None)
    assert inside._chunking_key(Config(), override) == key(1200, override)
    assert inside._chunking_key(replace(Config(), chunk_chars=300), None) == key(300, None)
    assert len({key(1200, None), key(1200, override), key(300, None), key(1200, None, "next")}) == 4
    monkeypatch.setattr(rules, "CHUNKING_VERSION", "next")
    patch_inside(monkeypatch, "CHUNKING_VERSION", "next")
    assert inside._chunking_key(Config(), None) == key(1200, None, "next")


def test_the_reading_key_leaves_out_chunk_chars_and_the_version_and_holds_the_reading_version(monkeypatch):
    config = Config()
    assert replace(config, chunk_chars=300).folder_reading_sha256() == config.folder_reading_sha256()
    assert replace(config, chunk_chars=300).reading_sha256() != config.reading_sha256()  # evaluate's key
    assert replace(config, dpi=300).folder_reading_sha256() != config.folder_reading_sha256()
    settings = inside._settings(config, [], None)
    assert "ragnaroq" not in inside._body(settings, "docx")
    assert {fmt: readers.READING_VERSIONS[fmt] for fmt in ("pdf", "xlsx", "csv")} == {
        "pdf": "3",
        "xlsx": "3",
        "csv": "1",
    }
    # docx, html, md and pptx 4, and xlsx 3: a lowered number beside a digit, and a fraction after a whole
    # number, are written as the file sets them; docx and pptx 4 also: text in a font with codes of its own
    assert all(readers.READING_VERSIONS[f] == "4" for f in ("docx", "html", "md", "pptx"))
    assert all(readers.READING_VERSIONS[f] == "2" for f in ("json", "xml"))
    before = inside._hash(settings, "docx")
    monkeypatch.setitem(readers.READING_VERSIONS, "docx", "5")
    assert inside._hash(settings, "docx") != before
    assert inside._hash(settings, "csv") == inside._hash(inside._settings(config, [], None), "csv")


# ---- the 0.3 upgrade


def a_0_3_folder(tmp_path):
    """The folder of tests/fixtures/index_0_3: made by 0.3.0's own `index`."""
    root = tmp_path / "root"
    shutil.copytree(FIXTURE_0_3 / "source", root)
    shutil.copytree(FIXTURE_0_3 / "state", root / STATE)
    return root


def test_upgrading_a_0_3_index_reads_every_file_again(tmp_path, monkeypatch):
    root = a_0_3_folder(tmp_path)
    old = Manifest.model_validate_json((root / STATE / "manifest.json").read_text(encoding="utf8"))
    assert old.schema_version == "0.3.0" and all(e.chunking == "" for e in old.files)
    calls = count_reads(monkeypatch)
    report = run(root)
    assert sorted(calls.paths) == ["broken.pdf", "circular.pdf", "memo.docx"]
    found = entries(report)
    assert report.manifest.schema_version == "0.4.2"
    settings = inside._settings(Config(), [], None)
    assert found["circular.pdf"].settings == inside._hash(settings, "pdf")
    assert found["memo.docx"].settings == inside._hash(settings, "docx")
    assert {e.chunking for e in found.values()} == {inside._chunking_key(Config(), None)}
    assert found["circular.pdf"].status in ("ok", "review") and found["circular.pdf"].chunk_ids
    assert found["broken.pdf"].status == "failed" and found["broken.pdf"].rule == "pdf.unreadable"
    # Every per-file folder holds metadata.json and mentions.json now; a failed file has no metadata.json.
    for entry in found.values():
        names = ("document.json", "mentions.json", "chunks.jsonl")
        for name in names if entry.status == "failed" else (*names, "metadata.json"):
            assert (file_folder(root, entry) / name).is_file(), (entry.path, name)
        assert (file_folder(root, entry) / "metadata.json").exists() == (entry.status != "failed")
    mentions = json.loads((file_folder(root, found["circular.pdf"]) / "mentions.json").read_text("utf8"))
    assert [m["text"] for m in mentions] == ["memo.docx"]
    # Its headings, which 0.3 stored without a level, have one now.
    after = json.loads((file_folder(root, found["circular.pdf"]) / "document.json").read_text("utf8"))
    lines = [line for page in after["pages"] for line in page["lines"]]
    assert after["schema_version"] == SCHEMA_VERSION
    assert [line["level"] for line in lines if line["role"] == "heading"] == [1, 2, 2]
    # The index is whole, and a second run changes nothing.
    assert {c["id"] for c in chunks_of(root)} == {i for e in found.values() for i in e.chunk_ids}
    calls.paths.clear()
    again = run(root)
    assert calls.paths == [] and again.changes.changed == [] and again.manifest == report.manifest


FIXTURE_0_4 = Path(__file__).parent / "fixtures" / "index_0_4"


def test_upgrading_a_0_4_0_index_reads_every_file_again(tmp_path, monkeypatch):
    root = tmp_path / "root"
    shutil.copytree(FIXTURE_0_4 / "source", root)
    shutil.copytree(FIXTURE_0_4 / "state", root / STATE)
    manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    assert manifest["ragnaroq"] == "0.4.0"
    assert {item["format"] for item in manifest["files"]} == {"pdf", "docx", "md"}
    calls = count_reads(monkeypatch)
    report = run(root)
    assert sorted(calls.paths) == sorted(item["path"] for item in manifest["files"])
    # What says the same has the same ids: it is listed as changed, not as new.
    for item in manifest["files"]:
        now = entries(report)[item["path"]]
        assert now.settings == inside._hash(inside._settings(Config(), [], None), item["format"])
        assert now.chunk_ids == item["chunk_ids"], item["path"]
    ids = {one for item in manifest["files"] for one in item["chunk_ids"]}
    assert set(report.changes.chunks_changed) == ids and report.changes.chunks_added == []
    calls.paths.clear()
    run(root)
    assert calls.paths == []


def test_a_rechunk_that_fails_falls_back_to_reading_the_file_again(tmp_path, monkeypatch):
    root = a_0_3_folder(tmp_path)
    ids = {path: entry.file_id for path, entry in entries(run(root)).items()}
    target = root / STATE / "files" / ids["circular.pdf"] / "document.json"
    calls = count_reads(monkeypatch)
    # No JSON, JSON that is no document, and nothing.
    for number, damage in enumerate(("{ not json", "[]", None)):
        target.write_text(damage, encoding="utf8") if damage else target.unlink()
        calls.paths.clear()
        report = run(root, replace(Config(), chunk_chars=500 + number))  # no exception
        assert calls.paths == ["circular.pdf"]  # the others are cut again
        found = entries(report)
        assert found["circular.pdf"].status in ("ok", "review") and found["circular.pdf"].chunk_ids
        assert {c["id"] for c in chunks_of(root)} == {i for e in found.values() for i in e.chunk_ids}


def test_a_rechunk_is_installed_whole_or_not_at_all(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    first = run(root)
    real_write, failed = inside.write, []

    def flaky(document, out, config=None, *args, **kwargs):
        if kwargs.get("path") == "essay.md" and not failed:
            failed.append(1)
            (Path(out) / "chunks.jsonl").write_text("half", encoding="utf8")
            raise RuntimeError("the disk is full")
        return real_write(document, out, config, *args, **kwargs)

    patch_inside(monkeypatch, "write", flaky)
    reads = count_reads(monkeypatch)
    second = run(root, replace(Config(), chunk_chars=500, jobs=1))  # in this process, where `write` fails
    assert failed and reads.paths == ["essay.md"]  # it was read again instead; manual.md was rechunked
    assert {c["id"] for c in chunks_of(root)} == {i for e in second.manifest.files for i in e.chunk_ids}
    assert all(
        e.chunking == inside._chunking_key(replace(Config(), chunk_chars=500), None)
        for e in second.manifest.files
    )
    assert first.manifest.files


def test_a_file_cut_again_gets_an_entry_with_its_new_chunking(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    first = run(root)
    entry = entries(first)["essay.md"]
    config = replace(Config(), chunk_chars=500)
    state = root / STATE
    (state / "tmp").mkdir(exist_ok=True)
    descriptors = [os.open(root, os.O_RDONLY), os.open(state, os.O_RDONLY)]
    descriptors += [os.open(state / "files", os.O_RDONLY), os.open(state / "tmp", os.O_RDONLY)]
    try:
        held, out = inside._State(*descriptors), tmp_path / "out"
        data = inside._copy_stored(held, entry, out)
        with isolation.FileReader(config) as worker:
            context = inside._Context(config, [], None, worker, inside._settings(config, [], None))
            new, _ = inside._from_stored(context, entry, data, out, None)
        inside._install(held, out, new)
    finally:
        for descriptor in descriptors:
            os.close(descriptor)
    assert new.chunking == inside._chunking_key(config, None) and new.strategy == "sentences"
    assert new.chunk_ids != entry.chunk_ids and new.counts["chunks"] == len(new.chunk_ids)
    assert (new.path, new.sha256, new.settings, new.status) == (
        entry.path,
        entry.sha256,
        entry.settings,
        entry.status,
    )
    stored = [
        json.loads(line) for line in (file_folder(root, entry) / "chunks.jsonl").read_text().splitlines()
    ]
    assert [c["id"] for c in stored] == new.chunk_ids
    assert folder.FileEntry.model_validate_json((file_folder(root, entry) / "entry.json").read_text()) == new


# ---- links, glossary, plan: the master files


def test_links_and_glossary(tmp_path):
    root = tmp_path / "root"
    (root / "docs").mkdir(parents=True)
    shutil.copy(GENERATED / "contract.docx", root / "contract.docx")
    small(
        root,
        **{
            "a.md": "# Alpha\n\nThe rules are in b.md.\n",
            "b.md": "# Beta\n\nNothing here.\n",
        },
    )
    report = run(root)
    data = master(root)
    assert [(k["from"], k["to"], k["text"]) for k in data["links"]] == [("a.md", "b.md", "b.md")]
    assert set(data["links"][0]) == {"from", "to", "text", "line_ids", "cite"}
    assert data["links"][0]["line_ids"] and data["links"][0]["cite"]
    contract = next(d for d in data["documents"] if d["path"] == "contract.docx")
    terms = [(g["term"], g["path"]) for g in data["glossary"]]
    assert terms and terms == sorted(terms)
    assert {g["term"] for g in data["glossary"]} == {d["term"] for d in contract["structure"]["definitions"]}
    assert set(data["glossary"][0]) == {"term", "path", "line_ids", "cite", "status"}
    # The file mention is in a.md's entry of the master file, and in no per-file metadata.json.
    a = next(d for d in data["documents"] if d["path"] == "a.md")
    assert [f["text"] for f in a["files"]] == ["b.md"]
    own = json.loads(
        (file_folder(root, entries(report)["a.md"]) / "metadata.json").read_text(encoding="utf8")
    )
    assert own["files"] == []


def test_a_mention_links_by_path_or_base_name_and_only_to_files_the_index_holds(tmp_path):
    root = tmp_path / "root"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "c.md").write_text("# Gamma\n\nText.\n", encoding="utf8")
    (root / "docs" / "d.md").write_text("# Delta\n\nText.\n", encoding="utf8")
    (root / "e.md").write_text("# Epsilon\n\nText.\n", encoding="utf8")
    (root / "broken.pdf").write_bytes(b"%PDF-1.4 this is not a pdf")
    (root / "a.md").write_text(
        "# Alpha\n\nSee docs/c.md and also e.md. See d.md, nothing.md, broken.pdf and a.md.\n",
        encoding="utf8",
    )
    run(root)
    links = sorted((k["from"], k["to"], k["text"]) for k in master(root)["links"])
    assert links == [
        ("a.md", "docs/c.md", "docs/c.md"),
        ("a.md", "docs/d.md", "d.md"),
        ("a.md", "e.md", "e.md"),
    ]


def test_a_numbered_instrument_links_only_to_a_document_whose_title_holds_it(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    small(
        root,
        **{
            "circular.md": "# Circular 7/2026 on filing\n\nFiling is due by 31st July, 2026.\n",
            "other.md": "# Rules for 2026\n\nThe body says Circular 7/2026 too, but that is no title.\n",
            "cites.md": "# Citations\n\nSee Circular No. 7/2026 and Circular 8/2026 and section 139.\n",
        },
    )
    run(root)
    links = [(k["from"], k["to"], k["text"]) for k in master(root)["links"]]
    assert links == [
        ("cites.md", "circular.md", "Circular No. 7/2026"),
        ("other.md", "circular.md", "Circular 7/2026"),
    ]


def _meta(path, *, title="Title", mentions=(), references=(), definitions=(), strategy="sentences"):
    from ragnaroq.semantic.model import (
        Chunking,
        DocumentMetadata,
        Grounded,
        GroundedDefinition,
        Kind,
        Length,
        StructureCounts,
        Trust,
    )

    def g(text, value=""):
        return Grounded(value=value, text=text, line_ids=["p1-l1"], cite="p. 1", status="accepted")

    document = DocumentMetadata(
        path=path,
        format="md",
        sha256="0" * 64,
        title=g(title, title),
        kind=Kind(value="prose", because=["qa_pairs = 0"]),
        dates=[],
        periods=[],
        amounts=[],
        references=[g(text, value) for text, value in references],
        structure=StructureCounts(
            definitions=[
                GroundedDefinition(
                    term=t, value="", text=t, line_ids=["p1-l2"], cite="p. 1", status="accepted"
                )
                for t in definitions
            ]
        ),
        length=Length(chars=2000, parts=1),
        scripts=[],
        trust=Trust(accepted=1.0, flagged=0.0, blocked=0.0),
        chunking=Chunking(
            strategy=strategy,
            chosen_by="rules",
            parameters={"max_chars": 1200, "min_chars": 200, "parent": "none", "keep_with_parent": []},
            reasons=["length.chars = 2000 > 1500"],
            filters=[],
        ),
    )
    return document, [g(name) for name in mentions]


def test_folder_metadata_makes_links_glossary_and_catalogue_from_lookups():
    from ragnaroq.semantic.folder import CatalogueEntry, folder_metadata

    pairs = [
        _meta("a/one.md", mentions=["two.md", "a/one.md", "ghost.md"], definitions=["zebra", "apple"]),
        _meta("b/two.md", title="Circular 7/2026", definitions=["apple"]),
        _meta(
            "c/two.md",
            mentions=["one.md"],
            references=[("Circular 7/2026", "circular 7/2026"), ("section 3", "section 3")],
        ),
    ]
    catalogue = [
        CatalogueEntry(path=d.path, title=d.title.value, kind=d.kind.value, status="ok") for d, _ in pairs
    ]
    catalogue.append(CatalogueEntry(path="z.pdf", title="", kind="", status="failed"))
    result = folder_metadata([d for d, _ in pairs], {d.path: m for d, m in pairs}, catalogue)
    links = [(k.from_, k.to, k.text) for k in result.links]
    assert links == [
        ("a/one.md", "b/two.md", "two.md"),  # a base name held by two files links to both
        ("a/one.md", "c/two.md", "two.md"),
        ("c/two.md", "a/one.md", "one.md"),
        ("c/two.md", "b/two.md", "Circular 7/2026"),
    ]
    assert [(g.term, g.path) for g in result.glossary] == [
        ("apple", "a/one.md"),
        ("apple", "b/two.md"),
        ("zebra", "a/one.md"),
    ]
    assert [d.path for d in result.documents] == ["a/one.md", "b/two.md", "c/two.md"]
    assert [f.text for f in result.documents[0].files] == ["two.md"]
    assert result.catalogue == catalogue and result.schema_version == "0.4.2"
    dumped = json.loads(result.model_dump_json(by_alias=True))
    assert "from" in dumped["links"][0] and "from_" not in dumped["links"][0]


def test_plan_entries_and_markdown():
    from ragnaroq.semantic.folder import plan_entries, plan_markdown

    documents = [_meta("b.md", strategy="sections")[0], _meta("a.md")[0], _meta("c.md")[0]]
    plan = plan_entries(documents)
    assert [p.path for p in plan] == ["a.md", "b.md", "c.md"]
    assert plan[0].model_dump() == {
        "path": "a.md",
        "strategy": "sentences",
        "chosen_by": "rules",
        "parameters": {"max_chars": 1200, "min_chars": 200, "parent": "none", "keep_with_parent": []},
        "reasons": ["length.chars = 2000 > 1500"],
        "filters": [],
    }
    text = plan_markdown(documents)
    assert text == plan_markdown(list(reversed(documents)))  # the order of the input does not matter
    assert text.index("## a.md") < text.index("## b.md") < text.index("## c.md")
    assert "| sentences | 2 |" in text and "| sections | 1 |" in text
    assert text.count("\n## ") == 3 and "length.chars = 2000 > 1500" in text


@pytest.mark.timing
def test_links_and_glossary_take_linear_time():
    import gc
    import time

    from ragnaroq.semantic.folder import folder_metadata

    def build(count):
        names = [f"dir{i % 40}/file{i}.md" for i in range(count)]
        pairs = []
        for i, name in enumerate(names):
            others = [names[(i * 7 + k * 13) % count].rsplit("/", 1)[-1] for k in range(60)]
            pairs.append(
                _meta(
                    name,
                    title=f"Circular {i}/2026" if i % 3 == 0 else f"Title {i}",
                    mentions=others + [f"ghost{k}.md" for k in range(20)],
                    references=[
                        (f"Circular {(i + 3 * k) % count}/2026", f"circular {(i + 3 * k) % count}/2026")
                        for k in range(5)
                    ],
                    definitions=[f"term{i}-{k}" for k in range(5)],
                )
            )
        return [d for d, _ in pairs], {d.path: m for d, m in pairs}

    def best(count):
        documents, mentions = build(count)
        times = []
        gc.disable()  # the collector's cost grows with everything alive, not with these loops
        try:
            for _ in range(3):
                start = time.perf_counter()
                result = folder_metadata(documents, mentions, [])
                times.append(time.perf_counter() - start)
        finally:
            gc.enable()
        assert result.links and result.glossary
        return min(times)

    small_time, large_time = best(500), best(2000)  # 4 times the files, each with 80 mentions
    assert large_time / small_time < 8, (small_time, large_time)  # linear measures 4.5-5.2, quadratic 16


def test_two_runs_give_identical_folder_files(tmp_path, demo):
    names = ("metadata.json", "chunking-plan.json", "chunking-plan.md", "chunks.jsonl")

    def files_of(root, report):
        found = {name: (root / STATE / name).read_bytes() for name in names}
        for entry in report.manifest.files:
            if entry.status in ("ok", "review"):
                for name in ("metadata.json", "mentions.json", "chunks.jsonl"):
                    found[f"{entry.path}/{name}"] = (file_folder(root, entry) / name).read_bytes()
        return found

    first = files_of(demo, run(demo))
    assert first["metadata.json"] and b"createdAt" not in first["metadata.json"]
    other = tmp_path / "other"
    shutil.copytree(DEMO, other)
    assert files_of(other, run(other)) == first  # another folder, same files
    assert files_of(demo, run(demo)) == first  # a run that carries everything
    assert files_of(demo, run(demo, fresh=True)) == first  # a run that reads everything again
    assert files_of(demo, run(demo, replace(Config(), chunk_chars=600))) != first
    assert files_of(demo, run(demo)) == first  # and back
    data = json.loads(first["metadata.json"])
    assert [d["path"] for d in data["documents"]] == sorted(d["path"] for d in data["documents"])
    assert set(data) == {
        "schema_version",
        "catalogue",
        "documents",
        "links",
        "glossary",
        "names",
        "proposals",
        "confirm",
    }
    assert data["names"] == [] and data["proposals"] == [] and data["confirm"] == []  # no names yet


# ---------------------------------------------------------------- fix round 1 (task 16)


def an_interrupt_after_installing(monkeypatch, paths):
    """Make `_install` raise KeyboardInterrupt once the file in `paths` has been installed."""
    real = inside._install

    def interrupted(held, out, entry):
        real(held, out, entry)
        if entry.path in paths:
            raise KeyboardInterrupt

    patch_inside(monkeypatch, "_install", interrupted)
    return real


def test_an_interrupted_rechunk_costs_no_reading_on_the_next_run(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **GENERATED_SUBSET)
    run(root)
    config = replace(Config(), chunk_chars=600)
    real = an_interrupt_after_installing(monkeypatch, {"manual.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, config)  # essay.md may have been installed before manual.md, or not
    patch_inside(monkeypatch, "_install", real)
    reads = count_reads(monkeypatch)
    report = run(root, config)
    assert reads.paths == []  # the installed files are not read again
    key = inside._chunking_key(config, None)
    assert {e.chunking for e in report.manifest.files} == {key}
    assert {c["id"] for c in chunks_of(root)} == {i for e in report.manifest.files for i in e.chunk_ids}
    assert not (root / STATE / "tmp").exists()


FIVE = {f"{name}.md": f"# {name}\n\nWhat the harbour says of {name}.\n" for name in "abcde"}


def killed_after(monkeypatch, count: int) -> list[str]:
    """Make the run stop once it has put the output of so many files in place. Gives their paths."""
    done, real = [], inside._install

    def interrupted(held, out, entry):
        real(held, out, entry)
        done.append(entry.path)
        if len(done) == count:
            patch_inside(monkeypatch, "_install", real)
            raise KeyboardInterrupt

    patch_inside(monkeypatch, "_install", interrupted)
    return done


def test_a_first_run_that_was_killed_keeps_the_files_it_had_finished(tmp_path, monkeypatch):
    """Fault E4: with no manifest yet, every file was read again, also those whose output was whole."""
    root, whole = tmp_path / "root", tmp_path / "whole"
    for folder_ in (root, whole):
        folder_.mkdir()
        small(folder_, **FIVE)
    run(whole, Config(jobs=1))
    done = killed_after(monkeypatch, 3)
    with pytest.raises(KeyboardInterrupt):
        run(root, Config(jobs=1))
    assert len(done) == 3 and not (root / STATE / "manifest.json").exists()
    reads = count_reads(monkeypatch)
    report = run(root, Config(jobs=1))
    assert sorted(reads.paths) == sorted(set(FIVE) - set(done))  # the rest only
    assert {step.path: step.action for step in report.steps} == {
        name: "reused" if name in done else "read" for name in FIVE
    }
    # What a consumer is told is what one whole run tells.
    assert changes(root) == changes(whole) and changes(root)["reset"]
    assert (root / STATE / "chunks.jsonl").read_bytes() == (whole / STATE / "chunks.jsonl").read_bytes()
    assert entries(report).keys() == set(FIVE) and not (root / STATE / "tmp").exists()


def test_a_later_run_that_was_killed_keeps_the_new_and_changed_files_it_had_finished(tmp_path, monkeypatch):
    """Fault E4: the manifest lists the changed file with other content and the new file not at all, so both were
    read again although the killed run had finished them."""
    root, whole = tmp_path / "root", tmp_path / "whole"
    root.mkdir()
    small(root, **FIVE)
    run(root, Config(jobs=1))
    edits = {
        "a.md": "# a\n\nEdited once.\n",
        "aa.md": "# aa\n\nA new file.\n",
        "e.md": "# e\n\nEdited too.\n",
    }
    small(root, **edits)
    shutil.copytree(root, whole)
    run(whole, Config(jobs=1))
    done = killed_after(monkeypatch, 2)
    with pytest.raises(KeyboardInterrupt):
        run(root, Config(jobs=1))
    assert done == ["a.md", "aa.md"]
    assert steps_planned(root) == {
        **dict.fromkeys(("b.md", "c.md", "d.md"), ("reused", "")),
        "a.md": ("reused", ""),
        "aa.md": ("reused", ""),
        "e.md": ("read", folder.CHANGED),
    }
    reads = count_reads(monkeypatch)
    report = run(root, Config(jobs=1))
    assert reads.paths == ["e.md"]
    assert changes(root) == changes(whole)
    assert len(report.changes.added) == 1 and len(report.changes.changed) == 2
    assert (root / STATE / "chunks.jsonl").read_bytes() == (whole / STATE / "chunks.jsonl").read_bytes()


def steps_planned(root) -> dict[str, tuple[str, str]]:
    return {
        step.path: (step.action, step.why) for step in folder.plan(root, Config(jobs=1), engines=[]).steps
    }


@pytest.mark.parametrize("change", ["content", "option", "chunking", "fresh"])
def test_what_a_killed_run_finished_is_read_again_when_it_no_longer_fits(tmp_path, monkeypatch, change):
    """Its output is taken over only for the same bytes under the same keys, and never by `--fresh`."""
    root = tmp_path / "root"
    root.mkdir()
    small(root, **FIVE)
    killed_after(monkeypatch, 3)
    with pytest.raises(KeyboardInterrupt):
        run(root, Config(jobs=1))
    config, fresh = Config(jobs=1), change == "fresh"
    if change == "content":
        (root / "a.md").write_text("# a\n\nEdited after the run was killed.\n", encoding="utf8")
    elif change == "option":
        config = replace(config, max_cells=1_000)
    elif change == "chunking":
        config = replace(config, chunk_chars=600)
    reads = count_reads(monkeypatch)
    report = run(root, config, fresh=fresh)
    assert sorted(reads.paths) == (sorted(FIVE) if change != "content" else ["a.md", "d.md", "e.md"])
    assert {step.why for step in report.steps if step.action == "read"} == {folder.NEW}
    text = {chunk["metadata"]["path"]: chunk["text"] for chunk in chunks_of(root)}
    assert ("Edited after the run was killed." in text["a.md"]) == (change == "content")


def test_an_interrupted_upgrade_goes_on_where_it_stopped(tmp_path, monkeypatch):
    """What it had read by then is not read again, but it is listed: that run could not list it."""
    root = a_0_3_folder(tmp_path)
    real = an_interrupt_after_installing(monkeypatch, {"circular.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, replace(Config(), jobs=1))
    patch_inside(monkeypatch, "_install", real)
    reads = count_reads(monkeypatch)
    report = run(root)
    assert reads.paths == ["memo.docx"]
    found = entries(report)
    assert found["circular.pdf"].chunk_ids and found["broken.pdf"].status == "failed"
    assert sorted(report.changes.changed) == sorted(entry.file_id for entry in found.values())
    assert {c["id"] for c in chunks_of(root)} == {i for e in found.values() for i in e.chunk_ids}


def test_a_name_held_by_many_files_makes_a_bounded_number_of_links(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    for i in range(40):
        (root / f"pkg{i}").mkdir()
        small(
            root / f"pkg{i}", **{"README.md": f"# Package {i}\n\nSee README.md for details of package {i}.\n"}
        )
    run(root)
    data = master(root)
    per_source = {}
    for found in data["links"]:
        per_source[found["from"]] = per_source.get(found["from"], 0) + 1
    assert per_source and max(per_source.values()) <= 5
    assert len(data["links"]) <= 5 * 40
    flagged = [d for d in data["documents"] if any(f["rule"] == "metadata.link-limit" for f in d["flags"])]
    assert len(flagged) == 40


def test_instrument_links_for_many_documents_with_one_title_are_bounded():
    from ragnaroq.semantic.folder import folder_metadata

    pairs = [
        _meta(
            f"d{i}/note.md",
            title="Circular 7/2026 (copy)",
            references=[("Circular 7/2026", "circular 7/2026")],
        )
        for i in range(60)
    ]
    result = folder_metadata([d for d, _ in pairs], {d.path: m for d, m in pairs}, [])
    per_source = {}
    for found in result.links:
        per_source[found.from_] = per_source.get(found.from_, 0) + 1
    assert per_source and max(per_source.values()) <= 5
    assert len(result.links) <= 5 * 60
    assert all(any(f.rule == "metadata.link-limit" for f in d.flags) for d in result.documents)
    first = [k.to for k in result.links if k.from_ == "d10/note.md"]
    assert first == sorted(first) and "d10/note.md" not in first  # none to itself


def test_nearest_links_do_not_scan_every_holder_of_a_name(monkeypatch):
    from ragnaroq.semantic import folder as semantic
    from ragnaroq.semantic.folder import folder_metadata

    calls = [0]
    real = semantic._nearness

    def counted(source, target):
        calls[0] += 1
        return real(source, target)

    monkeypatch.setattr(semantic, "_nearness", counted)
    count = 1500
    pairs = [_meta(f"p{i}/README.md", mentions=["README.md"]) for i in range(count)]
    result = folder_metadata([d for d, _ in pairs], {d.path: m for d, m in pairs}, [])
    assert len(result.links) == 5 * count
    assert calls[0] <= 10 * count, calls[0]  # it was count * count


def test_the_nearest_five_are_the_same_as_sorting_every_holder():
    import random

    from ragnaroq.semantic.folder import _Holders, _nearness

    rng = random.Random(7)
    dirs = ["/".join(rng.choice("abc") for _ in range(rng.randint(0, 4))) for _ in range(120)]
    paths = sorted({f"{d}/x.md" if d else "x.md" for d in dirs})
    holders = _Holders(paths)
    for source in rng.sample(paths, 40) + ["a/b/other.md", "other.md", "z/q/other.md"]:
        expected = sorted((p for p in paths if p != source), key=lambda t: _nearness(source, t))[:5]
        assert holders.nearest(source, 5) == expected, source


def test_a_stale_interrupted_folder_is_not_kept_when_the_settings_go_back(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    shutil.copy(GENERATED / "deck.pptx", root / "deck.pptx")  # its chunk ids do not change with the size
    run(root)
    before = {
        n: (root / STATE / n).read_bytes() for n in ("metadata.json", "chunking-plan.json", "chunks.jsonl")
    }
    config = replace(Config(), chunk_chars=500)
    real = an_interrupt_after_installing(monkeypatch, {"deck.pptx"})
    with pytest.raises(KeyboardInterrupt):
        run(root, config)
    patch_inside(monkeypatch, "_install", real)
    reads = count_reads(monkeypatch)
    run(root)  # back to the settings of the first run
    assert reads.paths == []
    after = {n: (root / STATE / n).read_bytes() for n in before}
    assert after == before
    for found in entries(run(root)).values():
        assert found.chunking == inside._chunking_key(Config(), None)


def test_a_file_with_a_5000_digit_amount_is_indexed_and_its_metadata_reads_back(tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "big.md").write_text("# T\n\nThe fee is $" + "9" * 5000 + " and " + "9" * 5000 + "%\n")
    assert main(["index", str(folder), "--ocr", "none"]) == 0
    (metadata,) = (folder / ".ragnaroq" / "files").glob("*/metadata.json")
    assert json.loads(metadata.read_text())["amounts"] == []
