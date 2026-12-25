"""An index that is kept elsewhere than in its folder: `--state-dir`."""

import errno
import json
import os
import pickle
import shlex
import shutil
import sys
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from fakes_embed import HashingEmbedder
from folder_parts import inside
from test_folder import run, small

from ragnaroq import folder, search, status
from ragnaroq.cli import main
from ragnaroq.config import Config
from ragnaroq.folder import STATE, FolderError
from ragnaroq.serve import FolderNotIndexed, LocalEmbedder, ServedFolder
from ragnaroq.serve.index import load_index, update_index


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    small(
        root,
        **{"note.md": "# A note\n\nThe invoice is due in March.\n", "rates.csv": "item,amount\npaper,12\n"},
    )
    return root


@pytest.fixture
def state(tmp_path):
    """Where the index goes: a folder that is not there yet, nor the one that it is in."""
    return tmp_path / "indexes" / "docs"


def tree(where):
    """Every file and folder below `where`, with its bytes."""
    return {
        str(path.relative_to(where)): path.read_bytes() if path.is_file() else None
        for path in sorted(where.rglob("*"))
    }


def error_of(capsys):
    printed = capsys.readouterr()
    assert printed.out == ""
    return json.loads(printed.err.splitlines()[-1])["error"]


def test_a_read_only_folder_is_indexed_into_a_state_dir(root, state, capsys):
    before = tree(root)
    root.chmod(0o555)  # which stops anyone but root
    changed = root.stat().st_mtime_ns
    try:
        assert main(["index", str(root), "--ocr", "none", "--state-dir", str(state)]) in (0, 2)
        assert json.loads(capsys.readouterr().out)["out"] == str(state)
        assert main(["search", str(root), "when is the invoice due", "--state-dir", str(state)]) == 0
        assert "The invoice is due in March." in capsys.readouterr().out
        assert main(["status", str(root), "--state-dir", str(state)]) == 0
        assert main(["index", str(root), "--ocr", "none", "--state-dir", str(state)]) in (0, 2)
        assert "2 files in" in (said := capsys.readouterr().err) and "2 reused" in said
    finally:
        root.chmod(0o755)
    assert tree(root) == before and root.stat().st_mtime_ns == changed


def test_the_index_is_the_one_that_the_folder_would_hold(root, state):
    run(root, state_dir=state)
    run(root)
    elsewhere, within = tree(state), tree(root / STATE)
    for files in (elsewhere, within):  # each document.json says when it was made
        for name in [name for name in files if name.endswith("/document.json")]:
            files[name] = {**json.loads(files[name]), "created_at": None}
    assert json.loads(elsewhere.pop("folder.json")) == {"folder": os.path.realpath(root)}
    elsewhere.pop("index/keyword.sqlite"), within.pop("index/keyword.sqlite")
    assert elsewhere == within
    assert state.stat().st_mode & 0o777 == 0o700
    assert (state / "folder.json").stat().st_mode & 0o777 == 0o600


def test_a_folder_that_cannot_be_written_says_where_the_index_can_go(root, monkeypatch, capsys):
    real = os.mkdir

    def mkdir(path, *args, **options):
        if path == STATE:
            raise OSError(errno.EROFS, os.strerror(errno.EROFS), path)
        return real(path, *args, **options)

    monkeypatch.setattr(os, "mkdir", mkdir)
    assert main(["index", str(root), "--ocr", "none"]) == 1
    assert error_of(capsys) == (
        f"Nothing can be written in {root} (Read-only file system), so its index cannot be kept there. Give it "
        "another place: --state-dir DIR."
    )


def test_a_state_dir_that_cannot_be_written_is_named(root, state, monkeypatch):
    run(root, state_dir=state)
    real = os.open

    def opened(path, flags, *args, **options):
        if path == "lock":
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
        return real(path, flags, *args, **options)

    monkeypatch.setattr(os, "open", opened)
    with pytest.raises(FolderError) as caught:
        run(root, state_dir=state)
    assert str(caught.value) == f"Nothing can be written in {state} (Permission denied)."


# ---------------------------------------------------------------- where it may not be


@pytest.mark.parametrize("inside_it", [".", "index", ".index", "new/index"])
def test_a_place_inside_the_folder_is_refused(root, inside_it):
    """A run without --state-dir would read what is there as documents."""
    before = tree(root)
    for go in (run, lambda *given, **named: folder.plan(*given, Config(), engines=[], **named)):
        with pytest.raises(FolderError, match="is inside .*docs, .*Give a folder outside it"):
            go(root, state_dir=root / inside_it)
    assert tree(root) == before


def test_a_link_into_the_folder_is_a_place_inside_it(root, tmp_path):
    (tmp_path / "link").symlink_to(root)
    with pytest.raises(FolderError, match="Give a folder outside it"):
        run(root, state_dir=tmp_path / "link" / "index")


