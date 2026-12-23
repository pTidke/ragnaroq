"""A file's reading key holds what the reading of its format uses, and nothing else, and an index that 0.6.1
made goes on being used although its keys were made another way."""

import json
import shutil
from dataclasses import dataclass, fields, replace
from pathlib import Path

import pytest
from conftest import FakeNamer, reply
from test_folder import changes, count_reads, entries, run, small

from ragnaroq import Config, folder, isolation
from ragnaroq.config import RULE_VERSIONS, NamesSettings, Policy, ThirdReaderSettings
from ragnaroq.folder import STATE, FileEntry, Manifest
from ragnaroq.isolation import BudgetExceeded
from ragnaroq.model import Document
from ragnaroq.readers import ReaderUnavailable
from ragnaroq.semantic import stage

FIXTURE = Path(__file__).parent / "fixtures" / "index_0_6_1"
PDF = {"pdf"}
PICTURES = {"docx", "xlsx", "pptx", "html", "md"}  # the other formats that may hold images
OTHERS = PICTURES | {"json", "xml", "csv"}
ALL = PDF | OTHERS


class Named:
    """An engine, a third reader or an image describer: only its name and version matter here."""

    def __init__(self, name="tesseract", version="5.3.4"):
        self.name, self._version = name, version

    def version(self):
        return self._version


ENGINE, THIRD, DESCRIBER = Named(), Named("paddle-vl", "1"), Named("smol", "2")


def keys(config=None, engines=(ENGINE,), third=THIRD, describer=DESCRIBER, key=folder._hash):
    settings = folder._settings(config or Config(), list(engines), third, describer)
    return {fmt: key(settings, fmt) for fmt in ALL}


def moved(one: dict, other: dict) -> set[str]:
    return {fmt for fmt in ALL if one[fmt] != other[fmt]}


# ---------------------------------------------------------------- what is in a key


def test_the_default_keys_are_pinned(monkeypatch):
    monkeypatch.setattr(folder, "_reader_name", lambda fmt: f"the {fmt} reader")
    settings = folder._settings(Config(), [], None)
    every = {"exclude_scripts": [], "max_bytes": 104_857_600}
    images = {"languages": ["eng"], "max_render_pixels": 16_000_000}
    files = {
        "max_depth": 200,
        "max_cells": 200_000,
        "max_unzipped_bytes": 524_288_000,
        "max_zip_entries": 10_000,
        "max_image_bytes": 20_971_520,
        "max_figure_ocr_lines": 20_000,
        "rules": "0.6",
    }
    pages = {
        "dpi": 200,
        "max_pages": 1000,
        "min_native_chars": 20,
        "blank_dark_fraction": 0.0005,
        "native_crosscheck_engines": 1,
        "low_res_source_dpi": 150,
        "low_res_render_dpi": 300,
        "min_render_dpi": 100,
        "drop_furniture": True,
        "max_page_chars": 200_000,
        "page_timeout_seconds": 60.0,
        "page_memory_mb": 2048,
        "accept_native_without_crosscheck": False,
        "rules": "0.6",
    }
    versions = {fmt: "1" if fmt in ("xlsx", "csv") else "2" for fmt in ALL}
    for fmt in ALL:
        expected = {
            "format": fmt,
            "reader": f"the {fmt} reader",
            "reading_version": versions[fmt],
            "every": every,
        }
        if fmt == "pdf":
            expected |= {"pdf": pages, "images": images, "ocr": None, "third": None}
        elif fmt in PICTURES:
            expected |= {"files": files, "images": images, "ocr": None, "describe": None}
        else:
            expected |= {"files": files}
        assert json.loads(json.dumps(folder._body(settings, fmt))) == expected, fmt


