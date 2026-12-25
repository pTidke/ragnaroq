"""The vector index beside the chunks: one vector per chunk in `.ragnaroq/index/<key>/`, made by the embedding
model only for the texts it has not embedded before, and swapped in whole. The tests run on the hashing
embedder (numpy, no model), and one, marked `model`, on the default model where its files are."""

import errno
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
from fakes_embed import model_folder

from ragnaroq import Config, __version__, cli, folder
from ragnaroq.cli import main
from ragnaroq.folder import STATE, FolderError
from ragnaroq.serve import FolderNotIndexed
from ragnaroq.serve import index as vector_index
from ragnaroq.serve.embed import CANDIDATES, DEFAULT, EmbedPin, LocalEmbedder
from ragnaroq.serve.index import INDEX_VERSION, IndexUpdate, VectorIndex, load_index, update_index

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

FILES = {
    "lease.md": (
        "# Lease\n\n## Rent\n\nThe tenant pays the rent on the first day of each month.\n\n"
        "## Repairs\n\nThe landlord repairs the roof and the outside walls.\n"
    ),
    "notice.md": "# Notice\n\nReturns for the year are due by the end of July.\n",
    "fund/report.md": (
        "# Fund\n\nThe fund invests in government bonds and cash.\n\n"
        "Interest is paid twice a year, in June and December.\n"
    ),
    "rates.csv": "band,rate\nbasic,20\nhigher,40\n",
}
LATER = "# Notice\n\nReturns for the year are now due by the end of August.\n"  # notice.md, changed
KEY = "hashing-64"  # the hashing embedder's key
FILE_NAMES = ["index.json", "rows.jsonl", "vectors.f32"]


def index(root):
    return folder.index(root, Config(), engines=[])


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "folder"
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    index(root)
    return root


@pytest.fixture
def hashing():
    pytest.importorskip("numpy")
    from fakes_embed import HashingEmbedder

    return HashingEmbedder()


def chunks(root) -> list[dict]:
    lines = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    return [json.loads(line) for line in lines]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def stored(root, key=KEY) -> dict[str, bytes]:
    """The files of the vector index of `key`, by name."""
    return {path.name: path.read_bytes() for path in sorted((root / STATE / "index" / key).iterdir())}


def listed(root) -> list[str]:
    """What `.ragnaroq/index/` holds beside the keyword index, which every index run leaves there."""
    return sorted(set(os.listdir(root / STATE / "index")) - {"keyword.sqlite"})


