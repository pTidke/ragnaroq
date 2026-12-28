"""The keyword index on disk: a search answered from it is, to the bit, the one answered from memory, and an
index that is not of the folder's chunks, or that is damaged, is never what a search answers from."""

import contextlib
import copy
import errno
import hashlib
import inspect
import io
import itertools
import json
import os
import pickle
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

import pytest
from folder_parts import inside, patch_inside

from ragnaroq import Config, folder, keyword, search
from ragnaroq.chunkeval import bm25
from ragnaroq.folder import STATE
from ragnaroq.jsonl import read_rows
from ragnaroq.serve import Filters, FolderNotIndexed, ServedFolder
from ragnaroq.serve import folder as serve_folder
from ragnaroq.serve.filters import LIST_KEYS, STATUSES

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

REFERENCES = Path(__file__).parent.parent / "references"
TUNING = REFERENCES / "names" / "tuning"
QUESTIONS = REFERENCES / "retrieval" / "tuning.questions.jsonl"
GENERATED = REFERENCES / "chunking" / "generated"
ASKED = (
    "the fee of the contractor",
    "rate",
    "notice period of schedule 2",
    "the the of",
    "Straße 1",
    "nothing",
)
FILES = {
    "notes.md": "# Notes\n\nThe invoice total is due on 2026-03-01.\n\n## Terms\n\nPayment within thirty days.\n",
    "data.csv": "item,amount\npaper,12\nink,30\n",
    "other/invoice.md": "# Invoice 7\n\nThis invoice lists the invoice total for paper and its date.\n",
    "hindi.md": "# सूचना\n\nआयकर की अंतिम तिथि 31 जुलाई है।\n",
}


def make(root: Path) -> Path:
    for name, text in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf8")
    index(root)
    return root


def index(root: Path):
    return folder.index(root, Config(), engines=[])


def stored(root: Path) -> Path:
    return root / STATE / "index" / "keyword.sqlite"