def test_the_place_that_it_has_without_the_option_may_be_named(root):
    run(root, state_dir=root / STATE)
    assert not (root / STATE / "folder.json").exists()
    assert {step.action for step in run(root).steps} == {"reused"}


def test_a_folder_that_holds_other_files_is_refused_and_left_alone(root, tmp_path):
    """A run removes `tmp/`, and what it does not know in `files/`."""
    taken = tmp_path / "work"
    for name in ("tmp/mine.txt", "files/mine.txt"):
        (taken / name).parent.mkdir(parents=True, exist_ok=True)
        (taken / name).write_text("mine", encoding="utf8")
    before = tree(taken)
    for go in (run, lambda *given, **named: folder.plan(*given, Config(), engines=[], **named)):
        with pytest.raises(FolderError) as caught:
            go(root, state_dir=taken)
        assert str(caught.value) == (
            f"--state-dir {taken} holds files that are not of an index (files), and a run could remove them. Give "
            "a new or an empty folder."
        )
    assert tree(taken) == before


@pytest.mark.parametrize(
    "name, text",
    [
        ("manifest.json", '{"name": "an app", "files": []}'),
        ("folder.json", '{"folder": "src", "name": "an app"}'),
        ("folder.json", '["folder"]'),
        ("folder.json", '{"folder": "src"}'),
    ],
)
def test_a_file_of_something_else_does_not_make_a_folder_an_index(root, tmp_path, name, text):
    web = tmp_path / "web"
    web.mkdir()
    small(web, **{name: text})
    with pytest.raises(FolderError, match="holds files that are not of an index"):
        run(root, state_dir=web)


def test_a_file_is_no_state_dir(root, tmp_path):
    (tmp_path / "file").write_text("text", encoding="utf8")
    for where in (tmp_path / "file", tmp_path / "file" / "below"):
        with pytest.raises(FolderError, match=f"^--state-dir {where} is not a folder"):
            run(root, state_dir=where)


@pytest.mark.parametrize(
    "left", [(), ("lock",), ("lock", ".folder.json.part")], ids=["empty", "locked", "marked"]
)
def test_an_empty_folder_and_what_a_run_killed_at_its_start_left_are_taken(root, state, left):
    state.mkdir(parents=True)
    for name in left:
        (state / name).write_bytes(b"")
    run(root, state_dir=state)
    assert {step.action for step in run(root, state_dir=state).steps} == {"reused"}


def test_an_index_that_was_moved_out_of_its_folder_is_used(root, state):
    run(root)
    state.parent.mkdir()
    shutil.move(root / STATE, state)
    assert {step.action for step in run(root, state_dir=state).steps} == {"reused"}
    assert (state / "folder.json").is_file()


# ---------------------------------------------------------------- the index of another folder


