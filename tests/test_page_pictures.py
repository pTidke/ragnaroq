"""The pictures that a web page or a Markdown file shows are files of their own, so the page's bytes do not tell
that one of them changed. The page's entry says what they were when it was read (`FileEntry.pictures`)."""

import errno
import hashlib
import json
import os
import shutil
import sys
from dataclasses import replace

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from folder_parts import inside, patch_inside
from test_folder import an_interrupt_after_installing, changes, count_reads, entries, run
from test_folder_retry import NOTHING, Late, a_picture, outputs, tried
from test_folder_steps import steps_of, told

from ragnaroq import Config, folder
from ragnaroq.config import Policy
from ragnaroq.folder import STATE

ONE = Config(jobs=1)
PICTURES = "a picture that it shows was added, changed or removed"
READ, REUSED = ("read", PICTURES), ("reused", "")
PAGES = {
    "page.md": "# The harbour\n\n![Berth 3](x.png)\n",
    "page.html": "<h1>The harbour</h1><p>Berth 3:</p><img src='x.png'>",
    "raw.md": "# The harbour\n\n<p><img src='x.png'></p>\n",
}


def a_page(tmp_path, name="page.md", text=None):
    """A folder with one page, and a note that shows no picture."""
    root = tmp_path / "root"
    root.mkdir()
    (root / name).write_text(PAGES[name] if text is None else text, encoding="utf8")
    (root / "note.md").write_text("# A note\n\nIt shows no picture.\n", encoding="utf8")
    return root


def step_of(root, name="page.md", config=ONE, engines=(), **options):
    """What the plan and the run after it do with the page. Everything else but pictures is left as it was."""
    steps = steps_of(root, config, engines=list(engines), **options)
    assert all(done == REUSED or done[0] == "skipped" for path, done in steps.items() if path != name)
    return steps[name]


def as_if_new(root, tmp_path, config=ONE, engines=()):
    """Whether the index of `root` is what a first run would make of the folder now."""
    whole = tmp_path / "whole"
    shutil.copytree(root, whole, symlinks=True, ignore=shutil.ignore_patterns(STATE))
    run(whole, config, engines=list(engines))
    same = outputs(root) == outputs(whole)
    shutil.rmtree(whole)
    return same


def flags_of(root, name="page.md"):
    """The rules of the flags of each picture of the page, in its stored document."""
    document = json.loads((stored(root, name) / "document.json").read_bytes())
    return [[flag["rule"] for flag in figure["flags"]] for figure in document["pages"][0]["figures"]]


def entry_of(root, name="page.md"):
    listed = json.loads((root / STATE / "manifest.json").read_bytes())["files"]
    return next(entry for entry in listed if entry["path"] == name)


def stored(root, name="page.md"):
    return root / STATE / "files" / entry_of(root, name)["file_id"]


# ---- a picture that comes, changes or goes


@pytest.mark.parametrize("name", PAGES)
def test_a_page_is_read_again_when_its_picture_is_added(name, tmp_path):
    root = a_page(tmp_path, name)
    run(root, ONE)
    assert "image.not-found" in flags_of(root, name)[0] and entry_of(root, name)["status"] == "review"
    a_picture(root / "x.png", 1)
    assert step_of(root, name) == READ
    assert "image.not-found" not in flags_of(root, name)[0]
    assert as_if_new(root, tmp_path) and step_of(root, name) == REUSED


@pytest.mark.parametrize("name", PAGES)
def test_a_page_is_read_again_when_its_picture_is_changed(name, tmp_path):
    root = a_page(tmp_path, name)
    a_picture(root / "x.png", 1)
    run(root, ONE)
    before = (root / "x.png").stat()
    a_picture(root / "x.png", 2)
    os.utime(root / "x.png", ns=(before.st_atime_ns, before.st_mtime_ns))  # its time says nothing
    assert step_of(root, name) == READ
    (saved,) = (stored(root, name) / "images").iterdir()
    assert saved.read_bytes() == (root / "x.png").read_bytes()
    assert as_if_new(root, tmp_path) and step_of(root, name) == REUSED


@pytest.mark.parametrize("name", PAGES)
def test_a_page_is_read_again_when_its_picture_is_removed(name, tmp_path):
    root = a_page(tmp_path, name)
    a_picture(root / "x.png", 1)
    run(root, ONE)
    assert "image.not-found" not in flags_of(root, name)[0]
    (root / "x.png").unlink()
    assert step_of(root, name) == READ
    assert "image.not-found" in flags_of(root, name)[0]
    assert as_if_new(root, tmp_path) and step_of(root, name) == REUSED