def rewrite(root: Path, change) -> None:
    """`change` applied to each chunk of the folder, and the keyword index made again from the result."""
    path = root / STATE / "chunks.jsonl"
    chunks = [row for _, row in read_rows(path)]
    for number, chunk in enumerate(chunks):
        change(number, chunk)
    put(path, "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks).encode())
    remake(root)


def remake(root: Path) -> None:
    made = root / STATE / "made.sqlite"
    with open(root / STATE / "chunks.jsonl", "rb") as chunks:
        keyword.write(chunks, made)
    os.replace(made, stored(root))


def put(path: Path, data: bytes) -> None:
    """`data` in the place of the file `path`, as a run puts it there: a new file, moved in."""
    part = path.with_name(path.name + ".new")
    part.write_bytes(data)
    os.replace(part, path)


def in_memory(root: Path) -> ServedFolder:
    """The folder as it is served when it has no keyword index."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("ragnaroq.serve.folder.open_stored", lambda *_: None)
        served = ServedFolder.open(root)
    assert not served.on_disk
    return served


def on_disk(root: Path) -> ServedFolder:
    served = ServedFolder.open(root)
    assert served.on_disk
    return served


@pytest.fixture(scope="module")
def varied(tmp_path_factory):
    """The generated files, indexed: seven formats, and chunks of every kind. Some are given names, and some
    another status, so that each filter lets some of them through."""
    root = tmp_path_factory.mktemp("keyword") / "varied"
    shutil.copytree(GENERATED, root)
    index(root)

    def change(number: int, chunk: dict) -> None:
        metadata = chunk["metadata"]
        if number % 7 == 0:
            metadata["status"] = "blocked"
        if number % 3 == 0:
            metadata["issuer"] = ["Acme Ltd"] if number % 2 else ["Acme Ltd", "ACME LTD"]
        if number % 5 == 0:
            metadata["parties"] = ["Lark Homes Ltd", "Dana Reed"]
        if number % 4 == 0:
            metadata["terms"] = [*metadata["terms"], "Straße" if number % 8 else "STRASSE"]

    rewrite(root, change)
    return root


@pytest.fixture
def root(tmp_path):
    return make(tmp_path / "folder")


# ------------------------------------------------------------------------------------------- the same answers


def test_the_stored_index_gives_the_scores_of_bm25(tmp_path):
    root = tmp_path / "tuning"
    shutil.copytree(TUNING, root)
    index(root)
    disk, memory = on_disk(root), in_memory(root)
    whole = bm25.BM25([chunk["embedding_text"] for chunk in memory.chunks])
    everything = list(range(len(memory.chunks)))
    questions = [row["question"] for _, row in read_rows(QUESTIONS)]
    found = 0
    for question in questions:
        ranked = disk.top(question, 50, everything)
        assert ranked == whole.top(question, 50, everything)  # the scores equal to the bit, not only close
        assert list(itertools.islice(disk.walk(question, everything), 50)) == ranked
        assert list(memory.walk(question, everything[::3])) == list(disk.walk(question, everything[::3]))
        assert search(disk, question, 50, retriever="bm25") == search(memory, question, 50, retriever="bm25")
        found += len(ranked)
    assert len(questions) > 20 and found > 1000  # the comparison means something
    assert disk.on_disk


def some_filters(chunks: list[dict]) -> list[dict]:
    """Filters that let some of `chunks` through and not others, a few for each key."""
    metadata = [chunk["metadata"] for chunk in chunks]
    paths = sorted({each["path"] for each in metadata})
    held = [
        {"status": STATUSES},
        {"status": ("blocked",)},
        {"path": paths[1]},
        {"path": "*.docx"},
        {"path": "[a-m]*"},
        {"path": "nowhere/"},
        {"date_from": 20260301},
        {"date_to": 20260331},
        {"date_from": 20260110, "date_to": 20260412},
        {"kind": ("table", "definition")},
        {"file_type": (metadata[0]["file_type"],)},
        {"file_type": ("odt",)},
        {"terms": ("strasse",)},  # both spellings, whatever their case
    ]
    for key in LIST_KEYS:
        values = sorted(
            {value for each in metadata for value in each[key] if value}, key=lambda v: (len(v), v)
        )
        held.append({key: (values[0],)})
        held.append({key: (values[-1].upper(), values[len(values) // 2].lower())})
        held.append({key: ("",)})  # a chunk with no value has "" in its list, and no filter means that
    return held


def test_filters_give_the_same_hits_as_in_memory(varied):
    disk, memory = on_disk(varied), in_memory(varied)
    singles = some_filters(memory.chunks)
    pairs = [one | two for one, two in itertools.combinations(singles, 2) if not one.keys() & two.keys()]
    some = 0
    for fields in singles + pairs:
        filters = Filters(**fields)
        allowed = [n for n, chunk in enumerate(memory.chunks) if filters.matches(chunk["metadata"])]
        assert disk.allowed(filters) == memory.allowed(filters) == allowed, fields
        some += 0 < len(allowed) < len(memory.chunks)
        for question in ASKED:
            given = {"k": 50, "filters": filters, "retriever": "bm25"}
            assert search(disk, question, **given) == search(memory, question, **given), (fields, question)
    assert some > 80  # these let some chunks through and keep others back
    assert disk.on_disk


def test_filters_with_a_test_of_their_own_are_asked(root):
    """As a program has that shows each user only some documents."""

    class Mine(Filters):
        def matches(self, metadata: dict) -> bool:
            return super().matches(metadata) and metadata["path"] != "notes.md"

    served, filters = on_disk(root), Mine()
    paths = [chunk["metadata"]["path"] for chunk in in_memory(root).chunks]
    assert served.allowed(filters) == [place for place, path in enumerate(paths) if path != "notes.md"]


def test_a_filter_value_that_utf8_cannot_write_matches_nothing(varied):
    disk = on_disk(varied)
    for fields in ({"path": "\udcff"}, {"kind": ("\udcff",)}, {"terms": ("\udcff",)}):
        assert disk.allowed(Filters(**fields)) == in_memory(varied).allowed(Filters(**fields)) == []
    assert disk.place_of("\udcff") is None
    assert disk.on_disk


def test_the_server_answers_the_same_from_disk_and_from_memory(varied):
    from ragnaroq.serve import mcp

    disk, memory = on_disk(varied), in_memory(varied)
    assert mcp._documents(disk, {}) == mcp._documents(memory, {})
    for document in disk.documents:
        assert mcp._page(disk, document["path"], 0, 2_000) == mcp._page(memory, document["path"], 0, 2_000)
    for chunk_id in [chunk["id"] for chunk in memory.chunks]:
        for context in ("parent", "neighbours", "none"):
            assert mcp._chunk(disk, chunk_id, context) == mcp._chunk(memory, chunk_id, context)
    with pytest.raises(ValueError, match="is not a chunk of this folder"):
        mcp._chunk(disk, "nothing", "none")
    assert disk.on_disk


def test_the_words_are_kept_in_parts_and_give_the_same_scores(root, monkeypatch):
    before = on_disk(root)
    monkeypatch.setattr(keyword, "HELD", 5)  # postings in memory before they are written
    remake(root)
    with contextlib.closing(sqlite3.connect(stored(root))) as base:
        assert base.execute("SELECT max(part) FROM term").fetchone()[0] > 2
    after = on_disk(root)
    for query in ("invoice total", "the invoice is due", "आयकर", "paper paper ink"):
        assert after.top(query, 50, [0, 1, 2, 3, 4]) == before.top(query, 50, [0, 1, 2, 3, 4]) != []


def test_a_folder_with_no_chunks_is_searched(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    index(empty)
    served = on_disk(empty)
    result = search(served, "invoice", retriever="bm25")
    assert (result.hits, result.total) == ([], 0)
    assert served.documents == [] and not served.counts()


@pytest.mark.parametrize("name", ["od?d #na%20me", "नोट्स", "a&b=c;d", os.fsdecode(b"not utf8 \xff")])
def test_a_folder_name_with_uri_characters(tmp_path, name):
    try:
        root = make(tmp_path / name)
    except OSError:
        pytest.skip("this file system does not take the name")
    assert [hit.path for hit in search(on_disk(root), "invoice total").hits] == [
        "other/invoice.md",
        "notes.md",
    ]


# --------------------------------------------------------------------------------------- what a search reads


def test_a_folder_whose_path_is_too_long_for_sqlite(tmp_path):
    """It opens no file whose path has some 500 bytes, and a Devanagari letter has three."""
    root = make(tmp_path.joinpath(*["आयकर विभाग की सूचनाएँ"] * 9))
    assert len(os.fsencode(stored(root))) > 512
    assert search(on_disk(root), "payment", retriever="bm25") == search(
        in_memory(root), "payment", retriever="bm25"
    )
    before = os.stat(stored(root))
    index(root)
    assert os.path.samestat(os.stat(stored(root)), before)  # it is right, so the run leaves it


def test_search_reads_only_the_chunks_it_returns(root, monkeypatch):
    rows = []
    real = keyword.Stored.row
    monkeypatch.setattr(keyword.Stored, "row", lambda self, place: rows.append(place) or real(self, place))
    served = on_disk(root)
    result = search(served, "invoice total", 1, retriever="bm25")
    assert len(rows) == len(result.hits) == 1 and result.total == 5
    assert served.on_disk and "chunks" not in vars(served)
    chunks = served.chunks  # asked for, they are read, and the folder answers from them from then on
    assert not served.on_disk
    chunks[served.by_id[result.hits[0].id]]["metadata"]["status"] = "blocked"
    assert result.hits[0].id not in [hit.id for hit in search(served, "invoice total").hits]


def test_vectors_need_no_chunks_in_memory(root):
    pytest.importorskip("numpy")
    from fakes_embed import HashingEmbedder

    from ragnaroq.serve.index import update_index

    update_index(root, HashingEmbedder())
    disk, memory = on_disk(root), in_memory(root)
    for retriever in ("vector", "hybrid", "auto"):
        given = {"retriever": retriever, "embedder": HashingEmbedder()}
        assert search(disk, "invoice total", **given) == search(memory, "invoice total", **given)
    assert disk.on_disk


def test_several_threads_search_one_folder(varied):
    served = on_disk(varied)
    questions = [*ASKED, *(f"{one} {two}" for one, two in itertools.pairwise(ASKED))] * 20
    expected = {question: search(served, question, retriever="bm25") for question in set(questions)}
    wrong = []

    def ask(some):
        for question in some:
            if search(served, question, retriever="bm25") != expected[question]:
                wrong.append(question)

    threads = [threading.Thread(target=ask, args=(questions[at::4],)) for at in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert wrong == [] and served.on_disk


# --------------------------------------------------------------------------------- when it is not used


def sql(root: Path, *statements: str) -> None:
    """The statements run on the folder's keyword index, which is then whole: it was made so."""
    with contextlib.closing(sqlite3.connect(stored(root), isolation_level=None)) as base:
        for statement in statements:
            base.execute(statement)
    keyword._seal(stored(root))


def another_chunk(root, monkeypatch):
    path = root / STATE / "chunks.jsonl"
    put(path, path.read_bytes().replace(b"thirty days", b"twenty days"))


def another_format(root, monkeypatch):
    sql(root, "UPDATE about SET value = '0' WHERE name = 'format'")


def another_tokenizer(root, monkeypatch):
    monkeypatch.setattr(keyword, "TOKENS_VERSION", keyword.TOKENS_VERSION + "0")


def another_unicode(root, monkeypatch):
    monkeypatch.setattr(unicodedata, "unidata_version", "99.0.0")


def another_schema(root, monkeypatch):
    sql(root, "CREATE VIEW other AS SELECT 1")


def no_file(root, monkeypatch):
    stored(root).unlink()


def a_folder_in_its_place(root, monkeypatch):
    stored(root).unlink()
    stored(root).mkdir()


def a_pipe_in_its_place(root, monkeypatch):
    stored(root).unlink()
    os.mkfifo(stored(root))


def no_sqlite(root, monkeypatch):
    monkeypatch.setitem(sys.modules, "sqlite3", None)


@pytest.mark.parametrize(
    "stale",
    [
        another_chunk,
        another_format,
        another_tokenizer,
        another_unicode,
        another_schema,
        no_file,
        a_folder_in_its_place,
        a_pipe_in_its_place,
        no_sqlite,
    ],
)
def test_a_stale_index_is_not_used(root, monkeypatch, stale):
    on_disk(root)
    stale(root, monkeypatch)
    served = ServedFolder.open(root)
    assert not served.on_disk
    [hit] = search(served, "payment", retriever="bm25").hits
    assert ("twenty days" if stale is another_chunk else "thirty days") in hit.text
    if stale is not no_sqlite:  # the next run puts it right
        index(root)
        assert on_disk(root).row(served.by_id[hit.id])["id"] == hit.id


def test_a_run_stopped_before_the_manifest_is_searched_as_before(root, monkeypatch):
    """Its chunks and their index are there, and the manifest lists those of the run before it."""

    def stopping(held, name, write_to):
        if name == "manifest.json":
            raise KeyboardInterrupt
        real(held, name, write_to)

    real, served = inside._write_file, on_disk(root)
    (root / "more.md").write_text("# More\n\nA second note about ink.\n", encoding="utf8")
    patch_inside(monkeypatch, "_write_file", stopping)
    with pytest.raises(KeyboardInterrupt):
        index(root)
    monkeypatch.undo()
    why = "does not match manifest.json (an index run may be under way)"
    with pytest.raises(FolderNotIndexed, match=re.escape(why)):
        ServedFolder.open(root)
    assert served.fresh() is served and not search(served, "second").hits
    index(root)
    assert search(on_disk(root), "second").hits


def test_chunks_that_say_something_else_under_the_same_ids_are_searched_as_they_now_are(root):
    """As after a run that changed only the names of some chunks, and stopped before its manifest."""

    def change(number: int, chunk: dict) -> None:
        for key in ("text", "embedding_text"):
            chunk[key] = chunk[key].replace("thirty days", "twenty days")

    rewrite(root, change)
    [hit] = search(on_disk(root), "twenty").hits
    assert "twenty days" in hit.text and not search(on_disk(root), "thirty").hits


def cut(data: bytes) -> bytes:
    return data[: len(data) // 2]


def zeros(data: bytes) -> bytes:
    return b"\0" * len(data)


def empty(data: bytes) -> bytes:
    return b""


def a_copy_that_stopped(data: bytes) -> bytes:
    """The second half is still that of the index that was there before, with the words of other chunks."""
    with contextlib.closing(sqlite3.connect(":memory:")) as base:
        base.deserialize(data)
        base.execute("UPDATE term SET places = zeroblob(length(places))")
        base.commit()
        before = base.serialize()
    half = len(data) // 2
    assert len(before) == len(data) and before[half:] != data[half:]
    return data[:half] + before[half:]


@pytest.mark.parametrize("damage", [cut, zeros, empty, a_copy_that_stopped])
def test_a_damaged_index_falls_back_to_memory(varied, tmp_path, damage):
    root = tmp_path / "copy"
    shutil.copytree(varied, root)
    whole = stored(root).read_bytes()
    put(stored(root), damage(whole))
    served = ServedFolder.open(root)
    for question in ASKED:
        assert search(served, question, retriever="bm25") == search(
            in_memory(varied), question, retriever="bm25"
        )
    assert not served.on_disk


def test_one_wrong_bit_is_noticed_wherever_it_is(root):
    """By a search, and by the next run, which makes the index again."""
    path, whole = stored(root), stored(root).read_bytes()
    chunks_sha256 = hashlib.sha256((root / STATE / "chunks.jsonl").read_bytes()).hexdigest()
    ids = [chunk["id"] for chunk in in_memory(root).chunks]
    assert keyword.is_of(path, chunks_sha256) and keyword.open_stored(root / STATE, ids)
    for place in sorted({*range(4096), *range(0, len(whole), 61), len(whole) - 1}):
        put(path, whole[:place] + bytes([whole[place] ^ 1 << place % 8]) + whole[place + 1 :])
        assert not keyword.is_of(path, chunks_sha256), f"byte {place}"
        assert keyword.open_stored(root / STATE, ids) is None, f"byte {place}"
    index(root)
    assert path.read_bytes() == whole


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE term SET places = x'0102030405' WHERE word = 'invoice'",
        "UPDATE term SET counts = x'01000000' WHERE word = 'invoice'",
        "UPDATE term SET places = x'ffffff7f' || substr(places, 5) WHERE word = 'invoice'",
        "UPDATE chunk SET start = start + 1",
        "UPDATE chunk SET start = 1 << 40",
        "UPDATE chunk SET size = 'many'",
        "UPDATE chunk SET id = NULL",
        "UPDATE chunk SET start = (SELECT start FROM chunk WHERE place = 0), "
        "size = (SELECT size FROM chunk WHERE place = 0) WHERE place > 0",
    ],
)
def test_damage_that_shows_while_a_query_runs_falls_back_to_memory(root, damage):
    expected = search(in_memory(root), "invoice total for paper", retriever="bm25")
    sql(root, damage)
    served = on_disk(root)
    assert search(served, "invoice total for paper", retriever="bm25") == expected
    assert not served.on_disk
    assert search(served, "invoice total for paper", retriever="bm25") == expected  # and stays there