@pytest.fixture
def other(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    small(other, **{"other.md": "# Another folder\n\nWith words of its own.\n"})
    return other


def test_the_index_of_another_folder_is_not_written_over(root, other, state):
    run(root, state_dir=state)
    before = tree(state)
    for go in (run, lambda *given, **named: folder.plan(*given, Config(), engines=[], **named)):
        with pytest.raises(FolderError) as caught:
            go(other, state_dir=state)
        assert str(caught.value) == (
            f"--state-dir {state} is the index of {os.path.realpath(root)}, not of {other}. Give each folder a place "
            "of its own."
        )
    assert tree(state) == before


def test_nor_is_the_one_that_another_folder_holds(root, other):
    run(root)
    with pytest.raises(FolderError, match=f"is the index of {root}, not of {other}"):
        run(other, state_dir=root / STATE)


def test_the_index_that_a_folder_holds_is_not_searched_as_another(root, other):
    run(root)
    run(other)
    assert search(root, "invoice", state_dir=root / STATE).hits
    with pytest.raises(FolderNotIndexed, match=f"is the index of {root}, not of this folder"):
        search(other, "invoice", state_dir=root / STATE)


def test_nor_is_it_searched_as_this_one(root, other, state, capsys):
    run(root, state_dir=state)
    said = f"{other}: {state} is the index of {os.path.realpath(root)}, not of this folder"
    for given in (["search", str(other), "words"], ["status", str(other)]):
        assert main([*given, "--state-dir", str(state)]) == 1
        assert error_of(capsys) == said


def test_a_folder_that_was_moved_keeps_its_index(root, state, tmp_path):
    run(root, state_dir=state)
    moved = root.rename(tmp_path / "moved")
    assert search(moved, "invoice", state_dir=state).hits  # as in a container, where it has another path
    assert {step.action for step in run(moved, state_dir=state).steps} == {"reused"}
    assert json.loads((state / "folder.json").read_text())["folder"] == os.path.realpath(moved)


def test_a_folder_seen_under_two_paths_is_one_folder(root, state, tmp_path):
    (tmp_path / "link").symlink_to(root)
    run(root, state_dir=state)
    assert {step.action for step in run(tmp_path / "link", state_dir=state).steps} == {"reused"}


def test_an_empty_folder_does_not_empty_its_index(root, state):
    """A share that is not mounted is an empty folder. With the index inside it, there was nothing to lose."""
    run(root, state_dir=state)
    before = tree(state)
    for path in root.iterdir():
        path.unlink()
    for go in (run, lambda *given, **named: folder.plan(*given, Config(), engines=[], **named)):
        with pytest.raises(FolderError) as caught:
            go(root, state_dir=state)
        assert str(caught.value) == (
            f"{root} is empty, and its index in {state} holds 2 files, so nothing was changed. If it is on a share, "
            f"is that mounted? If its files are gone for good, remove {state}."
        )
    assert tree(state) == before


def test_an_empty_folder_that_never_held_a_file_is_indexed(tmp_path, state):
    (tmp_path / "empty").mkdir()
    for _ in range(2):
        assert run(tmp_path / "empty", state_dir=state).steps == []


# ---------------------------------------------------------------- a run


def test_a_dry_run_makes_no_state_dir(root, state, capsys):
    command = ["index", str(root), "--ocr", "none", "--state-dir", str(state)]
    assert main([*command, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"]["read"] == 2
    assert not state.parent.exists()
    main(command)
    before = tree(state)
    capsys.readouterr()
    assert main([*command, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"]["reused"] == 2
    assert tree(state) == before


def test_a_run_says_that_the_folder_holds_an_index_too(root, state):
    run(root)
    before = tree(root)
    note = (
        ".ragnaroq/ in the folder is another index, which this run did not change: a command without --state-dir "
        "uses that one. Remove it if nothing needs it."
    )
    assert folder.plan(root, Config(), engines=[], state_dir=state).notes == [note]
    assert run(root, state_dir=state).notes == [note]
    assert tree(root) == before


def test_two_runs_do_not_write_into_one_state_dir_at_once(root, state):
    import fcntl

    run(root, state_dir=state)
    with open(state / "lock", "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(FolderError, match="already running"):
            run(root, state_dir=state)


def test_another_folder_that_takes_the_empty_place_first_keeps_it(root, other, state, monkeypatch):
    """Both runs found it empty, and the other had ended before this one took the lock."""
    real = inside._lock
    monkeypatch.setattr("ragnaroq.folder.run._lock", real)

    def lock(fd):
        monkeypatch.undo()
        run(other, state_dir=state)
        return real(fd)

    monkeypatch.setattr("ragnaroq.folder.run._lock", lock)
    with pytest.raises(FolderError, match=f"is the index of {other}, not of {root}"):
        run(root, state_dir=state)
    assert [hit.path for hit in search(other, "words", state_dir=state).hits] == ["other.md"]


def test_an_empty_state_dir_is_refused_on_the_command_line(root, capsys):
    """`--state-dir "$PLACE"` with no PLACE set would be the folder that the command runs in."""
    for given in (
        ["index", str(root)],
        ["search", str(root), "words"],
        ["serve", str(root)],
        ["status", str(root)],
    ):
        with pytest.raises(SystemExit):
            main([*given, "--state-dir", ""])
        assert "--state-dir: must not be empty" in capsys.readouterr().err


# ---------------------------------------------------------------- search, the server and status


def test_every_command_that_is_printed_has_the_state_dir(root, tmp_path, capsys):
    pytest.importorskip("numpy")
    state = tmp_path / "my index"
    asked = f"ragnaroq index {root} --state-dir {shlex.quote(str(state))}"
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(root, state)
    assert str(caught.value) == f"{root}: no {state}/manifest.json; run: {asked}"
    (root / "wrong.json").write_text("{", encoding="utf8")
    main(["index", str(root), "--ocr", "none", "--state-dir", str(state)])
    assert f"ragnaroq status {root} --state-dir {shlex.quote(str(state))} says why" in capsys.readouterr().err
    update_index(root, HashingEmbedder(), state_dir=state)
    with pytest.raises(ValueError) as failed:
        search(root, "invoice", retriever="vector", state_dir=state, embedder=LocalEmbedder())
    assert f"run: {asked} --embed" in str(failed.value)
    (state / "index/keyword.sqlite").unlink()
    found = status.look(root, state)
    assert found.state_dir == str(state)
    assert f"keyword index: none, so each search reads every chunk; run: {asked}" in status.lines(found)
    (state / "chunks.jsonl").unlink()
    with pytest.raises(FolderNotIndexed) as caught:
        ServedFolder.open(root, state)
    assert str(caught.value).startswith(f"{root}: {state}/chunks.jsonl cannot be read")


def test_the_vector_index_is_beside_the_chunks(root, state):
    pytest.importorskip("numpy")
    run(root, state_dir=state)
    embedder = HashingEmbedder()
    chunks = len((state / "chunks.jsonl").read_text(encoding="utf8").splitlines())
    assert update_index(root, embedder, state_dir=state).embedded == chunks
    assert load_index(root, embedder.key, state_dir=state).ids and load_index(root, embedder.key) is None
    result = search(root, "invoice", retriever="hybrid", embedder=embedder, state_dir=state)
    assert (result.retriever, result.covered) == ("hybrid", chunks)
    (index,) = status.look(root, state).vector_indexes
    assert (index.key, index.covered) == (embedder.key, chunks)
    assert not (root / STATE).exists()


def test_a_link_for_the_index_is_followed_only_where_a_person_gave_it(root, state, tmp_path):
    pytest.importorskip("numpy")
    run(root, state_dir=state)
    (tmp_path / "link").symlink_to(state)
    assert update_index(root, HashingEmbedder(), state_dir=tmp_path / "link").embedded
    (root / STATE).symlink_to(state)
    before = tree(state)
    for go in (run, lambda root: update_index(root, HashingEmbedder())):
        with pytest.raises((FolderError, OSError)):
            go(root)
    assert tree(state) == before


def test_a_run_without_embed_names_the_index_that_it_left_behind(root, state, capsys):
    pytest.importorskip("numpy")
    run(root, state_dir=state)
    update_index(root, HashingEmbedder(), state_dir=state)
    small(root, **{"new.md": "# New\n\nMore words.\n"})
    main(["index", str(root), "--ocr", "none", "--state-dir", str(state)])
    assert (
        f"the vector index hashing-64 in {state}/index/ was not brought up to date" in capsys.readouterr().err
    )


def test_an_open_folder_follows_the_runs_and_reads_its_documents(root, state):
    run(root, state_dir=state)
    served = ServedFolder.open(root, state)
    assert (served.root, served.state_dir) == (root, state)
    assert served.document_page("note.md").lines[0][1] == "A note"
    assert served.fresh() is served
    small(root, **{"new.md": "# New\n\nMore words.\n"})
    run(root, state_dir=state)
    for again in (served.fresh(), pickle.loads(pickle.dumps(served))):
        assert [document["path"] for document in again.documents] == ["new.md", "note.md", "rates.csv"]


def test_the_folder_itself_need_not_be_there_to_be_searched(root, state, tmp_path):
    """A server needs only the index."""
    run(root, state_dir=state)
    root.rename(tmp_path / "gone away")
    assert ServedFolder.open(root, state).document_page("note.md").lines
    assert search(tmp_path / "nowhere", "invoice", state_dir=state).hits


def test_the_server_opens_the_state_dir(root, state, monkeypatch):
    served = []
    monkeypatch.setattr(
        "ragnaroq.serve.mcp.run_stdio",
        lambda where, embedder_factory=None, state_dir=None: served.append(
            (where, state_dir, embedder_factory())
        ),
    )
    assert main(["serve", str(root), "--state-dir", str(state)]) == 0
    ((where, state_dir, embedder),) = served
    assert (where, state_dir) == (root, str(state))
    assert embedder._fetch().startswith(f"ragnaroq index {root} --state-dir {state} --embed")


def test_the_server_answers_from_the_state_dir(root, state):
    pytest.importorskip("mcp")
    from test_serve_mcp import Client, anyio, build_server, result

    run(root, state_dir=state)

    async def ask():
        async with Client(build_server(root, state_dir=state)) as client:
            return await client.call_tool("list_documents", {})

    assert [one["path"] for one in result(anyio.run(ask))["documents"]] == ["note.md", "rates.csv"]


def test_the_state_dir_given_for_the_folder_says_what_to_give(root, state):
    run(root, state_dir=state)
    for given in (state, state / "files"):
        with pytest.raises(FolderNotIndexed) as caught:
            ServedFolder.open(given)
        assert str(caught.value) == (
            f"{given} is inside the index ragnaroq keeps for a folder; give that folder and its index instead: "
            f"{os.path.realpath(root)} --state-dir {state}"
        )


def test_the_settings_file_is_still_the_one_of_the_folder(root, state):
    small(root, **{"ragnaroq.toml": '[index]\nocr = "none"\nexclude = ["*.csv"]\n'})
    assert main(["index", str(root), "--state-dir", str(state)]) == 0
    manifest = json.loads((state / "manifest.json").read_text(encoding="utf8"))
    assert manifest["settings"]["exclude"] == ["*.csv"]
    assert str(Path(state)) not in (state / "manifest.json").read_text(
        encoding="utf8"
    )  # a place, not a setting
