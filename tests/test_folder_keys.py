"""A file's reading key holds what the reading of its format uses, and its judging key what its verdicts depend on,
and nothing else. An index that an older release made is read again, and what the names model said of a file is
kept."""

import json
import shutil
from dataclasses import dataclass, fields, replace
from pathlib import Path

import pytest
from conftest import FakeNamer, reply
from folder_parts import inside, patch_inside
from test_folder import changes, count_reads, entries, run, small

from ragnaroq import Config, isolation, native
from ragnaroq.config import RULE_VERSIONS, NamesSettings, Policy, ThirdReaderSettings
from ragnaroq.folder import STATE, FileEntry, Manifest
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


def keys(config=None, engines=(ENGINE,), third=THIRD, describer=DESCRIBER):
    settings = inside._settings(config or Config(), list(engines), third, describer)
    return {fmt: inside._hash(settings, fmt) for fmt in ALL}


def judging(config=None, engines=(ENGINE,), third=THIRD):
    settings = inside._settings(config or Config(), list(engines), third)
    return {fmt: inside._judging_key(settings, fmt) for fmt in ALL}


def moved(one: dict, other: dict) -> set[str]:
    return {fmt for fmt in ALL if one[fmt] != other[fmt]}


# ---------------------------------------------------------------- what is in a key


def test_the_default_keys_are_pinned(monkeypatch):
    """With what they held of the trust rules before there was a judging key: it does not change any more."""
    patch_inside(monkeypatch, "_reader_name", lambda fmt: f"the {fmt} reader")
    settings = inside._settings(Config(), [], None)
    every = {"exclude_scripts": [], "max_bytes": 104_857_600}
    images = {"languages": ["eng"], "max_render_pixels": 16_000_000}
    files = {
        "max_depth": 200,
        "max_cells": 200_000,
        "max_unzipped_bytes": 524_288_000,
        "max_zip_entries": 10_000,
        "max_image_bytes": 20_971_520,
        "max_figure_ocr_lines": 20_000,
        "rules": "0.7",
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
        "rules": "0.7",
    }
    versions = {fmt: "1" if fmt == "csv" else "2" for fmt in ALL}
    versions |= {"pdf": "3", "xlsx": "3"} | dict.fromkeys(("docx", "html", "md", "pptx"), "4")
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
        assert json.loads(json.dumps(inside._body(settings, fmt))) == expected, fmt


def test_an_index_of_0_7_2_keeps_its_keys(monkeypatch):
    """What the released 0.7.2 makes of these settings. Under other settings of the trust rules than the defaults
    its key is another one, which is still known."""
    patch_inside(monkeypatch, "_reader_name", lambda fmt: f"the {fmt} reader")
    of_0_7_2 = {"pdf": "e575744432ad3002", "md": "ea52663df842388a", "csv": "2dd3c6c9ef3cc7de"}
    policy = Policy(accept_native_without_crosscheck=True, same_letters=True, third_reader_letter_ratio=2.0)
    trusting = {"pdf": "6dca9c25a46902d7", "md": "c4c05be29b95cc72", "csv": "2dd3c6c9ef3cc7de"}
    for config, theirs in ((Config(), of_0_7_2), (Config(policy=policy), trusting)):
        settings = inside._settings(config, [ENGINE], THIRD)
        assert {fmt: inside._hash_of_0_7(settings, fmt)[:16] for fmt in theirs} == theirs
        assert {fmt: inside._hash(settings, fmt)[:16] for fmt in theirs} == of_0_7_2


def test_the_architecture_page_has_the_lists_of_the_code():
    page = (Path(__file__).parents[1] / "docs" / "architecture.md").read_text(encoding="utf8")
    rows = {
        f"`{name}`": getattr(inside, name)
        for name in ("_OF_PDFS", "_OF_OTHER_FILES", "_OF_IMAGES", "_IN_NO_KEY")
    }
    rows |= {f"`{kind}`": names for kind, names in inside._JUDGES.items()}
    for first, names in rows.items():
        assert f"| {first} | {', '.join(f'`{name}`' for name in names)}{' ' if names else ''}|" in page, first


