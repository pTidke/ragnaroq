"""A file that is at another path than in the last run, and a file that has a copy, take the reading that is stored:
no file is read twice for its bytes. What the run writes is what an index of the folder from nothing would hold."""

import json
import os
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from conftest import FakeEngine, FakeNamer, reply
from folder_parts import inside, patch_inside
from test_folder import (
    an_interrupt_after_installing,
    chunks_of,
    count_reads,
    demo,  # noqa: F401
    entries,
    file_folder,
    run,
)
from test_folder_retry import Late, a_picture, a_root, outputs, register, tried
from test_folder_steps import steps_of, told
from test_judging import texts
from test_third_stage import BOX_A, BOX_B, DUE, TITLE

from ragnaroq import Config
from ragnaroq.config import Policy
from ragnaroq.folder import CHANGED, COPIED, FRESH, LOST, MOVED, NEW, PARTLY, PICTURES, STATE, file_id

ONE = Config(jobs=1)
FOUR = Config(jobs=4)
REUSED = ("reused", "")
PNG = Path(__file__).parents[1] / "references" / "demo" / "logo.png"


def write(root, name, text):
    (root / name).parent.mkdir(exist_ok=True)
    (root / name).write_text(text, encoding="utf8")


def rename(root, old, new):
    (root / new).parent.mkdir(exist_ok=True)
    (root / old).rename(root / new)


def copy(root, old, new):
    (root / new).parent.mkdir(exist_ok=True)
    shutil.copy(root / old, root / new)


def moves(root) -> list[dict]:
    return json.loads((root / STATE / "changes.json").read_text(encoding="utf8"))["moved"]


def paths(root) -> list[tuple[str, str]]:
    return [(move["from"], move["to"]) for move in moves(root)]


def copies(report) -> dict[str, str]:
    return {e.path: e.duplicate_of for e in report.manifest.files if e.duplicate_of}


def written(root) -> dict[str, bytes]:
    """`outputs`, but for which of several copies the others are copies of (that is the one that was there first), and
    for the stamps of the rules, which a document that is only cut again keeps, and how long the names model took."""
    found, manifest = texts(root), f"{STATE}/manifest.json"
    for name in found:
        if name.endswith("names.json"):
            found[name] = json.dumps({**json.loads(found[name]), "seconds": 0}).encode()
    whole = json.loads(found[manifest])
    for entry in whole["files"]:
        entry.pop("duplicate_of", None)
    return {**found, manifest: json.dumps(whole).encode()}


def from_nothing(root, config=ONE, engines=None, **options) -> dict[str, bytes]:
    """What an index of the same folder holds that nothing was known of."""
    fresh = root.with_name("from-nothing")
    shutil.rmtree(fresh, ignore_errors=True)
    shutil.copytree(root, fresh, symlinks=True, ignore=shutil.ignore_patterns(STATE))
    run(fresh, config, engines=[Late()] if engines is None else engines, **options)
    return written(fresh)


@pytest.fixture
def root(tmp_path):
    """A folder with a PDF of three pages and a Markdown file, indexed."""
    made = a_root(tmp_path, register_pdf=register(3))
    run(made, ONE, engines=[Late()])
    return made


# ---------------------------------------------------------------- a file that is at another path


@pytest.mark.parametrize("name", ["renamed.pdf", "sub/register.pdf"])
def test_a_renamed_file_is_not_read_again(root, name, monkeypatch):
    engine, reads = Late(), count_reads(monkeypatch)
    rename(root, "register.pdf", name)
    assert steps_of(root, engines=[engine]) == {"note.md": REUSED, name: ("moved", MOVED)}
    assert reads.paths == [] and engine.calls == 0
    assert not (root / STATE / "files" / file_id("register.pdf")).exists()
    assert written(root) == from_nothing(root)
    assert steps_of(root, engines=[engine]) == {"note.md": REUSED, name: REUSED} and moves(root) == []


def test_a_move_is_listed_with_its_chunk_id_pairs(root):
    before = {chunk["id"]: chunk for chunk in chunks_of(root) if chunk["metadata"]["path"] == "register.pdf"}
    rename(root, "register.pdf", "renamed.pdf")
    changes = run(root, ONE, engines=[Late()]).changes
    (move,) = moves(root)
    assert (move["from"], move["to"]) == ("register.pdf", "renamed.pdf")
    after = {chunk["id"]: chunk for chunk in chunks_of(root) if chunk["metadata"]["path"] == "renamed.pdf"}
    assert len(move["chunks"]) == len(before) == len(after) > 0
    for old, new in move["chunks"]:
        for key in ("text", "embedding_text", "anchors"):
            assert before[old][key] == after[new][key]
    # A store that does not know of moves is right all the same.
    assert changes.added == [file_id("renamed.pdf")] and changes.removed == [file_id("register.pdf")]
    assert changes.chunks_removed == sorted(before) and changes.chunks_added == sorted(after)