@pytest.mark.parametrize("jobs", [1, 4])
def test_the_text_read_from_a_changed_picture_is_listed_in_changes_json(jobs, tmp_path):
    root, config, engines = a_page(tmp_path, text="![](x.png)\n"), Config(jobs=jobs), [Late()]
    a_picture(root / "x.png", 1)
    run(root, config, engines=engines)
    a_picture(root / "x.png", 2)
    assert step_of(root, config=config, engines=engines) == READ
    page = entry_of(root)
    assert (
        changes(root)["changed"] == [page["file_id"]] and changes(root)["chunks_changed"] == page["chunk_ids"]
    )
    assert as_if_new(root, tmp_path, config, engines)


def test_a_picture_that_says_nothing_new_lists_nothing_in_changes_json(tmp_path):
    root = a_page(tmp_path)
    a_picture(root / "x.png", 1)
    run(root, ONE)
    a_picture(root / "x.png", 2)
    assert step_of(root) == READ and changes(root) == NOTHING


def test_a_page_that_changed_with_its_picture_says_so(tmp_path):
    root = a_page(tmp_path)
    run(root, ONE)
    a_picture(root / "x.png", 1)
    (root / "page.md").write_text("Other words.\n\n![](x.png)\n", encoding="utf8")
    assert step_of(root) == ("read", folder.CHANGED)


# ---- which pictures are the page's


def test_every_way_to_name_a_picture_beside_the_page(tmp_path):
    names = ("a b.png", "in/deep/c.png", "d.png", "e.png")
    root = a_page(
        tmp_path,
        text="![](a%20b.png)\n\n![](./in/x/../deep/c.png)\n\n![](d.png?v=2#top)\n\n<img src=' e.png '>\n",
    )
    (root / "in" / "deep").mkdir(parents=True)
    for name in names:
        a_picture(root / name, 1)
    run(root, ONE)
    assert not any("image.not-found" in flags for flags in flags_of(root))
    for name in names:
        a_picture(root / name, 2)
        assert (name, step_of(root)) == (name, READ)
        assert step_of(root) == REUSED


def test_other_files_beside_a_page_do_not_matter(tmp_path):
    root = a_page(tmp_path)
    a_picture(root / "x.png", 1)
    run(root, ONE)
    a_picture(root / "y.png", 1)
    (root / "x.png").rename(root / "z.png")
    (root / "z.png").rename(root / "x.png")
    assert step_of(root) == REUSED


@pytest.mark.parametrize(
    "text",
    [
        "# No picture\n",
        "![](https://example.com/x.png)\n",
        "![](data:image/png;base64,AAAA)\n",
        "![](../x.png)\n\n![](/x.png)\n\n![]()\n",
    ],
)
def test_the_entry_of_a_page_without_a_picture_beside_it_is_as_it_was(text, tmp_path):
    root = a_page(tmp_path, text=text)
    run(root, ONE)
    assert "pictures" not in entry_of(root) and not (stored(root) / "pictures.json").exists()
    assert "pictures" not in json.loads((stored(root) / "entry.json").read_bytes())


def test_the_entry_of_a_page_with_pictures_holds_one_digest(tmp_path):
    """However many there are: every search loads the manifest."""
    text = "".join(f"![]({number}.png)\n\n" for number in range(300))
    root = a_page(tmp_path, text=text)
    a_picture(root / "7.png", 1)
    run(root, ONE)
    listed = json.loads((stored(root) / "pictures.json").read_bytes())
    assert len(listed) == 300 and listed["8.png"] == "image.not-found"
    assert listed["7.png"] == hashlib.sha256((root / "7.png").read_bytes()).hexdigest()
    assert len(entry_of(root)["pictures"]) == 64


def test_a_picture_that_a_link_leads_to(tmp_path):
    root, outside = a_page(tmp_path), tmp_path / "outside.png"
    (root / "assets").mkdir()
    for number, name in enumerate(("one.png", "two.png"), 1):
        a_picture(root / "assets" / name, number)
    a_picture(outside, 3)
    link = root / "x.png"
    link.symlink_to("assets/one.png")
    run(root, ONE)
    assert step_of(root) == REUSED
    a_picture(root / "assets" / "one.png", 4)
    assert step_of(root) == READ
    link.unlink()
    link.symlink_to("assets/two.png")
    assert step_of(root) == READ
    link.unlink()
    link.symlink_to(outside)
    assert step_of(root) == READ and "image.outside-folder" in flags_of(root)[0]
    a_picture(outside, 5)  # which nobody opens
    assert step_of(root) == REUSED