def test_the_engines_and_models_of_a_run_are_in_the_key():
    settings = inside._settings(Config(), [ENGINE, Named("easyocr", "1.7")], THIRD, DESCRIBER)
    ocr = {
        "engines": [["tesseract", "5.3.4"], ["easyocr", "1.7"]],
        "min_similarity": 0.9,
        "same_letters": False,
        "accept_single_ocr_reading": False,
        "rules": "0.7",
    }
    third = {
        "reader": ["paddle-vl", "1"],
        "third_reader_letter_ratio": 1.15,
        "third_reader_neighbour_words": 4,
        "rules": "0.7",
    }
    for fmt in ALL:
        body = inside._body(settings, fmt)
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
    "exclude": (("drafts/",), set()),  # it says which files are read, not how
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
    """A field missing here is one nobody placed: every file is read again for one of Config, and judged again for
    one of Policy."""
    assert set(CONFIG_FIELDS) == {field.name for field in fields(Config)}
    assert set(POLICY_FIELDS) == {field.name for field in fields(Policy)}
    assert not set(CONFIG_FIELDS) & set(POLICY_FIELDS)  # a key names a setting by its name alone


@pytest.mark.parametrize("name", CONFIG_FIELDS)
def test_a_setting_enters_only_the_keys_of_the_formats_that_use_it(name):
    value, formats = CONFIG_FIELDS[name]
    assert getattr(Config(), name) != value
    assert moved(keys(), keys(replace(Config(), **{name: value}))) == formats


@pytest.mark.parametrize("name", POLICY_FIELDS)
def test_a_rule_setting_enters_only_the_judging_keys_of_the_formats_it_judges(name):
    value, formats = POLICY_FIELDS[name]
    other = replace(Config(), policy=replace(Policy(), **{name: value}))
    assert getattr(Policy(), name) != value and moved(judging(), judging(other)) == formats
    assert not moved(keys(), keys(other))


@pytest.mark.parametrize("name", CONFIG_FIELDS)
def test_no_other_setting_enters_a_judging_key(name):
    assert not moved(judging(), judging(replace(Config(), **{name: CONFIG_FIELDS[name][0]})))


def test_a_judging_key_is_empty_under_the_rules_of_0_7_and_the_default_settings():
    """An entry of an older version has none, and its reading key says that it was judged so."""
    assert set(judging().values()) == set(judging(engines=[], third=None).values()) == {""}


def test_an_engine_or_a_model_enters_only_the_keys_of_the_formats_it_reads():
    assert moved(keys(), keys(engines=[Named(version="6")])) == PDF | PICTURES
    assert moved(keys(), keys(engines=[])) == PDF | PICTURES
    assert moved(keys(), keys(third=Named("paddle-vl", "2"))) == moved(keys(), keys(third=None)) == PDF
    assert moved(keys(), keys(describer=None)) == PICTURES


def test_with_no_engine_the_rules_for_its_readings_are_in_no_key():
    plain = {"engines": [], "third": None}
    for name in ("min_similarity", "same_letters", "accept_single_ocr_reading"):
        other = replace(Config(), policy=replace(Policy(), **{name: POLICY_FIELDS[name][0]}))
        assert not moved(judging(**plain), judging(other, **plain))
    other = replace(Config(), policy=replace(Policy(), third_reader_letter_ratio=2.0))
    assert not moved(judging(third=None), judging(other, third=None))


def test_an_unplaced_field_enters_every_key_of_its_kind():
    """A new rule often comes with a setting of its own: files must not be read again for that."""

    @dataclass(frozen=True)
    class MoreConfig(Config):
        new: int = 1

    @dataclass(frozen=True)
    class MorePolicy(Policy):
        new: int = 1

    def rules(new):
        return Config(policy=MorePolicy(new=new))

    assert moved(keys(), keys(MoreConfig(new=1))) == moved(keys(MoreConfig(new=1)), keys(MoreConfig(new=2)))
    assert moved(keys(), keys(MoreConfig(new=1))) == ALL and not moved(judging(), judging(MoreConfig(new=2)))
    assert moved(judging(), judging(rules(1))) == moved(judging(rules(1)), judging(rules(2))) == ALL
    assert not moved(keys(), keys(rules(1)))