def test_a_page_lost_while_a_query_runs_falls_back_to_memory(varied, tmp_path):
    """The page that finds the words is junk, and the rest of the file is as it was."""
    root = tmp_path / "copy"
    shutil.copytree(varied, root)
    with contextlib.closing(sqlite3.connect(stored(root))) as base:
        [(size,)] = base.execute("PRAGMA page_size")
        [(page,)] = base.execute("SELECT rootpage FROM sqlite_master WHERE name = 'term_word'")
    data = stored(root).read_bytes()
    put(stored(root), data[: (page - 1) * size] + b"\xff" * size + data[page * size :])
    keyword._seal(stored(root))
    served = on_disk(root)
    assert search(served, "rate", retriever="bm25") == search(in_memory(root), "rate", retriever="bm25")
    assert not served.on_disk


def test_chunks_changed_in_place_are_never_served_as_the_old_ones(root):
    """A run puts new files in place of the old ones. Something else may write into the file that is open."""
    served = on_disk(root)
    path = root / STATE / "chunks.jsonl"
    [hit] = search(served, "payment", retriever="bm25").hits
    path.write_bytes(path.read_bytes().replace(b"thirty days", b"twenty days"))  # the same length
    with pytest.raises(FolderNotIndexed, match="changed while it was in use") as caught:
        search(served, "payment", retriever="bm25")
    assert "\n" not in str(caught.value) and str(caught.value).endswith(f"run: ragnaroq index {root}")
    assert "thirty days" in hit.text


