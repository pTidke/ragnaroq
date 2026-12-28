"""A store that follows a folder by its `changes.json` can see when it missed a run: the file says which chunks its
lists start from (`before`) and which they lead to (`after`), and numbers the runs."""

import hashlib
import json
import random
import re
import shutil
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from conftest import FakeNamer
from folder_parts import inside, patch_inside
from test_folder import an_interrupt_after_installing, chunks_of, count_reads, run
from test_folder_names import CBDT, FULL, GROUPS
from test_folder_retry import a_root

from ragnaroq import Config, isolation
from ragnaroq.folder import STATE
from ragnaroq.readers import read_bytes

ONE = Config(jobs=1)
PAGE = (Path(__file__).parents[1] / "docs" / "vector-databases.md").read_text(encoding="utf8")


@pytest.fixture(autouse=True)
def here(monkeypatch):
    """The files are read in this process, which is quicker."""

    def read_file(data, name, config, *, base, reader=None):
        return read_bytes(data, name, config, base=base)

    monkeypatch.setattr(isolation, "read_file", read_file)


def said(root) -> dict:
    """The whole of `changes.json`."""
    return json.loads((root / STATE / "changes.json").read_text(encoding="utf8"))


def sha_of_chunks(root) -> str:
    return hashlib.sha256((root / STATE / "chunks.jsonl").read_bytes()).hexdigest()


def write(root, name, text):
    (root / name).write_text(text, encoding="utf8")


def a_kill_at(monkeypatch, name):
    """Kill a run when it comes to write this file of the folder."""
    whole = inside._write_file

    def almost(held, now, write_to):
        if now == name:
            raise KeyboardInterrupt
        whole(held, now, write_to)

    patch_inside(monkeypatch, "_write_file", almost)


# ---------------------------------------------------------------- what the file says


def test_the_lists_start_from_the_chunks_of_the_last_run_and_lead_to_those_of_this_one(tmp_path):
    root = a_root(tmp_path)
    run(root, ONE)
    first = said(root)
    assert first["before"] == "" and first["after"] == sha_of_chunks(root)
    write(root, "more.md", "# More\n\nOf the same.\n")
    report = run(root, ONE)
    second = said(root)
    assert second["before"] == first["after"] and second["after"] == sha_of_chunks(root) != first["after"]
    assert report.changes.model_dump() == second


def test_each_run_has_the_next_number(tmp_path):
    root = a_root(tmp_path)
    for number in (1, 2, 3):
        run(root, ONE)
        assert said(root)["run"] == number


def test_a_run_that_changed_nothing_starts_and_ends_with_the_same_chunks(tmp_path):
    root = a_root(tmp_path)
    run(root, ONE)
    manifest = (root / STATE / "manifest.json").read_bytes()
    run(root, ONE)
    assert said(root)["before"] == said(root)["after"] == sha_of_chunks(root)
    # nor does a server load the folder again
    assert (root / STATE / "manifest.json").read_bytes() == manifest


def test_the_numbers_come_first_in_the_file(tmp_path):
    root = a_root(tmp_path)
    run(root, ONE)
    assert list(said(root))[:3] == ["run", "before", "after"]


@pytest.mark.parametrize("name", ["metadata.json", "manifest.json"])
def test_a_killed_run_shares_its_number_with_no_other(tmp_path, monkeypatch, name):
    root = a_root(tmp_path)
    run(root, ONE)
    first = said(root)
    write(root, "more.md", "# More\n\nOf the same.\n")
    with monkeypatch.context() as killing:
        a_kill_at(killing, name)
        with pytest.raises(KeyboardInterrupt):
            run(root, ONE)
    killed = said(root)
    assert (killed["run"], killed["before"]) == (2, first["after"])
    write(root, "more.md", "# More\n\nBut not the same.\n")
    run(root, ONE)
    last = said(root)
    assert last["run"] == 3  # the lists of the killed run are not those of this one
    assert last["before"] == first["after"]  # with whose chunks it is compared
    assert last["after"] != killed["after"]


def test_without_a_usable_manifest_nothing_is_known_of_the_chunks_before(tmp_path):
    root = a_root(tmp_path)
    run(root, ONE)
    first = said(root)
    (root / STATE / "manifest.json").write_text("garbage")
    run(root, ONE)
    second = said(root)
    assert second["reset"] and second["before"] == ""
    assert second["after"] == first["after"]  # a store that holds those chunks has nothing to load
    assert second["run"] == 2