def test_the_engines_and_models_of_a_run_are_in_the_key_with_their_rules():
    settings = folder._settings(Config(), [ENGINE, Named("easyocr", "1.7")], THIRD, DESCRIBER)
    ocr = {
        "engines": [["tesseract", "5.3.4"], ["easyocr", "1.7"]],
        "min_similarity": 0.9,
        "same_letters": False,
        "accept_single_ocr_reading": False,
        "rules": "0.6",
    }
    third = {
        "reader": ["paddle-vl", "1"],
        "third_reader_letter_ratio": 1.15,
        "third_reader_neighbour_words": 4,
        "rules": "0.6",
    }
    for fmt in ALL:
        body = folder._body(settings, fmt)
        assert body.get("ocr") == (ocr if fmt in PDF | PICTURES else None)
        assert body.get("third") == (third if fmt == "pdf" else None)
        assert body.get("describe") == (["smol", "2"] if fmt in PICTURES else None)


CONFIG_FIELDS = {  # each field of Config: another value, and the formats whose key it is in
    "dpi": (300, PDF),
    "languages": (("eng", "hin"), PDF | PICTURES),
    "max_bytes": (9, ALL),
    "max_pages": (9, PDF),
    "max_render_pixels": (9, PDF | PICTURES),
    "min_native_chars": (9, PDF),
    "blank_dark_fraction": (0.5, PDF),
    "exclude_scripts": (("Deva",), ALL),
    "chunk_chars": (900, set()),  # in the chunking key
    "native_crosscheck_engines": (2, PDF),
    "low_res_source_dpi": (90, PDF),
    "low_res_render_dpi": (400, PDF),
    "min_render_dpi": (90, PDF),
    "drop_furniture": (False, PDF),
    "isolate_pages": (False, set()),
    "page_timeout_seconds": (9.0, PDF),
    "page_memory_mb": (512, PDF),
    "file_timeout_seconds": (9.0, set()),  # a failure records the limit it broke
    "ocr_timeout_seconds": (9.0, set()),  # so does what OCR did not read in time
    "max_page_chars": (9, PDF),
    "max_depth": (9, OTHERS),
    "max_cells": (9, OTHERS),
    "max_unzipped_bytes": (9, OTHERS),
    "max_zip_entries": (9, OTHERS),
    "max_image_bytes": (9, OTHERS),
    "max_figure_ocr_lines": (9, OTHERS),
    "jobs": (3, set()),
    "policy": (Policy(version="another"), set()),  # its fields are below; its version is in document.json
    "third_reader": (ThirdReaderSettings(dpi=200, budget_seconds=9.0), set()),
    "names": (NamesSettings(seconds=9.0), set()),
}
POLICY_FIELDS = {
    "version": ("another", set()),
    "min_similarity": (0.8, PDF | PICTURES),
    "accept_native_without_crosscheck": (True, PDF),
    "accept_single_ocr_reading": (True, PDF | PICTURES),
    "same_letters": (True, PDF | PICTURES),
    "third_reader_letter_ratio": (2.0, PDF),
    "third_reader_neighbour_words": (9, PDF),
}


def test_every_field_is_placed():
    """A field missing here is one nobody placed: it goes in every key, and every file is read again."""
    assert set(CONFIG_FIELDS) == {field.name for field in fields(Config)}
    assert set(POLICY_FIELDS) == {field.name for field in fields(Policy)}
    assert not set(CONFIG_FIELDS) & set(POLICY_FIELDS)  # a key names a setting by its name alone


@pytest.mark.parametrize("name", CONFIG_FIELDS)
def test_a_setting_enters_only_the_keys_of_the_formats_that_use_it(name):
    value, formats = CONFIG_FIELDS[name]
    assert getattr(Config(), name) != value
    assert moved(keys(), keys(replace(Config(), **{name: value}))) == formats


@pytest.mark.parametrize("name", POLICY_FIELDS)
def test_a_rule_setting_enters_only_the_keys_of_the_formats_it_judges(name):
    value, formats = POLICY_FIELDS[name]
    other = replace(Config(), policy=replace(Policy(), **{name: value}))
    assert getattr(Policy(), name) != value and moved(keys(), keys(other)) == formats