def test_a_page_that_is_a_link_shows_the_pictures_beside_the_file_it_leads_to(tmp_path):
    root = a_page(tmp_path)
    for name in ("one", "two"):
        (root / name).mkdir()
        (root / name / "linked.txt").write_bytes((root / "page.md").read_bytes())
    a_picture(root / "one" / "x.png", 1)
    a_picture(root / "two" / "x.png", 2)
    a_picture(root / "x.png", 3)
    link = root / "page.md"
    link.unlink()
    link.symlink_to("one/linked.txt")
    run(root, ONE)
    a_picture(root / "x.png", 4)
    assert step_of(root) == REUSED
    a_picture(root / "one" / "x.png", 5)
    assert step_of(root) == READ
    link.unlink()
    link.symlink_to("two/linked.txt")  # the same bytes, beside another picture
    assert step_of(root) == READ and as_if_new(root, tmp_path)


def test_what_is_no_file_is_no_picture(tmp_path):
    root = a_page(tmp_path)
    (root / "x.png").mkdir()
    run(root, ONE)
    assert "image.not-found" in flags_of(root)[0]
    (root / "x.png").rmdir()
    os.mkfifo(root / "x.png")
    assert step_of(root) == REUSED  # and nobody waits for it
    (root / "x.png").unlink()
    assert step_of(root) == REUSED


def test_a_picture_that_is_left_out_of_the_index_is_still_one_of_its_page(tmp_path):
    root, config = a_page(tmp_path), replace(ONE, exclude=("x.png",))
    a_picture(root / "x.png", 1)
    run(root, config)
    a_picture(root / "x.png", 2)
    assert step_of(root, config=config) == READ


class Broken:
    """An open file on a disk that fails."""

    def __init__(self, handle):
        self.handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.handle.close()

    def read(self, size):
        raise OSError(errno.EIO, "Input/output error")


def test_a_picture_that_cannot_be_read_does_not_cost_the_page(tmp_path, monkeypatch):
    # The walk does not open the picture, which would stop the run.
    root, config = a_page(tmp_path), replace(ONE, isolate_pages=False, exclude=("x.png",))
    a_picture(root / "x.png", 1)
    run(root, config)
    picture, real = (root / "x.png").stat().st_ino, os.fdopen

    def fdopen(fd, *args, **named):
        handle = real(fd, *args, **named)
        return Broken(handle) if os.fstat(fd).st_ino == picture else handle

    with monkeypatch.context() as patched:
        patched.setattr(os, "fdopen", fdopen)
        assert told(run(root, config, engines=[]).steps)["page.md"] == READ
        assert entry_of(root)["status"] == "review" and "image.unreadable" in flags_of(root)[0]
        assert told(run(root, config, engines=[]).steps)["page.md"] == REUSED
    assert step_of(root, config=config) == READ and as_if_new(root, tmp_path, config)


# ---- pictures that are not read for their size


def test_a_picture_that_is_too_large_is_not_read_in_every_run(tmp_path):
    root, small = a_page(tmp_path), replace(ONE, max_image_bytes=100)
    (root / "x.png").write_bytes(b"x" * 101)
    run(root, small)
    assert "image.too-large" in flags_of(root)[0] and step_of(root, config=small) == REUSED
    (root / "x.png").write_bytes(b"x" * 100)
    assert step_of(root, config=small) == READ and "image.too-large" not in flags_of(root)[0]
    (root / "x.png").write_bytes(b"x" * 101)
    assert step_of(root, config=small) == READ and "image.too-large" in flags_of(root)[0]


def test_a_picture_that_there_was_no_room_for_is_not_read_in_every_run(tmp_path):
    """All the pictures of a page may take `max_unzipped_bytes` together. Those in the page itself count."""
    root, small = a_page(tmp_path, text="![](a.png)\n\n![](b.png)\n"), replace(ONE, max_unzipped_bytes=150)
    (root / "a.png").write_bytes(b"a" * 100)
    (root / "b.png").write_bytes(b"b" * 100)
    run(root, small)
    assert ["image.too-large" in flags for flags in flags_of(root)] == [False, True]
    assert step_of(root, config=small) == REUSED
    (root / "b.png").write_bytes(b"b" * 50)
    assert step_of(root, config=small) == READ
    assert ["image.too-large" in flags for flags in flags_of(root)] == [False, False]
    assert step_of(root, config=small) == REUSED


# ---- an index that was made before


def before_the_record(root):
    """The index as a version without the record left it."""
    for path in (root / STATE).rglob("*.json"):
        if path.name == "pictures.json":
            path.unlink()
        elif path.name in ("manifest.json", "entry.json"):
            lines = path.read_text(encoding="utf8").splitlines()
            path.write_text("\n".join(line for line in lines if '"pictures": ' not in line), encoding="utf8")
            json.loads(path.read_bytes())