@pytest.mark.parametrize(
    "text", [None, "garbage", "[]", '{"run": "x"}', '{"run": 7, "of a later version": 1}']
)
def test_without_a_usable_changes_json_the_numbers_start_again(tmp_path, text):
    root = a_root(tmp_path)
    run(root, ONE)
    run(root, ONE)
    path = root / STATE / "changes.json"
    path.unlink() if text is None else path.write_text(text)
    run(root, ONE)
    assert said(root)["run"] == 1
    assert said(root)["before"] == sha_of_chunks(root)  # which does not depend on that file


def test_an_index_of_0_7_2_has_no_number_and_no_checksum(tmp_path, monkeypatch):
    root = a_root(tmp_path)
    run(root, ONE)
    manifest = json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))
    assert manifest.pop("chunks_sha256") == sha_of_chunks(root)
    old = {key: value for key, value in said(root).items() if key not in ("run", "before", "after")}
    (root / STATE / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    (root / STATE / "changes.json").write_text(json.dumps(old), encoding="utf8")
    reads = count_reads(monkeypatch)
    run(root, ONE)
    now = said(root)
    assert reads.paths == [] and not now["reset"]
    assert (now["run"], now["before"], now["after"]) == (1, "", sha_of_chunks(root))


def test_with_an_entry_that_is_left_out_the_lists_do_not_start_from_the_last_chunks(tmp_path):
    root = a_root(tmp_path)
    write(root, "more.md", "# More\n\nOf the same.\n")
    run(root, ONE)
    path = root / STATE / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf8"))
    manifest["files"][0]["file_id"] = "somewhere/else"
    path.write_text(json.dumps(manifest), encoding="utf8")
    run(root, ONE)
    assert not said(root)["reset"] and said(root)["before"] == ""


# ---------------------------------------------------------------- a store that follows


class Store:
    """A vector database, as a dict, that follows a folder as docs/vector-databases.md says."""

    [LINES] = [code for code in re.findall(r"```python\n(.*?)```", PAGE, re.S) if "# applied:" in code] or [""]

    def __init__(self):
        self.rows, self.applied = {}, None

    def follow(self, root) -> str:
        """Apply the last run, and say how."""
        changes, chunks = said(root), chunks_of(root)
        names = {"changes": changes, "chunks": chunks, "applied": self.applied, "stored_ids": list(self.rows)}
        exec(self.LINES, names)
        for chunk_id in names["delete"]:
            del self.rows[chunk_id]
        self.rows.update({chunk["id"]: chunk for chunk in names["upsert"]})
        how = "nothing" if changes["after"] == self.applied else "lists"
        if len(names["upsert"]) == len(chunks) and changes["before"] != self.applied:
            how = "all"
        self.applied = changes["after"]
        assert self.rows == {chunk["id"]: chunk for chunk in chunks}
        return how


def three_files(tmp_path):
    root = a_root(tmp_path)
    write(root, "one.md", "# One\n\nThe first.\n")
    write(root, "two.md", "# Two\n\nThe second.\n")
    return root


def test_a_store_that_missed_no_run_applies_the_lists(tmp_path):
    root, store = three_files(tmp_path), Store()
    run(root, ONE)
    assert store.follow(root) == "all"
    write(root, "one.md", "# One\n\nThe first, again.\n")
    run(root, ONE)
    assert store.follow(root) == "lists"
    assert store.follow(root) == "nothing"  # twice is once


def test_a_store_that_missed_a_run_sees_it_and_loads_every_chunk(tmp_path):
    root, store = three_files(tmp_path), Store()
    run(root, ONE)
    store.follow(root)
    (root / "one.md").unlink()
    run(root, ONE)  # which the store misses
    write(root, "two.md", "# Two\n\nThe second, again.\n")
    run(root, ONE)
    assert store.follow(root) == "all"


def test_a_store_may_miss_a_run_that_changed_nothing(tmp_path):
    root, store = three_files(tmp_path), Store()
    run(root, ONE)
    store.follow(root)
    run(root, ONE)
    write(root, "one.md", "# One\n\nThe first, again.\n")
    run(root, ONE)
    assert said(root)["run"] == 3 and store.follow(root) == "lists"


def test_a_store_is_not_misled_by_an_index_made_from_nothing(tmp_path):
    root, store = three_files(tmp_path), Store()
    run(root, ONE)
    store.follow(root)
    shutil.rmtree(root / STATE)
    run(root, ONE)
    assert store.follow(root) == "nothing"  # the same files give the same chunks
    shutil.rmtree(root / STATE)
    (root / "one.md").unlink()
    run(root, ONE)
    write(root, "two.md", "# Two\n\nThe second, again.\n")
    run(root, ONE)
    assert said(root)["run"] == 2 and store.follow(root) == "all"  # by the numbers it had missed nothing


def test_a_store_is_not_misled_by_an_index_that_was_restored(tmp_path):
    root, store = three_files(tmp_path), Store()
    run(root, ONE)
    shutil.copytree(root / STATE, tmp_path / "backup")
    write(root, "one.md", "# One\n\nThe first, again.\n")
    run(root, ONE)
    store.follow(root)
    shutil.rmtree(root / STATE)
    shutil.copytree(tmp_path / "backup", root / STATE)
    write(root, "one.md", "# One\n\nThe first.\n")
    write(root, "two.md", "# Two\n\nThe second, again.\n")
    run(root, ONE)
    run(root, ONE)
    write(root, "late.md", "# Late\n\nThe last.\n")
    run(root, ONE)
    assert store.follow(root) == "all"


NAMES = ["note.md", "one.md", "two.md", "new.md"]
TEXTS = [
    "# Title\n\n" + "A short line of it. " * 40,
    "# Title\n\nAnother text.\n",
    *GROUPS.values(),
]
SETTINGS = [
    "",
    f'[names]\n"CBDT" = ["{FULL}"]\n',
    '[chunking]\n"one.md" = "sentences"\n',
    '[confirm]\n"two.md" = { issuer = ["Another"] }\n',
]


class History:
    """What happens by chance to a folder, to its index and to the options of its runs."""

    def __init__(self, root, backup, seed):
        self.root, self.backup, self.chance = root, backup, random.Random(seed)
        self.config, self.namer = ONE, FakeNamer(CBDT)

    def turn(self):
        pick, state = self.chance.choice, self.root / STATE
        path, kind = self.root / pick(NAMES), self.chance.random()
        if kind < 0.4:
            path.write_text(pick(TEXTS), encoding="utf8")
        elif kind < 0.5:
            path.unlink(missing_ok=True)
        elif kind < 0.6 and path.exists():
            path.rename(self.root / pick(NAMES))
        elif kind < 0.7:
            self.config = replace(self.config, chunk_chars=pick((300, 1200)))
        elif kind < 0.8:
            self.namer = None if self.namer else FakeNamer(CBDT)
        elif kind < 0.9:
            (self.root / "ragnaroq.toml").write_text(pick(SETTINGS), encoding="utf8")
        elif kind < 0.93:
            shutil.rmtree(state, ignore_errors=True)
        elif kind < 0.96 and state.exists():
            (state / "manifest.json").write_text("garbage")
        elif self.backup.exists():
            shutil.rmtree(state, ignore_errors=True)
            shutil.copytree(self.backup, state)

    def index(self, monkeypatch):
        """A run, which may be killed."""
        kill = self.chance.random()
        with monkeypatch.context() as killing:
            if kill < 0.05:
                an_interrupt_after_installing(killing, NAMES)
            elif kill < 0.2:
                a_kill_at(killing, self.chance.choice(("chunks.jsonl", "changes.json", "manifest.json")))
            try:
                run(self.root, self.config, namer=self.namer)
            except KeyboardInterrupt:
                return
        if self.chance.random() < 0.2:
            shutil.rmtree(self.backup, ignore_errors=True)
            shutil.copytree(self.root / STATE, self.backup)


@pytest.mark.parametrize("seed", range(6))
def test_a_store_that_misses_runs_by_chance_always_holds_the_chunks(tmp_path, monkeypatch, seed):
    """`Store.follow` compares them, each time. It may apply a run that was killed, if its files fit together."""
    root, store, how = three_files(tmp_path), Store(), Counter()
    history = History(root, tmp_path / "backup", seed)
    for _ in range(40):
        for _ in range(history.chance.choice((0, 1, 1, 2))):
            history.turn()
        history.index(monkeypatch)
        whole = (root / STATE / "changes.json").exists() and said(root)["after"] == sha_of_chunks(root)
        if whole and history.chance.random() < 0.7:
            how[store.follow(root)] += 1
    assert min(how["nothing"], how["lists"], how["all"]) > 1, how