@pytest.mark.parametrize(
    "part, formats",
    [("text layer", PDF), ("image", PDF | PICTURES), ("third reader", PDF), ("exact", OTHERS)],
)
def test_a_raised_rule_version_ends_the_judging_keys_of_its_formats_only(part, formats, monkeypatch):
    plain = {"engines": [], "third": None}
    read, now, now_plain = keys(), judging(), judging(**plain)
    monkeypatch.setitem(RULE_VERSIONS, part, "the next one")
    assert moved(now, judging()) == formats and not moved(read, keys())
    if part in ("image", "third reader"):  # with nothing for the rule to judge, nothing is out of date
        assert not moved(now_plain, judging(**plain))


def test_trust_native_judges_only_the_pdfs_again(tmp_path, monkeypatch, native_pdf):
    root = tmp_path / "root"
    root.mkdir()
    small(root, **{"note.md": "# Note\n\nA line.\n", "rates.csv": "a,b\n1,2\n"})
    shutil.copy(native_pdf, root / "native.pdf")
    before = entries(run(root))
    reads = count_reads(monkeypatch)
    trusting = replace(Config(), policy=replace(Policy(), accept_native_without_crosscheck=True))
    report = run(root, trusting)
    assert reads.paths == [] and [step.action for step in report.steps] == ["judged", "reused", "reused"]
    assert changes(root)["changed"] == [before["native.pdf"].file_id]
    assert entries(report)["note.md"] == before["note.md"]


# ---------------------------------------------------------------- an index that an older release made


def asked_of_the_excel_file_only(text: str) -> str:
    assert "Berth" in text, "the model was asked again"
    return reply()


@pytest.fixture
def upgraded(tmp_path, monkeypatch):
    """The folder that 0.6.1 indexed with a names reader, on the computer it was indexed on: `late.xlsx` could
    not be read there, and still cannot (`upgraded.excel = True` installs the missing reader)."""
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


def manifest_of(root) -> dict[str, FileEntry]:
    text = (root / STATE / "manifest.json").read_text(encoding="utf8")
    return {entry.path: entry for entry in Manifest.model_validate_json(text).files}


def own_entries(root) -> dict[str, FileEntry]:
    found = [
        FileEntry.model_validate_json(path.read_text(encoding="utf8"))
        for path in (root / STATE / "files").glob("*/entry.json")
    ]
    return {entry.path: entry for entry in found}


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


def names_in(root) -> dict[str, tuple]:
    """The issuers and parties that each file's metadata gives."""
    found = {}
    for path, entry in own_entries(root).items():
        stored = root / STATE / "files" / entry.file_id / "metadata.json"
        if stored.exists():
            meta = json.loads(stored.read_bytes())
            found[path] = [name["value"] for role in ("issuers", "parties") for name in meta[role]]
    return found


NOTHING = dict.fromkeys(
    ("added", "changed", "removed", "chunks_added", "chunks_changed", "chunks_removed"), []
)
NOTHING["reset"] = False
FILES = ["circular.pdf", "contract.docx", "late.xlsx", "notice.md", "rates.csv"]
READ = [path for path in FILES if path != "late.xlsx"]


def test_an_upgrade_reads_and_lists_every_file_and_asks_the_model_of_none(upgraded, monkeypatch):
    root, namer = upgraded.root, upgraded.namer
    before, said, named = manifest_of(root), answers(root), names_in(root)
    assert sorted(before) == FILES and sorted(said) == READ and any(named.values())
    reads = count_reads(monkeypatch)
    report = run(root, namer=namer)
    assert sorted(reads.paths) == FILES and not report.notes  # read in jobs, so in no fixed order
    listed = changes(root)
    assert sorted(listed["changed"]) == sorted(before[path].file_id for path in FILES)
    ids = [one for entry in report.manifest.files for one in entry.chunk_ids]
    assert sorted(listed["chunks_added"] + listed["chunks_changed"]) == sorted(ids)
    # what the model said counts as long as it would be asked the same, and is kept under the new key
    assert not namer.calls and answers(root) == said and names_in(root) == named
    assert own_entries(root) == manifest_of(root) and all(entries(report)[path].names for path in READ)