def test_a_chunk_that_names_its_file_has_no_pair(tmp_path):
    """A table with no caption, heading or title above it is called by the name of its file in `embedding_text`: its
    vector is not that of the new name."""
    root = a_root(tmp_path)
    write(
        root, "rates.md", "The rates of the year.\n\n| Code | Rate |\n| --- | --- |\n| A | 1 |\n| B | 2 |\n"
    )
    run(root, ONE)
    before = {chunk["id"]: chunk["embedding_text"] for chunk in chunks_of(root)}
    rename(root, "rates.md", "taxes.md")
    changes = run(root, ONE).changes
    (((old, new),),) = [move["chunks"] for move in moves(root)]
    after = {chunk["id"]: chunk["embedding_text"] for chunk in chunks_of(root)}
    assert before[old] == after[new] and "The rates of the year." in after[new]
    (alone,) = set(changes.chunks_added) - {new}
    assert "taxes.md" in after[alone]


def test_a_store_keeps_the_vectors_of_a_file_that_moved_as_the_guide_says(tmp_path):
    """The lines of docs/vector-databases.md, over a dict in the place of the database."""
    page = (Path(__file__).parents[1] / "docs" / "vector-databases.md").read_text(encoding="utf8")
    codes = re.findall(r"```python\n(.*?)```", page, re.S)
    [which], [vectors] = ([code for code in codes if word in code] for word in ("moved = {new", "kept |="))
    root, store, asked = a_root(tmp_path), {}, []
    write(root, "old/one.md", "# One\n\nThe first.\n")
    write(root, "two.md", "# Two\n\nThe second.\n")

    def embed(texts):
        asked.extend(texts)
        return [[float(len(text)), float(sum(text.encode()))] for text in texts]

    def follow(applied):
        run(root, ONE)
        changes = json.loads((root / STATE / "changes.json").read_text(encoding="utf8"))
        names = {"changes": changes, "applied": applied, "chunks": chunks_of(root), "embed": embed}
        exec(which, names)
        names["held"] = {old: store[old] for old in names["moved"].values() if old in store}
        exec(vectors, names)
        store.clear()
        store.update({c["id"]: vector for c, vector in zip(names["chunks"], names["vectors"], strict=True)})
        assert store == {c["id"]: embed([c["embedding_text"]])[0] for c in names["chunks"]}
        del asked[-len(store) :]  # those of the line above
        return changes["after"]

    applied = follow(None)
    asked.clear()
    rename(root, "old", "new")
    write(root, "two.md", "# Two\n\nAnother.\n")
    applied = follow(applied)
    # All but the chunks of the moved file: the lines embed the others whatever the lists say.
    assert sorted(asked) == sorted(c["embedding_text"] for c in chunks_of(root) if "One" not in c["text"])
    asked.clear()
    rename(root, "two.md", "zwei.md")
    follow("of a run before the last")  # a store that missed one embeds everything
    assert len(asked) == len(store)


def test_a_file_moved_and_edited_in_one_run_is_read_as_new(root):
    rename(root, "note.md", "about.md")
    write(root, "about.md", "# A note\n\nIt says something else.\n")
    assert steps_of(root) == {"about.md": ("read", NEW), "register.pdf": REUSED}
    assert moves(root) == [] and written(root) == from_nothing(root)


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_every_format_moves_with_what_is_stored_of_it(demo, config, monkeypatch):  # noqa: F811
    """But for a page or a note that shows pictures: they are looked for from its new folder."""
    run(demo, config)
    names = [path.name for path in demo.iterdir() if path.is_file()]
    (demo / "moved").mkdir()
    for name in names:
        rename(demo, name, f"moved/new-{name}")
    reads = count_reads(monkeypatch)
    steps = steps_of(demo, config, engines=[])
    assert sorted(reads.paths) == ["moved/new-bomb.xml", "moved/new-notice.html", "moved/new-readme.md"]
    indexed = {path for path, (action, _) in steps.items() if action != "skipped"}
    assert {path for path, step in steps.items() if step == ("moved", MOVED)} == indexed - set(reads.paths)
    assert len(indexed) == 10
    assert written(demo) == from_nothing(demo, config, engines=[])
    assert {to for _, to in paths(demo)} == indexed  # also those that were read