def test_an_index_copied_over_the_open_one_is_not_asked(root, tmp_path):
    """`cp` writes into the file that is there. In this one, each chunk has the words of the one before it."""
    other = tmp_path / "other"
    shutil.copytree(root, other)
    texts = [chunk["embedding_text"] for chunk in in_memory(root).chunks]
    rewrite(other, lambda number, chunk: chunk.update(embedding_text=texts[number - 1]))
    served, expected = on_disk(root), search(in_memory(root), "payment", retriever="bm25")
    stored(root).write_bytes(stored(other).read_bytes())
    assert search(served, "payment", retriever="bm25") == expected
    assert not served.on_disk


def test_a_folder_written_over_while_it_is_served_is_opened_again(root):
    """As by a script that adds something to each chunk. What the message asks for helps, too."""
    served, path = on_disk(root), root / STATE / "chunks.jsonl"
    whole = path.read_bytes()
    marked = b"".join(
        json.dumps({**json.loads(row), "seen": 1}).encode() + b"\n" for row in whole.splitlines()
    )
    path.write_bytes(marked)
    again = served.fresh()
    assert again.row(0)["seen"] == 1 and len(search(again, "payment", retriever="bm25").hits) == 1
    path.write_bytes(marked[:-20])  # now nobody can read it
    assert again.fresh() is again and served.fresh() is served
    with pytest.raises(FolderNotIndexed, match="changed while it was in use"):
        search(served, "payment", retriever="bm25")
    index(root)
    assert path.read_bytes() == whole
    assert served.fresh().on_disk and len(search(served, "payment", retriever="bm25").hits) == 1