def test_an_engine_or_a_model_enters_only_the_keys_of_the_formats_it_reads():
    assert moved(keys(), keys(engines=[Named(version="6")])) == PDF | PICTURES
    assert moved(keys(), keys(engines=[])) == PDF | PICTURES
    assert moved(keys(), keys(third=Named("paddle-vl", "2"))) == moved(keys(), keys(third=None)) == PDF
    assert moved(keys(), keys(describer=None)) == PICTURES


def test_with_no_engine_the_rules_for_its_readings_are_in_no_key():
    plain = {"engines": [], "third": None}
    for name in ("min_similarity", "same_letters", "accept_single_ocr_reading"):
        other = replace(Config(), policy=replace(Policy(), **{name: POLICY_FIELDS[name][0]}))
        assert not moved(keys(**plain), keys(other, **plain))
    other = replace(Config(), policy=replace(Policy(), third_reader_letter_ratio=2.0))
    assert not moved(keys(third=None), keys(other, third=None))


def test_an_unplaced_field_enters_every_key():
    @dataclass(frozen=True)
    class MoreConfig(Config):
        new: int = 1

    @dataclass(frozen=True)
    class MorePolicy(Policy):
        new: int = 1

    for more in (lambda n: MoreConfig(new=n), lambda n: Config(policy=MorePolicy(new=n))):
        assert moved(keys(), keys(more(1))) == moved(keys(more(1)), keys(more(2))) == ALL


@pytest.mark.parametrize(
    "part, formats",
    [("text layer", PDF), ("image", PDF | PICTURES), ("third reader", PDF), ("exact", OTHERS)],
)
def test_a_raised_rule_version_ends_the_keys_of_its_formats_only(part, formats, monkeypatch):
    now, before = keys(), keys(key=folder._key_0_6_1)
    plain = {"engines": [], "third": None}
    now_plain, before_plain = keys(**plain), keys(**plain, key=folder._key_0_6_1)
    monkeypatch.setitem(RULE_VERSIONS, part, "0.7")
    assert moved(now, keys()) == formats
    # a reading that the old rule judged is out of date, so the key 0.6.1 stored for it matches nothing
    after = keys(key=folder._key_0_6_1)
    assert moved(before, after) == formats and {after[fmt] for fmt in formats} == {""}
    if part in ("image", "third reader"):  # with nothing for the rule to judge, nothing is out of date
        assert not moved(now_plain, keys(**plain))
        assert not moved(before_plain, keys(**plain, key=folder._key_0_6_1))


def test_trust_native_reads_only_the_pdfs_again(tmp_path, monkeypatch, native_pdf):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **{"note.md": "# Note\n\nA line.\n", "rates.csv": "a,b\n1,2\n"})
    shutil.copy(native_pdf, root / "native.pdf")
    before = entries(run(root))
    reads = count_reads(monkeypatch)
    trusting = replace(Config(), policy=replace(Policy(), accept_native_without_crosscheck=True))
    report = run(root, trusting)
    assert reads.paths == ["native.pdf"]
    assert changes(root)["changed"] == [before["native.pdf"].file_id]
    assert entries(report)["note.md"] == before["note.md"]


# ---------------------------------------------------------------- the keys 0.6.1 stored


def as_0_6_1_was(monkeypatch) -> dict:
    """The keys file of the fixture; the readers named here are now the ones 0.6.1 made its keys with."""
    stored = json.loads((FIXTURE / "keys.json").read_text(encoding="utf8"))
    monkeypatch.setattr(folder, "_reader_name", lambda fmt: stored["readers"].get(fmt, ""))
    return stored


def test_the_0_6_1_key_is_the_one_0_6_1_made(monkeypatch):
    cases = as_0_6_1_was(monkeypatch)["cases"]
    assert len(cases) == 4
    for case in cases:
        given = {k: tuple(v) if isinstance(v, list) else v for k, v in case.get("config", {}).items()}
        config = replace(Config(), **given, policy=replace(Policy(), **case.get("policy", {})))
        third, describer = (Named(*case[name]) if name in case else None for name in ("third", "describe"))
        engines = [Named(*one) for one in case.get("engines", [])]
        assert keys(config, engines, third, describer, folder._key_0_6_1) == case["keys"]
        assert not set(keys(config, engines, third, describer).values()) & set(case["keys"].values())