def outside_the_index(root) -> dict[str, tuple[bytes, int]]:
    """Every file under `.ragnaroq/` but in `index/`, with its bytes and modification time."""
    state = root / STATE
    return {
        str(path.relative_to(state)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(state.rglob("*"))
        if path.is_file() and path.relative_to(state).parts[0] != "index"
    }


def as_cli_embedder(monkeypatch, embedder) -> list[tuple]:
    """Make the command line build `embedder` (with a check that passes) in place of the local model; the
    switches it was built with are listed in the list returned."""
    asked = []

    def local(model_dir=None, download=False, pin=DEFAULT):
        asked.append((model_dir, download, pin))
        embedder.check = lambda: None
        return embedder

    monkeypatch.setattr(cli, "LocalEmbedder", local)
    return asked


# --- updates -----------------------------------------------------------------------------------------------


def test_first_update_embeds_every_chunk(root, hashing):
    import numpy as np

    made = chunks(root)
    texts = [chunk["embedding_text"] for chunk in made]
    assert len(set(texts)) == len(texts) > 3
    seen = []
    update = update_index(root, hashing, progress=seen.append)
    assert isinstance(update, IndexUpdate) and update.seconds >= 0
    assert (update.key, update.embedded, update.reused, update.dropped) == (KEY, len(made), 0, 0)
    assert hashing.passages == [texts]  # each text once, in chunk order
    assert seen == [f"embedded {len(made)} of {len(made)} texts"]
    assert listed(root) == [KEY]
    files = stored(root)
    assert list(files) == FILE_NAMES
    assert INDEX_VERSION == "1"
    assert json.loads(files["index.json"]) == {
        "index_version": "1",
        "key": KEY,
        "repo": None,  # the hashing embedder has no pin
        "revision": None,
        "pooling": None,
        "query_prefix": None,
        "passage_prefix": None,
        "max_tokens": None,
        "dims": 64,
        "rows": len(made),
        "chunks_sha256": hashlib.sha256((root / STATE / "chunks.jsonl").read_bytes()).hexdigest(),
        "ragnaroq": __version__,
    }
    assert [json.loads(line) for line in files["rows.jsonl"].splitlines()] == [
        {"id": chunk["id"], "text_sha256": digest(chunk["embedding_text"])} for chunk in made
    ]
    vectors = hashing.embed_passages(texts)
    assert files["vectors.f32"] == vectors.astype("<f4").tobytes()  # raw little-endian float32, row by row

    loaded = load_index(root, KEY)
    assert isinstance(loaded, VectorIndex) and loaded.key == KEY
    assert loaded.ids == [chunk["id"] for chunk in made]
    assert loaded.text_sha == [digest(text) for text in texts]
    assert loaded.row_of == {chunk["id"]: row for row, chunk in enumerate(made)}
    assert loaded.vectors.dtype == np.float32 and loaded.vectors.shape == (len(made), 64)
    assert loaded.vectors.tobytes() == vectors.tobytes()
    assert load_index(root, "another-model") is None


def test_a_text_that_two_chunks_share_is_embedded_once(root, hashing):
    shutil.copy(root / "notice.md", root / "copy.md")
    index(root)
    made = chunks(root)
    texts = [chunk["embedding_text"] for chunk in made]
    assert len(set(texts)) == len(texts) - 1
    update = update_index(root, hashing)
    assert (update.embedded, update.reused, update.dropped) == (len(made), 0, 0)
    assert hashing.passages == [list(dict.fromkeys(texts))]
    loaded = load_index(root, KEY)
    first, second = (row for row, text in enumerate(texts) if texts.count(text) == 2)
    assert loaded.vectors[first].tobytes() == loaded.vectors[second].tobytes()
    assert loaded.ids[first] != loaded.ids[second]


def test_second_update_embeds_nothing(root, hashing):
    update_index(root, hashing)
    before = stored(root)
    update = update_index(root, hashing)
    assert (update.embedded, update.reused, update.dropped) == (0, len(chunks(root)), 0)
    assert len(hashing.passages) == 1  # the model is not asked again
    assert stored(root) == before


def test_a_chunk_whose_id_changed_but_text_did_not_is_reused(root, hashing):
    update_index(root, hashing)
    old = load_index(root, KEY)
    (root / "notice.md").rename(root / "z-notice.md")  # new chunk ids, the same texts, a new order
    index(root)
    made = chunks(root)
    update = update_index(root, hashing)
    assert (update.embedded, update.reused, update.dropped) == (0, len(made), 0)
    assert len(hashing.passages) == 1
    new = load_index(root, KEY)
    assert new.ids == [chunk["id"] for chunk in made] and set(new.ids) - set(old.ids)
    assert sorted(new.text_sha) == sorted(old.text_sha) and new.text_sha != old.text_sha
    for row, sha in enumerate(new.text_sha):
        assert new.vectors[row].tobytes() == old.vectors[old.text_sha.index(sha)].tobytes()


def test_removed_chunks_are_dropped(root, hashing):
    update_index(root, hashing)
    gone = {chunk["id"] for chunk in chunks(root) if chunk["metadata"]["path"] == "fund/report.md"}
    assert gone
    (root / "fund" / "report.md").unlink()
    index(root)
    made = chunks(root)
    update = update_index(root, hashing)
    assert (update.embedded, update.reused, update.dropped) == (0, len(made), len(gone))
    loaded = load_index(root, KEY)
    assert loaded.ids == [chunk["id"] for chunk in made] and not gone & set(loaded.ids)
    assert loaded.vectors.shape == (len(made), 64)


@pytest.mark.parametrize("model", ["hashing", pytest.param(DEFAULT, marks=pytest.mark.model)])
def test_two_builds_are_byte_identical(root, model):
    if model == "hashing":
        pytest.importorskip("numpy")
        from fakes_embed import HashingEmbedder

        def embedder():
            return HashingEmbedder()
    else:
        files = model_folder(model)

        def embedder():
            return LocalEmbedder(model_dir=str(files), pin=model)

    first = update_index(root, embedder())
    built = stored(root, first.key)
    shutil.rmtree(root / STATE / "index")
    second = update_index(root, embedder())
    assert (first.key, first.embedded, second.embedded) == (second.key, len(chunks(root)), len(chunks(root)))
    assert stored(root, second.key) == built
    if model != "hashing":
        pin, meta = CANDIDATES[model], json.loads(built["index.json"])
        assert (meta["repo"], meta["revision"], meta["dims"]) == (pin.repo, pin.revision, pin.dims)


def test_a_killed_update_leaves_the_last_index(root, hashing, monkeypatch):
    update_index(root, hashing)
    before = stored(root)
    old = load_index(root, KEY)
    (root / "notice.md").write_text(LATER, encoding="utf8")
    index(root)
    swap = vector_index._swap

    def killed(*args):
        raise KeyboardInterrupt  # stopped as the new index was about to go in

    monkeypatch.setattr(vector_index, "_swap", killed)
    with pytest.raises(KeyboardInterrupt):
        update_index(root, hashing)
    assert stored(root) == before and listed(root) == [KEY]
    kept = load_index(root, KEY)
    assert (kept.ids, kept.text_sha) == (old.ids, old.text_sha)
    assert kept.vectors.tobytes() == old.vectors.tobytes()

    # A kill leaves its half-written folder behind; the next update clears it.
    part = root / STATE / "index" / f".{KEY}.part"
    part.mkdir()
    (part / "vectors.f32").write_bytes(b"half")
    monkeypatch.setattr(vector_index, "_swap", swap)
    update = update_index(root, hashing)
    assert (update.embedded, update.reused, update.dropped) == (1, len(chunks(root)) - 1, 1)
    assert hashing.passages[-1] == [
        chunk["embedding_text"] for chunk in chunks(root) if "August" in chunk["text"]
    ]
    assert listed(root) == [KEY] and load_index(root, KEY).ids == [chunk["id"] for chunk in chunks(root)]


def test_an_update_swaps_in_a_whole_new_folder(root, hashing):
    update_index(root, hashing)
    where = root / STATE / "index" / KEY
    first = os.stat(where).st_ino
    (root / "notice.md").write_text(LATER, encoding="utf8")
    index(root)
    assert update_index(root, hashing).embedded == 1
    assert os.stat(where).st_ino != first  # exchanged with the old folder in one step, not refilled
    assert listed(root) == [KEY]


def test_where_folders_cannot_be_swapped_a_killed_update_leaves_no_index_never_a_mix(
    root, hashing, monkeypatch
):
    update_index(root, hashing)
    monkeypatch.setattr(vector_index, "_exchange", lambda parent, first, second: False)
    (root / "notice.md").write_text(LATER, encoding="utf8")  # as many rows, one of them new
    index(root)
    replace, moved = os.replace, []

    def killed_after_one(source, target, **kwargs):
        if moved:
            raise KeyboardInterrupt
        moved.append(source)
        replace(source, target, **kwargs)

    monkeypatch.setattr(os, "replace", killed_after_one)
    with pytest.raises(KeyboardInterrupt):
        update_index(root, hashing)
    monkeypatch.setattr(os, "replace", replace)
    # index.json went out first, so the old one never stands beside the new rows.
    assert moved == ["rows.jsonl"] and load_index(root, KEY) is None
    update = update_index(root, hashing)
    assert update.embedded == len(chunks(root)) and listed(root) == [KEY]
    assert load_index(root, KEY).ids == [chunk["id"] for chunk in chunks(root)]


def test_where_folders_cannot_be_swapped_the_files_are_replaced_one_by_one(root, hashing, monkeypatch):
    from fakes_embed import HashingEmbedder

    update_index(root, hashing)
    monkeypatch.setattr(vector_index, "_exchange", lambda parent, first, second: False)
    (root / "notice.md").write_text(LATER, encoding="utf8")
    index(root)
    update = update_index(root, hashing)
    assert (update.embedded, update.dropped) == (1, 1) and listed(root) == [KEY]
    updated = stored(root)
    shutil.rmtree(root / STATE / "index")
    update_index(root, HashingEmbedder())
    assert stored(root) == updated  # what a build from scratch writes
    assert load_index(root, KEY).ids == [chunk["id"] for chunk in chunks(root)]


def test_a_load_that_races_an_update_reads_one_whole_index(root, hashing, monkeypatch):
    update_index(root, hashing)
    (root / "rates.csv").unlink()
    index(root)
    read = Path.read_bytes
    raced = []

    def racing(path):
        if path.name == "rows.jsonl" and not raced:
            raced.append(path)
            update_index(root, hashing)  # the new index goes in after the old index.json was read
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", racing)
    loaded = load_index(root, KEY)
    assert raced and loaded is not None
    assert loaded.ids == [chunk["id"] for chunk in chunks(root)] and len(loaded.vectors) == len(loaded.ids)


def test_load_index_is_none_for_an_index_that_is_missing_of_another_version_or_key_or_cut(root, hashing):
    assert load_index(root, KEY) is None
    update_index(root, hashing)
    files = stored(root)
    where = root / STATE / "index" / KEY
    meta = json.loads(files["index.json"])
    broken = [
        ("index.json", json.dumps({**meta, "index_version": "2"}).encode()),
        ("index.json", json.dumps({**meta, "key": "hashing-65"}).encode()),
        ("index.json", b"{"),
        ("rows.jsonl", b"\n".join(files["rows.jsonl"].splitlines()[1:])),
        ("vectors.f32", files["vectors.f32"][:-4]),
    ]
    for name, data in broken:
        (where / name).write_bytes(data)
        assert load_index(root, KEY) is None, name
        (where / name).write_bytes(files[name])
    assert load_index(root, KEY) is not None
    for name in FILE_NAMES:
        (where / name).unlink()
        assert load_index(root, KEY) is None, name
        (where / name).write_bytes(files[name])
    assert load_index(root, f"../index/{KEY}") is None  # a key is a name inside index/, never a path


def test_index_json_records_the_pin(root, hashing, monkeypatch):
    pin = EmbedPin(
        repo="Acme/Tiny-Embed",
        revision="0123456789abcdef0123456789abcdef01234567",
        files={},
        size="1.0 GB",
        pooling="mean",
        query_prefix="query: ",
        passage_prefix="passage: ",
        max_tokens=16,
        dims=64,
    )
    monkeypatch.setitem(CANDIDATES, "tiny", pin)
    embedder = LocalEmbedder(pin="tiny")
    monkeypatch.setattr(embedder, "embed_passages", hashing.embed_passages)
    update = update_index(root, embedder)
    meta = json.loads(stored(root, embedder.key)["index.json"])
    assert update.key == meta["key"] == embedder.key
    shown = ("repo", "revision", "pooling", "query_prefix", "passage_prefix", "max_tokens", "dims")
    assert {name: meta[name] for name in shown} == {
        "repo": "Acme/Tiny-Embed",
        "revision": "0123456789abcdef0123456789abcdef01234567",
        "pooling": "mean",
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "max_tokens": 16,
        "dims": 64,
    }


@pytest.mark.parametrize("fault", ["a row short", "a number short"])
def test_an_embedder_that_gives_the_wrong_shape_stops_the_update(root, hashing, monkeypatch, capsys, fault):
    update_index(root, hashing)
    before = stored(root)
    (root / "notice.md").write_text(LATER, encoding="utf8")
    index(root)
    full = hashing.embed_passages
    cut = (lambda texts: full(texts)[:-1]) if fault == "a row short" else (lambda texts: full(texts)[:, :-1])
    monkeypatch.setattr(hashing, "embed_passages", cut)
    with pytest.raises(ValueError) as caught:
        update_index(root, hashing)
    message = str(caught.value)
    assert "\n" not in message and "(1, 64)" in message and "not changed" in message
    assert stored(root) == before and listed(root) == [KEY]

    as_cli_embedder(monkeypatch, hashing)
    assert main(["index", str(root), "--ocr", "none", "--embed"]) == 1
    errors = [
        json.loads(line)["error"] for line in capsys.readouterr().err.splitlines() if line.startswith("{")
    ]
    assert errors == [message]
    assert stored(root) == before


def test_an_update_needs_an_indexed_folder_and_no_index_run_under_way(root, hashing, tmp_path):
    import fcntl

    bare = tmp_path / "bare"
    bare.mkdir()
    with pytest.raises(FolderNotIndexed) as caught:
        update_index(bare, hashing)
    assert "\n" not in str(caught.value) and str(caught.value).endswith(f"run: ragnaroq index {bare}")
    assert not (bare / STATE).exists()
    held = os.open(root / STATE / "lock", os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)  # as an index run holds it
        with pytest.raises(FolderError, match="already running"):
            update_index(root, hashing)
    finally:
        os.close(held)
    assert listed(root) == []
    assert update_index(root, hashing).embedded == len(chunks(root))


@pytest.mark.parametrize("code", [errno.EWOULDBLOCK, errno.ENOLCK], ids=["held", "refused"])
def test_an_update_that_cannot_take_the_lock_stops_as_an_index_run_does(root, hashing, monkeypatch, code):
    import fcntl

    def flock(fd, operation):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(fcntl, "flock", flock)
    open_before = len(os.listdir("/dev/fd"))
    with pytest.raises(FolderError) as by_run:
        index(root)
    with pytest.raises(FolderError) as by_update:
        update_index(root, hashing)
    assert len(os.listdir("/dev/fd")) == open_before  # the lock file is closed again
    assert str(by_update.value) == str(by_run.value)
    assert str(by_run.value) == (
        "Another ragnaroq index is already running on this folder; wait for it to finish."
        if code == errno.EWOULDBLOCK
        else f"The folder could not be locked ({os.strerror(code)})."
    )
    assert listed(root) == []


def test_an_update_opens_the_lock_for_writing_and_creates_nothing(root, hashing, monkeypatch):
    # An NFS client takes an exclusive flock only on a file open for writing.
    opened = []
    real = os.open

    def recording(path, flags, *args, **kwargs):
        if str(path).endswith(f"{STATE}/lock"):
            opened.append(flags)
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(vector_index.os, "open", recording)
    before = (root / STATE / "lock").read_bytes()
    update_index(root, hashing)
    [flags] = opened
    assert flags & os.O_ACCMODE == os.O_RDWR and not flags & os.O_CREAT
    assert (root / STATE / "lock").read_bytes() == before


@pytest.mark.parametrize("planted", ["fifo", "folder"])
def test_a_lock_that_is_not_a_file_stops_the_update(root, hashing, planted):
    lock = root / STATE / "lock"
    lock.unlink()
    if planted == "fifo":
        os.mkfifo(lock)
    else:
        lock.mkdir()
    open_before = len(os.listdir("/dev/fd"))
    with pytest.raises(FolderError) as caught:
        update_index(root, hashing)
    assert str(caught.value) == f"The folder could not be locked ({STATE}/lock is not a file)."
    assert len(os.listdir("/dev/fd")) == open_before  # nothing left open
    assert listed(root) == []


# --- the command line --------------------------------------------------------------------------------------


def test_index_says_where_it_cannot_run_before_any_model_is_checked(tmp_path, monkeypatch, capsys):
    checked = []

    class Stub:
        def __init__(self, **kwargs):
            pass

        def check(self):
            checked.append(True)  # on a real system: torch imported, and the model downloaded

    monkeypatch.setattr(cli, "LocalEmbedder", Stub)
    monkeypatch.delattr(os, "fwalk")  # as on a system index does not run on
    (tmp_path / "notes.md").write_text("# Notes\n", encoding="utf8")
    assert main(["index", str(tmp_path), "--ocr", "none", "--embed", "--embed-download"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and json.loads(captured.err) == {
        "error": "ragnaroq index works on Linux and macOS only in this version."
    }
    assert checked == [] and not (tmp_path / STATE).exists()


def test_index_without_embed_says_when_a_vector_index_falls_behind(root, hashing, monkeypatch, capsys):
    from fakes_embed import HashingEmbedder

    class AsE5(HashingEmbedder):
        key = LocalEmbedder(pin="multilingual-e5-small").key

    update_index(root, hashing)  # an index of no candidate model
    update_index(root, AsE5())
    assert main(["index", str(root), "--ocr", "none"]) == 0  # nothing new: nothing to say
    assert "vector index" not in capsys.readouterr().err
    (root / "notice.md").write_text(LATER, encoding="utf8")
    assert main(["index", str(root), "--ocr", "none"]) == 0
    said = [line for line in capsys.readouterr().err.splitlines() if "vector index" in line]
    assert said == [
        f"the vector index {KEY} in {STATE}/index/ was not brought up to date: new and changed chunks rank by "
        "BM25 only until it is updated",
        f"the vector index of multilingual-e5-small in {STATE}/index/ was not brought up to date: new and "
        f"changed chunks rank by BM25 only until: ragnaroq index {root} --embed --embed-model "
        "multilingual-e5-small",
    ]
    # With --embed, the index of the model asked for is brought up to date, and nothing is said.
    asked = as_cli_embedder(monkeypatch, AsE5())
    (root / "notice.md").write_text(FILES["notice.md"], encoding="utf8")
    assert (
        main(["index", str(root), "--ocr", "none", "--embed", "--embed-model", "multilingual-e5-small"]) == 0
    )
    assert asked and "was not brought up to date" not in capsys.readouterr().err


def test_index_embed_lists_no_chunk_in_changes_json(root, hashing, monkeypatch, capsys):
    asked = as_cli_embedder(monkeypatch, hashing)
    state = root / STATE
    assert main(["index", str(root), "--ocr", "none"]) == 0
    capsys.readouterr()
    plain = json.loads((state / "changes.json").read_bytes())
    assert not any(plain[name] for name in ("chunks_added", "chunks_changed", "chunks_removed"))
    kept = {name: (state / name).read_bytes() for name in ("chunks.jsonl", "manifest.json", "metadata.json")}

    assert main(["index", str(root), "--ocr", "none", "--embed", "--embed-models", "models"]) == 0
    captured = capsys.readouterr()
    assert json.loads((state / "changes.json").read_bytes()) == {**plain, "run": plain["run"] + 1}
    assert {name: (state / name).read_bytes() for name in kept} == kept
    assert asked == [("models", False, DEFAULT)]
    count = len(chunks(root))
    summary = json.loads(captured.out)
    assert summary["changes"]["chunks_added"] == 0
    assert summary["embed"] == {
        "key": KEY,
        "embedded": count,
        "reused": 0,
        "dropped": 0,
        "seconds": summary["embed"]["seconds"],
    }
    assert re.search(rf"^embedded {count}, reused 0, dropped 0 in \d+\.\d s$", captured.err, re.M)
    assert load_index(root, KEY).ids == [chunk["id"] for chunk in chunks(root)]

    # The update itself writes nothing outside .ragnaroq/index/.
    before = outside_the_index(root)
    assert update_index(root, hashing).reused == count
    assert outside_the_index(root) == before


def test_quiet_leaves_out_the_progress_of_the_embedding(root, hashing, monkeypatch, capsys):
    as_cli_embedder(monkeypatch, hashing)
    assert main(["index", str(root), "--ocr", "none", "--embed", "--quiet"]) == 0
    printed = capsys.readouterr()
    assert printed.err == "" and json.loads(printed.out)["embed"]["embedded"] == len(chunks(root))


def test_a_closed_stderr_does_not_stop_the_embedding(root, hashing, monkeypatch, capsys):
    class Closed:
        def write(self, text):
            raise BrokenPipeError(32, "Broken pipe")

        def flush(self):
            pass

    as_cli_embedder(monkeypatch, hashing)
    monkeypatch.setattr(sys, "stderr", Closed())
    assert main(["index", str(root), "--ocr", "none", "--embed"]) == 0
    assert json.loads(capsys.readouterr().out)["embed"]["embedded"] == len(chunks(root))


def test_cli_index_embed_without_model_files_exits_1_before_writing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setattr(LocalEmbedder, "_libraries", staticmethod(lambda: (object(), object(), object())))
    root = tmp_path / "folder"
    root.mkdir()
    (root / "notice.md").write_text(FILES["notice.md"], encoding="utf8")
    for models in ([], ["--embed-models", str(tmp_path / "none")]):
        assert main(["index", str(root), "--ocr", "none", "--embed", *models]) == 1
        captured = capsys.readouterr()
        error = json.loads(captured.err)["error"]
        assert captured.out == "" and "--embed-download" in error and CANDIDATES[DEFAULT].size in error
        assert not (root / STATE).exists()  # said before a file is read or anything is written

    # Without --embed, the embedding switches change nothing, and say so.
    said = "--embed-model, --embed-models and --embed-download have no effect without --embed."
    assert main(["index", str(root), "--ocr", "none", "--embed-models", str(tmp_path / "none")]) == 0
    assert said in capsys.readouterr().err
    assert main(["index", str(root), "--ocr", "none", "--embed-model", "multilingual-e5-small"]) == 0
    assert said in capsys.readouterr().err
    assert listed(root) == []


def test_index_embed_builds_the_index_of_the_model_asked_for(root, hashing, monkeypatch, capsys):
    asked = as_cli_embedder(monkeypatch, hashing)
    assert (
        main(["index", str(root), "--ocr", "none", "--embed", "--embed-model", "multilingual-e5-small"]) == 0
    )
    assert asked == [(None, False, "multilingual-e5-small")]
    assert json.loads(capsys.readouterr().out)["embed"]["key"] == KEY