def test_documents_written_over_while_they_are_served_are_read_again(root):
    served, path = on_disk(root), root / STATE / "metadata.json"
    path.write_bytes(path.read_bytes().replace(b"notes.md", b"noted.md"))
    with pytest.raises(FolderNotIndexed, match="metadata.json changed while it was in use"):
        assert served.documents
    assert "noted.md" in [document["path"] for document in served.fresh().documents]


def stale(monkeypatch, path: Path) -> None:
    """What was opened as `path` can no longer be read, as on a network drive where the file was replaced."""
    real, ours = os.fstat, os.stat(path)

    def fstat(fd):
        found = real(fd)
        if os.path.samestat(found, ours):
            raise OSError(errno.ESTALE, os.strerror(errno.ESTALE))
        return found

    monkeypatch.setattr(os, "fstat", fstat)


def test_a_file_that_can_no_longer_be_read_is_opened_again(root, monkeypatch):
    served, expected = on_disk(root), search(in_memory(root), "payment", retriever="bm25")
    path = root / STATE / "chunks.jsonl"
    stale(monkeypatch, path)
    put(path, path.read_bytes())
    assert search(served, "payment", retriever="bm25") == expected


def test_a_file_that_can_no_longer_be_read_and_is_no_longer_there_is_said(root, monkeypatch):
    served, path = on_disk(root), root / STATE / "chunks.jsonl"
    stale(monkeypatch, path)
    put(path, path.read_bytes().replace(b"thirty", b"twenty"))
    with pytest.raises(FolderNotIndexed, match="changed while it was in use"):
        search(served, "payment", retriever="bm25")