def asked_of_the_excel_file_only(text: str) -> str:
    assert "Berth" in text, "the model was asked again"
    return reply()


@pytest.fixture
def upgraded(tmp_path, monkeypatch):
    """The folder that 0.6.1 indexed with a names reader, on the computer it was indexed on: `late.xlsx` could
    not be read there, and still cannot (`upgraded.excel = True` installs the missing reader)."""
    as_0_6_1_was(monkeypatch)
    root = tmp_path / "root"
    shutil.copytree(FIXTURE / "source", root)
    shutil.copytree(FIXTURE / "state", root / STATE)
    real = isolation.read_file

    class Computer:
        excel, namer = False, FakeNamer(asked_of_the_excel_file_only)

    def read_file(data, name, *args, **kwargs):
        if name == "late.xlsx" and not Computer.excel:
            raise ReaderUnavailable("Reading this file needs openpyxl, which is not installed.")
        return real(data, name, *args, **kwargs)

    monkeypatch.setattr(isolation, "read_file", read_file)
    Computer.root = root
    return Computer


def outputs(root) -> dict[str, bytes]:
    """What the folders of the files hold, but for the entries, and the time a file was read. A file that
    failed is tried again by this release, which has another version and whose settings have another hash. It
    also writes the fields that documents have gained since."""
    found = {}
    for path in sorted((root / STATE / "files").rglob("*")):
        if path.is_file() and path.name != "entry.json":
            data = path.read_bytes()
            if path.name == "document.json":
                document = {**json.loads(data), "created_at": ""}
                if not document["summary"]:
                    document = json.loads(Document.model_validate(document).model_dump_json())
                    document["engine"] = {}
                data = json.dumps(document).encode()
            found[str(path.relative_to(root / STATE / "files"))] = data
    return found


def answers(root) -> dict[str, dict]:
    """What the model said of each file, without the key it is kept under, which must be the file's own."""
    found = {}
    for path, entry in own_entries(root).items():
        kept = root / STATE / "files" / entry.file_id / "names.json"
        if kept.exists():
            answer = json.loads(kept.read_bytes())
            reader = answer["model"].split(" ", 1)
            assert answer.pop("key") == stage.names_key(entry.sha256, entry.settings, reader), path
            found[path] = answer
    return found


def but_the_answers(root) -> dict[str, bytes]:
    return {name: data for name, data in outputs(root).items() if not name.endswith("names.json")}


def manifest_of(root) -> dict[str, FileEntry]:
    text = (root / STATE / "manifest.json").read_text(encoding="utf8")
    return {entry.path: entry for entry in Manifest.model_validate_json(text).files}


def own_entries(root) -> dict[str, FileEntry]:
    found = [
        FileEntry.model_validate_json(path.read_text(encoding="utf8"))
        for path in (root / STATE / "files").glob("*/entry.json")
    ]
    return {entry.path: entry for entry in found}


def writes(monkeypatch) -> list[tuple[str, str]]:
    """The files that the runs from now on rewrite in place, as (file id, name)."""
    written, real = [], folder._rewrite_at

    def recorded(held, file_id, name, data):
        written.append((file_id, name))
        return real(held, file_id, name, data)

    monkeypatch.setattr(folder, "_rewrite_at", recorded)
    return written


NOTHING = dict.fromkeys(
    ("added", "changed", "removed", "chunks_added", "chunks_changed", "chunks_removed"), []
)
NOTHING["reset"] = False