def test_a_folder_that_is_renamed(tmp_path, monkeypatch):
    root = a_root(tmp_path)
    for name in ("one", "two", "three"):
        write(root, f"old/{name}.md", f"# {name}\n\nThe words of {name}.\n")
    run(root, ONE)
    reads = count_reads(monkeypatch)
    rename(root, "old", "new")
    run(root, ONE)
    assert paths(root) == [(f"old/{n}.md", f"new/{n}.md") for n in ("one", "three", "two")]
    assert reads.paths == [] and written(root) == from_nothing(root, engines=[])


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_files_that_take_each_others_names(tmp_path, config, monkeypatch):
    """Each new output takes the place of one that another file still needs."""
    root = a_root(tmp_path, a_pdf=register(1), b_pdf=register(2), c_pdf=register(3))
    run(root, config, engines=[Late()])
    rename(root, "a.pdf", "x.pdf")
    rename(root, "b.pdf", "a.pdf")
    rename(root, "c.pdf", "b.pdf")
    rename(root, "x.pdf", "c.pdf")
    reads, moved = count_reads(monkeypatch), ("moved", MOVED)
    assert steps_of(root, config) == {
        "a.pdf": moved,
        "b.pdf": moved,
        "c.pdf": moved,
        "note.md": REUSED,
    }
    assert reads.paths == [] and written(root) == from_nothing(root, config)
    assert paths(root) == [("b.pdf", "a.pdf"), ("c.pdf", "b.pdf"), ("a.pdf", "c.pdf")]
    assert all(move["chunks"] for move in moves(root))
    assert not (root / STATE / "tmp").exists()


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_a_file_that_was_kept_under_another_name_and_then_edited(tmp_path, config, monkeypatch):
    """ "report.pdf" is saved as "report-old.pdf", and written anew: only the new one is read."""
    root = a_root(tmp_path, report_pdf=register(3))
    run(root, config, engines=[Late()])
    rename(root, "report.pdf", "zz-old.pdf")
    (root / "report.pdf").write_bytes(register(2))
    reads = count_reads(monkeypatch)
    assert steps_of(root, config) == {
        "note.md": REUSED,
        "report.pdf": ("read", CHANGED),
        "zz-old.pdf": ("moved", MOVED),
    }
    assert reads.paths == ["report.pdf"] and written(root) == from_nothing(root, config)
    assert paths(root) == [("report.pdf", "zz-old.pdf")] and moves(root)[0]["chunks"]


def test_a_file_that_is_left_out_now_gives_its_reading_too(root, monkeypatch):
    reads = count_reads(monkeypatch)
    copy(root, "register.pdf", "kept/register.pdf")
    config = replace(ONE, exclude=("register.pdf",))
    assert steps_of(root, config)["kept/register.pdf"] == ("moved", MOVED)
    assert reads.paths == [] and paths(root) == [("register.pdf", "kept/register.pdf")]


# ---------------------------------------------------------------- when the stored reading is not that of the file


def test_a_name_that_tells_another_format_has_the_file_read(tmp_path):
    root = a_root(tmp_path)
    write(root, "list.md", "Code,Rate\nA,1\nB,2\n")
    run(root, ONE)
    rename(root, "list.md", "list.csv")
    assert steps_of(root, engines=[]) == {"list.csv": ("read", NEW), "note.md": REUSED}
    assert written(root) == from_nothing(root, engines=[])
    write(root, "page.md", "# A page\n\nOf words.\n")
    run(root, ONE)
    rename(root, "page.md", "page.markdown")
    assert steps_of(root, engines=[])["page.markdown"] == ("moved", MOVED)
    assert written(root) == from_nothing(root, engines=[])


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("a.md", "# A page\n\n![The mark](logo.png)\n"),
        ("a.html", "<html><body><h1>A page</h1><p><IMG src='logo.png'></p></body></html>"),
        ("a.md", '# A page\n\n<p><img src="logo.png" alt="The mark"></p>\n'),
    ],
)
def test_a_page_with_pictures_is_read_again_where_it_does_not_find_them(tmp_path, name, text):
    root = a_root(tmp_path)
    write(root, name, text)
    shutil.copy(PNG, root / "logo.png")
    run(root, ONE)
    rename(root, name, f"b-{name}")
    assert steps_of(root, engines=[])[f"b-{name}"] == ("moved", MOVED)  # it finds the same picture
    assert written(root) == from_nothing(root, engines=[])
    rename(root, f"b-{name}", f"sub/{name}")
    assert steps_of(root, engines=[])[f"sub/{name}"] == ("read", NEW)  # it finds none there
    assert written(root) == from_nothing(root, engines=[])
    ((old, new),) = paths(root)
    assert (old, new) == (f"b-{name}", f"sub/{name}")
    copy(root, f"sub/{name}", name)
    assert steps_of(root, engines=[])[name] == ("read", NEW)
    assert written(root) == from_nothing(root, engines=[])


PAGE = "# A page\n\n![The mark](x.png)\n"
READ_AGAIN = ("read", PICTURES)


def a_folder_with(tmp_path, *names, picture=1, text=PAGE):
    """A folder that is indexed, with the same page in each of the folders `names`, each with the same picture."""
    root = a_root(tmp_path)
    for name in names:
        (root / name).mkdir(parents=True, exist_ok=True)
        write(root, f"{name}page.md", text)
        if picture:
            a_picture(root / f"{name}x.png", picture)
    run(root, ONE)
    return root