# ----------------------------------------------------------------------------------- processes and threads

FORK = """
import json, os, signal, subprocess, sys, threading, time
from ragnaroq import search
from ragnaroq.serve import ServedFolder

served, times, asked = ServedFolder.open(sys.argv[1]), int(sys.argv[2]), sys.argv[3:]
answers = lambda: [search(served, question, 50, retriever="bm25") for question in asked]
expected, on_disk, stop = answers(), True, threading.Event()

def child():
    signal.alarm(40)  # ends one that hangs
    right, inherited = [], served._stored._base
    def ask():
        right.append(all(answers() == expected for _ in range(times)))
        right.append(served.on_disk == on_disk and (served._stored._base is not inherited) == on_disk)
    thread = threading.Thread(target=ask)
    thread.start()
    thread.join()
    os._exit(right != [True, True])

def fork():
    return os.fork() or child()

def ended(pid):
    return os.waitpid(pid, 0)[1]
"""


def forked(root: Path, times: int, code: str) -> list[int]:
    """How the processes ended that `code` forks: 0 for one that answered right, `times` times."""
    command = [
        sys.executable,
        "-W",
        "ignore",
        "-c",
        FORK + inspect.cleandoc(code),
        str(root),
        str(times),
        *ASKED,
    ]
    done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    assert (done.returncode, done.stderr) == (0, "")
    return json.loads(done.stdout)


def test_a_folder_opened_before_a_fork_answers_in_each_process(varied):
    """As under a web server that loads the application once and then forks its workers."""
    code = "print([ended(pid) for pid in [fork() for _ in range(4)]])"
    assert forked(varied, 40, code) == [0] * 4