def test_an_upgrade_leaves_the_chunks_of_files_other_than_pdfs_as_they_were(upgraded):
    def rows():
        return {
            chunk["id"]: chunk
            for path in (upgraded.root / STATE / "files").glob("*/chunks.jsonl")
            for chunk in map(json.loads, path.read_text(encoding="utf8").splitlines())
            if chunk["metadata"]["file_type"] != "pdf"
        }

    before = rows()
    assert {chunk["metadata"]["path"] for chunk in before.values()} == {
        "contract.docx",
        "notice.md",
        "rates.csv",
    }
    run(upgraded.root, namer=upgraded.namer)
    assert rows() == before


def test_the_run_after_an_upgrade_does_nothing(upgraded, monkeypatch):
    root, namer = upgraded.root, upgraded.namer
    upgraded.excel = True
    first = run(root, namer=namer)
    assert len(namer.calls) == 1 and entries(first)["late.xlsx"].status != "failed"  # it is read at last
    reads = count_reads(monkeypatch)
    again = run(root, namer=namer)
    assert reads.paths == [] and changes(root) == NOTHING
    assert again.manifest == first.manifest


def test_an_upgrade_with_the_names_off_keeps_the_answers_for_later(upgraded):
    root = upgraded.root
    said, named = answers(root), names_in(root)
    run(root)
    assert all(entry.names == "" for entry in manifest_of(root).values())
    report = run(root, namer=upgraded.namer)  # it would fail if the model were asked
    assert not report.notes and answers(root) == said and names_in(root) == named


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


def test_an_upgrade_killed_before_the_manifest_goes_on(upgraded, monkeypatch):
    root, said = upgraded.root, answers(upgraded.root)
    before = manifest_of(root)
    with monkeypatch.context() as killing:
        whole = inside._write_file

        def almost(state, name, write_to):
            if name == "manifest.json":
                raise Killed
            whole(state, name, write_to)

        patch_inside(killing, "_write_file", almost)
        with pytest.raises(Killed):
            run(root, namer=upgraded.namer)
    assert manifest_of(root) == before and own_entries(root) != before
    reads = count_reads(monkeypatch)
    run(root, namer=upgraded.namer)
    assert reads.paths == ["late.xlsx"]  # what failed for want of a library is tried in every run
    assert sorted(changes(root)["changed"]) == sorted(before[path].file_id for path in FILES)
    assert answers(root) == said and own_entries(root) == manifest_of(root)


# ---------------------------------------------------------------- the names of a file that is read again


def test_the_model_is_asked_again_only_of_a_file_whose_text_is_read_otherwise(upgraded, monkeypatch):
    """Whether by an upgrade or for another option: the answer is of the text the model was shown."""
    root = upgraded.root
    run(root, namer=upgraded.namer)
    reads = count_reads(monkeypatch)
    shorter = replace(Config(), max_pages=900, chunk_chars=700)
    run(root, shorter, namer=upgraded.namer)
    assert sorted(reads.paths) == ["circular.pdf", "late.xlsx"] and not upgraded.namer.calls
    real, namer = native.read_page, FakeNamer(reply())

    def another_text(*args, **kwargs):
        page = real(*args, **kwargs)
        for line in page.lines:
            line.raw = line.raw.replace("Board", "Bureau")
        return page

    monkeypatch.setattr(native, "read_page", another_text)
    run(root, replace(shorter, dpi=150, isolate_pages=False), namer=namer)
    assert len(namer.calls) == 1 and "Bureau" in namer.calls[0]
    assert sorted(reads.paths[2:]) == ["circular.pdf", "late.xlsx"]


def test_the_rules_are_those_of_0_7_0():
    """A release that changes one says in its upgrade notes which files are judged again."""
    assert set(RULE_VERSIONS.values()) == {"0.7"} == {Policy().version}