def pages_of(root, config=ONE) -> dict[str, tuple[str, str]]:
    """What the plan and the run after it do with the pages. It leaves what an index made from nothing holds, and the
    next run finds nothing to do."""
    steps = steps_of(root, config, engines=[])
    assert written(root) == from_nothing(root, engines=[])
    again = steps_of(root, config, engines=[])
    assert all(step == REUSED or step[0] == "skipped" for step in again.values())
    return {path: step for path, step in steps.items() if path.endswith("page.md")}


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
@pytest.mark.parametrize("change", ["added", "changed", "removed"])
def test_two_copies_of_a_page_beside_one_picture_that_changes(tmp_path, change, config):
    root = a_folder_with(tmp_path, "", picture=0 if change == "added" else 1)
    copy(root, "page.md", "b-page.md")
    assert pages_of(root)["b-page.md"] == ("copied", COPIED)
    if change == "removed":
        (root / "x.png").unlink()
    else:
        a_picture(root / "x.png", 2)
    assert pages_of(root, config) == {"b-page.md": READ_AGAIN, "page.md": ("copied", COPIED)}


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_a_page_that_moves_with_its_pictures_is_not_read_again(tmp_path, config, monkeypatch):
    root, reads = a_folder_with(tmp_path, "one/"), count_reads(monkeypatch)
    rename(root, "one", "two/deep")
    assert steps_of(root, config, engines=[])["two/deep/page.md"] == ("moved", MOVED) and reads.paths == []
    assert paths(root) == [("one/page.md", "two/deep/page.md")]
    assert written(root) == from_nothing(root, engines=[])
    a_picture(root / "two/deep/x.png", 2)  # its record went with it
    assert pages_of(root, config) == {"two/deep/page.md": READ_AGAIN}


@pytest.mark.parametrize("there", ["another picture", "none"])
def test_a_page_that_moves_without_its_picture_is_read(tmp_path, there):
    root = a_folder_with(tmp_path, "one/")
    rename(root, "one/page.md", "two/page.md")
    if there != "none":
        a_picture(root / "two/x.png", 2)
    assert pages_of(root) == {"two/page.md": ("read", NEW)}


def test_a_copy_of_a_page_in_another_folder(tmp_path):
    root = a_folder_with(tmp_path, "one/")
    for name in ("same", "other"):
        copy(root, "one/page.md", f"{name}/page.md")
    a_picture(root / "same/x.png", 1)
    a_picture(root / "other/x.png", 2)
    assert pages_of(root) == {
        "one/page.md": REUSED,
        "other/page.md": ("read", NEW),
        "same/page.md": ("copied", COPIED),
    }


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_the_same_page_in_folders_with_pictures_of_their_own_moves_with_each(tmp_path, config):
    root = a_folder_with(tmp_path, "docs/a/", "docs/b/", "docs/c/")
    for number, name in enumerate("abc", 1):
        a_picture(root / f"docs/{name}/x.png", number)
    run(root, ONE)
    rename(root, "docs", "papers")
    assert pages_of(root, config) == dict.fromkeys((f"papers/{n}/page.md" for n in "abc"), ("moved", MOVED))


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
@pytest.mark.parametrize("name", ["a/", "z/"])  # the walk comes to it before the other page, or after it
def test_a_page_whose_picture_changes_while_a_copy_with_the_old_one_comes(tmp_path, name, config):
    """The reading that the copy could take is replaced in the same run."""
    root = a_folder_with(tmp_path, "m/")
    shutil.copytree(root / "m", root / name)
    a_picture(root / "m/x.png", 2)
    assert pages_of(root, config) == {"m/page.md": READ_AGAIN, f"{name}page.md": ("read", NEW)}


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_two_pages_that_change_their_pictures_for_each_others(tmp_path, config):
    root = a_folder_with(tmp_path, "a/", "b/")
    a_picture(root / "b/x.png", 2)
    run(root, ONE)
    for old, new in (("a/x.png", "x"), ("b/x.png", "a/x.png"), ("x", "b/x.png")):
        rename(root, old, new)
    assert pages_of(root, config) == {"a/page.md": READ_AGAIN, "b/page.md": READ_AGAIN}


def test_a_page_that_finds_the_picture_of_a_copy_takes_its_reading(tmp_path):
    root = a_folder_with(tmp_path, "a/", "b/")
    a_picture(root / "b/x.png", 2)
    run(root, ONE)
    copy(root, "b/x.png", "a/x.png")
    assert pages_of(root) == {"a/page.md": ("copied", COPIED), "b/page.md": REUSED}


def test_a_copy_takes_the_reading_that_has_its_pictures(tmp_path):
    root = a_folder_with(tmp_path, "a/", "b/")
    a_picture(root / "b/x.png", 2)
    run(root, ONE)
    shutil.copytree(root / "b", root / "c")
    assert pages_of(root) == {"a/page.md": REUSED, "b/page.md": REUSED, "c/page.md": ("copied", COPIED)}


def without_records(root):
    """The index as 0.7.3 writes it, which does not say what the pictures of a page were."""
    for listed in (root / STATE / "manifest.json", *(root / STATE / "files").glob("*/entry.json")):
        listed.write_text(re.sub(r' *"pictures": "\w+",\n', "", listed.read_text()))


def test_a_page_without_a_record_of_its_pictures_is_read_in_another_folder(tmp_path):
    root = a_folder_with(tmp_path, "one/")
    without_records(root)
    rename(root, "one/page.md", "one/b-page.md")
    assert steps_of(root, engines=[])["one/b-page.md"] == ("moved", MOVED)
    rename(root, "one", "two")
    assert pages_of(root) == {"two/b-page.md": ("read", NEW)}