def test_a_server_that_forks_and_leaves_its_folder_still_answers(varied, monkeypatch):
    """As a daemon does, after it opened the folder by a relative name."""
    monkeypatch.chdir(varied.parent)
    assert forked(Path(varied.name), 1, "os.chdir('/')\nprint([ended(fork())])") == [0]


def test_a_forked_process_does_not_take_a_new_index_for_the_one_it_had(root):
    code = """
        with open(os.path.join(sys.argv[1], "a.md"), "w") as file:
            file.write("# First\\n\\nThe rate of the fee, in notes.\\n")
        command = [sys.executable, "-m", "ragnaroq.cli", "index", sys.argv[1], "--ocr", "none", "--quiet"]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        assert answers() == expected and served.on_disk
        on_disk = False  # it reads the chunks that it still has open
        print([ended(fork())])
    """
    assert forked(root, 1, code) == [0]


def test_a_fork_while_a_thread_searches_leaves_nothing_locked(varied):
    code = """
        def busy():
            while not stop.is_set():
                answers()
        thread, all_ended = threading.Thread(target=busy), []
        thread.start()
        while len(all_ended) < 20 and not any(all_ended):
            all_ended.append(ended(fork()))
        stop.set()
        thread.join()
        print(all_ended)
    """
    assert forked(varied, 1, code) == [0] * 20


def test_a_fork_waits_for_the_thread_that_asks(varied):
    """SQLite has locks of its own, which that thread may hold. In the new process nobody would let go of them."""
    code = """
        inside, left = threading.Event(), threading.Event()
        def asks():
            with served._stored._asking():
                inside.set()
                time.sleep(0.5)
                left.set()
        thread = threading.Thread(target=asks)
        thread.start()
        inside.wait()
        print([ended(os.fork() or os._exit(not left.is_set()))])
        thread.join()
    """
    assert forked(varied, 1, code) == [0]