def test_an_upgrade_reads_and_lists_and_names_nothing_again(upgraded, monkeypatch):
    root, namer = upgraded.root, upgraded.namer
    before, held, said = manifest_of(root), but_the_answers(root), answers(root)
    assert len(said) == len(before) - 1
    old = folder._settings(Config(), [], None)
    assert {e.settings for e in before.values()} == {
        folder._key_0_6_1(old, e.format) for e in before.values()
    }
    assert all(e.names for path, e in before.items() if path != "late.xlsx")
    reads, written = count_reads(monkeypatch), writes(monkeypatch)
    report = run(root, namer=namer)
    assert reads.paths == ["late.xlsx"]  # what failed for want of a library is tried in every run
    assert changes(root) == NOTHING
    assert not namer.calls and not report.notes
    assert but_the_answers(root) == held and answers(root) == said
    # each file's answer and entry were written once, with this release's key and the stamp it gives the names
    ids = {e.file_id for path, e in before.items() if path != "late.xlsx"}
    assert sorted(written) == sorted((one, name) for one in ids for name in ("entry.json", "names.json"))
    after = manifest_of(root)
    assert own_entries(root) == after
    for path, entry in after.items():
        assert entry.settings == folder._hash(old, entry.format) != before[path].settings
        assert entry.model_copy(update={"settings": "", "names": ""}) == before[path].model_copy(
            update={"settings": "", "names": ""}
        )
        assert bool(entry.names) == bool(before[path].names)


def test_the_run_after_an_upgrade_does_nothing(upgraded, monkeypatch):
    root, namer = upgraded.root, upgraded.namer
    upgraded.excel = True
    first = run(root, namer=namer)
    assert changes(root)["changed"] == [entries(first)["late.xlsx"].file_id]  # it can be read at last
    reads, written = count_reads(monkeypatch), writes(monkeypatch)
    again = run(root, namer=namer)
    assert reads.paths == written == [] and changes(root) == NOTHING
    assert again.manifest == first.manifest


def test_an_upgrade_with_the_names_off_keeps_the_answers_for_later(upgraded):
    root = upgraded.root
    before = manifest_of(root)
    run(root)
    assert all(entry.names == "" for entry in manifest_of(root).values())
    report = run(root, namer=upgraded.namer)  # it would fail if the model were asked
    assert not report.notes and all(e.names for p, e in manifest_of(root).items() if p != "late.xlsx")
    held = outputs(root)
    shutil.rmtree(root / STATE)
    shutil.copytree(FIXTURE / "state", root / STATE)
    fixture = outputs(root)
    names = {name for name in fixture if name.endswith("names.json")}
    assert len(names) == len(before) - 1
    for name in fixture:  # the same names as before, and the same answers under the new keys
        if name in names:
            old, new = json.loads(fixture[name]), json.loads(held[name])
            assert old.pop("key") != new.pop("key") and old == new
        else:
            assert held[name] == fixture[name], name


@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("cut", [True, False])
def test_the_answers_count_after_an_option_that_left_the_key_changed(cut, named, upgraded, monkeypatch):
    """An answer kept under the key of 0.6.1 would count only while every option is as it was then."""
    root, namer = upgraded.root, FakeNamer(reply())
    first = replace(Config(), chunk_chars=600) if cut else Config()
    run(root, first, namer=namer if named else None)
    assert namer.calls == []
    reads = count_reads(monkeypatch)
    trusted = replace(Config(), policy=Policy(accept_native_without_crosscheck=True), chunk_chars=700)
    run(root, trusted, namer=namer)
    assert reads.paths == ["circular.pdf", "late.xlsx"]
    assert len(namer.calls) == 1 and set(answers(root)) == {
        "circular.pdf",  # read again, under another key
        "contract.docx",
        "notice.md",
        "rates.csv",
    }


def test_an_upgrade_with_a_new_table_grounds_the_kept_answer_again(upgraded):
    root = upgraded.root
    (root / "ragnaroq.toml").write_text(
        '[reject]\n"notice.md" = { issuer = ["Central Board of Direct Taxes"] }\n'
    )
    run(root, namer=upgraded.namer)
    (entry,) = (e for p, e in manifest_of(root).items() if p == "notice.md")
    meta = json.loads((root / STATE / "files" / entry.file_id / "metadata.json").read_text(encoding="utf8"))
    assert meta["issuers"] == []


class Killed(BaseException):
    pass