def test_a_page_without_a_record_may_have_been_a_link(tmp_path):
    """Then the pictures that it showed are those beside the page that it led to."""
    root = a_folder_with(tmp_path, "one/")
    (root / "a-page.md").symlink_to("one/page.md")
    run(root, ONE)
    without_records(root)
    copy(root, "one/page.md", "b-page.md")
    steps = steps_of(root, engines=[])
    assert steps["b-page.md"] == ("read", NEW) and steps["a-page.md"] == steps["one/page.md"] == REUSED
    own = f"{STATE}/files/{file_id('b-page.md')}/document.json"
    assert written(root)[own] == from_nothing(root, engines=[])[own] and b"image.not-found" in written(root)[own]


def test_a_page_that_a_killed_run_read_with_an_older_picture(tmp_path, monkeypatch):
    root = a_folder_with(tmp_path, "one/")
    without_records(root)
    an_interrupt_after_installing(monkeypatch, {"one/page.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, fresh=True)
    monkeypatch.undo()
    a_picture(root / "one/x.png", 2)
    rename(root, "one/page.md", "one/b-page.md")
    assert pages_of(root) == {"one/b-page.md": ("read", NEW)}


def test_a_damaged_record_of_pictures_does_not_spoil_a_sound_one(tmp_path):
    root = a_folder_with(tmp_path, "b/", "c/")  # with the same pictures, and so the same record
    (root / STATE / "files" / file_id("b/page.md") / "pictures.json").write_text("{")
    shutil.copytree(root / "b", root / "a")
    assert pages_of(root) == dict.fromkeys(("a/page.md", "b/page.md"), ("copied", COPIED)) | {"c/page.md": REUSED}


def test_a_picture_that_changes_while_the_run_works_is_not_that_of_the_copies(tmp_path, monkeypatch):
    root = a_folder_with(tmp_path, "a/", "b/")
    for name in ("a/", "b/"):
        a_picture(root / f"{name}x.png", 2)
    real = inside._read_one

    def then(context, task, out):
        if task.found.path == "a/page.md":
            a_picture(root / "a/x.png", 3)
        return real(context, task, out)

    patch_inside(monkeypatch, "_read_one", then)
    run(root, ONE)
    monkeypatch.undo()
    assert written(root) == from_nothing(root, engines=[])


def test_a_page_titled_like_its_file_is_read_again(tmp_path):
    root = a_root(tmp_path)
    write(root, "a.html", "<html><head><title>a.html</title></head><body><p>Of words.</p></body></html>")
    write(root, "c.html", "<html><head><title>C</title></head><body><p>Of other words.</p></body></html>")
    write(root, "e.html", "<html><body><p>Of words with no title.</p></body></html>")
    run(root, ONE)
    for old, new in ("ab", "cd", "ef"):
        rename(root, f"{old}.html", f"{new}.html")
    steps = steps_of(root, engines=[])
    assert steps["b.html"] == ("read", NEW) and steps["d.html"] == steps["f.html"] == ("moved", MOVED)
    assert written(root) == from_nothing(root, engines=[])


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("my note.html", b"my\n  note.html"),
        ("caf\u00e9.html", b"caf\xe9.html"),  # in Windows-1252
        ("a.html", b"a&#46;html"),
        ("a.html", b"a.<!-- -->html"),
    ],
)
def test_a_title_that_only_reads_like_the_name_of_the_file(tmp_path, name, title):
    root = a_root(tmp_path)
    (root / name).write_bytes(
        b"<html><head><title>" + title + b"</title></head><body><p>Words.</p></body></html>"
    )
    run(root, ONE)
    rename(root, name, "b.html")
    run(root, ONE)
    assert written(root) == from_nothing(root, engines=[])


def test_a_message_that_names_the_file_has_its_new_name(tmp_path):
    root = a_root(tmp_path)
    write(root, "a.csv", "Code,Rate\nA,1\nB,2\nC,3\n")
    write(root, "a.json", '{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}')
    write(root, "a.xml", "<a><b>1</b><b>2</b><b>3</b><b>4</b><b>5</b></a>")
    small = replace(ONE, max_cells=4)
    run(root, small)
    for kind in ("csv", "json", "xml"):
        rename(root, f"a.{kind}", f"sub/b.{kind}")
    report = run(root, small)
    assert set(told(report.steps).values()) == {REUSED, ("moved", MOVED)}
    found = written(root)
    assert found == from_nothing(root, small, engines=[])
    for kind in ("csv", "json", "xml"):
        document = found[f"{STATE}/files/{file_id(f'sub/b.{kind}')}/document.json"]
        assert f"sub/b.{kind} has more than 4 ".encode() in document


def test_what_was_left_unread_is_read_again_at_the_new_path(tmp_path):
    root, engine = a_root(tmp_path, register_pdf=register(3)), Late(2)
    run(root, ONE, engines=[engine])
    rename(root, "register.pdf", "a.pdf")
    assert steps_of(root, engines=[engine])["a.pdf"] == ("read", NEW)
    assert steps_of(root, engines=[engine])["a.pdf"] == ("read", PARTLY)
    # It is left alone now, wherever it is.
    rename(root, "a.pdf", "b.pdf")
    assert steps_of(root, engines=[engine])["b.pdf"] == ("moved", MOVED)
    assert tried(entries(run(root, ONE, engines=[engine]))["b.pdf"]) == ("review", "ocr", 2, 120)