def test_the_pages_of_an_older_index_are_not_read_again(tmp_path):
    root = a_page(tmp_path)
    a_picture(root / "x.png", 1)
    run(root, ONE)
    before_the_record(root)
    held, entry = outputs(root), entry_of(root)
    assert step_of(root) == REUSED and outputs(root) == held and changes(root) == NOTHING
    a_picture(root / "x.png", 2)  # which nobody can know
    assert step_of(root) == REUSED and entry_of(root) == entry and changes(root) == NOTHING


def test_a_page_of_an_older_index_gets_its_record_when_it_is_read(tmp_path):
    root = a_page(tmp_path)
    run(root, ONE)
    before_the_record(root)
    assert run(root, ONE, fresh=True).failed == 0
    a_picture(root / "x.png", 1)
    assert step_of(root) == READ


# ---- the record goes with the output


@pytest.mark.parametrize(
    ("other", "action"),
    [
        (replace(ONE, chunk_chars=600), "cut"),
        (replace(ONE, policy=Policy(min_similarity=0.8)), "judged"),
    ],
)
def test_a_page_that_is_only_judged_or_cut_again_keeps_its_record(other, action, tmp_path):
    root, engines = a_page(tmp_path), [Late()]
    a_picture(root / "x.png", 1)
    run(root, ONE, engines=engines)
    record = entry_of(root)["pictures"]
    assert told(run(root, other, engines=engines).steps)["page.md"][0] == action
    assert entry_of(root)["pictures"] == record and step_of(root, config=other, engines=engines) == REUSED
    a_picture(root / "x.png", 2)
    assert step_of(root, config=other, engines=engines) == READ


def test_a_page_whose_picture_and_settings_changed_is_read(tmp_path):
    root = a_page(tmp_path)
    (root / "note.md").unlink()  # its stored document would name the settings that it was read with
    run(root, ONE)
    a_picture(root / "x.png", 1)
    smaller = replace(ONE, chunk_chars=600)
    assert told(run(root, smaller).steps)["page.md"] == READ
    assert as_if_new(root, tmp_path, smaller)


@pytest.mark.parametrize("damage", ["missing", "{", "[]", "{}", '{"x.png": 1}'])
def test_a_record_that_is_lost_is_made_again(damage, tmp_path):
    root = a_page(tmp_path)
    run(root, ONE)
    held, record = outputs(root), stored(root) / "pictures.json"
    if damage == "missing":
        record.unlink()
    else:
        record.write_text(damage, encoding="utf8")
    assert step_of(root) == ("read", folder.LOST) and outputs(root) == held


@pytest.mark.parametrize("name", ["../outside.png", "in/../../outside.png", "/etc/hostname", "x.png/"])
def test_a_planted_record_leads_to_no_file_outside_the_folder(name, tmp_path, monkeypatch):
    root = a_page(tmp_path)
    (tmp_path / "outside.png").write_bytes(b"outside")
    run(root, ONE)
    held, folder_of = outputs(root), stored(root)
    record = json.dumps({name: "image.not-found"}).encode()
    entry = json.loads((folder_of / "entry.json").read_bytes()) | {
        "pictures": hashlib.sha256(record).hexdigest()
    }
    (folder_of / "pictures.json").write_bytes(record)
    (folder_of / "entry.json").write_text(json.dumps(entry), encoding="utf8")
    looked, real = [], inside.Pictures._look
    monkeypatch.setattr(
        inside.Pictures, "_look", lambda self, *about: looked.append(about) or real(self, *about)
    )
    assert step_of(root) == ("read", folder.LOST) and outputs(root) == held and looked == []


def test_the_record_is_of_the_picture_that_was_read(tmp_path, monkeypatch):
    """Not of what is there once the page is read, OCR included: that may be another."""
    root, real = a_page(tmp_path), inside._make
    a_picture(root / "x.png", 1)

    def slow(context, found, read, out, *args, **kwargs):
        made = real(context, found, read, out, *args, **kwargs)
        if found.path == "page.md":
            a_picture(root / "x.png", 2)
        return made

    with monkeypatch.context() as patched:
        patch_inside(patched, "_make", slow)
        run(root, ONE)
    assert step_of(root) == READ and as_if_new(root, tmp_path)


# ---- a page of which something was left unread, and a run that was killed