@pytest.mark.parametrize("when", ["after one answer", "after one entry", "at the manifest"])
def test_an_upgrade_killed_before_the_manifest_goes_on(when, upgraded, monkeypatch):
    root, held, said = upgraded.root, but_the_answers(upgraded.root), answers(upgraded.root)
    with monkeypatch.context() as killing:
        if when != "at the manifest":
            real = folder._rewrite_at
            last = "names.json" if when == "after one answer" else "entry.json"

            def once(held, identity, name, data):
                real(held, identity, name, data)
                if name == last:
                    raise Killed

            killing.setattr(folder, "_rewrite_at", once)
        else:
            whole = folder._write_file

            def almost(state, name, write_to):
                if name == "manifest.json":
                    raise Killed
                whole(state, name, write_to)

            killing.setattr(folder, "_write_file", almost)
        with pytest.raises(Killed):
            run(root, namer=upgraded.namer)
    new = {e.settings for e in own_entries(root).values()} - {e.settings for e in manifest_of(root).values()}
    # Some entries have their new key, and the manifest has none. An answer gets its key before the entry.
    assert bool(new) == (when != "after one answer")
    reads = count_reads(monkeypatch)
    run(root, namer=upgraded.namer)
    assert reads.paths == ["late.xlsx"] and changes(root) == NOTHING
    assert but_the_answers(root) == held and answers(root) == said
    assert own_entries(root) == manifest_of(root)


def test_an_entry_that_cannot_be_written_does_not_stop_the_upgrade(upgraded, monkeypatch):
    root = upgraded.root
    with monkeypatch.context() as full:

        def no_space(*args):
            raise OSError(28, "No space left on device")

        full.setattr(folder, "_rewrite_at", no_space)
        run(root, namer=upgraded.namer)
    assert changes(root) == NOTHING and own_entries(root) != manifest_of(root)
    reads = count_reads(monkeypatch)
    run(root, namer=upgraded.namer)
    assert reads.paths == ["late.xlsx"] and changes(root) == NOTHING
    assert own_entries(root) == manifest_of(root)


def test_a_time_out_counted_by_0_6_1_goes_on_counting(upgraded, monkeypatch):
    root = upgraded.root
    late = manifest_of(root)["late.xlsx"]
    timed_out = late.model_copy(
        update={"rule": "file.timeout", "error": "It took too long.", "attempts": 1, "limit": 120.0}
    )
    manifest = Manifest(files=[timed_out if e.path == "late.xlsx" else e for e in manifest_of(root).values()])
    (root / STATE / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf8")
    (root / STATE / "files" / late.file_id / "entry.json").write_text(timed_out.model_dump_json(), "utf8")

    def too_slow(data, name, *args, **kwargs):
        raise BudgetExceeded("file.timeout", "It took too long.")

    monkeypatch.setattr(isolation, "read_file", too_slow)
    reads = count_reads(monkeypatch)
    assert entries(run(root, namer=upgraded.namer))["late.xlsx"].attempts == 2
    assert reads.paths == ["late.xlsx"] and changes(root) == NOTHING
    run(root, namer=upgraded.namer)
    assert reads.paths == ["late.xlsx"]  # two times is enough


def test_a_setting_changed_in_the_run_that_upgrades_reads_what_0_6_1_would(upgraded, monkeypatch):
    """0.6.1 had `max_cells` in the key of a PDF. A hash does not say which settings it was made of, so the PDF
    is read again once; from then on its key does not hold the setting."""
    root, upgraded.excel = upgraded.root, True
    paths = ["circular.pdf", "contract.docx", "late.xlsx", "notice.md", "rates.csv"]
    reads = count_reads(monkeypatch)
    run(root, replace(Config(), max_cells=5000))
    assert reads.paths == paths
    reads.paths.clear()
    run(root, replace(Config(), max_cells=6000))
    assert reads.paths == paths[1:]


def test_the_rules_are_those_of_0_6_1():
    """A release that changes one says in its upgrade notes which files are read again."""
    assert set(RULE_VERSIONS.values()) == {"0.6"} == {Policy().version}