def test_a_file_that_failed_has_no_reading_to_give(tmp_path):
    root = a_root(tmp_path, bomb_xml=b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    run(root, ONE)
    rename(root, "bomb.xml", "a.xml")
    copy(root, "a.xml", "b.xml")
    assert told(run(root, ONE).steps) == {
        "a.xml": ("read", NEW),
        "b.xml": ("read", NEW),
        "note.md": REUSED,
    }
    assert written(root) == from_nothing(root, engines=[]) and paths(root) == [("bomb.xml", "a.xml")]


def test_a_copy_of_a_file_that_fails_is_read_by_itself(tmp_path, monkeypatch):
    """What the plan cannot know: that the first of them fails."""
    root = a_root(tmp_path, a_pdf=register(1), b_pdf=register(1))
    real = inside._make

    def failing(context, found, *args, **options):
        if found.path == "a.pdf":
            return None, ("file.failed", "It failed.")
        return real(context, found, *args, **options)

    patch_inside(monkeypatch, "_make", failing)
    report = run(root, ONE, engines=[Late()])
    assert told(report.steps) == {"a.pdf": ("read", NEW), "b.pdf": ("read", NEW), "note.md": ("read", NEW)}
    now = entries(report)
    assert (now["a.pdf"].status, now["b.pdf"].status) == ("failed", "ok") and copies(report) == {}


@pytest.mark.parametrize("damage", ["gone", "document", "chunks", "a shape"])
def test_a_stored_output_that_cannot_be_used_has_the_file_read(root, damage):
    folder = root / STATE / "files" / file_id("register.pdf")
    if damage == "gone":
        shutil.rmtree(folder)
    elif damage == "chunks":
        (folder / "chunks.jsonl").write_text("{}\n", encoding="utf8")
    elif damage == "document":
        (folder / "document.json").unlink()
    else:
        (folder / "document.json").write_text("{}", encoding="utf8")
    rename(root, "register.pdf", "a.pdf")
    report = run(root, ONE, engines=[Late()])
    assert told(report.steps)["a.pdf"] == ("read", NEW)
    assert written(root) == from_nothing(root) and paths(root) == [("register.pdf", "a.pdf")]


def test_a_copy_that_comes_before_a_file_whose_output_is_damaged_takes_its_new_reading(root, monkeypatch):
    (root / STATE / "files" / file_id("register.pdf") / "metadata.json").write_text("{")
    copy(root, "register.pdf", "a.pdf")
    reads = count_reads(monkeypatch)
    assert steps_of(root) == {"a.pdf": ("copied", COPIED), "note.md": REUSED, "register.pdf": ("read", LOST)}
    assert reads.paths == ["register.pdf"] and written(root) == from_nothing(root)


def test_fresh_reads_every_file_and_every_copy(root, monkeypatch):
    rename(root, "register.pdf", "a.pdf")
    copy(root, "a.pdf", "b.pdf")
    reads = count_reads(monkeypatch)
    steps = steps_of(root, fresh=True)
    assert steps == {"a.pdf": ("read", NEW), "b.pdf": ("read", NEW), "note.md": ("read", FRESH)}
    assert sorted(reads.paths) == ["a.pdf", "b.pdf", "note.md"] and paths(root) == [("register.pdf", "a.pdf")]


# ---------------------------------------------------------------- under other settings than those of the last run


def test_a_file_moves_while_the_chunk_size_changes(root):
    write(
        root, "long.md", "# A long note\n\n" + "\n\n".join(f"Sentence {n} of many words." for n in range(80))
    )
    run(root, ONE, engines=[Late()])
    config = replace(ONE, chunk_chars=300)
    rename(root, "long.md", "moved.md")
    assert steps_of(root, config)["moved.md"] == ("moved", MOVED)
    assert written(root) == from_nothing(root, config)


def test_a_pattern_that_fits_the_new_path_cuts_the_file(root):
    write(root, "long.md", "# One\n\n" + "\n\n".join(f"## Part {n}\n\nIts words." for n in range(9)))
    write(root, "ragnaroq.toml", '[chunking]\n"sub/*" = "sentences"\n')
    run(root, ONE, engines=[Late()])
    rename(root, "long.md", "sub/long.md")
    report = run(root, ONE, engines=[Late()])
    assert told(report.steps)["sub/long.md"] == ("moved", MOVED)
    assert entries(report)["sub/long.md"].strategy == "sentences"
    assert written(root) == from_nothing(root)


def test_a_file_moves_while_the_trust_rules_change(tmp_path, monkeypatch):
    root = a_root(tmp_path, register_pdf=register(3))
    engine = Late(2)
    run(root, ONE, engines=[engine])
    run(root, ONE, engines=[engine])  # and it is left alone from now on
    rename(root, "register.pdf", "a.pdf")
    reads, config = (
        count_reads(monkeypatch),
        replace(ONE, policy=Policy(accept_native_without_crosscheck=True)),
    )
    report = run(root, config, engines=[engine])
    assert told(report.steps)["a.pdf"] == ("moved", MOVED) and reads.paths == []
    assert entries(report)["a.pdf"].counts["accepted"] == 3


def test_a_changed_reading_setting_reads_one_of_the_copies(root, monkeypatch):
    copy(root, "register.pdf", "a.pdf")
    run(root, ONE, engines=[Late()])
    reads, config = count_reads(monkeypatch), replace(ONE, dpi=150)
    steps = steps_of(root, config)
    assert steps["a.pdf"][0] == "read" and steps["register.pdf"] == ("copied", COPIED)
    assert reads.paths == ["a.pdf"] and written(root) == from_nothing(root, config)


# ---------------------------------------------------------------- copies


@pytest.mark.parametrize("config", [ONE, FOUR], ids=["1 job", "4 jobs"])
def test_a_copy_is_read_once(tmp_path, config, monkeypatch):
    root = a_root(tmp_path, one_pdf=register(3))
    for name in ("sub/one.pdf", "two.pdf"):
        copy(root, "one.pdf", name)
    reads, copied = count_reads(monkeypatch), ("copied", COPIED)
    assert steps_of(root, config) == {
        "note.md": ("read", NEW),
        "one.pdf": ("read", NEW),
        "sub/one.pdf": copied,
        "two.pdf": copied,
    }
    assert sorted(reads.paths) == ["note.md", "one.pdf"]
    # A copy that comes later is one too, though its name comes first.
    copy(root, "one.pdf", "a.pdf")
    report = run(root, config, engines=[Late()])
    assert told(report.steps)["a.pdf"] == copied and len(reads.paths) == 2 and paths(root) == []
    assert copies(report) == dict.fromkeys(("a.pdf", "sub/one.pdf", "two.pdf"), "one.pdf")
    says = {}
    for chunk in chunks_of(root):
        says.setdefault(chunk["metadata"]["path"], []).append((chunk["text"], chunk["anchors"]))
    assert says["a.pdf"] == says["one.pdf"] == says["sub/one.pdf"] == says["two.pdf"]
    assert written(root) == from_nothing(root, config)


def test_two_copies_where_the_first_is_deleted_keep_one_reading(root, monkeypatch):
    copy(root, "register.pdf", "z.pdf")
    assert copies(run(root, ONE, engines=[Late()])) == {"z.pdf": "register.pdf"}
    before = entries(run(root, ONE, engines=[Late()]))["z.pdf"]
    reads = count_reads(monkeypatch)
    (root / "register.pdf").unlink()
    assert steps_of(root) == {"note.md": REUSED, "z.pdf": REUSED}
    report = run(root, ONE, engines=[Late()])
    now = entries(report)["z.pdf"]
    assert reads.paths == [] and copies(report) == {} and now.chunk_ids == before.chunk_ids != []
    assert {chunk["id"] for chunk in chunks_of(root)} >= set(now.chunk_ids) and moves(root) == []
    assert written(root) == from_nothing(root)


def test_one_of_two_new_copies_is_the_file_that_moved(root, monkeypatch):
    reads = count_reads(monkeypatch)
    copy(root, "register.pdf", "a.pdf")
    rename(root, "register.pdf", "b.pdf")
    assert steps_of(root) == {"a.pdf": ("moved", MOVED), "b.pdf": ("copied", COPIED), "note.md": REUSED}
    report = run(root, ONE, engines=[Late()])
    assert reads.paths == [] and copies(report) == {"b.pdf": "a.pdf"}


def test_a_link_is_a_copy(root, monkeypatch):
    reads = count_reads(monkeypatch)
    (root / "z.pdf").symlink_to("register.pdf")
    assert steps_of(root)["z.pdf"] == ("copied", COPIED) and reads.paths == []


def test_an_index_that_knows_no_copies_marks_them_and_lists_nothing(root):
    copy(root, "register.pdf", "z.pdf")
    run(root, ONE, engines=[Late()])
    manifest = root / STATE / "manifest.json"
    marked = manifest.read_bytes()
    older = json.loads(marked)
    for entry in older["files"]:
        entry.pop("duplicate_of", None)
    manifest.write_text(json.dumps(older, indent=2), encoding="utf8")
    report = run(root, ONE, engines=[Late()])
    assert set(told(report.steps).values()) == {REUSED} and manifest.read_bytes() == marked
    assert not any(value for key, value in report.changes if key not in ("run", "before", "after"))


def test_a_manifest_without_copies_is_written_as_before(root):
    assert b"duplicate_of" not in (root / STATE / "manifest.json").read_bytes()


# ---------------------------------------------------------------- the names, a run that is killed, and a file on the way


def test_the_names_model_is_asked_once_for_a_file_that_moves_and_for_its_copies(tmp_path):
    root = a_root(tmp_path, register_pdf=register(2))
    copy(root, "register.pdf", "z.pdf")
    namer = FakeNamer(reply(issuer=("Entry 1",)))
    first = entries(run(root, ONE, engines=[Late()], namer=namer))
    asked = len(namer.calls)
    assert sum("Entry 1" in call for call in namer.calls) == 1
    assert first["z.pdf"].names == first["register.pdf"].names != ""
    rename(root, "register.pdf", "a.pdf")
    copy(root, "a.pdf", "b.pdf")
    now = entries(run(root, ONE, engines=[Late()], namer=namer))
    assert len(namer.calls) == asked and now["a.pdf"].names == now["b.pdf"].names == first["z.pdf"].names
    assert written(root) == from_nothing(root, namer=namer)


def test_a_move_that_a_killed_run_made_is_listed_by_the_next(root, monkeypatch):
    rename(root, "register.pdf", "a.pdf")
    real = an_interrupt_after_installing(monkeypatch, {"a.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=[Late()])
    patch_inside(monkeypatch, "_install", real)
    assert steps_of(root) == {"a.pdf": REUSED, "note.md": REUSED}
    assert paths(root) == [("register.pdf", "a.pdf")] and moves(root)[0]["chunks"]
    assert written(root) == from_nothing(root)


def test_a_file_that_changes_before_it_is_moved_is_read(root, monkeypatch):
    """Its bytes are looked at once more when its turn comes."""
    rename(root, "register.pdf", "a.pdf")
    real = inside._read_file

    def later(found, *args):
        read = real(found, *args)
        if found.path == "a.pdf":
            (root / "a.pdf").write_bytes(register(1))
        return read

    patch_inside(monkeypatch, "_read_file", later)
    report = run(root, ONE, engines=[Late()])
    assert told(report.steps)["a.pdf"] == ("read", NEW) and entries(report)["a.pdf"].counts["pages"] == 1
    assert paths(root) == [] and report.changes.removed == [file_id("register.pdf")]


def test_a_file_that_goes_before_it_is_moved_is_left_out(root, monkeypatch):
    rename(root, "register.pdf", "sub/a.pdf")
    real = inside._read_file

    def later(found, *args):
        read = real(found, *args)
        if found.path == "sub/a.pdf":
            shutil.rmtree(root / "sub", ignore_errors=True)
        return read

    patch_inside(monkeypatch, "_read_file", later)
    report = run(root, ONE, engines=[Late()])
    assert told(report.steps)["sub/a.pdf"] == ("skipped", "unreadable") and moves(root) == []


def test_the_output_does_not_depend_on_the_number_of_jobs(tmp_path):
    written = []
    for jobs in (1, 4):
        root = a_root(tmp_path, a_pdf=register(1), b_pdf=register(2), c_pdf=register(3))
        run(root, ONE, engines=[Late()])
        rename(root, "a.pdf", "sub/a.pdf")
        rename(root, "b.pdf", "a.pdf")
        copy(root, "c.pdf", "b.pdf")
        (root / "c.pdf").write_bytes(register(4))
        copy(root, "c.pdf", "d.pdf")
        report = run(root, Config(jobs=jobs), engines=[Late()])
        written.append((outputs(root), moves(root), told(report.steps)))
        shutil.rmtree(root)
    assert written[0] == written[1]
    assert written[0][1] and written[0][2] == {
        "a.pdf": ("moved", MOVED),
        "b.pdf": ("moved", MOVED),
        "c.pdf": ("read", CHANGED),
        "d.pdf": ("copied", COPIED),
        "note.md": REUSED,
        "sub/a.pdf": ("moved", MOVED),
    }


def test_a_scan_that_moves_is_not_read_by_ocr(tmp_path, scanned_pdf):
    root = a_root(tmp_path, scan_pdf=scanned_pdf.read_bytes())
    engine = FakeEngine("one", [(TITLE, BOX_A), (DUE, BOX_B)])
    run(root, ONE, engines=[engine])

    def refuse(image, languages):
        raise AssertionError("a page was read again")

    engine.read = refuse
    rename(root, "scan.pdf", "scans/2026.pdf")
    report = run(root, ONE, engines=[engine])
    entry = entries(report)["scans/2026.pdf"]
    assert told(report.steps)["scans/2026.pdf"] == ("moved", MOVED)
    document = json.loads((file_folder(root, entry) / "document.json").read_bytes())
    assert document["source"]["filename"] == "scans/2026.pdf" and os.listdir(file_folder(root, entry))
    cites = {c["metadata"]["cite"] for c in chunks_of(root) if c["metadata"]["file_id"] == entry.file_id}
    assert cites and all(cite.startswith("scans/2026.pdf, ") for cite in cites)


def test_a_failure_is_tried_with_the_reading_of_a_copy(tmp_path, monkeypatch):
    """A file that failed for want of time takes the reading of a copy that did not."""
    root = a_root(tmp_path, a_pdf=register(1), z_pdf=register(1))
    real = inside._make

    def failing(context, found, *args, **options):
        if found.path == "a.pdf":
            return None, ("file.timeout", "It ran out of time.")
        return real(context, found, *args, **options)

    patch_inside(monkeypatch, "_make", failing)
    assert told(run(root, ONE, engines=[Late()]).steps)["z.pdf"] == ("read", NEW)
    assert told(run(root, ONE, engines=[Late()]).steps)["a.pdf"] == ("copied", COPIED)
    assert entries(run(root, ONE, engines=[Late()]))["a.pdf"].status == "ok"