def test_a_second_try_is_not_compared_with_the_reading_of_another_picture(tmp_path):
    """It would have less of a picture that is gone, and the page would go on showing it."""
    root, engine = a_page(tmp_path, text="![](x.png)\n\n![](y.png)\n"), Late(2)
    a_picture(root / "x.png", 1)
    a_picture(root / "y.png", 2)
    run(root, ONE, engines=[engine])
    (root / "x.png").unlink()
    assert step_of(root, engines=[engine]) == READ
    assert "image.not-found" in flags_of(root)[0]
    # The tries at the pictures that are there now are counted from the start.
    assert entry_of(root)["attempts"] == 1
    assert tried(entries(run(root, ONE, engines=[engine]))["page.md"]) == ("review", "ocr", 2, 120)
    assert step_of(root, engines=[engine]) == REUSED


@pytest.mark.parametrize("engines", [[], [Late()]], ids=["no OCR", "OCR"])
def test_a_killed_run_keeps_the_pages_that_it_read_again(engines, tmp_path, monkeypatch):
    root = a_page(tmp_path, text="# The harbour\n\n![](x.png)\n")
    a_picture(root / "x.png", 1)
    run(root, ONE, engines=engines)
    a_picture(root / "x.png", 2)
    real = an_interrupt_after_installing(monkeypatch, {"page.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE, engines=engines)
    patch_inside(monkeypatch, "_install", real)
    assert step_of(root, engines=engines) == REUSED
    # Its chunks may say something else than those of the last run that ended.
    assert changes(root)["changed"] == [entry_of(root)["file_id"]]
    assert as_if_new(root, tmp_path, engines=engines) and step_of(root, engines=engines) == REUSED


@pytest.mark.parametrize("known", [True, False], ids=["the page was edited", "a first run"])
def test_a_picture_that_changed_after_the_kill_is_seen(known, tmp_path, monkeypatch):
    root = a_page(tmp_path)
    if known:
        run(root, ONE)
        (root / "page.md").write_text("Other words.\n\n![](x.png)\n", encoding="utf8")
    a_picture(root / "x.png", 1)
    real = an_interrupt_after_installing(monkeypatch, {"page.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, ONE)
    patch_inside(monkeypatch, "_install", real)
    a_picture(root / "x.png", 2)
    assert steps_of(root, engines=[])["page.md"] == ("read", folder.CHANGED if known else folder.NEW)
    assert as_if_new(root, tmp_path)


# ---- what it costs


def test_a_picture_of_many_pages_is_opened_once_in_a_run(tmp_path, monkeypatch):
    root = a_page(tmp_path)
    for number in range(20):
        (root / f"{number}.md").write_text(f"# Page {number}\n\n![](x.png)\n", encoding="utf8")
    a_picture(root / "x.png", 1)
    run(root, ONE)
    opened, real = [], os.open

    def open_(path, *args, **named):
        opened.append(path)
        return real(path, *args, **named)

    reads = count_reads(monkeypatch)
    monkeypatch.setattr(os, "open", open_)
    run(root, ONE)
    # Twice: the walk lists the picture as a file of the folder too, and looks at its first bytes.
    assert reads.paths == [] and opened.count("x.png") == 2


@pytest.mark.parametrize("name", ["x.png", "pictures.json"])
def test_no_room_to_look_at_a_picture_is_no_change_of_it(name, tmp_path, monkeypatch):
    """Taken for one, the page would be read again. The run stops, or goes on with fewer jobs."""
    root, full, real = a_page(tmp_path), [], os.open
    (root / "pictures").mkdir()
    shutil.move(root / "page.md", root / "pictures")
    a_picture(root / "pictures" / "x.png", 1)
    run(root, ONE)
    before = outputs(root)

    def open_(path, *args, **named):
        looks = path == name and sys._getframe(1).f_code.co_name != "_open_found"  # not the walk's look at it
        if looks and full:
            full.pop()
            raise OSError(errno.EMFILE, "Too many open files")
        return real(path, *args, **named)

    monkeypatch.setattr(os, "open", open_)
    full[:] = [1]
    with pytest.raises(OSError, match="Too many open files"):
        run(root, ONE)
    full[:] = [1]
    report = run(root, Config(jobs=4))
    assert not full and told(report.steps)["pictures/page.md"] == REUSED
    assert outputs(root) == before


def test_the_first_look_at_a_picture_is_the_one_that_is_recorded(tmp_path):
    """It came while the page was read: the first of its two figures says that it is not there."""
    from ragnaroq.readers import _images

    images = _images.Images((str(tmp_path), ()), Config())
    assert images.load("x.png").data is None
    a_picture(tmp_path / "x.png", 1)
    assert images.load("./x.png").data is not None and images.states == {"x.png": "image.not-found"}