def test_threads_that_lose_the_index_at_once_read_the_chunks_once(root, monkeypatch):
    served, expected = on_disk(root), search(in_memory(root), "payment", retriever="bm25")
    calls, found, real, together = [], [], serve_folder._chunks, threading.Barrier(4)

    def reading(*args):
        calls.append(1)
        time.sleep(0.2)
        return real(*args)

    def ask():
        together.wait(20)
        found.append(search(served, "payment", retriever="bm25"))

    monkeypatch.setattr(serve_folder, "_chunks", reading)
    stored(root).write_bytes(b"")
    threads = [threading.Thread(target=ask) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert found == [expected] * 4 and calls == [1]


@pytest.mark.parametrize("again", [lambda served: pickle.loads(pickle.dumps(served)), copy.deepcopy])
def test_an_open_folder_can_be_handed_to_another_process(root, again):
    """`multiprocessing` pickles what it hands over. The copy opens the folder itself."""
    served = on_disk(root)
    copied = again(served)
    assert copied is not served and copied.on_disk
    assert search(copied, "payment", retriever="bm25") == search(served, "payment", retriever="bm25")


# ------------------------------------------------------------------------------------------- the index run


def test_a_run_that_changes_nothing_leaves_the_file_alone(root):
    before = os.stat(stored(root))
    index(root)
    after = os.stat(stored(root))
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    (root / "more.md").write_text("# More\n\nA second note about ink.\n", encoding="utf8")
    index(root)
    assert os.stat(stored(root)).st_ino != before.st_ino
    assert [hit.path for hit in search(on_disk(root), "second note").hits] == ["more.md"]


def test_the_file_is_the_same_whenever_it_is_made(root):
    whole = stored(root).read_bytes()
    stored(root).unlink()
    index(root)
    assert stored(root).read_bytes() == whole


def test_an_open_folder_keeps_its_chunks_through_a_new_index_run(root):
    served = on_disk(root)
    was = search(served, "payment", retriever="bm25")
    documents = [document["path"] for document in in_memory(root).documents]
    (root / "notes.md").write_text(FILES["notes.md"].replace("thirty", "twenty"), encoding="utf8")
    (root / "more.md").write_text("# More\n\nThe payment is late.\n", encoding="utf8")
    index(root)
    assert search(served, "payment", retriever="bm25") == was and "thirty days" in was.hits[0].text
    assert [document["path"] for document in served.documents] == documents  # of the same run
    again = served.fresh()
    assert again is not served and again.on_disk
    assert len(search(again, "payment", retriever="bm25").hits) == 2
    assert served.chunks and not served.on_disk  # even all of them, from the files it opened
    assert search(served, "payment", retriever="bm25") == was


class Killed(BaseException):
    pass


@pytest.mark.parametrize("at", ["while it is made", "while it is copied", "before it is moved in"])
def test_a_killed_write_leaves_the_last_index(root, monkeypatch, at):
    last = stored(root).read_bytes()
    (root / "more.md").write_text("# More\n\nA second note about ink.\n", encoding="utf8")
    if at == "while it is made":
        real = keyword.tokens

        def stopping(text):
            if "second note" in text:
                raise Killed
            return real(text)

        monkeypatch.setattr(keyword, "tokens", stopping)
    elif at == "while it is copied":

        def half(source, target):
            target.write(source.read(1000))
            raise Killed

        real_write = keyword.write

        def written(chunks, target):
            real_write(chunks, target)
            monkeypatch.setattr(shutil, "copyfileobj", half)

        monkeypatch.setattr(keyword, "write", written)
    else:
        real_replace = os.replace

        def replace(source, target, **given):
            if target == "keyword.sqlite":
                raise Killed
            real_replace(source, target, **given)

        monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(Killed):
        index(root)
    monkeypatch.undo()
    assert stored(root).read_bytes() == last
    index(root)
    assert stored(root).read_bytes() != last
    assert [hit.path for hit in search(on_disk(root), "second note").hits] == ["more.md"]
    assert os.listdir(root / STATE / "index") == ["keyword.sqlite"] and not (root / STATE / "tmp").exists()


def a_full_disk(monkeypatch):
    def full(chunks, target):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(keyword, "write", full)


def a_python_with_no_sqlite(monkeypatch):
    monkeypatch.setitem(sys.modules, "sqlite3", None)


def a_folder_it_may_not_write(monkeypatch):
    real = os.replace

    def replace(source, target, **given):
        if target == "keyword.sqlite":
            raise PermissionError(errno.EACCES, "Permission denied")
        real(source, target, **given)

    monkeypatch.setattr(os, "replace", replace)


@pytest.mark.parametrize(
    ("fault", "why"),
    [
        (a_full_disk, "No space left on device"),
        (a_python_with_no_sqlite, "this Python has no sqlite3"),
        (a_folder_it_may_not_write, "Permission denied"),
    ],
)
def test_a_run_goes_on_without_the_index(tmp_path, monkeypatch, fault, why):
    fault(monkeypatch)
    root = tmp_path / "folder"
    root.mkdir()
    (root / "notes.md").write_text(FILES["notes.md"], encoding="utf8")
    report = index(root)
    assert report.failed == 0 and not stored(root).exists()
    assert report.notes == [
        f"The keyword index could not be written ({why}), so each search reads every chunk. "
        "The next run tries again."
    ]
    served = ServedFolder.open(root)
    assert not served.on_disk and search(served, "payment").hits
    monkeypatch.undo()
    assert index(root).notes == []
    on_disk(root)


def test_the_index_is_made_before_the_new_chunks_are_in_place(root, monkeypatch):
    """With new chunks beside the old manifest a folder cannot be opened, so that must not take long."""
    found = []
    real = keyword.write

    def write(chunks, target):
        found.append(search(ServedFolder.open(root), "payment").hits)
        real(chunks, target)

    (root / "more.md").write_text("# More\n\nThe payment is late.\n", encoding="utf8")
    monkeypatch.setattr(keyword, "write", write)
    index(root)
    assert [len(hits) for hits in found] == [1]
    assert len(search(on_disk(root), "payment").hits) == 2


def test_an_index_says_what_it_was_made_from(root, monkeypatch):
    """Other bytes than those the run wrote are read back, so the index is of no chunks this folder has."""
    real = keyword.write

    def swapped(chunks, target):
        real(io.BytesIO(chunks.read().replace(b"thirty days", b"twenty days")), target)

    monkeypatch.setattr(keyword, "write", swapped)
    stored(root).unlink()
    index(root)
    assert stored(root).exists() and not ServedFolder.open(root).on_disk
